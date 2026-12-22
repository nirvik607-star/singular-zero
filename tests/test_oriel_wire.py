"""Pinned Oriel text protocol, invented controls only."""
import unittest
from windows.adapter.wire import OrielSession, decode, parse_tree
from zero_core.platform_adapter import ActionStep

TREE = '''window [42] Example "Fixture" at 0,0 800x600
  [abc1] Edit "Note" id=Entry
  [abc2] Button "Blue"
  [abc3] Edit "Secret" (password)
  [abc4] CheckBox "Compact" off
  [abc5] Text "Try" value="never relay this"'''


class Wire(unittest.TestCase):
    def test_wire(self):
        self.assertEqual(decode("text", {"content":[{"type":"text","text":" \n(text took 3 ms)"}]}), " ")
        with self.assertRaises(ValueError):
            decode("text", {"content":[]})
        view = parse_tree(TREE, "42")
        self.assertNotIn("Secret", str(view))
        self.assertNotIn("never relay", str(view))
        with self.assertRaises(ValueError):
            parse_tree(TREE, "43")

    def test_no_overwrite_or_retry(self):
        for existing in ("", " ", "draft"):
            calls = []
            def rpc(name, args):
                calls.append((name, args))
                if name == "tree":
                    return TREE
                if name == "text":
                    return existing if sum(n == "text" for n,_ in calls) == 1 else "hello"
                return "ok"
            s = OrielSession(rpc, "42")
            first = s.observe()
            self.assertEqual(first, s.observe())
            step = ActionStep("type", 2, {"text":"hello"})
            result = s.act(step)
            self.assertEqual(result.ok, existing == "")
            self.assertEqual(sum(n == "set" for n,_ in calls), int(existing == ""))
            self.assertFalse(s.act(step).ok)

    def test_changed_reference(self):
        trees = iter((TREE, TREE.replace("abc1", "xyz9")))
        s = OrielSession(lambda name, args: next(trees), "42")
        self.assertNotEqual(s.observe()["frame_seq"], s.observe()["frame_seq"])


class ReviewedTask(unittest.TestCase):
    def test_complete_review_and_replay_refusal(self):
        from windows.trial import Trial
        from zero_core.spend import SpendLedger
        from zero_core.telemetry import TelemetryLog
        for change in ("stable", "changed"):
            actions = []
            def rpc(tool, args):
                if tool == "tree":
                    return TREE.replace(" off", " on") if actions else TREE
                actions.append((tool,args))
                return "ok"
            driver = OrielSession(rpc,"42")
            calls = []
            def model(*a, **k):
                calls.append(a)
                return '{"steps":[{"action":"activate","target":4}]}', {}
            t = Trial(driver, SpendLedger(), TelemetryLog(), "gemini-3.5-flash-lite", model)
            preview = t.inspect("toggle the small layout")
            self.assertFalse(calls or actions)
            self.assertNotIn("Secret", preview)
            self.assertIn("Compact", t.plan("unused"))
            self.assertEqual(calls[0][3], preview)
            self.assertFalse(actions)
            if change == "changed":
                driver.seq += 1
            outcome = t.execute().outcome
            self.assertEqual(outcome, "observed" if change == "stable" else "stale")
            self.assertEqual(len(actions), int(change=="stable"))
            with self.assertRaises(ValueError):
                t.execute()
            with self.assertRaises(ValueError):
                t.plan("unused")


    def test_scroll_requires_directional_progress_in_same_container(self):
        from zero_core.scenes import normalize_scene
        for ref, pct, expected in [("abc8", 55, True), ("abc8", 20, False), ("abc8", 5, False), ("abc9",55,False)]:
            def listing(key, pos):
                return TREE + f'\n[{key}] List "Options" (scrolled {pos}%, more below)'
            trees = iter([listing("abc8",20), listing(ref,pct)])
            s = OrielSession(lambda *args: next(trees), "42")
            a, b = (normalize_scene(s.observe()) for _ in range(2))
            self.assertEqual(s.verify_effect(ActionStep("scroll", 6, {"direction":"down"}), a, b), expected)

    def test_one_call_two_reviews(self):
        from windows.trial import Trial
        from zero_core.spend import SpendLedger
        from zero_core.telemetry import TelemetryLog
        actions = []
        def rpc(tool,args):
            if tool == "tree":
                return TREE.replace(" off"," on") if actions else TREE
            actions.append(tool)
            return "ok"
        def model(*a,**k):
            return '{"steps":[{"action":"activate","target":4},{"action":"activate","target":3}]}', {}
        t = Trial(OrielSession(rpc,"42"),SpendLedger(),TelemetryLog(),"gemini-3.5-flash-lite",model)
        t.inspect("change the layout and choose blue")
        t.plan("unused")
        self.assertEqual(t.execute().outcome,"observed")
        self.assertEqual(actions, ["invoke"])
        self.assertIn("Blue",t.next_review)
        self.assertEqual(t.execute().outcome,"unverified")
        self.assertEqual(actions, ["invoke","invoke"])
        self.assertIsNone(t.proposal)
