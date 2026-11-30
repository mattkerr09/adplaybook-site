#!/usr/bin/env python3
"""Check the built pages and assets for the AdPlaybook launch."""

import json
import re
import struct
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree


SITE = Path(__file__).resolve().parents[1] / "site"
BASE = "https://adplaybook.app"
HOST = urlsplit(BASE).hostname
NOINDEX = {"/404.html", "/buy/", "/thank-you/"}
LAUNCH_PAGES = NOINDEX | {
    "/about/", "/download/", "/free-vs-pro/", "/pricing/",
    "/privacy/", "/support/", "/terms/", "/tools/ad-size-checker/",
}
VOID_TAGS = set("area base br col embed hr img input link meta param source track wbr".split())
BLOCK_TAGS = set("article div dd details dl dt footer h1 h2 h3 header li main nav p section summary td th".split())
INSTALLER = re.compile(r"\.(?:dmg|pkg|exe|msi|msix(?:bundle)?|appx(?:bundle)?|appinstaller|"
                       r"appimage|deb|rpm|zip|7z|tar(?:\.gz)?|tgz)$", re.I)
BANNED = re.compile(r"\b(?:verified|fact[-\u2010\u2011\s]+checked|guaranteed|Zeely|Creatify|"
                    r"AdCreative|Canva|Pencil|Predis|Adobe)\b|\b\d+(?:\.\d+)?\s*(?:%|percent)\s*off\b", re.I)
MONEY = re.compile(r"\$\s*\d+(?:[.,]\d+)*|\b\d+(?:[.,]\d+)*\s*(?:USD|dollars?)\b|\bUSD\s*\d+(?:[.,]\d+)*", re.I)
MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
         r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
DATE = rf"\b(?:20\d{{2}}|\d{{1,2}}[/-]\d{{1,2}}|{MONTH}\.?\s+\d{{1,2}}|\d{{1,2}}\s+{MONTH}|(?:in|on|by|this|next)\s+{MONTH})\b"
RELEASE = r"\b(?:releas(?:e|es|ed|ing)|launch(?:es|ed|ing)?|goes on sale|(?:out|available|coming) (?:on|in|by|this|next))\b"


@dataclass
class Element:
    tag: str
    attrs: dict
    line: int
    text: list = field(default_factory=list)
    in_crumbs: bool = False

    @property
    def value(self):
        return "".join(self.text).strip()


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.path = path
        relative = path.relative_to(SITE).as_posix()
        self.route = "/" + (relative[:-len("index.html")] if path.name == "index.html" else relative)
        self.elements = []
        self.open = []
        self.copy = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        item = Element(tag, {k: v or "" for k, v in attrs}, self.getpos()[0])
        item.in_crumbs = bool(self.open and self.open[-1].in_crumbs) or (
            tag == "nav" and item.attrs.get("aria-label", "").lower() == "breadcrumb"
        )
        self.elements.append(item)
        if tag in BLOCK_TAGS:
            self.copy.append("\0")
        if tag not in VOID_TAGS:
            self.open.append(item)

    def handle_endtag(self, tag):
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i].tag == tag:
                del self.open[i:]
                break
        if tag in BLOCK_TAGS:
            self.copy.append("\0")

    def handle_data(self, data):
        for item in self.open:
            item.text.append(data)
        if not any(item.tag in {"script", "style", "title"} or "data-checked" in item.attrs
                   for item in self.open):
            self.copy.append(data)

    def with_tag(self, tag):
        return [item for item in self.elements if item.tag == tag]

    def meta(self, name):
        return [item.attrs.get("content", "") for item in self.with_tag("meta")
                if name in (item.attrs.get("name"), item.attrs.get("property"))]

    def links(self, rel):
        return [item.attrs.get("href", "") for item in self.with_tag("link")
                if rel in item.attrs.get("rel", "").split()]

    @property
    def visible_copy(self):
        return "".join(self.copy)

    @property
    def public_fields(self):
        return [self.visible_copy, *(item.value for item in self.with_tag("title")),
                *self.meta("description"), *self.meta("og:title"), *self.meta("og:description"),
                *self.meta("og:image:alt"), *self.meta("twitter:title"), *self.meta("twitter:description")]


def references(page):
    for item in page.elements:
        for key in ("href", "src"):
            if key in item.attrs:
                yield item, key, item.attrs[key]
        if item.tag == "meta" and (
            item.attrs.get("property") in {"og:image", "og:image:url", "og:image:secure_url"}
            or item.attrs.get("name") == "twitter:image"
        ):
            yield item, "content", item.attrs.get("content", "")


def check_links(pages):
    errors = []
    for page in pages:
        for item, key, value in references(page):
            label = f"{page.route}:{item.line} {key}={value!r}"
            try:
                url = urlsplit(urljoin(BASE + page.route, value))
            except ValueError:
                errors.append(label)
                continue
            if url.hostname != HOST or url.scheme not in {"http", "https"}:
                continue
            path = unquote(url.path) or "/"
            if path == "/":
                brand = "brand" in item.attrs.get("class", "").split()
                if not (value and key == "href" and item.tag == "a" and (brand or item.in_crumbs)
                        and not url.query and not url.fragment):
                    errors.append(label)
                continue
            target = (SITE / path.lstrip("/")).resolve()
            if target.is_dir() and path.endswith("/"):
                target = (target / "index.html").resolve()
            if not value.strip() or not target.is_relative_to(SITE) or not target.is_file():
                errors.append(label)
    return errors


def check_heads(pages):
    errors = sorted(LAUNCH_PAGES - {page.route for page in pages})
    for page in pages:
        titles = page.with_tag("title")
        headings = page.with_tag("h1")
        descriptions = page.meta("description")
        if len(headings) != 1 or not headings[0].value:
            errors.append(f"{page.route} needs one H1")
        if len(titles) != 1 or not titles[0].value:
            errors.append(f"{page.route} needs one title")
        if len(descriptions) != 1 or not 50 <= len(descriptions[0].strip()) <= 160:
            errors.append(f"{page.route} needs a 50 to 160 character description")
        if page.links("canonical") != [BASE + page.route]:
            errors.append(f"{page.route} needs its own canonical URL")
        social = {
            "og:type": "website",
            "og:url": BASE + page.route,
            "og:site_name": "AdPlaybook",
            "og:title": titles[0].value if titles else "",
            "og:image": BASE + "/og.png",
            "og:image:width": "1200",
            "og:image:height": "630",
            "twitter:card": "summary_large_image",
            "twitter:title": titles[0].value if titles else "",
            "twitter:image": BASE + "/og.png",
        }
        for key, value in social.items():
            if page.meta(key) != [value]:
                errors.append(f"{page.route} needs the correct {key}")
        for key in ("og:description", "og:image:alt", "twitter:description"):
            values = page.meta(key)
            if len(values) != 1 or not values[0].strip():
                errors.append(f"{page.route} needs {key}")
        schemas = [item.value for item in page.with_tag("script")
                   if item.attrs.get("type") == "application/ld+json"]
        if not schemas:
            errors.append(f"{page.route} needs JSON-LD")
        for schema in schemas:
            try:
                data = json.loads(schema)
            except json.JSONDecodeError:
                errors.append(f"{page.route} has invalid JSON-LD")
                continue
            if not isinstance(data, dict) or data.get("@context") != "https://schema.org" or not data.get("@graph"):
                errors.append(f"{page.route} needs a schema.org graph")
    return errors


def check_sitemap(pages):
    expected = {BASE + page.route for page in pages if page.route not in NOINDEX}
    errors = []
    try:
        tree = ElementTree.parse(SITE / "sitemap.xml")
        urls = [item.text for item in tree.findall("{*}url/{*}loc")]
    except (OSError, ElementTree.ParseError) as error:
        return [str(error)]
    for page in pages:
        noindex = any(re.search(r"\bnoindex\b", value, re.I) for value in page.meta("robots"))
        if noindex != (page.route in NOINDEX):
            errors.append(f"{page.route} has the wrong robots setting")
    if len(urls) != len(set(urls)) or set(urls) != expected:
        errors.append("sitemap entries do not match the indexable pages")
    return errors


def check_release_copy(pages):
    errors = []
    for page in pages:
        for item, _, value in references(page):
            try:
                path = unquote(urlsplit(urljoin(BASE + page.route, value)).path)
            except ValueError:
                continue  # The link check reports malformed URLs.
            if ("/dl/" in path.lower() or INSTALLER.search(path)
                    or {"download", "data-dl", "data-store"} & item.attrs.keys()):
                errors.append(f"{page.route}:{item.line} has a download link")
            if ((item.tag == "a" and not value.startswith("#") and re.match(r"^/buy(?:/|$)", path, re.I))
                    or "data-buy" in item.attrs):
                errors.append(f"{page.route}:{item.line} has a buy link")
        for item in page.elements:
            if item.tag in {"s", "strike", "del"} and MONEY.search(item.value):
                errors.append(f"{page.route}:{item.line} has a crossed-out price")
            if "line-through" in item.attrs.get("style", "").lower() and MONEY.search(item.value):
                errors.append(f"{page.route}:{item.line} has a crossed-out price")
            if item.tag == "script" and item.attrs.get("type") == "application/ld+json" and re.search(
                r'"(?:releaseDate|availabilityStarts)"\s*:', item.value
            ):
                errors.append(f"{page.route}:{item.line} has a release date in JSON-LD")
        for copy in page.public_fields:
            match = BANNED.search(copy)
            if match:
                errors.append(f"{page.route} contains {match[0]!r}")
            if any(re.search(RELEASE, sentence, re.I) and re.search(DATE, sentence, re.I)
                   for sentence in re.split(r"[!?\x00]|\.\s+", copy)):
                errors.append(f"{page.route} names a release date")
    return errors


def check_launch_forms(pages):
    errors = []
    for page in pages:
        if page.route not in {"/buy/", "/download/", "/pricing/"}:
            continue
        forms = page.with_tag("form")
        buttons = page.with_tag("button")
        if (len(forms) != 1 or forms[0].attrs.get("id") != "sub-form"
                or len(buttons) != 1 or buttons[0].attrs.get("type") != "submit"):
            errors.append(f"{page.route} needs the launch signup as its only button")
    return errors


def check_prices(pages):
    config = (SITE / "site-config.js").read_text(encoding="utf-8")
    price = json.loads(config.split("/* config:begin */")[1].split("/* config:end */")[0])["price"]
    keys = {"price.regular": price["regular"], "price_now": price["regular"],
            "price.regular_line": price["regular_line"], "price_line": price["regular_line"]}
    errors = []
    for page in pages:
        if any(value != "$39" for copy in page.public_fields for value in MONEY.findall(copy)):
            errors.append(f"{page.route} has a price other than $39")
        stamped = [item for item in page.elements if item.attrs.get("data-cfg") in keys]
        if any(item.value != keys[item.attrs["data-cfg"]] for item in stamped):
            errors.append(f"{page.route} has a stale price from the config")
        if len(MONEY.findall(page.visible_copy)) != sum(len(MONEY.findall(item.value)) for item in stamped):
            errors.append(f"{page.route} has a price without data-cfg")
        if page.route == "/pricing/" and not stamped:
            errors.append(f"{page.route} is missing its config price")
    return errors


def check_png(name, size):
    try:
        with (SITE / name).open("rb") as image:
            header = image.read(24)
    except OSError as error:
        return [str(error)]
    if header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or len(header) != 24:
        return ["invalid PNG header"]
    actual = struct.unpack(">II", header[16:24])
    return [] if actual == size else [f"found {actual[0]} x {actual[1]}"]


def main():
    pages = [Page(path) for path in sorted(SITE.rglob("*.html"))]
    checks = [
        ("Internal links and assets", check_links(pages)),
        ("Page headings, social tags and JSON-LD", check_heads(pages)),
        ("Robots directives and sitemap", check_sitemap(pages)),
        ("Pre-release links and copy", check_release_copy(pages)),
        ("Launch signup forms", check_launch_forms(pages)),
        ("Config prices", check_prices(pages)),
        ("og.png is 1200 x 630", check_png("og.png", (1200, 630))),
        ("icon-192.png is 192 x 192", check_png("icon-192.png", (192, 192))),
    ]
    for name, errors in checks:
        print(f"FAIL {name}: {', '.join(dict.fromkeys(errors))}" if errors else f"PASS {name}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    sys.exit(main())
