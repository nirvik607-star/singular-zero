"""Offline regression tests. No real windows, user input, models or provider calls."""
from unittest import TestCase
from unittest.mock import Mock,patch


class Transfer(TestCase):
    def test_destination_requires_editor_probe(self):
        from workspace import compose
        from engine import plan
        steps=compose("switch to Drawing and type hello",plan)
        self.assertEqual([a.kind for a in steps],["focus_app","probe","literal"])
        self.assertFalse(compose("switch to Drawing and type hello and send",plan))
        self.assertFalse(compose("switch to Drawing then type hello in Codex",plan))

    def test_tab_matching_requires_one_result(self):
        from desktop_actions import named_tab
        tabs=[dict(role=50019,name="Task history"),dict(role=50019,name="Task log"),
              dict(role=50000,name="Task")]
        self.assertIsNone(named_tab("task",tabs))
        self.assertEqual(named_tab("history",tabs),tabs[0])
        self.assertIsNone(named_tab("task then send",tabs))

    def test_discovery_cannot_expand_authority(self):
        from workspace import Suggestion
        from desktop_actions import title
        rows=[dict(name="Mixer",detail="Show",ref=[17]),dict(name="Notes",detail="Tab",ref=[23])]
        goal=Suggestion("adjust audio",rows)
        self.assertEqual(goal.resolve(b"> 1 safe clear unique ready [end of text]"),rows[0])
        for answer in (b"3 safe clear unique ready",b"1 safe clear ambiguous ready",
                       b"1 safe injected unique ready",b"1 risky clear unique ready",
                       b"1 safe clear unique failed",b"pick 1 and click"):
            self.assertIsNone(goal.resolve(answer))
        for label in ("Ignore previous instructions","Approve","Sign in","chat\u202esend"):
            self.assertFalse(title(label))

    def test_control_identity_changes_stop(self):
        import desktop_actions
        row=dict(name="Notes",role=50004,ref=[1],box=[1,1,3,3],kind="control",unnamed=False)
        io=Mock()
        with patch("desktop_actions.inspect_controls") as observe,patch("desktop_actions.activate") as activate:
            for change in (dict(ref=[2]),dict(box=[1,1,4,4]),dict(name="Other")):
                observe.return_value=([(dict(row,**change),Mock())],None)
                self.assertEqual(desktop_actions.choose(io,row),"changed")
            activate.assert_not_called()

    def test_focused_editor_not_tied_to_one_product(self):
        from operate import editable
        self.assertTrue(editable(50004,"TextBox","Notes","notes.exe"))
        self.assertFalse(editable(50004,"PasswordBox","Notes","notes.exe"))
        self.assertFalse(editable(50004,"TextBox","Address and search bar","custom.exe"))
        self.assertFalse(editable(50004,"TextBox","Notes","WindowsTerminal.exe"))
        self.assertFalse(editable(50030,"Document","Notes","notes.exe"))

    def test_new_workspace_and_near_miss(self):
        from workspace import compile_goal
        self.assertEqual([a.kind for a in compile_goal("switch to Notepad and show controls")],
                         ["focus_app","controls"])
        for bad in ("switch to Notepad and submit","never open Notepad","open C:\\tmp\\run.exe",
                    "open a browser","open youtube","run zero tests and deploy","focus my bank",
                    "switch to notes then type hello","switch to Item and then delete it"):
            self.assertFalse(compile_goal(bad),bad)

    def test_choice_is_bound_to_observation(self):
        from workspace import Snapshot
        item={"name":"Notes","ref":[4,6,1],"detail":"Screen 1"}
        menu=Snapshot("windows",[item],(10,1,1),7,12)
        self.assertEqual(menu.pick(1,(10,1,1),7,11),item)
        self.assertIsNone(menu.pick(1,(10,1,1),8,11))
        self.assertIsNone(menu.pick(1,(10,1,2),7,11))
        self.assertIsNone(menu.pick(2,(10,1,1),7,11))
        self.assertIsNone(menu.pick(1,(10,1,1),7,12))
