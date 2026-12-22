import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt,QRect
import time
import unittest
from studio import Studio,FIRST,SECOND,bound

app = QApplication.instance() or QApplication([])
assert app.platformName()=="offscreen"


class WidgetTests(unittest.TestCase):
    def setUp(self):
        self.h = Studio(test=True,reduced=True)
        self.c = self.h.composer

    def tearDown(self):
        self.assertEqual(self.c.keys,0)
        self.assertEqual(self.c.sends,0)
        self.h.close()

    def test_flow(self):
        self.h.accept(FIRST)
        self.assertEqual(self.h.z.state,"question")
        self.h.accept(SECOND)
        for _ in range(100):
            self.h.pump()
            if self.c.changes:
                break
            time.sleep(.005)
        self.assertIn(SECOND,self.c.toPlainText())
        self.assertEqual(self.c.changes,1)
        self.assertTrue(self.c.textCursor().atEnd())
        self.assertTrue(self.h.isFullScreen())
        self.assertEqual(self.h.z.state,"confirmed")

    def test_offscreen_layout_settles(self):
        self.h.show()
        app.processEvents()
        self.h.accept(FIRST)
        QTest.qWait(100)
        self.assertEqual(self.h.geometry(),self.h.screen().geometry())
        self.assertEqual(self.h.z.state,"question")
        self.h.accept(SECOND)
        QTest.qWait(100)
        self.assertEqual(self.c.changes,1)

    def test_stop_before_resize(self):
        self.h.show()
        app.processEvents()
        self.h.accept("Zero full screen Codex and type hello in the box")
        self.h.stop()
        QTest.qWait(100)
        self.assertFalse(self.c.changes)

    def test_answer_button(self):
        class Guard:
            stamp = lambda self:self.time
            held = lambda self:False
            time = 1
        self.h.guard = g = Guard()
        self.h.test = False
        self.h.show()
        app.processEvents()
        self.h.accept("Zero write a prompt to fix voice recognition")
        QTest.qWait(60)
        g.time += 1
        self.h.pump()
        self.h.accept(SECOND)
        QTest.qWait(80)
        self.assertIn(SECOND,self.c.toPlainText())

    def test_manual_answer_line(self):
        self.h.show()
        app.processEvents()
        self.h.accept("Zero write a prompt to fix voice recognition")
        self.h.input.setFocus()
        self.h.input.setText(SECOND)
        self.h.enter()
        QTest.qWait(90)
        self.assertIn(SECOND,self.c.toPlainText())

    def test_transient_focus(self):
        self.h.show()
        app.processEvents()
        self.h.accept("Zero write a prompt to fix voice recognition")
        self.h.reviewbox.show()
        self.h.reviewbox.setFocus()
        self.h.composer.setFocus()
        self.h.accept(SECOND)
        QTest.qWait(80)
        self.assertEqual(self.c.changes,0)

    def test_multiline(self):
        text = "Type\t```\r\n🪐\r\nabc```"
        self.h.accept("Zero type literally "+text)
        self.assertEqual(self.c.toPlainText(), text.replace("\r\n","\n"))
        self.assertTrue(self.c.textCursor().atEnd())
        self.assertEqual(self.h.z.draft, text)
        self.assertEqual(self.h.z.state,"blocked")

    def test_line_feed_exact(self):
        text = "first\n\tsecond 🪐"
        self.h.accept("Zero type literally "+text)
        self.assertEqual(self.c.toPlainText(),text)
        self.assertEqual(self.h.z.state,"confirmed")

    def test_recovery(self):
        class Slot:
            def save(self, text):
                self.text = text
            def read(self):
                return self.text
        s = Slot()
        source = Studio(test=True,slot=s)
        source.accept("Zero type hello")
        source.close()
        dest = Studio(test=True,slot=s)
        dest.review()
        self.assertEqual(dest.reviewbox.toPlainText(),"hello")
        self.assertEqual(dest.composer.changes,0)
        dest.close()

    def test_focus_theft(self):
        self.h.body.fault = "focus"
        self.h.accept("Zero type hello")
        self.assertFalse(self.c.changes)
        self.assertEqual(self.h.z.state,"blocked")

    def test_delayed(self):
        self.h.body.fault = "delayed"
        self.h.accept("Zero type hello")
        self.assertEqual(self.h.z.state,"blocked")
        self.h.accept("Zero type hello")
        QTest.qWait(80)
        self.assertEqual(self.c.changes,1)
        self.assertEqual(self.c.toPlainText(),"hello")
        self.assertEqual(self.h.z.state,"blocked")

    def test_edit(self):
        self.h.accept(FIRST)
        self.h.accept(SECOND)
        self.c.insertPlainText("mine")
        QTest.qWait(80)
        self.assertEqual(self.c.toPlainText(),"mine")
        self.assertEqual(self.h.z.state,"blocked")

    def test_bounds(self):
        for rect in (QRect(-1000,200,680,480),QRect(0,0,1920,1080)):
            for x,y in ((2200,1200),(-1500,-200)):
                a,b = bound(rect,x,y,480,88)
                self.assertTrue(rect.contains(QRect(a,b,480,88)))

    def test_ring(self):
        r = self.h.ring
        self.assertTrue(r.windowFlags() & Qt.WindowDoesNotAcceptFocus)
        self.assertTrue(r.windowFlags() & Qt.WindowTransparentForInput)
        for state in ("sleep","question","confirmed","blocked"):
            r.show_state(state,"Test")
            image = QImage(r.size(),QImage.Format_ARGB32)
            image.fill(0)
            r.render(image)
            # Idle is now represented by the interactive dock alone.
            self.assertEqual(image.pixelColor(61,87).alpha()>0,state!="sleep")
