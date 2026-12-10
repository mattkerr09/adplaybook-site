#!/usr/bin/env python3
"""Check the AdPlaybook site bar on disk, using only the standard library."""

from collections import Counter
from datetime import datetime
from itertools import combinations
import json
from pathlib import Path
import re
from runpy import run_path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urljoin, urlsplit


TOOLS = Path(__file__).resolve().parent
LAUNCH = run_path(str(TOOLS / "test_launch_pages.py"))
SITE, BASE, HOST = (LAUNCH[key] for key in ("SITE", "BASE", "HOST"))
LAUNCH_ROUTES = LAUNCH["LAUNCH_PAGES"] | {"/", "/contact/"}
CHECK_LIVE = run_path(str(TOOLS / "check_live_urls.py"))["check"]
KIT = run_path(str(TOOLS / "jsonld.py"))
LOAD_CONFIG = KIT["load_config"]
WHOLE = run_path(str(TOOLS / "test_whole_site.py"))
NOINDEX = WHOLE["NOINDEX"]
LOCAL_PATH = WHOLE["LOCAL_PATH"]
STATS_SCRIPT = WHOLE["STATS_SCRIPT"]
IMAGE_TYPES = frozenset(".apng .avif .bmp .gif .ico .jfif .jpeg .jpg .png .svg .svgz .tif .tiff .webp".split())
FONT_TYPES = frozenset(".woff .woff2 .ttf .otf .eot .ttc".split())
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
CSS_URL = r"""url\(\s*['"]?([^\s'"()]+)['"]?\s*\)"""
CSS_IMPORT = re.compile(r"""@import\s+(?:"([^"]+)"|'([^']+)'|""" + CSS_URL + ")", re.I)
CSS_TOKEN = re.compile(r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|[{};]""")
HTTP_URL = re.compile(r"""(?:(?:https?):)?//[\w.-]+(?::\d+)?(?:[/\?\#][^\s'"`<>()\\]*)?""", re.I)
PUBLIC_HOST = re.compile(r"\b(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}\b", re.I)
PRIVATE_HOST = re.compile(r"(?:^|[.-])(?:local|localhost|test|invalid|example|internal|staging|preview|dev|uat)(?:[.-]|$)", re.I)
CONTROLS = {"input", "textarea", "select", "button", "meter", "output", "progress"}
DATA_SCRIPTS = {"application/ld+json", "application/json", "importmap", "speculationrules"}
JS_IMPORT = re.compile(
    r"""\b(?:import\s*(?:\(\s*|[^;'"`]*?\bfrom\s*)?|export\s+[^;'"`]*?\bfrom\s*)['"]([^'"]+)['"]"""
)
TEXT_BLOCKS = LAUNCH["BLOCK_TAGS"] | {"br", "caption", "h4", "h5", "h6", "ol", "ul"}
WORD = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*|\d+(?:[.,]\d+)*")
SYLLABLES = {"adplaybook": 3, "ai": 2, "email": 2, "faq": 3, "ios": 3, "macos": 3,
             "seo": 3, "ui": 2, "url": 3, "youtube": 2}
COMPANY = "https://kerrandcompanyholdings.com/"
# Public product domains named in the site bar, blueprint and launch setup notes.
SIBLINGS = frozenset("bedsidereader.com builtbykerr.com cardlifeboat.com chartcottage.com "
                     "checkengineseo.com counttwice.app crispvideo.app grammarnest.com gridhound.app "
                     "kerrandcompanyholdings.com marginlamp.com matthewkerr.dev mindtheminutes.com "
                     "outlier.host stitchograph.com studytin.com".split())


def normal(text):
    return " ".join(text.split())


def rels(item):
    return set(item.attrs.get("rel", "").lower().split())


def has_class(item, name):
    return name in item.attrs.get("class", "").split()


class Page(WHOLE["Page"]):
    def __init__(self, path):
        self.body_text = []
        self.main_text = []
        super().__init__(path)
        self.ids = {}
        for item in self.elements:
            if item.attrs.get("id"):
                self.ids.setdefault(item.attrs["id"], []).append(item)

    def handle_starttag(self, tag, attrs):
        parents = tuple(self.open)
        super().handle_starttag(tag, attrs)
        item = self.elements[-1]
        item.parents = parents
        item.attr_names = [name for name, _ in attrs]
        if tag in TEXT_BLOCKS:
            self.text_break()

    def handle_endtag(self, tag):
        if tag in TEXT_BLOCKS:
            self.text_break()
        super().handle_endtag(tag)

    def text_break(self):
        self.body_text.append("\0")
        self.main_text.append("\0")

    def handle_data(self, data):
        super().handle_data(data)
        tags = {item.tag for item in self.open}
        if "body" in tags and not tags & {"script", "style", "svg", "template"} and not any(
            "hidden" in item.attrs and item.attrs.get("id") != "sub-form"
            or item.attrs.get("aria-hidden", "").lower() == "true"
            or "data-checked" in item.attrs for item in self.open
        ):
            self.body_text.append(data)
            if "main" in tags and not tags & {"header", "nav", "footer"}:
                self.main_text.append(data)


def local_file(value, route):
    if not value.strip():
        return None
    try:
        url = urlsplit(urljoin(BASE + route, value))
        if url.hostname != HOST or url.scheme != "https" or url.port not in (None, 443) or url.username is not None:
            return None
        path = (SITE / unquote(url.path).lstrip("/")).resolve()
    except (ValueError, OSError):
        return None
    return path if path.is_relative_to(SITE) and path.is_file() else None


def css_rules(text, context=()):
    """Read the flat declarations in our stylesheets, including nested at-rules."""
    start = 0
    for match in CSS_TOKEN.finditer(text):
        token = match[0]
        if token == ";":
            start = match.end()  # Skip @import and other at-rules with no block.
        if token != "{":
            continue
        selector = text[start:match.start()].strip()
        depth = 1
        for end in CSS_TOKEN.finditer(text, match.end()):
            depth += (end[0] == "{") - (end[0] == "}")
            if depth == 0:
                break
        else:
            return
        closing = end.start()
        body = text[match.end():closing]
        if selector.startswith(("@media", "@supports", "@layer", "@container")):
            yield from css_rules(body, (*context, selector))
        else:
            yield selector, dict(re.findall(r"([\w-]+)\s*:\s*([^;{}]+)", body)), context
        yield from css_rules(text[closing + 1:], context)
        return


def page_css(page):
    """Return the linked, imported and inline CSS, with its URL for relative assets."""
    blocks, errors, loaded = [], [], set()

    def add_file(value, route):
        path = local_file(value, route)
        if not path:
            errors.append(f"stylesheet {value!r} must be a local file")
        elif path not in loaded:
            loaded.add(path)
            add_css(path.read_bytes().decode("utf-8"), "/" + path.relative_to(SITE).as_posix())

    def add_css(text, route):
        blocks.append((text, route))
        for match in CSS_IMPORT.finditer(CSS_COMMENT.sub("", text)):
            add_file(next(value for value in match.groups() if value is not None), route)

    for item in page.with_tag("link"):
        if "stylesheet" in rels(item):
            add_file(item.attrs.get("href", ""), page.route)
    for item in page.with_tag("style"):
        add_css("".join(item.text), page.route)
    return blocks, errors


def item_text(item, page):
    named = item.attrs.get("aria-label", "")
    targets = [target for name in item.attrs.get("aria-labelledby", "").split()
               for target in page.ids.get(name, ())]
    if targets:
        named = " ".join(target.value for target in targets)
    return normal(named or item.value)


def focusable(item):
    if any({"hidden", "inert"} & ancestor.attrs.keys() or ancestor.tag in {"template", "noscript"}
           for ancestor in (*item.parents, item)):
        return False
    attrs = item.attrs
    if ("disabled" in attrs or attrs.get("type", "").lower() == "hidden"
            or attrs.get("tabindex", "").strip().startswith("-")):
        return False
    return ("tabindex" in attrs or attrs.get("contenteditable", "").lower() in {"true", "plaintext-only"}
            or ("contenteditable" in attrs and not attrs["contenteditable"])
            or item.tag in {"button", "select", "textarea", "input", "summary", "iframe"}
            or (item.tag in {"a", "area"} and "href" in attrs)
            or (item.tag in {"audio", "video"} and "controls" in attrs))


def check_access(page, rules):
    errors = {}

    def record(name, details):
        if details:
            errors[name] = details if isinstance(details, list) else [details]

    html = page.with_tag("html")
    record("HTML language", "need one lang on html" if len(html) != 1 or html[0].attr_names.count("lang") != 1
           or not re.fullmatch(r"[a-z]{2,8}(?:-[a-z0-9]{1,8})*", html[0].attrs.get("lang", ""), re.I) else "")
    viewport = page.meta("viewport")
    zoom = dict((key.lower(), value.lower()) for key, value in re.findall(
        r"([\w-]+)\s*=\s*([^,;\s]+)", viewport[0] if len(viewport) == 1 else ""))
    max_scale = zoom.get("maximum-scale", "2")
    record("Zoomable viewport", "missing viewport or zoom blocked" if len(viewport) != 1 or not viewport[0].strip()
           or zoom.get("user-scalable") in {"no", "0", "false"} or not re.fullmatch(r"\d+(?:\.\d*)?|\.\d+", max_scale)
           or float(max_scale) < 2 else "")
    mains = page.with_tag("main")
    record("One main landmark", "need one main landmark" if len(mains) != 1 else "")
    first = next((item for item in page.elements if focusable(item)), None)
    skip = first and first.tag == "a" and len(mains) == 1 and mains[0].attrs.get("id") and (
        first.attrs.get("href") == "#" + mains[0].attrs["id"]
        and len(page.ids[mains[0].attrs["id"]]) == 1 and item_text(first, page))
    record("Skip link first", "first focusable element must link to main" if not skip else "")
    headings = [item for item in page.elements if re.fullmatch(r"h[1-6]", item.tag)]
    record("Heading order", (["first heading must be h1"] if not headings or headings[0].tag != "h1" else [])
           + [f"line {b.line}: {a.tag} to {b.tag}" for a, b in zip(headings, headings[1:])
              if int(b.tag[1]) > int(a.tag[1]) + 1])
    labels = page.with_tag("label")
    missing = []
    for item in page.elements:
        kind = item.attrs.get("type", "").lower()
        if item.tag not in CONTROLS or item.tag == "input" and kind == "hidden":
            continue
        if (normal(item.attrs.get("aria-label", "")) or item.attrs.get("aria-labelledby") and any(
                len(page.ids.get(name, [])) == 1 and page.ids[name][0].value
                for name in item.attrs["aria-labelledby"].split())):
            continue
        if item.tag == "button" and item.value:
            continue
        if item.tag == "input" and kind in {"button", "submit", "reset", "image"} and (
            normal(item.attrs.get("value", "")) or normal(item.attrs.get("alt", ""))
        ):
            continue
        if not any(label.value and (("for" in label.attrs and label.attrs["for"]
                    and page.ids.get(label.attrs["for"]) == [item])
                    or ("for" not in label.attrs and any(label is parent for parent in item.parents)))
                   for label in labels):
            missing.append(f"line {item.line}: unlabeled {item.tag}")
    record("Form control labels", missing)
    record("Image alt and dimensions", [f"line {item.line}: need alt and positive width and height"
           for item in page.with_tag("img") if "alt" not in item.attrs or any(
               not re.fullmatch(r"[1-9]\d*", item.attrs.get(key, "").strip()) for key in ("width", "height")
           )])
    bad_links = []
    for item in page.with_tag("a"):
        if "href" not in item.attrs:
            continue
        alternatives = [img.attrs.get("alt", "") for img in page.with_tag("img")
                        if any(item is parent for parent in img.parents)]
        label = normal(item_text(item, page) or " ".join(alternatives)).lower()
        if not label or {label, normal(item.value).lower()} & {"click here", "here"}:
            bad_links.append(f"line {item.line}: use descriptive link text")
    record("Link text", bad_links)
    headers = page.with_tag("th")
    record("Table headers and scope", [
        *(f"line {item.line}: table has no headers" for item in page.with_tag("table")
          if not any(next((parent for parent in reversed(th.parents) if parent.tag == "table"), None) is item
                     for th in headers)),
        *(f"line {th.line}: th needs scope" for th in headers
          if th.attrs.get("scope", "").lower() not in {"row", "col", "rowgroup", "colgroup"}),
    ])
    record("No positive tabindex", [f"line {item.line}: positive tabindex" for item in page.elements
           if re.match(r"^\s*\+?0*[1-9]", item.attrs.get("tabindex", ""))])
    focus = next((decl["outline"] for selector, decl, _ in reversed(rules)
                  if selector == ":focus-visible" and "outline" in decl), "")
    record("Visible focus style", "need a visible :focus-visible outline" if not re.search(
        r"\b[1-9]\d*px\s+(?:solid|double|dotted|dashed)\s+", focus) else "")
    record("Reduced motion", "need a reduced-motion rule that stops animation and transitions" if not any(
        {"animation", "transition"} <= decl.keys() and all(decl[key].strip().startswith("none")
        for key in ("animation", "transition")) and any(
            re.search(r"prefers-reduced-motion\s*:\s*reduce\b", parent) for parent in parents
        ) for _, decl, parents in rules
    ) else "")
    return errors


def color(value, tokens):
    value = value.strip().lower()
    if match := re.fullmatch(r"var\((--[\w-]+)\)", value):
        return color(tokens[match[1]], tokens)
    if match := re.fullmatch(r"color-mix\(in srgb,\s*(.+?)\s+([\d.]+)%,\s*(.+)\)", value):
        weight = float(match[2]) / 100
        return tuple(weight * a + (1 - weight) * b for a, b in
                     zip(color(match[1], tokens), color(match[3], tokens)))
    if match := re.fullmatch(r"#([a-f0-9]{3}|[a-f0-9]{6})", value):
        digits = match[1]
        if len(digits) == 3:
            digits = "".join(digit * 2 for digit in digits)
        return tuple(int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4))
    raise ValueError(f"unsupported palette color {value!r}")


def contrast(first, second):
    def luminance(rgb):
        return sum(weight * (channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4)
                   for weight, channel in zip((.2126, .7152, .0722), rgb))
    lo, hi = sorted((luminance(first), luminance(second)))
    return (hi + .05) / (lo + .05)


def palette(rules):
    """Check shared foregrounds and the borders used to find controls in both themes."""
    dark, light, manual = {}, {}, {}
    for selector, decl, parents in rules:
        if selector == ":root" and not parents:
            dark.update(decl)
        elif 'data-scheme="dark"' in selector and any("prefers-color-scheme:light" in part.replace(" ", "")
                                                       for part in parents):
            light.update(decl)
        elif selector == ':root[data-scheme="light"]':
            manual.update(decl)
    surfaces = ("--black", "--panel", "--panel-2", "--card")
    text = ("--white", "--grey", "--grey-dim", "--em", "--accent-fg", "--accent-text",
            "--ok", "--bad", "--bad-text", "--warn")
    focus = next((values["outline"].strip().split()[-1] for selector, values, _ in reversed(rules)
                  if selector == ":focus-visible" and "outline" in values), "")
    pairs = [(fg, bg, 4.5) for fg in text for bg in surfaces]
    pairs += [("--accent-ink", bg, 4.5) for bg in ("--accent", "--btn-top", "--btn-top-hover", "--btn-bottom-hover")]
    pairs += [(fg, bg, 3) for fg in ("--hair-lit", focus) for bg in surfaces]
    errors = []
    for name, overrides in (("dark", dark), ("light", light), ("manual light", manual)):
        if not overrides:
            errors.append(f"missing {name} palette")
            continue
        tokens = dark | overrides
        for fg, bg, minimum in pairs:
            try:
                ratio = contrast(color(tokens.get(fg, fg), tokens), color(tokens[bg], tokens))
            except (KeyError, ValueError, RecursionError) as error:
                errors.append(f"{name}: {error}")
                continue
            if ratio < minimum:
                errors.append(f"{name}: {fg} on {bg} is {ratio:.2f}:1, needs {minimum}:1")
    return list(dict.fromkeys(errors))


def font_checks(page, css):
    errors = []
    for text, route in css:
        for selector, decl, _ in css_rules(CSS_COMMENT.sub("", text)):
            if selector.lower() != "@font-face":
                continue
            values = re.findall(CSS_URL, decl.get("src", ""), re.I)
            if decl.get("font-display", "").strip().lower() not in {"auto", "block", "swap", "fallback", "optional"}:
                errors.append(f"{route}: font face needs font-display")
            if not values and re.fullmatch(r"""local\(\s*['"][^'"]+['"]\s*\)""", decl.get("src", "").strip()):
                continue  # Metric-matched system font. No downloadable file.
            if not values:
                errors.append(f"{route}: downloadable font needs a local source")
            for value in values:
                path = local_file(value, route)
                if not path or path.suffix.lower() != ".woff2" or path.read_bytes()[:4] != b"wOF2":
                    errors.append(f"{route}: font {value!r} must be a local woff2")
        for value in re.findall(CSS_URL, CSS_COMMENT.sub("", text), re.I):
            if re.search(r"\.(?:woff2?|ttf|otf|eot|ttc)(?:[?#]|$)", value, re.I) and (
                not (path := local_file(value, route)) or path.suffix.lower() != ".woff2"
            ):
                errors.append(f"{route}: font {value!r} must be a local woff2")
    for item in page.with_tag("link"):
        if item.attrs.get("as", "").lower() == "font":
            path = local_file(item.attrs.get("href", ""), page.route)
            if not path or path.suffix.lower() != ".woff2" or path.read_bytes()[:4] != b"wOF2":
                errors.append(f"line {item.line}: font preload must be local woff2")
    return errors


def page_scripts(page, scripts):
    files, errors = set(), []
    inline = 0

    def add_file(value, route):
        path = local_file(value, route)
        if not path:
            errors.append(f"{route}: script {value!r} must be a local same-origin file")
        elif path not in files:
            files.add(path)
            imports(path.read_text(encoding="utf-8"), "/" + path.relative_to(SITE).as_posix())

    def imports(source, route):
        for value in JS_IMPORT.findall(source):
            add_file(value, route)

    for item in scripts:
        if "src" in item.attrs:
            src = item.attrs["src"]
            if STATS_SCRIPT.fullmatch(src):
                continue
            if src == "/plausible-init.js":
                if not local_file(src, page.route):
                    errors.append(f"{page.route}: missing {src}")
                continue
            add_file(src, page.route)
        elif item.attrs.get("type", "").lower() not in DATA_SCRIPTS:
            inline += 1
            imports(item.value, page.route)
    for item in page.with_tag("link"):
        if "modulepreload" in rels(item) or ("preload" in rels(item) and item.attrs.get("as") == "script"):
            add_file(item.attrs.get("href", ""), page.route)
    count = len(files) + inline
    return errors + ([f"{count} scripts including imports"] if count > 2 else [])


def check_weight(page, css, css_errors):
    scripts = page.with_tag("script")
    total_css = sum(len(text.encode()) for text, _ in css) + sum(
        len(item.attrs.get("style", "").encode()) for item in page.elements)
    return {
        "HTML under 150 KB": [f"{page.path.stat().st_size} bytes"] if page.path.stat().st_size >= 150_000 else [],
        "CSS under 80 KB": css_errors + ([f"{total_css} bytes"] if total_css >= 80_000 else []),
        "At most two same-origin scripts including imports": page_scripts(page, scripts),
        "Inline script blocks under 2 KB": [f"line {item.line}: {len(''.join(item.text).encode())} bytes"
           for item in scripts if "src" not in item.attrs and len("".join(item.text).encode()) > 2_000],
        "Local woff2 with font-display": font_checks(page, css),
    }


def png_size(path):
    data = path.read_bytes()[:24]
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) == 24 and data[12:16] == b"IHDR":
        return struct.unpack(">II", data[16:24])
    return ()


def check_head(page):
    errors = {}
    canonical = page.links("canonical")
    errors["One self canonical"] = ["need one self canonical"] if canonical != [BASE + page.route] else []
    for name in ("og:title", "og:description", "og:url", "og:image", "twitter:card", "theme-color"):
        values = page.meta(name)
        if name == "theme-color":
            default = [item.attrs.get("content", "") for item in page.with_tag("meta")
                       if item.attrs.get("name") == name and "media" not in item.attrs]
            valid = len(default) == 1 and all(value.strip() for value in values)
        else:
            valid = len(values) == 1 and bool(values[0].strip())
        if valid and name == "og:url":
            valid = values == canonical
        if valid and name == "og:image":
            path = local_file(values[0], page.route)
            valid = (values[0].startswith(BASE + "/") and path is not None and png_size(path) == (1200, 630))
        if valid and name == "twitter:card":
            valid = values == ["summary_large_image"]
        errors[f"Head {name}"] = [] if valid else [f"missing or invalid {name}"]

    blocks = [item.value for item in page.with_tag("script")
              if item.attrs.get("type", "").lower() == "application/ld+json"]
    schema_errors = [] if blocks else ["missing JSON-LD"]
    for block in blocks:
        try:
            data = json.loads(block)
            json.dumps(data, allow_nan=False)
            if not isinstance(data, (dict, list)):
                schema_errors.append("JSON-LD must contain an object or array")
        except ValueError:
            schema_errors.append("invalid JSON-LD")
    errors["Valid JSON-LD"] = schema_errors

    robots = [token for entry in page.meta("robots") for token in re.split(r"[\s,]+", entry.lower())]
    noindex = bool({"noindex", "none"} & set(robots))
    scoped = any(re.search(r"\b(?:noindex|none)\b", item.attrs.get("content", ""), re.I)
                 for item in page.with_tag("meta") if item.attrs.get("name", "").lower().endswith("bot"))
    errors["Robots noindex only on held pages"] = ["wrong noindex setting"] if (
        noindex != (page.route in NOINDEX) or scoped and page.route not in NOINDEX or len(page.meta("robots")) > 1
    ) else []
    icons = {path.name for item in page.with_tag("link") if "icon" in rels(item)
             and (path := local_file(item.attrs.get("href", ""), page.route))}
    apple = page.links("apple-touch-icon")
    errors["Favicon set"] = [] if (
        {"favicon.svg", "icon-192.png"} <= icons and apple == ["/apple-touch-icon.png"]
        and all(local_file(path, page.route) for path in ("/favicon.svg", "/apple-touch-icon.png", "/icon-192.png"))
        and png_size(SITE / "icon-192.png") == (192, 192)
    ) else ["need the local SVG, 192px PNG and Apple touch icon"]
    return errors


def check_links(page, support_addresses, released):
    errors = {name: [] for name in ("HTTPS links", "Safe external links and new tabs",
                                     "No local or staging links", "Support mailto")}
    editorial, company_links = [], 0
    for item, key, raw in WHOLE["references"](page):
        value = raw.strip()
        label = f"line {item.line}: {value!r}"
        try:
            url = urlsplit(urljoin(BASE + page.route, value))
        except ValueError:
            errors["No local or staging links"].append(label)
            continue
        if url.scheme == "http":
            errors["HTTPS links"].append(label)
        host = url.hostname or ""
        private_web_address = url.scheme in {"http", "https"} and (
            PRIVATE_HOST.search(host) or "." not in host or re.fullmatch(r"[\d.]+", host)
            or ":" in host or host.endswith((".pages.dev", ".github.io"))
        )
        forwarder = (released and item.tag == "a" and key == "href" and "data-forward" in item.attrs
                     and url.scheme == "https" and url.netloc == "kerr-affiliate-hub.kerrco.workers.dev"
                     and page.route in {"/buy/", "/dl/"} and url.path == page.route + "adplaybook")
        if LOCAL_PATH.search(unquote(value)) or url.scheme == "file" or (private_web_address and not forwarder):
            errors["No local or staging links"].append(label)
        if url.scheme == "mailto" and unquote(url.path).lower() not in support_addresses:
            errors["Support mailto"].append(label)
        if item.tag not in {"a", "area"} or key != "href":
            continue
        if (url.scheme in {"http", "https"} and url.netloc != HOST
                or item.attrs.get("target", "").lower() == "_blank") and "noopener" not in rels(item):
            errors["Safe external links and new tabs"].append(label)
        if value == COMPANY:
            company_links += 1
        elif host.removeprefix("www.") in SIBLINGS:
            editorial.append((label, "nofollow" in rels(item)))
    errors["Company and sibling links"] = (["only one company homepage link is allowed"] if company_links > 1 else [])
    if len(editorial) > 1 or any(not nofollow for _, nofollow in editorial):
        errors["Company and sibling links"].extend(label for label, _ in editorial)
    return errors


def url_hosts(text):
    return {urlsplit(match[0]).hostname for match in HTTP_URL.finditer(text)}


def privacy(pages, config):
    # Citations and ordinary links are only opened if the reader chooses to follow them.
    # The config's hub and signup URLs are inputs to site code that can make requests.
    navigation = {("site", "logo"), ("org", "url"), ("person", "url"),
                  ("downloads", "mac"), ("downloads", "win"), ("store", "url"),
                  ("cost_compare", "source_url"), ("checkout", "url")}
    if not any("data-found-box" in item.attrs for page in pages for item in page.elements):
        navigation.add(("hub", "base"))
    used = set()
    for section, fields in config.items():
        if isinstance(fields, dict):
            fields = {key: value for key, value in fields.items() if (section, key) not in navigation}
        used.update(url_hosts(json.dumps(fields)))
    for path in sorted(SITE.rglob("*")):
        if path.suffix not in {".js", ".mjs", ".css"}:
            continue
        source = path.read_text(encoding="utf-8")
        source = re.sub(r"/\* config:begin \*/.*?/\* config:end \*/", "", source, flags=re.S)
        if path.parent == SITE / "tools/ad-size-checker" and path.name in {"specs-data.js", "browser.mjs"}:
            source = re.sub(r'"url"\s*:\s*"[^"]+"', "", source)
        if path.suffix == ".css":
            source = CSS_COMMENT.sub("", source)
        used.update(url_hosts(source))
    for page in pages:
        for item in page.elements:
            attrs = item.attrs
            for key in ("src", "action", "formaction", "poster", "srcset", "imagesrcset"):
                used.update(url_hosts(attrs.get(key, "")))
            if item.tag == "link" and rels(item) & {
                "stylesheet", "icon", "apple-touch-icon", "manifest", "preload", "modulepreload",
                "prefetch", "prerender", "dns-prefetch", "preconnect"
            } or item.tag in {"image", "use", "feimage"}:
                used.update(url_hosts(attrs.get("href", "")))
            if item.tag == "object":
                used.update(url_hosts(attrs.get("data", "")))
            if item.tag == "script" and attrs.get("type", "").lower() not in DATA_SCRIPTS:
                used.update(url_hosts(item.value))
            if item.tag == "style" or "style" in attrs:
                used.update(url_hosts(item.value if item.tag == "style" else attrs["style"]))
    page = next((page for page in pages if page.route == "/privacy/"), None)
    if page is None:
        return ["missing Privacy page"]
    # The desktop app has its own section and its own codebase.
    section = page.ids.get("website-privacy", [])
    if len(section) != 1:
        return ["Privacy needs one website-privacy section"]
    copy = section[0].value
    named = {match[0].lower() for match in PUBLIC_HOST.finditer(copy)}
    stats = "stats.kerrandcompanyholdings.com"
    if stats in used and "Plausible" in copy:
        named.add(stats)
    return [*(f"Privacy omits {host}" for host in sorted(used - named)),
            *(f"Privacy lists {host}, missing from site code" for host in sorted(named - used))]


def syllables(word):
    lower = word.lower()
    if lower in SYLLABLES:
        return SYLLABLES[lower]
    if word.isdecimal():
        return 1
    if word.isupper() and 2 <= len(word) <= 5:
        return len(word) + word.count("W")
    lower = re.sub(r"['’](?:s|d|ll|re|ve|t|m)$", "", lower)
    count = len(re.findall(r"[aeiouy]+", lower))
    if lower.endswith("e") and not re.search(r"[^aeiou]le$", lower):
        count -= 1
    elif lower.endswith(("ed", "es")) and not re.search(r"(?:[td]ed|(?:[csxz]|sh|ch|dg)es)$", lower):
        count -= 1
    return max(count, 1)


def grade(page):
    # Use the main prose and headings. Exclude shared nav, footer and non-reader text.
    paragraphs = ("".join(page.main_text) or "".join(page.body_text)).split("\0")
    sentences = []
    for text in paragraphs:
        text = normal(HTTP_URL.sub(" ", text))
        sentences.extend(words for part in re.split(r"[!?]+|(?<!\d)\.(?=\s|$)|\.(?=\s+[A-Z])", text)
                         if (words := WORD.findall(part)))
    words = [word for sentence in sentences for word in sentence]
    if not words:
        return None
    return .39 * len(words) / len(sentences) + 11.8 * sum(map(syllables, words)) / len(words) - 15.59


def near_duplicates(pages):
    shingles = {}
    for page in pages:
        words = WORD.findall("".join(page.main_text).lower())
        shingles[page.route] = set(zip(words, words[1:], words[2:], words[3:], words[4:]))
    errors = []
    for (first, a), (second, b) in combinations(shingles.items(), 2):
        if a and b and (score := len(a & b) / len(a | b)) >= .5:
            errors.append(f"{first} and {second}: {score:.2f}")
    return errors


def faq_pairs(page):
    reader = KIT["PageReader"]()
    reader.feed(page.path.read_text(encoding="utf-8"))
    reader.close()
    nodes = []
    try:
        for script in page.with_tag("script"):
            if script.attrs.get("type", "").lower() == "application/ld+json":
                node = json.loads(script.value)
                nodes.extend(node.get("@graph", [node]) if isinstance(node, dict) else node)
        faq = [node["mainEntity"] for node in nodes if node.get("@type") == "FAQPage"]
        structured = [(normal(item["name"]), normal(item["acceptedAnswer"]["text"]))
                      for block in faq for item in block]
    except (AttributeError, KeyError, TypeError, ValueError):
        return reader.faq, ["cannot read FAQ structured data"]
    visible = [(normal(question), normal(answer)) for question, answer in reader.faq]
    return visible, (["FAQ JSON-LD does not match the visible questions and answers"]
                     if visible != structured or len(faq) > 1 else [])


def home_structure(page, faq):
    steps = [item for item in page.with_tag("li") if any(has_class(parent, "home-steps") for parent in item.parents)]
    prices = [item for item in page.elements if "data-price-card" in item.attrs]
    final_links = [item for item in page.with_tag("a") if any(has_class(parent, "final") for parent in item.parents)]
    return {
        "Home shows three steps, price card and final link": [] if len(steps) == 3 and len(prices) == 1
        and len(final_links) == 1 and item_text(final_links[0], page) else ["missing home section"],
        "Home has six to ten FAQs": [] if 6 <= len(faq) <= 10 else [f"found {len(faq)} questions"],
    }


def llms_content(text, home_faq):
    errors = []
    questions = re.findall(r"^- \*\*([^\n]+?)\*\* ([^\n]+)$", text, re.M)
    if questions != home_faq:
        errors.append("llms.txt needs the same questions and answers as Home")
    for slug, rival in WHOLE["RIVALS"].items():
        read = datetime.fromisoformat(rival["read_at"].replace("Z", "+00:00"))
        day = f"{read.day} {read:%B %Y}"
        if f"]({BASE}/vs/{slug}/)" not in text or day not in text:
            errors.append(f"llms.txt needs the dated {rival['name']} guide")
    return errors


def hero_media(page, released):
    hero = [item for item in page.elements if any(has_class(parent, "home-hero") for parent in item.parents)]
    images = [item for item in hero if item.tag == "img"]
    videos = [item for item in hero if item.tag == "video"]
    errors = [f"line {item.line}: hero image needs high fetch priority" for item in images
              if item.attrs.get("fetchpriority") != "high"]
    for video in videos:
        if not {"muted", "loop", "playsinline"} <= video.attrs.keys():
            errors.append(f"line {video.line}: hero video needs muted, loop and playsinline")
        if not local_file(video.attrs.get("poster", ""), page.route):
            errors.append(f"line {video.line}: hero video needs a local poster")
        sources = [source.attrs.get("src", "") for source in hero
                   if source.tag == "source" and any(parent is video for parent in source.parents)]
        for url in [video.attrs["src"]] if "src" in video.attrs else sources:
            if not (path := local_file(url, page.route)) or path.stat().st_size >= 3_000_000:
                errors.append(f"line {video.line}: hero video must be local and under 3 MB")
    if released and not images and not videos and not any(has_class(item, "hero-check") for item in hero):
        errors.append("released home needs a product image, video or live tool")
    return errors


def derived_file_check(script, *args):
    result = subprocess.run([sys.executable, "-I", str(TOOLS / script), *args, "--check"],
                            capture_output=True, text=True)
    return (result.stdout + result.stderr).splitlines() if result.returncode else []


def file_checks():
    files = [path for path in SITE.rglob("*") if path.is_file()]
    images = sorted(path for path in files if path.suffix.lower() in IMAGE_TYPES)
    weights = [f"{path.relative_to(SITE)}: {path.stat().st_size} bytes" for path in images
               if path.stat().st_size >= (300_000 if path == SITE / "og.png" else 150_000)]
    fonts = sorted(path for path in files if path.suffix.lower() in FONT_TYPES)
    fonts_bad = [f"{path.relative_to(SITE)} must be woff2" for path in fonts
                 if path.suffix.lower() != ".woff2" or path.read_bytes()[:4] != b"wOF2"]
    return len(images), weights, len(fonts), fonts_bad


def test_live_urls():
    """Use two paths to check exact matches, missing files and duplicate URLs."""
    with TemporaryDirectory() as folder:
        root = Path(folder)
        sitemap = root / "saved.xml"
        root.joinpath("guide").mkdir()
        root.joinpath("index.html").touch()
        page = root / "guide/index.html"
        page.touch()

        def save(second):
            sitemap.write_text(
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<url><loc>{BASE}/</loc></url><url><loc>{BASE}/{second}</loc></url></urlset>",
                encoding="utf-8",
            )

        save("guide/")
        assert CHECK_LIVE(root, sitemap, expected=2) == []
        page.unlink()
        assert any("/guide/ has no index.html" in error for error in CHECK_LIVE(root, sitemap, expected=2))
        (root / "guide.html").touch()
        assert CHECK_LIVE(root, sitemap, expected=2)
        save("")
        assert any("distinct" in error for error in CHECK_LIVE(root, sitemap, expected=2))
        save("%2e%2e/")
        assert any("Invalid live URL" in error for error in CHECK_LIVE(root, sitemap, expected=2))


def main():
    pages = [Page(path) for path in sorted(SITE.rglob("*.html"))]
    if not pages:
        print("FAIL No HTML pages")
        return 1
    results = {}
    grades = {}
    home_faq = []
    contact = next((page for page in pages if page.route == "/contact/"), None)
    addresses = {"support@adplaybook.app"}
    if contact:
        addresses |= set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "".join(contact.main_text).lower()))
    config = LOAD_CONFIG(SITE / "site-config.js")
    released = config["app"].get("released") is True
    for page in pages:
        css, css_errors = page_css(page)
        rules = [rule for text, _ in css for rule in css_rules(CSS_COMMENT.sub("", text))]
        access = check_access(page, rules)
        # Include empty results so checks report the full number of pages scanned.
        checks = {
            **dict.fromkeys(("HTML language", "Zoomable viewport", "One main landmark", "Skip link first",
                             "Heading order", "Form control labels", "Image alt and dimensions", "Link text",
                             "Table headers and scope", "No positive tabindex", "Visible focus style",
                             "Reduced motion"), ()),
            **access, **check_weight(page, css, css_errors), **check_head(page),
            **check_links(page, addresses, released),
        }
        counts = Counter(normal(item.value).casefold() for item in page.with_tag("p") if normal(item.value))
        checks["No repeated paragraphs"] = [repr(value) for value, count in counts.items() if count > 1]
        faq, checks["FAQ text and structured data agree"] = faq_pairs(page)
        if page.route == "/":
            home_faq = faq
            checks.update(home_structure(page, faq))
            checks["Home hero media markup for release state"] = hero_media(page, released)
        for name, errors in checks.items():
            covered, found = results.setdefault(name, ([], []))
            covered.append(page.route)
            found.extend(f"{page.route}: {error}" for error in errors)
        grades[page.route] = grade(page)

    failed = False

    def report(name, count, errors):
        nonlocal failed
        failed |= bool(errors)
        result = "FAIL" if errors else "PASS"
        suffix = ": " + " | ".join(dict.fromkeys(errors)) if errors else ""
        print(f"{result} {name} [{count}]{suffix}")

    for name, (covered, errors) in results.items():
        report(name, f"{len(covered)} pages", errors)

    rules = [rule for path in (SITE / "starter-critical.css", SITE / "starter.css")
             for rule in css_rules(CSS_COMMENT.sub("", path.read_text(encoding="utf-8")))]
    report("Shared contrast at 4.5:1 for text and 3:1 for borders and focus", f"{len(pages)} pages, 3 theme modes", palette(rules))
    images, image_errors, fonts, font_errors = file_checks()
    report("Image file weight", f"{images} files across {len(pages)} pages", image_errors)
    report("Font formats on disk", f"{fonts} files across {len(pages)} pages", font_errors)
    report("Website hosts match Privacy", f"{len(pages)} pages and all site scripts", privacy(pages, config))
    report("Contact lists at most one other mail address", "1 page",
           ["need the Contact page and at most one other address"] if contact is None or len(addresses) > 2 else [])
    report("Main text shingle overlap below 0.5", f"{len(pages)} pages", near_duplicates(pages))
    llms = (SITE / "llms.txt").read_text(encoding="utf-8")
    report("Sitemap, robots.txt and llms.txt match built routes", f"{len(pages)} pages",
           WHOLE["crawl_files"](pages) + WHOLE["crawl_sections"](pages, llms))
    report("llms.txt includes Home FAQs and dated plan guides", "1 file", llms_content(llms, home_faq))
    report("Copy checker limits match saved data", "1 page", derived_file_check("build_checker.py"))
    report("Size checker script is up to date", "1 page", derived_file_check("build_ad_specs.py", "--browser-only"))
    missing = LAUNCH_ROUTES - grades.keys()
    report("Launch reading grade at most 9", f"{len(LAUNCH_ROUTES)} pages",
           [*(f"{route} is missing" for route in sorted(missing)),
            *(f"{route}: {value if value is None else f'{value:.2f}'}" for route, value in grades.items()
              if route in LAUNCH_ROUTES and (value is None or value > 9))])
    for route, value in grades.items():
        mark = " above 9" if value is not None and value > 9 else ""
        print(f"GRADE {route} {value:.2f}{mark}" if value is not None else f"GRADE {route} no body text")
    try:
        test_live_urls()
    except AssertionError:
        unit_errors = ["saved sitemap test did not match expected results"]
    else:
        unit_errors = []
    report("Saved sitemap unit test", "2 sample paths", unit_errors)
    saved = TOOLS / "live-sitemap.xml"
    report("All saved live paths have an index.html", "58 paths", CHECK_LIVE(SITE, saved))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
