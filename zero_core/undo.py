"""Bounded LIFO local Undo Ledger (<100 ms, $0 cloud tokens)."""
from __future__ import annotations

from collections import deque
import copy
from dataclasses import dataclass
import time
from typing import Any, Callable
import uuid

UNDO_KINDS = frozenset({"draft_text", "window_geometry", "tab_focus", "connector"})


@dataclass(frozen=True)
class UndoToken:
    token_id: str; kind: str; target_ref: str
    before_state: dict[str, Any]; created_monotonic: float; reversible: bool = True

@dataclass(frozen=True)
class UndoResult:
    ok: bool; token_id: str; kind: str; elapsed_ms: float; verified: bool; reason: str = ""

class UndoLedger:
    """Bounded stack of reversible local pre-action snapshots."""
    def __init__(self, maxlen: int = 32) -> None: self._stack: deque[UndoToken] = deque(maxlen=maxlen)
    def __len__(self) -> int: return len(self._stack)
    def peek(self) -> UndoToken | None: return self._stack[-1] if self._stack else None
    def clear(self) -> None: self._stack.clear()

    def record(
        self,
        kind: str,
        target_ref: str,
        before_state: dict[str, Any],
        *,
        reversible: bool = True,
    ) -> UndoToken:
        if kind not in UNDO_KINDS:
            raise ValueError(f"invalid_undo_kind:{kind}")
        token = UndoToken(
            token_id=uuid.uuid4().hex[:12],
            kind=kind,
            target_ref=target_ref,
            before_state=copy.deepcopy(before_state),
            created_monotonic=time.monotonic(),
            reversible=reversible,
        )
        self._stack.append(token)
        return token

    def undo_last(
        self,
        apply_fn: Callable[[UndoToken], bool],
        verify_fn: Callable[[UndoToken], bool] | None = None,
    ) -> UndoResult:
        if not self._stack:
            return UndoResult(False, "", "", 0.0, False, "empty")
        t0 = time.perf_counter()
        token = self._stack.pop()
        if not token.reversible:
            return UndoResult(False, token.token_id, token.kind, (time.perf_counter() - t0) * 1000.0, False, "irreversible")
        applied = bool(apply_fn(token))
        if not applied:
            return UndoResult(False, token.token_id, token.kind, (time.perf_counter() - t0) * 1000.0, False, "apply_failed")
        if verify_fn is None:
            return UndoResult(True, token.token_id, token.kind, (time.perf_counter() - t0) * 1000.0, False, "")
        verified = bool(verify_fn(token))
        return UndoResult(verified, token.token_id, token.kind, (time.perf_counter() - t0) * 1000.0, verified, "" if verified else "verify_failed")
