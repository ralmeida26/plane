# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fail when a change to one of Plane's files is not marked TEAMOS: (teamos/CONTRIBUTING.md).

Compares the tree at HEAD with the Plane release it is built on: the merge base of HEAD and the
upstream branch, or, when there is no upstream branch yet, the newest Plane release tag (vX.Y.Z)
that HEAD contains. Files in our own folders are left out. In every other file, each added line
must either carry "TEAMOS:" or sit between a "TEAMOS: begin (reason)" line and a "TEAMOS: end"
line, and Plane's lines may not be removed outside such a block. Blank lines are ignored.

A file that cannot hold a comment is listed, with the reason, in teamos/ci/unmarked-files.txt.

Usage: python3 teamos/ci/check-markers.py [--base <ref>]
"""

import argparse
import fnmatch
import os
import re
import subprocess
import sys

OUR_PATHS = [
    "teamos/*",
    "apps/api/plane/teamos/*",
    "apps/web/teamos/*",
    "apps/admin/teamos/*",
    ".github/workflows/teamos-*",
]
ALLOWLIST = "teamos/ci/unmarked-files.txt"
MARKER = re.compile(r"TEAMOS:\s*\S")
BEGIN = re.compile(r"TEAMOS:\s*begin\b(.*)")
END = re.compile(r"TEAMOS:\s*end\b")
HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def ref_exists(ref):
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], capture_output=True).returncode == 0


def plane_base(explicit):
    """The commit of Plane's that HEAD is built on, and how it was found."""
    if explicit:
        return git("merge-base", explicit, "HEAD").strip(), explicit
    for ref in ("refs/remotes/origin/upstream", "refs/heads/upstream"):
        if ref_exists(ref):
            return git("merge-base", ref, "HEAD").strip(), "the upstream branch (" + ref + ")"
    tag = git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", "--exclude", "*-teamos*", "HEAD").strip()
    return git("rev-parse", tag + "^{commit}").strip(), "Plane's release tag " + tag + " (no upstream branch yet)"


def ours(path):
    return any(fnmatch.fnmatch(path, pattern) for pattern in OUR_PATHS)


def allowlist():
    """Paths that may change without markers, each with its reason."""
    allowed, problems = {}, []
    if not os.path.exists(ALLOWLIST):
        return allowed, problems
    with open(ALLOWLIST, encoding="utf-8") as f:
        for number, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            path, _, reason = line.partition("#")
            if not reason.strip():
                problems.append((ALLOWLIST, number, "give the reason after a # on the same line"))
            allowed[path.strip()] = reason.strip()
    return allowed, problems


def blocks(text, path, problems):
    """The line numbers inside TEAMOS: begin / end blocks of the file at HEAD, ends included."""
    inside, start = set(), None
    for number, line in enumerate(text.splitlines(), 1):
        begin, end = BEGIN.search(line), END.search(line)
        if begin:
            if start is not None:
                problems.append((path, number, "a TEAMOS: begin inside another block: close the first with TEAMOS: end"))
            if not begin.group(1).strip(" -:*/#>}"):
                problems.append((path, number, "say why after TEAMOS: begin, for example TEAMOS: begin (the reason)"))
            start = number
        elif end:
            if start is None:
                problems.append((path, number, "a TEAMOS: end without a TEAMOS: begin before it"))
            else:
                inside.update(range(start, number + 1))
            start = None
    if start is not None:
        problems.append((path, start, "this TEAMOS: begin has no TEAMOS: end after it"))
    return inside


def check_file(base, path, problems):
    """Count the marked lines of one Plane file, adding each unmarked change to problems."""
    diff = git("diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0", base, "HEAD", "--", path)
    if re.search(r"^Binary files ", diff, re.M):
        problems.append((path, 0, "a binary file of Plane's changed; list it in " + ALLOWLIST + " with the reason"))
        return 0
    try:
        text = git("show", "HEAD:" + path)
    except subprocess.CalledProcessError:
        text = ""  # the file was removed
    inside = blocks(text, path, problems)

    marked = 0
    hunks = []  # [new line of the hunk, removed lines, marked added lines]
    new_line = 0
    for line in diff.splitlines():
        header = HUNK.match(line)
        if header:
            new_line = int(header.group(1))
            hunks.append([new_line, 0, 0])
        elif not hunks or line.startswith(("+++", "---")):
            continue
        elif line.startswith("+"):
            content = line[1:]
            if content.strip():
                if MARKER.search(content) or new_line in inside:
                    marked += 1
                    hunks[-1][2] += 1
                else:
                    problems.append((path, new_line, "not marked: " + content.strip()[:100]))
            new_line += 1
        elif line.startswith("-") and line[1:].strip():
            hunks[-1][1] += 1
    for start, removed, marked_added in hunks:
        if removed and not marked_added:
            problems.append(
                (path, max(start, 1), "removes " + str(removed) + " line(s) of Plane's: comment them out inside "
                 "a TEAMOS: begin / end block instead")
            )
    return marked


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", help="compare with this ref instead of the upstream branch or the release tag")
    args = parser.parse_args()

    base, found = plane_base(args.base)
    allowed, problems = allowlist()
    changed = [p for p in git("diff", "--name-only", "--no-renames", base, "HEAD").splitlines() if p and not ours(p)]
    print("Plane's code: " + base[:10] + ", from " + found)

    counts = []
    for path in changed:
        if path in allowed:
            print("  allowed   " + path + "  (" + allowed[path] + ")")
            continue
        counts.append((path, check_file(base, path, problems)))
    for path, marked in counts:
        print("  " + str(marked).rjust(4) + " marked line(s)  " + path)

    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for path, line, message in problems:
        print(path + (":" + str(line) if line else "") + ": " + message)
        if in_actions:
            location = "file=" + path + (",line=" + str(line) if line else "")
            print("::error " + location + ",title=TEAMOS: marker::" + message)

    total = sum(marked for _, marked in counts)
    print(
        str(len(changed)) + " Plane file(s) changed, " + str(total) + " marked line(s), "
        + str(len(problems)) + " problem(s)."
    )
    if problems:
        print("Every change to a Plane file needs a TEAMOS: marker: see teamos/CONTRIBUTING.md, "
              "\"Marking a change to a Plane file\".")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
