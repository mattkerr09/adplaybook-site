"""Check the tracked files, or run with --archive in an unpacked Git archive."""

import os
from pathlib import Path
import subprocess
import sys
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

        violations = []
        for name in sorted(set(paths)):
            path = ROOT / name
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
            if markers:
                for number, line in enumerate(data.split(b"\n"), 1):
                    for marker in markers:
                        if marker in line:
                            violations.append(f"{name}:{number}: {marker.decode()}")

        if violations:
            self.fail("Internal notes check failed:\n" + "\n".join(violations))


ARCHIVE = False
if __name__ == "__main__":
    if "--archive" in sys.argv:
        sys.argv.remove("--archive")
        ARCHIVE = True
    unittest.main()
