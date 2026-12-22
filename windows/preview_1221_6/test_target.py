import unittest
from unittest.mock import Mock
from dataclasses import replace

class Delivery(unittest.TestCase):
    def test_control_policy_is_app_independent(self):
        from operate import allowed
        for label in ("new note","new chat","new document"):
            self.assertTrue(allowed(label,50000,("navigation",)))
            self.assertFalse(allowed(label,50000,("article",)))
        for label in ("approve","new order","send","delete","allow","new chat and send"):
            self.assertFalse(allowed(label,50000,("navigation",)))
    def test_codex_empty_marker_is_not_user_whitespace(self):
        from target import empty_marker
        api,editor,child=Mock(),Mock(),Mock()
        children=editor.FindAll.return_value
        children.Length=1
        children.GetElement.return_value=child
        child.CurrentClassName="ProseMirror-trailingBreak"
        child.CurrentName="\n"
        child.CurrentControlType=50020
        self.assertTrue(empty_marker(api,editor,"Codex","\n"))
        for text in (" ", "\n\n","x\n"):
            self.assertFalse(empty_marker(api,editor,"Codex",text))
        children.Length=2
        self.assertFalse(empty_marker(api,editor,"Codex","\n"))
        children.Length=1
        child.CurrentClassName=""
        self.assertFalse(empty_marker(api,editor,"Codex","\n"))

    def test_background_comet_focus_only_new_stable_blank_window(self):
        from target import focus_new_comet
        from unittest.mock import patch
        io=Mock(bound=(1,42,1))
        io.guard.foreground.return_value=1
        with (patch("target.comet_windows",return_value={4,7}),
              patch("target.focus_comet_root",create=True) as focus,
              patch("target.blank_page",return_value=True) as blank):
            focus_new_comet(io,"exe",{4},7)
            focus.assert_called_once()
            focus.reset_mock()
            focus_new_comet(io,"exe",{4},4)
            blank.return_value=False
            focus_new_comet(io,"exe",{4},7)
            blank.return_value=True
            io.guard.foreground.return_value=9
            focus_new_comet(io,"exe",{4},7)
            focus.assert_not_called()

    def test_new_window_without_blank_readback_is_unverified(self):
        from gate import simulate_browser
        self.assertNotEqual(simulate_browser(False),"blank")
        self.assertEqual(simulate_browser(True),"blank")

    def setUp(self):
        from target import Field,deliver
        self.deliver = deliver
        self.blank = Field("Codex",(1,2,3),"",True)
        self.after = replace(self.blank,text="hello")
        self.io = Mock()
        self.io.read.side_effect=[self.blank,self.blank,self.after,self.after]

    def test_installed(self):
        from target import identify
        self.assertEqual(identify(r"C:\Program Files\WindowsApps\OpenAI.Codex_26.1215.8310.0_x64__2p2nqsd0c76g0\app\ChatGPT.exe"),"Codex")
        for bad in [r"C:\Users\demo\ChatGPT.exe",r"C:\temp\app\codex.exe",r"C:\Program Files\WindowsApps\Other\app\ChatGPT.exe"]:
            self.assertFalse(identify(bad))

    def test_exact(self):
        self.assertEqual(self.deliver(self.io,"hello","Codex"),"seen")
        self.io.set_value.assert_called_once_with("hello")

    def test_written_with_caret_at_start(self):
        start=replace(self.after,at_end=False)
        self.io.read.side_effect=[self.blank,self.blank,start,self.after,self.after]
        self.assertEqual(self.deliver(self.io,"hello","Codex"),"seen")
        self.io.move_end.assert_called_once_with(start)
        self.io.set_value.assert_called_once_with("hello")

    def test_wrong_text_never_moves_caret(self):
        self.io.read.side_effect=[self.blank,self.blank,replace(self.after,text="other",at_end=False)]
        self.assertEqual(self.deliver(self.io,"hello","Codex"),"check")
        self.io.move_end.assert_not_called()

    def test_bad_targets(self):
        for other in (replace(self.blank,identity=(1,2,4)),replace(self.blank,text="user"),
                      replace(self.blank,at_end=False),replace(self.blank,app="Freebuff")):
            self.io.read.side_effect=[self.blank,other]
            self.assertNotEqual(self.deliver(self.io,"hello","Codex"),"seen")
        self.io.set_value.assert_not_called()

    def test_uncertain(self):
        self.io.read.side_effect = [self.blank,self.blank,replace(self.after,text="hel")]
        self.assertEqual(self.deliver(self.io,"hello","Codex"),"check")
        self.io.set_value.assert_called_once()

    def test_danger(self):
        for text in ["", "a\nb","a\rb","a\tb","\0"]:
            self.assertNotEqual(self.deliver(self.io,text,"Codex"),"seen")
        self.io.set_value.assert_not_called()
