"""Apache-2.0. See LICENSE-localdive.
harvestingmoon/localdive d87c8bd661049e81086d6fbfc3aeab831435d74d
src/localdive/agent/loop.py. Extracted run, reply parsing and validation.
Replaced imports, result types, schema and services with recorder-only fixtures.
The only admitted executor call is a synthetic click on an opaque reference.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass

from .localdive_calls import ActionParseError, ToolCall, parse_json_calls, system_prompt, with_context


class StoppedError(Exception):
    pass


class PausedError(Exception):
    pass


class CommandFailed(Exception):
    pass


class ConfirmationUnavailable(Exception):
    pass


class ModelError(Exception):
    kind = "invalid"


class ScopedWindows:
    """No real Windows or desktop scope."""


@dataclass
class AgentResult:
    ok: bool
    summary: str
    steps: int
    reason: str = ""
    code: str = ""
    fix: str = ""


def failure(exc, step=0):
    return AgentResult(False, "", step, code="stopped" if isinstance(exc, StoppedError) else "error")


def time_limit(step, seconds):
    return AgentResult(False, "", step, code="timeout")


def declined(step, reason):
    return AgentResult(False, "", step, code="declined")


def normalize_mode(mode):
    if mode != "do":
        raise ValueError("unsupported mode")
    return mode


def tool_schemas(mode):
    return [{"function": {"name": name, "parameters": {
        "properties": {key: {"type": "string"}}, "required": [key]}}}
        for name, key in (("click", "target"), ("done", "summary"))]


def tool_names(mode):
    return {schema["function"]["name"] for schema in tool_schemas(mode)}


def downscale(image, size):
    return image, 1


def vision_message(*args):
    raise ValueError("vision is disabled")


_EXECUTOR_TOOLS = {"click"}


def reply_calls(reply) -> list[ToolCall]:
    if reply.tool_calls:
        calls: list[ToolCall] = []
        for raw in reply.tool_calls:
            function = raw.get("function")
            if not isinstance(function, dict):
                raise ActionParseError("Invalid native tool call")
            name = function.get("name")
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError as exc:
                    raise ActionParseError(f"Malformed tool arguments: {exc}") from exc
            if not isinstance(name, str) or not isinstance(arguments, dict):
                raise ActionParseError("Invalid native tool call")
            calls.append(ToolCall(name, arguments, str(raw.get("id", ""))))
        return calls
    if reply.content is None:
        raise ActionParseError("The model returned no action")
    return parse_json_calls(reply.content)


class OuterLoop:
    def run(
        self,
        goal: str,
        mode: str = "do",
        max_steps: int = 25,
        context: str = "",
        max_seconds: float = 0,
    ) -> AgentResult:
        """max_seconds stops the task before a step that would start later. 0: no time limit."""
        normalized = normalize_mode(mode)
        if not goal.strip():
            raise ValueError("A goal is required")
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        if max_seconds < 0:
            raise ValueError("max_seconds must not be negative")
        deadline = time.monotonic() + max_seconds if max_seconds > 0 else None
        self.stop.reset()
        self._history = []
        self._grounding_notes = []
        failures = 0
        proven = 0
        pending: list[ToolCall] = []
        executed: set[tuple[str, str]] = set()
        schemas = tool_schemas(normalized)
        allowed = tool_names(normalized)
        scope = self.windows if isinstance(self.windows, ScopedWindows) else None
        if scope is not None:
            try:
                scope.bring_forward()
            except CommandFailed as exc:
                # Nothing was done yet, so the task ends before its first action.
                return self._end(failure(exc))

        for step in range(1, max_steps + 1):
            try:
                self.stop.wait()
                if deadline is not None and time.monotonic() >= deadline:
                    return self._end(time_limit(step - 1, max_seconds))
                self.bus.emit("status", status="Thinking")
                self.bus.emit("step", step=step, max_steps=max_steps)
                if self.overlay is not None:
                    self.overlay.clear()
                # A scoped task raises its app again when another one came to the front.
                front = scope.bring_forward() if scope is not None else None
                shot = self.screen.capture()
                self._shot = shot
                window = self._window = front or self.windows.target()
                from_plan = False
                if pending:
                    calls = [pending.pop(0)]
                    from_plan = True
                else:
                    model_image, _ = downscale(shot.image, self.max_side)
                    active = f"{window.app} {window.title}".strip() if window else ""
                    recent = "\n".join(self._history[-6:]) or "No actions yet."
                    grounding = "\n".join(self._grounding_notes[-6:]) or "No grounding yet."
                    prompt = (
                        f"Goal: {with_context(goal, context)}\n"
                        f"Active window: {active or 'Unavailable'}\n"
                        f"Recent actions:\n{recent}\nGrounder notes:\n{grounding}"
                    )
                    use_vision = (
                        getattr(self.brain, "vision", True)
                        if self.vision is None
                        else self.vision
                    )
                    message = vision_message(prompt, model_image) if use_vision else {
                        "role": "user",
                        "content": prompt,
                    }
                    reply = self.stop.during(
                        lambda message=message: self.brain.step(
                            [
                                {
                                    "role": "system",
                                    "content": system_prompt(
                                        normalized, self.instructions, self.lookahead
                                    ),
                                },
                                message,
                            ],
                            schemas,
                        )
                    )
                    calls = reply_calls(reply)
                    if self.lookahead > 1 and self.executor is not None and len(calls) > 1:
                        pending = [
                            call
                            for call in calls[1 : self.lookahead]
                            if call.name in _EXECUTOR_TOOLS
                        ]
                        calls = calls[:1]
            except PausedError:
                continue
            except (StoppedError, CommandFailed) as exc:
                return self._end(failure(exc, step - 1))
            except Exception as exc:
                # A missing or unreachable model stays so. Only an unusable answer can improve.
                if isinstance(exc, ModelError) and exc.kind != "invalid":
                    return self._end(failure(exc, step))
                failures += 1
                self._record_failure(f"Could not get a valid action: {exc}", step)
                if failures >= 3:
                    return self._give_up(exc, step)
                continue

            for call in calls:
                try:
                    self.stop.check()
                    call = self._validate_call(call, normalized, allowed)
                    if call.name == "done":
                        if self.executor is not None and proven == 0:
                            raise ActionParseError(
                                "The task cannot be done before an action has been checked"
                            )
                        summary = str(call.arguments["summary"])
                        self._emit_action("done", call.name, call.arguments, step)
                        return self._end(AgentResult(True, summary, step, code="done"))
                    if call.name == "fail":
                        reason = str(call.arguments["reason"])
                        self._emit_action("failed", call.name, call.arguments, step)
                        return self._end(AgentResult(False, reason, step, reason, "error"))

                    if self.executor is not None and call.name in _EXECUTOR_TOOLS:
                        signature = (call.name, json.dumps(call.arguments, sort_keys=True))
                        if signature in executed:
                            reason = (
                                f"Stopped before repeating {call.name}; "
                                "the screen was checked again."
                            )
                            return self._end(
                                AgentResult(False, reason, step, reason, "unverified")
                            )
                        self.executor.step = step
                        result = self._execute_proven(call)
                        if not result.ok:
                            if from_plan:
                                pending.clear()
                                self._history.append(
                                    f"Planned action did not apply: {result.reason}"
                                )
                                break
                            return self._end(
                                AgentResult(
                                    False,
                                    result.error,
                                    step,
                                    result.reason,
                                    result.code,
                                    result.fix,
                                )
                            )
                        summary = result.summary
                        executed.add(signature)
                        if result.changed or "already" in result.summary.lower():
                            proven += 1
                    else:
                        decision = self.policy.evaluate(
                            call.name,
                            call.arguments,
                            window.title if window else "",
                            window_app=window.app if window else "",
                        )
                        if decision.forbidden:
                            self._emit_action("denied", call.name, call.arguments, step)
                            return self._end(
                                AgentResult(
                                    False, decision.reason, step, decision.reason, "needs_user"
                                )
                            )
                        if decision.confirmation_required and not self.policy.dry_run:
                            prompt = f"Allow {call.name}? {decision.reason}"
                            self.bus.emit(
                                "confirm_request",
                                prompt=prompt,
                                action=call.name,
                                arguments=call.arguments,
                            )
                            approved = self._confirm(prompt)
                            self.bus.emit("confirm_reply", approved=approved, action=call.name)
                            if not approved:
                                self._emit_action("denied", call.name, call.arguments, step)
                                return self._end(declined(step, decision.reason))

                        self._emit_action("planned", call.name, call.arguments, step)
                        summary = self._execute(call)
                        self._emit_action("done", call.name, call.arguments, step)
                    self._history.append(summary)
                    failures = 0
                except PausedError:
                    break
                except (StoppedError, ModelError, ConfirmationUnavailable) as exc:
                    return self._end(failure(exc, step))
                except Exception as exc:
                    if from_plan:
                        pending.clear()
                        self._history.append(f"Planned action failed: {exc}")
                        break
                    failures += 1
                    self._emit_action("error", call.name, call.arguments, step, str(exc))
                    self._record_failure(f"{call.name} failed: {exc}", step)
                    if failures >= 3:
                        return self._give_up(exc, step)

                # The executor proves one action against one observation. Look again before any
                # further action, including when a model returned a batch.
                if self.executor is not None or call.name == "type_text":
                    break

        summary = f"Reached the {max_steps}-step limit"
        return self._end(AgentResult(False, summary, max_steps, code="limit"))

    def _validate_call(self, call: ToolCall, mode: str, allowed: set[str]) -> ToolCall:
        if call.name not in allowed:
            raise ActionParseError(f"Tool {call.name} is unavailable in {mode} mode")
        schema = next(
            tool["function"]["parameters"]
            for tool in tool_schemas(mode)
            if tool["function"]["name"] == call.name
        )
        arguments = {
            name: value
            for name, value in call.arguments.items()
            if name in schema["properties"] and value is not None
        }
        missing = [name for name in schema["required"] if name not in arguments]
        if missing:
            detail = f"missing={missing}"
            raise ActionParseError(f"Invalid arguments for {call.name}: {detail}")
        if call.name == "click":
            target = arguments["target"]
            if not isinstance(target, str) or not target.strip():
                raise ActionParseError("Provide a non-empty target for click")
        return ToolCall(call.name, arguments, call.call_id)
