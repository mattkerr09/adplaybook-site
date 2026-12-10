import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from urllib.parse import urlsplit
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://adplaybook.app"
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
        assert all(day <= today() for _, day in sitemap_dates(directory))


def git(directory, *args, env=None):
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", *args], cwd=directory, env=env, text=True
    )


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    return tmp_path


def commit(repo, day):
    stamp = f"{day}T12:00:00+00:00"
    git(repo, "add", "--", "*.html")
    git(repo, "-c", "user.name=Sitemap Test", "-c", "user.email=test@example.com",
        "-c", "commit.gpgsign=false", "commit", "-qm", day,
        env={**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})


def page(repo, route="", *, content="Original text", nav="Home", schema_date="2020-01-01", tag="main"):
    path = repo / route / "index.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'<header><nav aria-label="{nav}">{nav}</nav></header>\n'
        f'<{tag}><p>{content}</p>\n'
        '<script type="application/ld+json">'
        f'{{"@graph":[{{"dateModified":"{schema_date}"}}]}}</script>\n</{tag}>\n',
        encoding="utf-8",
    )
    return path


def build_sitemap(repo):
    subprocess.run([sys.executable, str(ROOT / "site-tools/sitemap.py"), str(repo), "--base", BASE],
                   check=True, capture_output=True, text=True)


def today():
    return datetime.now(timezone.utc).date()


def test_uncommitted_main_edit_gets_todays_date(repo):
    page(repo)
    commit(repo, "2020-01-01")
    page(repo, content="Edited text")
    build_sitemap(repo)
    assert sitemap_dates(repo) == [(BASE + "/", today())]


def test_new_uncommitted_page_passes_whole_site_lastmod_check(repo, monkeypatch):
    page(repo)
    commit(repo, "2020-01-01")
    page(repo, "new")
    build_sitemap(repo)

    crawl_files = run_path(str(ROOT / "site-tools/test_whole_site.py"))["crawl_files"]
    monkeypatch.setitem(crawl_files.__globals__, "SITE", repo)
    pages = [SimpleNamespace(route=route, indexable=True) for route in ("/", "/new/")]
    assert crawl_files(pages) == []
    assert dict(sitemap_dates(repo))[BASE + "/new/"] == today()


@pytest.mark.parametrize("tag", ("main", "article"))
def test_shared_nav_edit_keeps_every_page_date(repo, tag):
    for route in ("", "learn"):
        page(repo, route, tag=tag)
    commit(repo, "2020-01-01")
    build_sitemap(repo)
    original = sitemap_dates(repo)

    for route in ("", "learn"):
        page(repo, route, nav="Start here", tag=tag)
    build_sitemap(repo)
    assert sitemap_dates(repo) == original
    commit(repo, "2020-01-02")
    build_sitemap(repo)
    assert sitemap_dates(repo) == original


def test_large_date_clusters_require_content_commits(repo):
    routes = [f"guide-{i}" for i in range(12)]
    for day, batch in (("2020-01-01", routes[:6]), ("2020-01-02", routes[6:])):
        for route in batch:
            page(repo, route)
        commit(repo, day)
    for route in routes:
        page(repo, route, schema_date="2020-01-03")
    commit(repo, "2020-01-03")

    def check_clusters():
        build_sitemap(repo)
        clusters = defaultdict(list)
        for url, day in sitemap_dates(repo):
            clusters[day.isoformat()].append(url)
        for day, urls in clusters.items():
            if len(urls) <= 10:
                continue
            for url in urls:
                path = urlsplit(url).path.lstrip("/") + "index.html"
                # Each fixture puts its main content on a single line.
                content_dates = git(repo, "log", "--format=%cs", "-G", "^<main>", "--", path)
                assert day in content_dates.splitlines(), f"{url} has no content commit on {day}"
        return max(map(len, clusters.values()))

    assert check_clusters() == 6
    for route in routes[:11]:
        page(repo, route, content="Revised text", schema_date="2020-01-03")
    commit(repo, "2020-01-04")
    assert check_clusters() == 11


def test_footer_rel_and_whitespace_changes_keep_last_content_date(repo):
    path = page(repo)
    commit(repo, "2020-01-01")
    path.write_text('<main><a href="/learn/">More guides</a></main><footer>Old</footer>')
    commit(repo, "2020-01-02")
    path.write_text('<main>\n  <a  href="/learn/" rel="nofollow">More\n guides</a>\n</main>'
                    '<footer>New</footer>')
    commit(repo, "2020-01-03")
    build_sitemap(repo)
    assert sitemap_dates(repo) == [(BASE + "/", date(2020, 1, 2))]


def test_renderer_dates_new_pages_and_keeps_saved_dates_outside_git(repo, monkeypatch):
    release = repo.parent / "release"
    for directory in (repo, release):
        tools = directory / "site-tools"
        tools.mkdir(parents=True)
        shutil.copyfile(ROOT / "site-tools/sitemap.py", tools / "sitemap.py")
        page(directory)

    monkeypatch.syspath_prepend(str(ROOT / "_build"))
    write_sitemap = run_path(str(ROOT / "_build/render.py"))["write_sitemap"]
    monkeypatch.setitem(write_sitemap.__globals__, "SITE", repo)
    commit(repo, "2020-01-01")
    page(repo, "new")
    write_sitemap(["/", "/new/"])
    expected = {BASE + "/": date(2020, 1, 1), BASE + "/new/": today()}
    assert dict(sitemap_dates(repo)) == expected

    shutil.copyfile(repo / "sitemap.xml", release / "sitemap.xml")
    page(release, "another")
    monkeypatch.setitem(write_sitemap.__globals__, "SITE", release)
    write_sitemap(["/", "/another/"])
    assert dict(sitemap_dates(release)) == {BASE + "/": expected[BASE + "/"], BASE + "/another/": today()}
