"""Single-owner revision tracking for the comparison. No native handles or actions."""
from copy import deepcopy
from dataclasses import dataclass
from .proposals import read


@dataclass(frozen=True)
class Ticket:
    revision: int
    snapshot: str


class Revoked(ValueError):
    pass


class Revisions:
    """Serialize events and consumption on one owner thread.

    Publish every observed transition, even a cover and reveal with identical
    final content. A missing observation event cannot be detected here.
    """
    def __init__(self, observation):
        self.revision = 0
        self.stopped = False
        self.publish(observation)

    def publish(self, observation):
        self.revision += 1
        self._pending = None
        self._current = None
        view = deepcopy(observation)
        view.table()
        self._current = view

    def stop(self):
        self.stopped = True
        self.revision += 1
        self._pending = None

    def begin(self):
        if self.stopped or self._current is None:
            raise Revoked("stopped" if self.stopped else "unavailable")
        self._pending = Ticket(self.revision, self._current.binding())
        return self._pending, deepcopy(self._current)

    def consume(self, ticket, raw):
        if self.stopped:
            raise Revoked("stopped")
        if self._pending is None or ticket is not self._pending or ticket.revision != self.revision:
            raise Revoked("stale")
        self._pending = None
        return read(raw, ticket.snapshot, self._current)
