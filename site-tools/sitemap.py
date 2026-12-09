#!/usr/bin/env python3
"""sitemap.py SITE_DIR --base https://example.com [--out SITE_DIR/sitemap.xml]

Writes sitemap.xml for every page in SITE_DIR (index.html files and other .html pages). Dates come
from content changes in Git. A copy built outside Git keeps the dates from its source sitemap.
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
from datetime import date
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
        self.skip = None
        self.schema = False
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        if self.skip:
            return
        values = dict(attrs)
        if tag in {"footer", "style"} or (tag == "script" and values.get("type") != "application/ld+json"):
            self.skip = tag
        elif tag != "meta" or (values.get("http-equiv") or "").lower() != "content-security-policy":
            self.schema = tag == "script"
            self.tokens.append((tag, sorted((key, value) for key, value in values.items() if key != "rel")))

    def handle_endtag(self, tag):
        if self.skip == tag:
            self.skip = None
        elif not self.skip:
            self.schema = False
            self.tokens.append(("/" + tag, []))

    def handle_data(self, data):
        if not self.skip:
            if self.schema:
                try:
                    self.tokens.append(json.loads(data))
                    return
                except ValueError:
                    pass
            self.tokens.extend(data.split())


def git(directory, *args, check=True):
    return subprocess.run(["git", *args], cwd=directory, check=check, capture_output=True,
                          encoding="utf-8", timeout=30)


def has_git_history(directory):
    return git(directory, "rev-parse", "--verify", "HEAD", check=False).returncode == 0


def current_date(value):
    try:
        day = date.fromisoformat(value or "")
    except ValueError:
        return None
    if day <= date.today():
        return day.isoformat()
    return None


def git_lastmod(path):
    """Return the date of the last content change to the committed HTML."""
    path = Path(path)
    history = git(path.parent, "log", "--format=%H %cs", "--", path.name).stdout.splitlines()
    newer = None
    changed = None
    for entry in history:
        revision, day = entry.split()
        blob = git(path.parent, "show", f"{revision}:./{path.name}", check=False)
        if blob.returncode and "does not exist in" not in blob.stderr and "exists on disk, but not in" not in blob.stderr:
            blob.check_returncode()
        tokens = PageContent(blob.stdout).tokens if not blob.returncode else None
        if newer is not None and tokens != newer:
            return current_date(changed)
        if tokens is not None:
            newer, changed = tokens, day
    return current_date(changed)


def saved_dates(path):
    if not path.is_file():
        return {}
    entries = ElementTree.parse(path).findall("{*}url")
    return {item.findtext("{*}loc"): current_date(item.findtext("{*}lastmod")) for item in entries}


def sitemap_entry(url, day):
    lastmod = f"<lastmod>{day}</lastmod>" if day else ""
    return f"<url><loc>{escape(url)}</loc>{lastmod}</url>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("--base", required=True)
    ap.add_argument("--out")
    ap.add_argument("--include-noindex", action="store_true", help="demo only: list noindex pages too")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    has_git = has_git_history(a.site)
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
