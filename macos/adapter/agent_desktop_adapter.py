"""macOS PlatformAdapter wrapping vercel-labs/agent-desktop (Apache-2.0).

Pinned upstream commit: 821a25e67d49bfb8824e643903a27dde4c418dae
Echo-paced typing + details.typing readback contract: 76cee7d

All native references stay local to this adapter. The default transport fails
closed so offline tests and CI never touch the live macOS desktop.
"""
from __future__ import annotations

import base64
import time
from typing import Any, Callable

from zero_core.platform_adapter import ActionResult, ActionStep, PlatformAdapter
from zero_core.provdom import evaluate_action
from zero_core.undo import UndoToken

AGENT_DESKTOP_PINNED_SHA = "821a25e67d49bfb8824e643903a27dde4c418dae"
AGENT_DESKTOP_TYPING_SHA = "76cee7d"
RAW_SCHEMA = "zero.ad.raw.v1"

TransportFn = Callable[[str, dict[str, Any]], dict[str, Any]]

_SECURE_ROLES = frozenset({"password", "securetextfield", "passwordfield", "axsecuretextfield"})
_SENSITIVE_APP_MARKERS = (
    "keychain access",
    "1password",
    "bitwarden",
    "private browsing",
    "incognito",
    "inprivate",
    "passwords",
)
_SENSITIVE_TITLE_MARKERS = (
    "private browsing",
    "incognito",
    "inprivate",
    "password",
    "keychain",
    "1password",
    "bitwarden",
    "touch id",
    "enter password",
)
_SETTINGS_APP_MARKERS = ("system settings", "system preferences")
_TEXT_KEYS = ("label", "title", "placeholder", "value", "help", "ancestor", "dialog")


def _closed_transport(command: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {"ok": False, "status": "unavailable", "message": f"agent-desktop transport not configured for {command}"}


def _pair_int(value: Any, fallback: list[int]) -> list[int]:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            a, b = int(round(float(value[0]))), int(round(float(value[1])))
            if a > 0 and b > 0:
                return [a, b]
        except (TypeError, ValueError):
            pass
    return list(fallback)


def _extract_rect(node: dict[str, Any]) -> tuple[int, int, int, int] | None:
    bounds = node.get("bounds")
    if isinstance(bounds, dict):
        vals = [bounds.get(k) for k in ("x", "y", "w", "h")]
        if vals[2] is None:
            vals[2] = bounds.get("width")
        if vals[3] is None:
            vals[3] = bounds.get("height")
    elif isinstance(bounds, (list, tuple)) and len(bounds) == 4:
        vals = list(bounds)
    else:
        vals = [node.get("x"), node.get("y"), node.get("w", node.get("width")), node.get("h", node.get("height"))]
    try:
        x, y, w, h = (int(round(float(v))) for v in vals)
    except (TypeError, ValueError):
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


class AgentDesktopAdapter(PlatformAdapter):
    """Fail-closed macOS adapter over vercel-labs/agent-desktop snapshots and actions."""

    def __init__(
        self,
        transport: TransportFn | None = None,
        *,
        takeover_fn: Callable[[], bool | str] | None = None,
        clock: Callable[[], float] = time.monotonic,
        esc_window_s: float = 1.0,
    ) -> None:
        self._transport = transport or _closed_transport
        self._takeover_fn = takeover_fn
        self._clock = clock
        self._esc_window_s = float(esc_window_s)
        self._stop_reason = ""
        self._esc_times: list[float] = []
        self._frame_seq = 0
        self._ref_map: dict[int, str] = {}
        self._value_cache: dict[int, str] = {}
        self._bounds_cache: dict[int, list[int]] = {}
        self._last_app: dict[str, Any] = {}
        self._last_window_title = ""
        self._last_focus: dict[str, Any] = {}
        self._last_elements: list[dict[str, Any]] = []
        self._sensitive_override = False

    def request_stop(self, reason: str = "USER_STOP") -> None:
        self._stop_reason = reason or "USER_STOP"

    def clear_stop(self) -> None:
        self._stop_reason = ""
        self._esc_times.clear()

    def set_sensitive(self, flag: bool) -> None:
        self._sensitive_override = bool(flag)

    def record_escape(self, timestamp: float | None = None) -> bool:
        """Record a local Esc keypress; return True when Escx2 occurs inside esc_window_s."""
        ts = self._clock() if timestamp is None else float(timestamp)
        cutoff = ts - self._esc_window_s
        self._esc_times = [t for t in self._esc_times if t >= cutoff]
        self._esc_times.append(ts)
        if len(self._esc_times) >= 2:
            self._stop_reason = "USER_STOP"
            return True
        return False

    def is_interrupted(self) -> tuple[bool, str]:
        if self._stop_reason:
            return True, self._stop_reason
        if self._takeover_fn is not None:
            signal = self._takeover_fn()
            if signal:
                return True, signal if isinstance(signal, str) else "USER_TAKEOVER"
        return False, ""

    def is_sensitive_window(self) -> bool:
        if self._sensitive_override:
            return True
        app_name = str(self._last_app.get("name", "")).lower()
        bundle_id = str(self._last_app.get("bundle_id", "")).lower()
        win_title = self._last_window_title.lower()
        combined = f"{app_name} {bundle_id}"
        if any(m in combined for m in _SENSITIVE_APP_MARKERS) or any(m in win_title for m in _SENSITIVE_TITLE_MARKERS):
            return True
        is_settings = any(m in combined for m in _SETTINGS_APP_MARKERS)
        for el in self._last_elements:
            role = str(el.get("role", "")).lower().removeprefix("ax")
            txt = f"{el.get('label', '')} {el.get('title', '')} {el.get('dialog', '')}".lower()
            if el.get("secure") or role in _SECURE_ROLES:
                if is_settings or any(m in txt for m in ("password", "keychain", "touch id", "unlock")):
                    return True
            if role in ("sheet", "dialog", "alert") and any(m in txt for m in _SENSITIVE_TITLE_MARKERS):
                return True
        return False

    def observe(self) -> dict[str, Any]:
        raw = self._transport("snapshot", {"pinned_sha": AGENT_DESKTOP_PINNED_SHA})
        if not isinstance(raw, dict):
            return {"status": "error", "message": "invalid snapshot payload"}
        if raw.get("status") in ("unavailable", "denied", "error"):
            return {"status": str(raw["status"]), "message": str(raw.get("message", ""))}
        if raw.get("ok") is False:
            return {"status": str(raw.get("status", "error")), "message": str(raw.get("message", ""))}

        self._frame_seq = int(raw.get("frame_seq", self._frame_seq + 1))
        disp_in = raw.get("display") if isinstance(raw.get("display"), dict) else {}
        scale = float(disp_in.get("scale", 1.0) or 1.0)
        if scale <= 0:
            scale = 1.0
        points = _pair_int(disp_in.get("points"), [1440, 900])
        pixels = _pair_int(disp_in.get("pixels"), [int(round(points[0] * scale)), int(round(points[1] * scale))])
        display: dict[str, Any] = {"points": points, "pixels": pixels, "scale": scale, "index": int(disp_in.get("index", 0) or 0)}
        if isinstance(disp_in.get("origin"), (list, tuple)) and len(disp_in["origin"]) == 2:
            display["origin"] = [int(round(float(disp_in["origin"][0]))), int(round(float(disp_in["origin"][1])))]

        app_in = raw.get("app") if isinstance(raw.get("app"), dict) else {}
        win_title = str(raw.get("window_title") or app_in.get("window_title") or "")
        window_id = str(raw.get("window_id") or "")
        self._last_app = dict(app_in)
        self._last_window_title = win_title

        elements, ref_map, val_cache, bounds_cache = [], {}, {}, {}
        focused_ref = str((raw.get("focus") or {}).get("ref", ""))
        focused_n: int | None = (raw.get("focus") or {}).get("element") if type((raw.get("focus") or {}).get("element")) is int else None
        for idx, node in enumerate(raw.get("elements") or (), start=1):
            if not isinstance(node, dict):
                continue
            rect = _extract_rect(node)
            if rect is None:
                continue
            n = int(node["n"]) if type(node.get("n")) is int and node["n"] >= 1 else idx
            role = str(node.get("role") or "")
            subrole = str(node.get("subrole") or "")
            role_low, sub_low = role.lower().removeprefix("ax"), subrole.lower().removeprefix("ax")
            secure = bool(node.get("secure")) or role_low in _SECURE_ROLES or sub_low in _SECURE_ROLES
            ref = str(node.get("ref") or node.get("id") or "")
            if ref:
                ref_map[n] = ref
                if focused_ref and ref == focused_ref:
                    focused_n = n
            x, y, w, h = rect
            entry: dict[str, Any] = {
                "n": n, "role": role, "x": x, "y": y, "w": w, "h": h,
                "enabled": False if secure else node.get("enabled") is not False,
                "visible": node.get("visible") is not False,
                "secure": secure,
            }
            if subrole:
                entry["subrole"] = subrole
            if ref:
                entry["ref"] = ref
            for flag in ("overlay", "checked", "selected", "expanded", "hidden"):
                if type(node.get(flag)) is bool:
                    entry[flag] = node[flag]
            if node.get("layer"):
                entry["layer"] = str(node["layer"])
            if not secure:
                for key in _TEXT_KEYS:
                    if isinstance(node.get(key), str) and node[key]:
                        entry[key] = node[key]
                if "value" in entry:
                    val_cache[n] = entry["value"]
            bounds_cache[n] = [x, y, w, h]
            elements.append(entry)

        self._ref_map, self._value_cache, self._bounds_cache = ref_map, val_cache, bounds_cache
        self._last_elements = elements
        foc_in = raw.get("focus") if isinstance(raw.get("focus"), dict) else {}
        focus = {"frontmost": bool(foc_in.get("frontmost", app_in.get("frontmost", True))),
                 "window": str(foc_in.get("window") or window_id), "element": focused_n}
        self._last_focus = dict(focus)
        table = str(raw.get("table") or raw.get("snapshot_id") or f"ad-{self._frame_seq}")[:64]
        return {
            "schema": RAW_SCHEMA, "table": table, "frame_seq": self._frame_seq,
            "coordinate_space": "screen_points", "display": display,
            "app": {"frontmost": bool(app_in.get("frontmost", True)), **({"name": str(app_in["name"])} if app_in.get("name") else {})},
            "focus": focus, "window_id": window_id or focus["window"],
            "truncated": raw.get("truncated") is True,
            "inventory_complete": bool(raw.get("inventory_complete", True)),
            "elements": elements,
        }

    def crop_roi(self, region: tuple[int, int, int, int]) -> bytes | None:
        if self.is_interrupted()[0] or self.is_sensitive_window():
            return None
        resp = self._transport("crop_roi", {"region": list(region), "pinned_sha": AGENT_DESKTOP_PINNED_SHA})
        if not isinstance(resp, dict) or not resp.get("ok"):
            return None
        data = resp.get("png_bytes")
        if isinstance(data, (bytes, bytearray)):
            return bytes(data)
        b64 = resp.get("png_b64")
        return base64.b64decode(b64) if isinstance(b64, str) and b64 else None

    def act(self, step: ActionStep) -> ActionResult:
        t0 = time.perf_counter()
        stopped, reason = self.is_interrupted()
        if stopped:
            return ActionResult(False, reason, (time.perf_counter() - t0) * 1000.0)
        if step.action not in ("skip", "ask") and self.is_sensitive_window():
            return ActionResult(False, "SENSITIVE_WINDOW_BLOCKED", (time.perf_counter() - t0) * 1000.0)

        user_goal = str(step.args.get("user_goal", step.preconditions.get("user_goal", "")))
        verdict = evaluate_action(
            step.action, step.args, provenance=step.provenance, user_goal=user_goal,
            target_label=step.target_label, confirmed_token=bool(step.args.get("confirmed_token", False)),
        )
        if not verdict.allowed:
            code = "CONFIRM_REQUIRED" if verdict.requires_confirmation else verdict.code
            return ActionResult(False, code, (time.perf_counter() - t0) * 1000.0,
                                details={"provdom_code": verdict.code, "reason": verdict.reason})
        if step.action in ("skip", "ask", "point"):
            return ActionResult(True, "OK", (time.perf_counter() - t0) * 1000.0,
                                details={"action": step.action, "no_mutation": True})

        ref = self._ref_map.get(step.target, "")
        payload: dict[str, Any] = {"action": step.action, "target": step.target, "ref": ref,
                                   "args": dict(step.args), "window_id": step.target_window_id,
                                   "pinned_sha": AGENT_DESKTOP_PINNED_SHA}
        if step.action == "type":
            expected_text = str(step.args.get("text", ""))
            payload["echo_paced"] = True
            payload["submit"] = False
            payload["typing_contract"] = AGENT_DESKTOP_TYPING_SHA
        else:
            expected_text = ""

        resp = self._transport("act", payload)
        elapsed = (time.perf_counter() - t0) * 1000.0
        if not isinstance(resp, dict) or not resp.get("ok"):
            return ActionResult(False, str((resp or {}).get("code", "EXEC_FAIL")), elapsed,
                                details=dict((resp or {}).get("details", {})))

        details = dict(resp.get("details", {}))
        undo_state: dict[str, Any] | None = None
        if step.action == "type":
            typing = details.get("typing")
            if not isinstance(typing, dict) or not {"expected_text", "readback_text", "sent_count"} <= set(typing):
                return ActionResult(False, "TYPING_READBACK_MISSING", elapsed, details=details)
            sent_count = typing.get("sent_count")
            if type(sent_count) is not int or sent_count != 0:
                return ActionResult(False, "ACCIDENTAL_SUBMIT_BLOCKED", elapsed, details=details)
            if typing.get("expected_text") != expected_text or typing.get("readback_text") != expected_text:
                return ActionResult(False, "TYPING_READBACK_MISMATCH", elapsed, details=details)
            undo_state = {"id": step.target, "ref": ref, "value": self._value_cache.get(step.target, "")}
            self._value_cache[step.target] = expected_text
        elif step.action == "focus":
            undo_state = {"focus": dict(self._last_focus)}
        elif step.action in ("move_window", "resize") and step.target in self._bounds_cache:
            undo_state = {"id": step.target, "ref": ref, "bounds": list(self._bounds_cache[step.target])}
            if isinstance(step.args.get("bounds"), (list, tuple)) and len(step.args["bounds"]) == 4:
                self._bounds_cache[step.target] = [int(v) for v in step.args["bounds"]]
        return ActionResult(True, str(resp.get("code", "OK")), elapsed, undo_state, details)

    def restore_undo(self, token: UndoToken) -> bool:
        if self.is_interrupted()[0] or self.is_sensitive_window():
            return False
        state = token.before_state
        if token.kind == "draft_text":
            target_id = int(state.get("id", 0))
            val = str(state.get("value", ""))
            resp = self._transport("restore_undo", {"kind": "draft_text", "id": target_id,
                                                    "ref": state.get("ref") or self._ref_map.get(target_id, ""),
                                                    "value": val, "echo_paced": True, "submit": False})
            ok = isinstance(resp, dict) and bool(resp.get("ok"))
            typing = (resp or {}).get("details", {}).get("typing") if isinstance(resp, dict) else None
            if ok and isinstance(typing, dict) and (typing.get("readback_text") != val or typing.get("sent_count", 0) != 0):
                return False
            if ok and target_id:
                self._value_cache[target_id] = val
            return ok
        if token.kind == "window_geometry" and "bounds" in state:
            target_id = int(state.get("id", 0))
            bounds = list(state["bounds"])
            resp = self._transport("restore_undo", {"kind": "window_geometry", "id": target_id,
                                                    "ref": state.get("ref") or self._ref_map.get(target_id, ""),
                                                    "bounds": bounds})
            ok = isinstance(resp, dict) and bool(resp.get("ok"))
            if ok and target_id:
                self._bounds_cache[target_id] = bounds
            return ok
        if token.kind == "tab_focus" and "focus" in state:
            resp = self._transport("restore_undo", {"kind": "tab_focus", "focus": dict(state["focus"])})
            ok = isinstance(resp, dict) and bool(resp.get("ok"))
            if ok:
                self._last_focus = dict(state["focus"])
            return ok
        return False
