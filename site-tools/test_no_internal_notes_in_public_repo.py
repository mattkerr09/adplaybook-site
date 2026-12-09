"""Check the tracked files, or run with --archive in an unpacked Git archive."""

from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import tokenize
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Build the search strings in parts so this file can be scanned too.
MARKERS = (
    b"~/" + b"ops",
    b"/Users/" + b"matthewkerr",
    b"kerr-" + b"ops",
    b"launch/" + b"ORG",
    b"HAND" + b"OFF",
    b"the CEO " + b"chat",
    *(b"ops/" + part for part in (
        b"bin/", b"search/", b"launch/", b"qa/", b"codex/",
    )),
    b"Codex " + b"job",
)
SITE_MARKERS = re.compile(rb"\b(?:RULES +[0-9]+|CEO)\b")
PYTHON_COMMENT_MARKER = re.compile(r"\bCEO\b")

# Tool invocations in the local --look mode, not notes.
ALLOWED_LINES = {
    ("site-tools/check.sh", b'GATE=(python3 -I "$HOME/ops/'
     b'bin/load-gate.py" --max 6 --wait 600 --owner "Article Studio")'),
    ("site-tools/check.sh", b'SHOTS="$HOME/ops/' b'bin/site-look-shots.py"'),
    ("site-tools/check.sh", b'"${GATE[@]}" && date -u +"start lighthouse %Y-%m-%dT%H:%M:%SZ"'
     b' && nice -n 10 "$HOME/ops/' b'bin/lighthouse-mobile.sh" "$URL"'),
}


def find_violations(root, paths):
    violations = []
    for name in sorted(set(paths)):
        path = root / name
        if name.startswith(("docs/", "docs-site-deploy/")):
            violations.append(f"{name}: internal notes directory")
        try:
            if path.is_symlink():
                data = os.fsencode(os.readlink(path))
            else:
                data = path.read_bytes()
        except OSError as exc:
            violations.append(f"{name}: could not read file: {exc.strerror}")
            continue

        markers = [marker for marker in MARKERS if marker in data]
        scan_site_markers = name.startswith("site/") and SITE_MARKERS.search(data)
        if markers or scan_site_markers:
            for number, line in enumerate(data.split(b"\n"), 1):
                if (name, line.strip()) in ALLOWED_LINES:
                    continue
                for marker in markers:
                    if marker in line:
                        violations.append(f"{name}:{number}: {marker.decode()}")
                if scan_site_markers:
                    for match in SITE_MARKERS.finditer(line):
                        violations.append(f"{name}:{number}: {match.group().decode()}")
        if name.startswith(("_build/", "scripts/")) and path.suffix == ".py" and b"CEO" in data:
            for token in tokenize.tokenize(BytesIO(data).readline):
                if token.type == tokenize.COMMENT:
                    for match in PYTHON_COMMENT_MARKER.finditer(token.string):
                        violations.append(f"{name}:{token.start[0]}: {match.group()}")
    return violations


class PublicRepoTests(unittest.TestCase):
    def test_no_internal_notes(self):
        if ARCHIVE:
            paths = (
                path.relative_to(ROOT).as_posix()
                for path in ROOT.rglob("*")
                if path.is_symlink() or path.is_file()
            )
        else:
            output = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
            paths = (os.fsdecode(path) for path in output.split(b"\0") if path)

        violations = find_violations(ROOT, paths)
        if violations:
            self.fail("Internal notes check failed:\n" + "\n".join(violations))

    def test_check_sh_comment_with_marker_is_flagged(self):
        name = "site-tools/check.sh"
        data = (ROOT / name).read_bytes()
        comment = b'# SHOTS="$HOME/ops/' b'bin/site-look-shots.py"'
        data = data.rstrip(b"\n") + b"\n"
        line_number = data.count(b"\n") + 1

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / name
            path.parent.mkdir()
            path.write_bytes(data + comment + b"\n")
            self.assertEqual(
                find_violations(root, [name]),
                [f"{name}:{line_number}: " + "ops/" + "bin/"],
            )

    def test_site_comments_with_rule_number_or_ceo_are_flagged(self):
        name = "site/example.js"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / name
            path.parent.mkdir()
            path.write_bytes(b"// RULES 60\n// CEO\n// CEOs\n// RULES\n")
            self.assertEqual(
                find_violations(root, [name]),
                [f"{name}:1: RULES 60", f"{name}:2: CEO"],
            )

    def test_python_comments_with_ceo_are_flagged(self):
        names = ["_build/example.py", "scripts/nested/example.py"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True)
                path.write_bytes(
                    b'# CEO\nlabel = "# CEO"\nlabel = "example"  # CEO\n# CEOs\n'
                )
            self.assertEqual(
                find_violations(root, names),
                [f"{name}:{line}: CEO" for name in names for line in (1, 3)],
            )


ARCHIVE = False
if __name__ == "__main__":
    if "--archive" in sys.argv:
        sys.argv.remove("--archive")
        ARCHIVE = True
    unittest.main()
