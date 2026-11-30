#!/usr/bin/env python3
"""Rehearse the flip or run the release gate against a built copy."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import shutil
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
FLIP = run_path(str(HERE / "flip.py"))
SITE, REPO, EXAMPLE, PYTHON = (FLIP[key] for key in ("SITE", "REPO", "EXAMPLE", "PYTHON"))
TOOLS = (*FLIP["TOOLS"], "test_site_quality.py", "build_checker.py", "build_ad_specs.py",
         "check_live_urls.py", "live-sitemap.xml")
GATE = (
    ("node", "--test", "site-tools/tests/"),
    ("bash", "site-tools/check.sh", "site"),
    (*PYTHON, "site-tools/jsonld.py", "site", "--check"),
    (*PYTHON, "site-tools/test_whole_site.py"),
    (*PYTHON, "site-tools/test_site_quality.py"),
    (*PYTHON, "site-tools/build_chrome.py", "--check"),
)
# Generated files the flip may change at this revision.
ALLOWED_CHANGES = {
    "site-config.js", "starter.js", "index.html", "buy/index.html", "download/index.html",
    "pricing/index.html", "llms.txt", "sitemap.xml",
    "vs/index.html", "vs/adcreative-ai/index.html", "vs/canva/index.html",
    "vs/creatify/index.html", "vs/zeely/index.html",
}
KNOWN_RELEASE_GAPS = {
    "/llms.txt has launch wording",
    "/buy/ needs one checkout link tied to buy_url",
    "/buy/ needs the Pro price",
    "Home, Pricing or Free vs Pro needs a Buy link",
    "/download/ needs exactly the two installer links from the values file",
    "/download/ needs version",
    "/download/ needs mac_size",
    "/download/ needs windows_size",
    "/download/ needs a visible time with the release_date",
}
KNOWN_GATE_FAILURES = {
    "test_whole_site.py": {
        "AdPlaybook facts match the launch pages": {
            "site-config.js has a conflicting release flag",
            *(f"{route} advertises a product offer or release date in JSON-LD"
              for route in ("/", "/download/", "/pricing/")),
        },
    },
    "test_site_quality.py": {
        "Home hero media markup for release state": {"/: released home needs a product image, video or live tool"},
        "Website hosts match Privacy": {"Privacy omits example.invalid"},
        "No local or staging links": {"/buy/: 'https://kerr-affiliate-hub.kerrco.workers.dev/"
                                      "buy/rehearsal-adplaybook?src=buy-page'"},
    },
}


def hashes(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).digest()
            for path in root.rglob("*") if path.is_file()}


def stage_gate(source, work):
    root = FLIP["stage"](source, work, TOOLS)
    work = root.parent
    for name in ("sitemap.xml", "check/index.html"):
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, target)
    shutil.copytree(REPO / "site-tools/tests", work / "site-tools/tests")
    return root


def run_gate(root, *, rehearsal=False):
    ok = True
    for command in GATE:
        result = FLIP["run"](root.parent, command)
        output = result.stdout + result.stderr
        expected = KNOWN_GATE_FAILURES.get(Path(command[-1]).name, {}) if rehearsal else {}
        failed_lines = [line for line in output.splitlines() if line.startswith("FAIL ")]
        failures = {}
        for line in failed_lines:
            label, _, details = line[5:].partition(": ")
            details = re.sub(r"(/[^ ]*: )line \d+: ", r"\1", details)
            failures[label.split(" [", 1)[0]] = set(details.split(" | "))
        passed = (result.returncode == 1 and failures == expected) if expected else result.returncode == 0
        status = "known block" if passed and expected else "pass" if passed else "fail"
        print(f"{status}: {' '.join(command)} exited {result.returncode}")
        if expected or not passed:
            print(output.rstrip() if not passed else "\n".join(failed_lines))
        ok &= passed
    return ok


def check_copy(root, values, config):
    errors = list(FLIP["release_errors"](root, config, values))
    kit = run_path(str(root.parent / "site-tools/jsonld.py"))
    for name in ("site-config.js", "starter.js"):
        parsed = kit["load_config"](root / name)
        assert parsed["app"]["released"] is True, name
        for key, (section, field) in FLIP["CONFIG_FIELDS"].items():
            assert parsed[section][field] == values[key], (name, key)
    return errors


def test_cli(work):
    work = work.resolve()
    command = (*PYTHON, str(HERE / "flip.py"), "--src", str(SITE))

    def flip(out, values, *args):
        return FLIP["run"](work, (*command, "--out", str(out), "--values", str(values), *args))

    missing = work / "missing.json"
    values = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    del values["hub_slug"]
    values["buy_url"] = "https://example.com/replace-with-checkout"
    values["mac_url"] = "https://staging.example.com/adplaybook.dmg"
    values["windows_size"] = "TBD"
    missing.write_text(json.dumps(values), encoding="utf-8")
    out = work / "output"
    result = flip(out, missing, "--check")
    assert result.returncode == 2, result.stderr
    assert "hub_slug needs a value" in result.stderr, result.stderr
    assert "buy_url has a placeholder" in result.stderr, result.stderr
    assert "mac_url has an invalid value or a sample address" in result.stderr, result.stderr
    assert "windows_size has a placeholder" in result.stderr, result.stderr
    assert "Required values: " + ", ".join(FLIP["CONFIG_FIELDS"]) in result.stderr, result.stderr
    assert not out.exists(), out

    result = flip(out, EXAMPLE)
    assert result.returncode == 2 and "sample address" in result.stderr, result.stderr
    assert not out.exists(), out

    result = flip(SITE / "release", EXAMPLE, "--check")
    assert result.returncode == 2 and "outside" in result.stderr, result.stderr
    (work / "into-source").symlink_to(SITE, target_is_directory=True)
    result = flip(work / "into-source" / "release", EXAMPLE, "--check")
    assert result.returncode == 2 and "outside" in result.stderr, result.stderr
    out.mkdir()
    marker = out / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    result = flip(out, EXAMPLE, "--check")
    assert result.returncode == 2 and "new or empty" in result.stderr, result.stderr
    assert list(out.iterdir()) == [marker] and marker.read_text(encoding="utf-8") == "keep"

    output = work / "checked-only"
    result = flip(output, EXAMPLE, "--check")
    assert result.returncode == 1, result.stdout + result.stderr
    assert all(error in result.stderr for error in KNOWN_RELEASE_GAPS), result.stderr
    assert not output.exists(), output
    print("pass: CLI rejects missing values, placeholders, unsafe destinations and an incomplete flip")


def rehearse(work):
    before = hashes(SITE)
    try:
        values = FLIP["read_values"](EXAMPLE, allow_example=True)
        root = stage_gate(SITE, work)
        config = FLIP["build"](root, values)
        after = hashes(root)
        assert before.keys() == after.keys(), before.keys() ^ after.keys()
        changed = {name for name in after if before[name] != after[name]}
        needed = {"site-config.js", "starter.js", "index.html", "buy/index.html", "download/index.html",
                  "pricing/index.html", "llms.txt"}
        assert needed <= changed <= ALLOWED_CHANGES, (needed - changed, changed - ALLOWED_CHANGES)
        print(f"pass: only these files changed: {', '.join(sorted(changed))}")
        errors = check_copy(root, values, config)
        static_gaps = [error for error in errors if error.endswith(" has launch wording")
                       or " has launch wording: " in error]
        assert set(errors) - set(static_gaps) == KNOWN_RELEASE_GAPS - {"/llms.txt has launch wording"}, errors
        assert {"/", "/buy/", "/download/", "/support/", "/learn/pay-once-ai-ad-maker-windows/", "/llms.txt"} <= {
            error.split(" has launch wording", 1)[0] for error in static_gaps
        }, static_gaps
        print(f"pass: offer, noindex and local links checked. Launch wording remains in {len(static_gaps)} files.")
        assert run_gate(root, rehearsal=True)

        file = root / "buy/page.mjs"
        file.write_text(file.read_text(encoding="utf-8") + "\n// TODO: set checkout\n", encoding="utf-8")
        assert any(error.startswith("buy/page.mjs:") and error.endswith("has a placeholder")
                   for error in FLIP["release_errors"](root, config, values))
        print("pass: a placeholder left in a copied script fails validation")

        cli = work / "cli"
        cli.mkdir()
        test_cli(cli)
    finally:
        assert hashes(SITE) == before, "source site changed"
    print("pass: source site is byte for byte unchanged")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="run the strict release gate on this built site")
    parser.add_argument("--values", type=Path, default=EXAMPLE, help="values used for --root")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="adplaybook-test-") as folder:
        work = Path(folder)
        if args.root is None:
            rehearse(work)
            return 0
        values = FLIP["read_values"](args.values, allow_example=True)
        root = stage_gate(args.root.resolve(), work)
        config = run_path(str(root.parent / "site-tools/jsonld.py"))["load_config"](root / "site-config.js")
        ok = run_gate(root)
        errors = check_copy(root, values, config)
        for error in errors:
            print(f"fail: {error}")
        return int(not ok or bool(errors))


if __name__ == "__main__":
    sys.exit(main())
