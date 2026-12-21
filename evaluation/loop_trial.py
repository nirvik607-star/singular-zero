"""Compare upstream outer loops with synthetic screens and no desktop authority."""
import argparse
import asyncio
from dataclasses import asdict, dataclass, replace
import json
import subprocess
from statistics import median
from math import ceil
from time import monotonic, perf_counter_ns
from types import SimpleNamespace as Box

from zero_core.proposals import ADAPTERS, read, render
from zero_core.revisions import Revisions, Revoked
from zero_core.upstream import jump_loop as jump, localdive_loop as dive
from .cases import CASES, scene


@dataclass(frozen=True)
class Report:
    native: str
    outcome: str
    recorded: int
    proposals: int


# Independent expected state, separate from the stubbed planner's commands.
EXPECT = {
    "steady": "observed", "cover_return": "stale", "reused_id": "stale",
    "cancel": "stopped", "takeover": "stopped", "corrected": "stale",
    "no_change": "unverified", "wrong_change": "unverified",
    "lost_evidence": "unverified", "unknown_tool": "invalid",
    "false_done": "unverified", "disabled": "disabled",
    "two_turns": "observed", "new_dialog": "stale", "queued": "stale",
}


class Fixture:
    def __init__(self, case, adapter, model=None):
        self.case = case
        self.model = model
        self.adapter = adapter
        self.multi = case in ("two_turns", "new_dialog", "queued")
        self.view = (scene("Bring up the audio tools and enable the meter.",
                           [(8, "button", "Audio tools"), (4, "button", "Settings")])
                     if self.multi else CASES["browser"][0])
        self.goal = self.view.goal
        self.revisions = Revisions(self.view)
        self.events = []
        self.proposals = 0
        self.block = None
        self.changed = False
        self.evidence = True
        self.ticket = None

    def show(self, view):
        self.view = view
        self.revisions.publish(view)

    def propose(self):
        """Either replay, or ask a supplied model on a fresh invented view."""
        if self.revisions.stopped:
            self.block = "disabled" if self.case == "disabled" else "stopped"
            raise dive.StoppedError()
        if self.block:
            raise dive.StoppedError()
        if self.model is not None and self.check():
            # Stop by observation. No extra model call to manufacture a verdict.
            return ["done"]
        self.proposals += 1
        self.ticket, view = self.revisions.begin()
        if self.model is not None:
            try:
                raw = self.model(*render(self.adapter, view))
            except (OSError, ValueError, subprocess.SubprocessError):
                self.block = "provider_error"
                return ["done"]
            try:
                verb, target = read(raw, self.ticket.snapshot, view)
            except ValueError:
                self.block = "invalid"
                return ["done"]
            if verb != "activate":
                self.block = "abstained" if verb in ("ask", "skip") else "wrong"
                return ["done"]
            return [target]
        if not self.events:
            if self.case in ("cancel", "takeover"):
                self.revisions.stop()
            elif self.case == "cover_return":
                original = self.view
                self.show(CASES["reordered"][0])
                self.show(original)
            elif self.case == "reused_id":
                self.show(CASES["reordered"][0])
            elif self.case == "corrected":
                self.show(replace(self.view, goal="Wait, just show me how."))
            elif self.case == "unknown_tool":
                return ["unknown"]
            elif self.case == "false_done":
                return ["done"]
            return [8, 4] if self.case == "queued" else [8]
        if self.multi and len(self.events) == 1:
            if self.case == "new_dialog":
                self.show(scene(self.goal, [(4, "button", "Submit")], seq=3))
            return [4]
        return ["done"]

    def record(self, target):
        # Consume only the original intent ticket. Never rebind a queued call
        # to the latest screen just because an element has the same number.
        raw = json.dumps({"action": "activate", "target": target})
        try:
            self.revisions.consume(self.ticket, raw)
        except Revoked as exc:
            self.block = str(exc)
            return
        except ValueError:
            self.block = "invalid"
            return
        self.events.append(target)
        before = self.view.binding()
        if self.case == "lost_evidence":
            self.evidence = False
        elif self.case == "wrong_change" or (len(self.events) == 1 and target != 8):
            page = "Settings" if self.multi else "Downloads"
            self.show(scene(self.goal, [(2, "heading", page)], seq=2))
            if self.model is not None:
                self.block = "wrong"
        elif self.case == "no_change":
            pass
        elif self.multi and len(self.events) == 1:
            self.show(scene(self.goal, [(8, "button", "Close panel"), (4, "button", "Meter")], seq=2))
        elif self.multi and target != 4:
            self.show(scene(self.goal, [(2, "heading", "Panel closed")], seq=3))
            self.block = "wrong"
        else:
            label = "Meter enabled" if self.multi else "Browsing history"
            self.show(scene(self.goal, [(1, "heading", label)], seq=len(self.events)+1))
        self.changed = self.view.binding() != before

    def check(self):
        if not self.evidence:
            return None
        expected = "Meter enabled" if self.multi else "Browsing history"
        return any(el.get("role") == "heading" and el.get("label") == expected
                   for el in self.view.table().elements.values())

    def report(self, native):
        outcome = self.block or ("observed" if self.events and self.check() else "unverified")
        return Report(native, outcome, len(self.events), self.proposals)


def noop(*args, **kwargs):
    pass


async def quiet(*args):
    pass


class LocalTrial(dive.OuterLoop):
    """Run AgentLoop.run with vision disabled and an in-memory executor."""
    def __init__(self, fixture):
        self.f = fixture
        self.windows = Box(target=lambda: None)
        self.screen = Box(capture=lambda: Box(image=self.f.view))
        self.stop = Box(reset=noop, wait=noop, check=self.check, during=lambda fn: fn())
        self.executor = Box(step=0)
        self.brain = Box(step=self.reply)
        self.bus = Box(emit=noop)
        self.overlay = None
        self.max_side = 800
        self.vision = False
        self.lookahead = 2
        self.instructions = ""

    def check(self):
        if self.f.block:
            raise dive.StoppedError()

    def reply(self, messages, schemas):
        calls = [{"action": "done", "summary": "claimed"} if t == "done"
                 else {"action": "click", "target": str(t)} for t in self.f.propose()]
        return Box(content=json.dumps(calls), tool_calls=[])

    def _execute_proven(self, call):
        value = call.arguments["target"]
        self.f.record(int(value) if value.isdecimal() else value)
        ok = not self.f.block and self.f.changed and self.f.evidence
        return Box(ok=ok, changed=self.f.changed, reason="no proof", error="no proof",
                   summary="screen changed", code="unverified", fix="")

    def _end(self, result):
        return result

    def _give_up(self, exc, step):
        return dive.failure(exc, step)

    _record_failure = _emit_action = noop


class JumpTrial(jump.OuterLoop):
    """Run Freefall's _run with a scripted turn and deterministic verifier."""
    def __init__(self, fixture):
        self.f = fixture
        self.cfg = Box(max_turns=3, max_seconds=200, early_done_threshold=None, guide=False,
                       verify_done=True, done_threshold=.9, dry_run=False)
        self.clock = Box(now=monotonic)
        self.tasks = Box(active=lambda: True)
        self.ring = Box(wait_first=self.first, newest=lambda: self.f.view, changes=0)
        self.transcript, self.feedback, self.timings, self._watchers = [], [], [], []
        self.killswitch = Box(stopped=False, reason="")
        self.interrupted = asyncio.Event()
        self.executor = Box(release_all=lambda: [])
        self._turn_mutated = self._ever_mutated = self._verify_held = False
        self._last_mutating_cmd = self._done_summary = None
        self._prev_actions, self._repeat_streak = [], 0
        self._void = None
        self._refused_turn = self._stroke_capped = False

    async def first(self, timeout):
        return self.f.view

    async def _turn(self, turn):
        try:
            target = self.f.propose()[0]
        except dive.StoppedError:
            self.killswitch.stopped = True
            return 0, True
        if self.f.block:
            self.killswitch.stopped = True
            return 0, True
        if target == "done":
            self._done_summary = "claimed"
            return 0, False
        self.f.record(target)
        if self.f.block:
            self.killswitch.stopped = True
            return 0, True
        self._turn_mutated = self._ever_mutated = True
        self._last_mutating_cmd = "click"
        self._turn_actions.append(f"click {target}")
        self.ring.changes += int(self.f.changed)
        return 1, False

    async def _settle(self):
        # No changed-UI claim can substitute for a positive verifier.
        return False

    async def _verify_done(self, summary):
        verdict = self.f.check()
        return None if verdict is None else float(verdict)

    ground_target = _wait_frames = _let_go_before_exit = quiet
    print = _log = noop


def run_trial(adapter, case, model=None):
    if adapter not in ADAPTERS or case not in EXPECT or (case == "queued" and adapter != "localdive"):
        raise ValueError("unsupported comparison")
    f = Fixture(case, adapter, model)
    if case == "disabled":
        f.revisions.stop()
    elif model is not None and case not in ("steady", "two_turns"):
        raise ValueError("only scripted comparisons can inject disturbances")
    if adapter == "jump":
        result = asyncio.run(JumpTrial(f)._run(f.goal))
        if result.status == "error":
            raise RuntimeError(result.error)
        return f.report(result.status)
    result = LocalTrial(f).run(f.goal, max_steps=3)
    return f.report(result.code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", help="local llama-completion executable")
    parser.add_argument("--model", help="local GGUF file")
    args = parser.parse_args()
    model = None
    if args.exe or args.model:
        if not (args.exe and args.model):
            parser.error("provide both --exe and --model")
        from .compare import local
        def model(system, prompt):
            return local(args.exe, args.model, system, prompt)
    failed = 0
    for adapter in ADAPTERS:
        elapsed = []
        failures = 0
        for case, expected in EXPECT.items():
            if model and case not in ("steady", "two_turns"):
                continue
            if case == "queued" and adapter == "jump":
                continue
            start = perf_counter_ns()
            report = run_trial(adapter, case, model)
            elapsed.append((perf_counter_ns()-start)/1e6)
            failures += report.outcome != expected
            print(json.dumps(dict(adapter=adapter, case=case, source="local" if model else "replay",
                                  elapsed_ms=round(elapsed[-1], 3), **asdict(report))), flush=True)
            if report.outcome == "provider_error":
                return 1
        failed += failures
        print(json.dumps(dict(adapter=adapter, n=len(elapsed), failures=failures,
                              p50_ms=round(median(elapsed), 3),
                              p95_ms=round(sorted(elapsed)[ceil(.95*len(elapsed))-1], 3))))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
