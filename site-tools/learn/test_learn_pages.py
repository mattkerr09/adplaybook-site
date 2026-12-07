#!/usr/bin/env python3
"""Check the learn pages with Python's standard library."""

import json
import re
import sys
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit


SITE = Path(__file__).resolve().parents[2] / "site"
LEARN = SITE / "learn"
BASE = "https://adplaybook.app"
HOST = urlsplit(BASE).hostname
SLUGS = (
    "free-ai-ad-generator-without-caps",
    "make-facebook-ads-from-website",
    "ad-sizes-tiktok-meta-google-youtube-shorts",
    "pay-once-ai-ad-maker-windows",
    "short-video-ad-from-product-photos",
    "ad-maker-with-traced-copy",
    "local-ai-ad-maker-private-photos",
    "pay-once-ai-ad-maker",
    "ai-ad-generator",
    "ad-design-for-product-ads",
    "ad-creator",
)
SKIPPED = {
    "zeely-alternative",
    "creatify-alternative",
    "canva-grow-alternative",
    "adcreative-ai-alternative",
    "best-ai-ad-maker-small-business",
}
ANSWER_ROUTES = {f"/learn/{slug}/" for slug in SLUGS}
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
BLOCK = set("article div details footer h1 h2 h3 header li main nav p section summary td th".split())
WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
BANNED = re.compile(r"%\s*off|\bcheaper\b|\bonly\s+tool\b|\bno\s+other\b|\bbest\s+|#1\b|draft|facts-pack", re.I)
MONEY = re.compile(
    r"\$\s*(?:\d+(?:[.,]\d+)*|\.\d+)|\bUSD\s*\d+(?:[.,]\d+)*"
    r"|\b\d+(?:[.,]\d+)*\s*(?:USD|dollars?)\b", re.I
)
LOCAL_PATH = re.compile(
    r"file:/|(?<!\w)[a-z]:[\\/]|~/|/(?:Users|home|private|tmp|Volumes|mnt|etc|var/(?:folders|root|tmp))/", re.I
)


def clean(parts):
    return " ".join("".join(parts).split())


@dataclass
class Element:
    tag: str
    attrs: dict
    line: int
    in_main: bool
    in_faq: bool
    hidden: bool
    parent: "Element | None"
    text: list = field(default_factory=list)

    @property
    def value(self):
        return clean(self.text)


class Page(HTMLParser):
    def __init__(self, path, root=SITE):
        super().__init__()
        self.route = "/" + path.parent.relative_to(root).as_posix() + "/"
        self.elements = []
        self.stack = []
        self.body = []
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or "" for key, value in attrs}
        parent = self.stack[-1] if self.stack else None
        in_main = tag == "main" or bool(parent and parent.in_main)
        in_faq = "faq" in attrs.get("class", "").split() or bool(parent and parent.in_faq)
        hidden = "hidden" in attrs or bool(parent and parent.hidden)
        item = Element(tag, attrs, self.getpos()[0], in_main, in_faq, hidden, parent)
        self.elements.append(item)
        if tag in BLOCK and in_main:
            self.body.append(" ")
        if tag not in VOID:
            self.stack.append(item)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            item = self.stack[i]
            if item.tag == tag:
                if tag in BLOCK:
                    if item.in_main:
                        self.body.append(" ")
                    for ancestor in self.stack[:i]:
                        ancestor.text.append(" ")
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self.stack or self.stack[-1].hidden:
            return
        for item in self.stack:
            item.text.append(data)
        if self.stack[-1].in_main and not any(item.tag in {"script", "style", "template"} for item in self.stack):
            self.body.append(data)

    def of_type(self, tag):
        return [item for item in self.elements if item.tag == tag]

    def link_attrs(self):
        for item in self.elements:
            for attr in ("href", "src"):
                if attr in item.attrs:
                    yield item, item.attrs[attr]
            if item.tag == "meta" and (item.attrs.get("property") == "og:image"
                                       or item.attrs.get("name") == "twitter:image"):
                yield item, item.attrs.get("content", "")


def check_metadata(pages, get_values, minimum, maximum):
    errors = []
    seen = {}
    for page in pages:
        values = get_values(page)
        if len(values) != 1 or not minimum <= len(values[0]) <= maximum:
            errors.append(f"{page.route} needs one value of {minimum} to {maximum} characters")
            continue
        value = values[0].casefold()
        if value in seen:
            errors.append(f"{page.route} repeats {seen[value]}")
        seen[value] = page.route
    return errors


def check_faq(page):
    if page.route not in ANSWER_ROUTES:
        return []
    visible = []
    for item in page.of_type("details"):
        if item.hidden or not (item.in_main and item.in_faq):
            continue
        summaries = [summary for summary in page.of_type("summary") if summary.parent is item]
        if len(summaries) != 1 or not summaries[0].value or not item.value.startswith(summaries[0].value):
            return [f"{page.route} has a FAQ without one question"]
        question = summaries[0].value
        visible.append((question, item.value[len(question):].strip()))
    if not 3 <= len(visible) <= 5 or any(not answer for _, answer in visible):
        return [f"{page.route} needs 3 to 5 complete FAQs"]

    try:
        schemas = [
            node
            for script in page.of_type("script") if script.attrs.get("type") == "application/ld+json"
            for node in json.loads(script.value)["@graph"]
            if node["@type"] == "FAQPage"
        ]
        if len(schemas) != 1:
            return [f"{page.route} needs one FAQPage in JSON-LD"]
        questions = schemas[0]["mainEntity"]
        if any(q["@type"] != "Question" or q["acceptedAnswer"]["@type"] != "Answer" for q in questions):
            return [f"{page.route} has invalid Question or Answer markup"]
        structured = [(q["name"], q["acceptedAnswer"]["text"]) for q in questions]
    except (KeyError, TypeError, ValueError):
        return [f"{page.route} has invalid FAQ JSON-LD"]
    if visible != structured:
        return [f"{page.route} has FAQ text that differs from JSON-LD"]
    return []


def check_copy(paths):
    errors = []
    for path in paths:
        try:
            raw = unescape(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as error:
            errors.append(f"{path.relative_to(SITE)}: {error}")
            continue
        copy = unquote(raw)
        # Also check words separated by inline tags.
        plain = re.sub(r"<[^>]+>", " ", copy)
        for expression in (BANNED, MONEY, LOCAL_PATH):
            matches = sorted({match for match in expression.findall(copy + "\n" + plain) if match != "$39"})
            if matches:
                errors.append(f"{path.relative_to(SITE)} contains {', '.join(map(repr, matches))}")
    return errors


def check_links(pages):
    errors = []
    for page in pages:
        for item, link in page.link_attrs():
            label = f"{page.route}:{item.line} {link!r}"
            try:
                url = urlsplit(urljoin(BASE + page.route, link))
            except ValueError:
                errors.append(label)
                continue
            path = unquote(url.path) or "/"
            if any(part.casefold() in SKIPPED for part in path.split("/")):
                errors.append(label)
                continue
            if url.hostname != HOST or url.scheme not in ("http", "https"):
                continue
            target = SITE / path.lstrip("/")
            if target.is_dir():
                target /= "index.html"
            target = target.resolve()
            if not link.strip() or not target.is_relative_to(SITE) or not target.is_file():
                errors.append(label)
            elif url.fragment and path == page.route and not any(
                node.attrs.get("id") == unquote(url.fragment) for node in page.elements
            ):
                errors.append(label)
    return errors


def check_index(pages):
    index = next((page for page in pages if page.route == "/learn/"), None)
    if index is None:
        return ["/learn/ is missing"]
    entries = [item for item in index.of_type("li") if item.in_main
               and item.parent and item.parent.attrs.get("id") == "answers"]
    links = [item.attrs.get("href") for item in index.of_type("a")
             if any(item.parent is entry for entry in entries)]
    counts = [len(links), len(set(links)), len(entries)]
    if counts != [len(SLUGS)] * 3 or set(links) != ANSWER_ROUTES:
        return ["/learn/ needs one list entry for every answer"]
    return []


def main():
    expected = {LEARN / "index.html", *(LEARN / slug / "index.html" for slug in SLUGS)}
    scoped_files = {path for slug in SLUGS for path in (LEARN / slug).rglob("*") if path.is_file()}
    scoped_files.update(path for path in LEARN.glob("*") if path.is_file())
    found = {path for path in scoped_files if path.suffix == ".html"}
    file_errors = [f"missing {p.relative_to(SITE)}" for p in sorted(expected - found)]
    file_errors.extend(f"unexpected {p.relative_to(SITE)}" for p in sorted(found - expected))
    pages = []
    for path in sorted(expected & found):
        try:
            pages.append(Page(path))
        except (OSError, UnicodeError):
            file_errors.append(f"cannot read {path.relative_to(SITE)}")
    answers = [page for page in pages if page.route in ANSWER_ROUTES]
    counts = {page.route: len(WORD.findall(clean(page.body))) for page in answers}
    checks = [
        ("Learn index and eleven answers", file_errors),
        ("One H1 per page", [p.route for p in pages if len(p.of_type("h1")) != 1 or not p.of_type("h1")[0].value]),
        ("Unique titles from 30 to 60 characters",
         check_metadata(pages, lambda p: [item.value for item in p.of_type("title")], 30, 60)),
        ("Unique descriptions from 110 to 160 characters", check_metadata(
            pages, lambda p: [clean([item.attrs.get("content", "")]) for item in p.of_type("meta")
                              if item.attrs.get("name") == "description"], 110, 160)),
        ("Canonical URLs", [p.route for p in pages if [
            item.attrs.get("href") for item in p.of_type("link") if item.attrs.get("rel") == "canonical"
        ] != [BASE + p.route]]),
        ("FAQ questions and answers match JSON-LD", [error for p in answers for error in check_faq(p)]),
        ("Answer bodies from 600 to 1100 words",
         [f"{route} has {count} words" for route, count in counts.items() if not 600 <= count <= 1100]),
        ("Last checked dates", [p.route for p in pages if not any(
            item.in_main and item.attrs.get("datetime") == "2026-11-30" and item.value == "30 November 2026"
            and item.parent and item.parent.value == "Last checked 30 November 2026" for item in p.of_type("time")
        )]),
        ("Learn index links to every answer", check_index(pages)),
        ("Each answer links to two or three sibling answers", [p.route for p in answers if not 2 <= len({
            item.attrs.get("href") for item in p.of_type("a") if item.in_main
        } & (ANSWER_ROUTES - {p.route})) <= 3]),
        ("No banned prices, words or local paths", check_copy(sorted(scoped_files))),
        ("Internal links resolve and skipped rival links are absent", check_links(pages)),
    ]
    for label, errors in checks:
        print(f"FAIL {label}: {', '.join(errors)}" if errors else f"PASS {label}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    sys.exit(main())
