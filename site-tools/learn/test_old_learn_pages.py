#!/usr/bin/env python3
"""Check the rebuilt guides against the live Learn pages."""

import re
import sys
from collections import Counter
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

# Isolated mode leaves the script's own directory off the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_learn_pages import (
    ANSWER_ROUTES, BASE, BLOCK, HOST, LEARN, LOCAL_PATH, MONEY, SITE, Page, check_metadata
)

ROOT = SITE.parent
INDEX = "/learn/"
LEGACY_FOLDERS = ("/specs/", "/for/", "/how-to/", "/strategies/")
DROPPED_FOLDERS = ("/vs", "/offline", "/download")
RETIRED_COPY = re.compile(
    r"\$\s*149\b|\bapi[\s-]+keys?\b|\byour\s+own\s+key\b|"
    r"\b(?:nine|9)\s+platforms\b|\bcampaign[\s-]+builder\b|/#get\b", re.I
)
APP_PRICE = re.compile(r"(?:\$\s*|USD\s*)39(?:\.0+)?|39(?:\.0+)?\s*(?:USD|dollars?)", re.I)
DATE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b|"
    r"\b\d{1,2}\s+(?:Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|"
    r"Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)\s+\d{4}\b",
    re.I,
)
COPY_BREAKS = BLOCK | {"br", "caption", "title"}
SENTENCE_BREAK = re.compile(r"""(?<=[.!?])\s+|(?<=[.!?]["'”’])\s+""")


class Guide(Page):
    """Use the shared HTMLParser and keep copy in blocks for sentence checks."""

    def __init__(self, path, root=SITE):
        self.copy = []
        super().__init__(path, root)

    def handle_starttag(self, tag, attrs):
        if tag in COPY_BREAKS:
            self.copy.append("\n")
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in COPY_BREAKS:
            self.copy.append("\n")
        super().handle_endtag(tag)

    def handle_data(self, data):
        super().handle_data(data)
        if not any(item.tag in {"script", "style", "template"} for item in self.stack):
            self.copy.append(data.replace("\n", " "))

    def copy_blocks(self):
        yield from "".join(self.copy).splitlines()
        for item in self.elements:
            for attr in ("alt", "aria-label", "content", "title"):
                if attr in item.attrs:
                    yield item.attrs[attr]


def live_learn_routes():
    sitemap = ElementTree.parse(ROOT / "sitemap.xml")
    paths = [urlsplit(loc.text).path for loc in sitemap.findall(".//{*}loc")]
    return {path for path in paths if path.startswith(INDEX)}


def page_path(root, route):
    return root / route.strip("/") / "index.html"


def inside(item, tag):
    while item.parent:
        item = item.parent
        if item.tag == tag:
            return True
    return False


def table_cells(page):
    return [(item.tag, item.value) for item in page.elements if item.tag in {"th", "td"}]


def source_links(page):
    return Counter(
        (item.attrs["href"], item.value) for item in page.of_type("a")
        if inside(item, "article") and "href" in item.attrs
        and not inside(item, "nav") and item.attrs["href"] != INDEX
    )


def dates(page):
    time_tags = Counter((item.attrs.get("datetime"), item.value) for item in page.of_type("time"))
    written_dates = Counter(date for item in page.of_type("article") for date in DATE.findall(item.value))
    return time_tags, written_dates


def check_retired_copy(page):
    raw = page_path(SITE, page.route).read_text(encoding="utf-8")
    copy = unquote(unescape(raw)) + "\n" + " ".join(page.copy_blocks())
    matches = {match for pattern in (RETIRED_COPY, LOCAL_PATH) for match in pattern.findall(copy)}
    return [f"{page.route} contains {match!r}" for match in sorted(matches)]


def price_sentences(page):
    for block in page.copy_blocks():
        for sentence in SENTENCE_BREAK.split(" ".join(block.split())):
            if any(not APP_PRICE.fullmatch(amount) for amount in MONEY.findall(sentence)):
                yield sentence


def check_index(index, routes):
    if index is None:
        return [INDEX]
    entries = [item for item in index.of_type("li") if item.in_main
               and item.parent and item.parent.attrs.get("id") == "guides"]
    links = [item.attrs.get("href") for item in index.of_type("a")
             if any(item.parent is entry for entry in entries)]
    headings = [item.value for item in index.of_type("h2") if item.in_main]
    if headings != ["Answers", "Guides"] or len(entries) != len(routes) or Counter(links) != Counter(routes):
        return ["/learn/ needs one list entry per guide under Guides"]
    return []


def resolves(root, path):
    target = (root / path.lstrip("/")).resolve()
    if target.is_dir():
        target = (target / "index.html").resolve()
    return target.is_relative_to(root) and target.is_file()


def check_links(page, original):
    carried = set()
    if original is not None:
        carried = {urlsplit(href).path for href, _ in source_links(original)
                   if href == "/check/" or href.startswith(LEGACY_FOLDERS)}
    errors = []
    for item, href in page.link_attrs():
        label = f"{page.route}:{item.line} {href!r}"
        try:
            url = urlsplit(urljoin(BASE + page.route, href))
        except ValueError:
            errors.append(label)
            continue
        if url.scheme not in ("http", "https") or url.hostname != HOST:
            continue
        path = unquote(url.path) or "/"
        dropped = original is not None and any(path.rstrip("/") == folder or path.startswith(folder + "/")
                                               for folder in DROPPED_FOLDERS)
        if not href.strip() or dropped:
            errors.append(label)
        elif path != "/" and not resolves(SITE, path) and not (path in carried and resolves(ROOT, path)):
            errors.append(label)
        elif url.fragment and path == page.route and not any(
            element.attrs.get("id") == unquote(url.fragment) for element in page.elements
        ):
            errors.append(label)
    return errors


def main():
    live_routes = live_learn_routes()
    guide_routes = live_routes - {INDEX}
    expected = {page_path(SITE, route) for route in live_routes | ANSWER_ROUTES | {INDEX}}
    found = set(LEARN.rglob("*.html"))
    file_errors = [f"missing {path.relative_to(SITE)}" for path in sorted(expected - found)]
    file_errors.extend(f"unexpected {path.relative_to(SITE)}" for path in sorted(found - expected))
    if INDEX not in live_routes or len(guide_routes) != 14 or guide_routes & ANSWER_ROUTES:
        file_errors.append("the root sitemap needs the Learn index and fourteen guide URLs")

    pages = {}
    originals = {}
    for path in sorted(expected & found):
        page = Guide(path)
        pages[page.route] = page
    for route in sorted(guide_routes):
        path = page_path(ROOT, route)
        if path.is_file():
            originals[route] = Guide(path, ROOT)
        else:
            file_errors.append(f"missing live original {route}")
    pairs = [(page, originals[route]) for route, page in pages.items() if route in originals]

    checks = [
        ("Live Learn URLs and all twenty-five pages exist", file_errors),
        ("One H1 per page", [p.route for p in pages.values()
                             if len(p.of_type("h1")) != 1 or not p.of_type("h1")[0].value]),
        ("Unique titles from 30 to 60 characters",
         check_metadata(pages.values(), lambda p: [item.value for item in p.of_type("title")], 30, 60)),
        ("Unique descriptions from 110 to 160 characters", check_metadata(
            pages.values(), lambda p: [item.attrs.get("content", "").strip() for item in p.of_type("meta")
                                       if item.attrs.get("name") == "description"], 110, 160)),
        ("Canonical URLs", [p.route for p in pages.values() if [
            item.attrs.get("href") for item in p.of_type("link") if item.attrs.get("rel") == "canonical"
        ] != [BASE + p.route]]),
        ("Original table wording and numbers", [p.route for p, old in pairs if table_cells(p) != table_cells(old)]),
        ("Original source links", [p.route for p, old in pairs if source_links(old) - source_links(p)]),
        ("Original dates", [p.route for p, old in pairs if dates(p) != dates(old)]),
        ("No retired product terms or local paths", [error for p, _ in pairs for error in check_retired_copy(p)]),
        ("Other dollar amounts occur only in original sentences", [
            f"{p.route} contains {sentence!r}" for p, old in pairs
            for sentence in sorted(set(price_sentences(p)) - set(price_sentences(old)))
        ]),
        ("Internal links resolve or carry over from the live guides", [
            error for route, p in pages.items() for error in check_links(p, originals.get(route))
        ]),
        ("Learn index links to every guide", check_index(pages.get(INDEX), guide_routes)),
    ]
    for label, errors in checks:
        print(f"FAIL {label}: {', '.join(errors)}" if errors else f"PASS {label}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    sys.exit(main())
