"""Thin Zero client for DeskDive's local Prompt, Status and Stop surface.

Zero sends finished text, reads status for display and keeps a local Stop.
DeskDive remains the only planner, owner and desktop driver. This module uses
only the documented DeskDive CLI with fixed argument vectors (no shell, no
approval path, no credentials, no desktop APIs). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable, Sequence


class DeskDiveError(RuntimeError):
    """Base error for unavailable, timed-out or rejected DeskDive CLI calls."""


class DeskDiveUnavailable(DeskDiveError):
    """The executable or resident daemon is not available."""


class DeskDiveTimeout(DeskDiveError):
    """A local DeskDive command exceeded its timeout."""


class DeskDiveCommandError(DeskDiveError):
    """DeskDive exited non-zero or returned an invalid response."""

    def __init__(self, message: str, exit_code: int = 0, stderr: str = ""):
        super().__init__(message)
        self.exit_code = exit_code
        self.stderr = stderr


class DeskDiveProtocolError(DeskDiveCommandError):
    """DeskDive output did not match the expected closed status/stop shape."""


@dataclass(frozen=True)
class DeskDiveStatus:
    state: str
    session_id: str = ""
    generation_id: int = 0
    scene_revision: int = 0
    observation_id: int | None = None
    next_seq: int = 0
    active_jobs: int = 0
    grant_owner: str | None = None
    pause_cause: Any = None

    @property
    def active(self) -> bool:
        return self.state in {"running", "reviewing", "editing"}


@dataclass(frozen=True)
class PromptResult:
    exit_code: int
    ok: bool
    stderr_tail: str = ""


@dataclass(frozen=True)
class StopResult:
    accepted: bool


Runner = Callable[[Sequence[str], float], subprocess.CompletedProcess]


def _runner(argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(argv),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )


def _safe_tail(text: str | None, limit: int = 400) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in (text or "")).split())[-limit:]


def _int(value: Any, default: int = 0) -> int:
    return value if type(value) is int else default


class DeskDiveClient:
    """Minimal local client; one subprocess per operation, no persistence."""

    def __init__(self, executable: str = "deskdive", *, timeout: float = 15.0,
                 prompt_timeout: float = 180.0, runner: Runner | None = None):
        self.executable = executable
        self.timeout = timeout
        self.prompt_timeout = prompt_timeout
        self._runner = runner or _runner

    def _call(self, args: Sequence[str], timeout: float) -> subprocess.CompletedProcess:
        argv = [self.executable, *args]
        try:
            result = self._runner(argv, timeout)
        except FileNotFoundError as exc:
            raise DeskDiveUnavailable(f"DeskDive executable not found: {self.executable}") from exc
        except subprocess.TimeoutExpired as exc:
            raise DeskDiveTimeout(f"DeskDive {' '.join(args)} timed out after {timeout:g}s") from exc
        if result.returncode != 0:
            message = f"DeskDive {' '.join(args)} exited {result.returncode}"
            stderr = _safe_tail(result.stderr)
            if result.returncode == 4:
                raise DeskDiveUnavailable(f"{message}: {stderr}" if stderr else message)
            raise DeskDiveCommandError(f"{message}: {stderr}" if stderr else message,
                                       result.returncode, stderr)
        return result

    def _json(self, args: Sequence[str], timeout: float) -> Any:
        result = self._call(args, timeout)
        try:
            return json.loads(result.stdout)
        except (TypeError, json.JSONDecodeError) as exc:
            raise DeskDiveProtocolError("DeskDive returned non-JSON output", 0, _safe_tail(result.stderr)) from exc

    def status(self) -> DeskDiveStatus:
        data = self._json(("session", "status", "--json"), self.timeout)
        if isinstance(data, dict) and isinstance(data.get("status"), dict):
            data = data["status"]
        if not isinstance(data, dict):
            raise DeskDiveProtocolError("DeskDive status was not an object")
        session = data.get("session")
        if not isinstance(session, dict):
            raise DeskDiveProtocolError("DeskDive status omitted session")
        state = session.get("state")
        if not isinstance(state, str) or not state:
            raise DeskDiveProtocolError("DeskDive status omitted session.state")
        owner = data.get("grant_owner", session.get("grant_owner"))
        return DeskDiveStatus(
            state=state,
            session_id=str(session.get("session_id") or ""),
            generation_id=_int(session.get("generation_id")),
            scene_revision=_int(session.get("scene_revision")),
            observation_id=session.get("observation_id") if type(session.get("observation_id")) is int else None,
            next_seq=_int(session.get("next_seq")),
            active_jobs=_int(data.get("active_jobs")),
            grant_owner=owner if isinstance(owner, str) else None,
            pause_cause=session.get("pause_cause"),
        )

    def prompt(self, text: str) -> PromptResult:
        """Send finalized text to an already-running daemon via attached run --prompt.

        Status is checked first so `run --prompt` never starts a standalone
        owner/model behind the user's back. stdout can contain model text and
        is intentionally not retained in the returned result.
        """
        if not isinstance(text, str) or not text.strip():
            raise ValueError("prompt text must be non-blank")
        self.status()
        result = self._call(("run", "--prompt", text, "--text-only", "--headless"), self.prompt_timeout)
        return PromptResult(exit_code=result.returncode, ok=result.returncode == 0,
                            stderr_tail=_safe_tail(result.stderr))

    def stop(self) -> StopResult:
        data = self._json(("session", "stop", "--json"), self.timeout)
        accepted = data == "accepted" or (isinstance(data, dict) and data.get("accepted") is True)
        if not accepted:
            raise DeskDiveProtocolError("DeskDive stop was not accepted")
        return StopResult(accepted=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero's thin DeskDive Prompt/Status/Stop client.")
    parser.add_argument("--exe", default="deskdive", help="DeskDive executable name or path")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--prompt-timeout", type=float, default=180.0)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    sub.add_parser("stop")
    prompt = sub.add_parser("prompt")
    prompt.add_argument("text")
    args = parser.parse_args(argv)
    client = DeskDiveClient(args.exe, timeout=args.timeout, prompt_timeout=args.prompt_timeout)
    try:
        if args.command == "status":
            status = client.status()
            print(json.dumps({
                "state": status.state, "active": status.active,
                "generation_id": status.generation_id, "scene_revision": status.scene_revision,
                "observation_id": status.observation_id, "active_jobs": status.active_jobs,
                "grant_owner": status.grant_owner,
            }, sort_keys=True))
        elif args.command == "stop":
            print(json.dumps({"accepted": client.stop().accepted}, sort_keys=True))
        else:
            result = client.prompt(args.text)
            print(json.dumps({"exit_code": result.exit_code, "ok": result.ok}, sort_keys=True))
            return 0 if result.ok else 1
    except DeskDiveError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
