"""Platform-neutral normalized scene and stale-proposal guard.

Adapters emit a small raw snapshot in screen coordinates. This module validates
it, strips hidden, unknown and secure content, and gives the result a content
binding. A proposal is valid only for the exact binding it was decided on. If a
fresh read after the model returns differs, the caller must re-read and ask
again or reject the action; it never executes a proposal against another scene.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from typing import Any, Callable

RAW_SCHEMA = "zero.ax.raw.v1"
SCENE_SCHEMA = "zero.scene.v1"
MAX_ELEMENTS = 150
MAX_TEXT = 200

ROLE_MAP = {
    "AXWindow": "window",
    "AXSheet": "sheet",
    "AXDialog": "dialog",
    "AXButton": "button",
    "AXCheckBox": "checkbox",
    "AXRadioButton": "radiobutton",
    "AXMenuItem": "menuitem",
    "AXMenuButton": "menubutton",
    "AXPopUpButton": "popupbutton",
    "AXLink": "link",
    "AXDisclosureTriangle": "disclosuretriangle",
    "AXTab": "tab",
    "AXTextField": "textfield",
    "AXSecureTextField": "textfield",
    "AXTextArea": "textarea",
    "AXSearchField": "searchfield",
    "AXComboBox": "combobox",
    "AXCell": "cell",
    "AXRow": "row",
    "AXSlider": "slider",
    "AXIncrementor": "incrementor",
    "AXColorWell": "colorwell",
    # Read-only display roles can be pointed at for teaching, never activated.
    "AXImage": "image",
    "AXStaticText": "statictext",
    "AXScrollArea": "scrollarea",
    "AXTable": "table",
    "AXOutline": "outline",
    "AXList": "list",
}
ACTIVATE_ROLES = frozenset({"button", "checkbox", "radiobutton", "menuitem", "menubutton",
                            "popupbutton", "link", "disclosuretriangle", "tab", "slider"})
# Window traffic lights are chrome, not content targets, even when unnamed.
CHROME_SUBROLES = frozenset({"AXCloseButton", "AXMinimizeButton", "AXZoomButton", "AXFullScreenButton"})


class SceneError(ValueError):
    """A scene or proposal is malformed, unavailable or not actionable."""


class SceneUnavailable(SceneError):
    """The adapter has no scene, for example because permission is missing."""

    def __init__(self, status: str, message: str = ""):
        super().__init__(f"{status}: {message}" if message else status)
        self.status = status
        self.message = message


class StaleScene(SceneError):
    """The proposal was decided on evidence that is no longer current."""


@dataclass(frozen=True)
class Scene:
    table: str
    frame_seq: int
    coordinate_space: str
    display: dict[str, Any]
    app: dict[str, Any]
    focus: dict[str, Any]
    elements: tuple[dict[str, Any], ...]
    truncated: bool = False

    def _payload(self) -> dict[str, Any]:
        return {
            "schema": SCENE_SCHEMA,
            "table": self.table,
            "frame_seq": self.frame_seq,
            "coordinate_space": self.coordinate_space,
            "display": self.display,
            "app": self.app,
            "focus": self.focus,
            "elements": list(self.elements),
            "truncated": self.truncated,
        }

    @property
    def binding(self) -> str:
        canonical = json.dumps(self._payload(), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        out = self._payload()
        out["revision"] = self.binding
        return out

    def get(self, n: int) -> dict[str, Any] | None:
        for el in self.elements:
            if el["n"] == n:
                return el
        return None


@dataclass(frozen=True)
class Proposal:
    binding: str
    action: str
    target: int


@dataclass(frozen=True)
class DecisionResult:
    status: str          # acted, stale or rejected
    acted: bool
    rereads: int
    before: Scene
    after: Scene
    proposal: Proposal
    reason: str = ""


def _text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:MAX_TEXT]


def _number(value: Any) -> float | None:
    if type(value) in (int, float) and math.isfinite(value):
        return float(value)
    return None


def _frame(value: Any) -> list[int] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    nums = [_number(v) for v in value]
    if any(v is None for v in nums):
        return None
    x, y, w, h = nums
    if w <= 0 or h <= 0:
        return None
    return [int(round(x)), int(round(y)), int(round(w)), int(round(h))]


def _display(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise SceneError("missing display")
    points, pixels = raw.get("points"), raw.get("pixels")
    if (not isinstance(points, (list, tuple)) or len(points) != 2
            or not all(type(v) is int and v > 0 for v in points)):
        raise SceneError("invalid display points")
    if (not isinstance(pixels, (list, tuple)) or len(pixels) != 2
            or not all(type(v) is int and v > 0 for v in pixels)):
        raise SceneError("invalid display pixels")
    scale = _number(raw.get("scale"))
    if scale is None or scale <= 0:
        raise SceneError("invalid display scale")
    index = raw.get("index", 0)
    if type(index) is not int or index < 0:
        raise SceneError("invalid display index")
    return {"points": list(points), "pixels": list(pixels), "scale": scale, "index": index}


def normalize_scene(raw: dict[str, Any]) -> Scene:
    """Validate a raw adapter snapshot and drop content that has no authority."""
    if not isinstance(raw, dict) or raw.get("schema") != RAW_SCHEMA:
        raise SceneError("unknown raw scene schema")
    status = raw.get("status", "ok")
    if status != "ok":
        message = _text(raw.get("message"))
        raise SceneUnavailable(str(status), message)
    table = raw.get("table", "mac-ax")
    if not isinstance(table, str) or not (0 < len(table) <= 64) or not table.isprintable():
        raise SceneError("invalid table id")
    frame_seq = raw.get("frame_seq", 0)
    if type(frame_seq) is not int or frame_seq < 0:
        raise SceneError("invalid frame sequence")
    display = _display(raw.get("display"))
    app_raw = raw.get("app")
    if not isinstance(app_raw, dict) or type(app_raw.get("frontmost")) is not bool:
        raise SceneError("invalid application state")
    windows_raw = raw.get("windows")
    if not isinstance(windows_raw, list):
        raise SceneError("missing windows")
    focus_raw = raw.get("focus") if isinstance(raw.get("focus"), dict) else {}
    windows: list[dict[str, Any]] = []
    for win in windows_raw:
        if not isinstance(win, dict):
            raise SceneError("invalid window")
        layer = win.get("layer", "normal")
        if layer not in ("normal", "overlay"):
            raise SceneError("invalid window layer")
        windows.append({**win, "layer": layer})
    overlay = any(w["layer"] == "overlay" and not w.get("hidden", False) for w in windows)

    elements: list[dict[str, Any]] = []
    refs: dict[str, int] = {}
    truncated = False
    for win in windows:
        if len(elements) >= MAX_ELEMENTS:
            truncated = True
            break
        if win.get("hidden") is True:
            continue
        role_raw = win.get("role", "AXWindow")
        if role_raw not in ("AXWindow", "AXSheet", "AXDialog"):
            continue
        box = _frame(win.get("frame"))
        if box is None:
            raise SceneError("window has no frame")
        n = len(elements) + 1
        elements.append({
            "n": n, "role": ROLE_MAP[role_raw],
            "label": _text(win.get("title")) or _text(win.get("description")) or "Window",
            "x": box[0], "y": box[1], "w": box[2], "h": box[3],
            "enabled": True, "secure": False,
        })
        wref = win.get("ref")
        if isinstance(wref, str):
            refs[wref] = n
        # A visible overlay owns the controls; controls behind it lose authority.
        if overlay and win["layer"] != "overlay":
            continue
        controls = win.get("elements", [])
        if not isinstance(controls, list):
            raise SceneError("invalid element list")
        for item in controls:
            if len(elements) >= MAX_ELEMENTS:
                truncated = True
                break
            if not isinstance(item, dict) or item.get("hidden") is True:
                continue
            raw_role = item.get("role")
            if raw_role not in ROLE_MAP or raw_role in ("AXWindow", "AXSheet", "AXDialog"):
                continue  # unknown and nested container roles get no target id
            if item.get("subrole") in CHROME_SUBROLES:
                continue  # close/minimize/zoom/enter-full-screen window chrome
            box = _frame(item.get("frame"))
            if box is None:
                continue
            role = ROLE_MAP[raw_role]
            secure = bool(item.get("secure") is True or raw_role == "AXSecureTextField"
                          or item.get("subrole") in ("AXSecureTextField", "AXSecureTextFieldRole"))
            n = len(elements) + 1
            label = _text(item.get("title")) or _text(item.get("description"))
            value = "" if secure else _text(item.get("value"))
            if not label and raw_role in ("AXStaticText", "AXImage"):
                label = value  # a text run or icon exposes its text through AXValue
            el: dict[str, Any] = {
                "n": n, "role": role, "label": label or "",
                "x": box[0], "y": box[1], "w": box[2], "h": box[3],
                "enabled": item.get("enabled") is not False,
                "secure": secure,
            }
            if value and value != label:
                el["value"] = value
            elements.append(el)
            eref = item.get("ref")
            if isinstance(eref, str):
                refs[eref] = n
            if truncated:
                break
        if truncated:
            break

    def _focused(kind: str) -> int | None:
        ref = focus_raw.get(kind)
        return refs.get(ref) if isinstance(ref, str) else None

    focus = {
        "frontmost": app_raw["frontmost"],
        "window": _focused("window"),
        "element": _focused("element"),
    }
    return Scene(table, frame_seq, "screen_points", display, {"frontmost": app_raw["frontmost"]},
                 focus, tuple(elements), truncated)


def check_proposal(scene: Scene, proposal: Proposal) -> dict[str, Any] | None:
    """Return the target element for an actionable proposal, else raise."""
    if not isinstance(proposal, Proposal):
        raise SceneError("not a proposal")
    if proposal.binding != scene.binding:
        raise StaleScene("proposal binding differs from the current scene")
    if proposal.action in ("ask", "skip") and proposal.target == 0:
        return None
    if type(proposal.target) is not int or proposal.target < 1:
        raise SceneError("invalid target")
    el = scene.get(proposal.target)
    if el is None or not el["enabled"] or el["secure"]:
        raise SceneError("target is missing, disabled or secure")
    if proposal.action == "focus" and el["role"] == "window":
        return el
    if proposal.action == "activate" and el["role"] in ACTIVATE_ROLES:
        return el
    if proposal.action == "point":
        return el
    raise SceneError("action does not fit the target role")


def decide_and_act(observe: Callable[[], Scene], propose: Callable[[Scene], Proposal],
                   act: Callable[[Proposal], Any], *, max_rereads: int = 1) -> DecisionResult:
    """Ask a model about a scene, then act only if a fresh read still matches.

    A change during the model call makes the proposal stale. With rereads left
    the scene is read again and the model is asked again on the new evidence.
    Otherwise the result is ``stale`` and ``act`` is never called.
    """
    if type(max_rereads) is not int or max_rereads < 0:
        raise ValueError("max_rereads must be a non-negative integer")
    rereads = 0
    while True:
        before = observe()
        proposal = propose(before)
        current = observe()
        if current.binding != before.binding:
            if rereads < max_rereads:
                rereads += 1
                continue
            return DecisionResult("stale", False, rereads, before, current, proposal,
                                  "screen changed while the model was deciding")
        try:
            check_proposal(current, proposal)
        except StaleScene as exc:
            if rereads < max_rereads:
                rereads += 1
                continue
            return DecisionResult("stale", False, rereads, before, current, proposal, str(exc))
        except SceneError as exc:
            return DecisionResult("rejected", False, rereads, before, current, proposal, str(exc))
        act(proposal)
        return DecisionResult("acted", True, rereads, before, current, proposal)


if __name__ == "__main__":
    try:
        raw_scene = json.loads(sys.stdin.buffer.read(65536))
        print(json.dumps(normalize_scene(raw_scene).to_dict(), sort_keys=True))
    except SceneUnavailable as exc:
        print(json.dumps({"status": exc.status, "message": exc.message}, sort_keys=True))
        raise SystemExit(4)
    except (ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "invalid", "message": str(exc)[:200]}, sort_keys=True))
        raise SystemExit(2)
