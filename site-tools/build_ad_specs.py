#!/usr/bin/env python3
"""Build the public size checker data from the ad renderer's source records."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

APP_SPECS = Path("backend/adkit/render/specs.json")
DESTINATION = Path(__file__).resolve().parents[1] / "site/tools/ad-size-checker/specs-data.js"
BROWSER = DESTINATION.with_name("browser.mjs")
PLATFORMS = {"meta": "Meta", "tiktok": "TikTok", "google": "Google"}
PLATFORM_DOMAINS = {
    "Meta": "facebook.com", "TikTok": "tiktok.com", "Google": "google.com", "YouTube": "google.com",
}
VIDEO_PLATFORMS = {
    "Reels": "Meta", "Stories": "Meta", "FB Feed": "Meta", "IG Feed": "Meta",
    "TikTok In-Feed": "TikTok",
}


def citation(record):
    url = record.get("url", "")
    read_time = record.get("read_time", "")
    address = urlsplit(url)
    if address.scheme != "https" or not address.hostname or not read_time:
        raise ValueError("a source needs an HTTPS URL and read date")
    datetime.fromisoformat(read_time.replace("Z", "+00:00"))
    return {"url": url, "read_time": read_time}


def rule(value, sources, **labels):
    links = []
    for source in sources:
        link = citation(source)
        if link not in links:
            links.append(link)
    if not links:
        raise ValueError("a rule needs at least one source")
    return {"value": value, **labels, "sources": links}


def safe_zone_rule(value, sources, platform):
    domain = PLATFORM_DOMAINS[platform]
    platform_sources = []
    for source in sources:
        host = urlsplit(source["url"]).hostname
        if host == domain or host.endswith("." + domain):
            platform_sources.append(source)
    if platform_sources:
        return rule(value, platform_sources, recommended=True)
    return {"value": value, "recommended": True, "own": True, "sources": []}


def picture_rules(output, name, platform):
    sources = output["sources"]
    sizes = [s for s in sources if any(
        word in s["field"] for word in ("size", "ratio", "resolution", "image", "logo")
    ) and s["field"] not in ("max file size", "file types / size", "logo file size")]
    weights = [s for s in sources if re.search(r"\b(?:KB|MB)\b", s["value"])]
    direct = [
        s for s in sizes
        if s["placement"] == name + " image"
        or (name == "Performance Max" and s["placement"] == "PMax")
        or (name == "Display logos" and s["placement"] == "RDA (spec page)")
        or (name == "TikTok carousel" and s["placement"] == "Carousel, Standard")
        or (name == "TikTok Ad Network" and s["placement"].startswith(name))
    ]
    rules = {"ratio": rule(output["ratio"], direct or sizes)}
    exact_size = " x ".join(map(str, output["pixels"]))
    recommended_size = [s for s in direct if s["field"] == "recommended size"
                        or exact_size + " rec." in s["value"]]
    if platform == "TikTok":
        rules["pixels"] = rule(output["pixels"], direct, required=True)
    else:
        rules["pixels"] = rule(output["pixels"], recommended_size or sizes,
                               recommended=bool(recommended_size))

    for source in direct:
        pair = re.search(r"(?:at least (\d+) x (\d+)|(\d+) x (\d+) min|min (\d+) x (\d+))",
                         source["value"])
        if pair:
            rules["minimum"] = rule([int(n) for n in pair.groups() if n], [source])
        if source["field"].startswith("max file size / min width"):
            width = re.search(r"(\d+) px", source["value"])
            if width:
                rules["minWidth"] = rule(int(width[1]), [source])

    if any("recommended" in s["value"] and "aspect ratio" in s["field"] for s in direct):
        rules["ratio"]["recommended"] = True
    if "max_bytes" in output:
        suggested = [s for s in weights if "suggested" in s["value"]]
        rules["maxBytes"] = rule(output["max_bytes"], suggested or weights,
                                 recommended=bool(suggested))
    if "safe_zone" in output:
        safe_sources = [s for s in sources if s["field"] in ("safe area", "safe zone")]
        # The renderer combines guidance into one inset, which can be more conservative.
        rules["safeZone"] = safe_zone_rule(output["safe_zone"], safe_sources, platform)
    return rules


def shorts_rules(output, sources):
    """The static section also records the platform guide for YouTube vertical video."""
    if not sources:
        return {}
    source = sources[0]
    size = re.fullmatch(r"YouTube vertical (\d+) x (\d+)", source["placement"])
    insets = re.match(r"inset top (\d+), bottom (\d+), left (\d+), right (\d+) px",
                      source["value"])
    if not size or not insets:
        raise ValueError("the YouTube vertical source format changed")
    width, height = map(int, size.groups())
    top, bottom, left, right = map(int, insets.groups())
    ratio_width, ratio_height = map(int, output["ratio"].split(":"))
    if width * ratio_height != height * ratio_width:
        raise ValueError("the YouTube guide and video export list different shapes")
    return {
        "ratio": rule(output["ratio"], sources),
        "pixels": rule([width, height], sources),
        "safeZone": safe_zone_rule({"top": top / height, "bottom": bottom / height,
                                    "left": left / width, "right": right / width},
                                   sources, "YouTube"),
    }


def video_platform(name):
    if name.startswith("YouTube "):
        return "YouTube"
    if name.startswith("PMax "):
        return "Google"
    return VIDEO_PLATFORMS[name]


def build(specs):
    if specs["schema_version"] != 1:
        raise ValueError("unsupported ad specs version")
    units = re.match(r"Decimal bytes: KB = (\d+), MB = (\d+)\.", specs["units"])
    if not units:
        raise ValueError("unexpected byte units")
    pictures, videos, shorts_sources = [], [], []
    for output_id, output in specs["outputs"].items():
        platform = PLATFORMS[output_id.split("_", 1)[0]]
        if not output["sources"]:
            raise ValueError(f"{output_id} has no sources")
        # The app keeps safe-zone evidence under safe_zone_basis (app 6d304a9).
        basis = output.get("safe_zone_basis", {}).get("sources", [])
        for source in output["sources"] + basis:
            citation(source)
            if source["placement"].startswith("YouTube vertical ") and source["field"] == "safe zone":
                if source not in shorts_sources:
                    shorts_sources.append(source)

        for name in output["covers"]:
            pictures.append({"name": name, "platform": platform,
                             "rules": picture_rules(output, name, platform)})

    for output in specs["motion"]["outputs"].values():
        for source in output.get("sources", []):
            citation(source)
        for name in output["covers"]:
            rules = shorts_rules(output, shorts_sources) if name == "YouTube Shorts" else {}
            videos.append({"name": name, "platform": video_platform(name), "rules": rules})
    if "youtube_bumper" in specs["motion"]["export_rules"]:
        videos.append({"name": "YouTube bumper", "platform": "YouTube", "rules": {}})

    return {
        "ratioTolerance": specs["ratio_tolerance"],
        "byteUnits": dict(zip(("KB", "MB"), map(int, units.groups()))),
        "exportLengths": specs["motion"]["lengths"],
        "pictures": pictures,
        "videos": videos,
    }


def browser_script(data):
    """Join the three checker modules so the page needs just one checker script."""
    page = DESTINATION.with_name("page.mjs").read_text(encoding="utf-8")
    imports = r'\Aimport \{ adSpecs \} from "\./specs-data\.js";\nimport \{[^}]+\} from "\./checker\.mjs";\n\n'
    page, count = re.subn(imports, "", page)
    if count != 1:
        raise ValueError("Expected the two size checker imports in page.mjs")
    helper = DESTINATION.with_name("checker.mjs").read_text(encoding="utf-8")
    _, export, payload = data.partition("export const adSpecs = ")
    if not export:
        raise ValueError("Expected the adSpecs export in specs-data.js")
    specs = json.loads(payload.strip().removesuffix(";"))
    packed = json.dumps(specs, ensure_ascii=True, separators=(",", ":"))
    return f"// Generated by site-tools/build_ad_specs.py.\n\n{export}{packed};\n\n{helper}\n{page}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--app-repo", type=Path)
    source.add_argument("--browser-only", action="store_true", help="use the saved specs-data.js")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        if args.browser_only:
            data = DESTINATION.read_text(encoding="utf-8")
        else:
            specs = json.loads((args.app_repo / APP_SPECS).read_text(encoding="utf-8"))
            payload = json.dumps(build(specs), ensure_ascii=True, indent=2)
            data = ("// Generated by site-tools/build_ad_specs.py.\n"
                    f"export const adSpecs = {payload};\n")
        outputs = [(BROWSER, browser_script(data))]
        if not args.browser_only:
            outputs.insert(0, (DESTINATION, data))
        for path, content in outputs:
            if path.is_file() and path.read_text(encoding="utf-8") == content:
                print(f"{path.name} is up to date.")
            elif args.check:
                raise ValueError(f"{path.name} is out of date")
            else:
                path.write_text(content, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Ad specs: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
