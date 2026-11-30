#!/usr/bin/env python3
"""Check the rebuilt tools against the live originals. Uses Python's standard library."""

from collections import Counter
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urljoin, urlsplit


ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
BASE = "https://adplaybook.app"
PLATFORMS = ("google", "linkedin", "meta", "microsoft-advertising", "pinterest",
             "reddit", "tiktok", "x", "youtube")
ROUTES = ("/check/", "/specs/", *(f"/specs/{name}/" for name in PLATFORMS))
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
OLD_COPY = re.compile(r"\$149\b|\bAPI\s+key\b|\bcampaign\s+app\b", re.I)
LOCAL_PATH = re.compile(
    r"""\bfile:|(?:^|[\s"'(=])(?:[A-Z]:[\\/]|\\\\|~/|/(?:Users|home|tmp|private|var|Volumes|mnt)/)""",
    re.I | re.M,
)


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.h1s = 0
        self.titles = []
        self.descriptions = []
        self.canonicals = []
        self.references = []
        self.sources = set()
        self.dates = set()
        self.tables = []
        self.limits = []
        self.in_body_content = False
        self.active_text = None
        self.visible_text = []
        self.in_script_or_style = False
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        for attr in ("href", "src"):
            if attrs.get(attr):
                self.references.append(attrs[attr])
        if tag in ("main", "article"):
            self.in_body_content = True
        if tag == "a" and self.in_body_content:
            href = attrs.get("href", "")
            if href.startswith(("https://", "http://")):
                self.sources.add(href)
        if tag == "h1":
            self.h1s += 1
        if tag == "title":
            self.active_text = []
        if tag == "meta":
            name = attrs.get("name")
            if name == "description":
                self.descriptions.append(attrs.get("content", ""))
            elif name == "last-modified":
                self.dates.add(attrs.get("content", ""))
            if name == "twitter:image" or attrs.get("property") == "og:image":
                self.references.append(attrs.get("content", ""))
        if tag == "link" and "canonical" in attrs.get("rel", "").split():
            self.canonicals.append(attrs.get("href", ""))
        if tag == "time" and attrs.get("datetime"):
            self.dates.add(attrs["datetime"])
        if tag == "table":
            self.tables.append([])
        if tag == "tr" and self.tables:
            self.tables[-1].append([])
        if tag in ("td", "th") and self.tables and self.tables[-1]:
            self.active_text = []
        if tag == "br" and self.active_text is not None:
            self.active_text.append(" ")
        if tag in ("script", "style"):
            self.in_script_or_style = True
        if tag == "script" and attrs.get("id") == "lim-data" and attrs.get("type") == "application/json":
            self.active_text = []

    def handle_endtag(self, tag):
        if tag in ("main", "article"):
            self.in_body_content = False
        if tag in ("script", "style"):
            self.in_script_or_style = False
        if self.active_text is None:
            return
        value = "".join(self.active_text).strip()
        if tag == "title":
            self.titles.append(value)
        elif tag in ("td", "th"):
            self.tables[-1][-1].append(NUMBER.findall(value))
        elif tag == "script":
            self.limits.append(value)
        else:
            return
        self.active_text = None

    def handle_data(self, text):
        if self.active_text is not None:
            self.active_text.append(text)
        if not self.in_script_or_style:
            self.visible_text.append(text)
            if self.in_body_content:
                self.dates.update(DATE.findall(text))


def load_pages(folder):
    pages, errors = {}, []
    for route in ROUTES:
        path = folder / route.strip("/") / "index.html"
        if path.is_file():
            pages[route] = Page(path)
        else:
            errors.append(route)
    return pages, errors


def check_metadata(pages, attr, low, high):
    values, errors = {}, []
    for route, page in pages.items():
        entries = getattr(page, attr)
        if len(entries) != 1 or not low <= len(entries[0]) <= high:
            errors.append(route)
        else:
            values[route] = entries[0].casefold()
    counts = Counter(values.values())
    errors.extend(f"{route} duplicates another page" for route, value in values.items() if counts[value] > 1)
    return errors


def checker_data(page):
    if page is None or len(page.limits) != 1:
        raise ValueError("expected one inline JSON data block")
    return json.loads(page.limits[0])


def check_limits(originals, pages):
    try:
        before = checker_data(originals.get("/check/"))
        module = (SITE / "check/limits.mjs").read_text(encoding="utf-8")
        after = json.loads(module.split("export default ", 1)[1].rstrip().removesuffix(";"))
        if pages.get("/check/") is None or pages["/check/"].limits:
            return ["the rebuilt checker must use its limits module"]
    except (OSError, IndexError, ValueError) as error:
        return [str(error)]
    return [] if json.dumps(before, sort_keys=True) == json.dumps(after, sort_keys=True) else ["checker data differs"]


def check_links(pages):
    missing = {}
    for route, page in pages.items():
        for href in page.references:
            try:
                url = urlsplit(urljoin(BASE + route, href))
            except ValueError:
                missing.setdefault(href, set()).add(route)
                continue
            if url.hostname != "adplaybook.app" or url.scheme not in ("http", "https"):
                continue
            path = unquote(url.path) or "/"
            target = SITE / path.lstrip("/")
            if path.endswith("/"):
                target /= "index.html"
            if not target.resolve().is_relative_to(SITE) or not target.is_file():
                missing.setdefault(path, set()).add(route)
    return [f"{path} from {', '.join(sorted(routes))}" for path, routes in sorted(missing.items())]


def check_old_copy(pages):
    errors = []
    for folder in ("check", "specs"):
        for path in sorted((SITE / folder).rglob("*")):
            if path.is_file():
                text = unescape(path.read_text(encoding="utf-8"))
                content = re.sub(r"<!-- chrome:begin footer -->.*?<!-- chrome:end footer -->", "", text, flags=re.S)
                if OLD_COPY.search(text) or LOCAL_PATH.search(text) or "strategies/" in content.casefold():
                    errors.append(str(path.relative_to(SITE)))
    for route, page in pages.items():
        if OLD_COPY.search("".join(page.visible_text)):
            errors.append(route)
    return errors


def run_node():
    try:
        run = subprocess.run(
            ["node", "--test", str(Path(__file__).with_name("check.test.mjs"))],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
    except OSError as error:
        return [str(error)]
    return [] if run.returncode == 0 else [f"exit {run.returncode} {' '.join((run.stdout + run.stderr).split())}"]


def main():
    pages, missing = load_pages(SITE)
    originals, missing_originals = load_pages(ROOT)
    comparable = pages.keys() & originals.keys()
    checks = (
        ("All eleven pages exist", missing),
        ("All live originals exist", missing_originals),
        ("One H1 per page", [route for route, page in pages.items() if page.h1s != 1]),
        ("Titles are unique and 30 to 60 characters", check_metadata(pages, "titles", 30, 60)),
        ("Descriptions are unique and 110 to 160 characters", check_metadata(pages, "descriptions", 110, 160)),
        ("Canonicals match page URLs", [route for route, page in pages.items() if page.canonicals != [BASE + route]]),
        ("Numbers match in every specs table cell", [
            route for route in sorted(comparable)
            if route.startswith("/specs/") and pages[route].tables != originals[route].tables
        ]),
        ("Original source links and dates carry over", [
            route for route in sorted(comparable)
            if originals[route].sources - pages[route].sources or originals[route].dates - pages[route].dates
        ]),
        ("Checker limits and flags match the original", check_limits(originals, pages)),
        ("No old product copy or local file paths", check_old_copy(pages)),
        ("All internal links resolve in site/", check_links(pages)),
        ("Checker counting and verdicts pass node --test", run_node()),
    )
    for label, errors in checks:
        if errors:
            print(f"FAIL {label} | {'; '.join(errors)}")
        else:
            print(f"PASS {label}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    raise SystemExit(main())
