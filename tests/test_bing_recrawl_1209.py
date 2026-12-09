import re
import subprocess
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
SIBLING_DOMAINS = set(
    "outlier.host crispvideo.app checkengineseo.com docketseo.app builtbykerr.com "
    "kerrandcompanyholdings.com bedsidereader.com studytin.com gridhound.app "
    "grammarnest.com cardlifeboat.com counttwice.app mindtheminutes.com "
    "stitchograph.com matthewkerr.dev bookbreaker.bet kerrco.workers.dev".split()
)


class SiblingLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.missing = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        href = attrs.get("href")
        if tag not in {"a", "area", "link"} or not href:
            return
        host = (urlsplit(href).hostname or "").rstrip(".")
        if any(host == domain or host.endswith("." + domain) for domain in SIBLING_DOMAINS):
            if not {"nofollow", "noopener"} <= set((attrs.get("rel") or "").lower().split()):
                self.missing.append(href)


def test_sibling_links_have_nofollow_and_noopener():
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "*.html", "*.py", "*.js", "*.mjs", "*.json", "*.md"], cwd=ROOT
    )
    missing = []
    for path in files.decode().split("\0"):
        if not path or path.startswith((".", "tests/")):
            continue
        source = (ROOT / path).read_text(encoding="utf-8")
        if not path.endswith(".html"):
            source = "\n".join(re.findall(r"<(?:a|area|link)\b[^<>]*>", source, re.I))
        parser = SiblingLinks()
        parser.feed(source)
        parser.close()
        missing.extend(f"{path}: {link}" for link in parser.missing)
    assert not missing, "\n".join(missing)


def sitemap_dates(directory):
    entries = ElementTree.parse(directory / "sitemap.xml").findall("{*}url")
    return [(item.findtext("{*}loc"), date.fromisoformat(item.findtext("{*}lastmod"))) for item in entries]


def test_sitemap_keeps_79_distinct_urls():
    urls = [url for url, _ in sitemap_dates(ROOT / "site")]
    assert len(urls) == len(set(urls)) == 79


def test_sitemap_has_no_future_dates():
    for directory in (ROOT, ROOT / "site"):
        assert all(day <= date.today() for _, day in sitemap_dates(directory))


def test_sitemap_dates_match_page_history():
    git_lastmod = run_path(str(ROOT / "site-tools/sitemap.py"))["git_lastmod"]
    for directory in (ROOT, ROOT / "site"):
        for url, day in sitemap_dates(directory):
            route = urlsplit(url).path
            source = directory / (route.lstrip("/") + ("index.html" if route.endswith("/") else ""))
            expected = git_lastmod(source)
            assert day.isoformat() == expected, f"{source} has lastmod {day}, expected {expected}"


def test_git_lastmod_skips_footer_rel_and_whitespace_changes(monkeypatch):
    git_lastmod = run_path(str(ROOT / "site-tools/sitemap.py"))["git_lastmod"]
    revisions = {
        "format": '<main>\n  <a  href="/learn/" rel="nofollow">More\n guides</a>\n</main><footer>New</footer>',
        "footer": '<main><a href="/learn/">More guides</a></main><footer>New</footer>',
        "content": '<main><a href="/learn/">More guides</a></main><footer>Old</footer>',
        "initial": '<main><a href="/learn/">Guides</a></main><footer>Old</footer>',
    }

    def git(directory, *args, check=True):
        if args[0] == "log":
            log = "format 2020-01-04\nfooter 2020-01-03\ncontent 2020-01-02\ninitial 2020-01-01"
            return subprocess.CompletedProcess(args, 0, stdout=log)
        revision = args[1].split(":")[0]
        return subprocess.CompletedProcess(args, 0, stdout=revisions[revision])

    monkeypatch.setitem(git_lastmod.__globals__, "git", git)
    assert git_lastmod(Path("index.html")) == "2020-01-02"
