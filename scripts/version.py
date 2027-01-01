"""Prepare a reviewed SemVer change or print the current release notes."""

import argparse
import json

from scripts.package_release import COMPONENT, ROOT, check_version

LEVELS = ("major", "minor", "patch")


def release_notes(root, version):
    """Reject missing, empty or stale changelog entries."""
    check_version(version)
    log = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    latest = log.split("\n## ", 2)
    if len(latest) < 2:
        raise ValueError("Missing changelog entry")
    heading, _, notes = latest[1].partition("\n")
    if heading != version or not notes.strip():
        raise ValueError(
            f"Expected release notes for {version} at the top of CHANGELOG.md"
        )
    return notes.strip()


def bump(root, level, notes):
    """Bump the manifest and prepend user-facing notes without touching Git."""
    path = root / COMPONENT / "manifest.json"
    manifest = json.loads(path.read_bytes())
    version = manifest["version"]
    release_notes(root, version)
    if not notes or any(
        not n.strip() or len(n.splitlines()) != 1 or "\n" in n or "\r" in n
        for n in notes
    ):
        raise ValueError("Supply a nonempty, single-line --note for each change")
    fields = list(map(int, version.split(".")))
    index = LEVELS.index(level)
    fields[index] += 1
    fields[index + 1 :] = [0] * (2 - index)
    new = ".".join(map(str, fields))
    log = root / "CHANGELOG.md"
    header, previous = log.read_text(encoding="utf-8").split("\n## ", 1)
    bullets = "\n".join(f"- {n.strip()}" for n in notes)
    manifest["version"] = new
    log.write_text(
        f"{header}\n## {new}\n\n{bullets}\n\n## {previous}", encoding="utf-8"
    )
    path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return new


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("bump")
    prepare.add_argument("level", choices=LEVELS)
    prepare.add_argument("--note", action="append", required=True)
    commands.add_parser("notes")
    args = parser.parse_args()
    if args.command == "bump":
        print(bump(ROOT, args.level, args.note))
    else:
        version = json.loads((ROOT / COMPONENT / "manifest.json").read_bytes())[
            "version"
        ]
        print(release_notes(ROOT, version))
