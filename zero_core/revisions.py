"""Single-owner revision tracking with window and intent epoch binding."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .proposals import read


@dataclass(frozen=True)
class Ticket:
    revision: int
    snapshot: str
    window_id: str = ""
    intent_epoch: int = 0


class Revoked(ValueError):
    pass


def _is_obs(obj: Any) -> bool:
    return callable(getattr(obj, "table", None))


def _snap(obs: Any) -> str:
    if callable(getattr(obs, "binding", None)):
        return obs.binding()
    if hasattr(obs, "content_hash"):
        return str(obs.content_hash)
    raise ValueError("unsupported observation")


class Revisions:
    """Serialize events and consumption on one owner thread.

    Publish every observed transition, even a cover and reveal with identical
    final content. A missing observation event cannot be detected here.
    """

    def __init__(self, observation: Any) -> None:
        self.revision = 0
        self.stopped = False
        self.intent_epoch = 1
        self.window_id = ""
        self._pending: Ticket | None = None
        self._current: Any = None
        self.publish(observation)

    def publish(self, observation: Any) -> None:
        self.revision += 1
        self._pending = self._current = None
        view = deepcopy(observation)
        view.table() if _is_obs(view) else _snap(view)
        self._current = view
        wid = getattr(view, "window_id", "")
        self.window_id = wid if isinstance(wid, str) else ""

    def advance_intent(self) -> int:
        """Invalidate pending tickets on user correction or new utterance."""
        self.intent_epoch += 1
        self.revision += 1
        self._pending = None
        return self.intent_epoch

    def stop(self) -> None:
        self.stopped = True
        self.revision += 1
        self._pending = None

    def begin(self) -> tuple[Ticket, Any]:
        if self.stopped or self._current is None:
            raise Revoked("stopped" if self.stopped else "unavailable")
        self._pending = Ticket(self.revision, _snap(self._current), self.window_id, self.intent_epoch)
        return self._pending, deepcopy(self._current)

    def check_ticket(self, ticket: Ticket, *, target_window_id: str | None = None) -> None:
        if self.stopped:
            raise Revoked("stopped")
        if (self._pending is None or ticket is not self._pending
                or ticket.revision != self.revision or ticket.intent_epoch != self.intent_epoch):
            raise Revoked("stale")
        if target_window_id is not None and ticket.window_id and target_window_id != ticket.window_id:
            raise Revoked("STALE_REF_CROSS_WINDOW")

    def consume(self, ticket: Ticket, raw: str) -> Any:
        self.check_ticket(ticket)
        self._pending = None
        if _is_obs(self._current):
            return read(raw, ticket.snapshot, self._current)
        if ticket.snapshot != _snap(self._current):
            raise Revoked("stale")
        return raw

    def consume_step(self, ticket: Ticket, *, target_window_id: str | None = None, keep_open: bool = False) -> None:
        self.check_ticket(ticket, target_window_id=target_window_id)
        if not keep_open:
            self._pending = None
