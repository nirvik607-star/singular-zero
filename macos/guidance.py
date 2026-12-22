"""Read-only teaching geometry: outline a target and place a short bubble.

Coordinates are screen points from the normalized Scene. Nothing here draws,
captures or injects input. The caller can render these rectangles over a
disposable preview, or use them as text hints for the owner.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .scenes import Scene, SceneError

MARGIN = 8
GAP = 8
OUTLINE_PAD = 3
MAX_BUBBLE_TEXT = 48


@dataclass(frozen=True)
class Bubble:
    x: int
    y: int
    w: int
    h: int
    text: str
    side: str  # above, below, left, right or inside


@dataclass(frozen=True)
class Guidance:
    target_n: int
    role: str
    label: str
    target: tuple[int, int, int, int]
    outline: tuple[int, int, int, int]
    anchor: tuple[int, int]
    bubble: Bubble
    display_points: tuple[int, int]
    display_index: int = 0
    coordinate_space: str = "screen_points"

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_n": self.target_n, "role": self.role, "label": self.label,
            "target": list(self.target), "outline": list(self.outline),
            "anchor": list(self.anchor),
            "bubble": {"x": self.bubble.x, "y": self.bubble.y, "w": self.bubble.w,
                       "h": self.bubble.h, "text": self.bubble.text, "side": self.bubble.side},
            "display_points": list(self.display_points), "display_index": self.display_index,
            "coordinate_space": self.coordinate_space,
        }


def _clip_text(text: str) -> str:
    clean = " ".join("".join(ch if ch.isprintable() else " " for ch in str(text)).split())
    if not clean:
        return "Here"
    if len(clean) <= MAX_BUBBLE_TEXT:
        return clean
    return clean[:MAX_BUBBLE_TEXT - 1].rstrip() + "…"


def _bubble_size(text: str) -> tuple[int, int]:
    # Rough single-line box: enough for a short teaching phrase, capped so it
    # cannot swallow a small display. A renderer may wrap inside this width.
    width = max(96, min(320, 20 + len(text) * 8))
    height = 36 if len(text) <= 36 else 52
    return width, height


def _inside(x: int, y: int, w: int, h: int, display_w: int, display_h: int) -> bool:
    return x >= MARGIN and y >= MARGIN and x + w <= display_w - MARGIN and y + h <= display_h - MARGIN


def _clamp(value: int, low: int, high: int) -> int:
    if high < low:
        return low
    return max(low, min(high, value))


def guidance_for(scene: Scene, target_n: int, text: str) -> Guidance:
    """Place a short bubble near an enabled, non-secure target in screen points.

    Preference is above, below, right, then left, choosing the first placement
    fully inside the display margin. If the target is too large for every side,
    the bubble is clamped inside the display with side ``inside``. The outline
    expands by three points and is clamped to the display.
    """
    if not isinstance(scene, Scene):
        raise SceneError("guidance needs a normalized scene")
    el = scene.get(target_n)
    if el is None or not el["enabled"] or el["secure"]:
        raise SceneError("guidance target is missing, disabled or secure")
    display_w, display_h = int(scene.display["points"][0]), int(scene.display["points"][1])
    if display_w <= 2 * MARGIN or display_h <= 2 * MARGIN:
        raise SceneError("display is too small for guidance")
    tx, ty, tw, th = el["x"], el["y"], el["w"], el["h"]
    sx, sy = scene.display.get("origin", (0, 0))
    tx, ty = tx - sx, ty - sy
    target = (tx, ty, tw, th)
    ox = _clamp(tx - OUTLINE_PAD, 0, display_w - 1)
    oy = _clamp(ty - OUTLINE_PAD, 0, display_h - 1)
    ow = min(display_w - ox, tw + 2 * OUTLINE_PAD)
    oh = min(display_h - oy, th + 2 * OUTLINE_PAD)
    text = _clip_text(text)
    bw, bh = _bubble_size(text)
    bw = min(bw, display_w - 2 * MARGIN)
    bh = min(bh, display_h - 2 * MARGIN)
    cx = tx + tw // 2
    cy = ty + th // 2
    candidates = [
        ("above", _clamp(cx - bw // 2, MARGIN, display_w - bw - MARGIN), ty - bh - GAP),
        ("below", _clamp(cx - bw // 2, MARGIN, display_w - bw - MARGIN), ty + th + GAP),
        ("right", tx + tw + GAP, _clamp(cy - bh // 2, MARGIN, display_h - bh - MARGIN)),
        ("left", tx - bw - GAP, _clamp(cy - bh // 2, MARGIN, display_h - bh - MARGIN)),
    ]
    for side, bx, by in candidates:
        if _inside(bx, by, bw, bh, display_w, display_h):
            bubble = Bubble(bx, by, bw, bh, text, side)
            break
    else:
        bx = _clamp(cx - bw // 2, MARGIN, display_w - bw - MARGIN)
        by = _clamp(ty - bh - GAP, MARGIN, display_h - bh - MARGIN)
        bubble = Bubble(bx, by, bw, bh, text, "inside")
    return Guidance(target_n=el["n"], role=el["role"], label=el["label"], target=target,
                     outline=(ox, oy, ow, oh), anchor=(int(math.floor(cx)), int(math.floor(cy))),
                     bubble=bubble, display_points=(display_w, display_h), display_index=scene.display["index"])
