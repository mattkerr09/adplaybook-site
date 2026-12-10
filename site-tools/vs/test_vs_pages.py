#!/usr/bin/env python3
"""Check the generated comparison pages with the Python standard library."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
from runpy import run_path
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit


HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1] / "site"
BASE = "https://adplaybook.app"
SLUGS = ("zeely", "creatify", "adcreative-ai", "canva")
ROUTES = ("/vs/", *(f"/vs/{slug}/" for slug in SLUGS))
BANNED = re.compile(
    r"\b(?:limited|expensive|worse|lacks|cheaper|save|was|best|only|percent|user counts?|reviews?|ratings?)\b"
    r"|#1\b|%",
    re.I,
)
DOLLARS = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")
PageReader = run_path(str(HERE.parent / "jsonld.py"))["PageReader"]


class Page(PageReader):
    def __init__(self, path):
        super().__init__()
        self.tags = defaultdict(list)
        self.anchors = []
        self.scripts = []
        self.titles = []
        self.copy = []
        self.annual = []
        self.prices = []
        self.capture = None
        self.html = path.read_text(encoding="utf-8")
        self.feed(self.html)
        self.close()

    def handle_starttag(self, tag, attributes):
        super().handle_starttag(tag, attributes)
        attrs = dict(attributes)
        self.tags[tag].append(attrs)
        if tag in ("a", "title", "script", "style", "td"):
            self.capture = (tag, attrs, [])
        if tag == "br":
            self.copy.append(" ")

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if not self.capture or tag != self.capture[0]:
            return
        _, attrs, chunks = self.capture
        value = "".join(chunks)
        if tag == "a":
            self.anchors.append((attrs, " ".join(value.split())))
        elif tag == "title":
            self.titles.append(" ".join(value.split()))
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self.scripts.append(value)
        elif "data-rival-price" in attrs:
            self.prices.append((attrs["data-rival-price"], value))
        elif "data-rival-annual" in attrs:
            self.annual.append((attrs["data-rival-annual"], value))
        self.capture = None

    def handle_data(self, value):
        super().handle_data(value)
        if self.capture:
            self.capture[2].append(value)
            if self.capture[0] in ("script", "style"):
                return
        self.copy.append(value)

    def descriptions(self):
        return [a.get("content", "") for a in self.tags["meta"] if a.get("name") == "description"]


def check_metadata(entries, low, high):
    values = {route: value[0].casefold() for route, value in entries.items() if len(value) == 1}
    counts = Counter(values.values())
    return [
        route for route, value in entries.items()
        if len(value) != 1 or not low <= len(value[0]) <= high or counts[values[route]] != 1
    ]


def check_prices(page, plans):
    expected = {amount for plan in plans for amount in DOLLARS.findall(plan["price"])}
    visible = set(DOLLARS.findall("".join(page.copy)))
    actual = visible | set(DOLLARS.findall(page.html))
    allowed = expected | {"39"}
    return visible == actual == allowed


def check_annual_math(page, plans):
    if [name for name, _ in page.annual] != [plan["name"] for plan in plans]:
        return False
    for (_, math), plan in zip(page.annual, plans):
        match = re.fullmatch(r"(From )?([\d,.]+) × 12 = ([\d,.]+)", math)
        amount = Decimal(DOLLARS.findall(plan["price"])[0].replace(",", "")) if plan["price"] != "Free" else Decimal(0)
        if (not match or bool(match[1]) != plan["price"].startswith("From ")
                or Decimal(match[2].replace(",", "")) != amount
                or Decimal(match[3].replace(",", "")) != amount * 12):
            return False
    return True


def check_source(page, rival):
    day = date.fromisoformat(rival["read_at"][:10])
    label = f"Read on {day.day} {day:%B %Y}"
    source_links = [(a, text) for a, text in page.anchors if a.get("href") == rival["pricing_url"]]
    return (
        any(text == label for _, text in source_links)
        and all(a.get("rel", "").split() == ["nofollow", "noopener"] for a, _ in source_links)
        and any(a.get("datetime") == day.isoformat() for a in page.tags["time"])
    )


def check_copy(page):
    values = ["".join(page.copy), *page.descriptions()]
    for entries in page.tags.values():
        for attrs in entries:
            values.extend(attrs[key] for key in ("title", "aria-label", "alt") if attrs.get(key))
            if attrs.get("property", "").startswith("og:") or attrs.get("name", "").startswith("twitter:"):
                values.append(attrs.get("content", ""))
    return all(not BANNED.search(value) for value in values)


def check_faq(page):
    try:
        blocks = [json.loads(value) for value in page.scripts]
        nodes = [node for block in blocks for node in block.get("@graph", [block])]
        faq_nodes = [node for node in nodes if node["@type"] == "FAQPage"]
        if len(faq_nodes) != 1:
            return False
        schema = [(q["name"], q["acceptedAnswer"]["text"]) for q in faq_nodes[0]["mainEntity"]]
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return len(page.faq) >= 4 and all(q and a for q, a in page.faq) and schema == page.faq


def check_links(pages):
    errors = []
    ids_by_path = {}
    for route, page in pages.items():
        hrefs = {
            attrs[key]
            for entries in page.tags.values()
            for attrs in entries
            for key in ("href", "src")
            if attrs.get(key)
        }
        for href in sorted(hrefs):
            url = urlsplit(urljoin(BASE + route, href))
            if url.hostname != "adplaybook.app" or url.scheme not in ("http", "https"):
                continue
            path = unquote(url.path) or "/"
            target = SITE / path.lstrip("/")
            if target.is_dir():
                target /= "index.html"
            if not target.resolve().is_relative_to(SITE) or not target.is_file():
                errors.append(f"{route} links to {href}")
            elif url.fragment:
                if target not in ids_by_path:
                    ids_by_path[target] = {
                        attrs["id"]
                        for entries in Page(target).tags.values()
                        for attrs in entries
                        if "id" in attrs
                    }
                if unquote(url.fragment) not in ids_by_path[target]:
                    errors.append(f"{route} links to {href}")
    return errors


def check_ship_date(rivals, day):
    stale = [entry["name"] for entry in rivals.values() if entry["read_at"][:10] != day]
    run = subprocess.run(
        [sys.executable, "-I", str(HERE / "build_vs.py"), "--ship-date", day],
        capture_output=True, text=True, check=False,
    )
    if run.returncode != int(bool(stale)) or any(f"{name}:" not in run.stdout for name in stale):
        return [f"exit {run.returncode}. {' '.join((run.stdout + run.stderr).split())}"]
    return []


def main():
    rivals = json.loads((HERE / "rivals.json").read_text(encoding="utf-8"))
    pages = {}
    missing = []
    for route in ROUTES:
        path = SITE / route.strip("/") / "index.html"
        if path.is_file():
            pages[route] = Page(path)
        else:
            missing.append(route)
    comparisons = {
        f"/vs/{slug}/": (pages[f"/vs/{slug}/"], rivals[slug])
        for slug in SLUGS if f"/vs/{slug}/" in pages and slug in rivals
    }
    checks = [
        ("Five comparison pages exist", missing),
        ("Pricing data has the four expected rivals", sorted(set(rivals) ^ set(SLUGS))),
        ("One H1 per page", [route for route, page in pages.items() if len(page.tags["h1"]) != 1]),
        ("Titles are unique and 30 to 60 characters", check_metadata(
            {route: page.titles for route, page in pages.items()}, 30, 60
        )),
        ("Descriptions are unique and 110 to 160 characters", check_metadata(
            {route: page.descriptions() for route, page in pages.items()}, 110, 160
        )),
        ("Canonicals match page URLs", [
            route for route, page in pages.items()
            if [a.get("href") for a in page.tags["link"] if a.get("rel") == "canonical"] != [BASE + route]
        ]),
        ("Every asking price and the Pro price appear, with no other dollar amounts", [
            route for route, (page, rival) in comparisons.items() if not check_prices(page, rival["plans"])
        ]),
        ("Rival read dates link to the sources with nofollow noopener", [
            route for route, (page, rival) in comparisons.items() if not check_source(page, rival)
        ]),
        ("Quotes are at most 12 words", [
            f'{rival["name"]} {plan["name"]}' for rival in rivals.values() for plan in rival["plans"]
            if not 1 <= len(plan.get("quote", "").split()) <= 12
        ]),
        ("Promotional rate labels match the read and no prices are struck out", [
            route for route, (page, rival) in comparisons.items()
            if page.prices != [(plan["name"], plan["price"]
                                + ("Promotional rate" if plan.get("sale_on_read_date") else ""))
                               for plan in rival["plans"]]
            or any(page.tags[tag] for tag in ("s", "strike", "del"))
        ]),
        ("Twelve-month examples match the dated listed prices", [
            route for route, (page, rival) in comparisons.items() if not check_annual_math(page, rival["plans"])
        ]),
        ("Page copy avoids banned wording", [route for route, page in pages.items() if not check_copy(page)]),
        ("No img tags", [route for route, page in pages.items() if page.tags["img"]]),
        ("At least four visible questions and answers match the FAQ JSON-LD", [
            route for route, page in pages.items() if not check_faq(page)
        ]),
        ("All internal links resolve in site/", check_links(pages)),
    ]
    # Keep the original dates in the test while allowing later reads to be data changes.
    read_days = {rival["read_at"][:10] for rival in rivals.values()}
    ship_days = read_days | {"2026-11-30", "2026-12-01"}
    if read_days:
        ship_days.add((date.fromisoformat(max(read_days)) + timedelta(days=1)).isoformat())
    for day in sorted(ship_days):
        checks.append((f"Ship date check for {day}", check_ship_date(rivals, day)))

    for label, errors in checks:
        if errors:
            print(f"FAIL {label} | {', '.join(errors)}")
        else:
            print(f"PASS {label}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    raise SystemExit(main())
