#!/usr/bin/env python3
"""Check the amount of reader-facing text on site index pages."""

from pathlib import Path
import re
from runpy import run_path
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree


TOOLS = Path(__file__).resolve().parent
QUALITY = run_path(str(TOOLS / "test_site_quality.py"))
SITE, Page, WORD = (QUALITY[key] for key in ("SITE", "Page", "WORD"))
MIN_WORDS = 300
# Legal notices should be as long as their terms require.
LEGAL_ROUTES = {"/privacy/", "/terms/"}


def sitemap_routes(path):
    return {urlsplit(item.text).path for item in ElementTree.parse(path).findall("{*}url/{*}loc")}


class ThinPageTests(unittest.TestCase):
    def test_short_pages_are_noindex_and_out_of_both_sitemaps(self):
        paths = sorted(SITE.rglob("index.html"))
        self.assertTrue(paths, "No index.html pages found")
        sitemaps = {
            "site/sitemap.xml": sitemap_routes(SITE / "sitemap.xml"),
            "sitemap.xml": sitemap_routes(SITE.parent / "sitemap.xml"),
        }
        errors = []
        short_pages = []
        for path in paths:
            page = Page(path)
            if page.route in LEGAL_ROUTES:
                continue
            count = len(WORD.findall("".join(page.main_text)))
            if count > MIN_WORDS:
                continue
            directives = {token for value in page.meta("robots") for token in re.split(r"[,\s]+", value.lower())}
            noindex = bool(directives & {"noindex", "none"})
            label = f"{page.route} ({count} words)"
            short_pages.append(f"{label}: {'noindex' if noindex else 'indexable'}")
            problems = [] if noindex else ["indexable"]
            problems.extend(f"listed in {name}" for name, routes in sitemaps.items() if page.route in routes)
            if problems:
                errors.append(f"{label}: {', '.join(problems)}")

        print(f"Scanned {len(paths)} index pages. Pages with {MIN_WORDS} words or fewer:")
        print("\n".join(short_pages) or "None")
        if errors:
            self.fail("Short pages must be noindex and absent from both sitemaps:\n" + "\n".join(errors))


if __name__ == "__main__":
    unittest.main()
