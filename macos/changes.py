"""Read-only change summary between two normalized scenes.

This never decides that an action is safe or that a goal is complete. It only
reports what a fresh observation shows changed, which a caller can use to check
an effect or to explain a stale proposal. Secure values are never in a Scene.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .scenes import Scene, SceneError


@dataclass(frozen=True)
class ElementNote:
    kind: str                    # added, removed, moved or state
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    detail: str = ""

    def text(self) -> str:
        el = self.after or self.before
        if el is None:  # pragma: no cover - every note carries one side
            return self.kind
        return f"{self.kind} #{el['n']} {el['role']} {el['label']!r}"


@dataclass(frozen=True)
class SceneDelta:
    changed: bool
    added: tuple[ElementNote, ...] = ()
    removed: tuple[ElementNote, ...] = ()
    moved: tuple[ElementNote, ...] = ()
    state: tuple[ElementNote, ...] = ()
    focus_changed: bool = False
    display_changed: bool = False
    app_changed: bool = False
    table_changed: bool = False
    frame_seq_changed: bool = False
    truncated_changed: bool = False

    def summary(self) -> str:
        if not self.changed:
            return "unchanged"
        parts = [
            f"added={len(self.added)}", f"removed={len(self.removed)}",
            f"moved={len(self.moved)}", f"state={len(self.state)}",
        ]
        for name, flag in (("focus", self.focus_changed), ("display", self.display_changed),
                           ("app", self.app_changed), ("table", self.table_changed),
                           ("sequence", self.frame_seq_changed),
                           ("truncated", self.truncated_changed)):
            if flag:
                parts.append(name)
        return "changed: " + " ".join(parts)

    def notes(self) -> tuple[ElementNote, ...]:
        return self.added + self.removed + self.moved + self.state


def _center(el: dict[str, Any]) -> tuple[float, float]:
    return el["x"] + el["w"] / 2.0, el["y"] + el["h"] / 2.0


def _distance(a: dict[str, Any], b: dict[str, Any]) -> float:
    ax, ay = _center(a)
    bx, by = _center(b)
    return math.hypot(ax - bx, ay - by)


def _state_detail(before: dict[str, Any], after: dict[str, Any]) -> str:
    bits = []
    if before.get("enabled") != after.get("enabled"):
        bits.append(f"enabled {before.get('enabled')}->{after.get('enabled')}")
    if before.get("secure") != after.get("secure"):
        bits.append(f"secure {before.get('secure')}->{after.get('secure')}")
    if before.get("value") != after.get("value"):
        bits.append("value changed")  # never echo a field value in a summary
    return "; ".join(bits)


def compare_scenes(before: Scene, after: Scene) -> SceneDelta:
    """Report element and context changes, matching duplicates one-to-one.

    Elements with the same role and label are paired by nearest screen-point
    centre. Unpaired old entries are removed; unpaired new entries are added.
    A pair with a different rectangle is moved; enabled, secure or non-secure
    value changes are reported as state changes.
    """
    if not isinstance(before, Scene) or not isinstance(after, Scene):
        raise SceneError("compare_scenes needs two normalized scenes")
    unchanged_context = (
        before.display == after.display and before.app == after.app
        and before.focus == after.focus and before.table == after.table
        and before.frame_seq == after.frame_seq and before.truncated == after.truncated
    )
    if before.binding == after.binding and unchanged_context:
        return SceneDelta(False)

    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for el in after.elements:
        buckets.setdefault((el["role"], el["label"]), []).append(el)
    used: set[int] = set()
    added: list[ElementNote] = []
    removed: list[ElementNote] = []
    moved: list[ElementNote] = []
    state: list[ElementNote] = []
    for old in before.elements:
        candidates = [el for el in buckets.get((old["role"], old["label"]), []) if el["n"] not in used]
        if not candidates:
            removed.append(ElementNote("removed", old, None))
            continue
        new = min(candidates, key=lambda el: (_distance(old, el), el["n"]))
        used.add(new["n"])
        dx = round(new["x"] - old["x"], 3)
        dy = round(new["y"] - old["y"], 3)
        dw = round(new["w"] - old["w"], 3)
        dh = round(new["h"] - old["h"], 3)
        if old["x"] != new["x"] or old["y"] != new["y"] or old["w"] != new["w"] or old["h"] != new["h"]:
            moved.append(ElementNote("moved", old, new,
                                     f"frame delta x={dx:g} y={dy:g} w={dw:g} h={dh:g}"))
        detail = _state_detail(old, new)
        if detail:
            state.append(ElementNote("state", old, new, detail))
    for el in after.elements:
        if el["n"] not in used:
            added.append(ElementNote("added", None, el))
    return SceneDelta(
        changed=(bool(added or removed or moved or state) or not unchanged_context),
        added=tuple(added), removed=tuple(removed), moved=tuple(moved), state=tuple(state),
        focus_changed=before.focus != after.focus,
        display_changed=before.display != after.display,
        app_changed=before.app != after.app,
        table_changed=before.table != after.table,
        frame_seq_changed=before.frame_seq != after.frame_seq,
        truncated_changed=before.truncated != after.truncated,
    )
