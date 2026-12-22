"""Offline repository governance checks. Standard library only, zero network."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MAX_ZERO_CORE_LOC = 2500
FAKE_SECRET_MARKER = "# fake-secret-fixture"

FORBIDDEN_EXTENSIONS = frozenset({
    ".onnx",
    ".gguf",
    ".safetensors",
    ".wav",
    ".mp4",
    ".mov",
    ".png",
    ".jpg",
    ".jpeg",
    ".exe",
    ".dll",
    ".dylib",
    ".dpapi",
    ".key",
    ".pem",
    ".pfx",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".env",
    ".mcpb",
    ".msi",
})

SECRET_PATTERNS = (
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("openai_proj_key", re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}")),
    ("github_pat", re.compile(r"ghp_[A-Za-z0-9]{36}")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)

MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
SKIP_SCHEMES = ("http://", "https://", "mailto:", "data:", "tel:")


def list_tracked_files(root: Path = ROOT) -> list[str]:
    out = subprocess.check_output(["git", "ls-files"], cwd=root, encoding="utf-8")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _iter_unquoted_md_lines(text: str):
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        yield lineno, INLINE_CODE_RE.sub("", line)


def check_markdown_links(root: Path, rel_paths: list[str]) -> list[str]:
    errors: list[str] = []
    for rel in rel_paths:
        if not rel.lower().endswith(".md"):
            continue
        path = root / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in _iter_unquoted_md_lines(text):
            for match in MD_LINK_RE.finditer(line):
                raw_target = match.group(1).strip()
                if not raw_target or raw_target.startswith("#"):
                    continue
                if raw_target.lower().startswith(SKIP_SCHEMES):
                    continue
                if raw_target.startswith("<") and raw_target.endswith(">"):
                    raw_target = raw_target[1:-1].strip()
                target_path = raw_target.split("#", 1)[0].split("?", 1)[0].strip()
                if not target_path:
                    continue
                resolved = (path.parent / target_path).resolve()
                if not resolved.exists():
                    errors.append(f"{rel}:{lineno}: broken link '{raw_target}'")
    return errors


def count_zero_core_loc(root: Path) -> tuple[int, dict[str, int]]:
    zero_dir = root / "zero_core"
    if not zero_dir.is_dir():
        return 0, {}
    per_file: dict[str, int] = {}
    for py_file in sorted(zero_dir.glob("*.py")):
        lines = py_file.read_text(encoding="utf-8", errors="replace").splitlines()
        per_file[py_file.relative_to(root).as_posix()] = len(lines)
    return sum(per_file.values()), per_file


def check_zero_core_loc(root: Path, max_loc: int = MAX_ZERO_CORE_LOC) -> tuple[int, list[str]]:
    total, _ = count_zero_core_loc(root)
    if total > max_loc:
        return total, [f"zero_core/*.py LOC {total} exceeds budget {max_loc}"]
    return total, []


def check_forbidden_extensions(rel_paths: list[str]) -> list[str]:
    errors: list[str] = []
    for rel in rel_paths:
        p = PurePosixPath(rel)
        name_lower = p.name.lower()
        suffix_lower = p.suffix.lower()
        if name_lower == ".env" or name_lower.startswith(".env."):
            errors.append(f"{rel}: forbidden env file")
        elif suffix_lower in FORBIDDEN_EXTENSIONS:
            errors.append(f"{rel}: forbidden extension '{suffix_lower}'")
    return errors


def check_secrets(root: Path, rel_paths: list[str]) -> list[str]:
    errors: list[str] = []
    for rel in rel_paths:
        path = root / rel
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw:
            continue
        text = raw.decode("utf-8", errors="ignore")
        if FAKE_SECRET_MARKER in text:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    errors.append(f"{rel}:{lineno}: potential leaked {label}")
    return errors


def check_upstream_attribution(root: Path, rel_paths: list[str]) -> list[str]:
    third_party_path = root / "THIRD_PARTY.md"
    third_party = (
        third_party_path.read_text(encoding="utf-8", errors="replace")
        if third_party_path.is_file()
        else ""
    )
    errors: list[str] = []
    for rel in rel_paths:
        p = PurePosixPath(rel)
        parts = p.parts
        if p.suffix.lower() not in {".py", ".js"}:
            continue
        in_zero_upstream = len(parts) >= 3 and parts[0] == "zero_core" and parts[1] == "upstream"
        in_win_upstream = len(parts) >= 3 and parts[0] == "windows" and "upstream" in parts[1:-1]
        if not (in_zero_upstream or in_win_upstream):
            continue
        if p.name not in third_party:
            errors.append(f"{rel}: missing filename reference in THIRD_PARTY.md")
    return errors


def check_voice_manifest(root: Path) -> list[str]:
    manifest_path = root / "assets" / "voice-manifest.json"
    if not manifest_path.is_file():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"assets/voice-manifest.json: invalid JSON ({exc})"]
    if not isinstance(data, dict):
        return ["assets/voice-manifest.json: expected JSON object"]
    errors: list[str] = []
    if isinstance(data.get("models"), list):
        for idx, model in enumerate(data["models"]):
            if not isinstance(model, dict):
                errors.append(f"assets/voice-manifest.json: models[{idx}] must be an object")
                continue
            for key in ("id", "license"):
                val = model.get(key)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"assets/voice-manifest.json: models[{idx}] missing non-empty '{key}'")
            files = model.get("files")
            if not isinstance(files, list) or not files:
                errors.append(f"assets/voice-manifest.json: models[{idx}] missing non-empty 'files' list")
                continue
            for fidx, fentry in enumerate(files):
                if not isinstance(fentry, dict):
                    errors.append(f"assets/voice-manifest.json: models[{idx}].files[{fidx}] must be an object")
                    continue
                for fkey in ("target_path", "sha256"):
                    fval = fentry.get(fkey)
                    if not isinstance(fval, str) or not fval.strip():
                        errors.append(
                            f"assets/voice-manifest.json: models[{idx}].files[{fidx}] missing non-empty '{fkey}'"
                        )
        return errors
    if isinstance(data.get("assets"), list):
        for idx, entry in enumerate(data["assets"]):
            if not isinstance(entry, dict):
                errors.append(f"assets/voice-manifest.json: assets[{idx}] must be an object")
                continue
            for key in ("license", "sha256"):
                val = entry.get(key)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"assets/voice-manifest.json: assets[{idx}] missing non-empty '{key}'")
        return errors
    return ["assets/voice-manifest.json: expected object with 'models' or 'assets' list"]


def run_checks(root: Path = ROOT, max_loc: int = MAX_ZERO_CORE_LOC) -> dict[str, object]:
    rel_paths = list_tracked_files(root)
    loc_total, loc_errors = check_zero_core_loc(root, max_loc=max_loc)
    checks = {
        "markdown_links": check_markdown_links(root, rel_paths),
        "zero_core_loc": loc_errors,
        "forbidden_extensions": check_forbidden_extensions(rel_paths),
        "secrets": check_secrets(root, rel_paths),
        "upstream_attribution": check_upstream_attribution(root, rel_paths),
        "voice_manifest": check_voice_manifest(root),
    }
    failures = [msg for errs in checks.values() for msg in errs]
    return {
        "ok": not failures,
        "tracked_files": len(rel_paths),
        "zero_core_loc": loc_total,
        "zero_core_loc_budget": max_loc,
        "checks": checks,
        "failures": failures,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-loc", type=int, default=MAX_ZERO_CORE_LOC)
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)
    report = run_checks(ROOT, max_loc=args.max_loc)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"check_repo: {status} "
            f"(tracked={report['tracked_files']}, "
            f"zero_core_loc={report['zero_core_loc']}/{report['zero_core_loc_budget']})"
        )
        for msg in report["failures"]:
            print(f"  - {msg}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
