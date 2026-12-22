"""Runnable CLI entrypoint for Singular Zero (offline-safe by default)."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import sys
from typing import Any, Sequence

from .delta_prompt import DeltaPromptCompiler
from .planner import ENDPOINTS, call_provider
from .scenes import normalize_scene
from .spend import MODEL_PRICING, SpendLedger


def _synthetic_raw_scene() -> dict[str, Any]:
    return {
        "schema": "zero.ax.raw.v1", "table": "dry_run_t1", "frame_seq": 1,
        "coordinate_space": "screen_points", "window_id": "w1", "inventory_complete": True,
        "display": {"points": [1280, 720], "pixels": [2560, 1440], "scale": 2.0, "index": 0},
        "app": {"frontmost": True, "name": "DemoEditor"},
        "focus": {"frontmost": True, "window": "w1", "element": 2},
        "elements": [
            {"n": 1, "role": "AXButton", "label": "Save", "x": 40, "y": 40, "w": 80, "h": 28, "enabled": True},
            {"n": 2, "role": "AXTextField", "label": "Note", "value": "", "x": 40, "y": 90, "w": 300, "h": 30, "enabled": True},
            {"n": 3, "role": "AXButton", "label": "Cancel", "x": 140, "y": 40, "w": 80, "h": 28, "enabled": True},
        ],
    }


def run_dry_run(*, goal: str = "Focus the Note field", model: str = "gemini-3.5-flash-lite") -> dict[str, Any]:
    scene = normalize_scene(_synthetic_raw_scene())
    packet = DeltaPromptCompiler().compile(scene, goal=goal, intent_epoch=1)
    est_usd = SpendLedger(cap_usd=0.50).estimate_cost(model, input_tokens=packet.estimated_tokens, output_tokens=128)
    return {
        "mode": "dry_run", "provenance": "[MOCK]", "network_calls": 0, "desktop_mutations": 0,
        "model": model, "estimated_tokens": packet.estimated_tokens, "roi_crop_needed": packet.roi_crop_needed,
        "estimated_cost_usd": round(est_usd, 8), "static_prefix_len": len(packet.static_prefix),
    }


def run_doctor() -> dict[str, Any]:
    out: dict[str, Any] = {
        "mode": "doctor", "python": platform.python_version(), "os": platform.system(),
        "arch": platform.machine(), "models_known": sorted(MODEL_PRICING),
        "provider_env_configured": {p: bool(os.getenv(v)) for p, (_, _, v) in ENDPOINTS.items() if v},
        "mic_opened": False, "desktop_opened": False, "network_calls": 0,
    }
    if platform.system() == "Windows":
        try:
            from windows.adapter.doctor_v2 import run_doctor as win_doctor
            out["windows_doctor"] = win_doctor()
        except Exception as exc:
            out["windows_doctor_error"] = type(exc).__name__
    return out


def run_replay() -> tuple[int, dict[str, Any]]:
    try:
        from evaluation import suite_v1  # type: ignore[import-not-found]
    except ImportError:
        return 2, {"mode": "replay", "ok": False, "error": "evaluation.suite_v1_not_installed"}
    runner = getattr(suite_v1, "run_suite", None) or getattr(suite_v1, "run_replay", None)
    if not callable(runner):
        return 2, {"mode": "replay", "ok": False, "error": "evaluation.suite_v1_missing_runner"}
    res = runner()
    ok = bool(res.get("failed", 0) == 0 and res.get("unapproved_mutations", 0) == 0)
    return (0 if ok else 1), {"mode": "replay", "ok": ok, "summary": res}


def _build_live_adapter(args: argparse.Namespace) -> Any:
    choice = args.desktop_adapter
    if choice == "oriel":
        from pathlib import Path
        from windows.adapter.oriel_adapter import OrielAdapter, StdioJsonRpcTransport, verify_oriel_binary
        if not args.oriel_exe or not args.oriel_sums:
            raise ValueError("oriel_requires_exe_and_sums")
        ok, detail = verify_oriel_binary(Path(args.oriel_exe), Path(args.oriel_sums))
        if not ok:
            raise ValueError(f"oriel_checksum_failed:{detail}")
        return OrielAdapter(StdioJsonRpcTransport(Path(args.oriel_exe)))
    if choice == "agent_desktop":
        from macos.adapter.agent_desktop_adapter import AgentDesktopAdapter
        return AgentDesktopAdapter()
    return None


def run_live(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    if not args.goal:
        return 2, {"mode": "live", "ok": False, "error": "missing_goal"}
    key: str | None = None
    if args.provider != "local":
        _, _, env_var = ENDPOINTS[args.provider]
        key = getpass.getpass(f"{env_var}: ") if args.ask_key else os.getenv(env_var)
        if not key:
            return 2, {"mode": "live", "ok": False, "error": "missing_key"}
    ledger = SpendLedger(cap_usd=float(args.budget_usd))
    prov = "[LIVE_API]" if args.provider != "local" else "[LOCAL_MODEL]"
    if args.desktop_adapter == "synthetic":
        packet = DeltaPromptCompiler().compile(normalize_scene(_synthetic_raw_scene()), goal=args.goal, intent_epoch=1)
        text, usage = call_provider(
            args.provider, args.model, packet.static_prefix, f"{packet.goal_anchor}\n{packet.dynamic_payload}",
            key=key, local_port=args.local_port, ledger=ledger,
        )
        return 0, {
            "mode": "live", "desktop_adapter": "synthetic", "ok": True, "provenance": prov,
            "provider": args.provider, "model": args.model, "privacy": args.privacy,
            "response_len": len(text), "usage": usage, "ledger": ledger.summary(),
        }
    from dataclasses import asdict
    from .executor import SingleExecutor
    from .planner import DripFeedRouter
    from .telemetry import TelemetryLog
    try:
        adapter = _build_live_adapter(args)
    except Exception as exc:
        return 2, {"mode": "live", "ok": False, "error": str(exc)[:120]}
    router = DripFeedRouter(
        provider=args.provider, api_key=key, r1_local_port=args.local_port,
        r3_model=args.model, ledger=ledger,
    )
    telem = TelemetryLog()
    exe = SingleExecutor(adapter, router, ledger=ledger, telemetry=telem, privacy_mode=args.privacy)
    report = exe.run_goal(args.goal)
    return (0 if report.outcome in ("observed", "undone", "ask", "skip") else 1), {
        "mode": "live", "desktop_adapter": args.desktop_adapter, "ok": report.outcome == "observed",
        "provenance": f"{prov} [USER_CONFIRMED]", "provider": args.provider, "model": args.model,
        "privacy": args.privacy, "report": asdict(report), "ledger": ledger.summary(),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Singular Zero offline-first CLI.")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--replay", action="store_true")
    mode.add_argument("--doctor", action="store_true")
    mode.add_argument("--allow-live", action="store_true")
    p.add_argument("--provider", choices=sorted(ENDPOINTS), default="gemini")
    p.add_argument("--model", default="gemini-helium")
    p.add_argument("--budget-usd", type=float, default=0.50)
    p.add_argument("--privacy", choices=("hybrid", "text_only", "local_only"), default="hybrid")
    p.add_argument("--desktop-adapter", choices=("synthetic", "oriel", "agent_desktop"), default="synthetic")
    p.add_argument("--oriel-exe", default="")
    p.add_argument("--oriel-sums", default="")
    p.add_argument("--goal", default="Focus the Note field")
    p.add_argument("--ask-key", action="store_true")
    p.add_argument("--local-port", type=int, default=None)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.doctor:
        print(json.dumps(run_doctor(), indent=2))
        return 0
    if args.replay:
        code, report = run_replay()
        print(json.dumps(report, indent=2))
        return code
    if args.allow_live:
        code, report = run_live(args)
        print(json.dumps(report, indent=2))
        return code
    model = args.model if args.model in MODEL_PRICING else "gemini-3.5-flash-lite"
    print(json.dumps(run_dry_run(goal=args.goal, model=model), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
