#!/usr/bin/env python3
"""Check the live AdPlaybook site and write a Markdown report to standard output."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import escape
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path
import re
from runpy import run_path
from threading import Lock, local
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree


SUPPORT = run_path(str(Path(__file__).with_name("launch_support.py")))
SITE, SITEMAP, TOOLS, origin_of = (
    SUPPORT[name] for name in ("SITE", "SITEMAP", "TOOLS", "origin_of")
)
SAVED_SITEMAP = TOOLS / "live-sitemap.xml"
TIMEOUT = 15
MAX_REDIRECTS = 3
MAX_WORKERS = 4
SPACING = 0.1
REDIRECTS = {301, 302, 303, 307, 308}
HTML_TYPES = {"text/html", "application/xhtml+xml"}
REPORT_HEADERS = ("Content-Type", "Cache-Control", "X-Robots-Tag")


def checked_origin(url):
    parts = urlsplit(url)
    if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
            or parts.path not in {"", "/"} or parts.query or parts.fragment
            or any(c.isspace() for c in url)):
        raise ValueError("Use an HTTP or HTTPS base URL with no path or sign-in details.")
    return origin_of(url)


def canonical_origin():
    config = (SITE / "site-config.js").read_text(encoding="utf-8")
    match = re.search(r"/\* config:begin \*/(.*?)/\* config:end \*/", config, re.S)
    if not match:
        raise ValueError("Could not find the JSON in site-config.js.")
    origin = checked_origin(json.loads(match[1])["site"]["url"])
    if not origin.startswith("https://"):
        raise ValueError("The site URL in site-config.js must use HTTPS.")
    return origin


def blocks_indexing(value):
    return bool({"noindex", "none"}.intersection(re.split(r"[,\s:]+", value.lower())))


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.h1_count = 0
        self.canonicals = []
        self.noindex = False
        self.titles = []
        self.in_title = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = {name: value or "" for name, value in attrs}
        if tag == "h1":
            self.h1_count += 1
        if tag == "title":
            self.titles.append("")
            self.in_title = True
        if tag == "link" and "canonical" in attrs.get("rel", "").lower().split():
            self.canonicals.append(attrs.get("href", ""))
        if tag == "meta" and attrs.get("name", "").lower() == "robots":
            self.noindex |= blocks_indexing(attrs.get("content", ""))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.titles[-1] += text

    @property
    def title(self):
        if len(self.titles) == 1:
            return " ".join(self.titles[0].split())
        return ""


@dataclass
class Check:
    kind: str
    url: str
    final_url: str = ""
    statuses: list = field(default_factory=list)
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    errors: list = field(default_factory=list)

    @property
    def status(self):
        return self.statuses[-1] if self.statuses else None

    def expect_response(self, expected_status, content_types):
        if self.final_url and not self.final_url.startswith("https://"):
            self.errors.append("The response must use HTTPS.")
        if self.status != expected_status:
            self.errors.append(f"Expected HTTP {expected_status}, got {self.status or 'no response'}.")
            return False
        content_type = self.headers["Content-Type"].split(";", 1)[0].strip().lower()
        if content_type not in content_types:
            self.errors.append("Unexpected or missing Content-Type.")
        return True


class Client:
    def __init__(self):
        self.lock = Lock()
        self.next_request = 0
        self.connections = local()

    def open(self, url):
        if not hasattr(self.connections, "opener"):
            self.connections.opener = SUPPORT["direct_opener"]()
        with self.lock:
            sleep(max(0, self.next_request - monotonic()))
            self.next_request = monotonic() + SPACING
        try:
            return self.connections.opener.open(url, timeout=TIMEOUT)
        except HTTPError as error:
            return error

    def fetch(self, kind, url, allowed_origins):
        check = Check(kind, url)
        current = url
        seen = {url}
        try:
            for hop in range(MAX_REDIRECTS + 1):
                with self.open(current) as response:
                    check.final_url = current
                    check.statuses.append(response.code)
                    check.headers = {
                        name: ", ".join(response.headers.get_all(name, []))
                        for name in REPORT_HEADERS
                    }
                    if response.code not in REDIRECTS:
                        if response.code in {200, 404}:
                            check.body = response.read()
                        return check
                    location = response.headers.get("Location")
                if not location:
                    raise ValueError("Redirect has no Location header.")
                target = urljoin(current, location)
                if target in seen:
                    raise ValueError(f"Redirect loop at {target}.")
                if hop == MAX_REDIRECTS:
                    raise ValueError(f"More than {MAX_REDIRECTS} redirects.")
                if (origin_of(target) not in allowed_origins
                        or (current.startswith("https://") and not target.startswith("https://"))):
                    raise ValueError(f"Redirect leaves the allowed HTTPS site at {target}.")
                seen.add(target)
                current = target
        except (OSError, HTTPException, ValueError) as error:
            check.errors.append(str(error))
        return check


def local_page(url):
    path = unquote(urlsplit(url).path)
    file = SITE / path.lstrip("/")
    if not path.endswith(".html"):
        file /= "index.html"
    if not file.resolve().is_relative_to(SITE.resolve()):
        raise ValueError(f"No local page for {url}.")
    return Page(file.read_text(encoding="utf-8"))


def check_page(check, canonical, local_page_url, status=200):
    if not check.expect_response(status, HTML_TYPES):
        return
    try:
        expected = local_page(local_page_url)
        live = Page(check.body.decode("utf-8"))
    except (OSError, ValueError) as error:
        check.errors.append(f"Could not compare the pages. {error}")
        return
    if live.h1_count != 1:
        check.errors.append(f"Expected one H1, found {live.h1_count}.")
    if live.canonicals != [canonical]:
        check.errors.append(f"Canonical should be {canonical}, found {live.canonicals!r}.")
    if not expected.title or live.title != expected.title:
        check.errors.append(f"Title differs from the local file. Expected {expected.title!r}, found {live.title!r}.")
    if live.noindex != expected.noindex:
        check.errors.append("The robots noindex setting differs from the local file.")
    if not expected.noindex and blocks_indexing(check.headers["X-Robots-Tag"]):
        check.errors.append("X-Robots-Tag blocks indexing.")


def verify(base, sitemap):
    canonical = canonical_origin()
    new_urls = set(SUPPORT["read_sitemap"](sitemap, canonical))
    old_urls = set(SUPPORT["read_sitemap"](SAVED_SITEMAP, canonical))
    new_live_urls = {base + url[len(canonical):] for url in new_urls}
    client = Client()

    def check_url(url):
        live_url = base + url[len(canonical):]
        kind = "Sitemap" if url in new_urls else "Saved sitemap"
        if url in new_urls and url in old_urls:
            kind = "Sitemap and saved sitemap"
        check = client.fetch(kind, live_url, {base})
        if url in new_urls:
            check_page(check, url, url)
        if url in old_urls:
            direct = check.statuses == [200]
            moved = (check.statuses[:1] == [301] and check.status == 200
                     and check.final_url in new_live_urls)
            if not (direct or moved):
                check.errors.append("Saved URL must return 200 or start with a 301 to a new sitemap page.")
            elif not check.final_url.startswith("https://") and url not in new_urls:
                check.errors.append("The saved URL must use HTTPS.")
        return check

    def compare_file(check, local_file):
        try:
            live = check.body.decode("utf-8").replace("\r\n", "\n").strip()
            if live != local_file.read_text(encoding="utf-8").strip():
                check.errors.append(f"The response differs from the local {local_file.name}.")
        except (OSError, ValueError) as error:
            check.errors.append(f"Could not compare {local_file.name}. {error}")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        checks = list(pool.map(check_url, sorted(new_urls | old_urls)))

    for name, local_file, content_types in (
        ("robots.txt", SITE / "robots.txt", {"text/plain"}),
        ("sitemap.xml", sitemap, {"application/xml", "text/xml"}),
        ("llms.txt", SITE / "llms.txt", {"text/plain"}),
    ):
        check = client.fetch("Site file", base + "/" + name, {base})
        if check.expect_response(200, content_types):
            compare_file(check, local_file)
        checks.append(check)

    for path in ("/buy/", "/thank-you/", "/404.html", "/launchday-missing-page-check/"):
        missing = path == "/launchday-missing-page-check/"
        local_path = "/404.html" if missing else path
        check = client.fetch("Missing page" if missing else "Site page", base + path, {base})
        check_page(check, canonical + local_path, canonical + local_path, 404 if missing else 200)
        if missing and check.statuses != [404]:
            check.errors.append("The missing URL must return the site's 404 page directly.")
        elif missing:
            compare_file(check, SITE / "404.html")
        checks.append(check)

    host = urlsplit(canonical).netloc
    aliases = [f"https://www.{host}", f"http://{host}", f"http://www.{host}"]
    for alias in aliases:
        check = client.fetch("Host redirect", alias + "/", {canonical, *aliases})
        if (len(check.statuses) < 2 or check.status != 200
                or check.final_url != canonical + "/"):
            check.errors.append(f"Expected a redirect to {canonical}/ and HTTP 200.")
        checks.append(check)
    return checks, len(new_urls), len(old_urls)


def cell(value):
    return escape(" ".join(str(value).split())).replace("|", "&#124;")


def report(base, checks, new_count, old_count):
    failures = sum(bool(check.errors) for check in checks)
    print("# AdPlaybook live site check")
    print(f"\nChecked {cell(base)}. {new_count} sitemap URLs, {old_count} saved URLs, "
          f"{failures} failed checks.\n")
    print("| Check | URL | HTTP | Final URL | " + " | ".join(REPORT_HEADERS) + " | Result |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for check in checks:
        row = [
            check.kind, check.url, " → ".join(map(str, check.statuses)), check.final_url,
            *(check.headers.get(name, "") for name in REPORT_HEADERS),
            "FAIL " + " ".join(check.errors) if check.errors else "PASS",
        ]
        print("| " + " | ".join(cell(value) or "Missing" for value in row) + " |")
    return int(failures > 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="base URL of the live site")
    parser.add_argument("--sitemap", type=Path, default=SITEMAP, help="local sitemap XML file")
    args = parser.parse_args(argv)
    try:
        base = checked_origin(args.base)
        return report(base, *verify(base, args.sitemap))
    except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError) as error:
        print(f"# AdPlaybook live site check\n\nFAIL Could not run the checks. {cell(error)}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
