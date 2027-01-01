#!/usr/bin/env python3
"""Fetch DeskDive at the pinned commit into an ignored local folder.

No DeskDive source is copied into Zero. The default destination is
<repo>/.runtime/deskdive, already ignored by Git. Standard library only;
requires a local git with network access only when the folder is first created.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PIN_PATH = HERE / "PIN.json"
TEST_SOURCE = HERE / "zero_loop_suite.rs"
FIXTURES_SOURCE = HERE / "fixtures"
TEST_TARGET_REL = Path("tests") / "zero_loop_suite.rs"
FIXTURES_TARGET_REL = Path("tests") / "fixtures" / "deskdive_zero"


def load_pin(path: Path = PIN_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("pin file must be a JSON object")
    for key in ("repository", "commit", "license"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"pin file is missing {key!r}")
    commit = data["commit"]
    if len(commit) != 40 or any(ch not in "0123456789abcdef" for ch in commit.lower()):
        raise ValueError("pin commit must be a full 40-character hexadecimal SHA")
    return data


def git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout.strip()


def remove_installed(dest: Path) -> None:
    target = dest / TEST_TARGET_REL
    if target.is_file() or target.is_symlink():
        target.unlink()
    fixtures = dest / FIXTURES_TARGET_REL
    if fixtures.is_dir():
        shutil.rmtree(fixtures)


def install_tests(dest: Path) -> None:
    """Copy Zero's portable test and fixtures into the ignored runtime checkout."""
    if not TEST_SOURCE.is_file() or not FIXTURES_SOURCE.is_dir():
        return
    target = dest / TEST_TARGET_REL
    shutil.copyfile(TEST_SOURCE, target)
    fixtures = dest / FIXTURES_TARGET_REL
    fixtures.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(FIXTURES_SOURCE, fixtures)


def fetch(pin: dict, dest: Path) -> dict:
    commit = pin["commit"]
    dest = dest.resolve()
    if (dest / ".git").is_dir():
        head = git("rev-parse", "HEAD", cwd=dest)
        if head.lower() != commit.lower():
            raise RuntimeError(f"{dest} is at {head}, expected {commit}; remove it or pass another --dest")
        # Our own installed test files are untracked copies; verify the
        # upstream checkout itself has no other local changes.
        remove_installed(dest)
        dirty = git("status", "--porcelain", cwd=dest)
        if dirty:
            raise RuntimeError(f"{dest} has local changes; it is a fetched runtime copy")
        install_tests(dest)
        return {"action": "reused", "dest": str(dest), "commit": head, "repository": pin["repository"]}
    dest.parent.mkdir(parents=True, exist_ok=True)
    git("-c", "credential.interactive=never", "clone", "--quiet", "--no-checkout", pin["repository"], str(dest))
    try:
        git("-c", "credential.interactive=never", "fetch", "--quiet", "--depth", "1", "origin", commit, cwd=dest)
        git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=dest)
    except Exception:
        # A shallow fetch by SHA can fail on servers that disallow it; fetch
        # the normal history once, still pinned and verified below.
        git("-c", "credential.interactive=never", "fetch", "--quiet", "origin", cwd=dest)
        git("checkout", "--quiet", "--detach", commit, cwd=dest)
    head = git("rev-parse", "HEAD", cwd=dest)
    if head.lower() != commit.lower():
        raise RuntimeError(f"checked out {head}, expected {commit}")
    install_tests(dest)
    return {"action": "cloned", "dest": str(dest), "commit": head, "repository": pin["repository"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=ROOT / ".runtime" / "deskdive")
    parser.add_argument("--pin", type=Path, default=PIN_PATH)
    args = parser.parse_args()
    try:
        pin = load_pin(args.pin)
        result = fetch(pin, args.dest)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"deskdive fetch error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
