#!/usr/bin/env python3
import re
import sys
from pathlib import Path

BODY_LIMIT = 120000
_NOTICE = "\n\n(Truncated to fit the GitHub release body limit. The full text is in doc/changelog/CHANGELOG.md at this tag.)\n"
_VERSION = re.compile(r"v(\d+\.\d+\.\d+)(?:-rc\d+)?")
_DEFAULT_CHANGELOG = Path(__file__).resolve().parents[2] / "doc/changelog/CHANGELOG.md"


def section(text, name):
    heading = re.compile(rf"^## \[{re.escape(name)}\].*$", re.MULTILINE)
    start = heading.search(text)
    if not start:
        return None
    rest = text[start.end():]
    following = re.search(r"^## \[", rest, re.MULTILINE)
    return (rest[:following.start()] if following else rest).strip()


def release_notes(version, text):
    match = _VERSION.fullmatch(version)
    if not match:
        raise ValueError(f"not a release version: {version!r}")
    for name in (match.group(1), "Unreleased"):
        body = section(text, name)
        if body is not None:
            break
    else:
        raise ValueError(f"CHANGELOG has no section for {version} and no Unreleased section")
    if not body:
        raise ValueError(f"CHANGELOG section for {version} is empty")
    if len(body) + 1 > BODY_LIMIT:
        kept = body[: BODY_LIMIT - len(_NOTICE)]
        body = kept[: kept.rfind("\n")].rstrip() + _NOTICE.rstrip("\n")
    return body + "\n"


def main(argv):
    if not 2 <= len(argv) <= 3:
        print("usage: release_notes.py VERSION [CHANGELOG]", file=sys.stderr)
        return 2
    path = Path(argv[2]) if len(argv) == 3 else _DEFAULT_CHANGELOG
    try:
        notes = release_notes(argv[1], path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
