#!/usr/bin/env python3
"""Build or check the shared header, footer and script tags in every site page."""

import argparse
from pathlib import Path
import re
from runpy import run_path
import sys
from textwrap import indent


TOOLS = Path(__file__).resolve().parent
SITE = TOOLS.parent / "site"
STATS_ORIGIN = "https://stats.kerrandcompanyholdings.com"
STATS_SCRIPT = re.compile(re.escape(STATS_ORIGIN) + r"/js/pa-[A-Za-z0-9]+\.js")
ANALYTICS_BLOCK = re.compile(r"<!-- analytics:begin -->\n.*?<!-- analytics:end -->\n", re.S)
CSP = re.compile(r'(<meta http-equiv="Content-Security-Policy" content=")([^"]+)(">)')
NAV_LINKS = (
    ("/tools/ad-size-checker/", "Ad size checker"),
    ("/pricing/", "Pricing"),
    ("/free-vs-pro/", "Free vs Pro"),
    ("/learn/", "Learn"),
    ("/support/", "Support"),
)
FOOTER_GROUPS = (
    ("AdPlaybook", (("/", "Home"), ("/about/", "About"))),
    ("Guides", (("/learn/", "Learn"), ("/for/", "Ads by business"),
                ("/how-to/", "How-to guides"), ("/strategies/", "Ad strategies"),
                ("/specs/", "Ad specs"), ("/vs/", "Comparisons"))),
    ("Tools", (("/tools/ad-size-checker/", "Ad size checker"), ("/check/", "Ad copy checker"))),
    ("Help and legal", (("/support/", "Support"), ("/contact/", "Contact"),
                        ("/privacy/", "Privacy"), ("/terms/", "Terms"),
                        ("mailto:support@adplaybook.app", "support@adplaybook.app"))),
)


def route_for(path):
    relative = path.relative_to(SITE).as_posix()
    return "/" + (relative[:-len("index.html")] if path.name == "index.html" else relative)


def block(name, markup):
    return f"<!-- chrome:begin {name} -->\n{markup}\n<!-- chrome:end {name} -->"


def header(route):
    links = []
    for href, label in NAV_LINKS:
        current = ' aria-current="page"' if route == href else ""
        links.append(f'<a href="{href}"{current}>{label}</a>')
    links = "\n".join(links)
    current = ' aria-current="page"' if route == "/" else ""
    # Inline the site's own mark so it has the same size on every page.
    mark = (SITE / "favicon.svg").read_text(encoding="utf-8").strip().replace("\n", "")
    mark = mark.replace("<svg ", '<svg aria-hidden="true" focusable="false" ', 1)
    return block("header", f"""<header class="nav">
  <div class="wrap nav-in">
    <a class="brand" href="/"{current}>{mark}AdPlaybook</a>
    <nav class="nav-links" aria-label="Main">
{indent(links, "      ")}
    </nav>
    <details class="nav-menu">
      <summary aria-label="Menu">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
      </summary>
      <nav class="nav-menu-panel" aria-label="Main">
{indent(links, "        ")}
      </nav>
    </details>
  </div>
</header>""")


def footer():
    groups = []
    for label, links in FOOTER_GROUPS:
        items = "\n".join(f'        <li><a href="{href}">{name}</a></li>' for href, name in links)
        groups.append(f"""    <div>
      <p>{label}</p>
      <ul>
{items}
      </ul>
    </div>""")
    return block("footer", """<footer>
  <nav class="wrap foot foot-groups" aria-label="Footer">
""" + "\n".join(groups) + """
  </nav>
  <div class="wrap foot kco"><a href="https://kerrandcompanyholdings.com/" rel="nofollow noopener">Made by Kerr &amp; Company</a></div>
</footer>""")


def analytics_head(page, script):
    if not isinstance(script, str) or (script and not STATS_SCRIPT.fullmatch(f"{STATS_ORIGIN}/js/{script}")):
        raise ValueError("analytics.script must be empty or a pa- filename ending in .js.")
    page = ANALYTICS_BLOCK.sub("", page)

    def update_csp(match):
        directives = dict(part.strip().split(maxsplit=1) for part in match[2].split(";") if part.strip())
        for name in ("script-src", "connect-src"):
            if not script and name not in directives:
                continue
            sources = directives.get(name, directives["default-src"]).split()
            sources = [source for source in sources if source != STATS_ORIGIN]
            if script:
                sources = [source for source in sources if source != "'none'"] + [STATS_ORIGIN]
            elif name == "connect-src" and sources == directives["default-src"].split():
                del directives[name]
                continue
            directives[name] = " ".join(sources) or "'none'"
        return match[1] + "; ".join(f"{name} {sources}" for name, sources in directives.items()) + match[3]

    if script or STATS_ORIGIN in page:
        page = CSP.sub(update_csp, page)
    if script:
        tags = ('<!-- analytics:begin -->\n<script src="/plausible-init.js"></script>\n'
                f'<script async src="{STATS_ORIGIN}/js/{script}"></script>\n<!-- analytics:end -->\n')
        page = page.replace("</head>", tags + "</head>", 1)
    return page


def build(page, route):
    page = page.replace('<script defer src="/site-config.js"></script>\n', "")
    page = page.replace('<script defer src="/starter.js"></script>', '<script type="module" src="/starter.js"></script>')
    page = page.replace('<script defer src="/launch-signup.js"></script>\n', "")
    page = page.replace('<!-- home:begin signup-script -->\n<!-- home:end signup-script -->\n', "")
    if route == "/check/":
        page = page.replace('<script type="module" src="/starter.js"></script>\n', "")
    for name, markup in (("header", header(route)), ("footer", footer())):
        start = f"<!-- chrome:begin {name} -->"
        end = f"<!-- chrome:end {name} -->"
        before, _, rest = page.partition(start)
        _, finish, after = rest.partition(end)
        if not finish or page.count(start) != 1 or page.count(end) != 1:
            raise ValueError(f"{route} needs one shared {name} block")
        page = before + markup + after
    if len(re.findall(r'<header\s+class="nav"', page)) != 1 or len(re.findall(r"<footer\b", page)) != 1:
        raise ValueError(f"{route} has extra site chrome")
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report changes without writing")
    args = parser.parse_args()
    changes = []
    try:
        kit = run_path(str(TOOLS / "jsonld.py"))
        starter = SITE / "starter.js"
        source = starter.read_text(encoding="utf-8")
        config_path = SITE / "site-config.js"
        script = kit["load_config"](config_path).get("analytics", {}).get("script", "")
        block = "/* shared-config:begin */\n" + config_path.read_text(encoding="utf-8").rstrip() + "\n/* shared-config:end */"
        updated, count = re.subn(r"/\* shared-config:begin \*/.*?/\* shared-config:end \*/", lambda _: block,
                                 source, flags=re.S)
        if count != 1:
            raise ValueError("starter.js needs one shared config block")
        if updated != source:
            changes.append((starter, updated))
        for path in sorted(SITE.rglob("*.html")):
            original = path.read_text(encoding="utf-8")
            updated = analytics_head(build(original, route_for(path)), script)
            if original != updated:
                changes.append((path, updated))
        if changes and not args.check:
            kit["write_pages"](changes)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    for path, _ in changes:
        print(f"{'Out of date' if args.check else 'Updated'}: {path.relative_to(SITE.parent)}")
    if not changes:
        print("Shared header and footer are up to date.")
    return int(args.check and bool(changes))


if __name__ == "__main__":
    sys.exit(main())
