"""Budget ledger, Dec 2026 model pricing cliffs, and pre-request reservations."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
import threading
import time
from typing import Any, Callable
import uuid

_JAN1_2027, _JAN12_2027 = date(2027, 1, 1), date(2027, 1, 12)
MODEL_PRICING: dict[str, dict[str, Any]] = {
    "gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50, "cached_read": 0.03, "cache_write_mult": 1.0, "cache_write_effective": None, "family": "gemini-3", "cliffs": ()},
    "gemini-helium": {"input": 1.50, "output": 7.50, "cached_read": 0.075, "cache_write_mult": 1.25, "cache_write_effective": _JAN12_2027, "family": "gemini-4", "cliffs": ()},
    "gemini-4-neon": {"input": 3.00, "output": 15.00, "cached_read": 0.15, "cache_write_mult": 1.25, "cache_write_effective": _JAN12_2027, "family": "gemini-4", "cliffs": ()},
    "gemini-3.8-flash": {"input": 0.75, "output": 3.75, "cached_read": 0.075, "cache_write_mult": 1.0, "cache_write_effective": None, "family": "gemini-3", "cliffs": ((_JAN1_2027, {"input": 1.50, "output": 7.50, "cached_read": 0.15}),)},
    "local": {"input": 0.0, "output": 0.0, "cached_read": 0.0, "cache_write_mult": 1.0, "cache_write_effective": None, "family": "local", "cliffs": ()},
}

class BudgetExceeded(RuntimeError):
    """Raised before a billable call when reservation exceeds effective cap."""

@dataclass(frozen=True)
class UsageRecord:
    model: str; input_tokens: int; cached_tokens: int; output_tokens: int
    thinking_tokens: int; cost_usd: float; cache_write_opt_out: bool = False

def register_model(
    model: str, *, input: float, output: float, cached_read: float = 0.0,
    cache_write_mult: float = 1.0, cache_write_effective: date | None = None,
    family: str = "custom", cliffs: tuple[tuple[date, dict[str, float]], ...] = (),
) -> None:
    MODEL_PRICING[model] = {
        "input": float(input), "output": float(output), "cached_read": float(cached_read),
        "cache_write_mult": float(cache_write_mult), "cache_write_effective": cache_write_effective,
        "family": family, "cliffs": cliffs,
    }

def _rates_at(model: str, at_date: date) -> dict[str, Any]:
    if model not in MODEL_PRICING:
        raise KeyError(f"unknown_model:{model}")
    spec = MODEL_PRICING[model]
    rates = {k: spec[k] for k in ("input", "output", "cached_read", "cache_write_mult", "cache_write_effective")}
    for effective, overrides in sorted(spec.get("cliffs", ()), key=lambda item: item[0]):
        if at_date >= effective:
            rates.update(overrides)
    return rates

def estimate_cost(
    model: str, *, input_tokens: int, output_tokens: int, cached_tokens: int = 0,
    cache_write_opt_out: bool = False, at_date: date | None = None,
) -> float:
    """Compute USD cost; output_tokens already includes thinking tokens when billed together."""
    day = at_date or datetime.now(timezone.utc).date()
    rates = _rates_at(model, day)
    inp, out = max(0, int(input_tokens)), max(0, int(output_tokens))
    cached = min(inp, max(0, int(cached_tokens)))
    eff = rates["cache_write_effective"]
    write_mult = rates["cache_write_mult"] if (not cache_write_opt_out and eff is not None and day >= eff) else 1.0
    return ((inp - cached) * rates["input"] * write_mult + cached * rates["cached_read"] + out * rates["output"]) / 1_000_000.0

class SpendLedger:
    """Thread-safe pre-request reservation ledger with safety buffer and max_retries=0."""
    def __init__(
        self, cap_usd: float = 5.0, *, safety_buffer: float = 0.20,
        max_retries: int = 0, allow_retries: bool = False,
        now_utc: Callable[[], datetime] | None = None,
    ) -> None:
        if not math.isfinite(cap_usd) or cap_usd < 0 or not (0.0 <= safety_buffer < 1.0):
            raise ValueError("invalid budget parameters")
        if max_retries != 0 and not allow_retries:
            raise ValueError("max_retries must be 0")
        self.cap_usd, self.safety_buffer = float(cap_usd), float(safety_buffer)
        self.effective_cap_usd = self.cap_usd * (1.0 - self.safety_buffer)
        self.max_retries = max_retries
        self._now_utc = now_utc or (lambda: datetime.now(timezone.utc))
        self._start_mono = time.monotonic()
        self._lock = threading.Lock()
        self._reservations: dict[str, tuple[str, float, bool]] = {}
        self._records: list[UsageRecord] = []
        self.spent_usd = 0.0

    @property
    def reserved_usd(self) -> float:
        with self._lock:
            return sum(item[1] for item in self._reservations.values())

    def estimate_cost(
        self, model: str, *, input_tokens: int, output_tokens: int, cached_tokens: int = 0,
        cache_write_opt_out: bool = False, at_date: date | None = None,
    ) -> float:
        return estimate_cost(
            model, input_tokens=input_tokens, output_tokens=output_tokens,
            cached_tokens=cached_tokens, cache_write_opt_out=cache_write_opt_out,
            at_date=at_date or self._now_utc().date(),
        )

    def reserve(self, model: str, est_input_tokens: int, max_output_tokens: int, *, cache_write_opt_out: bool = False) -> str:
        est = self.estimate_cost(model, input_tokens=est_input_tokens, output_tokens=max_output_tokens, cache_write_opt_out=cache_write_opt_out)
        with self._lock:
            reserved = sum(item[1] for item in self._reservations.values())
            if self.spent_usd + reserved + est > self.effective_cap_usd + 1e-12:
                raise BudgetExceeded(f"budget_exceeded:{self.spent_usd + reserved + est:.6f}>{self.effective_cap_usd:.6f}")
            rid = uuid.uuid4().hex[:12]
            self._reservations[rid] = (model, est, cache_write_opt_out)
            return rid

    def commit(
        self, reservation_id: str, *, input_tokens: int, output_tokens: int,
        cached_tokens: int = 0, thinking_tokens: int = 0, cache_write_opt_out: bool | None = None,
    ) -> UsageRecord:
        with self._lock:
            model, _, reserved_opt_out = self._reservations.pop(reservation_id)
            opt_out = reserved_opt_out if cache_write_opt_out is None else cache_write_opt_out
            cost = self.estimate_cost(model, input_tokens=input_tokens, output_tokens=output_tokens, cached_tokens=cached_tokens, cache_write_opt_out=opt_out)
            rec = UsageRecord(model, input_tokens, cached_tokens, output_tokens, thinking_tokens, cost, opt_out)
            self._records.append(rec)
            self.spent_usd += cost
            return rec

    def release(self, reservation_id: str, *, billed_on_timeout: bool = False) -> None:
        with self._lock:
            item = self._reservations.pop(reservation_id, None)
            if item and billed_on_timeout:
                model, est, opt_out = item
                self._records.append(UsageRecord(model, 0, 0, 0, 0, est, opt_out))
                self.spent_usd += est

    def summary(self) -> dict[str, Any]:
        with self._lock:
            reserved = sum(item[1] for item in self._reservations.values())
            inp = sum(r.input_tokens for r in self._records)
            cached = sum(r.cached_tokens for r in self._records)
            elapsed_hr = (time.monotonic() - self._start_mono) / 3600.0
            return {
                "spent_usd": self.spent_usd,
                "reserved_usd": reserved,
                "remaining_usd": max(0.0, self.effective_cap_usd - self.spent_usd - reserved),
                "effective_cap_usd": self.effective_cap_usd,
                "calls": len(self._records),
                "total_input_tokens": inp,
                "total_cached_tokens": cached,
                "cache_hit_ratio": (cached / inp) if inp else 0.0,
                "total_output_tokens": sum(r.output_tokens for r in self._records),
                "burn_rate_usd_per_hr": (self.spent_usd / elapsed_hr) if elapsed_hr > 0 and self.spent_usd > 0 else 0.0,
            }
