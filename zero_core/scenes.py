"""Cross-OS normalized Scene contract. No actuator or execution authority."""
from __future__ import annotations

import hashlib
import json
import sys
import unicodedata
from dataclasses import dataclass
from typing import Any

from .proposals import Observation

RAW_SCHEMAS = frozenset({"zero.ax.raw.v1", "zero.uia.raw.v1", "zero.ad.raw.v1"})
SCENE_SCHEMA = "zero.scene.v2"
MAX_ELEMENTS, MAX_TEXT = 150, 200
_SPACES = frozenset({"screen_points", "physical_pixels"})
_CHROME_ROLES = frozenset({"closebutton", "zoombutton", "minimizebutton", "fullscreenbutton"})
_SECURE_ROLES = frozenset({"password", "securetextfield", "passwordfield"})
_OVERLAY_LAYERS = frozenset({"overlay", "modal", "dialog", "sheet", "popover", "menu"})
_WINDOW_ROLES = frozenset({"window", "dialog", "sheet", "alert", "popover", "menu", "overlay", "pane"})
ACTIVATE_ROLES = frozenset({
    "button", "checkbox", "radiobutton", "menuitem", "menubutton", "popupbutton", "link",
    "hyperlink", "disclosuretriangle", "tab", "textfield", "textarea", "searchfield",
    "combobox", "edit", "cell", "row", "slider", "incrementor", "colorwell", "listitem",
    "treeitem", "togglebutton", "switch",
})
DISPLAY_ROLES = frozenset({
    "image", "statictext", "scrollarea", "table", "outline", "list",
    "heading", "text", "label", "group", "region", "canvas", "document", "webview",
})
_TEXT_KEYS = ("label", "title", "placeholder", "value", "help", "ancestor", "dialog")


class SceneError(ValueError):
    pass


class SceneUnavailable(SceneError):
    def __init__(self, status: str, message: str = "") -> None:
        self.status, self.message = status, message
        super().__init__(f"{status}: {message}" if message else status)


def norm_role(role: str) -> str:
    r = role.strip()
    return (r[2:] if r.startswith("AX") else r).lower()


def _clean(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    chars = (ch if ch.isprintable() else ("" if unicodedata.category(ch) == "Cf" else " ") for ch in value)
    return " ".join("".join(chars).split())[:MAX_TEXT]


def _pair(value: Any, name: str, *, pos: bool = True) -> list[int]:
    if not (isinstance(value, list) and len(value) == 2 and all(type(v) is int and (v > 0 if pos else True) for v in value)):
        raise SceneError(f"invalid display.{name}")
    return [value[0], value[1]]


def _rect_ok(e: dict[str, Any]) -> tuple[int, int, int, int] | None:
    cs = [e.get(k) for k in ("x", "y", "w", "h")]
    return (cs[0], cs[1], cs[2], cs[3]) if all(type(v) is int for v in cs) and cs[2] > 0 and cs[3] > 0 else None


@dataclass(frozen=True)
class Scene:
    table: str
    frame_seq: int
    coordinate_space: str
    display: dict[str, Any]
    app: dict[str, Any]
    focus: dict[str, Any]
    elements: tuple[dict[str, Any], ...]
    window_id: str = ""
    truncated: bool = False
    inventory_complete: bool = True
    provenance: str = "untrusted_screen"

    @property
    def content_hash(self) -> str:
        """Canonical SHA-256 digest. DIAGNOSTIC ONLY; never grants authority."""
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()

    def binding(self) -> str:
        return self.content_hash

    def get(self, n: int) -> dict[str, Any] | None:
        return next((el for el in self.elements if el["n"] == n), None)

    def is_sparse(self) -> bool:
        if not self.inventory_complete:
            return True
        return sum(1 for el in self.elements if el.get("enabled", True) and not el.get("secure", False)
                   and (r := norm_role(el["role"])) in ACTIVATE_ROLES and r not in _WINDOW_ROLES) < 2

    def to_observation(self, goal: str, prior: str = "") -> Observation:
        pw, ph = self.display["points"]
        scale = float(self.display.get("scale", 1.0) or 1.0)
        div = scale if self.coordinate_space == "physical_pixels" and scale > 0 else 1.0
        ox, oy = self.display.get("origin", [0, 0])
        els: list[dict[str, Any]] = []
        for el in self.elements:
            x, y = int(round((el["x"] - ox) / div)), int(round((el["y"] - oy) / div))
            w, h = max(1, int(round(el["w"] / div))), max(1, int(round(el["h"] / div)))
            sec = bool(el.get("secure", False))
            item: dict[str, Any] = {"n": el["n"], "role": el["role"], "x": x, "y": y, "w": w, "h": h,
                                    "enabled": False if sec else bool(el.get("enabled", True)), "secure": sec}
            if not sec:
                item.update({k: el[k] for k in _TEXT_KEYS if el.get(k)})
                if el.get("layer") in ("menu", "popover", "sheet", "dialog"):
                    item["layer"] = el["layer"]
            els.append(item)
        return Observation(goal=goal, prior=prior, frame={
            "table": self.table, "frame_seq": self.frame_seq, "frame": [pw, ph], "truncated": self.truncated, "elements": els})

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCENE_SCHEMA, "table": self.table, "frame_seq": self.frame_seq,
                "coordinate_space": self.coordinate_space, "display": dict(self.display),
                "app": dict(self.app), "focus": dict(self.focus), "window_id": self.window_id,
                "truncated": self.truncated, "inventory_complete": self.inventory_complete,
                "provenance": self.provenance, "elements": [dict(el) for el in self.elements]}


def normalize_scene(raw: dict[str, Any]) -> Scene:
    if not isinstance(raw, dict):
        raise SceneError("raw scene must be a dict")
    if raw.get("status") in ("unavailable", "denied", "error"):
        raise SceneUnavailable(str(raw["status"]), _clean(raw.get("message", "")))
    if raw.get("schema") not in RAW_SCHEMAS:
        raise SceneError(f"unsupported schema: {raw.get('schema')!r}")
    if raw["schema"] == "zero.ax.raw.v1" and "windows" in raw:
        from macos.scenes import normalize_scene as normalize_ax, SceneError as AXError
        try:
            ax = normalize_ax(raw)
        except AXError as exc:
            raise SceneError("invalid native AX observation") from exc
        raw = {**ax.to_dict(), "schema": raw["schema"], "inventory_complete": not ax.truncated,
               "window_id": str(ax.focus["window"] or "")}
    table, seq, space = raw.get("table"), raw.get("frame_seq"), raw.get("coordinate_space", "screen_points")
    if not (isinstance(table, str) and 0 < len(table) <= 64 and table.isprintable()):
        raise SceneError("invalid table id")
    if type(seq) is not int or seq < 0 or space not in _SPACES:
        raise SceneError("invalid frame_seq or coordinate_space")
    disp = raw.get("display") or {}
    if not isinstance(disp, dict):
        raise SceneError("invalid display")
    scale, index = disp.get("scale", 1.0), disp.get("index", 0)
    if not isinstance(scale, (int, float)) or isinstance(scale, bool) or scale <= 0 or type(index) is not int or index < 0:
        raise SceneError("invalid display scale/index")
    display: dict[str, Any] = {"points": _pair(disp.get("points"), "points"), "pixels": _pair(disp.get("pixels"), "pixels"),
                               "scale": float(scale), "index": index}
    if "origin" in disp:
        display["origin"] = _pair(disp["origin"], "origin", pos=False)
    app_r, foc_r = raw.get("app") or {}, raw.get("focus") or {}
    app = {"frontmost": bool(app_r.get("frontmost", True)), **({"name": _clean(app_r["name"])} if app_r.get("name") else {})}
    focus = {"frontmost": bool(foc_r.get("frontmost", app["frontmost"])), "window": _clean(foc_r.get("window", "")),
             "element": foc_r.get("element") if type(foc_r.get("element")) is int else None}
    raw_els = raw.get("elements")
    if not isinstance(raw_els, list):
        raise SceneError("elements must be a list")

    overlays = [r for e in raw_els if isinstance(e, dict) and e.get("visible") is not False and e.get("hidden") is not True
                and (e.get("overlay") is True or norm_role(str(e.get("role") or "")) == "overlay") and (r := _rect_ok(e))]
    normed, seen, truncated = [], set(), raw.get("truncated") is True
    win_id = _clean(raw.get("window_id", "")) or focus["window"]
    for e in raw_els:
        if not isinstance(e, dict) or e.get("visible") is False or e.get("hidden") is True:
            continue
        n, rect = e.get("n"), _rect_ok(e)
        role, sub = norm_role(_clean(e.get("role"))), norm_role(_clean(e.get("subrole", "")))
        if type(n) is not int or n < 1 or n in seen or not role or role == "unknown" or rect is None:
            continue
        if role in _CHROME_ROLES or sub in _CHROME_ROLES:
            continue
        x, y, w, h = rect
        layer = _clean(e.get("layer", "")).lower()
        is_ovl = e.get("overlay") is True or role == "overlay" or layer in _OVERLAY_LAYERS
        if not is_ovl and any(rx <= x + w // 2 < rx + rw and ry <= y + h // 2 < ry + rh for rx, ry, rw, rh in overlays):
            continue
        sec = e.get("secure") is True or role in _SECURE_ROLES or sub in _SECURE_ROLES
        if not (sec or role in ACTIVATE_ROLES or role in DISPLAY_ROLES or role in _WINDOW_ROLES):
            continue
        enabled = e.get("enabled") is not False and not sec
        item: dict[str, Any] = {"n": n, "role": role, "x": x, "y": y, "w": w, "h": h, "enabled": enabled, "secure": sec,
                                "actionable": not sec and role in ACTIVATE_ROLES and enabled,
                                "pointable_only": not sec and role in DISPLAY_ROLES and role not in ACTIVATE_ROLES}
        if not sec and type(e.get("scroll_percent")) is int and 0 <= e["scroll_percent"] <= 100:
            item["scroll_percent"] = e["scroll_percent"]
        if e.get("ref"):
            item["ref"] = _clean(e["ref"])
        if layer in _OVERLAY_LAYERS:
            item["layer"] = layer
        if e.get("overlay") is True:
            item["overlay"] = True
        for flag in ("checked", "selected", "expanded"):
            if type(e.get(flag)) is bool:
                item[flag] = e[flag]
        if not sec:
            item.update({k: v for k in _TEXT_KEYS if (v := _clean(e.get(k)))})
        if not win_id and role in _WINDOW_ROLES:
            win_id = item.get("ref") or _clean(e.get("window_id", "")) or f"win:{n}"
        seen.add(n)
        normed.append(item)
        if len(normed) >= MAX_ELEMENTS:
            truncated = truncated or len(raw_els) > len(normed)
            break
    return Scene(table=table, frame_seq=seq, coordinate_space=space, display=display, app=app, focus=focus,
                 elements=tuple(normed), window_id=win_id, truncated=truncated,
                 inventory_complete=bool(raw.get("inventory_complete", True)), provenance="untrusted_screen")


if __name__ == "__main__":
    print(json.dumps(normalize_scene(json.load(sys.stdin)).to_dict(), sort_keys=True))
