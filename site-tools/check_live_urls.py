#!/usr/bin/env python3
"""Check a saved AdPlaybook sitemap against a local publish directory."""

import argparse
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree


SAVED_SITEMAP = Path(__file__).resolve().with_name("live-sitemap.xml")
ORIGIN = "https://adplaybook.app"
EXPECTED_URLS = 58


def check(root, sitemap, expected=EXPECTED_URLS):
    if not root.is_dir():
        raise ValueError(f"{root} is not a directory")
    paths = []
    errors = []
    document = ElementTree.parse(sitemap)
    if document.getroot().tag.rsplit("}", 1)[-1] != "urlset":
        raise ValueError(f"{sitemap} needs a sitemap urlset")
    publish_root = root.resolve()
    for entry in document.findall("{*}url"):
        value = entry.findtext("{*}loc", "").strip()
        url = urlsplit(value)
        path = unquote(url.path)
        parts = path.strip("/").split("/") if path != "/" else []
        if (f"{url.scheme}://{url.netloc}" != ORIGIN or not path.startswith("/")
                or url.query or url.fragment or "\\" in path or "//" in path
                or any(ord(letter) < 32 for letter in path)
                or any(part in {"", ".", ".."} for part in parts)):
            errors.append(f"Invalid live URL: {value!r}")
            continue
        paths.append(path)
        index = root.joinpath(*parts, "index.html").resolve()
        if not index.is_relative_to(publish_root) or not index.is_file():
            errors.append(f"{path} has no index.html in {root}")
    if len(paths) != expected or len(set(paths)) != expected:
        errors.append(f"Expected {expected} distinct live paths, found {len(set(paths))} in {len(paths)} entries")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="local directory to serve")
    parser.add_argument("--sitemap", type=Path, default=SAVED_SITEMAP,
                        help="saved live sitemap XML")
    args = parser.parse_args()
    try:
        errors = check(args.root, args.sitemap)
    except (OSError, ValueError, ElementTree.ParseError) as error:
        errors = [str(error)]
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print(f"PASS All {EXPECTED_URLS} live URLs have an index.html in {args.root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
