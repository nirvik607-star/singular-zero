from unittest import TestCase
from unittest.mock import Mock
from test_studio import app
from engine import plan


class Phrases(TestCase):
    def test_browser(self):
        for s in ("open a browser","Open my browser.","Please open Comet","launch the web browser",
                  "Can you open up a browser for me?", "open the browser please"):
            self.assertEqual(plan(s).kind,"browser",s)
        for s in ("don't open a browser","open a browser and send", "open evil.exe", "open a browser to delete history"):
            self.assertFalse(plan(s).kind)
        self.assertEqual(plan("type literally open a browser").kind,"literal")

    def test_color(self):
        for s in ("Make it red", "change the text into red", "turn the text red",
                  "change the text color to red", "make that red please"):
            self.assertEqual(plan(s).kind,"red",s)
        self.assertEqual(plan("Type literally make it red").value,"make it red")
        self.assertFalse(plan("make all the buttons red").kind)

    def test_chat_literal(self):
        for s in ("type hello in Codex","Type hello in the Codex box.", "type hello into the codecs chat"):
            a = plan(s)
            self.assertEqual((a.app,a.value),("Codex","hello"))
        self.assertEqual(plan("type literally hello in Codex").value,"hello in Codex")


class Desktop(TestCase):
    def setUp(self):
        from bar import Bar
        self.g = Mock()
        self.g.stamp.return_value = 7
        self.g.held.return_value = False
        self.g.foreground.return_value = 123
        self.g.binding.return_value = (123,4,1)
        self.h = Bar(test=True,guard=self.g,reduced=True)
        self.h.show()
        self.h.prepare_test(True)
        self.h.start_once.stop()
        self.h.dispatch = Mock()
        self.h.clarify = Mock()
        self.h.isActiveWindow = lambda:False
        app.processEvents()

    def tearDown(self):
        self.h.close()

    def say(self,s):
        self.h.begin_phrase()
        self.h.finish_phrase(s,token=object())

    def test_bar_only(self):
        self.assertLessEqual(self.h.height(),80)
        self.assertFalse(self.h.panel.isVisible())
        self.assertFalse(self.h.ring.isVisible())
        self.assertTrue(self.h.voice.isVisible())

    def test_numbered_navigation_and_editor_delivery(self):
        import json
        from bar import Bar
        from unittest.mock import Mock
        h=self.h
        h.dispatch=Bar.dispatch.__get__(h)
        h.launch=Mock()
        request=lambda:json.loads(h.launch.call_args.args[2])
        self.say("Show windows")
        self.assertEqual(request()["kind"],"windows")
        h.capture=None
        window={"name":"Editor","ref":[345,6,4],"detail":"Window · 1","kind":"window"}
        h.rows=[window]
        h.completed("choices",h.bound)
        app.processEvents()
        self.assertTrue(h.choices.isVisible())
        self.say("Choose one and show fields")
        self.assertEqual(request()["choice"],window)
        self.assertFalse(h.choices.isVisible())
        h.capture=None
        h.observed_window=self.g.binding.return_value=(345,6,4)
        self.g.foreground.return_value=345
        h.completed("focused",h.bound)
        self.assertEqual((request()["kind"],request()["text"]),("controls","fields"))
        field=dict(name="Notes",detail="Field",ref=[7],role=50004,kind="control",box=[1,2,5,6])
        h.rows=[field]
        h.completed("choices",h.bound)
        self.say("Choose 1 and type hello.")
        self.assertEqual(request()["choice"],field)
        h.capture=None
        h.editor_ref=(7,)
        h.completed("editor_focused",h.bound)
        self.assertEqual((request()["editor_ref"],request()["text"]),([7],"hello"))
        self.assertFalse(h.route)
        self.assertIsNone(h.choice)

    def test_numbered_takeover(self):
        import workspace,time
        self.h.snapshot=workspace.Snapshot("windows",[dict(name="Editor",detail="Window")],
                                           self.g.binding(),self.g.stamp(),time.monotonic()+20)
        self.h.show_choices()
        self.g.binding.return_value=(123,4,2)
        self.h.pump()
        self.assertFalse(self.h.choices.isVisible())
        self.say("Choose one")
        self.h.dispatch.assert_not_called()

    def test_edit_after_switch_requires_observed_editor(self):
        self.say("Switch to Drawing and type hello")
        self.assertEqual([a.kind for a in self.h.route],["probe","literal"])
        self.h.capture=None
        self.h.observed_window=self.g.binding.return_value=(333,6,1)
        self.h.completed("focused",self.h.bound)
        self.assertEqual(self.h.dispatch.call_args.args[0].kind,"probe")
        self.h.completed("writable",self.h.bound)
        self.assertEqual(self.h.dispatch.call_count,2)
        self.assertFalse(self.h.route)

    def test_guide_never_becomes_activation(self):
        from bar import Bar
        h=self.h
        h.dispatch=Bar.dispatch.__get__(h)
        h.launch=Mock()
        self.say("Help me find the mixer")
        self.assertEqual(h.effect_kind,"discover")
        h.capture=None
        h.rows=[dict(name="Mixer",detail="Show",role=50000,ref=[2],kind="control")]
        h.completed("choices",h.bound)
        self.assertEqual(h.effect_kind,"locate_choice")
        self.assertFalse(h.route)

    def test_report_has_no_payload(self):
        from workspace import CheckResult
        self.say("Run Zero tests")
        self.assertEqual(self.h.dispatch.call_args.args[0].kind,"checks")
        self.h.check_result=CheckResult(2,("test_focus",),21)
        self.say("Draft a test report")
        action=self.h.dispatch.call_args.args[0]
        self.assertEqual(action.kind,"literal")
        self.assertIn("test_focus",action.value)
        self.h.last_failure=("literal","occupied",200)
        self.say("Draft a failure report")
        self.assertIn("occupied",self.h.dispatch.call_args.args[0].value)

    def test_offline_check_worker(self):
        import sys
        from pathlib import Path
        from PySide6.QtTest import QTest
        self.h.effect_kind="checks"
        self.h.bound=self.g.binding()
        self.h.stamp=self.g.stamp()
        self.h.launch(str(Path(sys._base_executable).with_name("python.exe")),
            ["-I","-S","-B","target.py","--offline-checks"],b"",False)
        for _ in range(155):
            QTest.qWait(35)
            if self.h.work is None:
                break
        self.assertIsNone(self.h.work)
        self.assertIsNotNone(self.h.check_result,self.h.dock.banner)
        self.assertFalse(self.h.check_result.failures)

    def test_live_dictation_is_not_retained_or_replayed(self):
        self.say("Zero type hello")
        self.say("show my draft")
        self.assertFalse(self.h.z.draft)
        self.assertNotIn("hello",self.h.dock.banner)
        self.say("make it red")
        self.assertNotIn("hello",self.h.dock.banner)
        self.assertTrue(self.h.dock.red)
        self.g.binding.return_value=(123,4,2)
        self.say("show my draft")
        self.assertNotIn("hello",self.h.dock.banner)
        self.h.dispatch.assert_called_once()

    def test_alternative_phrasings_and_ambiguous_requests(self):
        for phrase,text in [("Would you mind entering hello in the chat box","hello"),
                            ("Please put Hello World into the message field","Hello World"),
                            ("Could you write out green light in this chat","green light")]:
            self.say("Zero "+phrase)
            self.h.dispatch.assert_called_once()
            self.assertEqual(self.h.dispatch.call_args.args[0].value,text)
            self.h.dispatch.reset_mock()
        for phrase in ["type that in the chat","type it into the chat","type this in Codex",
                       "type hello in my banking app", "type hello and open a browser",
                       "don't write hello into this chat","type hello into the wrong window"]:
            self.say("Zero "+phrase)
        self.h.dispatch.assert_not_called()

    def test_ready_is_not_a_speech_event(self):
        self.h.mic=p=Mock()
        p.canReadLine.side_effect=[True,False]
        p.readLine.return_value=b'["ready","",1]'
        self.h.started=2
        self.h.next_check=float("inf")
        self.h.consume(p)
        self.assertTrue(self.h.mic_ready)

    def test_prompt_correction(self):
        self.say("Zero draft a prompt to fix speech")
        self.say("Actually, focus on missing endings first")
        self.assertIn("missing endings first",self.h.dispatch.call_args.args[0].value)

    def test_verify_layout_before_following_action(self):
        self.say("Zero maximize Codex and type hello in the box")
        self.h.dispatch.assert_called_once()
        self.assertEqual(self.h.dispatch.call_args.args[0].kind,"layout")
        self.h.completed("layout_failed",self.h.bound)
        self.h.dispatch.assert_called_once()
        self.say("Zero maximize Codex and type hello in the box")
        self.h.completed("layout_seen",self.h.bound)
        self.assertEqual(self.h.dispatch.call_args.args[0].value,"hello")
        self.assertEqual(self.h.dispatch.call_count,3)
        self.h.completed("layout_seen",self.h.bound)
        self.assertEqual(self.h.dispatch.call_count,3)

    def test_takeover_between_steps(self):
        self.say("Zero maximize Codex and type hello")
        self.g.stamp.return_value+=1
        self.h.completed("layout_seen",self.h.bound)
        self.h.dispatch.assert_called_once()

    def test_generic_layout(self):
        self.say("Zero move this window to the right half")
        self.assertEqual(self.h.dispatch.call_args.args[0].layout,"snap right")
        self.say("Zero restore Codex")
        self.assertEqual(self.h.dispatch.call_args.args[0].layout,"normal")

    def test_answer_retains_destination(self):
        self.say("Zero brief Freebuff on voice recognition")
        self.say("Both")
        self.assertEqual(self.h.dispatch.call_args.args[0].app,"Freebuff")

    def test_review_cannot_reveal_old_dictation(self):
        line="a longer message "*24+"end"
        self.say("Zero type literally "+line)
        self.say("show draft")
        self.assertFalse(self.h.dock.review.isVisible())
        self.assertFalse(self.h.dock.review.text())
        self.assertFalse(self.h.panel.isVisible())
        self.h.stop()
        self.assertFalse(self.h.dock.review.isVisible())
        self.assertFalse(self.h.dock.review.text())

    def test_classification_answers_are_scoped(self):
        self.h.suggest("D",123,7)
        self.h.dispatch.assert_not_called()
        self.say("The words are Green Light")
        self.assertEqual(self.h.dispatch.call_args.args[0].value,"Green Light")
        self.h.dispatch.reset_mock()
        self.h.suggest("P",123,7)
        self.say("The goal is fixing the lint errors")
        self.assertIn("fixing the lint errors",self.h.dispatch.call_args.args[0].value)
        self.h.dispatch.reset_mock()
        self.h.suggest("B",123,7)
        self.g.stamp.return_value=99
        self.say("open it")
        self.h.dispatch.assert_not_called()

    def test_process_boundary(self):
        from pathlib import Path
        import sys
        from PySide6.QtTest import QTest
        # Real QProcess and bundled pywin32 imports, no desktop calls.
        self.h.launch(str(Path(sys._base_executable).with_name("python.exe")),
            ["-I","-S","-B","target.py","--self-test"],b"{}",False)
        for _ in range(100):
            QTest.qWait(35)
            if self.h.work is None:
                break
        self.assertIsNone(self.h.work)
        self.assertEqual(self.h.dock.banner,"Adapter ready")

    def test_foreground_chat(self):
        self.say("Hey Zero, type hello")
        self.h.dispatch.assert_called_once()
        action,window = self.h.dispatch.call_args.args
        self.assertEqual((action.value,window),("hello",123))
        self.assertFalse(self.h.composer.toPlainText())

    def test_live_single_word(self):
        self.say("Zero, type hello.")
        self.assertEqual(self.h.dispatch.call_args.args[0].value,"hello")
        self.say("Zero, type literally Hello.")
        self.assertEqual(self.h.dispatch.call_args.args[0].value,"Hello.")

    def test_prompt_is_not_literal(self):
        self.h.perform=Mock()
        self.say("Zero, type a prompt to diagnose the crash.")
        self.assertEqual(self.h.perform.call_args.args[0].kind,"author")
        self.say("Zero, type literally a prompt to diagnose the crash.")
        self.assertEqual(self.h.perform.call_args.args[0].kind,"literal")

    def test_browser_followup_is_scoped(self):
        self.say("Zero, open a browser")
        self.h.dispatch.reset_mock()
        for bad in ("don't go to YouTube", "go to youtube.com.evil", "go to YouTube and subscribe"):
            self.say(bad)
        self.h.dispatch.assert_not_called()
        self.say("Go to YouTube.")
        self.assertEqual(self.h.dispatch.call_args.args[0].kind,"browser")
        self.assertEqual(self.h.route[0].kind,"visit")
        self.assertEqual(self.h.route[0].value,"youtube")
        self.h.z.takeover()
        self.h.dispatch.reset_mock()
        self.say("They said go to YouTube.")
        self.h.dispatch.assert_not_called()

    def test_conversational_navigation_and_near_miss(self):
        for command in ("Let's go to Wikipedia.","Let’s visit GitHub."):
            self.say(command)
            self.assertEqual(self.h.route[-1].kind,"visit")
            self.h.z.takeover()
        self.h.dispatch.reset_mock()
        for words in ("Let's not go to YouTube.","They said let's go to YouTube.","Let's type hello."):
            self.say(words)
        self.h.dispatch.assert_not_called()

    def test_search_requires_fresh_confirmation(self):
        self.say("search for planets on Comet.")
        self.assertTrue(self.h.proposal)
        self.h.dispatch.assert_not_called()
        self.say("Go ahead.")
        self.assertEqual((self.h.route[-1].kind,self.h.route[-1].value),("search","planets"))
        self.h.dispatch.reset_mock()
        self.say("Search for reviews.")
        self.assertTrue(self.h.proposal)
        self.g.stamp.return_value+=1
        self.say("Go ahead.")
        self.h.dispatch.assert_not_called()
        self.say("Search for my password on Comet.")
        self.assertFalse(self.h.proposal)
        self.h.dispatch.assert_not_called()

    def test_search_refuses_clipped_confirmation(self):
        from unittest.mock import patch
        with patch("PySide6.QtGui.QFontMetricsF") as metrics:
            metrics.return_value.horizontalAdvance.return_value=345
            self.say("search for astronomy on Comet.")
            self.assertFalse(self.h.proposal)
            self.h.dispatch.assert_not_called()

    def test_plan_is_grounded_and_cannot_add_sites(self):
        from copilot import Goal
        goal=Goal.observe("bring up github and show me search",None)
        self.assertFalse(goal.validate(b"visit google"))
        self.assertFalse(goal.validate(b"visit github guide approve"))
        self.assertFalse(goal.validate(b"visit github click upload"))
        plan=goal.validate(b"> visit github guide search [end of text]")
        self.assertEqual([a.kind for a in plan],["browser","visit","guide"])
        self.h.execute_steps(plan)
        self.h.completed("background",self.h.bound)
        self.h.dispatch.assert_called_once()
        self.assertFalse(self.h.route)

    def test_no_outer_bar_rectangle(self):
        from PySide6.QtCore import QPoint
        self.assertEqual(self.h.height(),47)
        self.assertEqual(self.h.width(),self.h.dock.width()-28)
        self.assertFalse(self.h.mask().contains(QPoint(0,0)))
        self.assertTrue(self.h.mask().contains(QPoint(self.h.width()//2,30)))

    def test_guide_tip_is_drawn_and_expires(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QImage
        ring=self.h.ring
        ring.point_at(QPointF(300,210),"Search")
        image=QImage(ring.size(),QImage.Format_ARGB32)
        image.fill(0)
        ring.render(image)
        self.assertTrue(image.pixelColor(round(ring.tip.x()),round(ring.tip.y())).alpha())
        ring.advance(6)
        self.assertFalse(ring.isVisible())

    def test_capture_gap_drops_only_damaged_turn(self):
        import time,json
        self.h.mic=p=Mock()
        self.h.next_check=float("inf")
        events=iter([("ready",""),("start",""),("gap",""),("final","Zero, open a browser."),
                     ("start",""),("final","Zero, open a browser.")])
        p.canReadLine.side_effect=[True]*4+[False,True,True,False]
        p.readLine.side_effect=lambda:json.dumps([*next(events),time.monotonic()]).encode()
        self.h.consume(p)
        self.h.dispatch.assert_not_called()
        self.assertIn("gap",self.h.dock.banner.lower())
        self.h.consume(p)
        self.h.dispatch.assert_called_once()
        self.assertEqual(self.h.dispatch.call_args.args[0].kind,"browser")

    def test_layout_intents(self):
        for phrase,op in [("Bring Freebuff forward","focus"),("move Codex to the left half","snap left"),
                          ("maximize Codex","maximize"),("restore this window","normal")]:
            self.say("Zero "+phrase)
            self.assertEqual(self.h.dispatch.call_args.args[0].layout,op)

    def test_reject_hidden_second_action(self):
        for s in ("Zero full screen Codex and type hello","Zero switch to Codex and send my draft",
                  "Zero focus my bank","Zero type hello and then open a browser"):
            self.say(s)
        self.h.dispatch.assert_not_called()

    def test_no_nag_or_unarmed_write(self):
        self.say("drink some water")
        self.say("Zero point five")
        self.say("she might type hello")
        self.h.dispatch.assert_not_called()
        self.h.stamp = 2
        self.h.pump()
        self.assertNotIn("paused",self.h.dock.label.lower())
        self.assertNotIn("unclear",self.h.dock.label.lower())

    def test_spoken_wake_as_numeral(self):
        for s in ("0.5 open a browser","0 point five","0. 5. Type hello","10. Type hello",
                  "we scored 0. Type hello","0. Do not open a browser","0","0."):
            self.say(s)
        self.h.dispatch.assert_not_called()
        self.h.clarify=Mock()
        self.say("0. Type hello.")
        self.h.dispatch.assert_called_once()

    def test_color_is_scoped(self):
        self.say("Zero change the text into red")
        self.assertTrue(self.h.dock.red)
        self.assertIn("red",self.h.dock.banner.lower())
        self.assertIn("preview",self.h.dock.banner.lower())

    def test_suggest_only(self):
        self.h.clarify=Mock()
        self.say("Zero I need somewhere for browsing")
        self.h.clarify.assert_called_once()
        self.h.dispatch.assert_not_called()

    def test_focus_and_hand_takeover(self):
        self.h.begin_phrase()
        self.g.foreground.return_value = 77
        self.h.finish_phrase("Zero type hello",token=1)
        self.h.begin_phrase()
        self.g.stamp.return_value = 99
        self.h.finish_phrase("Zero type hello",token=2)
        self.h.dispatch.assert_not_called()

    def test_direct_request_without_wake(self):
        self.say("We should open a browser.")
        self.say("He said open a browser")
        self.say("Don't open a browser.")
        self.h.dispatch.assert_not_called()
        self.say("Open a browser.")
        self.h.dispatch.assert_called_once()
        self.h.dispatch.reset_mock()
        self.say("Zero, open my browser.")
        self.h.dispatch.assert_called_once()

    def test_create_then_dictate_is_a_plan(self):
        for goal in ("Hey, open me a new chat in Codex and type hello.",
                     "Click New Note in Notebook then type hello.",
                     "Focus Example then click Search and type hello."):
            self.say(goal)
            self.assertEqual(self.h.dispatch.call_args.args[0].kind,"focus_app")
            self.assertEqual([step.kind for step in self.h.route],["activate","literal"])
            self.assertEqual(self.h.route[-1].value,"hello")
            self.h.completed("layout_failed",self.h.bound)
            self.assertFalse(self.h.route)
            self.h.dispatch.reset_mock()
        self.say("Open a new chat in Codex and type hello and send")
        self.h.dispatch.assert_not_called()
