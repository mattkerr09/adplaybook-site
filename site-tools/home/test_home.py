#!/usr/bin/env python3
"""Check the built AdPlaybook home page with the Python standard library."""

from copy import deepcopy
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit


BUILDER = Path(__file__).with_name("build_home.py")
HOME_BUILD = runpy.run_path(str(BUILDER))
SITE, HOME, KIT = (HOME_BUILD[key] for key in ("SITE", "HOME", "KIT"))
LAUNCH = runpy.run_path(str(SITE.parent / "site-tools/test_launch_pages.py"))
Page, references = LAUNCH["Page"], LAUNCH["references"]
CANONICAL = "https://adplaybook.app/"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def schema_nodes(page):
    nodes = []
    for item in page.with_tag("script"):
        if item.attrs.get("type") == "application/ld+json":
            nodes.extend(json.loads(item.value)["@graph"])
    return nodes


def check_faq(page, text):
    reader = KIT["PageReader"]()
    reader.feed(text)
    reader.close()
    faqs = [node for node in schema_nodes(page) if node["@type"] == "FAQPage"]
    require(len(faqs) == 1, "expected one FAQPage graph")
    entries = [(item["name"], item["acceptedAnswer"]["text"]) for item in faqs[0]["mainEntity"]]
    require(6 <= len(reader.faq) <= 10 and all(q and a for q, a in reader.faq),
            "expected six to ten visible questions and answers")
    require(entries == reader.faq, "the schema and visible questions or answers differ")


def check_sizes(page, specs):
    placements = specs["pictures"] + specs["videos"]
    sizes = {tuple(row["rules"]["pixels"]["value"]) for row in placements if "pixels" in row["rules"]}
    pictures = {tuple(row["rules"]["pixels"]["value"]) for row in specs["pictures"] if "pixels" in row["rules"]}
    shown = {(int(w), int(h)) for w, h in re.findall(r"\b(\d+)\s*[×x]\s*(\d+)\b", page.visible_copy)}
    require(pictures <= shown <= sizes,
            f"missing picture sizes {sorted(pictures - shown)} or unknown sizes {sorted(shown - sizes)}")

    ratio_pattern = r"\b\d+(?:\.\d+)?:\d+\b"
    ratios = {row["rules"]["ratio"]["value"] for row in placements if "ratio" in row["rules"]}
    for row in placements:
        ratios.update(re.findall(ratio_pattern, row["name"]))
    shown_ratios = set(re.findall(ratio_pattern, page.visible_copy))
    require(shown_ratios <= ratios, f"unknown ratios {sorted(shown_ratios - ratios)}")


def check_lengths(page, specs):
    # Match both individual lengths and lists such as “6, 10, and 15 seconds”.
    pattern = r"\b\d+(?:\s*,\s*\d+)*(?:\s*,?\s+(?:and|or)\s+\d+)?\s*(?:-\s*)?seconds?\b"
    seconds = {int(n) for item in re.findall(pattern, page.visible_copy, re.I) for n in re.findall(r"\d+", item)}
    require(seconds == set(specs["exportLengths"]) == {6, 10, 15}, f"unexpected video lengths {sorted(seconds)}")


def check_build():
    result = subprocess.run([sys.executable, "-I", str(BUILDER), "--check"], capture_output=True, text=True)
    require(result.returncode == 0 and "up to date" in result.stdout, (result.stderr or result.stdout).strip())


def check_samples(page):
    samples = json.loads((SITE / "home/samples.json").read_text(encoding="utf-8"))
    require(isinstance(samples, list), "samples.json must be a list")
    if not samples:
        require(not page.with_tag("img"), "an image tag is present while the sample list is empty")
        slots = [item for item in page.elements if item.attrs.get("id") == "home-samples"]
        require(len(slots) == 1 and "hidden" in slots[0].attrs, "the empty slot must be hidden")


def check_copy(page, text):
    pattern = r"\$149|\bAPI\s+key\b|\bbest\b|#1\b|%\s*off\b|\b(?:rated|reviews|customers)\b"
    match = re.search(pattern, unescape(text) + "\n" + "\n".join(page.public_fields), re.I)
    require(match is None, f"found {match[0]!r}" if match else "")


def check_release_links(page, config):
    if config["app"].get("released") is True:
        return
    for item, _, value in references(page):
        url = urlsplit(urljoin(CANONICAL, value))
        path = unquote(url.path)
        require(not (
            (value != "/download/#what-you-need" and re.search(r"(?:^|/)(?:buy|checkout|dl|download)(?:/|$)", path, re.I))
            or LAUNCH["INSTALLER"].search(path)
            or {"download", "data-dl", "data-buy", "data-store"} & item.attrs.keys()
            or "checkout" in (url.hostname or "").lower()
        ), f"found a download or checkout link {value!r}")
    require(not any("offers" in node or node.get("@type") == "Offer" for node in schema_nodes(page)),
            "found an Offer while unreleased")


class PlausibleTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.count = 0

    def handle_starttag(self, tag, attrs):
        if any(name == "class" and any(token.startswith("plausible-event-name=")
                                      for token in (value or "").split())
               for name, value in attrs):
            self.count += 1


def check_free_checker(text):
    link = ('<p class="home-free-check"><a class="btn btn-ghost plausible-event-name=Free+checker" '
            'href="/check/">Check your ad copy, free</a></p>')
    require(text.count(link) == 1, "expected one counted Free checker link to /check/")
    tags = PlausibleTags()
    tags.feed(text)
    tags.close()
    require(tags.count == 1, "expected exactly one element with a Plausible event class")


def check_release_switch(text, config, specs):
    download = (SITE / "download/index.html").read_text(encoding="utf-8")
    config = deepcopy(config)
    template = HOME_BUILD["replace_block"](text, "free-checker", "")
    for released in (False, True):
        config["app"]["released"] = released
        updated = HOME_BUILD["build"](template, config, specs, download)
        require(('id="sub-form"' in updated) != released, "release flag did not switch the form")
        require(('href="#sub-email"' in updated) != released, "release flag did not switch the final link")
        require(('href="/download/"' in updated) == released, "release flag did not switch the download link")
        check_free_checker(updated)


def check_links(page):
    host = urlsplit(CANONICAL).hostname
    for _, _, value in references(page):
        require(value.strip(), "found an empty link")
        url = urlsplit(urljoin(CANONICAL, value))
        if url.scheme not in ("http", "https") or url.hostname != host:
            continue
        target = (SITE / unquote(url.path).lstrip("/")).resolve()
        if target.is_dir():
            target = (target / "index.html").resolve()
        require(target.is_relative_to(SITE) and target.is_file(), f"{value!r} does not resolve under site/")
        if url.fragment:
            anchor_page = page if target == HOME else Page(target)
            ids = {item.attrs.get("id") for item in anchor_page.elements}
            require(unquote(url.fragment) in ids, f"{value!r} points to a missing anchor")


def main():
    if not HOME.is_file():
        print("FAIL Home page exists: site/index.html is missing")
        return 1
    print("PASS Home page exists")

    page = Page(HOME)
    text = HOME.read_text(encoding="utf-8")
    config = KIT["load_config"](SITE / "site-config.js")
    specs = HOME_BUILD["load_specs"]()
    h1s = page.with_tag("h1")
    titles = page.with_tag("title")
    descriptions = page.meta("description")
    checks = [
        ("One H1", lambda: require(len(h1s) == 1 and h1s[0].value, "expected one nonempty H1")),
        ("Title length", lambda: require(len(titles) == 1 and 30 <= len(titles[0].value) <= 60, "expected 30 to 60 characters")),
        ("Description length", lambda: require(len(descriptions) == 1 and 110 <= len(descriptions[0]) <= 160, "expected 110 to 160 characters")),
        ("Canonical", lambda: require(page.links("canonical") == [CANONICAL], f"expected {CANONICAL}")),
        ("FAQ matches the page", lambda: check_faq(page, text)),
        ("Sizes come from the specs", lambda: check_sizes(page, specs)),
        ("Video lengths are 6, 10, and 15 seconds", lambda: check_lengths(page, specs)),
        ("One counted Free checker link", lambda: check_free_checker(text)),
        ("Home build is up to date", check_build),
        ("Empty sample gallery has no images", lambda: check_samples(page)),
        ("No banned copy", lambda: check_copy(page, text)),
        ("No download links, checkout links, or offers before launch", lambda: check_release_links(page, config)),
        ("Hero action follows the release flag", lambda: check_release_switch(text, config, specs)),
        ("Internal links resolve under site/", lambda: check_links(page)),
    ]
    failures = 0
    for label, check in checks:
        try:
            check()
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"FAIL {label}: {error}")
            failures += 1
        else:
            print(f"PASS {label}")
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
