"""Record an edit group, show recent context or verify the staged note. No network."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FILE = "UPDATES.md"
KEEP = 8
HEADER = """# Recent edits · UTC

Read the newest entries first. Each row covers one focused change. Earlier rows and per-file timestamps are in Git. See [update etiquette](CONTRIBUTING.md#update-etiquette).

| UTC | Area | Change | Evidence | Next |
| --- | --- | --- | --- | --- |
"""


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf-8")


def parse(text):
    if not text.startswith(HEADER):
        raise ValueError("unexpected UPDATES.md header")
    rows = text[len(HEADER):].splitlines()
    if len(rows) > KEEP:
        raise ValueError("too many updates")
    for line in rows:
        if not line.startswith("| ") or not line.endswith(" |"):
            raise ValueError("invalid row")
        stamp, *parts = line[2:-2].split(" | ")
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        if len(parts) != 4 or any(not field.strip() or "|" in field for field in parts):
            raise ValueError("expected four nonempty fields")
        if len(line) > 300:
            raise ValueError("keep the whole row within 300 characters")
    return rows


def updated(previous, fields, now):
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if any(not s.strip() or "|" in s or len(s.splitlines()) != 1 or "\n" in s or "\r" in s for s in fields):
        raise ValueError("use one line per field and no pipe characters")
    row = "| " + " | ".join([stamp, *[s.strip() for s in fields]]) + " |"
    result = HEADER + "\n".join([row, *parse(previous)[:KEEP-1]]) + "\n"
    parse(result)
    return result


def _stamp(row):
    return row.split(" | ", 1)[0][2:]


def verify(previous, current):
    old, new = parse(previous), parse(current)
    if not new or new[0] in old or (old and new[1:] != old[:KEEP-1]):
        raise ValueError("prepend one fresh update and keep recent history")
    if old and _stamp(new[0]) < _stamp(old[0]):
        raise ValueError("new entry predates the latest update")


def verify_range(previous, current):
    old, new = parse(previous), parse(current)
    if not new:
        raise ValueError("UPDATES.md must contain at least one update row")
    stamps = [_stamp(row) for row in new]
    for earlier, later in zip(stamps, stamps[1:]):
        if earlier < later:
            raise ValueError("UPDATES.md timestamps must be non-increasing from top to bottom")
    if not old:
        return
    if _stamp(new[0]) < _stamp(old[0]):
        raise ValueError("newest entry predates the base branch latest update")
    old_set = set(old)
    for k in range(1, min(len(new), KEEP) + 1):
        if any(row in old_set for row in new[:k]):
            continue
        if new[k:] == old[:KEEP - k]:
            return
    raise ValueError("prepend 1..8 fresh updates and preserve non-evicted base history")


def _read_ref_file(ref):
    if ref and git("ls-tree", "--name-only", ref, FILE).strip():
        return git("show", f"{ref}:{FILE}")
    return HEADER


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmds = p.add_subparsers(dest="command", required=True)
    add = cmds.add_parser("add")
    for field in ("area", "change", "evidence", "next"):
        add.add_argument(field)
    cmds.add_parser("recent")
    check = cmds.add_parser("check")
    check.add_argument("--base", help="Git ref to compare multi-commit PR UPDATES.md against")
    check.add_argument("--head", help="Optional git ref for current UPDATES.md (defaults to working tree)")
    args = p.parse_args()
    path = ROOT / FILE
    if args.command == "recent":
        print(path.read_text(encoding="utf-8"))
    elif args.command == "add":
        old = path.read_text(encoding="utf-8") if path.exists() else HEADER
        new = updated(old, [args.area, args.change, args.evidence, args.next], datetime.now(timezone.utc))
        path.write_text(new, encoding="utf-8", newline="\n")
        print(parse(new)[0])
    elif args.base:
        previous = _read_ref_file(args.base)
        current = _read_ref_file(args.head) if args.head else path.read_text(encoding="utf-8")
        verify_range(previous, current)
        print(f"Update range checked against {args.base}.")
    else:
        previous = _read_ref_file("HEAD")
        verify(previous, git("show", ":" + FILE))
        print("Staged update checked.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from None
