"""Clean Stage 0 Windows 11 environment doctor (zero Comet, Codex, or LM Studio deps)."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Mapping

from .oriel_adapter import ORIEL_PINNED_TAG_SHA, ORIEL_PINNED_VERSION, verify_oriel_binary

_API_KEY_ENVS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")
_SMART_APP_CONTROL_ADVISORY = (
    "Windows Smart App Control blocks unsigned executables; verify SHA256SUMS + "
    "gh attestation verify and build from source for a signed installer."
)
_BILLING_REMINDER = (
    "Use a Paid Cloud Billing tier with zero-training terms before enabling live desktop context."
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _check_python() -> dict[str, Any]:
    ver = sys.version_info
    ver_str = f"{ver.major}.{ver.minor}.{ver.micro}"
    if (ver.major, ver.minor) >= (3, 12):
        return {"status": "ok", "version": ver_str}
    if (ver.major, ver.minor) == (3, 11):
        return {"status": "warn", "version": ver_str, "note": "Python >=3.12 recommended"}
    return {"status": "fail", "version": ver_str, "note": "Python >=3.11 required"}


def _check_oriel(
    root: Path,
    oriel_path: Path | None,
    sums_path: Path | None,
    env: Mapping[str, str],
) -> dict[str, Any]:
    candidates: list[Path] = []
    if oriel_path is not None:
        candidates.append(Path(oriel_path))
    if env.get("ZERO_ORIEL"):
        candidates.append(Path(env["ZERO_ORIEL"]))
    candidates.append(root / ".runtime" / "oriel.exe")
    if env.get("ORIEL_PATH"):
        candidates.append(Path(env["ORIEL_PATH"]))
    candidates.extend([
        root / ".local" / "bin" / "oriel.exe",
        root / ".local" / "oriel.exe",
        root / "windows" / "adapter" / "bin" / "oriel.exe",
    ])
    which = shutil.which("oriel.exe")
    if which:
        candidates.append(Path(which))

    found = next((p for p in candidates if p.is_file()), None)
    base = {
        "pinned_version": ORIEL_PINNED_VERSION,
        "pinned_tag_sha": ORIEL_PINNED_TAG_SHA,
        "smart_app_control_advisory": _SMART_APP_CONTROL_ADVISORY,
    }
    if found is None:
        return {"status": "warn", "present": False, "verified": False, "reason": "oriel.exe not found", **base}

    sums = Path(sums_path) if sums_path is not None else found.parent / "SHA256SUMS"
    ok, reason = verify_oriel_binary(found, sums)
    return {
        "status": "ok" if ok else "fail",
        "present": True,
        "binary": "oriel.exe",
        "verified": ok,
        "reason": reason.split(":")[0],
        **base,
    }


def _check_api_keys(env: Mapping[str, str]) -> dict[str, Any]:
    # Never print, slice, hash, or expose any character or length of secret values.
    available = {name: bool(env.get(name, "").strip()) for name in _API_KEY_ENVS}
    any_key = any(available.values())
    return {
        "status": "ok" if any_key else "warn",
        "available": available,
        "billing_reminder": _BILLING_REMINDER,
    }


def _check_voice_manifest(root: Path) -> dict[str, Any]:
    manifest_path = root / "assets" / "voice-manifest.json"
    if not manifest_path.is_file():
        return {"status": "warn", "present": False, "files": [], "reason": "manifest_missing"}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "fail", "present": True, "files": [], "reason": f"invalid_manifest:{exc}"}

    entries: list[dict[str, Any]] = []
    if isinstance(data.get("models"), list):
        for model in data["models"]:
            if not isinstance(model, dict):
                continue
            model_id = str(model.get("id", ""))
            for fentry in model.get("files") or ():
                if not isinstance(fentry, dict):
                    continue
                target_rel = str(fentry.get("target_path", ""))
                expected = str(fentry.get("sha256", "")).strip()
                entries.append({"model_id": model_id, "target_path": target_rel, "expected_sha256": expected})
    elif isinstance(data.get("assets"), list):
        for asset in data["assets"]:
            if not isinstance(asset, dict):
                continue
            entries.append({
                "model_id": str(asset.get("id", asset.get("name", ""))),
                "target_path": str(asset.get("target_path", "")),
                "expected_sha256": str(asset.get("sha256", "")).strip(),
            })

    results: list[dict[str, Any]] = []
    has_mismatch = False
    for entry in entries:
        expected = entry["expected_sha256"]
        target_rel = entry["target_path"]
        if expected == "PENDING_OWNER_PIN":
            results.append({"model_id": entry["model_id"], "target_path": target_rel, "status": "pending_owner_pin"})
            continue
        target = root / target_rel if target_rel else None
        if target is None or not target.is_file():
            results.append({"model_id": entry["model_id"], "target_path": target_rel, "status": "missing_optional"})
            continue
        actual = _sha256_file(target)
        matched = actual == expected.lower()
        if not matched:
            has_mismatch = True
        results.append({
            "model_id": entry["model_id"],
            "target_path": target_rel,
            "status": "verified" if matched else "sha256_mismatch",
        })
    return {
        "status": "fail" if has_mismatch else "ok",
        "present": True,
        "schema_version": str(data.get("schema_version", "")),
        "file_count": len(results),
        "files": results,
    }


def _check_zero_core() -> dict[str, Any]:
    modules = ("zero_core.scenes", "zero_core.provdom", "zero_core.guidance", "zero_core.platform_adapter", "zero_core.undo")
    loaded: dict[str, bool] = {}
    errors: list[str] = []
    for mod in modules:
        try:
            importlib.import_module(mod)
            loaded[mod] = True
        except Exception as exc:
            loaded[mod] = False
            errors.append(f"{mod}:{type(exc).__name__}")
    return {"status": "ok" if not errors else "fail", "modules": loaded, "errors": errors}


def run_doctor(
    root: Path | str | None = None,
    *,
    oriel_path: Path | str | None = None,
    sums_path: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Run the Stage 0 Windows 11 environment check and return a JSON-serializable report."""
    repo_root = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    eff_env = os.environ if env is None else env
    checks = {
        "python": _check_python(),
        "oriel_binary": _check_oriel(repo_root, Path(oriel_path) if oriel_path else None, Path(sums_path) if sums_path else None, eff_env),
        "cloud_api_keys": _check_api_keys(eff_env),
        "voice_manifest": _check_voice_manifest(repo_root),
        "zero_core": _check_zero_core(),
    }
    ok = all(section.get("status") != "fail" for section in checks.values())
    return {
        "schema": "zero.doctor.v2",
        "platform": sys.platform,
        "ok": ok,
        "checks": checks,
        "notes": [_SMART_APP_CONTROL_ADVISORY, _BILLING_REMINDER],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Singular Zero Stage 0 Windows doctor (oriel v0.1.3)")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--root", type=Path, default=None, help="Repository root path")
    parser.add_argument("--oriel", type=Path, default=None, help="Explicit path to oriel.exe")
    parser.add_argument("--sums", type=Path, default=None, help="Explicit path to SHA256SUMS")
    args = parser.parse_args(argv)
    report = run_doctor(args.root, oriel_path=args.oriel, sums_path=args.sums)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for name, detail in report["checks"].items():
            print(f"[{detail['status'].upper():4}] {name}")
        print(f"Overall: {'PASS' if report['ok'] else 'FAIL'}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
