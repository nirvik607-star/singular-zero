import unittest
from unittest.mock import Mock
from test_studio import Studio, app
from PySide6.QtTest import QTest


class Session(unittest.TestCase):
    def setUp(self):
        self.h = Studio(test=True, reduced=True)
        self.h.compact()
        self.h.show()
        app.processEvents()

    def tearDown(self):
        self.h.close()

    def test_visible_and_off(self):
        self.h.listen = Mock()
        self.h.prepare_test(False)
        self.assertTrue(self.h.panel.isVisible())
        self.assertTrue(self.h.voice.isVisible())
        self.assertIn("mic off",self.h.windowTitle().lower())
        self.h.listen.assert_not_called()

    def test_explicit_request_once(self):
        self.h.listen = Mock()
        self.h.prepare_test(True)
        QTest.qWait(350)
        self.h.listen.assert_called_once()

    def test_stop_cancels_pending_start(self):
        self.h.listen = Mock()
        self.h.prepare_test(True)
        self.h.stop()
        QTest.qWait(350)
        self.h.listen.assert_not_called()

    def test_conflict_stays_off(self):
        self.h.guard = Mock()
        self.h.guard.available.return_value = False
        self.h.prepare_test(True)
        QTest.qWait(350)
        self.assertIsNone(self.h.mic)
        self.assertIn("mic off",self.h.windowTitle().lower())

    def test_local_listener_survives_focus_loss_without_writing(self):
        self.h.prepare_test(True)
        self.h.start_once.stop()
        self.h.isActiveWindow = lambda:False
        self.h.mic = worker = Mock()
        self.h.mic_ready = True
        self.h.guard = Mock()
        self.h.guard.compatible.return_value = True
        self.h.pump()
        self.assertIs(self.h.mic,worker)
        self.h.z.final("Zero type hello")
        self.assertEqual(self.h.composer.toPlainText(),"")
        self.h.stop()
        worker.kill.assert_called_once()

    def test_new_voice_session_can_start_in_background(self):
        self.h.isActiveWindow = lambda:False
        self.h.listen = Mock()
        self.h.prepare_test(True)
        QTest.qWait(350)
        self.h.listen.assert_called_once()
