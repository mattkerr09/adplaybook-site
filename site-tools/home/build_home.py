#!/usr/bin/env python3
"""Refresh the home page after changes to the specs, launch form or site config."""

import argparse
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
import runpy
import sys
from textwrap import dedent, indent


TOOLS = Path(__file__).resolve().parents[1]
SITE = TOOLS.parent / "site"
HOME = SITE / "index.html"
CHECKER = "/tools/ad-size-checker/"
KIT = runpy.run_path(str(TOOLS / "jsonld.py"))
CHROME = runpy.run_path(str(TOOLS / "build_chrome.py"))


def load_specs():
    source = (SITE / CHECKER.strip("/") / "specs-data.js").read_text(encoding="utf-8")
    match = re.search(r"^export const adSpecs = (\{.*\});\s*$", source, re.M | re.S)
    if not match:
        raise ValueError("Expected the generated adSpecs export in specs-data.js.")
    return json.loads(match[1])


def replace_block(page, name, content):
    start = f"<!-- home:begin {name} -->"
    end = f"<!-- home:end {name} -->"
    before, begin, rest = page.partition(start)
    _, finish, after = rest.partition(end)
    if not begin or not finish or start in rest or end in after:
        raise ValueError(f"Expected one pair of home markers for {name}.")
    return before + begin + "\n" + (content + "\n" if content else "") + finish + after


def hero_action(released, download):
    if released:
        return """      <div class="cta">
        <a class="btn btn-primary" href="/download/">Download AdPlaybook</a>
      </div>
      <section class="hero-check" aria-labelledby="picture-size-title">
        <h2 id="picture-size-title">Check a picture’s size</h2>
        <div id="picture-size-picker" hidden>
          <label for="picture-size-file">Choose a picture</label>
          <input id="picture-size-file" type="file" accept="image/png,image/jpeg,image/webp,image/gif" aria-describedby="picture-size-privacy">
        </div>
        <p class="hero-check-privacy" id="picture-size-privacy">Your picture stays on this device.</p>
        <p id="picture-size-result" role="status" aria-atomic="true"></p>
        <a href="/tools/ad-size-checker/">See ad sizes by platform</a>
      </section>"""
    match = re.search(
        r'^[ \t]*<form\b[^>]*\bid="sub-form"[^>]*>.*?</form>\s*<noscript>.*?</noscript>',
        download, re.M | re.S,
    )
    if not match:
        raise ValueError("The Download page is missing its launch signup and no-script note.")
    return '      <div class="buy-block">\n' + indent(dedent(match[0]), "        ") + "\n      </div>"


def final_action(released):
    title = "Try AdPlaybook" if released else "Get an email when AdPlaybook is ready"
    href, label = ("/download/", "Download AdPlaybook") if released else ("#sub-email", "Sign up for the launch email")
    return (
        f'      <h2 class="h-lg" id="next-title">{title}</h2>\n'
        f'      <a class="btn btn-primary" href="{href}">{label}</a>'
    )


def as_list(labels):
    if len(labels) < 3:
        return " and ".join(labels)
    return ", ".join(labels[:-1]) + ", and " + labels[-1]


def dimensions(placement):
    pixels = placement["rules"].get("pixels")
    if pixels:
        width, height = pixels["value"]
        return f"{width}\u00a0×\u00a0{height}"
    return ""


def platform_sizes(specs):
    platforms = {}
    for picture in specs["pictures"]:
        sizes = platforms.setdefault(picture["platform"], ([], []))[0]
        size = dimensions(picture)
        if size and size not in sizes:
            sizes.append(size)
    for video in specs["videos"]:
        platform, name = video["platform"], video["name"]
        # The About page names YouTube Shorts as the app's YouTube output.
        if platform == "YouTube" and name != "YouTube Shorts":
            continue
        videos = platforms.setdefault(platform, ([], []))[1]
        size = dimensions(video)
        if name.startswith("PMax "):
            name = "Performance Max " + name.removeprefix("PMax ")
        videos.append(f"{name} at {size} pixels" if size else name)

    lines = ['      <div class="home-platforms">']
    for platform, (pictures, videos) in platforms.items():
        label = "YouTube Shorts" if platform == "YouTube" else platform
        lines.extend([
            '        <div class="home-platform">',
            f"          <h3>{escape(label)}</h3>",
            "          <dl>",
        ])
        if pictures:
            lines.extend([
                "            <dt>Picture sizes in pixels</dt>",
                f"            <dd>{escape(as_list(pictures))}</dd>",
            ])
        if videos:
            lines.extend([
                "            <dt>Video placements</dt>",
                f"            <dd>{escape(as_list(videos))}</dd>",
            ])
        lines.extend([
            "          </dl>",
            f'          <a href="{CHECKER}">Ad size checker for {escape(label)}</a>',
            "        </div>",
        ])
    lines.append("      </div>")
    return "\n".join(lines)


def schema(page, config, values):
    reader = KIT["PageReader"]()
    reader.feed(page)
    reader.close()
    return KIT["schema_scripts"](KIT["graph"]("home", config, values, reader))


def released_copy(page):
    return (page.replace("AdPlaybook will make picture ads and short videos on your computer. It is still in development.",
                         "AdPlaybook makes picture ads and short videos on your computer.")
            .replace('Pro will cost <span data-cfg="price.regular_line">$39 once</span>.</p>',
                     'Pro costs <span data-cfg="price.regular_line">$39 once</span>.</p>\n'
                     '          <p><a class="btn btn-primary" href="/buy/?src=home">Buy Pro</a></p>', 1)
            .replace("<summary>How much will Pro cost?</summary>", "<summary>Do I pay for Pro every month?</summary>")
            .replace('<p>AdPlaybook Pro will cost <span data-cfg="price.regular_line">$39 once</span>.</p>',
                     '<p>Pro is a one-time purchase. <a href="/pricing/">See the price and refund terms</a>.</p>')
            .replace("img-src 'self';", "img-src 'self' blob:;"))


def build(page, config, specs, download):
    released = config["app"].get("released") is True
    values = KIT["Values"](config, datetime.now(timezone.utc))
    look = KIT["site_look"](config)
    _, studio = KIT["load_styles"](str(SITE / "starter-critical.css"), look["type"])
    page = KIT["stamp_look"](KIT["stamp"](page, values, config), look, studio)
    page = replace_block(page, "requirements", '      <p>Mac needs Apple silicon and macOS 14 or later. '
                         '<a href="/download/#what-you-need">See what you need</a>.</p>')
    page = replace_block(page, "hero-action", hero_action(released, download))
    page = replace_block(page, "free-checker", '      <p class="home-free-check">'
                         '<a class="btn btn-ghost plausible-event-name=Free+checker" href="/check/">'
                         'Check your ad copy, free</a></p>')
    page = replace_block(page, "final-action", final_action(released))
    if released:
        page = released_copy(page)
    lengths = as_list([str(length) for length in specs["exportLengths"]])
    page = replace_block(page, "video-lengths",
                         f'        <p class="lede" id="home-video-lengths">Video lengths are {escape(lengths)} seconds. '
                         "Use the checker to see the rules for where you plan to run your ad.</p>")
    page = replace_block(page, "platform-sizes", platform_sizes(specs))
    page = replace_block(page, "schema", schema(page, config, values))
    return CHROME["build"](page, "/")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the page without writing")
    args = parser.parse_args()
    try:
        page = HOME.read_text(encoding="utf-8")
        config = KIT["load_config"](SITE / "site-config.js")
        download = (SITE / "download/index.html").read_text(encoding="utf-8")
        rebuilt = build(page, config, load_specs(), download)
        if config["app"].get("released") is True:
            tool = (Path(__file__).with_name("picture-size.mjs")).read_text(encoding="utf-8")
            script = SITE / "home/samples.mjs"
            source = script.read_text(encoding="utf-8")
            marker = "\n/* Home picture size */\n"
            updated = source.partition(marker)[0] + marker + tool
            if source != updated:
                if args.check:
                    raise ValueError("site/home/samples.mjs is out of date. Run python3 -I site-tools/home/build_home.py.")
                KIT["write_pages"]([(script, updated)])
        if page == rebuilt:
            print("site/index.html is up to date.")
        elif args.check:
            raise ValueError("site/index.html is out of date. Run python3 -I site-tools/home/build_home.py.")
        else:
            KIT["write_pages"]([(HOME, rebuilt)])
            print("Updated site/index.html.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Home build: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
