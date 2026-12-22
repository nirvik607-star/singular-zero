"""SingleExecutor: sole device executor with Revisions, ProvDOM, Undo, and SkillCache."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import hmac
import time
from typing import Any, Callable
import uuid

from .changes import SceneDelta, compare_scenes
from .delta_prompt import DeltaPromptCompiler
from .planner import DripFeedRouter, MAX_STEPS, PlannerError
from .platform_adapter import ActionStep, ConfirmationRequest, PlatformAdapter, RiskTier
from .provdom import evaluate_action
from .revisions import Revisions, Revoked
from .scenes import Scene, SceneError, norm_role, normalize_scene
from .skills import SkillCache
from .spend import BudgetExceeded, SpendLedger
from .telemetry import TelemetryLog
from .undo import UndoLedger

_STOP_PHRASES = frozenset({"stop", "cancel", "abort", "halt", "never mind", "nevermind"})
_UNDO_PHRASES = frozenset({"undo", "undo that", "revert", "revert that"})
_OVERLAY_ROLES = frozenset({"dialog", "sheet", "popover", "menu", "overlay", "alert"})


@dataclass(frozen=True)
class ExecutionReport:
    outcome: str
    rung: str
    steps_planned: int
    steps_executed: int
    t0_t1_ms: float
    t0_t2_ms: float
    t0_t3_ms: float
    failure_code: str
    cost_usd: float
    skill_used: bool = False
    undo_token_id: str = ""
    confirmation: ConfirmationRequest | None = None


def _norm_phrase(text: str) -> str:
    return " ".join(str(text or "").strip().lower().rstrip(".!").split())


def _overlay_sig(scene: Scene) -> tuple[tuple[int, str, str], ...]:
    return tuple(sorted(
        (int(el["n"]), norm_role(el["role"]), str(el.get("layer", "")))
        for el in scene.elements
        if el.get("overlay") or el.get("layer") or norm_role(el["role"]) in _OVERLAY_ROLES
    ))


def _undo_kind(step: ActionStep, undo_state: dict[str, Any]) -> str | None:
    if step.action == "type" or "value" in undo_state:
        return "draft_text"
    if step.action == "focus" or "focus" in undo_state:
        return "tab_focus"
    return "window_geometry" if "bounds" in undo_state else None


def _stop_code(reason: str) -> str:
    return "USER_TAKEOVER" if "TAKEOVER" in str(reason).upper() else "USER_STOP"


def _check_pre(step: ActionStep, live: Scene, plan_scene: Scene) -> tuple[bool, str, str]:
    if step.target_window_id and live.window_id and step.target_window_id != live.window_id:
        return False, "STALE_REF_CROSS_WINDOW", ""
    if step.preconditions.get("window_id") and step.preconditions["window_id"] != live.window_id:
        return False, "STALE_REF_CROSS_WINDOW", step.target_label
    if live.window_id != plan_scene.window_id or _overlay_sig(live) != _overlay_sig(plan_scene):
        return False, "STALE_REF", ""
    label = step.target_label
    if step.target > 0:
        el = live.get(step.target)
        if el is None or el.get("secure") or (step.action in ("activate", "type", "focus") and not el.get("enabled", True)):
            return False, "STALE_REF", ""
        live_label = str(el.get("label") or el.get("title") or "")
        pre = step.preconditions
        if ((pre.get("role") and norm_role(el.get("role", "")) != norm_role(str(pre["role"])))
                or (pre.get("label") and _norm_phrase(live_label) != _norm_phrase(str(pre["label"])))
                or ("enabled" in pre and bool(el.get("enabled", True)) != bool(pre["enabled"]))
                or (step.target_label and _norm_phrase(live_label) != _norm_phrase(step.target_label))):
            return False, "STALE_REF", ""
        label = live_label or label
    return True, "NONE", label


def _check_post(step: ActionStep, after: Scene) -> bool:
    post = step.expected_postcondition
    keys = {"window_id", "focus_element", "overlay_absent", "value", "enabled", "checked", "selected", "role", "label"}
    if not set(post) & keys or set(post) - keys - {"target"}:
        return False
    if "overlay_absent" in post and post["overlay_absent"] is not True:
        return False
    if "focus_element" in post and (type(post["focus_element"]) is not int or post["focus_element"] <= 0):
        return False
    if ("window_id" in post and after.window_id != str(post["window_id"])) or (
            "focus_element" in post and after.focus.get("element") != post["focus_element"]) or (
            post.get("overlay_absent") and _overlay_sig(after)):
        return False
    target = post.get("target", step.target)
    if type(target) is not int or (target <= 0 and set(post) & {"value", "enabled", "checked", "selected", "role", "label"}):
        return False
    if target > 0 and any(k in post for k in ("value", "enabled", "checked", "selected", "role", "label")):
        el = after.get(target)
        if el is None:
            return False
        checks = (
            ("value", lambda: el.get("value") == post["value"]),
            ("enabled", lambda: bool(el.get("enabled", True)) == bool(post["enabled"])),
            ("checked", lambda: bool(el.get("checked", False)) == bool(post["checked"])),
            ("selected", lambda: bool(el.get("selected", False)) == bool(post["selected"])),
            ("role", lambda: norm_role(el.get("role", "")) == norm_role(str(post["role"]))),
            ("label", lambda: _norm_phrase(str(el.get("label") or el.get("title") or "")) == _norm_phrase(str(post["label"]))),
        )
        return all(k in el and fn() for k, fn in checks if k in post)
    return True


class SingleExecutor:
    """Sole actuator on the device; verifies every precondition and postcondition."""

    def __init__(
        self, adapter: PlatformAdapter, router: DripFeedRouter | None, *,
        ledger: SpendLedger | None = None, telemetry: TelemetryLog | None = None,
        undo_ledger: UndoLedger | None = None, skill_cache: SkillCache | None = None,
        confirmation_cb: Callable[[ConfirmationRequest], str | None] | None = None,
        privacy_mode: str = "hybrid",
    ) -> None:
        self.adapter, self.router = adapter, router
        self.ledger, self.telemetry = ledger, telemetry
        self.undo_ledger, self.skill_cache = undo_ledger, skill_cache
        self.confirmation_cb, self.privacy_mode = confirmation_cb, privacy_mode
        self._compiler, self._revisions, self._last_scene = DeltaPromptCompiler(), None, None

    def _observe(self) -> Scene:
        return normalize_scene(self.adapter.observe())

    def _sync_rev(self, scene: Scene) -> None:
        if self._revisions is None:
            self._revisions = Revisions(scene)
        else:
            self._revisions.stopped = False
            self._revisions.publish(scene)
        self._last_scene = scene

    def prefetch_readonly(self) -> tuple[Scene, SceneDelta | None]:
        """Speculative read-only observation & structural diff (0 tokens, 0 mutations)."""
        scene = self._observe()
        delta = compare_scenes(self._last_scene, scene) if self._last_scene is not None else None
        self._last_scene = scene
        return scene, delta

    def _finish(
        self, outcome: str, rung: str, planned: int, executed: int,
        t0: float, t1: float, t2: float, code: str, cost_start: float, *,
        skill_used: bool = False, undo_token_id: str = "", confirmation: ConfirmationRequest | None = None,
    ) -> ExecutionReport:
        t3 = time.perf_counter()
        cost = max(0.0, (self.ledger.spent_usd if self.ledger else 0.0) - cost_start)
        rep = ExecutionReport(outcome, rung, planned, executed, (t1 - t0) * 1000.0, (t2 - t0) * 1000.0,
                              (t3 - t0) * 1000.0, code, cost, skill_used, undo_token_id, confirmation)
        if self.telemetry is not None:
            self.telemetry.record(
                event="turn", rung=rung, outcome=outcome, failure_code=code, t0_t1_ms=rep.t0_t1_ms,
                t0_t2_ms=rep.t0_t2_ms, t0_t3_ms=rep.t0_t3_ms, cost_usd=cost, steps_planned=planned, steps_executed=executed,
            )
        return rep

    def _handle_undo(self, t0: float, cost_start: float) -> ExecutionReport:
        if self.undo_ledger is None:
            return self._finish("unverified", "R0", 1, 0, t0, t0, t0, "EXEC_FAIL", cost_start)

        def _verify(tok) -> bool:
            after = self._observe()
            if tok.kind == "draft_text" and (el := after.get(int(tok.before_state.get("id", 0)))) is not None:
                return el.get("value", "") == tok.before_state.get("value", "")
            return after.focus.get("element") == tok.before_state.get("focus", {}).get("element") if tok.kind == "tab_focus" else True

        res = self.undo_ledger.undo_last(self.adapter.restore_undo, _verify)
        t_end = time.perf_counter()
        return self._finish("undone" if res.ok else "unverified", "R0", 1, 1 if res.ok else 0,
                            t0, t_end, t_end, "NONE" if res.ok else "VERIFY_FAIL", cost_start, undo_token_id=res.token_id)

    def _gate_step(self, step: ActionStep, goal: str, live_label: str) -> tuple[str, ConfirmationRequest | None]:
        verdict = evaluate_action(step.action, step.args, provenance=step.provenance, user_goal=goal, target_label=live_label, confirmed_token=False)
        if not verdict.allowed and not verdict.requires_confirmation:
            return "blocked", None
        if not verdict.requires_confirmation:
            return "ok", None
        req = ConfirmationRequest(uuid.uuid4().hex[:12], f"{step.action} {live_label}".strip(), live_label, 45.0, "cancel", uuid.uuid4().hex)
        reply = self.confirmation_cb(req) if self.confirmation_cb is not None else None
        if not isinstance(reply, str) or not hmac.compare_digest(reply, req.single_use_token):
            return "needs_confirmation", req
        recheck = evaluate_action(step.action, step.args, provenance=step.provenance, user_goal=goal, target_label=live_label, confirmed_token=True)
        return ("ok", None) if recheck.allowed else ("blocked", None)

    def run_goal(
        self, goal: str, *, intent_params: dict[str, str] | None = None,
        reviewed=None, intent_key: str = "", complexity_hint: str = "normal", max_replans: int = 1,
    ) -> ExecutionReport:
        del max_replans
        t0, cost_start = time.perf_counter(), (self.ledger.spent_usd if self.ledger else 0.0)
        interrupted, reason = self.adapter.is_interrupted()
        if interrupted:
            return self._finish("stopped", "R0", 0, 0, t0, t0, t0, _stop_code(reason), cost_start)
        phrase = _norm_phrase(goal)
        if phrase in _STOP_PHRASES:
            return self._finish("stopped", "R0", 0, 0, t0, t0, t0, "USER_STOP", cost_start)
        if phrase in _UNDO_PHRASES:
            return self._handle_undo(t0, cost_start)
        if self.adapter.is_sensitive_window():
            return self._finish("blocked", "R0", 0, 0, t0, t0, t0, "PROVDOM_BLOCKED", cost_start)
        try:
            plan_scene = self._observe()
        except SceneError:
            return self._finish("stale", "R0", 0, 0, t0, t0, t0, "OBS_SPARSE", cost_start)
        self._sync_rev(plan_scene)
        assert self._revisions is not None
        epoch = self._revisions.advance_intent()
        ticket, _ = self._revisions.begin()
        t1 = time.perf_counter()

        skill_used, rung, steps = False, "R0", []
        if reviewed is not None:
            fingerprint, proposal = reviewed
            if fingerprint != plan_scene.content_hash or len(proposal.steps) != 1:
                return self._finish("stale", "R0", 0, 0, t0, t1, t1, "STALE_REF", cost_start)
            rung, steps = proposal.rung, list(proposal.steps)
        elif self.skill_cache is not None and (hit := self.skill_cache.match(intent_key or goal, intent_params or {}, plan_scene)) is not None:
            steps, skill_used = hit[1], True
        if not steps:
            if self.router is None:
                return self._finish("stale", "R0", 0, 0, t0, t1, t1, "PLAN_MISS", cost_start)
            packet = self._compiler.compile(plan_scene, goal=goal, intent_epoch=epoch)
            raw_roi = self.adapter.crop_roi(packet.roi_region) if (packet.roi_crop_needed and packet.roi_region and self.privacy_mode not in ("local_only", "text_only")) else None
            roi_b64 = base64.b64encode(raw_roi).decode("ascii") if raw_roi else None
            try:
                plan = self.router.plan(packet, roi_image_b64=roi_b64, complexity_hint=complexity_hint, privacy_mode=self.privacy_mode)
            except BudgetExceeded:
                return self._finish("budget_capped", "R0", 0, 0, t0, t1, t1, "BUDGET_CAPPED", cost_start)
            except (PlannerError, ValueError):
                return self._finish("stale", "R0", 0, 0, t0, t1, t1, "PLAN_MISS", cost_start)
            rung, steps = plan.rung, list(plan.steps[:MAX_STEPS])
        if len(steps) == 1 and steps[0].action in ("ask", "skip"):
            return self._finish(steps[0].action, rung, 1, 0, t0, t1, t1, "NONE", cost_start, skill_used=skill_used)

        t2, executed, last_undo, expected_seq = t1, 0, "", plan_scene.frame_seq
        for step in steps:
            interrupted, reason = self.adapter.is_interrupted()
            if interrupted:
                return self._finish("stopped", rung, len(steps), executed, t0, t1, t2, _stop_code(reason), cost_start, skill_used=skill_used, undo_token_id=last_undo)
            live = self._observe()
            if live.frame_seq != expected_seq or live.content_hash != plan_scene.content_hash:
                self._revisions.publish(live)
                return self._finish("stale", rung, len(steps), executed, t0, t1, t2, "STALE_REF", cost_start, skill_used=skill_used, undo_token_id=last_undo)
            try:
                self._revisions.check_ticket(ticket, target_window_id=step.target_window_id or None)
            except Revoked as exc:
                return self._finish("stale", rung, len(steps), executed, t0, t1, t2, "STALE_REF_CROSS_WINDOW" if "CROSS_WINDOW" in str(exc) else "STALE_REF", cost_start, skill_used=skill_used, undo_token_id=last_undo)
            ok, pre_code, live_label = _check_pre(step, live, plan_scene)
            if not ok:
                self._revisions.publish(live)
                return self._finish("stale", rung, len(steps), executed, t0, t1, t2, pre_code, cost_start, skill_used=skill_used, undo_token_id=last_undo)
            if step.action in ("ask", "skip"):
                return self._finish(step.action, rung, len(steps), executed, t0, t1, t2, "NONE", cost_start, skill_used=skill_used, undo_token_id=last_undo)
            gate, req = self._gate_step(step, goal, live_label)
            if gate != "ok":
                return self._finish(gate, rung, len(steps), executed, t0, t1, t2, "PROVDOM_BLOCKED" if gate == "blocked" else "NONE", cost_start, skill_used=skill_used, undo_token_id=last_undo, confirmation=req)
            self._revisions.consume_step(ticket, target_window_id=step.target_window_id or None)
            if step.action == "wait":
                return self._finish("unverified", rung, len(steps), executed, t0, t1, t2, "VERIFY_FAIL", cost_start)
            res = self.adapter.act(step)
            t2 = time.perf_counter() if executed == 0 else t2
            if not res.ok:
                out = "stopped" if res.code in ("USER_STOP", "USER_TAKEOVER") else "stale"
                code = res.code if res.code in ("USER_STOP", "USER_TAKEOVER", "STALE_REF") else "EXEC_FAIL"
                return self._finish(out, rung, len(steps), executed, t0, t1, t2, code, cost_start, skill_used=skill_used, undo_token_id=last_undo)
            executed += 1
            if self.undo_ledger is not None and step.risk_tier == RiskTier.REVERSIBLE_LOCAL.value and res.undo_state and (kind := _undo_kind(step, res.undo_state)):
                last_undo = self.undo_ledger.record(kind, str(step.target), res.undo_state).token_id
            after = self._observe()
            self._revisions.publish(after)
            self._last_scene = after
            if executed < len(steps):
                post = step.expected_postcondition
                ovl_changed = _overlay_sig(after) != _overlay_sig(plan_scene) and not post.get("overlay_absent")
                win_changed = after.window_id != plan_scene.window_id and "window_id" not in post
                if ovl_changed or win_changed:
                    return self._finish("stale", rung, len(steps), executed, t0, t1, t2, "STALE_REF", cost_start, skill_used=skill_used, undo_token_id=last_undo)
            # No successful dispatch, incidental refresh or already-true predicate counts as evidence.
            proven = _check_post(step, after) and not _check_post(step, live)
            if step.action == "type":
                old, new = live.get(step.target) or {}, after.get(step.target) or {}
                wanted = step.args.get("text")
                proven = (bool(wanted) and old.get("value") != wanted and new.get("value") == wanted
                          and old.get("ref") == new.get("ref") and old.get("role") == new.get("role")
                          and (not step.expected_postcondition or _check_post(step, after)))
            verify = getattr(self.adapter, "verify_effect", None)
            if callable(verify):
                proven = verify(step, live, after)
            if not proven:
                return self._finish("unverified", rung, len(steps), executed, t0, t1, t2, "VERIFY_FAIL", cost_start, skill_used=skill_used, undo_token_id=last_undo)
            plan_scene, expected_seq = after, after.frame_seq
            ticket, _ = self._revisions.begin()
        return self._finish("observed", rung, len(steps), executed, t0, t1, t2, "NONE", cost_start, skill_used=skill_used, undo_token_id=last_undo)
