#!/usr/bin/env python3
"""Check analytics and the release forwarders on disk without making requests."""

from pathlib import Path
import re
from runpy import run_path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree


TOOLS = Path(__file__).resolve().parent
FLIP = run_path(str(TOOLS / "release/flip.py"))
LAUNCH = run_path(str(TOOLS / "test_launch_pages.py"))
LOAD_CONFIG = run_path(str(TOOLS / "jsonld.py"))["load_config"]
SITE, BASE, Page = (LAUNCH[key] for key in ("SITE", "BASE", "Page"))
STATS = "https://stats.kerrandcompanyholdings.com"
FAKE = "pa-TESTONLY.js"
FORWARDERS = {"/buy/", "/dl/"}


def pages(root):
    return {page.route: page for page in (Page(path, root) for path in sorted(root.rglob("*.html")))}


def check_scripts(site_pages, enabled, script=FAKE):
    expected = ["/plausible-init.js", f"{STATS}/js/{script}"] if enabled else []
    for route, page in site_pages.items():
        sources = [item.attrs.get("src", "") for item in page.with_tag("script")]
        analytics = [src for src in sources if src == "/plausible-init.js" or STATS in src]
        assert analytics == expected, (route, analytics)
        if enabled:
            policies = [item.attrs["content"] for item in page.with_tag("meta")
                        if item.attrs.get("http-equiv", "").lower() == "content-security-policy"]
            assert policies, f"{route} has no CSP"
            for policy in policies:
                directives = {parts[0]: parts[1:] for value in policy.split(";") if (parts := value.split())}
                for name in ("script-src", "connect-src"):
                    assert STATS in directives.get(name, ()), f"{route} CSP omits stats in {name}"
                    assert "'none'" not in directives[name], (route, name)


def check_retired_host(site_pages):
    for route, page in site_pages.items():
        assert "plausible.io" not in page.path.read_text(encoding="utf-8").casefold(), route


def check_noindex(root, site_pages):
    sitemap = ElementTree.parse(root / "sitemap.xml")
    paths = {urlsplit(loc.text).path for loc in sitemap.findall("{*}url/{*}loc")}
    for route in sorted(FORWARDERS):
        page = site_pages[route]
        assert any("noindex" in re.split(r"[,\s]+", value.lower()) for value in page.meta("robots")), route
        assert route not in paths, f"{route} is in the sitemap"


def check_pre_release(site_pages):
    for route, page in site_pages.items():
        for item in page.with_tag("a"):
            href = item.attrs.get("href", "")
            if not href or href.startswith("#"):
                continue
            url = urlsplit(urljoin(BASE + route, href))
            assert not (url.netloc == urlsplit(BASE).netloc and url.path in FORWARDERS), (route, href)
            assert "data-forward" not in item.attrs, (route, href)


def check_events():
    files = ("buy/page.mjs", "plausible-init.js", "starter.js")
    source = "\n".join((SITE / name).read_text(encoding="utf-8") for name in files)
    names = re.findall(r"""(?:window\.plausible\(\s*|name:\s*)['"]([^'"]+)['"]""", source)
    assert set(names) == {"Download", "Buy", "Purchase", "Monthly Signup"}, names


def checked_command(work, command):
    result = FLIP["run"](work, command)
    assert result.returncode == 0, (result.stdout + result.stderr).strip()


def main():
    failed = False

    def check(label, action):
        nonlocal failed
        try:
            action()
        except (AssertionError, KeyError, OSError, ValueError, ElementTree.ParseError) as error:
            print(f"FAIL {label}: {' '.join(str(error).split())}")
            failed = True
        else:
            print(f"PASS {label}")
            return True
        return False

    source_pages = pages(SITE)

    # Analytics runs on the live site before release (RULES 8), so the checked-in setting may be the real
    # pa- filename. Either way every page must load exactly what the config says, and starter.js must agree.
    configured = LOAD_CONFIG(SITE / "site-config.js")["analytics"]["script"]

    def as_configured():
        assert LOAD_CONFIG(SITE / "starter.js")["analytics"]["script"] == configured, "starter.js"
        check_scripts(source_pages, enabled=bool(configured), script=configured)

    check("Pages load the configured analytics script and init, or none when it is empty", as_configured)
    check("Pre-release pages do not link to either forwarder", lambda: check_pre_release(source_pages))
    check("No page names plausible.io", lambda: check_retired_host(source_pages))
    check("Pre-release forwarders are noindex and absent from the sitemap", lambda: check_noindex(SITE, source_pages))
    check("Event names are Download, Buy, Purchase and Monthly Signup", check_events)
    check("Browser code keeps src and platform and sends events before leaving",
          lambda: checked_command(SITE.parent, ("node", "--test", "site-tools/tests/buy.test.mjs")))

    with TemporaryDirectory(prefix="adplaybook-analytics-") as folder:
        work = Path(folder)
        root = FLIP["stage"](SITE, work, FLIP["TOOLS"])
        values = FLIP["read_values"](FLIP["EXAMPLE"], allow_example=True)

        def enable_copy():
            target = root / "site-config.js"
            source = target.read_text(encoding="utf-8")
            setting = f'"script": "{configured}"'
            assert source.count(setting) == 1, "expected one analytics.script"
            target.write_text(source.replace(setting, f'"script": "{FAKE}"', 1), encoding="utf-8")
            checked_command(work, (*FLIP["PYTHON"], "site-tools/build_chrome.py"))
            assert LOAD_CONFIG(root / "starter.js")["analytics"]["script"] == FAKE
            built_pages = pages(root)
            assert built_pages.keys() == source_pages.keys()
            check_scripts(built_pages, enabled=True)
            check_retired_host(built_pages)

        if check(f"Fake script and init load once with CSP on all {len(source_pages)} pages", enable_copy):
            def check_flip():
                config = FLIP["build"](root, values)
                released = pages(root)
                assert released.keys() == source_pages.keys()
                check_scripts(released, enabled=True)
                check_retired_host(released)
                check_noindex(root, released)
                errors = list(FLIP["forwarder_errors"](released, config, values, LAUNCH["INSTALLER"]))
                assert not errors, errors

            check("Flipped pages keep analytics and send Buy and Download through noindex forwarders", check_flip)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
