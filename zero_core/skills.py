"""Runtime self-compiling verified skill cache (ADR-006). Zero shipped recipes."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any

from .planner import risk_tier_for
from .platform_adapter import ActionStep
from .provdom import USER_FINAL
from .scenes import Scene, norm_role

_COORD_KEYS = frozenset({"x", "y", "w", "h", "bounds", "cx", "cy"})


def _norm_text(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _subst(value: Any, params: dict[str, str]) -> Any:
    if isinstance(value, str):
        for k, v in params.items():
            value = value.replace("{" + str(k) + "}", str(v))
        return value
    if isinstance(value, dict):
        return {k: _subst(v, params) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v, params) for v in value]
    return value


def _find_semantic(scene: Scene, spec: dict[str, Any]) -> dict[str, Any] | None:
    role = norm_role(str(spec.get("role", ""))) if spec.get("role") else ""
    label = _norm_text(str(spec.get("label", ""))) if spec.get("label") else ""
    enabled = spec.get("enabled")
    for el in scene.elements:
        if el.get("secure"):
            continue
        if role and norm_role(el.get("role", "")) != role:
            continue
        if label and _norm_text(str(el.get("label") or el.get("title") or "")) != label:
            continue
        if enabled is not None and bool(el.get("enabled", True)) != bool(enabled):
            continue
        return el
    return None


@dataclass
class SkillRecord:
    skill_id: str
    app_signature: tuple[str, ...]
    intent_pattern: str
    steps_template: list[dict[str, Any]]
    preconditions: list[dict[str, Any]]
    verified_params: list[tuple[tuple[str, str], ...]] = field(default_factory=list)
    compiled: bool = False
    stale: bool = False
    user_opt_in: bool = False


class SkillCache:
    """User-owned runtime micro-program cache with strict semantic preconditions."""

    def __init__(self, store_path: Path | str | None = None, *, min_verifications: int = 3) -> None:
        self.store_path = Path(store_path) if store_path is not None else None
        self.min_verifications = max(1, int(min_verifications))
        self._records: dict[str, SkillRecord] = {}

    def _validate_template(self, steps_template: list[dict[str, Any]]) -> None:
        for step in steps_template:
            if not isinstance(step, dict) or not step.get("action"):
                raise ValueError("invalid_step_template")
            if (set(step) & _COORD_KEYS) or (isinstance(step.get("args"), dict) and set(step["args"]) & _COORD_KEYS):
                raise ValueError("skill_template_forbids_coordinates")
            risk_tier_for(str(step["action"]))

    def record_verified_run(
        self, intent_key: str, params: dict[str, str], app_signature: str | tuple[str, ...],
        steps_template: list[dict[str, Any]], preconditions: list[dict[str, Any]],
        *, user_opt_in: bool = False,
    ) -> SkillRecord:
        self._validate_template(steps_template)
        intent = _norm_text(intent_key)
        raw_apps = (app_signature,) if isinstance(app_signature, str) else tuple(app_signature)
        app_sig = tuple(sorted({_norm_text(a) for a in raw_apps if _norm_text(a)}))
        sid = "skill_" + hashlib.sha256(f"{intent}|{'|'.join(app_sig)}".encode("utf-8")).hexdigest()[:12]
        ptup = tuple(sorted((str(k), str(v)) for k, v in params.items()))
        rec = self._records.get(sid)
        if rec is None:
            rec = SkillRecord(sid, app_sig, intent, list(steps_template), list(preconditions), [ptup], False, False, bool(user_opt_in))
            self._records[sid] = rec
        else:
            rec.steps_template, rec.preconditions = list(steps_template), list(preconditions)
            if ptup not in rec.verified_params:
                rec.verified_params.append(ptup)
            rec.user_opt_in = rec.user_opt_in or bool(user_opt_in)
            rec.stale = False
        rec.compiled = len(rec.verified_params) >= self.min_verifications and rec.user_opt_in
        return rec

    def match(self, intent_key: str, params: dict[str, str], scene: Scene) -> tuple[SkillRecord, list[ActionStep]] | None:
        intent = _norm_text(intent_key)
        app_name = _norm_text(str(scene.app.get("name", "")))
        rec = next((r for r in self._records.values() if r.intent_pattern == intent
                    and (not r.app_signature or app_name in r.app_signature) and r.compiled and not r.stale), None)
        if rec is None:
            return None
        for pre in rec.preconditions:
            spec = _subst(dict(pre), params)
            spec.setdefault("enabled", True)
            if _find_semantic(scene, spec) is None:
                rec.stale = True
                return None
        steps: list[ActionStep] = []
        for tpl in rec.steps_template:
            act = str(tpl["action"]).strip().lower()
            target_n, target_label = 0, ""
            if tpl.get("role") or tpl.get("label"):
                el = _find_semantic(scene, {"role": tpl.get("role", ""), "label": _subst(tpl.get("label", ""), params), "enabled": tpl.get("enabled", True)})
                if el is None:
                    rec.stale = True
                    return None
                target_n, target_label = int(el["n"]), str(el.get("label") or el.get("title") or "")
            pre_d = _subst(dict(tpl.get("preconditions", {})), params)
            if tpl.get("role"):
                pre_d.setdefault("role", norm_role(str(tpl["role"])))
            if target_label:
                pre_d.setdefault("label", target_label)
            steps.append(ActionStep(
                action=act, target=target_n, args=_subst(dict(tpl.get("args", {})), params),
                preconditions=pre_d, expected_postcondition=_subst(dict(tpl.get("expected_postcondition", {})), params),
                risk_tier=risk_tier_for(act), target_window_id=scene.window_id, target_label=target_label, provenance=USER_FINAL,
            ))
        return rec, steps

    def save(self) -> None:
        if self.store_path is None:
            return
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "min_verifications": self.min_verifications, "records": [
            {**asdict(r), "app_signature": list(r.app_signature), "verified_params": [[list(kv) for kv in pt] for pt in r.verified_params]}
            for r in self._records.values()
        ]}
        self.store_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    def load(self) -> None:
        if self.store_path is None or not self.store_path.is_file():
            return
        data = json.loads(self.store_path.read_text(encoding="utf-8"))
        self._records = {
            str(r["skill_id"]): SkillRecord(
                str(r["skill_id"]), tuple(r.get("app_signature", ())), str(r["intent_pattern"]),
                list(r.get("steps_template", ())), list(r.get("preconditions", ())),
                [tuple((str(k), str(v)) for k, v in pt) for pt in r.get("verified_params", ())],
                bool(r.get("compiled", False)), bool(r.get("stale", False)), bool(r.get("user_opt_in", False)),
            ) for r in data.get("records", ())
        }
