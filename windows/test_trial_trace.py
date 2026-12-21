"""Offscreen and in-memory only. No actual microphone or desktop."""
from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
import json


class TraceTest(TestCase):
    def test_private_trial_expires_and_does_not_touch_stage_file(self):
        from diagnostics import Stages
        from trial_trace import Trial,read_events
        with TemporaryDirectory() as d,patch("diagnostics.PATH",Path(d)/"stages.json"):
            path=Path(d)/"trial.id"
            trial=Trial(path)
            stages=Stages(True,trial)
            trial.start()
            stages.begin("speech")
            trial.heard(stages.turn,'Type Green Light.')
            stages.mark("recognized","direct")
            trial.heard(stages.turn,"my password is not_for_logs")
            rows=read_events(path)
            self.assertIn('Type Green Light.',json.dumps(rows))
            self.assertNotIn("not_for_logs",json.dumps(rows))
            self.assertNotIn("Green Light",str([f.read_text() for f in Path(d).iterdir()]))
            self.assertTrue(trial.expired(trial.deadline+1))
            trial.close()
            self.assertFalse(read_events(path))
            self.assertFalse(path.exists())

    def test_trace_stops_on_mute(self):
        from test_studio import app
        from bar import Bar
        from trial_trace import Trial,read_events
        with TemporaryDirectory() as d:
            path=Path(d)/"test.id"
            trace=Trial(path)
            g=Mock()
            g.stamp.return_value=5
            g.binding.return_value=(123,2,3)
            g.foreground.return_value=123
            g.held.return_value=False
            h=Bar(test=True,reduced=True,guard=g,trial=trace)
            try:
                trace.start()
                h.mic=Mock()
                h.launch=Mock()
                h.begin_phrase()
                h.finish_phrase("Type hello.",object())
                h.capture=None
                body=json.dumps(read_events(path))
                self.assertIn("Type hello.",body)
                self.assertIn('"literal": "hello"',body)
                self.assertNotIn("123, 2, 3",body)
                h.stop()
                self.assertFalse(read_events(path))
            finally:
                h.close()
