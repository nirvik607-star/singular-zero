"""Pure-math teaching geometry with multi-monitor clamping. No UI toolkit."""
from __future__ import annotations

from dataclasses import dataclass

from .scenes import Scene, SceneError


@dataclass(frozen=True)
class Bubble:
    x: int
    y: int
    w: int
    h: int
    side: str
    text: str


@dataclass(frozen=True)
class Guidance:
    target_n: int
    outline: tuple[int, int, int, int]
    bubble: Bubble
    display_origin: tuple[int, int]
    text: str


def _clamp(val: int, low: int, high: int) -> int:
    return max(low, min(high, val))


def guidance_for(
    scene: Scene, target_n: int, text: str,
    *, bubble_w: int = 240, bubble_h: int = 72, gap: int = 12, pad: int = 4,
) -> Guidance:
    el = scene.get(target_n)
    if el is None:
        raise SceneError(f"target {target_n} not found")
    if el.get("secure") is True:
        raise SceneError("cannot guide secure target")
    if el.get("enabled") is False:
        raise SceneError("cannot guide disabled target")

    ox, oy = (int(v) for v in scene.display.get("origin", [0, 0]))
    dw, dh = (int(v) for v in (scene.display["pixels"] if scene.coordinate_space == "physical_pixels" else scene.display["points"]))
    mx, my = ox + dw, oy + dh
    ox1, oy1 = _clamp(el["x"] - pad, ox, mx - 1), _clamp(el["y"] - pad, oy, my - 1)
    ox2, oy2 = _clamp(el["x"] + el["w"] + pad, ox1 + 1, mx), _clamp(el["y"] + el["h"] + pad, oy1 + 1, my)
    outline = (ox1, oy1, ox2 - ox1, oy2 - oy1)
    bw, bh = min(max(1, bubble_w), dw), min(max(1, bubble_h), dh)
    cy, cx = oy1 + (oy2 - oy1 - bh) // 2, ox1 + (ox2 - ox1 - bw) // 2

    cands = (("right", ox2 + gap, cy), ("left", ox1 - gap - bw, cy), ("below", cx, oy2 + gap), ("above", cx, oy1 - gap - bh))
    for side, bx, by in cands:
        if ox <= bx and bx + bw <= mx and oy <= by and by + bh <= my:
            return Guidance(target_n, outline, Bubble(bx, by, bw, bh, side, text), (ox, oy), text)
    side, rx, ry = cands[0]
    return Guidance(target_n, outline, Bubble(_clamp(rx, ox, mx - bw), _clamp(ry, oy, my - bh), bw, bh, side, text), (ox, oy), text)
