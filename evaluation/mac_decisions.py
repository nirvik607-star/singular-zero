"""Dylan's read-only stale decision fixture. Only test callbacks, no desktop executor."""
from typing import Callable, Any
from macos.scenes import Scene, Proposal, DecisionResult, SceneError, StaleScene, check_proposal
from zero_core.revisions import Revisions

def decide_and_act(observe: Callable[[], Scene], propose: Callable[[Scene], Proposal],
                   act: Callable[[Proposal], Any], *, max_rereads: int = 1) -> DecisionResult:
    """Ask a model about a scene, then act only if a fresh read still matches.

    A change during the model call makes the proposal stale. With rereads left
    the scene is read again and the model is asked again on the new evidence.
    Otherwise the result is ``stale`` and ``act`` is never called.
    """
    if type(max_rereads) is not int or max_rereads < 0:
        raise ValueError("max_rereads must be a non-negative integer")
    rereads = 0
    while True:
        before = observe()
        rev = Revisions(before)
        ticket, _ = rev.begin()
        proposal = propose(before)
        current = observe()
        if current.binding != before.binding:
            if rereads < max_rereads:
                rereads += 1
                continue
            return DecisionResult("stale", False, rereads, before, current, proposal,
                                  "screen changed while the model was deciding")
        try:
            check_proposal(current, proposal)
        except StaleScene as exc:
            if rereads < max_rereads:
                rereads += 1
                continue
            return DecisionResult("stale", False, rereads, before, current, proposal, str(exc))
        except SceneError as exc:
            return DecisionResult("rejected", False, rereads, before, current, proposal, str(exc))
        rev.consume_step(ticket)
        act(proposal)
        return DecisionResult("acted", True, rereads, before, current, proposal)
