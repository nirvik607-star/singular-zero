import json
import subprocess
import unittest
from unittest.mock import patch

from zero_core.deskdive_client import (
    DeskDiveClient, DeskDiveCommandError, DeskDiveProtocolError, DeskDiveTimeout,
    DeskDiveUnavailable,
)


def completed(argv, code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(list(argv), code, stdout, stderr)


class FakeRunner:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, argv, timeout):
        self.calls.append((list(argv), timeout))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def status_json(state="ready", **session):
    payload = {"state": state, "session_id": "s1", "generation_id": 4, "scene_revision": 7,
               "observation_id": 12, "next_seq": 9, "grant_owner": "cli", "pause_cause": None}
    payload.update(session)
    return json.dumps({"status": {"session": payload, "active_jobs": 1}})


class DeskDiveStatusTests(unittest.TestCase):
    def test_status_uses_fixed_cli_command_and_parses_only_safe_fields(self):
        runner = FakeRunner([completed(["deskdive"], stdout=status_json())])
        client = DeskDiveClient("deskdive", runner=runner)
        status = client.status()
        self.assertEqual(runner.calls, [(["deskdive", "session", "status", "--json"], 15.0)])
        self.assertEqual((status.state, status.session_id, status.generation_id), ("ready", "s1", 4))
        self.assertEqual((status.scene_revision, status.observation_id), (7, 12))
        self.assertEqual((status.active_jobs, status.grant_owner), (1, "cli"))
        self.assertFalse(status.active)

    def test_status_accepts_direct_payload_and_reports_active_states(self):
        runner = FakeRunner([completed(["d"], stdout=status_json("running", pause_cause={"operator": {}}))])
        status = DeskDiveClient("d", runner=runner).status()
        self.assertTrue(status.active)
        self.assertEqual(status.pause_cause, {"operator": {}})

    def test_status_rejects_malformed_or_missing_fields(self):
        for stdout in ("not json", "[]", '{"status": {}}', '{"status":{"session":{"state":""}}}'):
            runner = FakeRunner([completed(["d"], stdout=stdout)])
            with self.assertRaises(DeskDiveProtocolError):
                DeskDiveClient("d", runner=runner).status()

    def test_status_error_categories(self):
        with self.assertRaises(DeskDiveUnavailable):
            DeskDiveClient("missing", runner=FakeRunner([FileNotFoundError("missing")])).status()
        with self.assertRaises(DeskDiveTimeout):
            timeout = subprocess.TimeoutExpired(["deskdive"], 2)
            DeskDiveClient("d", timeout=2, runner=FakeRunner([timeout])).status()
        with self.assertRaises(DeskDiveUnavailable):
            DeskDiveClient("d", runner=FakeRunner([completed(["d"], 4, "", "daemon down")])).status()
        with self.assertRaises(DeskDiveCommandError) as ctx:
            DeskDiveClient("d", runner=FakeRunner([completed(["d"], 5, "", "blocked")])).status()
        self.assertEqual(ctx.exception.exit_code, 5)
        self.assertIn("blocked", str(ctx.exception))


class DeskDivePromptStopTests(unittest.TestCase):
    def test_prompt_checks_daemon_then_sends_text_as_one_argument_without_shell(self):
        runner = FakeRunner([
            completed(["d"], stdout=status_json()),
            completed(["d"], stdout="model text is not retained"),
        ])
        result = DeskDiveClient("d", prompt_timeout=9, runner=runner).prompt("click Save; $(no shell)")
        self.assertTrue(result.ok)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(runner.calls, [
            (["d", "session", "status", "--json"], 15.0),
            (["d", "run", "--prompt", "click Save; $(no shell)", "--text-only", "--headless"], 9),
        ])
        self.assertNotIn("model text", result.stderr_tail)

    def test_prompt_refuses_blank_text_and_does_not_start_standalone_when_daemon_is_down(self):
        runner = FakeRunner([])
        client = DeskDiveClient("d", runner=runner)
        with self.assertRaises(ValueError):
            client.prompt("  ")
        self.assertEqual(runner.calls, [])
        down = FakeRunner([completed(["d"], 4, "", "unavailable")])
        with self.assertRaises(DeskDiveUnavailable):
            DeskDiveClient("d", runner=down).prompt("hello")
        self.assertEqual(len(down.calls), 1)  # status only; no run --prompt fallback

    def test_prompt_nonzero_exit_is_a_command_error_with_sanitized_stderr(self):
        runner = FakeRunner([
            completed(["d"], stdout=status_json()),
            completed(["d"], 1, "", "failed\x00 detail\nline"),
        ])
        with self.assertRaises(DeskDiveCommandError) as ctx:
            DeskDiveClient("d", runner=runner).prompt("hello")
        self.assertIn("failed detail line", str(ctx.exception))

    def test_stop_accepts_only_explicit_accepted_response(self):
        runner = FakeRunner([completed(["d"], stdout='"accepted"')])
        self.assertTrue(DeskDiveClient("d", runner=runner).stop().accepted)
        self.assertEqual(runner.calls, [(["d", "session", "stop", "--json"], 15.0)])
        runner = FakeRunner([completed(["d"], stdout='{"accepted": true}')])
        self.assertTrue(DeskDiveClient("d", runner=runner).stop().accepted)
        for bad in ('{"accepted": false}', '"busy"', "null", "not json"):
            with self.assertRaises(DeskDiveProtocolError):
                DeskDiveClient("d", runner=FakeRunner([completed(["d"], stdout=bad)])).stop()

    def test_default_runner_uses_devnull_stdin_pipes_and_no_shell(self):
        reply = completed(["deskdive"], stdout=status_json())
        with patch("zero_core.deskdive_client.subprocess.run", return_value=reply) as run:
            DeskDiveClient().status()
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["deskdive", "session", "status", "--json"])
        self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
        self.assertIs(kwargs["stdout"], subprocess.PIPE)
        self.assertIs(kwargs["stderr"], subprocess.PIPE)
        self.assertTrue(kwargs["text"])
        self.assertFalse(kwargs["check"])
        self.assertNotIn("shell", kwargs)


if __name__ == "__main__":
    unittest.main()
