"""Cross-OS PlatformAdapter contract and deterministic offline MockDesktopAdapter."""
from __future__ import annotations

from abc import ABC, abstractmethod
import copy
from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Any

from .undo import UndoToken

_SENSITIVE_MARKERS = ("incognito", "inprivate", "private browsing", "password", "1password", "bitwarden", "uac")


class RiskTier(str, Enum):
    READ_ONLY = "read_only"
    REVERSIBLE_LOCAL = "reversible_local"
    IRREVERSIBLE_EXTERNAL = "irreversible_external"


@dataclass(frozen=True)
class ActionStep:
    action: str; target: int = 0
    args: dict[str, Any] = field(default_factory=dict)
    preconditions: dict[str, Any] = field(default_factory=dict)
    expected_postcondition: dict[str, Any] = field(default_factory=dict)
    risk_tier: str = RiskTier.REVERSIBLE_LOCAL.value
    target_window_id: str = ""; target_label: str = ""; provenance: str = "user_final"

@dataclass(frozen=True)
class ActionResult:
    ok: bool; code: str; elapsed_ms: float = 0.0
    undo_state: dict[str, Any] | None = None
    details: dict[str, Any] = field(default_factory=dict)

@dataclass(frozen=True)
class ConfirmationRequest:
    request_id: str; action_summary: str; target_label: str
    timeout_s: float = 45.0; default_focus: str = "cancel"; single_use_token: str = ""

class PlatformAdapter(ABC):
    @abstractmethod
    def observe(self) -> dict[str, Any]: """Return raw scene dict conforming to zero.*.raw.v1."""
    @abstractmethod
    def act(self, step: ActionStep) -> ActionResult: """Execute a single bounded step."""

    @abstractmethod
    def is_interrupted(self) -> tuple[bool, str]:
        """Check local stop/Escx2/takeover signals with zero cloud calls."""

    def crop_roi(self, region: tuple[int, int, int, int]) -> bytes | None:
        return None

    def restore_undo(self, token: UndoToken) -> bool:
        return False

    def is_sensitive_window(self) -> bool:
        return False


def _default_raw_scene() -> dict[str, Any]:
    return {
        "schema": "zero.uia.raw.v1", "frame_seq": 1, "coordinate_space": "physical_pixels",
        "display": {"points": [1280, 720], "pixels": [1280, 720], "scale": 1.0, "index": 0},
        "app": {"frontmost": "mock.app", "name": "MockApp"},
        "focus": {"frontmost": "mock.app", "window": "w1", "element": 1},
        "inventory_complete": True,
        "elements": [
            {"id": 1, "role": "button", "label": "OK", "bounds": [100, 100, 80, 32], "enabled": True, "visible": True, "window_id": "w1"},
            {"id": 2, "role": "textfield", "label": "Draft", "value": "", "bounds": [100, 160, 240, 32], "enabled": True, "visible": True, "window_id": "w1"},
        ],
    }


class MockDesktopAdapter(PlatformAdapter):
    """Deterministic in-memory desktop for offline replay, Undo, ROI, and interruption tests."""

    def __init__(self, scene: dict[str, Any] | None = None, *, roi_bytes: bytes | None = b"MOCKPNG") -> None:
        self._scene = copy.deepcopy(scene) if scene is not None else _default_raw_scene()
        self._roi_bytes, self._interrupted, self._sensitive = roi_bytes, "", False
        self.history: list[ActionStep] = []
        self.roi_requests: list[tuple[int, int, int, int]] = []

    def inject_interrupt(self, reason: str = "USER_STOP") -> None:
        self._interrupted = reason

    def clear_interrupt(self) -> None:
        self._interrupted = ""

    def set_sensitive(self, flag: bool) -> None:
        self._sensitive = flag

    def set_scene(self, scene: dict[str, Any]) -> None:
        self._scene = copy.deepcopy(scene)

    def observe(self) -> dict[str, Any]:
        return copy.deepcopy(self._scene)

    def is_interrupted(self) -> tuple[bool, str]:
        return (True, self._interrupted) if self._interrupted else (False, "")

    def is_sensitive_window(self) -> bool:
        name = str(self._scene.get("app", {}).get("name", "")).lower()
        return self._sensitive or any(marker in name for marker in _SENSITIVE_MARKERS)

    def crop_roi(self, region: tuple[int, int, int, int]) -> bytes | None:
        self.roi_requests.append(region)
        return self._roi_bytes

    def _find(self, target: int) -> dict[str, Any] | None:
        return next((el for el in self._scene.get("elements", ()) if el.get("id") == target or el.get("n") == target), None)

    def act(self, step: ActionStep) -> ActionResult:
        t0 = time.perf_counter()
        stopped, reason = self.is_interrupted()
        if stopped:
            return ActionResult(False, reason, (time.perf_counter() - t0) * 1000.0)
        self.history.append(step)
        undo_state: dict[str, Any] | None = None
        el = self._find(step.target) if step.target else None
        if step.action in ("type", "fill") and el is not None:
            undo_state = {"id": step.target, "value": el.get("value", "")}
            el["value"] = str(step.args.get("text", ""))
        elif step.action == "focus":
            undo_state = {"focus": copy.deepcopy(self._scene.get("focus", {}))}
            self._scene.setdefault("focus", {})["element"] = step.target
        elif step.action in ("move_window", "resize") and el is not None:
            undo_state = {"id": step.target, "bounds": list(el.get("bounds", []))}
            if "bounds" in step.args:
                el["bounds"] = list(step.args["bounds"])
        elif step.action in ("activate", "click", "press", "point") and step.target and el is None:
            return ActionResult(False, "STALE_REF", (time.perf_counter() - t0) * 1000.0)
        self._scene["frame_seq"] = int(self._scene.get("frame_seq", 0)) + 1
        return ActionResult(True, "OK", (time.perf_counter() - t0) * 1000.0, undo_state)

    def restore_undo(self, token: UndoToken) -> bool:
        state = token.before_state
        if token.kind == "draft_text" and (el := self._find(int(state.get("id", 0)))) is not None:
            el["value"] = state.get("value", "")
        elif token.kind == "window_geometry" and "bounds" in state and (el := self._find(int(state.get("id", 0)))) is not None:
            el["bounds"] = list(state["bounds"])
        elif token.kind == "tab_focus" and "focus" in state:
            self._scene["focus"] = copy.deepcopy(state["focus"])
        else:
            return False
        self._scene["frame_seq"] = int(self._scene.get("frame_seq", 0)) + 1
        return True
