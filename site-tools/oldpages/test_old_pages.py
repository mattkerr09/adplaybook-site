#!/usr/bin/env python3
"""Check that the rebuilt guide pages preserve their URLs and guide data."""

from collections import Counter
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
ORIGIN = "https://adplaybook.app"
HOST = urlsplit(ORIGIN).hostname
SECTIONS = {"for", "how-to", "strategies", "contact", "offline"}
CARRIED_OVER = {
    "/learn/audience-floors-by-platform/",
    "/learn/what-an-unsubstantiated-claim-costs/",
    "/specs/",
    "/specs/linkedin/",
    "/specs/meta/",
}
OLD_COPY = re.compile(
    r"\$149\b|\b(?:API key|your own key|nine platforms|9 platforms|campaign builder|Download for)\b",
    re.IGNORECASE,
)
LOCAL_FILE = re.compile(
    r"\bfile:(?:/{1,3}|[a-z]:)|(?<![\w:])(?:[a-z]:[\\/]|~/|\\\\[\w.-]+\\"
    r"|/(?:Applications|Users|home|Volumes|private|tmp|var|etc|opt|mnt)/)",
    re.IGNORECASE,
)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
DOLLARS = re.compile(r"\$\s*(\d+(?:,\d{3})*(?:\.\d+)?)")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
TEXT_BLOCKS = {"address", "blockquote", "br", "dd", "div", "dt", "footer", "h1", "h2",
               "h3", "head", "header", "hr", "li", "main", "meta", "nav", "p", "section",
               "td", "th", "title"}


def normalized(text):
    return " ".join(text.split())


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__(convert_charrefs=True)
        self.raw = path.read_text(encoding="utf-8")
        self.titles = []
        self.descriptions = []
        self.canonicals = []
        self.links = []
        self.ids = set()
        self.h1_count = 0
        self.tables = []
        self.text = []
        self.ignored = None
        self.title = None
        self.cell = None
        self.feed(self.raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in TEXT_BLOCKS:
            self.text.append("\n")
        if tag in {"script", "style"}:
            self.ignored = tag
        if tag == "title":
            self.title = []
        if tag == "h1":
            self.h1_count += 1
        if tag == "meta":
            name = (attrs.get("name") or attrs.get("property") or "").lower()
            content = attrs.get("content") or ""
            if name == "description":
                self.descriptions.append(normalized(content))
            if name in {"description", "og:title", "og:description", "twitter:title", "twitter:description"}:
                self.text.extend((content, "\n"))
        if tag == "link" and "canonical" in (attrs.get("rel") or "").lower().split():
            self.canonicals.append(attrs.get("href"))
        if tag == "a" and attrs.get("href") is not None:
            self.links.append((attrs["href"], (attrs.get("class") or "").split()))
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.ids.add(attrs["name"])
        if tag == "table":
            self.tables.append([])
        if tag in {"td", "th"} and self.tables:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in TEXT_BLOCKS:
            self.text.append("\n")
        if tag == self.ignored:
            self.ignored = None
        if tag == "title" and self.title is not None:
            self.titles.append(normalized("".join(self.title)))
            self.title = None
        if tag in {"td", "th"} and self.cell is not None:
            self.tables[-1].append(normalized("".join(self.cell)))
            self.cell = None

    def handle_data(self, data):
        if self.ignored is None:
            # Newlines in the source may wrap an otherwise unchanged sentence.
            self.text.append(data.replace("\n", " "))
        if self.title is not None:
            self.title.append(data)
        if self.cell is not None:
            self.cell.append(data)

    def sentences(self):
        for block in "".join(self.text).splitlines():
            if block.strip():
                yield from SENTENCE_END.split(normalized(block))


def result(label, problems):
    details = " | ".join(problems)
    print(f"{'FAIL' if problems else 'PASS'} {label}" + (f" ({details})" if details else ""))
    return not problems


def metadata_problems(pages, field, minimum, maximum):
    issues = []
    seen = {}
    for path, page in pages.items():
        values = getattr(page, field)
        if len(values) != 1 or not minimum <= len(values[0]) <= maximum:
            issues.append(f"{path} needs one {minimum} to {maximum} character value")
            continue
        key = values[0].casefold()
        if key in seen:
            issues.append(f"{seen[key]} and {path} repeat {values[0]!r}")
        else:
            seen[key] = path
    return issues


def page_file(folder, path):
    path = folder / path.lstrip("/")
    return path / "index.html" if path.is_dir() else path


def table_numbers(tables):
    return Counter(number for table in tables for cell in table for number in NUMBER.findall(cell))


def check_table_numbers(pages, originals):
    issues = []
    for path, page in pages.items():
        source_tables = originals[path].tables
        if path == "/offline/":
            # This one table describes retired models and needs to be removed with the old app.
            if any(table[:3] == ["Model", "Download", "Memory needed"] for table in page.tables):
                issues.append(f"{path} still shows the retired model table")
            source_tables = [
                table for table in source_tables
                if table[:3] != ["Model", "Download", "Memory needed"]
            ]
        missing = table_numbers(source_tables) - table_numbers(page.tables)
        if missing:
            issues.append(f"{path} missing table numbers {', '.join(missing.elements())}")
    return issues


def check_dollars(pages, originals):
    issues = []
    for path, page in pages.items():
        original_sentences = set(originals[path].sentences())
        for sentence in page.sentences():
            for match in DOLLARS.finditer(sentence):
                if Decimal(match[1].replace(",", "")) != Decimal(39) and sentence not in original_sentences:
                    issues.append(f"{path} has a new sentence with {match[0]}: {sentence}")
    return issues


def check_links(pages, live_paths):
    issues = []
    targets = {}
    for path, page in pages.items():
        for href, classes in page.links:
            try:
                link = urlsplit(urljoin(ORIGIN + path, href))
            except ValueError:
                issues.append(f"{path} has an invalid URL {href!r}")
                continue
            if link.scheme not in {"http", "https"} or link.hostname != HOST:
                continue
            target = unquote(link.path)
            fragment = unquote(link.fragment)
            file = page_file(SITE, target)
            if not file.resolve().is_relative_to(SITE):
                issues.append(f"{path} links outside site/ to {href}")
                continue
            if not file.is_file():
                if target in CARRIED_OVER and page_file(ROOT, target).is_file():
                    continue
                # The required launch nav already links to the home page. This branch
                # has the live home page, and site/index.html is outside this job.
                if href == "/" and "brand" in classes and "/" in live_paths and (ROOT / "index.html").is_file():
                    continue
                issues.append(f"{path} links to missing {href}")
            elif fragment:
                if target == path:
                    ids = page.ids
                else:
                    if file not in targets:
                        targets[file] = Page(file).ids
                    ids = targets[file]
                if fragment not in ids:
                    issues.append(f"{path} links to missing anchor {href}")
    return issues


def main():
    live_paths = [
        urlsplit(element.text).path
        for element in ElementTree.parse(ROOT / "sitemap.xml").iterfind(".//{*}loc")
    ]
    paths = [path for path in live_paths if path.split("/")[1] in SECTIONS]
    sitemap_issues = []
    if len(set(paths)) != 28:
        sitemap_issues.append(f"expected 28 distinct URLs, found {len(set(paths))}")
    sitemap_issues.extend(f"{path} is listed more than once" for path, count in Counter(paths).items() if count > 1)
    originals = {}
    pages = {}
    for path in paths:
        original = page_file(ROOT, path)
        rebuilt = page_file(SITE, path)
        if not original.is_file():
            sitemap_issues.append(f"{path} has no live file")
        if not rebuilt.is_file():
            sitemap_issues.append(f"{path} has no rebuilt file")
        if original.is_file() and rebuilt.is_file():
            originals[path] = Page(original)
            pages[path] = Page(rebuilt)

    old_copy = []
    local_files = []
    for path, page in pages.items():
        decoded = unquote(unescape(page.raw))
        terms = sorted(set(OLD_COPY.findall(decoded + "\n" + "".join(page.text))))
        if terms:
            old_copy.append(f"{path}: {', '.join(terms)}")
        match = LOCAL_FILE.search(decoded + "\n" + "".join(page.text))
        if match:
            local_files.append(f"{path}: {match[0]}")
    checks = [
        result("28 live sitemap paths under site/", sitemap_issues),
        result("One H1 per page", [path for path, page in pages.items() if page.h1_count != 1]),
        result("Unique titles, 30 to 60 characters", metadata_problems(pages, "titles", 30, 60)),
        result("Unique descriptions, 110 to 160 characters", metadata_problems(pages, "descriptions", 110, 160)),
        result("Matching canonicals", [path for path, page in pages.items() if page.canonicals != [ORIGIN + path]]),
        result("Guide table numbers retained and retired model table removed", check_table_numbers(pages, originals)),
        result("No retired product wording", old_copy),
        result("No local file paths", local_files),
        result("Dollar amounts other than $39 use original sentences", check_dollars(pages, originals)),
        result("Internal links resolve, with the carried-over targets and shared home link", check_links(pages, live_paths)),
    ]
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
