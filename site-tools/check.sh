#!/bin/bash
# check.sh: the site starter's pre-deploy check. Run it on a site folder (or one page) before every deploy.
#
#   ./check.sh SITE_DIR_OR_PAGE          check pages, scripts, styles and crawl files
#   ./check.sh --build SITE_DIR          run jsonld.py to build the pages
#   ./check.sh --kit                     check the kit itself: every component's style and script block is in
#                                        starter-critical.css or starter.css, and starter.js, verbatim, and
#                                        head.html and the templates carry the same CSP hash and inline script, and
#                                        both sale formats use the same dated line. Also check for owner identifiers.
#   ./check.sh --look URL OUT_PREFIX     after the checks pass: the blind-look screenshots (1280 and 375, light and
#                                        dark, 3 screens each) and one mobile Lighthouse run, each behind the shared
#                                        load gate, one at a time, at nice 10
#
# It FAILS (exit 1) on:
#   placeholder   a leftover {{slot}}, TODO or lorem
#   media-size    an <img> or <video> without both width and height
#   hub-src       a hub /dl/ or /buy/ link without src=, or a data-dl / data-buy / data-store button without data-src
#   og-svg        an SVG og:image or twitter:image (social previews do not show SVG; use a 1200x630 PNG)
#   faq-schema    a page with a .faq block but no FAQPage JSON-LD, a FAQPage whose question count differs from the
#                 page's, or a home page without FAQPage
#   dash          any U+2013 or U+2014 dash, as a character, a named or numeric HTML entity, or a CSS escape
#   external      a script, stylesheet, font or import loaded from another host
#   font-missing  a CSS url(/fonts/...) whose file is missing from the site
#   studio-font   a Studio page missing its Clash Display faces or preload
#   notarised     "checked / approved / verified by Apple": a Mac app is notarised by Apple, nothing else
#   price-card    a home page without the Free and Pro price card (components/price-card.html)
#   poster        a <video> without a poster (or data-poster), or a poster whose file name says empty, blank, loading,
#                 restoring or placeholder (the poster must show a finished result)
#   screens       a .screens row whose screenshots differ in width or height (one frame and scale per row)
#   config        an empty data-cfg element (run jsonld.py), or a sale line typed in the page body instead of
#                 coming from site-config.js through data-cfg
# It WARNS (no failure) on a noindex page outside demo/, thank-you and 404 pages.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ "${1:-}" = "--build" ]; then
  exec python3 -I "$HERE/jsonld.py" "${@:2}"
fi

if [ "${1:-}" = "--look" ]; then
  URL="${2:?usage: check.sh --look URL OUT_PREFIX}"; OUT="${3:?usage: check.sh --look URL OUT_PREFIX}"
  GATE=(python3 -I "$HOME/ops/bin/load-gate.py" --max 6 --wait 600 --owner "Article Studio")
  SHOTS="$HOME/ops/bin/site-look-shots.py"
  for scheme in light dark; do
    "${GATE[@]}" && date -u +"start shots $scheme-1280 %Y-%m-%dT%H:%M:%SZ" && nice -n 10 python3 "$SHOTS" "$URL" "$OUT-$scheme-1280" --screens 3 --scheme "$scheme" || exit 1
    "${GATE[@]}" && date -u +"start shots $scheme-375 %Y-%m-%dT%H:%M:%SZ" && nice -n 10 python3 "$SHOTS" "$URL" "$OUT-$scheme-375" --screens 3 --scheme "$scheme" --mobile || exit 1
  done
  for f in "$OUT"-*.png; do sips -s format jpeg -s formatOptions 75 "$f" --out "${f%.png}.jpg" >/dev/null && rm "$f"; done
  "${GATE[@]}" && date -u +"start lighthouse %Y-%m-%dT%H:%M:%SZ" && nice -n 10 "$HOME/ops/bin/lighthouse-mobile.sh" "$URL"
  exit $?
fi

exec python3 -I - "$HERE" "$@" <<'PY'
import base64, hashlib, html, json, os, re, subprocess, sys
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlsplit

here, args = sys.argv[1], sys.argv[2:]
fails, warns = [], []


def fail(rule, path, line, msg):
    fails.append((rule, path, line, msg))


def lineno(text, pos):
    return text.count("\n", 0, pos) + 1


if not args:
    sys.exit("usage: check.sh SITE_DIR_OR_PAGE | --build SITE_DIR | --kit | --look URL OUT_PREFIX")
target = None if args[0] == "--kit" else os.path.abspath(args[0])
if target and not (os.path.isfile(target) or os.path.isdir(target)):
    sys.exit(f"{target}: expected a site folder or a page")

TEXT = (".html", ".htm", ".css", ".js", ".txt", ".xml", ".json", ".svg", ".webmanifest")
files = []
if target and os.path.isfile(target):
    files = [target]
elif target:
    for root, dirs, fs in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in ("shots", "fonts", "node_modules", ".git"))
        files += [os.path.join(root, f) for f in sorted(fs) if f.endswith(TEXT)]

base = target if target and os.path.isdir(target) else os.path.dirname(target or here)
DASH = re.compile(r"[\u2013\u2014]|&[nm]dash;|&#0*821[12](?!\d)|&#x0*201[34](?![0-9a-f])|\\0{0,2}201[34](?![0-9a-f])", re.I)
EXT_JS_IMPORT = re.compile(r"""\bimport\s*(?:\(\s*|[^'";]*?\bfrom\s*)?['"](?:(?i:https?):)?//""")
CSS_EXT = re.compile(
    r"""(?P<skip>/\*.*?\*/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')"""
    r"""|(?P<external>@import\b(?:\s|/\*.*?\*/)*(?:url\(\s*)?['"]?(?:https?:)?//"""
    r"""|url\(\s*['"]?(?:https?:)?//[^)]*\.(?:woff2?|ttf|otf|css)\b)""", re.I | re.S
)
CSS_FONT = re.compile(
    r"""/\*.*?\*/|(?<![\w-])(?i:url)\(\s*(?:"(/fonts/[^"]*)"|'(/fonts/[^']*)'|(/fonts/[^\s'"()]*))\s*\)"""
    r"""|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'""", re.S
)
# Allow the self-hosted Plausible script and its hosted version during the move.
PLAUSIBLE_OK = re.compile(r"https://(?:stats\.kerrandcompanyholdings\.com/js/pa-[\w-]+|plausible\.io/js/[\w.-]+)\.js", re.I)
REMOTE = re.compile(r"^(?:https?:)?//", re.I)
HUB_PATH = re.compile(r"/(?:dl|buy)/[a-z0-9-]+", re.I)
CFG_TEXT = re.compile(r"""<(\w+)\b[^>]*\sdata-cfg\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>([^<]*)</\1\s*>""", re.I)
WORD_SPACE = r"(?:\s|&nbsp;|&#0*160;?|&#x0*a0;?)+"
NOTARISED = re.compile(rf"\b(?:checked|approved|verified){WORD_SPACE}by{WORD_SPACE}Apple\b", re.I)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
placeholder_summary = {}
missing_fonts = set()
STUDIO_WEIGHTS = ("500", "600")


def check_font_files(css, rel, first_line=1):
    for match in CSS_FONT.finditer(css):
        if not match.lastindex:
            continue  # CSS comment or a string outside url().
        url = match[match.lastindex]
        path = os.path.normpath(unquote(urlsplit(url).path)).lstrip("/")
        if path not in missing_fonts and not os.path.isfile(os.path.join(base, path)):
            missing_fonts.add(path)
            fail("font-missing", rel, first_line + lineno(css, match.start()) - 1, f"/{path} is missing from the site")


def check_css(css, rel, first_line=1):
    check_font_files(css, rel, first_line)
    for m in CSS_EXT.finditer(css):
        if m.lastgroup == "external":
            fail("external", rel, first_line + lineno(css, m.start()) - 1, m.group(0)[:80])


def check_js(code, rel, first_line=1):
    for m in EXT_JS_IMPORT.finditer(code):
        fail("external", rel, first_line + lineno(code, m.start()) - 1, m.group(0)[:80])


class Page(HTMLParser):
    def __init__(self, rel):
        super().__init__()
        self.rel = rel
        self.tags = []
        self.stack = []
        self.in_style = False
        self.script = None
        self.scripts = []
        self.studio_line = None
        self.blocks = []
        self.preloads = set()
        self.faq_n = None
        self.screen_rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        line = self.getpos()[0]
        self.tags.append((tag, attrs, line))
        if tag == "html" and attrs.get("data-kit-type") == "studio":
            self.studio_line = line
        if tag == "link" and attrs.get("rel") == "preload" and attrs.get("as") == "font":
            self.preloads.add(attrs.get("href"))
        css = attrs.get("style")
        if css:
            self.blocks.append((css, line, False))
        self.in_style = tag == "style"
        if tag == "script":
            self.script = []
            self.scripts.append((attrs, line, self.script))

        in_faq, row = self.stack[-1][1:] if self.stack else (False, None)
        classes = (attrs.get("class") or "").split()
        if "faq" in classes:
            in_faq = True
            if self.faq_n is None:
                self.faq_n = 0
        if in_faq and tag == "details":
            self.faq_n += 1
        if "screens" in classes:
            row = set()
            self.screen_rows.append((line, row))
        if row is not None and tag == "img" and attrs.get("width") and attrs.get("height"):
            row.add((attrs["width"].strip(), attrs["height"].strip()))
        if tag not in VOID:
            self.stack.append((tag, in_faq, row))

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False
        if tag == "script":
            self.script = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.in_style:
            self.blocks.append((data, self.getpos()[0], True))
        if self.script is not None:
            self.script.append(data)

    def check(self, path, is_home):
        if self.studio_line is not None:
            self.check_studio(path)
        for css, line, _ in self.blocks:
            check_css(css, self.rel, line)
        schema_q = self.check_scripts()
        if (self.faq_n is not None or is_home) and schema_q is None:
            where = f" for its {self.faq_n} questions" if self.faq_n else (" on a home page" if is_home else "")
            fail("faq-schema", self.rel, 0, "no FAQPage JSON-LD" + where)
        elif self.faq_n is not None and self.faq_n != schema_q:
            fail("faq-schema", self.rel, 0,
                 f"Page shows {self.faq_n} questions and FAQPage has {schema_q}. Run check.sh --build SITE_DIR.")
        if is_home and not any("data-price-card" in attrs for _, attrs, _ in self.tags):
            fail("price-card", self.rel, 0, "home page without the Free and Pro price card under the hero buttons")
        for line, sizes in self.screen_rows:
            if len(sizes) > 1:
                sizes = ", ".join("x".join(size) for size in sorted(sizes))
                fail("screens", self.rel, line, f"screenshots in one row differ in size: {sizes}")
        for tag, attrs, line in self.tags:
            self.check_tag(tag, attrs, line)

    def check_tag(self, tag, attrs, line):
        src, href = (attrs.get(key) or "" for key in ("src", "href"))
        src, href = src.strip(), href.strip()
        if tag == "script" and REMOTE.match(src) and not PLAUSIBLE_OK.fullmatch(src):
            fail("external", self.rel, line, src[:90])
        if tag == "link" and REMOTE.match(href):
            rel = (attrs.get("rel") or "").lower().split()
            if {"stylesheet", "preload", "modulepreload"}.intersection(rel):
                fail("external", self.rel, line, href[:90])
        if href:
            self.check_hub_url(href, line)
        if {"data-dl", "data-buy", "data-store"}.intersection(attrs) and not (attrs.get("data-src") or "").strip():
            fail("hub-src", self.rel, line, f"<{tag}> button needs data-src")
        if tag in ("img", "video") and not all((attrs.get(key) or "").strip() for key in ("width", "height")):
            fail("media-size", self.rel, line, f"<{tag}> needs width and height")
        if tag == "video":
            poster = (attrs.get("poster") or "").strip() or (attrs.get("data-poster") or "").strip()
            filename = unquote(re.split(r"[?#]", poster, maxsplit=1)[0].rsplit("/", 1)[-1])
            if not poster:
                fail("poster", self.rel, line, "video without a poster")
            elif re.search(r"empty|blank|loading|restoring|placeholder", filename, re.I):
                fail("poster", self.rel, line, "poster looks like an empty state: " + poster)
        if tag == "meta":
            name = (attrs.get("property") or attrs.get("name") or "").lower()
            content = (attrs.get("content") or "").strip()
            image_path = unquote(re.split(r"[?#]", content, maxsplit=1)[0])
            if name in ("og:image", "twitter:image") and image_path.lower().endswith(".svg"):
                fail("og-svg", self.rel, line, content)

    def check_hub_url(self, href, line):
        # Treat src as a query parameter. A value like next=src=home does not count.
        try:
            url = urlsplit(href)
        except ValueError:
            return
        host = url.hostname or ""
        if "kerr-affiliate-hub" in host or (host != "checkout.dodopayments.com" and HUB_PATH.search(url.path)):
            if not any(value.strip() for value in parse_qs(url.query).get("src", ())):
                fail("hub-src", self.rel, line, href[:90])

    def check_scripts(self):
        count = None
        for attrs, line, chunks in self.scripts:
            kind = (attrs.get("type") or "").strip().lower()
            body = "".join(chunks)
            if kind == "application/ld+json":
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    fail("faq-schema", self.rel, line, "a JSON-LD block does not parse")
                    continue
                nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
                for node in nodes if isinstance(nodes, list) else ():
                    if isinstance(node, dict) and node.get("@type") == "FAQPage":
                        questions = node.get("mainEntity", [])
                        if isinstance(questions, list):
                            count = len(questions)
                        else:
                            fail("faq-schema", self.rel, line, "FAQPage mainEntity must be a list")
            elif kind in ("", "module", "text/javascript", "application/javascript") and "src" not in attrs:
                check_js(body, self.rel, line)
        return count

    def check_studio(self, path):
        # The demo is served from the kit root and has its own font folder.
        demo = path.startswith(os.path.join(here, "demo") + os.sep)
        folder = "demo/fonts" if demo else "fonts"
        font_root = here if demo else base
        expected = {weight: f"/{folder}/clashdisplay-{weight}.woff2" for weight in STUDIO_WEIGHTS}
        faces = set()
        for css, _, is_stylesheet in self.blocks:
            if not is_stylesheet:
                continue
            css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
            for face in re.findall(r"@font-face\s*\{([^}]+)\}", css, re.I):
                declarations = {name.strip().lower(): value.strip()
                                for name, sep, value in (part.partition(":") for part in face.split(";")) if sep}
                family = declarations.get("font-family", "").strip("'\"").lower()
                if family == "clash display":
                    urls = re.findall(r"""url\(\s*['"]?([^'"\s)]+)""", declarations.get("src", ""), re.I)
                    faces.update((declarations.get("font-weight"), url) for url in urls)
        if not expected.items() <= faces or expected["500"] not in self.preloads:
            fail("studio-font", self.rel, self.studio_line,
                 "Studio needs both Clash Display font rules and the 500 weight preload. Run check.sh --build SITE_DIR.")
        paths = [url.lstrip("/") for url in expected.values()]
        missing = [p for p in paths if not os.path.isfile(os.path.join(font_root, p))]
        if any(p not in missing_fonts for p in missing):
            missing_fonts.update(missing)
            names = " and ".join(os.path.basename(p) for p in missing)
            fail("font-missing", self.rel, self.studio_line,
                 f"Supply {names} in {folder}/ for Studio.")


def read_kit_file(name):
    with open(os.path.join(here, name), encoding="utf-8") as f:
        return f.read()


def parse_page(text, rel):
    page = Page(rel)
    page.feed(text)
    page.close()
    return page


def bootstrap_script(page):
    return next(("".join(chunks) for attrs, _, chunks in page.scripts
                 if "src" not in attrs and not attrs.get("type")), "")


def script_sources(policy):
    directives = {}
    for part in policy.split(";"):
        tokens = part.split()
        if tokens:
            directives.setdefault(tokens[0].lower(), tokens[1:])
    return next((directives[key] for key in ("script-src-elem", "script-src", "default-src")
                 if key in directives), ())


def check_owner_ids():
    parent = os.path.dirname(here)
    kit = parent if (os.path.basename(here), os.path.basename(parent)) == ("site-starter", "kit") else here
    demo = os.path.join(here, "demo")
    release_ids = ("matt" + "kerr" + "09", "crisp" + "-site")
    demo_hosts = ("crispvideo" + ".app", "kerrandcompany" + "holdings.com", "kerrco" + ".workers.dev")
    release_pattern = re.compile("|".join(map(re.escape, release_ids)), re.I)
    demo_pattern = re.compile("|".join(map(re.escape, release_ids + demo_hosts)), re.I)
    excluded_dirs = {".aws", ".claude", ".codex", ".git", ".pytest_cache", ".ssh", ".venv",
                     "__pycache__", "node_modules"}
    for root, dirs, names in os.walk(kit):
        dirs[:] = sorted(d for d in dirs if d not in excluded_dirs and not d.startswith(".env"))
        pattern = demo_pattern if os.path.commonpath((root, demo)) == demo else release_pattern
        for name in sorted(names):
            lower = name.lower()
            if (lower.startswith(".env") or lower.endswith((".key", ".env"))
                    or lower in ("indexnow-key.txt", "indexnow_key.txt", ".dodo", ".plausible", ".cloudflare",
                                 ".outlier", ".bing", ".brave", ".kerr")):
                continue
            path = os.path.join(root, name)
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="surrogateescape") as f:
                for line_number, line in enumerate(f, 1):
                    if pattern.search(unquote(html.unescape(line))):
                        fail("owner-id", os.path.relpath(path, kit), line_number,
                             "replace the owner identifier with a sample value")
                        break


def check_kit():
    check_owner_ids()
    css = (read_kit_file("starter.css"), read_kit_file("starter-critical.css"))
    js = (read_kit_file("starter.js"),)
    for name in sorted(os.listdir(os.path.join(here, "components"))):
        rel = os.path.join("components", name)
        text = read_kit_file(rel)
        for kind, copies, target in (("style", css, "starter-critical.css or starter.css"), ("script", js, "starter.js")):
            for block in re.finditer(rf'<{kind} data-component="[^"]+">\n(.*?)</{kind}>', text, re.S):
                if not any(block[1] in body for body in copies):
                    fail("kit-drift", rel, lineno(text, block.start()), f"its {kind} block differs from the copy in {target}")

    head = parse_page(read_kit_file("head.html"), "head.html")
    script = bootstrap_script(head)
    if not script:
        fail("csp-hash", head.rel, 0, "no inline script to check")
    else:
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        want = f"'sha256-{digest}'"
        templates = sorted(os.listdir(os.path.join(here, "pages")))
        names = (os.path.join("pages", name) for name in templates if name.endswith(".html"))
        for page in [head, *(parse_page(read_kit_file(name), name) for name in names)]:
            policies = [attrs.get("content") or "" for tag, attrs, _ in page.tags
                        if tag == "meta" and (attrs.get("http-equiv") or "").lower() == "content-security-policy"]
            if bootstrap_script(page) != script:
                fail("csp-hash", page.rel, 0, "the inline script differs from head.html")
            elif not policies or any(want not in script_sources(policy) for policy in policies):
                fail("csp-hash", page.rel, 0, "the CSP does not allow head.html's inline script by its sha256")

    for name in ("site-config.js", os.path.join("demo", "site-config.js")):
        config = read_kit_file(name)
        full = re.search(r'"sale_line_format":\s*"([^"]*)"', config)
        short = re.search(r'"sale_line_short_format":\s*"([^"]*)"', config)
        if not full or not short or "{last_day}" not in full[1] or full[1] != short[1]:
            fail("sale-line", name, 0, "sale_line_short_format must equal sale_line_format and include the sale end date")


if target is None:
    check_kit()

for p in files:
    rel = os.path.relpath(p, base)
    try:
        text = open(p, encoding="utf-8").read()
    except UnicodeDecodeError:
        continue
    # placeholders (comments included: a slot left in a comment is still unfinished work)
    hits = list(re.finditer(r"\{\{\s*([\w.-]*)\s*\}\}|\{\{|\bTODO\b", text))
    hits += list(re.finditer(r"\blorem\b", text, re.I))
    if hits:
        names = []
        for m in hits:
            n = m.group(1) if m.lastindex else m.group(0)
            if n and n not in names:
                names.append(n)
        placeholder_summary[rel] = (len(hits), lineno(text, hits[0].start()), names)
    for m in DASH.finditer(text):
        fail("dash", rel, lineno(text, m.start()), repr(text[max(0, m.start() - 25):m.end() + 25]))
    for m in NOTARISED.finditer(text):
        fail("notarised", rel, lineno(text, m.start()), html.unescape(m.group(0)))
    if p.endswith(".css"):
        check_css(text, rel)
        continue
    if p.endswith(".js"):
        check_js(text, rel)
        continue
    if not p.endswith((".html", ".htm")):
        continue
    page = parse_page(text, rel)
    is_home = ((os.path.basename(p) in ("index.html", "home.html") and os.path.dirname(rel) in ("", ".", "demo"))
               or "jsonld:begin home" in text)
    page.check(p, is_home)

    live = re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    for m in CFG_TEXT.finditer(live):
        if not html.unescape(m[5]).strip():
            key = next(value for value in m.groups()[1:4] if value is not None)
            fail("config", rel, lineno(live, m.start()), f'data-cfg="{key}" is empty. Run check.sh --build SITE_DIR.')
    start = re.search(r"<body\b", live, re.I)
    offset = start.start() if start else 0
    body = CFG_TEXT.sub(lambda m: "\n" * m[0].count("\n"), live[offset:])
    body = re.sub(r"<script\b[^>]*>.*?</script>", lambda m: "\n" * m[0].count("\n"), body, flags=re.I | re.S)
    for m in re.finditer(r"\bonce through [A-Z][a-z]+ \d{1,2}\. Then\b", body):
        fail("config", rel, lineno(live, offset) + lineno(body, m.start()) - 1,
             'sale line typed in the page. Use data-cfg="sale_line" or "price_line".')
    noindex = any(tag == "meta" and (attrs.get("name") or "").lower() == "robots"
                  and re.search(r"\bnoindex\b", attrs.get("content") or "", re.I) for tag, attrs, _ in page.tags)
    if noindex and not re.search(r"(^|/)(demo/|thank-you(?:[./]|$)|404(?:[./]|$))", p):
        warns.append(f"WARN noindex       {rel}: this page tells search engines to skip it")

# 23 Nov (CEO fix 131, Article Studio): Fontshare "Closed Source" fonts (ITF Free Font License, section 02) may be
# self-hosted but never sit in a PUBLIC repo. A font file with one of these family names, in a folder whose git remote is
# a public GitHub repo, fails. If gh can't tell, it warns. The list is the ITF families we know of; OFL fonts (DM Sans,
# Inter, Space Grotesk, Geist, Archivo) pass.
ITF = re.compile(r"clash|switzer|general[-_ ]?sans|satoshi|cabinet[-_ ]?grotesk|supreme|erode|sentient|chillax|zodiak|"
                 r"boska|panchang|tanker|bespoke|gambetta|ranade|author|telma|britney|excon|pally|stardom|synonym|"
                 r"khand|amulya|alpino|bevellier|hoover|kalam|melodrama|nippo|plein|rowan|sharpie|technor|quilon|array", re.I)
if target and os.path.isdir(target):
    itf = []
    for root, dirs, fs in os.walk(target):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "shots")]
        fonts = [os.path.join(root, f) for f in fs if f.lower().endswith((".woff", ".woff2", ".ttf", ".otf"))]
        # Outlier, 23 Nov: hashed names (0f2b9a926c.woff2) hide the family, so read the font itself: OS/2 vendor "ITFO"
        # or a manufacturer naming Indian Type Foundry. fontTools lives in the user site, so it runs outside -I.
        meta = {}
        if fonts:
            probe = ("import sys\nfrom fontTools.ttLib import TTFont\nfor p in sys.argv[1:]:\n"
                     "    try:\n        f=TTFont(p,lazy=True); v=f['OS/2'].achVendID if 'OS/2' in f else ''\n"
                     "        m=f['name'].getDebugName(8) or ''\n        print(p+'\\t'+str(v)+'\\t'+m)\n"
                     "    except Exception as e:\n        print(p+'\\t?\\t?')\n")
            out = subprocess.run(["python3", "-c", probe, *fonts], capture_output=True, text=True).stdout
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) == 3:
                    meta[parts[0]] = (parts[1], parts[2])
        for f in fonts:
            v, m = meta.get(f, ("?", "?"))
            if ITF.search(os.path.basename(f)) or v.strip().upper() == "ITFO" or "indian type foundry" in m.lower():
                itf.append(f)
            elif f not in meta:
                warns.append(f"WARN font-licence {os.path.relpath(f, base)}: couldn't read the font's vendor (fontTools missing?); check its licence by hand")
    if itf:
        vis = ""
        try:
            url = subprocess.run(["git", "-C", target, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
            mrepo = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
            if mrepo:
                vis = subprocess.run(["gh", "repo", "view", mrepo.group(1), "--json", "visibility", "-q", ".visibility"],
                                     capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception:  # noqa: BLE001
            vis = ""
        for f in itf:
            r_ = os.path.relpath(f, base)
            if vis.upper() == "PUBLIC":
                fail("font-licence", r_, 0, "an ITF (Fontshare Closed Source) font in a PUBLIC repo; make the repo private or use an OFL font")
            elif vis.upper() != "PRIVATE":
                warns.append(f"WARN font-licence {r_}: ITF font; the repo must be private (couldn't read its visibility)")

for rel, (n, first, names) in sorted(placeholder_summary.items()):
    show = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    fail("placeholder", rel, first, f"{n} left ({show})")

for w in warns:
    print(w)
order = ["placeholder", "media-size", "hub-src", "og-svg", "faq-schema", "dash", "external", "font-missing", "studio-font", "notarised", "price-card", "poster", "screens", "config", "kit-drift", "csp-hash", "sale-line", "font-licence", "owner-id"]
for rule, path, line, msg in sorted(fails, key=lambda f: (order.index(f[0]), f[1], f[2])):
    print(f"FAIL {rule:<12} {path}{':' + str(line) if line else ''}: {msg}")
checked = len(files) if target else "kit"
print(f"{'FAILED' if fails else 'PASSED'}: {len(fails)} failure(s), {len(warns)} warning(s), {checked} file(s) checked")
sys.exit(1 if fails else 0)
PY
