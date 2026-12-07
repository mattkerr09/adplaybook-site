#!/usr/bin/env python3
"""Build and verify a release copy of the AdPlaybook site offline."""

import argparse
from datetime import date
from html import unescape
import json
from pathlib import Path
import re
from runpy import run_path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SITE = REPO / "site"
EXAMPLE = HERE / "values.example.json"
CONFIG_FIELDS = {
    "buy_url": ("checkout", "url"),
    "hub_slug": ("hub", "slug"),
    "mac_url": ("downloads", "mac"),
    "windows_url": ("downloads", "win"),
    "version": ("app", "version"),
    "mac_size": ("download_sizes", "mac"),
    "windows_size": ("download_sizes", "win"),
    "release_date": ("app", "release_date"),
}
TOOLS = (
    "check.sh", "jsonld.py", "sitemap.py", "build_chrome.py", "build_buy.mjs",
    "build_ad_specs.py", "home/build_home.py", "home/picture-size.mjs",
    "release/site_copy.py", "release/values.example.json",
    "vs/build_vs.py", "vs/page.html", "vs/rivals.json",
    "test_launch_pages.py", "test_whole_site.py",
)
PYTHON = (sys.executable, "-I")
PLACEHOLDER = re.compile(
    r"\{\{\s*[\w.-]*\s*\}\}|\b(?:TODO|TBD|lorem)\b|\breplace[ _-]+with\b", re.I
)
SAMPLE_HOST = re.compile(r"(?:^|\.)(?:invalid|test|localhost|example|sandbox|staging)(?:\.|$)", re.I)
RELEASE_WORDS = re.compile(
    r"\b(?:not\s+(?:yet\s+)?released|not\s+out\s+yet|coming\s+soon|pre[\s\u2010-\u2015-]*release|"
    r"still in development|being built|we are confirming AdPlaybook|goes on sale|when sales open|sign up to hear|"
    r"launch (?:and purchase status|email|news|page|signup)|email me at launch|"
    r"(?:when (?:AdPlaybook|the app|it) (?:is|comes)|when it[’']s) (?:ready|out)|"
    r"(?:Pro|Free|AdPlaybook|and) will (?:cost|let|make|save)|how much will Pro cost)\b", re.I
)


def https_destination(value, example):
    url = urlsplit(value)
    host = (url.hostname or "").rstrip(".")
    domain = re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}", host)
    return (url.scheme == "https" and domain and url.path.startswith("/") and url.path != "/"
            and not (url.username or url.password or url.fragment or url.port)
            and not any(c.isspace() or c in '\\<>"{}' for c in value)
            and (example or not SAMPLE_HOST.search(host)))


def read_values(path, *, allow_example=False):
    if not public_name(path) or not public_name(path.resolve()):
        raise ValueError("Use a public release values file.")
    values = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(values, dict):
        raise ValueError("Values must be a JSON object.")
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    errors = [f"unknown key {key}" for key in sorted(values.keys() - CONFIG_FIELDS.keys())]
    for key in CONFIG_FIELDS:
        value = values.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{key} needs a value")
            continue
        if value != value.strip() or PLACEHOLDER.search(unquote(value)):
            errors.append(f"{key} has a placeholder or extra space")
            continue
        if not allow_example and key in {"version", "release_date"} and value == example[key]:
            errors.append(f"{key} still has the rehearsal value")
            continue
        try:
            if key.endswith("_url"):
                valid = https_destination(value, allow_example and value == example[key])
            elif key == "hub_slug":
                valid = value == "adplaybook"
            elif key == "version":
                valid = re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[+-][a-zA-Z0-9.+-]+)?", value)
            elif key.endswith("_size"):
                match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?) ([KMG]i?B|B|bytes)", value)
                valid = match and float(match[1]) > 0
            else:
                valid = value == date.fromisoformat(value).isoformat()
        except ValueError:
            valid = False
        if not valid:
            errors.append(f"{key} has an invalid value or a sample address")
    if errors:
        raise ValueError("\n".join(errors))
    return values


def public_name(path):
    parts = [part.lower() for part in path.parts]
    private = {".dodo", ".plausible", ".cloudflare", ".outlier", ".bing", ".brave", ".kerr",
               ".claude", ".aws", ".codex", ".git", "keychains"}
    return (not any(part.startswith(".env") or part.endswith((".env", ".key")) or part in private for part in parts)
            and ("ops", "vault") not in zip(parts, parts[1:]))


def copy_site(source, target):
    if not source.is_dir() or not (source / "site-config.js").is_file():
        raise ValueError("Source must be an AdPlaybook site folder with site-config.js.")
    for path in source.rglob("*"):
        if not public_name(path) or path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"Source must contain only public files and folders. Check {path.relative_to(source)}.")
    shutil.copytree(source, target)


def stage(source, work, tools):
    work = work.resolve()
    if work.is_relative_to(source):
        raise ValueError("The work folder must be outside the source.")
    root = work / "site"
    copy_site(source, root)
    for name in tools:
        target = work / "site-tools" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / "site-tools" / name, target)
    return root


def run(work, command):
    return subprocess.run(command, cwd=work, capture_output=True, text=True, check=False)


def build(root, values):
    work = root.parent
    config_file = root / "site-config.js"
    kit = run_path(str(work / "site-tools/jsonld.py"))
    config = kit["load_config"](config_file)
    if config["app"].get("released") is not False:
        raise ValueError("The source site must have its release flag set to false.")
    config["app"]["released"] = True
    signup_endpoint = config["signup"]["endpoint"]
    config["signup"]["endpoint"] = ""
    for key, (section, field) in CONFIG_FIELDS.items():
        config.setdefault(section, {})[field] = values[key]
    before, begin, data = config_file.read_text(encoding="utf-8").partition("/* config:begin */")
    _, end, after = data.partition("/* config:end */")
    config_file.write_text(before + begin + " " + json.dumps(config, indent=2, ensure_ascii=False) + " " + end + after,
                           encoding="utf-8")
    copy = run_path(str(work / "site-tools/release/site_copy.py"))
    copy["build"](root, config, signup_endpoint)
    for command in (
        (*PYTHON, "site-tools/build_chrome.py"),
        ("node", "site-tools/build_buy.mjs"),
        (*PYTHON, "site-tools/home/build_home.py"),
        (*PYTHON, "site-tools/vs/build_vs.py"),
        (*PYTHON, "site-tools/build_ad_specs.py", "--browser-only"),
        (*PYTHON, "site-tools/jsonld.py", "site"),
        (*PYTHON, "site-tools/sitemap.py", "site", "--base", config["site"]["url"]),
    ):
        result = run(work, command)
        if result.returncode:
            raise ValueError(f"{' '.join(command)} exited {result.returncode}\n{result.stdout}{result.stderr}".rstrip())
    write_llms(root, config, kit["PageReader"])
    return config


def sitemap_urls(root):
    return [item.text for item in ElementTree.parse(root / "sitemap.xml").findall("{*}url/{*}loc")]


def write_llms(root, config, page_reader):
    base = config["site"]["url"].rstrip("/")
    pages = {}
    for url in sitemap_urls(root):
        route = urlsplit(url).path
        if route.count("/") == 2 or route in {"/", "/tools/ad-size-checker/"} or route.startswith("/vs/"):
            page = page_reader()
            page.feed((root / route.lstrip("/") / "index.html").read_text(encoding="utf-8"))
            page.close()
            pages[route] = page

    home = pages["/"]
    lines = [f"# {config['site']['name']}", "", f"> {config['site']['description']}", "",
             f"AdPlaybook Pro costs {config['price']['regular_line']}.",
             f"See [what you need]({base}/download/#what-you-need) for computer requirements.",
             f"Email {config['site']['support_email']} for help.", "", "## Questions", ""]
    lines.extend(f"- **{question}** {answer}" for question, answer in home.faq)
    lines.extend(["", "## Plan guides", ""])
    for route, page in pages.items():
        if route.startswith("/vs/") and route != "/vs/":
            day = date.fromisoformat(page.checked)
            lines.append(f"- [{page.h1}]({base}{route}) Read on {day.day} {day:%B %Y}. {page.description}")
    lines.extend(["", "## Sections", ""])
    for route, page in pages.items():
        if route.startswith("/vs/") and route != "/vs/":
            continue
        label = {"/": "Home", "/download/": "Download"}.get(route, " ".join(page.h1.split()))
        # These summaries distinguish the web checkers from the desktop app.
        description = {"/check/": "Checks ad copy limits in your browser.",
                       "/specs/": "Lists platform rules and links to their sources."}.get(
                           route, " ".join(page.description.split()))
        lines.append(f"- [{label}]({base}{route}) {description}")
    (root / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def output_placeholders(root, values):
    allowed = {unquote(values[key]) for key in ("buy_url", "mac_url", "windows_url")}
    urls = re.compile(r'https?://[^\s<>"\']+')
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            source = unquote(unescape(path.read_text(encoding="utf-8")))
        except UnicodeDecodeError:
            continue
        for url in urls.findall(source):
            url = url.rstrip(").,;")
            if url in allowed:
                continue
            host = re.match(r"https?://([a-z0-9.-]+)", url, re.I)
            if host and SAMPLE_HOST.search(host[1]):
                yield f"{path.relative_to(root)} has a sample address"
                break
        if match := PLACEHOLDER.search(source):
            line = 1 + source.count("\n", 0, match.start())
            yield f"{path.relative_to(root)}:{line} has a placeholder"


def forwarder_errors(pages, config, values, installer):
    base = config["site"]["url"]
    hub = config["hub"]["base"]
    slug = config["hub"]["slug"]
    buy_fallback = f"{hub}/buy/{slug}?src=buy-page"
    dl_fallbacks = [f"{hub}/dl/{slug}?platform={platform}&src=dl-page" for platform in ("mac", "win")]
    buy_links = set()
    download_links = []
    direct = {values["buy_url"], values["mac_url"], values["windows_url"]}
    for route, page in pages.items():
        anchors = [item for item in page.with_tag("a") if "href" in item.attrs]
        fallbacks = [item.attrs["href"] for item in anchors if "data-forward" in item.attrs]
        expected = {"/buy/": [buy_fallback], "/dl/": dl_fallbacks}.get(route, [])
        if fallbacks != expected:
            yield f"{route} has the wrong forwarder fallback links"
        for item in anchors:
            href = item.attrs["href"]
            if href.startswith("#") or (href in expected and "data-forward" in item.attrs):
                continue
            url = urlsplit(urljoin(base + route, href))
            path = unquote(url.path)
            source = route.strip("/").replace("/", "-") or "home"
            buy = (path.startswith("/buy/") or "checkout" in (url.hostname or "")
                   or "data-buy" in item.attrs or item.value.startswith("Buy "))
            download = (path.startswith("/dl/") or installer.search(path)
                        or {"download", "data-dl"}.intersection(item.attrs))
            if buy and href == f"/buy/?src={source}":
                buy_links.add(route)
            elif download and href in {"/dl/?platform=mac", "/dl/?platform=win"}:
                if route == "/download/":
                    download_links.append(href)
            elif buy or download or url.geturl() in direct:
                yield f"{route} skips a forwarder or has the wrong query: {href}"
    if not {"/", "/pricing/", "/free-vs-pro/", "/contact/"} <= buy_links:
        yield "Home, Pricing, Free vs Pro and Contact need Buy links"
    if sorted(download_links) != ["/dl/?platform=mac", "/dl/?platform=win"]:
        yield "/download/ needs one Download link per platform"


def release_errors(root, config, values):
    whole = run_path(str(root.parent / "site-tools/test_whole_site.py"))
    pages = {page.route: page for page in (whole["Page"](file) for file in sorted(root.rglob("*.html")))}
    llms = (root / "llms.txt").read_text(encoding="utf-8")
    yield from output_placeholders(root, values)
    for route, page in pages.items():
        matches = RELEASE_WORDS.finditer("\n".join([page.visible_copy, *whole["public_fields"](page)]))
        words = sorted({match[0].lower() for match in matches})
        if words:
            yield f"{route} has launch wording: {', '.join(words)}"
        if any(item.attrs.get("id") == "sub-form" for item in page.with_tag("form")):
            yield f"{route} still has the launch signup form"
    if RELEASE_WORDS.search(llms):
        yield "/llms.txt has launch wording"
    for route in ("/buy/", "/dl/", "/thank-you/"):
        page = pages[route]
        if not any("noindex" in re.split(r"[,\s]+", value.lower()) for value in page.meta("robots")):
            yield f"{route} needs noindex"
    buy = pages["/buy/"]
    yield from forwarder_errors(pages, config, values, whole["LAUNCH"]["INSTALLER"])
    price = config["price"]["regular_line"]
    if price not in buy.visible_copy:
        yield "/buy/ needs the Pro price"
    if not any(item.attrs.get("href") == "/download/" for item in pages["/"].with_tag("a")):
        yield "Home needs a Download link"
    download = pages["/download/"]
    for key in ("version", "mac_size", "windows_size"):
        if not re.search(rf"(?<![\w.]){re.escape(values[key])}(?![\w+-]|\.\d)", download.visible_copy):
            yield f"/download/ needs {key}"
    if not any(item.value and item.attrs.get("datetime") == values["release_date"] for item in download.with_tag("time")):
        yield "/download/ needs a visible time with the release_date"
    for route in ("/", "/pricing/", "/download/"):
        nodes = [node for item in pages[route].with_tag("script")
                 if item.attrs.get("type") == "application/ld+json"
                 for node, _ in whole["schema_objects"](json.loads(item.value))]
        if not any(node.get("@type") == "SoftwareApplication" and node.get("softwareVersion") == values["version"]
                   and any(offer.get("@type") == "Offer" and str(offer.get("price")) == "39"
                           and offer.get("priceCurrency") == "USD" for offer in node.get("offers", [])) for node in nodes):
            yield f"{route} needs app version and the USD 39 offer in JSON-LD"
    links, _ = whole["links_and_edges"](pages.values())
    yield from links
    yield from whole["crawl_files"](pages.values())
    yield from whole["crawl_sections"](pages.values(), llms)


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog="Values keys: " + ", ".join(CONFIG_FIELDS))
    parser.add_argument("--src", required=True, type=Path, help="source site folder")
    parser.add_argument("--out", required=True, type=Path, help="new or empty output folder")
    parser.add_argument("--values", required=True, type=Path, help="public release values in JSON")
    parser.add_argument("--check", action="store_true", help="build and check in a temp folder only")
    parser.add_argument("--rehearsal", action="store_true", help="write a test copy with the example values")
    args = parser.parse_args()
    try:
        source, out = args.src.resolve(), args.out.resolve()
        if out.is_relative_to(source) or out.is_relative_to(SITE):
            raise ValueError("Output must be outside the source and the checkout's site folder.")
        if args.out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
            raise ValueError("Output must be a new or empty folder.")
        values = read_values(args.values, allow_example=args.check or args.rehearsal)
        if args.rehearsal:
            if values != read_values(EXAMPLE, allow_example=True):
                raise ValueError("A rehearsal needs exactly the example values.")
            if out.is_relative_to(REPO):
                raise ValueError("A rehearsal output must be outside the checkout.")
    except (ValueError, OSError) as error:
        parser.error(f"{error}\nRequired values: {', '.join(CONFIG_FIELDS)}")

    try:
        with TemporaryDirectory(prefix="adplaybook-flip-") as folder:
            work = Path(folder)
            root = stage(source, work, TOOLS)
            config = build(root, values)
            errors = list(release_errors(root, config, values))
            result = run(work, ("bash", "site-tools/check.sh", "site"))
            if result.returncode:
                errors.append(result.stdout + result.stderr)
            if errors:
                raise ValueError("\n".join(errors).rstrip())
            if not args.check:
                # Copy to the destination filesystem before the final rename.
                with TemporaryDirectory(prefix=".adplaybook-output-", dir=out.parent) as output_work:
                    ready = Path(output_work) / "site"
                    shutil.copytree(root, ready)
                    ready.replace(out)
    except (ValueError, OSError, KeyError, ElementTree.ParseError) as error:
        print(f"Release flip stopped.\n{error}", file=sys.stderr)
        return 1
    print(f"Release {values['version']} checked." if args.check else f"Release {values['version']} built at {out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
