"""MIT. See LICENSE-jump-master.
nadkilani/jump-master 13159a7f0f3a4d2d9b0bdc71a60b3e6c83151cad
src/freefall/brain/loop.py. Extracted outer loop and helpers for synthetic trials.
The original UI, planner, transport, model verification and executor are absent.
Error reporting and verb aliases are restricted to this comparison.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

VERB_ALIASES = {"write": "type"}


def error_text(exc, limit=0):
    return type(exc).__name__


def unreadable_reply(exc):
    return False


def _no_frames_error(platform):
    return "no fixture"


def _types_text(acts: list[str]) -> bool:
    """True when one of a turn's action lines, as written, types text: `type`,
    its alias `write`, or `type #N` on an element."""
    verbs = (a.split(maxsplit=1)[0].lower() for a in acts if a.strip())
    return any(VERB_ALIASES.get(v, v) in ("type", "el_type") for v in verbs)

@dataclass
class RunResult:
    status: str  # done | asked | unverified | max_turns | timeout | stopped | stuck | error
    summary: str = ""
    turns: int = 0
    commands: int = 0
    timings: list = field(default_factory=list)
    error: str | None = None
    verified_p: float | None = None  # step_done probability when the model said done
    # status "unverified" because nothing could check the screen (no
    # verdict from step_done, or the app held its frames), not because the
    # check said the task is not done. The app reports it as finished.
    unchecked: bool = False
    # status "error": the provider's name ("openai:gpt-6-luna") when the model
    # call itself failed (bad key, rate limit, network, a reply that could not
    # be read); "" for any other failure.
    failed_model: str = ""


class OuterLoop:
    def _asked(self) -> bool:
        """This turn said something and did nothing else: no action, no wait,
        no pointing or inspecting, no done."""
        return "say" in self._turn_verbs and self._turn_verbs <= {"say", "note", "task"}

    def _answered_only(self) -> bool:
        """This run never acted on screen, and this turn wrote an answer card
        and finished with done (prompt.py: answer "...", then done)."""
        return (
            not self._ever_mutated
            and self._answered
            and self._turn_verbs <= {"answer", "el_answer", "say", "note", "task", "done"}
        )

    def _repeats(self, cmd: Command) -> bool:
        """Record an action line; True when it should not run: the last two
        turns ran these same actions and this turn is starting a third copy."""
        i = len(self._turn_actions)
        self._turn_actions.append(cmd.as_written)
        return self._repeat_streak >= 1 and self._turn_actions == self._prev_actions[: i + 1]

    def _stop_wins(self, result: RunResult) -> bool:
        """Esc twice (the kill switch) ends the run as stopped, whatever the
        turn, wait or check that was in flight would have reported. Checked
        after each wait of the run loop."""
        if not self.killswitch.stopped:
            return False
        result.status, result.summary = "stopped", self.killswitch.reason or "stopped"
        return True

    def _track_repeats(self, changes0: int | None) -> None:
        """After a turn: update the repeat streak, warn on the first repeat
        (a turn whose actions were all skipped is stuck: `_run` checks that
        before done). A repeat counts only when the screen did not change
        during the turn: the same click on a wizard's Next, or the same
        scroll down a page, that keeps changing the screen is making
        progress, not stuck."""
        acts = self._turn_actions
        if not acts:
            return  # a turn without actions (say, wait) neither repeats nor resets
        # Counted, not timed: a changed frame pushed during the turn can carry
        # the same clock reading as the turn's start where the clock is coarse.
        moved = changes0 is not None and getattr(self.ring, "changes", changes0) > changes0
        # Retyping the same text changes the screen each time (a field that appends): no progress.
        if acts == self._prev_actions and (not moved or _types_text(acts)):
            self._repeat_streak += 1
        else:
            self._repeat_streak = 0
        self._prev_actions = list(acts)
        if self._repeat_streak == 1:
            self.feedback.append(
                "You wrote exactly the same actions as last turn: " + "; ".join(acts) + ". They did not finish "
                "the task. Do something different, or say what is blocking you. The same actions again will be "
                "skipped."
            )
        elif (
            self._repeat_streak == 0
            and not moved
            and changes0 is not None
            and not self.cfg.dry_run
            and not self.cfg.guide
            and self._turn_mutated
            and not self.feedback
        ):
            zoomed = self._auto_zoom_miss(*self._turn_click_px) if self._turn_click_px is not None else False
            if zoomed:
                self.feedback.append(
                    "Your last action (" + "; ".join(acts) + ") did not visibly change the screen. "
                    "A zoomed crop around the click is attached; verify the exact target before retrying."
                )
            else:
                self.feedback.append(
                    "Your last action (" + "; ".join(acts) + ") did not visibly change the screen. "
                    "Verify whether the target was missed, disabled, covered, or already in that state before retrying."
                )

    async def _run(self, task: str) -> RunResult:
        self.task = task
        start = self.clock.now()
        if self.tasks.active() is None:
            if self.note_task_id is None:
                self.tasks.add(task, activate=True)
            else:
                # Another CLI job may have taken and released the active slot.
                self.tasks.activate(self.note_task_id)
        first = await self.ring.wait_first(timeout=5.0)
        if first is None:
            return RunResult("error", error=_no_frames_error(self.cfg.platform))
        utterance = self.transcript[-1] if self.transcript else task
        await self.ground_target(utterance, self.ring.newest() or first)
        result = RunResult("max_turns")
        turn = 0
        reread = False  # this turn was already planned again after an unreadable reply (#1060)
        while turn < self.cfg.max_turns:
            if self._stop_wins(result):
                break
            if self.clock.now() - start > self.cfg.max_seconds:
                result.status = "timeout"
                break
            if self.interrupted.is_set():
                await self._let_go_before_exit("interrupted")
                released = self.executor.release_all()
                if released:
                    self.print(f"released held input: {' '.join(e.describe() for e in released)}")
                self.print("interrupted: waiting for the user to be idle for 1.5 s")
                while self.user_idle and self.user_idle() < 1.5 and not self.killswitch.stopped:
                    await asyncio.sleep(0.1)
                self.interrupted.clear()
                self.feedback.append("The user interrupted; re-check the screen before acting.")
                # Check again from the top: Esc twice (or the time limit)
                # while the user was busy ends the run here, before a new turn
                # sends the screen to the model or to the step_done check.
                continue
            if (why := await self._wait_frames()) is not None:
                result.status, result.error = "error", f"the app stopped sending the screen: {why}"
                self.print(f"stopped: {result.error}")
                break
            turn += 1
            early = None
            if (
                self._turn_mutated
                and not self._refused_turn  # let the planner act on the refusal before judging completion
                and not self._stroke_capped  # a drawing cut at the stroke limit is not finished
                and self._void is None  # a reply that did not run to its end proves nothing
                and self.cfg.early_done_threshold is not None
                and self.decider is not None
                and not self.cfg.dry_run
            ):
                # Overlap: the planner starts on the same frame while step_done
                # judges it; the planner's commands wait for the answer.
                self._hold = asyncio.Event()
                early = asyncio.create_task(self._early_done())
            self._turn_mutated = False
            self._dispatched_this_turn = False
            self._answered = False
            self._inspected = self._showed = self._refused_turn = False
            self._void = None
            self._turn_strokes = self._stroke_points = 0
            self._stroke_capped = False
            self._turn_verbs = set()
            self._turn_actions, self._repeat_blocked = [], []
            self._turn_click_px = None
            changes0 = getattr(self.ring, "changes", None)
            self._model_failed = False
            self._turn_commands = 0
            turn_task = asyncio.create_task(self._turn(turn))
            if early is not None:
                try:
                    p = await early
                except BaseException:
                    turn_task.cancel()
                    await asyncio.gather(turn_task, return_exceptions=True)
                    raise
                complete = p is not None and p >= self.cfg.early_done_threshold
                if complete or self.killswitch.stopped or self.interrupted.is_set():
                    # Nothing of the planner turn has run yet (its lines wait
                    # for this answer).
                    turn_task.cancel()
                    await asyncio.gather(turn_task, return_exceptions=True)
                    self._hold = None
                    if self.killswitch.stopped or self.interrupted.is_set():
                        # A stop or takeover while the check ran: its verdict
                        # is about a screen the user has since acted on.
                        turn -= 1
                        continue
                    self._log("early_done", turn=turn, p=p)
                    result.status, result.verified_p = "done", p
                    result.summary = f"verified complete by step_done (p={p:.2f}) without another planner turn"
                    turn -= 1  # that planner turn was abandoned before it acted
                    break
                self._hold.set()
                self._hold = None
            try:
                n, stopped = await turn_task
            except Exception as exc:
                unreadable = self._model_failed and unreadable_reply(exc)
                if unreadable and not reread and self._turn_commands == 0 and not self.killswitch.stopped:
                    # Public #1060: the model server could not read the
                    # reply (Ollama's Qwen tool-call parser) and nothing of
                    # this turn ran, so planning it once more is safe. Once
                    # per turn; a second failure ends the run below.
                    reread = True
                    self.print(f"model reply unreadable ({error_text(exc, limit=200)}); planning this turn once more")
                    self._log("turn_retry", turn=turn, error=error_text(exc, limit=500))
                    self.feedback.append(
                        "Your last reply could not be read by the model server. Answer in plain command "
                        "lines only, one per line, with no XML or tool-call markup."
                    )
                    turn -= 1  # the same turn again
                    continue
                result.commands += self._turn_commands
                result.status, result.error = "error", error_text(exc)
                if unreadable and reread:
                    result.error = (
                        "the model server could not read the model's reply twice in a row, so the task "
                        f"stopped ({error_text(exc, limit=200)}). Try again, or pick another model."
                    )
                if self._model_failed:
                    result.failed_model = str(getattr(self.provider, "name", "") or "the model")[:80]
                break
            reread = False
            result.commands += n
            if self._stop_wins(result):  # also when a line stopped it after the stream ended
                break
            # A void reply (`_void_rest`) is never an answer, a question or
            # done: only part of it ran. The screen settles and the planner
            # gets another turn below.
            if (
                self._void is None
                and self.cfg.guide
                and self._showed
                and (self._done_summary is not None or not self._inspected)
            ):
                # Answered (or nothing more to look at): the user acts next.
                # Nothing changed on screen, so there is nothing to verify.
                # A turn whose lines were all refused gets another turn, with
                # the refusals as feedback.
                result.status = "done"
                result.summary = self._done_summary or " ".join(self.said[-2:]) or "answered"
                break
            if self._void is None and self._done_summary is None and self._asked():
                # The model needs the user (the prompt says: use say). Another
                # turn would only ask again on the same screen; the user
                # answers with a new request.
                result.status, result.summary = "asked", self.said[-1]
                self._log("asked", turn=turn, said=self.said[-1])
                break
            if self._turn_actions and len(self._repeat_blocked) == len(self._turn_actions):
                # Every action of this turn was a skipped third copy: stuck,
                # also when the turn wrote done (it claims what never ran).
                result.status = "stuck"
                result.error = ("skipped a third attempt at the same actions: " + "; ".join(self._repeat_blocked))[:300]
                break
            if self._done_summary is not None:
                summary = self._done_summary
                if self._answered_only():
                    # Written answer with no screen actions: nothing in the app
                    # changed, so there is nothing for step_done to verify.
                    result.status, result.summary = "done", summary
                    break
                acted = self._last_mutating_cmd is not None
                no_change = (self.cfg.verify_done or acted) and await self._settle()
                if self._stop_wins(result):  # Esc twice while the screen caught up
                    break
                if no_change:
                    # The done turn's own action changed nothing on screen
                    # (public #624): that is not done, whatever the summary says.
                    self.print("done refused: the last action changed nothing on screen")
                    self._log("done_check", ok=False, reason="no visible change after the last action")
                    self.feedback.append(
                        "You wrote done, but your last action changed nothing on screen, so it did not take "
                        "effect. If the task was already complete before it, reply with done alone; "
                        "otherwise try another way."
                    )
                    if turn < self.cfg.max_turns:
                        self._track_repeats(changes0)
                        self._done_summary = None
                        continue
                    result.status, result.summary = "unverified", summary
                    result.error = "model said done but its last action changed nothing on screen (no turns left)"
                    break
                p = await self._verify_done(summary) if self.cfg.verify_done else None
                if self._stop_wins(result):
                    break
                if self.interrupted.is_set():
                    # The user took over during the check: its verdict is
                    # about a screen they have since changed. Plan again.
                    self._done_summary = None
                    self._turn_mutated = False
                    continue
                result.verified_p = p
                if self.cfg.verify_done and not self.cfg.dry_run and p is None:
                    # The action may have succeeded. A missing verdict is no reason to repeat it.
                    result.status, result.summary, result.unchecked = "unverified", summary, True
                    result.error = (
                        f"model said done but the app held the screen until the deadline ({self._verify_held}), "
                        "so it was not checked"
                        if self._verify_held
                        else "model said done but step_done returned no verdict"
                    )
                    break
                if p is not None and p < self.cfg.done_threshold:
                    if not self.cfg.dry_run and turn < self.cfg.max_turns:
                        # Verification already waited for the screen. Count this attempt.
                        self._track_repeats(changes0)
                        self.print(f"not done yet: step_done p={p:.2f} < {self.cfg.done_threshold}, continuing")
                        self.feedback.append(
                            f"Verifier thinks the task is not done yet (p={p:.2f}). Check the screen and continue."
                        )
                        self._done_summary = None
                        continue
                    why = "dry-run: the screen never changes" if self.cfg.dry_run else "no turns left"
                    result.status = "unverified"
                    result.summary = summary
                    result.error = (
                        f"model said done but step_done p={p:.2f} < {self.cfg.done_threshold} "
                        f"(the latest screenshot does not show the claimed effect; {why})"
                    )
                    break
                result.status, result.summary = "done", summary
                break
            # Let the screen react before the next observation.
            await self._settle()
            if self._stop_wins(result):  # Esc twice during that wait, also after the last turn
                break
            self._track_repeats(changes0)
        result.turns = turn
        # Clocks still waiting for a screen change are not worth waiting for.
        for w in self._watchers:
            w.cancel()
        await asyncio.gather(*self._watchers, return_exceptions=True)
        self._watchers = []
        await self._let_go_before_exit(f"run ended: {result.status}")
        released = self.executor.release_all()
        if released:
            self.print(f"released held input: {' '.join(e.describe() for e in released)}")
        result.timings = self.timings
        for t in self.timings:
            self._log("timing", **t.to_dict())
        self._log(
            "run_done",
            status=result.status,
            summary=result.summary,
            turns=turn,
            commands=result.commands,
            error=result.error,
        )
        return result
