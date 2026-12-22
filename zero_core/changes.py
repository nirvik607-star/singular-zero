"""Structural scene diffing with clean-room motion suppression."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .scenes import Scene, norm_role

_INPUT_ROLES = frozenset({"textfield", "textarea", "searchfield", "combobox", "edit", "slider", "incrementor"})
_STATE_KEYS = ("enabled", "checked", "selected", "expanded", "layer", "overlay")
_OVL_ROLES = frozenset({"overlay", "popover", "menu", "dialog", "sheet"})


def _safe(el: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in el.items() if k not in ("value", "label", "title", "placeholder")} if el.get("secure") else dict(el)


def _key(el: dict[str, Any]) -> tuple[str, str]:
    return (norm_role(el["role"]), "" if el.get("secure") else str(el.get("label") or el.get("title") or ""))


def _is_ovl(el: dict[str, Any]) -> bool:
    return bool(el.get("overlay") or el.get("layer") or norm_role(el["role"]) in _OVL_ROLES)


@dataclass(frozen=True)
class ElementChange:
    kind: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    detail: str = ""


@dataclass(frozen=True)
class SceneDelta:
    changed: bool
    added: tuple[ElementChange, ...]
    removed: tuple[ElementChange, ...]
    moved: tuple[ElementChange, ...]
    state: tuple[ElementChange, ...]
    focus_changed: bool
    window_changed: bool
    display_changed: bool
    overlay_changed: bool
    inventory_changed: bool
    suppressed_motion: int = 0


class MotionTracker:
    """Original clean-room tracker suppressing repetitive move-only churn."""

    def __init__(self, threshold: int = 3) -> None:
        self.threshold = max(1, threshold)
        self.weights: dict[tuple[str, str], int] = {}

    def record(self, key: tuple[str, str], *, moved: bool, protected: bool) -> bool:
        if protected:
            self.weights[key] = 0
            return False
        if not moved:
            self.weights[key] = max(0, self.weights.get(key, 0) - 1)
            return False
        self.weights[key] = self.weights.get(key, 0) + 1
        return self.weights[key] >= self.threshold

    def is_high_churn(self, key: tuple[str, str]) -> bool:
        return self.weights.get(key, 0) >= self.threshold


def _match(old: list[dict[str, Any]], new: list[dict[str, Any]]):
    pairs = sorted(
        (((a["x"] + a["w"] / 2 - b["x"] - b["w"] / 2) ** 2 + (a["y"] + a["h"] / 2 - b["y"] - b["h"] / 2) ** 2, i, j)
         for i, a in enumerate(old) for j, b in enumerate(new)),
        key=lambda t: t[0],
    )
    uo, un, matched = set(), set(), []
    for _, i, j in pairs:
        if i not in uo and j not in un:
            uo.add(i)
            un.add(j)
            matched.append((old[i], new[j]))
    return matched, [a for i, a in enumerate(old) if i not in uo], [b for j, b in enumerate(new) if j not in un]


def compare_scenes(
    before: Scene,
    after: Scene,
    *,
    motion_weights: dict[tuple[str, str], int] | None = None,
    motion_tracker: MotionTracker | None = None,
) -> SceneDelta:
    og, ng = defaultdict(list), defaultdict(list)
    for el in before.elements:
        og[_key(el)].append(el)
    for el in after.elements:
        ng[_key(el)].append(el)
    added, removed, moved, state, suppressed = [], [], [], [], 0
    for k in sorted(set(og) | set(ng)):
        matched, rem, add = _match(og.get(k, []), ng.get(k, []))
        removed.extend(ElementChange("removed", _safe(a), None) for a in rem)
        added.extend(ElementChange("added", None, _safe(b)) for b in add)
        for a, b in matched:
            diffs = [f for f in _STATE_KEYS if a.get(f) != b.get(f)]
            if not (a.get("secure") or b.get("secure")) and a.get("value") != b.get("value"):
                diffs.append("value")
            box_moved = (a["x"], a["y"], a["w"], a["h"]) != (b["x"], b["y"], b["w"], b["h"])
            prot = _is_ovl(a) or _is_ovl(b) or k[0] in _INPUT_ROLES
            if diffs:
                if motion_tracker is not None:
                    motion_tracker.record(k, moved=box_moved, protected=True)
                state.append(ElementChange("state", _safe(a), _safe(b), ",".join(diffs)))
            elif box_moved:
                sup = bool(motion_weights and not prot and motion_weights.get(k, 0) >= 3)
                if motion_tracker is not None:
                    sup = motion_tracker.record(k, moved=True, protected=prot) or sup
                if sup:
                    suppressed += 1
                else:
                    moved.append(ElementChange("moved", _safe(a), _safe(b), f"{b['x'] - a['x']:+d},{b['y'] - a['y']:+d}"))
            elif motion_tracker is not None:
                motion_tracker.record(k, moved=False, protected=prot)
    fc, wc, dc = before.focus != after.focus, before.window_id != after.window_id, before.display != after.display
    oc = sorted(el["n"] for el in before.elements if _is_ovl(el)) != sorted(el["n"] for el in after.elements if _is_ovl(el))
    ic = before.inventory_complete != after.inventory_complete
    return SceneDelta(
        changed=bool(added or removed or moved or state or fc or wc or dc or oc or ic),
        added=tuple(added), removed=tuple(removed), moved=tuple(moved), state=tuple(state),
        focus_changed=fc, window_changed=wc, display_changed=dc, overlay_changed=oc,
        inventory_changed=ic, suppressed_motion=suppressed,
    )
