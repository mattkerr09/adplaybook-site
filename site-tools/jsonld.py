#!/usr/bin/env python3
"""jsonld.py SITE_DIR [--config FILE] [--check] [--now ISO]

Builds the JSON-LD for every page of a site from ONE config file (site-config.js) and from the page
itself, and writes the config's values into the static HTML so crawlers and no-JS visitors see the
same price and links the button script shows. Python 3 standard library only.

What it writes, per page, between the markers
    <!-- jsonld:begin KIND -->  ...  <!-- jsonld:end -->
KIND is one of:
    home      Organization, WebSite, Person, SoftwareApplication, WebPage, FAQPage
    pricing   SoftwareApplication, WebPage, FAQPage
    download  SoftwareApplication, WebPage, FAQPage
    article   Article, BreadcrumbList, Person, FAQPage      (vs, best, learn, how-to pages)
    about     Organization, Person, WebPage
    page      Organization, WebPage                         (privacy, terms, support, 404, thank-you)
Every page gets a dateModified: WebPage.dateModified (Article.dateModified on articles), from the page's
<time datetime="..." data-checked>, the existing schema date, or today's date on first build.
FAQPage is built from the page's own <details> inside the element with class "faq": the summary is
the question, the rest of the <details> is the answer. It is left out when a page has no .faq.
SoftwareApplication includes offers and the app version when the app is released.
So the schema always mirrors what the page shows (blueprint section 6, P12).

What it stamps from the config (same rules as starter.js):
    data-cfg="key"                text of the element (dotted path, or price_line, sale_line, sale_line_short, price_now)
    data-dl / data-buy + data-src                 href through the site's released forwarders
    data-store + data-src                        href through the hub, with src=
    data-sale-only                hidden unless the dated sale is running
    data-cost-compare             the Pro card's dated, sourced cost-over-time line from "cost_compare" (hidden when empty)

It also writes the per-app look into the page, moves marked home sections into the chosen order, and
inlines starter-critical.css, minified, into every page's <style data-kit-critical>.
For Studio, it writes the Clash Display rules and preload together at the look:font marker.

--css    the critical CSS file (default: SITE_DIR/starter-critical.css, else the one beside this script).
--check  change nothing; exit 1 if any page is out of date (use it before every deploy).
--now    pretend it is this time (ISO 8601), to test the moment a sale ends.
"""

import argparse
from contextlib import ExitStack
import errno
import hashlib
import html
import json
import os
import re
import shutil
import signal
import sys
from tempfile import TemporaryDirectory
from threading import current_thread, main_thread
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urljoin

BEGIN = re.compile(r"<!-- jsonld:begin (\w+) -->.*?<!-- jsonld:end -->", re.S)
LOOK_LAYOUTS = ("split", "centered", "showcase", "editorial")
LOOK_TYPES = ("studio", "classic", "literary", "humanist", "technical", "clean")
LOOK_ORDERS = {
    "product": ("working", "why", "features", "how", "proof", "compare", "limits"),
    "features": ("features", "why", "working", "proof", "how", "compare", "limits"),
    "walkthrough": ("how", "working", "features", "limits", "why", "proof", "compare"),
    "proof": ("proof", "compare", "why", "features", "limits", "working", "how"),
}
LOOK_FONT = re.compile(r'<!-- look:font (/(?!/)[\w/.-]+) -->\n'
                       r'(?:<link [^\n]* data-look-font>\n)?'
                       r'(?:<style data-kit-studio>.*?</style>\n)?', re.S)
LOOK_SECTION = re.compile(r"^<!-- look:section ([\w-]+) -->\n.*?^<!-- look:end \1 -->$", re.M | re.S)
STUDIO_CSS = re.compile(r"/\* studio:begin\n(.*?)\nstudio:end \*/", re.S)


def load_config(path):
    text = open(path, encoding="utf-8").read()
    m = re.search(r"/\* config:begin \*/(.*?)/\* config:end \*/", text, re.S)
    if not m:
        sys.exit(f"{path}: no /* config:begin */ ... /* config:end */ block")
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        sys.exit(f"{path}: the config block is not strict JSON ({e})")


def site_look(cfg):
    look = cfg.get("look", {})
    if not isinstance(look, dict):
        raise ValueError("look must be an object")
    options = {"layout": LOOK_LAYOUTS, "type": LOOK_TYPES, "order": tuple(LOOK_ORDERS)}
    unknown = look.keys() - options.keys()
    if unknown:
        raise ValueError(f"unknown look key: {', '.join(sorted(unknown))}")
    name = (cfg.get("app", {}).get("name") or "").strip() or (cfg.get("site", {}).get("name") or "").strip()
    if not name:
        raise ValueError("Set app.name or site.name before building.")
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    result = {}
    for i, (key, choices) in enumerate(options.items()):
        index = int.from_bytes(digest[4 * i:4 * i + 4], "big") % len(choices)
        if key == "type" and choices[index] == "studio":
            # Keep existing system picks. Redistribute the old studio bucket among them.
            index = 1 + int.from_bytes(digest[12:16], "big") % (len(choices) - 1)
        value = look.get(key, choices[index])
        if value not in choices:
            raise ValueError(f"look.{key} must be one of: {', '.join(choices)}")
        result[key] = value
    return result


def stamp_look(text, look, studio_css):
    def font_block(m):
        href = m[1]
        marker = f"<!-- look:font {href} -->\n"
        if studio_css is None:
            return marker
        folder, name = href.rsplit("/", 1)
        if name != "clashdisplay-500.woff2":
            raise ValueError("The look:font marker must point to clashdisplay-500.woff2 for Studio.")
        # The demo serves both weights from /demo/fonts/.
        css = studio_css.replace("/fonts/clashdisplay-", f"{folder}/clashdisplay-")
        return (marker + f'<link rel="preload" href="{href}" as="font" type="font/woff2" crossorigin data-look-font>\n'
                f'<style data-kit-studio>{css}</style>\n')

    def html_tag(m):
        tag = re.sub(r'\sdata-kit-(?:layout|type)="[^"]*"', "", m[0])
        return tag[:-1] + f' data-kit-layout="{look["layout"]}" data-kit-type="{look["type"]}">'

    text, marked = LOOK_FONT.subn(font_block, text, count=1)
    if marked:
        text = re.sub(r"<html\b[^>]*>", html_tag, text, count=1)

    rank = {name: i for i, name in enumerate(LOOK_ORDERS[look["order"]])}
    sections = [m for m in LOOK_SECTION.finditer(text) if m[1] in rank]
    blocks = iter(sorted(sections, key=lambda m: rank[m[1]]))
    return LOOK_SECTION.sub(lambda m: next(blocks)[0] if m[1] in rank else m[0], text)


def parse_iso(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


class Values:
    """The config's values, computed exactly as button-block.html's script computes them."""

    def __init__(self, cfg, now):
        self.c, self.now = cfg, now
        p = cfg.get("price", {})
        ends = parse_iso(p.get("sale_ends", ""))
        self.live = bool(p.get("sale")) and ends is not None and now < ends
        self.ends = ends

    def get(self, key):
        p = self.c.get("price", {})
        if key == "sale_line":
            return re.sub(r"\{(\w+)\}", lambda m: {"name": p.get("sale_name"), "sale": p.get("sale"),
                          "last_day": p.get("sale_last_day"), "regular": p.get("regular")}.get(m.group(1)) or m.group(0),
                          p.get("sale_line_format", ""))
        if key == "sale_line_short":
            return re.sub(r"\{(\w+)\}", lambda m: {"name": p.get("sale_name"), "sale": p.get("sale"),
                          "last_day": p.get("sale_last_day"), "regular": p.get("regular")}.get(m.group(1)) or m.group(0),
                          p.get("sale_line_short_format", ""))
        if key == "price_line":
            return self.get("sale_line") if self.live else p.get("regular_line")
        if key == "price_now":
            return p.get("sale") if self.live else p.get("regular")
        cur = self.c
        for part in key.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        return cur if isinstance(cur, str) else None

    def hub(self, kind, src, to=None):
        h = self.c.get("hub", {})
        u = f"{h.get('base', '')}/{kind}/{h.get('slug', '')}?src={quote(src, safe='')}"
        return u + "&to=" + quote(to, safe="") if to else u


class PageReader(HTMLParser):
    """Collects the FAQ, the H1, the breadcrumbs, the canonical, the description and the dates."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.faq, self.stack, self.faq_depth = [], [], None
        self.in_details = self.in_summary = False
        self.q = self.a = ""
        self.h1, self.in_h1 = "", False
        self.crumbs, self.in_crumbs, self.crumb_href, self.crumb_text = [], None, None, ""
        self.canonical = self.description = self.title = ""
        self.checked = self.published = ""
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag not in ("br", "img", "input", "meta", "link", "source", "hr", "wbr"):
            self.stack.append(tag)
        if "faq" in classes and self.faq_depth is None:
            self.faq_depth = len(self.stack)
        if tag == "details" and self.faq_depth is not None:
            self.in_details, self.q, self.a = True, "", ""
        if tag == "summary" and self.in_details:
            self.in_summary = True
        if tag == "h1":
            self.in_h1 = True
        if tag == "title":
            self.in_title = True
        if tag == "nav" and "crumbs" in classes:
            self.in_crumbs = len(self.stack)
        if tag == "a" and self.in_crumbs:
            self.crumb_href, self.crumb_text = a.get("href"), ""
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href", "")
        if tag == "meta" and a.get("name") == "description":
            self.description = a.get("content", "")
        if tag == "time" and "data-checked" in a:
            self.checked = a.get("datetime", "")
        if tag == "time" and "data-published" in a:
            self.published = a.get("datetime", "")

    def handle_endtag(self, tag):
        if tag == "summary" and self.in_summary:
            self.in_summary = False
        elif tag == "details" and self.in_details:
            self.in_details = False
            self.faq.append((" ".join(self.q.split()), " ".join(self.a.split())))
        elif tag == "h1":
            self.in_h1 = False
        elif tag == "title":
            self.in_title = False
        elif tag == "a" and self.in_crumbs and self.crumb_href is not None:
            self.crumbs.append((" ".join(self.crumb_text.split()), self.crumb_href))
            self.crumb_href = None
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
            if self.faq_depth is not None and len(self.stack) < self.faq_depth:
                self.faq_depth = None
            if self.in_crumbs and len(self.stack) < self.in_crumbs:
                self.in_crumbs = None

    def handle_data(self, d):
        if self.in_summary:
            self.q += d
        elif self.in_details:
            self.a += d
        if self.in_h1:
            self.h1 += d
        if self.in_title:
            self.title += d
        if self.crumb_href is not None:
            self.crumb_text += d


def graph(kind, cfg, v, page):
    site, org, person, app, price = (cfg.get(k, {}) for k in ("site", "org", "person", "app", "price"))
    base = (site.get("url") or "").rstrip("/")
    ids = {"org": base + "/#org", "site": base + "/#website", "person": base + "/#person", "app": base + "/#app"}
    o = {"@type": "Organization", "@id": ids["org"], "name": org.get("name"), "legalName": org.get("legal_name"),
         "url": org.get("url"), "logo": site.get("logo"),
         "address": {"@type": "PostalAddress", "addressLocality": org.get("city"), "addressRegion": org.get("region"),
                     "addressCountry": org.get("country")}}
    w = {"@type": "WebSite", "@id": ids["site"], "name": site.get("name"), "url": base + "/",
         "inLanguage": site.get("language", "en"), "publisher": {"@id": ids["org"]}}
    p = {"@type": "Person", "@id": ids["person"], "name": person.get("name"), "url": person.get("url"),
         "worksFor": {"@id": ids["org"]}, "homeLocation": {"@type": "Place", "name": f"{org.get('city')}, {org.get('region')}"}}
    offers = []
    if app.get("has_free"):
        offers.append({"@type": "Offer", "name": app.get("free_name"), "price": "0", "priceCurrency": price.get("currency"),
                       "url": base + "/download/"})
    paid = {"@type": "Offer", "name": app.get("paid_name"), "priceCurrency": price.get("currency"),
            "price": price.get("sale_amount") if v.live else price.get("regular_amount"), "url": base + "/pricing/",
            "availability": "https://schema.org/InStock"}
    if v.live and v.ends:
        paid["priceValidUntil"] = v.ends.date().isoformat()
    offers.append(paid)
    released = app.get("released", True)
    a = {"@type": "SoftwareApplication", "@id": ids["app"], "name": app.get("name"), "url": base + "/",
         "applicationCategory": app.get("category"), "operatingSystem": app.get("os"),
         "publisher": {"@id": ids["org"]}, "author": {"@id": ids["person"]}}
    if app.get("software_requirements"):
        a["softwareRequirements"] = app["software_requirements"]
    if released:
        a.update(softwareVersion=app.get("version"), offers=offers)
    faq = None
    if page.faq:
        faq = {"@type": "FAQPage", "@id": (page.canonical or base + "/") + "#faq",
               "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": ans}}
                              for q, ans in page.faq]}
    # Every page carries a WebPage with dateModified, so search and the AI
    # assistants always see when it was last checked.
    modified = page.checked or v.now.date().isoformat()
    wp = {"@type": "WebPage", "@id": (page.canonical or base + "/") + "#webpage", "url": page.canonical or base + "/",
          "name": " ".join(page.title.split()), "description": page.description, "isPartOf": {"@id": ids["site"]},
          "inLanguage": site.get("language", "en"), "dateModified": modified}
    if kind in ("home", "pricing", "download"):
        wp["about"] = {"@id": ids["app"]}
    out = []
    if kind == "home":
        out = [o, w, p, a]
    elif kind in ("pricing", "download"):
        out = [a] if released else [o, a]
    elif kind == "about":
        out = [o, p]
    elif kind == "page":
        out = [o]
    elif kind == "article":
        art = {"@type": "Article", "headline": " ".join(page.h1.split()) or page.title.strip(),
               "description": page.description, "url": page.canonical, "mainEntityOfPage": page.canonical,
               "dateModified": modified, "datePublished": page.published or modified,
               "author": {"@id": ids["person"]}, "publisher": {"@id": ids["org"]}}
        crumb_base = page.canonical or base + "/"
        crumbs = [{"@type": "ListItem", "position": i + 1, "name": n,
                   "item": urljoin(crumb_base, h)} for i, (n, h) in enumerate(page.crumbs)]
        crumbs.append({"@type": "ListItem", "position": len(crumbs) + 1, "name": art["headline"], "item": page.canonical})
        out = [art, {"@type": "BreadcrumbList", "itemListElement": crumbs}, p]
    else:
        sys.exit(f"unknown jsonld kind: {kind}")
    if kind != "article":
        out.append(wp)
    if faq and kind != "page":
        out.append(faq)
    return {"@context": "https://schema.org", "@graph": out}


def minify(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css)
    css = re.sub(r"\s*([{};,>])\s*", r"\1", css)
    return css.replace(";}", "}").strip()


ATTR = re.compile(r'([\w:-]+)(?:\s*=\s*"([^"]*)")?')


def stamp(text, v, cfg):
    def cfg_text(m):
        val = v.get(m.group(3))
        if not val:
            return m.group(0)
        return m.group(1) + html.escape(val, quote=False) + m.group(5)
    text = re.sub(r'(<(\w+)\b[^>]*\bdata-cfg="([^"]+)"[^>]*>)([^<]*)(</\2>)', cfg_text, text)

    def link(m):
        tag = m.group(0)
        attrs = dict((k, val) for k, val in ATTR.findall(tag[2:-1]))
        src = attrs.get("data-src")
        if not src:
            return tag
        if "data-dl" in attrs:
            k = attrs.get("data-dl") or "auto"
            platform = "mac" if k == "auto" else k
            if cfg["app"].get("released") is not True or not cfg.get("downloads", {}).get(platform):
                return tag
            href = f"/dl/?platform={platform}"
        elif "data-buy" in attrs:
            if cfg["app"].get("released") is not True:
                return tag
            href = f"/buy/?src={quote(src, safe='')}"
        elif "data-store" in attrs:
            to = cfg.get("store", {}).get("url")
            if not to:
                return tag
            href = v.hub("dl", src, to)
        else:
            return tag
        href = html.escape(href)
        tag = re.sub(r'\bhref="[^"]*"', f'href="{href}"', tag) if 'href="' in tag else tag[:-1] + f' href="{href}">'
        if 'rel="' not in tag:
            tag = tag[:-1] + ' rel="nofollow noopener">'
        elif "noopener" not in (attrs.get("rel") or "").split():
            tag = re.sub(r'\brel="([^"]*)"', r'rel="\1 noopener"', tag)
        return tag
    text = re.sub(r"<a\b[^>]*\bdata-(?:dl|buy|store)\b[^>]*>", link, text)

    def cost_line(m):
        k = cfg.get("cost_compare") or {}
        try:
            n, y = float(k.get("price_amount") or ""), int(k.get("years") or "")
        except ValueError:
            n = y = None
        if not k.get("rival") or n is None or not y:
            return m.group(1) + " hidden></p>"
        sym = k.get("currency_symbol", "")
        num = lambda x: f"{int(x):,}" if x == int(x) else f"{x:,.2f}"
        src = re.sub(r"^https?://(www\.)?", "", k.get("source_url", "")).rstrip("/")
        link = f'<a href="{html.escape(k.get("source_url", ""))}" rel="nofollow noopener">{html.escape(src)}</a>'
        vals = {"rival": k.get("rival"), "price": sym + num(n), "period": k.get("period", ""), "years": str(y),
                "total": sym + num(n * y), "read": k.get("read", ""), "source": "\0"}
        text = re.sub(r"\{(\w+)\}", lambda mm: vals.get(mm.group(1), mm.group(0)), k.get("format", ""))
        a, _, b = text.partition("\0")
        return m.group(1) + ">" + html.escape(a, quote=False) + link + html.escape(b, quote=False) + "</p>"
    text = re.sub(r'(<p class="pc-cost" data-cost-compare)[^>]*>.*?</p>', cost_line, text, flags=re.S)

    def sale_only(m):
        tag = m.group(0)
        has = re.search(r"\shidden(?=[\s>])", tag)
        if v.live and has:
            return re.sub(r"\shidden(?=[\s>])", "", tag, count=1)
        if not v.live and not has:
            return tag[:-1] + " hidden>"
        return tag
    return re.sub(r"<\w+\b[^>]*\bdata-sale-only\b[^>]*>", sale_only, text)


def schema_scripts(data):
    """Keep each JSON-LD block under the inline budget without dropping nodes."""
    def encode(value, **options):
        return json.dumps(value, ensure_ascii=False, **options).replace("</", "<\\/")

    def fits(block):
        return len(block.encode("utf-8")) + 2 <= 2_000  # Surrounding newlines.

    block = encode(data, indent=1)
    if fits(block):
        blocks = [block]
    else:
        block = encode(data, separators=(",", ":"))
        blocks = [block]
        if not fits(block):
            if "@graph" not in data:
                raise ValueError("a JSON-LD block exceeds 2 KB")
            base = {key: value for key, value in data.items() if key != "@graph"}
            blocks = [encode({**base, "@graph": [node]}, separators=(",", ":")) for node in data["@graph"]]
            if not all(map(fits, blocks)):
                raise ValueError("a JSON-LD node exceeds 2 KB")
    return "\n".join(f'<script type="application/ld+json">\n{block}\n</script>' for block in blocks)


def build(path, cfg, v, critical, look, studio_css):
    text = open(path, encoding="utf-8").read()
    m = BEGIN.search(text)
    new = stamp(text, v, cfg)
    new = stamp_look(new, look, studio_css)
    if critical is not None:
        new = re.sub(r"<style data-kit-critical>.*?</style>", lambda _: f"<style data-kit-critical>{critical}</style>", new, flags=re.S)
    if m:
        page = PageReader()
        page.feed(new)
        if not page.checked and (previous := re.search(r'"dateModified"\s*:\s*"(\d{4}-\d{2}-\d{2})"', m[0])):
            page.checked = previous[1]
        scripts = schema_scripts(graph(m.group(1), cfg, v, page))
        new = BEGIN.sub(lambda _: f"<!-- jsonld:begin {m.group(1)} -->\n{scripts}\n<!-- jsonld:end -->", new, count=1)
    return text, new


def load_styles(css_path, look_type):
    if css_path is None:
        if look_type == "studio":
            sys.exit("Studio needs starter-critical.css in the site folder.")
        return None, None
    with open(css_path, encoding="utf-8") as f:
        css = f.read()
    studio_css = None
    if look_type == "studio":
        studio = STUDIO_CSS.search(css)
        studio_css = minify(studio[1]) if studio else ""
        faces = re.findall(r"@font-face\{[^}]*\}", studio_css, re.I)
        urls = re.findall(r"""url\(\s*['"]?(/fonts/clashdisplay-(?:500|600)\.woff2)['"]?\s*\)""", "".join(faces))
        if len(set(urls)) != 2:
            sys.exit(f"{css_path}: copy the Studio font block from the kit's starter-critical.css.")
    return minify(css), studio_css


def write_pages(changes):
    no_hard_links = (errno.EXDEV, errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.EMLINK)
    interrupted = False

    def record_interrupt(signum, frame):
        nonlocal interrupted
        interrupted = True

    def check_interrupt():
        if interrupted:
            raise KeyboardInterrupt

    # Stage each page beside its target so replacement stays on the same filesystem.
    with ExitStack() as cleanup:
        staged = []
        path = None
        try:
            with ExitStack() as signal_scope:
                if current_thread() is main_thread():
                    # A launcher may ignore SIGINT. Defer it until cleanup owns any new files.
                    previous = signal.signal(signal.SIGINT, record_interrupt)
                    signal_scope.callback(signal.signal, signal.SIGINT, previous)
                for path, new in changes:
                    target = os.path.realpath(path)
                    check_interrupt()
                    folder = cleanup.enter_context(TemporaryDirectory(prefix=".kit-build-", dir=os.path.dirname(target)))
                    check_interrupt()
                    original = os.path.join(folder, "original")
                    updated = os.path.join(folder, "updated")
                    try:
                        os.link(target, original)
                    except OSError as e:
                        check_interrupt()
                        if e.errno not in no_hard_links:
                            raise
                        shutil.copy2(target, original)
                    check_interrupt()
                    with open(updated, "w", encoding="utf-8") as f:
                        f.write(new)
                    check_interrupt()
                    shutil.copymode(target, updated)
                    check_interrupt()
                    staged.append((path, target, original, updated))
            check_interrupt()
        except (OSError, KeyboardInterrupt) as e:
            message = f"could not stage page: {str(e) or type(e).__name__}"
            if path is not None:
                message = f"{path}: {message}"
            if isinstance(e, KeyboardInterrupt):
                print(message, file=sys.stderr)
                sys.exit(130)
            sys.exit(message)

        path = None
        try:
            for path, target, original, updated in staged:
                # Copying over a live page would leave it partial if the copy failed.
                os.replace(updated, target)
        except BaseException as error:
            failed = []
            for page, target, original, updated in reversed(staged):
                # The rename may finish just before an interrupt reaches Python.
                if os.path.exists(updated):
                    continue
                try:
                    os.replace(original, target)
                except BaseException as e:
                    if os.path.exists(original):
                        failed.append(f"{page}: {str(e) or type(e).__name__}")
            if failed or isinstance(error, (OSError, KeyboardInterrupt)):
                message = f"Could not replace page: {str(error) or type(error).__name__}"
                if path is not None:
                    message = f"{path}: {message}"
                if failed:
                    message += ". Rollback failed. Pages left updated: " + " | ".join(failed)
                if isinstance(error, KeyboardInterrupt):
                    print(message, file=sys.stderr)
                    sys.exit(130)
                sys.exit(message)
            raise


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("site")
    ap.add_argument("--config")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--now")
    ap.add_argument("--css")
    a = ap.parse_args()
    css_path = a.css or next((c for c in (os.path.join(a.site, "starter-critical.css"),
                                         os.path.join(os.path.dirname(os.path.abspath(__file__)), "starter-critical.css"))
                              if os.path.isfile(c)), None)
    cfg_path = a.config or os.path.join(a.site, "site-config.js")
    cfg = load_config(cfg_path)
    try:
        look = site_look(cfg)
    except ValueError as e:
        sys.exit(f"{cfg_path}: {e}")
    critical, studio_css = load_styles(css_path, look["type"])
    now = parse_iso(a.now) if a.now else datetime.now(timezone.utc)
    v = Values(cfg, now)
    changes = []

    def walk_error(error):
        sys.exit(str(error))

    for root, dirs, files in os.walk(a.site, onerror=walk_error):
        dirs[:] = [d for d in dirs if d not in ("shots", "node_modules", ".git", "components")]
        for f in sorted(files):
            if not f.endswith(".html"):
                continue
            p = os.path.join(root, f)
            try:
                old, new = build(p, cfg, v, critical, look, studio_css)
            except ValueError as e:
                sys.exit(f"{p}: {e}")
            if old != new:
                changes.append((p, new))
    if not a.check:
        write_pages(changes)
    for path, _ in changes:
        print(f"out of date: {path}" if a.check else f"wrote {path}")
    print(f"sale {'running' if v.live else 'not running'}; {len(changes)} page(s) {'out of date' if a.check else 'updated'}")
    sys.exit(1 if a.check and changes else 0)


if __name__ == "__main__":
    main()
