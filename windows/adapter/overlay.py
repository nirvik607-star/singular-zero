"""Win32 borderless click-through teaching overlay state manager and status pill formatter."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from zero_core.guidance import Guidance

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

CLICK_THROUGH_EX_STYLE = (
    WS_EX_TOPMOST
    | WS_EX_TRANSPARENT
    | WS_EX_TOOLWINDOW
    | WS_EX_LAYERED
    | WS_EX_NOACTIVATE
)


@dataclass(frozen=True)
class OverlayRect:
    x: int
    y: int
    w: int
    h: int


@dataclass(frozen=True)
class OverlayState:
    visible: bool
    revision: int
    window_id: str
    outline: OverlayRect | None
    anchor: tuple[int, int] | None
    bubble: OverlayRect | None
    text: str
    side: str
    ex_style: int = CLICK_THROUGH_EX_STYLE
    withdraw_reason: str = ""


def _scale_rect(rect: tuple[int, int, int, int], factor: float) -> OverlayRect:
    x, y, w, h = rect
    return OverlayRect(
        x=int(round(x * factor)),
        y=int(round(y * factor)),
        w=max(1, int(round(w * factor))),
        h=max(1, int(round(h * factor))),
    )


def format_phase_pill(
    phase: str,
    *,
    elapsed_ms: float | None = None,
    tokens: int | None = None,
    cost_usd: float | None = None,
    rung: str = "",
) -> str:
    """Honest <16 ms status pill formatter (never renders fake progress bars)."""
    head = (phase or "").strip()
    if rung:
        head = f"{head} [{rung.strip()}]" if head else f"[{rung.strip()}]"
    parts: list[str] = [head] if head else []
    if elapsed_ms is not None:
        if elapsed_ms >= 100.0:
            parts.append(f"{elapsed_ms / 1000.0:.1f}s")
        else:
            parts.append(f"{max(0.0, elapsed_ms):.0f}ms")
    if tokens is not None:
        parts.append(f"{max(0, int(tokens))} tok")
    if cost_usd is not None:
        if cost_usd == 0.0:
            parts.append("$0.00")
        elif abs(cost_usd) < 1.0:
            parts.append(f"${cost_usd:.3f}")
        else:
            parts.append(f"${cost_usd:.2f}")
    return " · ".join(parts)


class Win32Overlay:
    """Cross-platform state manager for a Win32 click-through teaching overlay."""

    def __init__(self, *, ex_style: int = CLICK_THROUGH_EX_STYLE) -> None:
        self._ex_style = int(ex_style)
        self._state = OverlayState(
            visible=False,
            revision=0,
            window_id="",
            outline=None,
            anchor=None,
            bubble=None,
            text="",
            side="",
            ex_style=self._ex_style,
        )
        self._target_bounds: tuple[int, int, int, int] | None = None

    @property
    def ex_style(self) -> int:
        return self._ex_style

    @property
    def state(self) -> OverlayState:
        return self._state

    def show(
        self,
        guidance: Guidance,
        *,
        display: dict[str, Any],
        revision: int,
        window_id: str = "",
        coordinate_space: str = "screen_points",
    ) -> OverlayState:
        raw_scale = float(display.get("scale", 1.0) or 1.0)
        factor = 1.0 if coordinate_space == "physical_pixels" else max(0.25, raw_scale)
        outline = _scale_rect(guidance.outline, factor)
        bubble_raw = (guidance.bubble.x, guidance.bubble.y, guidance.bubble.w, guidance.bubble.h)
        bubble = _scale_rect(bubble_raw, factor)
        anchor = (outline.x + outline.w // 2, outline.y + outline.h // 2)
        self._target_bounds = guidance.outline
        self._state = OverlayState(
            visible=True,
            revision=int(revision),
            window_id=str(window_id),
            outline=outline,
            anchor=anchor,
            bubble=bubble,
            text=guidance.text,
            side=guidance.bubble.side,
            ex_style=self._ex_style,
            withdraw_reason="",
        )
        return self._state

    def withdraw(self, reason: str = "manual") -> None:
        self._target_bounds = None
        self._state = OverlayState(
            visible=False,
            revision=self._state.revision,
            window_id=self._state.window_id,
            outline=None,
            anchor=None,
            bubble=None,
            text="",
            side="",
            ex_style=self._ex_style,
            withdraw_reason=reason,
        )

    def withdraw_on_revision(self, new_rev: int) -> bool:
        if self._state.visible and int(new_rev) != self._state.revision:
            self.withdraw("revision_changed")
            return True
        return False

    def withdraw_on_window_drift(
        self,
        current_window_id: str,
        current_bounds: tuple[int, int, int, int] | None = None,
        *,
        tolerance_px: int = 0,
    ) -> bool:
        if not self._state.visible:
            return False
        if self._state.window_id and str(current_window_id) != self._state.window_id:
            self.withdraw("window_changed")
            return True
        if current_bounds is not None and self._target_bounds is not None:
            if any(abs(a - b) > tolerance_px for a, b in zip(current_bounds, self._target_bounds)):
                self.withdraw("bounds_drifted")
                return True
        return False
