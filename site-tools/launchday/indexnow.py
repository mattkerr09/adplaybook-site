#!/usr/bin/env python3
"""Make an IndexNow key or payload, or send a payload with explicit approval."""

import argparse
from http.client import HTTPException
import json
from pathlib import Path
import re
from runpy import run_path
import secrets
import sys
from urllib.error import HTTPError
from urllib.request import Request
from xml.etree import ElementTree


SUPPORT = run_path(str(Path(__file__).with_name("launch_support.py")))
HOST = "adplaybook.app"
ORIGIN = f"https://{HOST}"
ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URLS = 10_000
TIMEOUT = 15


def key_location(key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9-]{8,128}", key):
        raise ValueError("Use an IndexNow key with 8 to 128 letters, digits or hyphens.")
    return f"{ORIGIN}/{key}.txt"


def make_payload(key, urls):
    location = key_location(key)
    if isinstance(urls, list) and len(urls) > MAX_URLS:
        raise ValueError(f"IndexNow accepts at most {MAX_URLS:,} URLs per payload.")
    return {
        "host": HOST,
        "key": key,
        "keyLocation": location,
        "urlList": SUPPORT["site_urls"](urls, ORIGIN),
    }


def send(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The payload must be a JSON object.")
    payload = make_payload(data.get("key"), data.get("urlList"))
    if data != payload:
        raise ValueError("The payload must use the site's host and root key file.")

    opener = SUPPORT["direct_opener"]()
    key = payload["key"].encode("ascii")
    try:
        with opener.open(payload["keyLocation"], timeout=TIMEOUT) as response:
            proof = response.read(len(key) + 3)
            if response.status != 200 or proof not in {key, key + b"\n", key + b"\r\n"}:
                raise ValueError("The key file must return HTTP 200 and contain the key.")
    except (OSError, HTTPException) as error:
        raise ValueError(f"The key file GET failed. {error}") from error

    request = Request(
        ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            status = response.status
    except HTTPError as error:
        with error:
            status = error.code
    print(f"IndexNow HTTP {status}")
    return 0 if 200 <= status < 300 else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("make-key", help="print a key and its public file name")
    payload = commands.add_parser("payload", help="print the IndexNow request as JSON")
    payload.add_argument("--key", required=True)
    payload.add_argument("--sitemap", type=Path, default=SUPPORT["SITEMAP"])
    submit = commands.add_parser("send", help="check the public key file and submit once")
    submit.add_argument("--payload", required=True, type=Path)
    submit.add_argument("--i-mean-it", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.command == "make-key":
            key = secrets.token_hex(16)
            print(f"Key {key}\nFile {key}.txt")
        elif args.command == "payload":
            urls = SUPPORT["read_sitemap"](args.sitemap, ORIGIN)
            print(json.dumps(make_payload(args.key, urls), indent=2))
        else:
            if not args.i_mean_it:
                raise ValueError("Send requires --i-mean-it.")
            return send(args.payload)
    except (OSError, HTTPException, ValueError, ElementTree.ParseError) as error:
        print(f"IndexNow failed. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
