#!/usr/bin/env python3
"""sitemap.py SITE_DIR --base https://example.com [--out SITE_DIR/sitemap.xml]

Writes sitemap.xml for every page in SITE_DIR (index.html files and other .html pages). Dates come
from content changes in Git, with today's UTC date for new or edited pages. A copy built outside
Git keeps the dates from its source sitemap where available.
Pages marked noindex, 404.html and anything under shots/ are left out.
--include-noindex is for the kit's demo only (every demo page is noindex
on purpose); it still leaves out buy, dl and thank-you pages. Never use it on a live site. Families (/vs/, /learn/, /how-to/, /best/, /for/, /tools/) come
out grouped because the list is sorted by path. Python 3 standard library only.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape


class RobotsMeta(HTMLParser):
    noindex = False

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        attrs = dict(attrs)
        if (attrs.get("name") or "").lower() == "robots":
            directives = re.split(r"[,\s]+", (attrs.get("content") or "").lower())
            self.noindex |= bool({"none", "noindex"}.intersection(directives))


class PageContent(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tokens = []
        self.main_tokens = None
        self.in_main = False
        self.skip = None
        self.skip_depth = 0
        self.schema = False
        self.feed(markup)
        self.close()
        # Legacy pages have no main element, so use their body content.
        if self.main_tokens is not None:
            self.tokens = self.main_tokens

    def add_tokens(self, tokens):
        target = self.main_tokens if self.in_main else self.tokens
        target.extend(tokens)

    def handle_starttag(self, tag, attrs):
        if self.skip:
            if tag == self.skip:
                self.skip_depth += 1
            return
        values = dict(attrs)
        if (tag in {"head", "nav", "footer", "style"} or (tag == "header" and not self.in_main)
                or (tag == "script" and values.get("type") != "application/ld+json")):
            self.skip = tag
            self.skip_depth = 1
        elif tag == "main":
            self.in_main = True
            self.main_tokens = []
        elif tag not in {"html", "body", "meta"}:
            self.schema = tag == "script"
            self.add_tokens([(tag, sorted((key, value) for key, value in values.items() if key != "rel"))])

    def handle_endtag(self, tag):
        if self.skip:
            if self.skip == tag:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip = None
        elif tag == "main":
            self.in_main = False
        elif tag not in {"html", "body", "meta"}:
            self.schema = False
            self.add_tokens([("/" + tag, [])])

    def handle_data(self, data):
        if not self.skip:
            if self.schema:
                try:
                    self.add_tokens([json.loads(data, object_hook=without_modified_date)])
                    return
                except ValueError:
                    pass
            self.add_tokens(data.split())


def without_modified_date(fields):
    fields.pop("dateModified", None)
    return fields


def git(directory, *args, check=True):
    return subprocess.run(["git", *args], cwd=directory, check=check, capture_output=True,
                          encoding="utf-8", timeout=30)


def in_git_worktree(directory):
    result = git(directory, "rev-parse", "--is-inside-work-tree", check=False)
    return result.returncode == 0 and result.stdout.strip() == "true"


def utc_today():
    return datetime.now(timezone.utc).date()


def current_date(value):
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    if day <= utc_today():
        return day.isoformat()
    return None


def git_content(path, revision):
    blob = git(path.parent, "show", f"{revision}:./{path.name}", check=False)
    if not blob.returncode:
        return PageContent(blob.stdout).tokens
    if ("does not exist in" in blob.stderr or "exists on disk, but not in" in blob.stderr
            or (revision == "HEAD" and "invalid object name 'HEAD'" in blob.stderr)):
        return None
    blob.check_returncode()


def git_lastmod(path):
    """Return the date of the last content change, including edits to the local file."""
    path = Path(path)
    today = utc_today().isoformat()
    committed = git_content(path, "HEAD")
    if committed is None or PageContent(path.read_text(encoding="utf-8", errors="replace")).tokens != committed:
        return today

    history = git(path.parent, "log", "--format=%H %cs", "--", path.name).stdout.splitlines()
    changed = None
    for entry in history:
        revision, day = entry.split()
        if changed is not None and git_content(path, revision) != committed:
            break
        changed = day
    return current_date(changed) or today


def saved_dates(path):
    if not path.is_file():
        return {}
    entries = ElementTree.parse(path).findall("{*}url")
    return {item.findtext("{*}loc"): current_date(item.findtext("{*}lastmod")) for item in entries}


def sitemap_entry(url, day):
    day = day or utc_today().isoformat()
    return f"<url><loc>{escape(url)}</loc><lastmod>{day}</lastmod></url>"


def merge_urls(path, updates):
    """Add or update guide routes while keeping the existing sitemap dates and format."""
    original = path.read_text(encoding="utf-8")
    entries = saved_dates(path) | updates
    rows = [sitemap_entry(url, entries[url]) for url in sorted(entries)]
    declaration, opening, _ = original.partition('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">')
    if not opening:
        raise ValueError(f"Missing urlset in {path}")
    if "\n" in original.rstrip():
        return declaration + opening + "\n" + "\n".join(f"  {row}" for row in rows) + "\n</urlset>\n"
    return declaration + opening + "".join(rows) + "</urlset>" + ("\n" if original.endswith("\n") else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("--base", required=True)
    ap.add_argument("--out")
    ap.add_argument("--include-noindex", action="store_true", help="demo only: list noindex pages too")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    has_git = in_git_worktree(a.site)
    previous = {} if has_git else saved_dates(Path(a.site) / "sitemap.xml")
    rows = []

    def walk_error(error):
        sys.exit(str(error))

    for root, dirs, files in os.walk(a.site, onerror=walk_error):
        dirs[:] = [d for d in dirs if d not in ("shots", "node_modules", ".git", "components", "fonts")]
        for f in files:
            if not f.endswith(".html") or f == "404.html":
                continue
            p = os.path.join(root, f)
            rel = os.path.relpath(p, a.site).replace(os.sep, "/")
            if {"buy", "dl", "thank-you", "buy.html", "dl.html", "thank-you.html"}.intersection(rel.split("/")):
                continue
            with open(p, encoding="utf-8", errors="replace") as page:
                text = page.read()
            if not a.include_noindex:
                robots = RobotsMeta()
                robots.feed(text)
                if robots.noindex:
                    continue
            url = "/" + (rel[:-len("index.html")] if f == "index.html" else rel)
            day = git_lastmod(p) if has_git else previous.get(base + url)
            rows.append((url, day))
    rows.sort(key=lambda r: (r[0] != "/", r[0]))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += [f"  {sitemap_entry(base + url, day)}" for url, day in rows]
    xml.append("</urlset>")
    out = a.out or os.path.join(a.site, "sitemap.xml")
    with open(out, "w", encoding="utf-8") as stream:
        stream.write("\n".join(xml) + "\n")
    print(f"wrote {out}: {len(rows)} pages")


if __name__ == "__main__":
    main()
