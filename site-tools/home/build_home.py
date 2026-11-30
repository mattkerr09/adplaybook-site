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
        return (
            '      <div class="cta">\n'
            '        <a class="btn btn-primary" href="/download/">Download AdPlaybook</a>\n'
            '      </div>'
        )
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


def schema(page, config, values, released):
    reader = KIT["PageReader"]()
    reader.feed(page)
    reader.close()
    data = KIT["graph"]("home", config, values, reader)
    if not released:
        # Match the launch pages. The kit's home graph assumes the app is on sale.
        data["@graph"] = [node for node in data["@graph"] if node["@type"] != "SoftwareApplication"]
        for node in data["@graph"]:
            if node["@type"] == "WebPage":
                del node["about"]
    return KIT["schema_scripts"](data)


def build(page, config, specs, download):
    released = config["app"].get("released") is True
    values = KIT["Values"](config, datetime.now(timezone.utc))
    look = KIT["site_look"](config)
    _, studio = KIT["load_styles"](str(SITE / "starter-critical.css"), look["type"])
    page = KIT["stamp_look"](KIT["stamp"](page, values, config), look, studio)
    page = replace_block(page, "hero-action", hero_action(released, download))
    page = replace_block(page, "final-action", final_action(released))
    lengths = as_list([str(length) for length in specs["exportLengths"]])
    page = replace_block(page, "video-lengths",
                         f'        <p class="lede" id="home-video-lengths">Video lengths are {escape(lengths)} seconds. '
                         "Use the checker to see the rules for where you plan to run your ad.</p>")
    page = replace_block(page, "platform-sizes", platform_sizes(specs))
    page = replace_block(page, "schema", schema(page, config, values, released))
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
