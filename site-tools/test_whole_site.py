#!/usr/bin/env python3
"""Check the merged AdPlaybook site without a server or third-party packages."""

from collections import Counter, deque
from datetime import date
from html import unescape
import json
from pathlib import Path
import re
from runpy import run_path
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree


TOOLS = Path(__file__).resolve().parent
LAUNCH = run_path(str(TOOLS / "test_launch_pages.py"))
SITE, BASE, HOST = (LAUNCH[key] for key in ("SITE", "BASE", "HOST"))
RIVALS = json.loads((TOOLS / "vs/rivals.json").read_text(encoding="utf-8"))
NOINDEX = LAUNCH["NOINDEX"]
STATS_SCRIPT = run_path(str(TOOLS / "build_chrome.py"))["STATS_SCRIPT"]
SUPPORT = "support@adplaybook.app"
KEY_STEPS = ("On the Make ads screen, find AdPlaybook Pro, paste the key into "
             "the License key box and click Turn on Pro.")
REFUND = "you can ask for a refund within 30 days of purchase"
WORDING = re.compile(
    r"\b(?:licenc\w*|recognis\w*|notaris\w*|organis(?:e[ds]?|ing|ation\w*|er[s]?)|"
    r"optimis(?:e[ds]?|ing|ation\w*|er[s]?)|behaviour\w*|colour\w*|authoris\w*|"
    r"favour\w*|catalogue\w*|enquir\w*|offence\w*|backwards|"
    r"unlock\w*|seamless\w*|elevat\w*|game[\s-]+chang\w*|supercharg\w*|"
    r"revolutioni[sz]\w*|revolutionary|effortless\w*|empower\w*|leverag\w*|"
    r"cutting[\s-]+edge|streamlin\w*|unleash\w*|activat\w*\s+Pro|best)\b"
    r"|[\u2013\u2014]|\bnot\s+just\b[^.!?\x00]*?\bbut\b|#1\b", re.I
)
URL = re.compile(r"""https?://[^\s\x00"'<>]+|(?<![\w/])/(?:[\w.-]+/)+[\w./-]*""", re.I)
LOCAL_PATH = re.compile(
    r"""\bfile:(?:/{1,3}|[a-z]:)|(?<![\w:])(?:[a-z]:[\\/](?=\w)|~/(?=\w|\.)|\\\\[\w.-]+\\"""
    r"""|/(?:Applications|Users|Volumes|private|tmp|var|etc|opt|mnt)/|/home/[^/\s"'<>]+/)""", re.I
)
EVIDENCE_FILE = re.compile(
    r"\b[\w.-]*(?:evidence|facts?[-_ ]?pack)[\w.-]*\.(?:md|txt|json|ya?ml|csv|pdf|html|png|jpe?g)\b", re.I
)
PLACEHOLDER = re.compile(r"\b(?:TODO|lorem)\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)
USD = re.compile(r"(?:\bUS\s*)?\$\s*\d+(?:[.,]\d+)*|\bUSD\s*\d+(?:[.,]\d+)*"
                 r"|\b\d+(?:[.,]\d+)*\s*(?:USD|dollars?)\b", re.I)
NUMBERS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(), range(13)))
COUNT = r"(\d+|" + "|".join(NUMBERS) + r")"
COMPUTERS = re.compile(rf"\b{COUNT}\s+(?:computers|devices|machines|PCs|Macs)\b", re.I)
PLATFORM_COUNT = re.compile(rf"\b{COUNT}\s+(?:(?:ad|major|supported)\s+)?platforms\b", re.I)
PLATFORMS = re.compile(r"\b(?:Meta|TikTok|Google(?: Ads)?|YouTube(?: Shorts)?|LinkedIn|Pinterest|"
                       r"Reddit|Snapchat|Microsoft(?: Advertising)?|Bing|Amazon)\b", re.I)
PLATFORM_LIST = {"meta", "tiktok", "google", "youtube shorts"}
APP_PLATFORMS = re.compile(r"\b(?:makes? (?:[\w-]+ ){0,6}ads|exports? (?:[\w-]+ ){0,4}ads|"
                           r"supports?)(?:\s+sized)?(?:\s+for|\s+to)?\s+(.+)", re.I)
PLATFORM_LIST_END = re.compile(r"\s+only\b|,\s+(?:which\b|and\s+\w+\s+ads\s+need\b)", re.I)
SECONDS = re.compile(r"\b\d+(?:(?:\s*,\s*|\s*,?\s+(?:and|or|to)\s+)\d+)*"
                     r"(?:\s+|-)(?:seconds?|secs?)\b", re.I)
REFUND_DURATION = re.compile(rf"\b{COUNT}[- ](?:days?|weeks?|months?|years?)\b", re.I)
OUT_NOW = re.compile(r"\b(?:available\s+now|now\s+available|already\s+(?:out|released)|"
                     r"has\s+(?:shipped|launched|been\s+released)|is\s+(?:out|released)|"
                     r"download\s+(?:the\s+app|AdPlaybook)\s+now|buy\s+(?:AdPlaybook\s+)?Pro\s+now)\b", re.I)
WRONG_OS = re.compile(r"\b(?:Mac[- ]only|Windows[- ]only|(?:supports?|available (?:on|for)|runs? on)"
                      r"\s+(?:Linux|Android|iOS|Chromebooks?)|Windows\s+(?:x86|arm64))\b", re.I)
REQUIREMENT_SECTIONS = {"/download/": "what-you-need", "/support/": "system-requirements"}
WINDOWS_VERSIONS = (
    "Windows 10 (version 1709 or later) or Windows 11, the versions Microsoft lists for the "
    "WebView2 Runtime that AdPlaybook needs. We are confirming AdPlaybook itself on a real Windows PC."
)
RELEASED_WINDOWS_VERSIONS = "Microsoft lists Windows 10 version 1709 or later and Windows 11 for the WebView2 Runtime."
WINDOWS_VERSION = re.compile(r"\bWindows[\s®-]+(?:version\s+)?(?!(?:32|64)[ -]bit\b)"
                             r"['’]?(?:\d+|XP|Vista|NT|ME|Millennium|Server)\b", re.I)
WEBVIEW_SOURCE = "https://learn.microsoft.com/en-us/microsoft-edge/webview2/"
WEBVIEW_CITATION = "Microsoft's list, read 30 November 2026"
MODEL_SIZE = re.compile(r"\b1[.,]8\d*\s*(?:GB|gigabytes?)\b", re.I)
MAC_SIZE = re.compile(r"\b36[03]\s*(?:MB|megabytes?)\b", re.I)
MEMORY = r"\b(?:RAM|memory|VRAM)\b"
MEMORY_AMOUNT = r"\b\d+(?:[.,]\d+)?\s*(?:[kmg]i?b|kilobytes?|megabytes?|gigabytes?)\b"
MEMORY_FIGURE = re.compile(rf"{MEMORY}.{{0,40}}{MEMORY_AMOUNT}|{MEMORY_AMOUNT}.{{0,40}}{MEMORY}", re.I)
SPEED_FIGURE = re.compile(
    rf"\b{COUNT}(?:\.\d+)?\s*(?:[kmg]hz|fps|tokens (?:per second|/s))\b"
    rf"|\b{COUNT}(?:\.\d+)?\s*[x×]\s+(?:faster|slower)\b"
    rf"|\b(?:in|within|under|takes?)\s+(?:(?:about|only|less than)\s+)?{COUNT}(?:\.\d+)?"
    r"\s*(?:ms|milliseconds?|seconds?|secs?|minutes?|mins?|hours?)\b", re.I
)
REMOTE_IMPORT = re.compile(
    r"""(?:@import\s*(?:url\(\s*)?['"]?|\b(?:import|export)\s*(?:\(\s*|[^;'"]*?\bfrom\s*)?['"])"""
    r"""((?:https?:)?//[^\s"'()]+)""", re.I
)


def normalized(value):
    return " ".join(value.split())


class Page(LAUNCH["Page"]):
    def __init__(self, path):
        self.quote_spans = []
        self.price_spans = []
        self.requirement_rows = []
        self.requirement_links = []
        self.marked = []
        super().__init__(path)
        self.ids = {item.attrs["id"] for item in self.elements if "id" in item.attrs}
        self.ids.update(item.attrs["name"] for item in self.with_tag("a") if "name" in item.attrs)

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        item = self.elements[-1]
        if tag == "q" or (tag == "td" and "data-rival-price" in item.attrs):
            self.marked.append((item, len(self.copy)))
        section_id = REQUIREMENT_SECTIONS.get(self.route)
        if tag in {"dd", "a"} and section_id and any(el.attrs.get("id") == section_id for el in self.open):
            if tag == "dd":
                self.marked.append((item, len(self.copy)))
            elif self.marked and self.marked[-1][0].tag == "dd":
                self.requirement_links.append((self.marked[-1][0], item))

    def handle_endtag(self, tag):
        if self.marked and self.open and self.open[-1] is self.marked[-1][0] and tag == self.open[-1].tag:
            item, start = self.marked.pop()
            spans = {"q": self.quote_spans, "td": self.price_spans, "dd": self.requirement_rows}[tag]
            spans.append((item, start, len(self.copy)))
        super().handle_endtag(tag)

    @property
    def indexable(self):
        return self.route not in NOINDEX and not any(
            {"none", "noindex"}.intersection(re.split(r"[,\s]+", value.casefold())) for value in self.meta("robots")
        )

    @property
    def rival(self):
        slug = self.route.removeprefix("/vs/").rstrip("/")
        return RIVALS.get(slug, {}) if self.route.startswith("/vs/") else {}


def sitemap_urls(path):
    return [item.text for item in ElementTree.parse(path).findall("{*}url/{*}loc")]


def live_paths(pages):
    paths = [urlsplit(url).path for url in sitemap_urls(SITE.parent / "sitemap.xml")]
    errors = [] if len(paths) == len(set(paths)) == 58 else ["root sitemap must list 58 distinct paths"]
    return errors + sorted(set(paths) - {page.route for page in pages})


def chrome():
    result = subprocess.run(
        [sys.executable, "-I", str(TOOLS / "build_chrome.py"), "--check"], capture_output=True, text=True
    )
    return (result.stdout + result.stderr).splitlines() if result.returncode else []


def references(page):
    yield from LAUNCH["references"](page)
    for item in page.elements:
        for key in ("action", "formaction", "poster", "cite", "srcset", "imagesrcset"):
            if key not in item.attrs:
                continue
            value = item.attrs[key]
            if key in ("srcset", "imagesrcset") and not value.startswith("data:"):
                for candidate in value.split(","):
                    parts = candidate.split()
                    yield item, key, parts[0] if parts else ""
            else:
                yield item, key, value
        if item.tag == "object" and "data" in item.attrs:
            yield item, "data", item.attrs["data"]


def links_and_edges(pages):
    page_by_path = {page.path: page for page in pages}
    edges = {page.route: set() for page in pages}
    errors = []
    for page in pages:
        for item, key, value in references(page):
            label = f"{page.route}:{item.line} {key}={value!r}"
            try:
                url = urlsplit(urljoin(BASE + page.route, value))
                if url.hostname != HOST or url.scheme not in {"http", "https"}:
                    continue
                path = (SITE / unquote(url.path).lstrip("/")).resolve()
                if path.is_dir():
                    path = (path / "index.html").resolve()
            except ValueError:
                errors.append(label)
                continue
            target = page_by_path.get(path)
            if not value.strip() or not path.is_relative_to(SITE) or not path.is_file():
                errors.append(label)
            elif target and url.fragment and unquote(url.fragment) not in target.ids:
                errors.append(f"{label} has no matching anchor")
            elif target and key == "href" and item.tag == "a":
                edges[page.route].add(target.route)
    return errors, edges


def unreachable(edges, released):
    reached = {"/"}
    queue = deque([("/", 0)])
    while queue:
        route, clicks = queue.popleft()
        if clicks == 3:
            continue
        for target in sorted(edges.get(route, set()) - reached):
            reached.add(target)
            queue.append((target, clicks + 1))
    unlinked = set() if released else {"/buy/", "/dl/"}
    return sorted(edges.keys() - reached - unlinked)


def crawl_files(pages):
    entries = ElementTree.parse(SITE / "sitemap.xml").findall("{*}url")
    urls = [item.findtext("{*}loc", "") for item in entries]
    expected = {BASE + page.route for page in pages if page.indexable}
    errors = sorted(set(urls) ^ expected)
    errors.extend(f"duplicate {url}" for url, count in Counter(urls).items() if count > 1)
    for item in entries:
        try:
            date.fromisoformat(item.findtext("{*}lastmod", ""))
        except ValueError:
            errors.append(f"invalid lastmod for {item.findtext('{*}loc')}")
    return errors


def crawl_sections(pages, llms):
    routes = {"/", "/tools/ad-size-checker/"} | {
        page.route for page in pages if page.indexable and page.route.count("/") == 2
    }
    _, found, section = llms.partition("\n## Sections\n")
    lines = section.strip().splitlines()
    links = re.findall(r"^- \[[^\]\n]+\]\(" + re.escape(BASE) + r"(/[^\s)]*)\) [^\n]+$", section, re.M)
    errors = sorted(routes ^ set(links))
    if not found or len(links) != len(lines) or len(set(links)) != len(links):
        errors.append("llms.txt needs one line per indexable section")
    robots = (SITE / "robots.txt").read_text(encoding="utf-8").splitlines()
    if [line for line in robots if line and not line.startswith("#")] != [
        "User-agent: *", "Allow: /", f"Sitemap: {BASE}/sitemap.xml"
    ]:
        errors.append("robots.txt needs to allow crawling and point to the sitemap")
    return errors


def metadata(pages):
    errors = []
    titles, descriptions, canonicals = {}, {}, {}
    for page in pages:
        h1s = page.with_tag("h1")
        if len(h1s) != 1 or not h1s[0].value:
            errors.append(f"{page.route} needs one H1")
        for name, values, low, high, seen in (
            ("title", [item.value for item in page.with_tag("title")], 30, 60, titles),
            ("description", page.meta("description"), 110, 160, descriptions),
        ):
            if len(values) != 1 or not low <= len(normalized(values[0])) <= high:
                errors.append(f"{page.route} needs one {name} from {low} to {high} characters")
            else:
                value = normalized(values[0]).casefold()
                if value in seen:
                    errors.append(f"{page.route} repeats the {name} on {seen[value]}")
                seen[value] = page.route
        links = page.links("canonical")
        if (links or page.indexable) and links != [BASE + page.route]:
            errors.append(f"{page.route} needs its own canonical")
        for link in links:
            if link in canonicals:
                errors.append(f"{page.route} repeats the canonical on {canonicals[link]}")
            canonicals[link] = page.route
    return errors


def json_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for member in value.values():
            yield from json_strings(member)
    elif isinstance(value, list):
        for member in value:
            yield from json_strings(member)


def public_fields(page):
    for item in page.elements:
        if item.tag == "title":
            yield item.value
        if item.tag == "meta":
            yield item.attrs.get("content", "")
        if item.tag == "script" and item.attrs.get("type") == "application/ld+json":
            yield from json_strings(json.loads(item.value))
        for key in ("alt", "title", "aria-label", "aria-description", "placeholder"):
            if key in item.attrs:
                yield item.attrs[key]
        if item.tag == "input" and item.attrs.get("type") in {"button", "submit", "reset"}:
            yield item.attrs.get("value", "")


def schema_objects(value, parent=None):
    if isinstance(value, dict):
        yield value, parent
        for member in value.values():
            yield from schema_objects(member, value)
    elif isinstance(value, list):
        for member in value:
            yield from schema_objects(member, parent)


def schema_facts(page, config, released):
    for item in page.with_tag("script"):
        if item.attrs.get("type") != "application/ld+json":
            continue
        for data, parent in schema_objects(json.loads(item.value)):
            kinds = data.get("@type")
            kinds = kinds if isinstance(kinds, list) else [kinds]
            offer = "Offer" in kinds or "AggregateOffer" in kinds
            checker = (page.route == "/tools/ad-size-checker/" and parent
                       and parent.get("@type") == "WebApplication" and parent.get("name") == "Ad size checker"
                       and data == {"@type": "Offer", "price": "0", "priceCurrency": "USD"})
            app_offer = (released and page.route in {"/", "/download/", "/pricing/"}
                         and parent and parent.get("@type") == "SoftwareApplication"
                         and parent.get("name") == config["app"]["name"]
                         and parent.get("softwareVersion") == config["app"].get("version")
                         and data.get("@type") == "Offer" and data.get("priceCurrency") == "USD"
                         and (data.get("name"), data.get("price")) in {
                             ("Free", "0"), ("Pro", config["price"]["regular_amount"]),
                         })
            if (offer and not (checker or app_offer)) or {"releaseDate", "availabilityStarts"} & data.keys():
                yield f"{page.route} advertises a product offer or release date in JSON-LD"


def without_spans(page, spans):
    copy = page.copy[:]
    for _, start, end in spans:
        copy[start:end] = [" "] * (end - start)
    return "".join(copy)


# A platform's own button label, quoted in a q that cites the guide it was read from. Each entry is
# one exact label on one page (the app records it in backend/adkit/platforms/linkedin.json).
PLATFORM_LABELS = {
    ("/specs/linkedin/", "https://learn.microsoft.com/en-us/linkedin/marketing/integrations/ads/"
                         "account-structure/create-and-manage-creatives"): {"Unlock Full Document"},
}


def wording(pages, llms):
    errors = []
    exempt = []
    for page in pages:
        # Only verbatim quotes from this page's rival, in a q citing its saved source.
        quotes = [span for span in page.quote_spans
                  if span[0].attrs.get("cite") == page.rival.get("pricing_url")
                  and span[0].value in {plan["quote"] for plan in page.rival.get("plans", [])}]
        quotes += [span for span in page.quote_spans
                   if span[0].value in PLATFORM_LABELS.get((page.route, span[0].attrs.get("cite")), ())]
        exempt.extend(f"{page.route}:{item.line}" for item, _, _ in quotes)
        try:
            fields = [without_spans(page, quotes), *public_fields(page)]
        except json.JSONDecodeError:
            errors.append(f"{page.route} has invalid JSON-LD")
            continue
        for value in fields:
            match = WORDING.search(URL.sub(" ", unescape(value)))
            if match:
                errors.append(f"{page.route} contains {match[0]!r}")
    if match := WORDING.search(URL.sub(" ", llms)):
        errors.append(f"/llms.txt contains {match[0]!r}")
    return errors, exempt


def count_value(value):
    return int(value) if value.isdecimal() else NUMBERS[value.casefold()]


def fact_copy(route, fields, released):
    errors = []
    for value in fields:
        value = unescape(value)
        for match in USD.finditer(value):
            if match[0] != "$39" or not re.match(r"\s+once\b", value[match.end():], re.I):
                errors.append(f"{route} has a conflicting price {match[0]!r}")
        for email in EMAIL.findall(value):
            if email != SUPPORT:
                errors.append(f"{route} has a conflicting support email {email!r}")
        for sentence in re.split(r"\x00|(?<=[.!?])\s+|\n", value):
            sentence = normalized(sentence)
            lower = sentence.casefold()
            for label, pattern, expected in (("computer limit", COMPUTERS, 3),
                                             ("platform count", PLATFORM_COUNT, 4)):
                for match in pattern.finditer(sentence):
                    if label == "platform count" and (
                        route in {"/check/", "/specs/"} or
                        (route.startswith(("/learn/", "/how-to/")) and "adplaybook" not in lower)
                    ):
                        continue
                    if count_value(match[1]) != expected:
                        errors.append(f"{route} has a conflicting {label}: {match[0]!r}")
            if "refund" in lower and REFUND_DURATION.search(sentence):
                terms_summary = lower == "adplaybook pro is a one-time purchase with a 30-day refund period."
                if REFUND not in lower and not terms_summary:
                    errors.append(f"{route} has a conflicting refund period: {sentence!r}")
            if re.search(r"\b(?:no refunds?|non[- ]?refundable)\b", sentence, re.I):
                errors.append(f"{route} has conflicting refund terms: {sentence!r}")
            if not released and OUT_NOW.search(sentence) and (route in LAUNCH["LAUNCH_PAGES"] | {"/", "/llms.txt"}
                                             or re.search(r"\b(?:adplaybook|pro|the app)\b", sentence, re.I)):
                errors.append(f"{route} has a conflicting release claim: {sentence!r}")
            if WRONG_OS.search(sentence) or any(
                version != "14" for version in re.findall(r"\bmacOS\s+(\d+)", sentence, re.I)
            ):
                errors.append(f"{route} has conflicting system requirements: {sentence!r}")
            if (route in {"/", "/llms.txt"} or re.search(
                r"\b(?:adplaybook|pro|the app|export lengths|video lengths are)\b", sentence, re.I
            )):
                if match := APP_PLATFORMS.search(sentence):
                    names = PLATFORM_LIST_END.split(match[1], maxsplit=1)[0]
                    platforms = {name.casefold().removesuffix(" ads") for name in PLATFORMS.findall(names)}
                    if platforms and platforms != PLATFORM_LIST:
                        errors.append(f"{route} has a conflicting platform list: {sentence!r}")
                for match in SECONDS.finditer(sentence):
                    lengths = set(map(int, re.findall(r"\d+", match[0])))
                    if (not lengths <= {6, 10, 15} or len(lengths) == 2 or " to " in match[0]):
                        errors.append(f"{route} has conflicting export lengths: {match[0]!r}")
    return errors


def facts(pages, llms, cfg, released):
    expected = (
        (isinstance(cfg["app"].get("released"), bool), "release flag"),
        (cfg["app"]["os"] == "macOS 14 or later on Apple silicon, Windows x64", "operating systems"),
        (cfg["price"]["regular"] == "$39" and cfg["price"]["regular_amount"] == "39"
         and cfg["price"]["regular_line"] == "$39 once" and not cfg["price"]["sale"], "price"),
        (cfg["price"]["refund_days"] == "30", "refund period"),
        (cfg["site"]["support_email"] == SUPPORT, "support address"),
    )
    errors = [f"site-config.js has a conflicting {name}" for valid, name in expected if not valid]
    for page in pages:
        plans = {plan["name"]: plan for plan in page.rival.get("plans", [])}
        prices = []
        for span in page.price_spans:
            item, _, _ = span
            plan = plans.get(item.attrs["data-rival-price"])
            text = plan["price"] + ("Sale price" if plan.get("sale_on_read_date") else "") if plan else None
            if item.value == text:
                prices.append(span)
            else:
                errors.append(f"{page.route}:{item.line} has a conflicting rival price")
        try:
            errors.extend(fact_copy(page.route, [without_spans(page, prices), *public_fields(page),
                                                 *(item.attrs.get("href", "") for item in page.with_tag("a")
                                                   if item.attrs.get("href", "").startswith("mailto:"))], released))
            errors.extend(schema_facts(page, cfg, released))
        except json.JSONDecodeError:
            continue  # The wording check reports invalid JSON-LD.
        if page.route in {"/free-vs-pro/", "/pricing/", "/support/", "/thank-you/"}:
            if KEY_STEPS not in normalized(page.visible_copy):
                errors.append(f"{page.route} needs the shared key instructions")
    return errors + fact_copy("/llms.txt", [llms], released)


def requirement_copy(route, fields, *, support_answer=False):
    errors = []
    for value in fields:
        for block in unescape(value).split("\0"):
            for sentence in re.split(r"(?<=[.!?])\s+", normalized(block)):
                if WINDOWS_VERSION.search(sentence):
                    errors.append(f"{route} names a Windows version outside the cited wording: {sentence!r}")
                if re.search(r"\bIntel\b", sentence, re.I) and sentence != "There is no Intel build.":
                    errors.append(f"{route} has a conflicting Intel statement: {sentence!r}")
                if (MAC_SIZE.search(sentence) and route != "/download/") or (
                    MODEL_SIZE.search(sentence) and route != "/download/" and not support_answer
                ):
                    errors.append(f"{route} gives a download size outside the requirements: {sentence!r}")
                if MEMORY_FIGURE.search(sentence) or (SPEED_FIGURE.search(sentence) and (
                    route in LAUNCH["LAUNCH_PAGES"] | {"/", "/llms.txt"}
                    or re.search(r"\b(?:AdPlaybook|the app)\b", sentence, re.I)
                )):
                    errors.append(f"{route} gives an unmeasured memory or speed figure: {sentence!r}")
    return errors


def system_requirements(pages, llms, released):
    errors = requirement_copy("/llms.txt", [llms])
    windows_versions = RELEASED_WINDOWS_VERSIONS if released else WINDOWS_VERSIONS
    for page in pages:
        if page.route == "/download/" and any(
            name not in normalized(page.visible_copy) for name in ("Apple silicon", "macOS 14", "WebView2")
        ):
            errors.append("/download/ needs Apple silicon, macOS 14 and WebView2")
        windows_rows = 0
        for row, _, _ in page.requirement_rows:
            copy = normalized(row.value)
            before, claim, after = copy.partition(windows_versions)
            if row.attrs.get("id") == "windows-requirements" and claim and (
                not before or before.endswith(". ")
            ) and (not after or after.startswith(" ")):
                windows_rows += 1
                if not any(parent is row and normalized(link.value) == WEBVIEW_CITATION
                           and link.attrs.get("href") == WEBVIEW_SOURCE
                           and "noopener" in link.attrs.get("rel", "").split()
                           for parent, link in page.requirement_links):
                    errors.append(f"{page.route} needs the dated Microsoft link in the Windows row")
                copy = before + after
            errors.extend(requirement_copy(page.route, [copy], support_answer=page.route == "/support/"))
        if page.route in REQUIREMENT_SECTIONS and windows_rows != 1:
            errors.append(f"{page.route} needs one Windows row with the approved wording")
        fields = [without_spans(page, page.requirement_rows)]
        try:
            fields.extend(public_fields(page))
        except json.JSONDecodeError:
            pass  # The wording check reports invalid JSON-LD.
        errors.extend(requirement_copy(page.route, fields))
    return errors


def clean_files():
    errors = []
    for path in sorted(SITE.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        try:
            copy = data.decode("utf-8")
        except UnicodeDecodeError:
            # Inspect plain strings in binary metadata without joining unrelated bytes.
            copy = "\n".join(part.decode("ascii") for part in re.findall(rb"[ -~]{6,}", data))
        copy = unquote(unescape(copy))
        for pattern in (LOCAL_PATH, EVIDENCE_FILE, PLACEHOLDER):
            if match := pattern.search(copy):
                errors.append(f"{path.relative_to(SITE)} contains {match[0]!r}")
    return errors


def images(pages):
    return [f"{page.route}:{item.line}" for page in pages for item in page.with_tag("img")
            if "alt" not in item.attrs or any(not re.fullmatch(r"[1-9]\d*", item.attrs.get(key, "").strip())
                                               for key in ("width", "height"))]


def remote_loads(pages):
    errors = []

    def check(value, route, allow_stats=False):
        try:
            url = urlsplit(urljoin(BASE + route, value))
            same_origin = url.scheme == "https" and url.hostname == HOST and url.port in (None, 443)
            if not same_origin and not (allow_stats and STATS_SCRIPT.fullmatch(value)):
                errors.append(f"{route} loads {value!r}")
        except ValueError:
            errors.append(f"{route} has an invalid resource URL {value!r}")

    for page in pages:
        for item, key, value in references(page):
            resource = (item.tag == "script" and key == "src") or (
                item.tag == "link" and key == "href" and
                ("stylesheet" in item.attrs.get("rel", "").casefold().split() or
                 "modulepreload" in item.attrs.get("rel", "").casefold().split() or
                 item.attrs.get("as") in {"script", "style"})
            )
            if resource:
                check(value, page.route, allow_stats=item.tag == "script")
        for item in page.elements:
            if item.tag == "style" or (item.tag == "script" and item.attrs.get("type", "") in {"module", ""}):
                for value in REMOTE_IMPORT.findall(item.value):
                    check(value, page.route)
    for path in sorted(SITE.rglob("*")):
        if path.suffix in {".css", ".js", ".mjs"}:
            route = "/" + path.relative_to(SITE).as_posix()
            for value in REMOTE_IMPORT.findall(path.read_text(encoding="utf-8")):
                check(value, route)
    return errors


def main():
    pages = [Page(path) for path in sorted(SITE.rglob("*.html"))]
    llms = (SITE / "llms.txt").read_text(encoding="utf-8")
    links, edges = links_and_edges(pages)
    words, exemptions = wording(pages, llms)
    quote_note = ", ".join(exemptions) if exemptions else "no rival quotes rendered"
    config = run_path(str(TOOLS / "jsonld.py"))["load_config"](SITE / "site-config.js")
    released = config["app"].get("released") is True
    checks = [
        ("All 58 live paths exist under site/", live_paths(pages)),
        ("Every page uses the generated header and footer", chrome()),
        ("All internal page links and assets resolve", links),
        ("Linked pages are within three clicks of Home", unreachable(edges, released)),
        ("Sitemap lists exactly the indexable pages", crawl_files(pages)),
        ("llms.txt lists every section and robots.txt allows crawling", crawl_sections(pages, llms)),
        ("Unique titles, descriptions and canonicals with one H1 per page", metadata(pages)),
        (f"Visible text, metadata, alt text and JSON-LD meet the wording rules ({quote_note})", words),
        ("AdPlaybook facts match the release state", facts(pages, llms, config, released)),
        ("System requirements use only the supported facts and placements", system_requirements(pages, llms, released)),
        ("No local paths, evidence file names or placeholders", clean_files()),
        ("Images have alt text and positive dimensions", images(pages)),
        ("Scripts and stylesheets use approved origins", remote_loads(pages)),
    ]
    for name, errors in checks:
        detail = " | ".join(dict.fromkeys(errors))
        print(f"FAIL {name}: {detail}" if errors else f"PASS {name}")
    return int(any(errors for _, errors in checks))


if __name__ == "__main__":
    sys.exit(main())
