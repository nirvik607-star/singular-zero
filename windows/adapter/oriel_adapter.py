"""Windows UIA PlatformAdapter wrapping YordiLorenzo/oriel v0.1.3 (Apache-2.0).

Pinned upstream tag: v0.1.3 (d2f3962a05f8db0299417bb115dea4e94cf28450)
AutoSetFocus=off; zero shell execution; cross-platform importable for offline tests.
"""
from __future__ import annotations

import copy
import ctypes
import hashlib
import hmac
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Mapping, Protocol

from zero_core.platform_adapter import ActionResult, ActionStep, PlatformAdapter
from zero_core.provdom import USER_FINAL, evaluate_action
from zero_core.undo import UndoToken

ORIEL_PINNED_VERSION = "v0.1.3"
ORIEL_PINNED_TAG_SHA = "d2f3962a05f8db0299417bb115dea4e94cf28450"
ORIEL_LICENSE = "Apache-2.0"

_CREATE_NO_WINDOW = 0x08000000
_VK_ESCAPE = 0x1B
_SECURE_ROLES = frozenset({"password", "securetextfield", "passwordfield", "edit_password"})
_SENSITIVE_MARKERS = (
    "incognito", "inprivate", "private window", "private browsing",
    "1password", "bitwarden", "keepass", "windows security",
    "credential manager", "password", "uac",
)
_EXTRA_SCRIPT_EXTS = frozenset({
    ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".hta", ".lnk", ".scr", ".sh", ".py",
})


class OrielTransport(Protocol):
    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...
    def close(self) -> None: ...


def verify_oriel_binary(exe_path: Path | str, sums_path: Path | str) -> tuple[bool, str]:
    """Verify SHA-256 of oriel.exe against SHA256SUMS (case-insensitive exact match)."""
    exe, sums = Path(exe_path), Path(sums_path)
    if not exe.is_file():
        return False, f"binary_missing:{exe}"
    if not sums.is_file():
        return False, f"sums_missing:{sums}"

    digest = hashlib.sha256()
    try:
        with exe.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                digest.update(chunk)
        actual = digest.hexdigest().lower()
        lines = sums.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return False, f"io_error:{exc}"

    target_name = exe.name.lower()
    expected = ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        cand_hash, cand_name = parts[0].strip().lower(), parts[1].strip().lstrip("*").strip()
        if len(cand_hash) != 64 or not all(c in "0123456789abcdef" for c in cand_hash):
            continue
        if Path(cand_name.replace("\\", "/")).name.lower() == target_name:
            expected = cand_hash
            break

    if not expected:
        return False, f"entry_not_found:{exe.name}"
    if not hmac.compare_digest(actual, expected):
        return False, f"sha256_mismatch:expected={expected[:12]}:actual={actual[:12]}"
    return True, f"verified:{actual[:12]}"


class StdioJsonRpcTransport:
    """Line-delimited JSON-RPC 2.0 MCP stdio client for oriel.exe (zero shell)."""

    def __init__(
        self,
        exe_path: Path | str,
        *,
        extra_args: list[str] | None = None,
        env: Mapping[str, str] | None = None,
        auto_set_focus: str = "off",
        cwd: Path | str | None = None,
    ) -> None:
        self._exe = Path(exe_path)
        self._args = list(extra_args or ())
        self._env = dict(env) if env is not None else None
        self._auto_set_focus = auto_set_focus
        self._cwd = str(cwd) if cwd is not None else None
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._seq = 0

    def _ensure_started(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        cmd = [str(self._exe), *self._args]
        kwargs: dict[str, Any] = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "shell": False,
            "bufsize": 1,
            "cwd": self._cwd,
        }
        if self._env is not None:
            env = dict(self._env)
            env.setdefault("ORIEL_AUTO_SET_FOCUS", self._auto_set_focus)
            kwargs["env"] = env
        if sys.platform == "win32":
            kwargs["creationflags"] = _CREATE_NO_WINDOW
        self._proc = subprocess.Popen(cmd, **kwargs)
        return self._proc

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None and proc.stdout is not None
            self._seq += 1
            req_id = self._seq
            payload = {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
            proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError(f"oriel_eof:{name}")
            resp = json.loads(line)
            if "error" in resp and resp["error"] is not None:
                raise RuntimeError(f"oriel_rpc_error:{resp['error']}")
            result = resp.get("result", resp)
            if isinstance(result, dict):
                return result
            return {"ok": True, "result": result}

    def close(self) -> None:
        with self._lock:
            if self._proc is None:
                return
            try:
                if self._proc.stdin is not None:
                    self._proc.stdin.close()
                if self._proc.poll() is None:
                    self._proc.terminate()
                    self._proc.wait(timeout=2.0)
            except (OSError, subprocess.TimeoutExpired):
                if self._proc.poll() is None:
                    self._proc.kill()
            finally:
                self._proc = None


def _extract_rect(node: Mapping[str, Any]) -> tuple[int, int, int, int] | None:
    if all(type(node.get(k)) is int for k in ("x", "y", "w", "h")):
        x, y, w, h = int(node["x"]), int(node["y"]), int(node["w"]), int(node["h"])
        return (x, y, w, h) if w > 0 and h > 0 else None
    bounds = node.get("bounds")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 4:
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bounds):
            x, y, w, h = (int(round(v)) for v in bounds)
            return (x, y, w, h) if w > 0 and h > 0 else None
    if isinstance(bounds, Mapping):
        if all(k in bounds for k in ("x", "y", "w", "h")):
            x, y, w, h = (int(round(bounds[k])) for k in ("x", "y", "w", "h"))
            return (x, y, w, h) if w > 0 and h > 0 else None
        if all(k in bounds for k in ("left", "top", "right", "bottom")):
            x, y = int(round(bounds["left"])), int(round(bounds["top"]))
            w, h = int(round(bounds["right"])) - x, int(round(bounds["bottom"])) - y
            return (x, y, w, h) if w > 0 and h > 0 else None
    return None


def _is_secure_node(node: Mapping[str, Any]) -> bool:
    role = str(node.get("role") or node.get("control_type") or "").strip().lower()
    sub = str(node.get("subrole") or "").strip().lower()
    return (
        node.get("secure") is True
        or node.get("is_password") is True
        or node.get("password") is True
        or role in _SECURE_ROLES
        or sub in _SECURE_ROLES
    )


def _has_dangerous_script_path(step: ActionStep) -> bool:
    candidates: list[str] = [step.target_label]
    for value in step.args.values():
        if isinstance(value, str):
            candidates.append(value)
        elif isinstance(value, (list, tuple)):
            candidates.extend(str(item) for item in value if isinstance(item, str))
    for raw in candidates:
        cleaned = raw.lower().replace('"', " ").replace("'", " ")
        for token in cleaned.split():
            base = Path(token.replace("\\", "/")).name
            suffix = Path(base).suffix
            if suffix in _EXTRA_SCRIPT_EXTS:
                return True
    return False


def _win32_foreground_title() -> str:
    if sys.platform != "win32":
        return ""
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value
    except Exception:
        return ""


class OrielAdapter(PlatformAdapter):
    """Single-owner Windows UIA adapter wrapping oriel v0.1.3 (AutoSetFocus=off)."""

    def __init__(
        self,
        transport: OrielTransport | None = None,
        *,
        exe_path: Path | str | None = None,
        sums_path: Path | str | None = None,
        verify_binary: bool = False,
        auto_set_focus: str = "off",
        takeover_signal_fn: Callable[[], tuple[bool, str]] | None = None,
        sensitive_window_fn: Callable[[], bool] | None = None,
        roi_crop_fn: Callable[[tuple[int, int, int, int]], bytes | None] | None = None,
        escape_window_s: float = 1.0,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        if verify_binary and exe_path is not None and sums_path is not None:
            ok, reason = verify_oriel_binary(exe_path, sums_path)
            if not ok:
                raise PermissionError(f"oriel_binary_verification_failed:{reason}")
        self.auto_set_focus = auto_set_focus
        self._transport = transport
        self._takeover_signal_fn = takeover_signal_fn
        self._sensitive_window_fn = sensitive_window_fn
        self._roi_crop_fn = roi_crop_fn
        self._escape_window_s = float(escape_window_s)
        self._clock = clock_fn or time.monotonic

        self._stopped = False
        self._stop_reason = ""
        self._last_esc_ts: float | None = None
        self._frame_seq = 0
        self._ref_map: dict[int, str] = {}
        self._el_cache: dict[int, dict[str, Any]] = {}
        self._last_focus: dict[str, Any] = {}
        self._last_title = ""
        self._last_app_name = ""
        self._last_window_titles: tuple[str, ...] = ()

    def stop(self, reason: str = "USER_STOP") -> None:
        self._stopped = True
        self._stop_reason = reason or "USER_STOP"

    def reset_stop(self) -> None:
        self._stopped = False
        self._stop_reason = ""
        self._last_esc_ts = None

    def register_escape_press(self, ts: float | None = None) -> bool:
        """Record an Escape keypress; two presses within escape_window_s trigger USER_STOP."""
        now = float(self._clock() if ts is None else ts)
        prev = self._last_esc_ts
        self._last_esc_ts = now
        if prev is not None and 0.0 <= (now - prev) <= self._escape_window_s:
            self.stop("USER_STOP")
            return True
        return False

    def is_interrupted(self) -> tuple[bool, str]:
        if self._stopped:
            return True, self._stop_reason or "USER_STOP"
        if self._takeover_signal_fn is not None:
            triggered, reason = self._takeover_signal_fn()
            if triggered:
                return True, reason or "USER_TAKEOVER"
        if sys.platform == "win32":
            try:
                if ctypes.windll.user32.GetAsyncKeyState(_VK_ESCAPE) & 0x0001:  # type: ignore[attr-defined]
                    if self.register_escape_press():
                        return True, self._stop_reason
            except Exception:
                pass
        return False, ""

    def is_sensitive_window(self) -> bool:
        if self._sensitive_window_fn is not None and self._sensitive_window_fn():
            return True
        candidates = [self._last_app_name, self._last_title, *self._last_window_titles]
        fg = _win32_foreground_title()
        if fg:
            candidates.append(fg)
        for text in candidates:
            low = (text or "").lower()
            if any(marker in low for marker in _SENSITIVE_MARKERS):
                return True
        return False

    def observe(self) -> dict[str, Any]:
        if self._transport is None:
            return {"schema": "zero.uia.raw.v1", "status": "unavailable", "message": "no_transport"}
        raw = self._transport.call_tool("tree", {"auto_set_focus": self.auto_set_focus})
        if raw.get("status") in ("unavailable", "denied", "error"):
            return {"schema": "zero.uia.raw.v1", "status": str(raw["status"]), "message": str(raw.get("message", ""))}

        self._frame_seq = int(raw["frame_seq"]) if type(raw.get("frame_seq")) is int and raw["frame_seq"] >= 0 else self._frame_seq + 1
        disp_in = raw.get("display") if isinstance(raw.get("display"), Mapping) else {}
        scale = float(disp_in.get("scale", 1.0) or 1.0)
        pixels = list(disp_in.get("pixels") or [1920, 1080])
        points = list(disp_in.get("points") or [max(1, int(round(pixels[0] / scale))), max(1, int(round(pixels[1] / scale)))])
        display: dict[str, Any] = {
            "points": [int(points[0]), int(points[1])],
            "pixels": [int(pixels[0]), int(pixels[1])],
            "scale": scale,
            "index": int(disp_in.get("index", 0)),
        }
        if isinstance(disp_in.get("origin"), (list, tuple)) and len(disp_in["origin"]) == 2:
            display["origin"] = [int(disp_in["origin"][0]), int(disp_in["origin"][1])]

        app_in = raw.get("app") if isinstance(raw.get("app"), Mapping) else {}
        app_name = str(app_in.get("name") or raw.get("app_name") or "")
        app = {"frontmost": bool(app_in.get("frontmost", True)), **({"name": app_name} if app_name else {})}

        raw_windows = list(raw.get("windows") or ())
        windows: list[dict[str, Any]] = []
        win_titles: list[str] = []
        for win in raw_windows:
            if not isinstance(win, Mapping):
                continue
            w_title = str(win.get("title") or win.get("name") or "")
            if w_title:
                win_titles.append(w_title)
            windows.append({k: v for k, v in win.items() if k != "value"})

        foc_in = raw.get("focus") if isinstance(raw.get("focus"), Mapping) else {}
        active_window = str(foc_in.get("window") or raw.get("window_id") or (windows[0].get("id", "") if windows else ""))
        active_title = str(raw.get("window_title") or foc_in.get("title") or (win_titles[0] if win_titles else ""))
        focus = {
            "frontmost": bool(foc_in.get("frontmost", app["frontmost"])),
            "window": active_window,
            "element": foc_in.get("element") if type(foc_in.get("element")) is int else None,
        }

        self._ref_map.clear()
        self._el_cache.clear()
        elements: list[dict[str, Any]] = []
        for idx, node in enumerate(raw.get("elements") or (), start=1):
            if not isinstance(node, Mapping):
                continue
            rect = _extract_rect(node)
            if rect is None:
                continue
            x, y, w, h = rect
            n = int(node["n"]) if type(node.get("n")) is int and node["n"] >= 1 else idx
            native_ref = str(node.get("ref") or node.get("id") or f"el:{n}")
            self._ref_map[n] = native_ref
            secure = _is_secure_node(node)
            role = str(node.get("role") or node.get("control_type") or "").strip().lower()
            el: dict[str, Any] = {
                "n": n,
                "role": role,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "enabled": False if secure else (node.get("enabled") is not False),
                "visible": node.get("visible") is not False,
                "secure": secure,
            }
            for key in ("label", "title", "placeholder", "help", "ancestor", "dialog", "layer", "subrole"):
                if not secure and node.get(key):
                    el[key] = str(node[key])
            # Strictly strip password values before leaving the adapter.
            if not secure and "value" in node and node["value"] is not None:
                el["value"] = str(node["value"])
            for flag in ("checked", "selected", "expanded", "overlay"):
                if type(node.get(flag)) is bool:
                    el[flag] = node[flag]
            elements.append(el)
            self._el_cache[n] = copy.deepcopy(el)

        self._last_focus = copy.deepcopy(focus)
        self._last_app_name = app_name
        self._last_title = active_title
        self._last_window_titles = tuple(win_titles)
        inventory_complete = bool(raw.get("inventory_complete", not raw.get("partial", False)))
        return {
            "schema": "zero.uia.raw.v1",
            "table": str(raw.get("table") or "oriel-uia")[:64],
            "frame_seq": self._frame_seq,
            "coordinate_space": str(raw.get("coordinate_space") or "physical_pixels"),
            "display": display,
            "app": app,
            "focus": focus,
            "window_id": active_window,
            "windows": windows,
            "elements": elements,
            "truncated": bool(raw.get("truncated", False)),
            "inventory_complete": inventory_complete,
        }

    def _label_for(self, target: int) -> str:
        el = self._el_cache.get(target)
        return str(el.get("label") or el.get("title") or "") if el else ""

    def act(self, step: ActionStep) -> ActionResult:
        t0 = time.perf_counter()
        stopped, stop_reason = self.is_interrupted()
        if stopped:
            return ActionResult(False, stop_reason, (time.perf_counter() - t0) * 1000.0)
        if self.is_sensitive_window():
            return ActionResult(False, "SENSITIVE_WINDOW", (time.perf_counter() - t0) * 1000.0)

        act_name = (step.action or "").strip().lower()
        # Defense-in-depth beyond oriel v0.1.3's launch bypass fix.
        if act_name in ("launch", "shell"):
            if step.provenance != USER_FINAL:
                return ActionResult(False, "PROVDOM_UNTRUSTED_HIGH_RISK", (time.perf_counter() - t0) * 1000.0)
            if _has_dangerous_script_path(step):
                return ActionResult(False, "PROVDOM_DANGEROUS_LAUNCH", (time.perf_counter() - t0) * 1000.0)

        verdict = evaluate_action(
            act_name,
            step.args,
            provenance=step.provenance,
            user_goal=str(step.args.get("user_goal", "")),
            target_label=step.target_label or self._label_for(step.target),
            confirmed_token=bool(step.args.get("confirmed_token", False)),
        )
        if not verdict.allowed:
            code = "CONFIRMATION_REQUIRED" if verdict.requires_confirmation else verdict.code
            return ActionResult(
                False, code, (time.perf_counter() - t0) * 1000.0,
                details={"reason": verdict.reason, "requires_confirmation": verdict.requires_confirmation},
            )

        if self._transport is None:
            return ActionResult(False, "NO_TRANSPORT", (time.perf_counter() - t0) * 1000.0)

        ref = self._ref_map.get(step.target, "")
        if step.target and not ref:
            if self._ref_map:
                return ActionResult(False, "STALE_REF", (time.perf_counter() - t0) * 1000.0)
            ref = str(step.target)

        undo_state: dict[str, Any] | None = None
        cached = self._el_cache.get(step.target)
        if act_name in ("activate", "click", "press"):
            rpc_name, rpc_args = "press", {"ref": ref}
        elif act_name == "focus":
            prev_el = self._last_focus.get("element")
            undo_state = {
                "kind": "tab_focus",
                "focus": copy.deepcopy(self._last_focus),
                "ref": self._ref_map.get(prev_el, "") if type(prev_el) is int else "",
            }
            rpc_name, rpc_args = "focus", {"ref": ref}
        elif act_name in ("type", "fill"):
            if cached is not None and cached.get("secure"):
                return ActionResult(False, "SENSITIVE_FIELD", (time.perf_counter() - t0) * 1000.0)
            text = str(step.args.get("text", ""))
            undo_state = {
                "kind": "draft_text",
                "id": step.target,
                "ref": ref,
                "value": str(cached.get("value", "")) if cached else "",
            }
            rpc_name, rpc_args = "fill", {"ref": ref, "text": text, "auto_set_focus": self.auto_set_focus == "on"}
        elif act_name == "scroll":
            delta = int(step.args.get("delta", step.args.get("amount", 1)))
            direction = str(step.args.get("direction", "down"))
            undo_state = {
                "kind": "window_geometry",
                "id": step.target,
                "ref": ref,
                "direction": "up" if direction == "down" else "down",
                "amount": abs(delta),
            }
            rpc_name, rpc_args = "scroll", {"ref": ref, "direction": direction, "amount": abs(delta)}
        elif act_name == "diff":
            rpc_name, rpc_args = "diff", dict(step.args)
        else:
            return ActionResult(False, f"UNSUPPORTED_ACTION:{act_name}", (time.perf_counter() - t0) * 1000.0)

        resp = self._transport.call_tool(rpc_name, rpc_args)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ok = bool(resp.get("ok", True)) and not resp.get("error")
        if not ok:
            return ActionResult(False, str(resp.get("code", "RPC_ERROR")), elapsed_ms, details=resp)

        if act_name in ("type", "fill") and cached is not None:
            cached["value"] = rpc_args["text"]
        elif act_name == "focus":
            self._last_focus["element"] = step.target
        return ActionResult(True, "OK", elapsed_ms, undo_state, details=resp)

    def restore_undo(self, token: UndoToken) -> bool:
        if self._transport is None:
            return False
        stopped, _ = self.is_interrupted()
        if stopped or self.is_sensitive_window():
            return False
        state = token.before_state
        ref = str(state.get("ref") or "")
        if not ref and type(state.get("id")) is int:
            ref = self._ref_map.get(int(state["id"]), "")
        if token.kind == "draft_text" and ref:
            val = str(state.get("value", ""))
            resp = self._transport.call_tool("fill", {"ref": ref, "text": val, "auto_set_focus": self.auto_set_focus == "on"})
            ok = bool(resp.get("ok", True)) and not resp.get("error")
            if ok and type(state.get("id")) is int and state["id"] in self._el_cache:
                self._el_cache[state["id"]]["value"] = val
            return ok
        if token.kind == "tab_focus":
            if not ref and isinstance(state.get("focus"), Mapping):
                prev_el = state["focus"].get("element")
                if type(prev_el) is int:
                    ref = self._ref_map.get(prev_el, "")
            if not ref:
                return False
            resp = self._transport.call_tool("focus", {"ref": ref})
            ok = bool(resp.get("ok", True)) and not resp.get("error")
            if ok and isinstance(state.get("focus"), Mapping):
                self._last_focus = copy.deepcopy(dict(state["focus"]))
            return ok
        if token.kind == "window_geometry" and ref:
            if "direction" in state:
                resp = self._transport.call_tool("scroll", {"ref": ref, "direction": str(state["direction"]), "amount": int(state.get("amount", 1))})
                return bool(resp.get("ok", True)) and not resp.get("error")
            if "bounds" in state:
                resp = self._transport.call_tool("move_window", {"ref": ref, "bounds": list(state["bounds"])})
                return bool(resp.get("ok", True)) and not resp.get("error")
        return False

    def crop_roi(self, region: tuple[int, int, int, int]) -> bytes | None:
        """Optional hook for HCU-lease ROI cropper; never takes full-screen screenshots."""
        if self._roi_crop_fn is None:
            return None
        if len(region) != 4 or region[2] <= 0 or region[3] <= 0:
            return None
        return self._roi_crop_fn(region)
