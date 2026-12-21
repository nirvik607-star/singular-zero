import unittest
from dataclasses import replace
from engine import Zero, View, plan, template


class Body:
    def __init__(self):
        self.v = View()
        self.actions = []
        self.clipboard = (42, b"custom", "rich")
        self.fault = ""

    def observe(self, app):
        return self.v if app in ("", self.v.app) else None

    def execute(self, op, before, value, valid):
        if self.fault == "takeover":
            self.stop()
        if not valid() or before != self.v:
            return False
        self.actions.append(op)
        if self.fault in ("ignored", "delayed"):
            return
        if op == "insert":
            result = value[:-1] if self.fault == "partial" else value
            self.v = replace(before, text=result, caret=len(result), changes=1,
                             sent=int(self.fault == "submitted"))
        else:
            self.v = replace(before, mode=op)


class Regression(unittest.TestCase):
    def setUp(self):
        self.b = Body()
        self.jobs = []
        self.z = Zero(self.b, submit=self.jobs.append)
        self.b.stop = self.z.takeover
        self.say = self.z.final

    def test_layout(self):
        for s in ("Full screen the Codex window", "I want you to full screen the Codex window",
                  "Put Codex in full screen mode"):
            self.say("Zero, " + s)
            self.assertEqual(self.b.v.mode, "fullscreen")
            self.say("Exit fullscreen")
            self.assertEqual(self.b.v.mode, "normal")
        self.say("maximize codex")
        self.assertEqual(self.b.v.mode, "maximize")
        self.say("borderless codex")
        self.assertEqual(self.b.v.mode, "maximize")

    def test_multiple(self):
        self.say("Zero full screen Codex and type hello in the box")
        self.assertEqual(self.b.actions, ["fullscreen", "insert"])
        self.assertEqual(self.b.v.text, "hello")
        self.assertEqual(self.z.state, "confirmed")

    def test_failure(self):
        self.b.fault = "ignored"
        self.say("Zero full screen Codex and type hello in the box")
        self.assertEqual(self.b.actions, ["fullscreen"])
        self.assertEqual(self.z.state, "blocked")

    def test_literal(self):
        value = "full screen Codex\r\n\t```Codecs 🪐é```  "
        self.say("Zero type literally " + value)
        self.assertEqual(self.b.v.text, value)
        self.assertEqual(self.b.actions, ["insert"])
        self.assertEqual(self.b.clipboard, (42, b"custom", "rich"))

    def test_unknown(self):
        for s in ("Put this in Codex", "Type this in the Codex box",
                  "I want you to type this in the codecs box"):
            self.say("Zero " + s)
            self.assertEqual(self.z.state, "question")
        self.assertFalse(self.b.actions)

    def test_abstain(self):
        for s in ("zero point five", "there were zero type hello", "drink some water",
                  "Zero approve and send", "Zero", "Zero Zero type test", "5 zero 7",
                  "Zero full screen Codex or Freebuff", "Zero send my draft",
                  "Zero what is full screen Codex?", "Zero click allow", "Zero press enter",
                  "Zero full screen Codex actually don't", "Zero use the terminal",
                  "Zero type hello and send it", "Zero open YouTube", "Zero do it", "",
                  "Zero I said type hello", "Zero click Settings"):
            self.say(s)
        self.assertFalse(self.b.actions)

    def test_safety(self):
        for bad in [dict(unique=False), dict(admin=True), dict(password=True), dict(enabled=False),
                    dict(focused=False), dict(composer=""), dict(selection=1), dict(monitor=False),
                    dict(text="mine"), dict(held=True), dict(dialog=True), dict(primary=False)]:
            self.b.v = View(**bad)
            self.say("Zero type hello")
        self.assertFalse(self.b.actions)

    def test_no_retry(self):
        for fault in ("partial", "ignored", "delayed", "submitted"):
            self.setUp()
            self.b.fault = fault
            self.say("Zero type hello")
            self.assertEqual(self.z.state, "blocked")
            self.assertEqual(self.z.draft, "hello")
            self.say("retry")
            self.assertEqual(self.b.actions, ["insert"])

    def ask(self):
        self.say("Zero, put Codex full screen and help me write a prompt to fix voice recognition in Singular.")
        self.assertEqual(self.z.state, "question")
        self.assertIn("missed words", self.z.message)
        self.say("Both, especially the last few words. Keep it local. Actually, focus on missing endings first.")
        self.assertEqual(len(self.jobs), 2)
        return self.jobs[-1]

    def test_prompt(self):
        job = self.ask()
        self.z.done(self.jobs[0], "stale")
        self.assertFalse(self.b.v.text)
        self.z.done(job, template(job))
        self.z.done(job, template(job))
        for constraint in ("missing endings first", "Keep it local", "voice recognition"):
            self.assertIn(constraint, self.b.v.text)
        self.assertEqual(self.b.actions, ["fullscreen", "insert"])

    def test_drift(self):
        for k, v in dict(project="other", thread="other", window=7, instance=8, composer="new",
                         caret=4, selection=4, changes=1, text="mine", focused=False,
                         focus_epoch=4, dpi=192, sent=1).items():
            self.setUp()
            job = self.ask()
            self.b.v = replace(self.b.v, **{k:v})
            self.b.clipboard = (43, b"new")
            self.z.done(job, template(job))
            self.assertEqual(self.b.actions, ["fullscreen"])
            self.assertTrue(self.z.draft)
            self.assertEqual(self.b.clipboard, (43, b"new"))

    def test_stop(self):
        job = self.ask()
        epoch = self.z.epoch
        self.say("stop")
        self.z.done(job, template(job))
        self.say("Zero type late", epoch=epoch)
        self.assertFalse(self.b.v.text)
        self.say("Zero type next")
        self.assertEqual(self.b.v.text, "next")

    def test_stop_before_pending_poll(self):
        self.z.pending = self.b.v, plan("full screen Codex and type hello in the box"), self.z.clock()+1
        self.b.v = replace(self.b.v,mode="fullscreen")
        self.say("stop")
        self.assertFalse(self.b.actions)

    def test_background(self):
        self.say("Zero write a prompt to fix voice recognition")
        for noise in ("A friend called yesterday", "Both of us ate", "Actually never mind",
                      "drink some water", "20 zero 13"):
            self.say(noise)
        self.assertEqual(len(self.jobs),1)
        self.assertFalse(self.b.actions)

    def test_idle_and_deadline(self):
        self.z.clock = lambda:2
        job = self.ask()
        self.z.clock = lambda:16
        self.z.done(job,template(job))
        self.assertEqual(self.z.state,"blocked")
        self.z.clock = lambda:60
        self.say("type late")
        self.assertEqual(self.b.actions,["fullscreen"])

    def test_duplicate_final(self):
        self.say("Zero full screen Codex",token=7)
        self.say("Zero type again",token=7)
        self.assertEqual(self.b.actions,["fullscreen"])

    def test_nonempty_author(self):
        self.b.v = replace(self.b.v,text="my edits")
        self.say("Zero write a prompt to check imports")
        self.assertFalse(self.jobs)
        self.assertEqual(self.b.v.text,"my edits")

    def test_takeover(self):
        self.b.fault = "takeover"
        self.say("Zero type hello")
        self.b.fault = ""
        self.say("type again")
        self.assertFalse(self.b.actions)
        self.say("Zero type fresh")
        self.assertEqual(self.b.v.text, "fresh")

    def test_correction(self):
        old = self.ask()
        self.b.v = View(app="Freebuff")
        self.say("Actually use Freebuff")
        self.z.done(old, template(old))
        self.assertFalse(self.b.v.text)
        self.assertEqual(self.jobs[-1].target.app, "Freebuff")
