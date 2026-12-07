#!/usr/bin/env python3
"""sitemap.py SITE_DIR --base https://example.com [--out SITE_DIR/sitemap.xml]

Writes sitemap.xml for every page in SITE_DIR (index.html files and other .html pages), with a true
lastmod for each: the page's own <time datetime="..." data-checked> date if it has one, otherwise the
date of the file's last git commit, otherwise its modified time. Pages marked noindex, 404.html and
anything under shots/ are left out. --include-noindex is for the kit's demo only (every demo page is noindex
on purpose); it still leaves out buy, dl and thank-you pages. Never use it on a live site. Families (/vs/, /learn/, /how-to/, /best/, /for/, /tools/) come
out grouped because the list is sorted by path. Python 3 standard library only.
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from html.parser import HTMLParser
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


def lastmod(path, text):
    m = re.search(r'<time\b[^>]*\bdatetime="([0-9]{4}-[0-9]{2}-[0-9]{2})[^"]*"[^>]*\bdata-checked', text) or \
        re.search(r'<time\b[^>]*\bdata-checked[^>]*\bdatetime="([0-9]{4}-[0-9]{2}-[0-9]{2})', text)
    if m:
        return m.group(1)
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", os.path.basename(path)],
                             cwd=os.path.dirname(path) or ".", capture_output=True, text=True, timeout=10).stdout.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", out):
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).date().isoformat()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("site")
    ap.add_argument("--base", required=True)
    ap.add_argument("--out")
    ap.add_argument("--include-noindex", action="store_true", help="demo only: list noindex pages too")
    a = ap.parse_args()
    base = a.base.rstrip("/")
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
            rows.append((url, lastmod(p, text)))
    rows.sort(key=lambda r: (r[0] != "/", r[0]))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += [f"  <url><loc>{escape(base + u)}</loc><lastmod>{d}</lastmod></url>" for u, d in rows]
    xml.append("</urlset>")
    out = a.out or os.path.join(a.site, "sitemap.xml")
    with open(out, "w", encoding="utf-8") as stream:
        stream.write("\n".join(xml) + "\n")
    print(f"wrote {out}: {len(rows)} pages")


if __name__ == "__main__":
    main()
