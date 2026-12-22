"""Model-agnostic planner adapter and R0-R4 dynamic drip-feed router."""
from __future__ import annotations

from dataclasses import dataclass, field
import http.client
import json
import os
import re
from typing import Any, Callable

from .delta_prompt import PromptPacket
from .platform_adapter import ActionStep, RiskTier
from .provdom import HIGH_RISK_ACTIONS, USER_FINAL
from .spend import BudgetExceeded, SpendLedger

MAX_STEPS, MAX_RESPONSE_BYTES = 6, 16384
READ_ONLY_ACTIONS = frozenset({"point", "ask", "skip", "wait", "scroll"})
REVERSIBLE_ACTIONS = frozenset({"focus", "activate", "type", "undo"})
ALLOWED_ACTIONS = READ_ONLY_ACTIONS | REVERSIBLE_ACTIONS | frozenset(
    {"send", "delete", "pay", "launch", "shell", "upload", "share", "approve"}
)
ENDPOINTS: dict[str, tuple[str, str, str]] = {
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/models/{model}:generateContent", "GEMINI_API_KEY"),
    "openai": ("api.openai.com", "/v1/responses", "OPENAI_API_KEY"),
    "anthropic": ("api.anthropic.com", "/v1/messages", "ANTHROPIC_API_KEY"),
    "local": ("127.0.0.1", "/v1/chat/completions", ""),
}
SAFE_MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
THINKING_LEVELS = frozenset({"MINIMAL", "LOW", "MEDIUM", "HIGH"})
_PLAN_KEYS = frozenset({"steps", "rationale_code", "escalate_hint"})
_STEP_KEYS = frozenset({
    "action", "target", "args", "pre", "preconditions",
    "post", "expected_postcondition", "target_window_id", "target_label", "provenance",
})
_SAFE_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_NEXT_RUNG = {"R1": "R2", "R2": "R3"}


class PlannerError(ValueError):
    """Categorical planner failure without leaking upstream bodies."""


@dataclass(frozen=True)
class MicroPlan:
    steps: tuple[ActionStep, ...]
    rung: str
    model: str
    rationale_code: str
    escalate_hint: bool = False
    usage: dict[str, Any] = field(default_factory=dict)


def risk_tier_for(action: str) -> str:
    act = (action or "").strip().lower()
    if act in READ_ONLY_ACTIONS:
        return RiskTier.READ_ONLY.value
    if act in REVERSIBLE_ACTIONS:
        return RiskTier.REVERSIBLE_LOCAL.value
    if act in HIGH_RISK_ACTIONS and act in ALLOWED_ACTIONS:
        return RiskTier.IRREVERSIBLE_EXTERNAL.value
    raise PlannerError(f"unknown_action:{act}")


def _no_dup_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise PlannerError("duplicate_json_key")
        out[k] = v
    return out


def _decode_plan_obj(raw: str) -> dict[str, Any]:
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise PlannerError("non_string_or_oversized_response")
    stripped = raw.strip()
    if not stripped:
        raise PlannerError("empty_response")
    dec = json.JSONDecoder(object_pairs_hook=_no_dup_pairs, parse_constant=lambda c: (_ for _ in ()).throw(PlannerError(f"invalid_json_constant:{c}")))
    try:
        obj, end = dec.raw_decode(stripped)
    except json.JSONDecodeError as exc:
        raise PlannerError("invalid_json") from exc
    if stripped[end:].strip():
        raise PlannerError("trailing_text")
    if type(obj) is not dict or "steps" not in obj or not (set(obj) <= _PLAN_KEYS):
        raise PlannerError("invalid_envelope")
    return obj


def parse_micro_plan(raw: str, *, default_provenance: str = USER_FINAL) -> list[ActionStep]:
    """Fail-closed JSON parser for 1..6 bounded micro-plan steps."""
    raw_steps = _decode_plan_obj(raw)["steps"]
    if not isinstance(raw_steps, list) or not (1 <= len(raw_steps) <= MAX_STEPS):
        raise PlannerError("invalid_step_count")
    steps: list[ActionStep] = []
    for item in raw_steps:
        if type(item) is not dict or not (set(item) <= _STEP_KEYS):
            raise PlannerError("invalid_step_fields")
        act = item.get("action")
        if not isinstance(act, str) or act.strip().lower() not in ALLOWED_ACTIONS:
            raise PlannerError("unknown_action")
        act = act.strip().lower()
        target = item.get("target", 0)
        args = item.get("args", {})
        pre = item.get("preconditions", item.get("pre", {}))
        post = item.get("expected_postcondition", item.get("post", {}))
        win_id, label, prov = item.get("target_window_id", ""), item.get("target_label", ""), item.get("provenance", default_provenance)
        if (type(target) is not int or target < 0 or type(args) is not dict or type(pre) is not dict
                or type(post) is not dict or not all(isinstance(v, str) for v in (win_id, label, prov))):
            raise PlannerError("invalid_step_types")
        if {"user_goal", "confirmed_token", "approval", "confirmed"} & set(args):
            raise PlannerError("reserved_argument")
        steps.append(ActionStep(
            action=act, target=target, args=dict(args), preconditions=dict(pre),
            expected_postcondition=dict(post), risk_tier=risk_tier_for(act),
            target_window_id=win_id[:64], target_label=label[:160], provenance=prov,
        ))
    return steps


def _parse_response(provider: str, obj: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if provider == "gemini":
        cand, = obj["candidates"]
        if cand.get("finishReason") != "STOP":
            raise PlannerError("truncated" if cand.get("finishReason") == "MAX_TOKENS" else "blocked")
        text, = [p["text"] for p in cand["content"]["parts"] if not p.get("thought") and "text" in p]
        meta = obj["usageMetadata"]
        vals = (meta["promptTokenCount"], meta["candidatesTokenCount"], meta.get("thoughtsTokenCount", 0), meta.get("cachedContentTokenCount", 0))
        if not all(type(n) is int and n >= 0 for n in vals):
            raise PlannerError("invalid_usage")
        return text, {"input_tokens": vals[0], "output_tokens": vals[1] + vals[2], "thinking_tokens": vals[2], "cached_tokens": vals[3]}
    if provider == "openai":
        if obj.get("status") != "completed":
            raise PlannerError("incomplete")
        text, = [c["text"] for m in obj["output"] if m.get("type") == "message" for c in m.get("content", ()) if c.get("type") == "output_text"]
    elif provider == "anthropic":
        if obj.get("stop_reason") != "end_turn":
            raise PlannerError("incomplete")
        text, = [c["text"] for c in obj["content"] if c.get("type") == "text"]
    else:
        choice, = obj["choices"]
        if choice.get("finish_reason") != "stop":
            raise PlannerError("incomplete")
        text = choice["message"]["content"]
    u = obj.get("usage", {})
    return text, {
        "input_tokens": int(u.get("input_tokens", u.get("prompt_tokens", 0)) or 0),
        "output_tokens": int(u.get("output_tokens", u.get("completion_tokens", 0)) or 0),
        "cached_tokens": int(u.get("cached_tokens", 0) or 0),
        "thinking_tokens": int(u.get("thinking_tokens", 0) or 0),
    }


def _build_request(provider: str, model: str, system: str, prompt: str, key: str | None,
                   thinking_level: str, cache_write_opt_out: bool, roi_image_b64: str | None,
                   out_limit: int) -> tuple[str, dict[str, str], dict[str, Any]]:
    _, path, env_var = ENDPOINTS[provider]
    if provider != "local":
        key = key if key is not None else os.getenv(env_var)
        if not key:
            raise PlannerError("missing_key")
    headers = {"Content-Type": "application/json"}
    if provider == "gemini":
        if not SAFE_MODEL_ID.fullmatch(model):
            raise PlannerError("unsupported_model")
        if thinking_level not in THINKING_LEVELS:
            raise PlannerError("invalid_thinking_level")
        path = path.format(model=model)
        headers["x-goog-api-key"] = key or ""
        if cache_write_opt_out:
            headers["x-goog-cache-write-opt-out"] = "true"
        parts: list[dict[str, Any]] = [{"text": prompt}] + ([{"inlineData": {"mimeType": "image/png", "data": roi_image_b64}}] if roi_image_b64 else [])
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"maxOutputTokens": out_limit, "responseMimeType": "application/json", "thinkingConfig": {"thinkingLevel": thinking_level}},
        }
    elif provider == "anthropic":
        headers.update({"x-api-key": key or "", "anthropic-version": "2023-06-01"})
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}] + (
            [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": roi_image_b64}}] if roi_image_b64 else []
        )
        body = {"model": model, "system": system, "messages": [{"role": "user", "content": content}], "max_tokens": out_limit}
    elif provider == "openai":
        headers["Authorization"] = f"Bearer {key}"
        inp: Any = prompt if not roi_image_b64 else [{"role": "user", "content": [{"type": "input_text", "text": prompt}, {"type": "input_image", "image_url": f"data:image/png;base64,{roi_image_b64}"}]}]
        body = {"model": model, "instructions": system, "input": inp, "max_output_tokens": out_limit, "store": False}
    else:
        u_content: Any = prompt if not roi_image_b64 else [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{roi_image_b64}"}}]
        body = {"model": model, "stream": False, "max_tokens": out_limit, "messages": [{"role": "system", "content": system}, {"role": "user", "content": u_content}]}
    return path, headers, body


def call_provider(
    provider: str, model: str, system: str, prompt: str, *, key: str | None = None,
    thinking_level: str = "LOW", cache_write_opt_out: bool = False,
    roi_image_b64: str | None = None, max_output_tokens: int = 512,
    local_port: int | None = None, ledger: SpendLedger | None = None,
) -> tuple[str, dict[str, Any]]:
    """Single-shot HTTP call (no redirects, no retries, timeout=30s)."""
    if provider not in ENDPOINTS:
        raise PlannerError(f"unsupported_provider:{provider}")
    host, _, _ = ENDPOINTS[provider]
    out_limit = int(max_output_tokens)
    path, headers, body = _build_request(provider, model, system, prompt, key, thinking_level, cache_write_opt_out, roi_image_b64, out_limit)
    rid = None
    if ledger is not None:
        # Reserve conservatively, including envelope and non-ASCII bytes.
        est_in = len(system.encode()) + len(prompt.encode()) + 128 + (len(roi_image_b64) if roi_image_b64 else 0)
        rid = ledger.reserve("local" if provider == "local" else model, est_in, out_limit, cache_write_opt_out=cache_write_opt_out)
    conn = http.client.HTTPConnection("127.0.0.1", int(local_port or 8080), timeout=30) if provider == "local" else http.client.HTTPSConnection(host, timeout=30)
    committed = sent = False
    try:
        sent = True
        conn.request("POST", path, json.dumps(body).encode("utf-8"), headers)
        resp = conn.getresponse()
        if resp.status != 200:
            raise PlannerError(f"http_{resp.status}")
        data = resp.read(65537)
        if len(data) > 65536:
            raise PlannerError("oversized_response")
        text, usage = _parse_response(provider, json.loads(data))
        if ledger is not None and rid is not None:
            ledger.commit(rid, input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
                          cached_tokens=usage["cached_tokens"], thinking_tokens=usage["thinking_tokens"],
                          cache_write_opt_out=cache_write_opt_out)
            committed = True
        return text, usage
    except TimeoutError:
        if ledger is not None and rid is not None and not committed:
            ledger.release(rid, billed_on_timeout=True)
            committed = True
        raise
    except PlannerError:
        raise
    except (KeyError, TypeError, ValueError, OSError, http.client.HTTPException) as exc:
        raise PlannerError("invalid_provider_response") from exc
    finally:
        if ledger is not None and rid is not None and not committed:
            ledger.release(rid, billed_on_timeout=sent)
        conn.close()


class DripFeedRouter:
    """R0-R4 cascade router exploiting prefix caching and Jan 12 opt-out."""

    def __init__(
        self, *, provider: str = "gemini", api_key: str | None = None,
        r1_local_port: int | None = None, r1_model: str = "local",
        r2_model: str = "gemini-3.5-flash-lite", r3_model: str = "gemini-helium",
        r4_model: str = "gemini-4-neon", ledger: SpendLedger | None = None,
        transport_fn: Callable[..., tuple[str, dict[str, Any]]] | None = None,
        allow_promotion: bool = True,
    ) -> None:
        self.provider, self.api_key = provider, api_key
        self.r1_local_port, self.r1_model = r1_local_port, r1_model
        self.r2_model, self.r3_model, self.r4_model = r2_model, r3_model, r4_model
        self.ledger, self.transport_fn = ledger, transport_fn
        self.allow_promotion = allow_promotion

    def select_rung(
        self, packet: PromptPacket, *, prior_failures: int = 0,
        complexity_hint: str = "normal", privacy_mode: str = "hybrid",
    ) -> tuple[str, str, str, bool]:
        if privacy_mode == "local_only":
            return ("R1", self.r1_model, "MINIMAL", False)
        if prior_failures >= 2 or complexity_hint == "hard":
            return ("R4", self.r4_model, "MEDIUM", True)
        if packet.roi_crop_needed or complexity_hint == "multi_step" or prior_failures == 1:
            return ("R3", self.r3_model, "LOW", False)
        return ("R1", self.r1_model, "MINIMAL", False) if self.r1_local_port is not None else ("R2", self.r2_model, "MINIMAL", False)

    def _invoke(self, rung: str, model: str, thinking: str, opt_out: bool,
                system: str, prompt: str, roi_b64: str | None) -> tuple[str, dict[str, Any]]:
        prov = "local" if rung == "R1" else self.provider
        if prov == "local" and self.r1_local_port is None and self.transport_fn is None:
            raise PlannerError("local_endpoint_unavailable")
        fn = self.transport_fn or call_provider
        if model == "gemini-3.8-flash" and thinking == "MINIMAL":
            thinking = "LOW"
        return fn(prov, model, system, prompt, key=self.api_key, thinking_level=thinking,
                  cache_write_opt_out=opt_out, roi_image_b64=roi_b64,
                  local_port=self.r1_local_port, ledger=self.ledger)

    def plan(
        self, packet: PromptPacket, *, roi_image_b64: str | None = None,
        prior_failures: int = 0, complexity_hint: str = "normal", privacy_mode: str = "hybrid",
    ) -> MicroPlan:
        rung, model, thinking, opt_out = self.select_rung(
            packet, prior_failures=prior_failures, complexity_hint=complexity_hint, privacy_mode=privacy_mode
        )
        eff_roi = None if privacy_mode in ("local_only", "text_only") else roi_image_b64
        user_prompt = f"{packet.goal_anchor}\n{packet.dynamic_payload}"
        try:
            raw, usage = self._invoke(rung, model, thinking, opt_out, packet.static_prefix, user_prompt, eff_roi)
            meta = _decode_plan_obj(raw)
            steps = parse_micro_plan(raw)
            if len(steps) == 1 and steps[0].action in ("ask", "skip") and self.allow_promotion and rung in _NEXT_RUNG and privacy_mode != "local_only":
                raise PlannerError("abstain_promote")
        except BudgetExceeded:
            raise
        except (PlannerError, ValueError):
            if not self.allow_promotion or rung not in _NEXT_RUNG or privacy_mode == "local_only":
                raise
            rung = _NEXT_RUNG[rung]
            model, thinking, opt_out = {"R2": (self.r2_model, "MINIMAL", False), "R3": (self.r3_model, "LOW", False)}[rung]
            raw, usage = self._invoke(rung, model, thinking, opt_out, packet.static_prefix, user_prompt, eff_roi)
            meta, steps = _decode_plan_obj(raw), parse_micro_plan(raw)
        code = str(meta.get("rationale_code", "OK"))
        return MicroPlan(tuple(steps), rung, model, code if _SAFE_CODE.fullmatch(code) else "OK", bool(meta.get("escalate_hint", False)), dict(usage))
