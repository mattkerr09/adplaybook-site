#!/usr/bin/env python3
"""Rehearse the flip or run the release gate against a built copy."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import shutil
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
FLIP = run_path(str(HERE / "flip.py"))
SITE, REPO, EXAMPLE, PYTHON = (FLIP[key] for key in ("SITE", "REPO", "EXAMPLE", "PYTHON"))
TOOLS = (*FLIP["TOOLS"], "test_site_quality.py", "build_checker.py", "check_live_urls.py", "live-sitemap.xml")
GATE = (
    ("node", "--test", "site-tools/tests/"),
    ("bash", "site-tools/check.sh", "site"),
    (*PYTHON, "site-tools/jsonld.py", "site", "--check"),
    (*PYTHON, "site-tools/test_whole_site.py"),
    (*PYTHON, "site-tools/test_site_quality.py"),
    (*PYTHON, "site-tools/build_chrome.py", "--check"),
    (*PYTHON, "site-tools/home/build_home.py", "--check"),
    (*PYTHON, "site-tools/vs/build_vs.py", "--check"),
)
CHANGED_ASSETS = {
    "site-config.js", "starter.js", "llms.txt", "sitemap.xml",
    "home/samples.mjs", "tools/ad-size-checker/page.mjs", "tools/ad-size-checker/browser.mjs",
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


def run_gate(root):
    ok = True
    for command in GATE:
        result = FLIP["run"](root.parent, command)
        passed = result.returncode == 0
        status = "pass" if passed else "fail"
        print(f"{status}: {' '.join(command)} exited {result.returncode}")
        if not passed:
            print((result.stdout + result.stderr).rstrip())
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
    result = flip(SITE.parent / "release", EXAMPLE, "--rehearsal")
    assert result.returncode == 2 and "outside the checkout" in result.stderr, result.stderr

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
    assert result.returncode == 0, result.stdout + result.stderr
    assert not output.exists(), output
    output = work / "rehearsal"
    result = flip(output, EXAMPLE, "--rehearsal")
    assert result.returncode == 0, result.stdout + result.stderr
    assert output.is_dir(), output
    print("pass: CLI rejects bad values and unsafe output paths, and builds with the example values")
    return output


def rehearse(work):
    before = hashes(SITE)
    try:
        values = FLIP["read_values"](EXAMPLE, allow_example=True)
        cli = work / "cli"
        cli.mkdir()
        root = stage_gate(test_cli(cli), work)
        config = run_path(str(root.parent / "site-tools/jsonld.py"))["load_config"](root / "site-config.js")
        after = hashes(root)
        assert before.keys() == after.keys(), before.keys() ^ after.keys()
        changed = {name for name in before if before[name] != after[name]}
        needed = {"site-config.js", "starter.js", "index.html", "home/samples.mjs", "buy/index.html", "dl/index.html", "download/index.html",
                  "pricing/index.html", "llms.txt"}
        assert needed <= changed, needed - changed
        unexpected = {name for name in changed - CHANGED_ASSETS if not name.endswith(".html")}
        assert not unexpected, unexpected
        print(f"pass: updated {len(changed)} files on the copy")
        errors = check_copy(root, values, config)
        assert not errors, errors
        print("pass: checkout, installers, schema, noindex, local links and release copy")
        assert run_gate(root)

        file = root / "buy/page.mjs"
        file.write_text(file.read_text(encoding="utf-8") + "\n// TODO: set checkout\n", encoding="utf-8")
        assert any(error.startswith("buy/page.mjs:") and error.endswith("has a placeholder")
                   for error in FLIP["release_errors"](root, config, values))
        print("pass: a placeholder left in a copied script fails validation")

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
