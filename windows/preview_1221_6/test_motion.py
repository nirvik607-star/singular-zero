import unittest
from test_studio import app,Studio
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

class Motion(unittest.TestCase):
    def setUp(self):
        self.h = Studio(test=True)
        self.h.show()
        app.processEvents()

    def tearDown(self):
        self.h.close()

    def test_first_surface(self):
        self.h.compact()
        self.assertLess(self.h.width(),300)
        self.assertTrue(self.h.panel.isHidden())
        self.assertFalse(self.h.mic)
        self.h.expand()
        QTest.qWait(500)
        self.assertTrue(self.h.input.hasFocus())
        self.assertGreater(self.h.dock.width(),400)

    def test_interrupted_question(self):
        r = self.h.ring
        r.show_state("question","A long question that must never continue after a stop")
        r.advance(.2)
        self.assertGreater(r.alpha,0)
        r.show_state("off","Stopped")
        r.advance(1)
        self.assertEqual(r.alpha,0)
        self.assertEqual(r.revealed,"")

    def test_caption_fits(self):
        r = self.h.ring
        r.show_state("confirmed","Unsent")
        r.advance(.55)
        self.assertLess(r.bubble.width(),160)
        r.show_state("question","What's failing most — missed words, wrong commands, or both?")
        r.advance(2)
        self.assertGreater(r.bubble.width(),250)
        self.assertEqual(r.revealed,r.line)

    def test_transparent(self):
        self.assertTrue(self.h.ring.windowFlags() & Qt.WindowTransparentForInput)
        self.h.compact()
        self.assertFalse(self.h.composer.isVisible())
        self.assertFalse(self.h.input.isVisible())

    def test_fold(self):
        self.h.collapse()
        QTest.qWait(85)
        self.assertTrue(0<self.h.dock.amount<1)
        self.assertIsNone(self.h.mic)
        QTest.qWait(310)
        self.assertLess(self.h.width(),300)
        self.assertTrue(self.h.panel.isHidden())

    def test_mic_indicator(self):
        self.h.dock.listening = True
        self.h.dock.layout_tools()
        self.assertFalse(self.h.input.isVisible())
        self.assertTrue(self.h.dock.stop.isVisible())
