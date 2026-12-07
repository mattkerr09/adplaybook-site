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
  <div class="wrap foot kco"><a href="https://kerrandcompanyholdings.com/" rel="noopener">Made by Kerr &amp; Company</a></div>
</footer>""")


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
        starter = SITE / "starter.js"
        source = starter.read_text(encoding="utf-8")
        config = (SITE / "site-config.js").read_text(encoding="utf-8")
        block = "/* shared-config:begin */\n" + config.rstrip() + "\n/* shared-config:end */"
        updated, count = re.subn(r"/\* shared-config:begin \*/.*?/\* shared-config:end \*/", lambda _: block,
                                 source, flags=re.S)
        if count != 1:
            raise ValueError("starter.js needs one shared config block")
        if updated != source:
            changes.append((starter, updated))
        for path in sorted(SITE.rglob("*.html")):
            original = path.read_text(encoding="utf-8")
            updated = build(original, route_for(path))
            if original != updated:
                changes.append((path, updated))
        if changes and not args.check:
            run_path(str(TOOLS / "jsonld.py"))["write_pages"](changes)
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
