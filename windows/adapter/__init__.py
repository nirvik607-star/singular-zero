"""Stage 0 Windows 11 adapter package (oriel v0.1.3 + Win32 overlay + doctor_v2)."""
from __future__ import annotations

from .oriel_adapter import (
    ORIEL_LICENSE,
    ORIEL_PINNED_TAG_SHA,
    ORIEL_PINNED_VERSION,
    OrielAdapter,
    OrielTransport,
    StdioJsonRpcTransport,
    verify_oriel_binary,
)
from .overlay import (
    CLICK_THROUGH_EX_STYLE,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    OverlayRect,
    OverlayState,
    Win32Overlay,
    format_phase_pill,
)


def __getattr__(name: str):
    if name == "run_doctor":
        from .doctor_v2 import run_doctor
        return run_doctor
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "CLICK_THROUGH_EX_STYLE",
    "ORIEL_LICENSE",
    "ORIEL_PINNED_TAG_SHA",
    "ORIEL_PINNED_VERSION",
    "OrielAdapter",
    "OrielTransport",
    "OverlayRect",
    "OverlayState",
    "StdioJsonRpcTransport",
    "WS_EX_LAYERED",
    "WS_EX_NOACTIVATE",
    "WS_EX_TOOLWINDOW",
    "WS_EX_TOPMOST",
    "WS_EX_TRANSPARENT",
    "Win32Overlay",
    "format_phase_pill",
    "run_doctor",
    "verify_oriel_binary",
]
