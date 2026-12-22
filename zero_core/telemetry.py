"""Content-free categorical JSONL diagnostic telemetry log."""
from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
from typing import Any

ALLOWED_KEYS = frozenset({
    "utc", "session_id", "turn_id", "event", "rung", "provider", "model",
    "t0_t1_ms", "t0_t2_ms", "t0_t3_ms", "elapsed_ms",
    "input_tokens", "cached_tokens", "output_tokens", "thinking_tokens",
    "cost_usd", "outcome", "failure_code", "steps_planned", "steps_executed",
    "provenance_tag",
})

FAILURE_CODES = frozenset({
    "NONE", "OBS_SPARSE", "STALE_REF", "STALE_REF_CROSS_WINDOW",
    "PLAN_MISS", "GROUND_MISS", "EXEC_FAIL", "VERIFY_FAIL",
    "COLD_START", "TAIL_LATENCY", "PROVDOM_BLOCKED", "BUDGET_CAPPED",
    "USER_STOP", "USER_TAKEOVER", "SKILL_STALE",
})

_SAFE_STR = re.compile(r"^[A-Za-z0-9_.:/+\[\]-]{0,64}$")
_SECRET_HINT = re.compile(r"(AIza|sk-|ghp_|xox[baprs]-|AKIA|Bearer)")


def _validate(key: str, value: Any) -> Any:
    if key not in ALLOWED_KEYS:
        raise ValueError(f"disallowed_key:{key}")
    if isinstance(value, bool):
        raise ValueError(f"invalid_type:{key}")
    if isinstance(value, str):
        if len(value) > 64 or not _SAFE_STR.fullmatch(value) or _SECRET_HINT.search(value):
            raise ValueError(f"unsafe_string:{key}")
        if key == "failure_code" and value not in FAILURE_CODES:
            raise ValueError(f"invalid_failure_code:{value}")
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError(f"non_finite:{key}")
        return value
    raise ValueError(f"invalid_type:{key}")


class TelemetryLog:
    """In-memory ring buffer (optional JSONL sink) refusing freeform text or secrets."""

    def __init__(self, path: str | Path | None = None, *, maxlen: int = 1024) -> None:
        self._path = Path(path) if path is not None else None
        self._buf: deque[dict[str, Any]] = deque(maxlen=maxlen)

    def record(self, **fields: Any) -> dict[str, Any]:
        clean = {k: _validate(k, v) for k, v in fields.items()}
        clean.setdefault("utc", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        self._buf.append(clean)
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(clean, separators=(",", ":")) + "\n")
        return clean

    def entries(self) -> list[dict[str, Any]]:
        return list(self._buf)

    def cluster_failures(self) -> dict[str, int]:
        counts = Counter(
            e["failure_code"] for e in self._buf
            if e.get("failure_code") and e["failure_code"] != "NONE"
        )
        return dict(counts)

    def latency_stats(self, field: str = "t0_t1_ms") -> dict[str, Any]:
        if field not in ALLOWED_KEYS:
            raise ValueError(f"disallowed_key:{field}")
        vals = sorted(
            float(e[field]) for e in self._buf
            if isinstance(e.get(field), (int, float)) and not isinstance(e.get(field), bool)
        )
        failures = sum(
            1 for e in self._buf
            if e.get("failure_code") and e["failure_code"] != "NONE"
        )
        if not vals:
            return {"n": 0, "p50": 0.0, "p95": 0.0, "failures": failures}
        idx95 = max(0, math.ceil(0.95 * len(vals)) - 1)
        return {"n": len(vals), "p50": float(statistics.median(vals)), "p95": vals[idx95], "failures": failures}
