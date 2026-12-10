#!/usr/bin/env python3
"""Check the generated ad specs, limit, objective and category guides."""

from collections import Counter
from datetime import date
from itertools import combinations
from pathlib import Path
import re
from runpy import run_path
import unittest
from urllib.parse import urlsplit

TOOLS = Path(__file__).resolve().parent
BUILD = run_path(str(TOOLS / "pages_push/build.py"))
WHOLE = run_path(str(TOOLS / "test_whole_site.py"))
QUALITY = run_path(str(TOOLS / "test_site_quality.py"))
PUBLIC = run_path(str(TOOLS / "test_no_internal_notes_in_public_repo.py"))
ROOT, SITE, BASE, MARKER = (BUILD[key] for key in ("ROOT", "SITE", "BASE", "MARKER"))
WORD = re.compile(r"[a-zA-Z]+(?:['’][a-zA-Z]+)?")
SOURCE_LABEL = re.compile(r"\b(?:Platform source|Platform guide|Source|Unverified)\b")


class GuidePage(WHOLE["Page"]):
    def __init__(self, path):
        self.rows = []
        self.row = None
        self.related = []
        self.prose = []
        super().__init__(path)

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        item = self.elements[-1]
        if tag == "tr":
            self.row = {"th": [], "td": [], "a": [], "time": []}
            self.rows.append(self.row)
        elif self.row is not None and tag in self.row:
            self.row[tag].append(item)
        if tag == "a" and any(p.attrs.get("aria-label") == "Related guides" for p in self.open):
            self.related.append(item.attrs["href"])
        if tag == "p" and item.attrs.get("class") != "checked" and any(p.tag == "article" for p in self.open):
            self.prose.append(item)

    def handle_endtag(self, tag):
        if tag == "tr":
            self.row = None
        super().handle_endtag(tag)


class PagesPushTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide_data, _ = BUILD["load_guides"]()
        cls.copies = BUILD["load_copy"]()
        files = sorted(path for path in SITE.rglob("index.html")
                       if MARKER in path.read_text(encoding="utf-8"))
        cls.pages = {page.route: page for page in map(GuidePage, files)}

    def test_routes_and_regeneration(self):
        families = Counter(guide.family for guide in self.guide_data.values())
        for family, minimum in {"": 103, "placement": 100, "comparison": 9, "index": 10}.items():
            self.assertGreaterEqual(families[family], minimum, family)
        self.assertEqual(set(self.pages), set(self.guide_data))
        self.assertEqual(set(self.copies), set(self.guide_data))
        expected = BUILD["output_files"]()
        for path, content in expected.items():
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertTrue(path.is_file())
                self.assertTrue(path.read_text(encoding="utf-8") == content,
                                "Run site-tools/pages_push/build.py to update the saved content.")

    def test_copy_and_metadata(self):
        titles, descriptions = [], []
        for route, page in self.pages.items():
            with self.subTest(route=route):
                articles = page.with_tag("article")
                self.assertEqual(len(articles), 1)
                readable = articles[0].value.replace("Platform source", "").replace("Platform guide", "")
                self.assertGreater(len(WORD.findall(readable)), 300)
                heads = page.with_tag("h1")
                self.assertEqual(len(heads), 1)
                self.assertTrue(heads[0].value.endswith("?"))
                title, = page.with_tag("title")
                description, = page.meta("description")
                titles.append(title.value.casefold())
                descriptions.append(description.casefold())
                self.assertEqual(page.links("canonical"), [BASE + route])
                family = self.guide_data[route].family
                if family:
                    prose = SOURCE_LABEL.sub("", " ".join(item.value for item in page.prose))
                    self.assertGreater(len(WORD.findall(prose)), 300, "Count prose without tables or lists.")
                    self.assertLess(len(title.value), 65)
                    self.assertTrue(120 <= len(description) <= 160, len(description))
                copy = self.copies[route]
                plain = [copy.title, copy.description, copy.question, copy.example_heading,
                         re.sub(r"\[\[[^\]]+\]\]", "", copy.answer),
                         *copy.context, *copy.conflict, *copy.example]
                self.assertNotRegex(" ".join(plain), r"\d")
                if copy.conflict:
                    headings = {item.value: item.line for item in page.with_tag("h2")}
                    paragraphs = {item.value: item.line for item in page.with_tag("p")}
                    conflict = headings["Where other guides disagree"]
                    context = headings["How to use this rule" if family else "More about this placement"]
                    for paragraph in copy.conflict:
                        self.assertTrue(conflict < paragraphs[paragraph] < context)
                    for paragraph in copy.context:
                        self.assertGreater(paragraphs[paragraph], context)
        self.assertEqual(len(set(titles)), len(titles))
        self.assertEqual(len(set(descriptions)), len(descriptions))

    def test_every_pair_has_less_than_half_shingle_overlap(self):
        shingles = {}
        for route, page in self.pages.items():
            text = page.with_tag("article")[0].value
            words = WORD.findall(text.casefold())
            shingles[route] = set(zip(words, words[1:], words[2:], words[3:], words[4:]))
        for (first, a), (second, b) in combinations(shingles.items(), 2):
            score = len(a & b) / len(a | b)
            self.assertLess(score, 0.5, f"{first} and {second} overlap by {score:.3f}")

    def test_internal_links_and_no_other_company_sites(self):
        guide_paths = {page.path for page in self.pages.values()}
        others = [WHOLE["Page"](path) for path in SITE.rglob("*.html") if path not in guide_paths]
        errors, edges = WHOLE["links_and_edges"]([*self.pages.values(), *others])
        self.assertEqual(errors, [])
        self.assertFalse(set(self.pages).intersection(WHOLE["unreachable"](edges, False)))
        for route, page in self.pages.items():
            with self.subTest(route=route):
                guide = self.guide_data[route]
                platform = guide.platform
                spec = f"/specs/{platform}/" if platform not in ("compare", "") else "/specs/"
                links = [link.attrs.get("href", "") for link in page.with_tag("a")]
                for target in ("/", "/check/", "/tools/ad-size-checker/", spec):
                    self.assertIn(target, links)
                self.assertIn("Check your ad copy, free", [link.value for link in page.with_tag("a")])
                if guide.family == "placement":
                    self.assertTrue(set(guide.placements) <= edges[route])
                elif guide.family == "comparison":
                    self.assertTrue({f"/specs/{self.guide_data[p].platform}/" for p in guide.placements} <= edges[route])
                self.assertFalse({"/buy/", "/dl/"}.intersection(links))
                self.assertEqual(len(set(page.related)), 4)
                self.assertFalse(set(page.related) - self.pages.keys())
                self.assertNotIn(route, page.related)
                self.assertEqual(links.count(QUALITY["COMPANY"]), 1)
                for link in links:
                    if link == QUALITY["COMPANY"]:
                        continue
                    host = urlsplit(link).hostname or ""
                    self.assertFalse(any(host == sibling or host.endswith("." + sibling)
                                         for sibling in QUALITY["SIBLINGS"]), link)
                self.assertEqual([form.attrs.get("id") for form in page.with_tag("form")], ["sub-form"])

    def test_facebook_feed_image_shows_file_size_once_with_both_sources(self):
        page = self.pages["/specs/meta/facebook-feed-image/"]
        matches = [row for row in page.rows if row["td"] and row["td"][0].value == "30 MB"]
        self.assertEqual(len(matches), 1)
        row, = matches
        self.assertEqual(row["th"][0].value, "File size limit")
        self.assertEqual([link.attrs["href"] for link in row["a"]], [
            "https://www.facebook.com/business/ads-guide/update/image",
            "https://www.facebook.com/business/ads-guide/image/facebook-feed",
        ])
        self.assertEqual([time.attrs["datetime"] for time in row["time"]], ["2026-11-21", "2026-08-09"])

    def test_rules_keep_sources_and_dates(self):
        for route, page in self.pages.items():
            expected = self.guide_data[route].rules
            rows = [row for row in page.rows if row["td"]]
            self.assertEqual(len(rows), len(expected) or 1, route)
            for row, rule in zip(rows, expected):
                with self.subTest(route=route, rule=rule.label):
                    label, = row["th"]
                    value, evidence = row["td"]
                    self.assertEqual(label.value, rule.label)
                    self.assertEqual(value.value, rule.value)
                    urls = [link.attrs["href"] for link in row["a"]]
                    self.assertEqual(urls, [s.url for s in rule.sources if s.url])
                    dates = [time.attrs["datetime"] for time in row["time"]]
                    expected_dates = [s.day for s in rule.sources if s.url and s.day]
                    self.assertEqual(dates, expected_dates)
                    if dates:
                        self.assertTrue(all(date.fromisoformat(day) for day in dates))
                        self.assertEqual([time.value for time in row["time"]], dates)
                    if not rule.sources or any(not s.url or not s.day for s in rule.sources):
                        self.assertIn("Unverified", evidence.value)
                    elif re.search(r"\d", rule.value):
                        self.assertTrue(urls and dates, "A numeric rule needs its source and date.")
                    if self.guide_data[route].family and re.search(r"\d", rule.value):
                        self.assertTrue(urls, "An unverified figure still needs its platform URL.")

    def test_limit_grouping_and_scope(self):
        route = "/limits/google/demand-gen-image-landscape-file-size/"
        guide = self.guide_data[route]
        self.assertEqual(len(guide.placements), 7)
        rule, = guide.rules
        self.assertEqual(rule.value, "5 MB")
        self.assertEqual(rule.sources[0].day, "2026-11-21")

        guide = self.guide_data["/limits/pinterest/collections-description-length/"]
        self.assertEqual(len(guide.placements), 3)
        rows = [rule for rule in guide.rules if rule.value == "800"]
        self.assertEqual({s.day for rule in rows for s in rule.sources}, {"2026-08-10", "2026-08-23"})
        self.assertEqual(len({s.url for rule in rows for s in rule.sources}), 1)

        route = "/limits/meta/facebook-reels-image-aspect-ratio/"
        guide = self.guide_data[route]
        self.assertEqual(len(guide.placements), 4)
        self.assertTrue(any("Checker reference from Facebook Stories" in rule.label for rule in guide.rules))

        route = "/limits/tiktok/tiktok-in-feed-non-spark-video-file-size/"
        rule, = self.guide_data[route].rules
        self.assertEqual(rule.value, "500 MB")
        self.assertIn("tiktok-auction-in-feed-ads", rule.sources[0].url)
        self.assertFalse(any("tiktok-ad-network" in route and route.endswith("-file-size/")
                             for route in self.guide_data))

        guide = self.guide_data["/limits/compare/description-length/"]
        self.assertEqual({name for name, _ in guide.rule_groups}, {"Google Ads", "LinkedIn", "Pinterest", "YouTube"})
        self.assertNotIn("/limits/tiktok/tiktok-in-feed-non-spark-video-primary-text-length/", self.pages)

    def test_index_entries_for_every_guide(self):
        for folder in (ROOT, SITE):
            with self.subTest(folder=folder):
                urls = Counter(WHOLE["sitemap_urls"](folder / "sitemap.xml"))
                llms = (folder / "llms.txt").read_text(encoding="utf-8")
                headings = {"": BUILD["INDEX_HEADING"], **BUILD["LIMIT_HEADINGS"]}
                for route, guide in self.guide_data.items():
                    self.assertEqual(urls[BASE + route], 1, route)
                    name = "Sections" if route == "/limits/" and "\n## Sections\n" in llms else headings[guide.family]
                    _, heading, following = llms.partition("## " + name + "\n")
                    self.assertTrue(heading)
                    index = following.split("\n## ", 1)[0]
                    self.assertEqual(index.count(f"]({BASE}{route})"), 1, route)
                if folder == SITE:
                    self.assertGreaterEqual(len(urls), 300)

        for route, guide in self.guide_data.items():
            if guide.family == "comparison" or (guide.family == "index" and guide.platform in ("", "compare")):
                index = SITE / "specs/index.html"
            else:
                index = SITE / "specs" / guide.platform / "index.html"
            self.assertEqual(index.read_text(encoding="utf-8").count(f'href="{route}"'), 1, route)
            if guide.family == "placement":
                hub = SITE / "limits" / guide.platform / "index.html"
                self.assertIn(f'href="{route}"', hub.read_text(encoding="utf-8"))
            elif guide.family == "comparison":
                hub = SITE / "limits/compare/index.html"
                self.assertIn(f'href="{route}"', hub.read_text(encoding="utf-8"))

    def test_added_public_files_have_no_internal_notes(self):
        added = list(BUILD["output_files"]())
        added += list((ROOT / "research").rglob("*"))
        added += list((TOOLS / "pages_push").rglob("*"))
        names = [path.relative_to(ROOT).as_posix() for path in added if path.is_file()]
        self.assertEqual(PUBLIC["find_violations"](ROOT, names), [])


if __name__ == "__main__":
    unittest.main()
