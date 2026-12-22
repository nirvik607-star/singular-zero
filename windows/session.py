"""Owner-led Windows trial. No capture, provider call or task on startup."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

from PySide6.QtCore import Qt, QProcess, QTimer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QComboBox, QLineEdit, QPlainTextEdit)
import win32gui
import win32process
import psutil

from windows.adapter.oriel_adapter import StdioJsonRpcTransport
from windows.adapter.wire import OrielSession, PRIVATE
from windows.preview_1221_6.windows import Signals, unlocked
from windows.trial import Trial
from zero_core.planner import PlannerError
from zero_core.spend import SpendLedger, BudgetExceeded
from zero_core.telemetry import TelemetryLog

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime"
ORIEL = Path(os.getenv("ZERO_ORIEL", RUNTIME / "oriel.exe"))


def identity(hwnd):
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    return pid, psutil.Process(pid).create_time(), win32gui.GetWindowText(hwnd)


def eligible(hwnd):
    try:
        pid, _, title = identity(hwnd)
        return (pid != os.getpid() and win32gui.IsWindowVisible(hwnd) and
                not win32gui.IsIconic(hwnd) and win32gui.IsWindowEnabled(hwnd)
                and bool(title.strip()) and not PRIVATE.search(title))
    except Exception:
        return False


class Panel(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Zero · Gemini desktop trial")
        self.resize(580, 510)
        self.setMinimumWidth(480)
        self.ledger = SpendLedger(cap_usd=0.50)
        self.log = TelemetryLog(maxlen=96)
        self.bus = queue.Queue()
        self.worker = self.transport = self.trial = self.mic = None
        self.cancelled = threading.Event()
        self.signals = Signals()
        self.epoch = 0
        self.phase = "inspect"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(10)

        def row(*widgets):
            layout = QHBoxLayout()
            for item in widgets:
                layout.addWidget(item)
            outer.addLayout(layout)

        brand = QLabel("Zero")
        brand.setStyleSheet("font-size:25px; font-weight:700; color:#bdf7de")
        self.model = QComboBox()
        self.model.addItems(["gemini-3.5-flash-lite","gemini-3.8-flash"])
        row(brand, QLabel("Windows   /   Text only"), self.model)
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("Gemini API key   ·   kept only while this window is open")
        self.key.setContextMenuPolicy(Qt.NoContextMenu)
        outer.addWidget(self.key)
        self.target = QComboBox()
        self.target.setPlaceholderText("Choose a disposable window")
        self.target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.target.setMinimumContentsLength(25)
        self.refresh = QPushButton("List windows")
        self.refresh.clicked.connect(self.list_windows)
        row(self.target, self.refresh)
        self.goal = QLineEdit()
        self.goal.setPlaceholderText("What should Zero do or explain?")
        self.goal.setMaxLength(600)
        self.speak = QPushButton("Speak once")
        self.speak.clicked.connect(self.listen)
        row(self.goal, self.speak)
        self.caption = QLabel("Local preview")
        outer.addWidget(self.caption)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.preview.setUndoRedoEnabled(False)
        self.preview.setPlainText("1    List windows and select a non-private app.\n\n"
            "2    Type or speak a goal. Inspect the text before sharing.\n\n"
            "3    Request one Gemini plan. Review it before any action.\n\n"
            "No screenshots. No automatic sending. Esc cancels.")
        outer.addWidget(self.preview)
        self.status = QLabel("Ready  ·  Mic off  ·  No request sent")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        outer.addWidget(self.status)
        self.usage = QLabel()
        self.usage.setStyleSheet("color:#a0b5c0; font-size:12px")
        outer.addWidget(self.usage)
        self.primary = QPushButton("Inspect locally")
        self.primary.setObjectName("primary")
        self.primary.clicked.connect(self.advance)
        self.stop = QPushButton("Cancel   Esc")
        self.stop.clicked.connect(self.cancel)
        self.discard = QPushButton("Clear")
        self.discard.clicked.connect(self.clear)
        row(self.primary, self.discard, self.stop)
        from PySide6.QtGui import QShortcut
        self.escape = QShortcut(Qt.Key_Escape, self)
        self.escape.activated.connect(self.cancel)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(60)
        self.reset()

    def reset(self):
        self.phase = "inspect"
        self.primary.setText("Inspect locally")
        self.caption.setText("Local preview")
        self.ready(True)
        self.trial = None
        if self.transport:
            self.transport.close()
            self.transport = None
        self.meter()

    def ready(self, active):
        for control in (self.target,self.refresh,self.goal,self.speak,self.model):
            control.setEnabled(active and self.phase == "inspect")
        self.primary.setEnabled(active)
        self.key.setEnabled(active and self.phase != "execute")

    def meter(self):
        m = self.ledger.summary()
        self.usage.setText(f"{m['calls']} calls    ·    {m['total_input_tokens']:,} in    ·    "
                           f"{m['total_output_tokens']:,} out    ·    \u0024{m['spent_usd']:.4f} est. / $0.40 session budget")
        try:
            RUNTIME.mkdir(exist_ok=True)
            path = RUNTIME / "latest.jsonl"
            entries = self.log.entries()
            if entries:
                path.write_text("".join(json.dumps(e)+"\n" for e in entries), encoding="utf-8")
        except OSError:
            self.status.setText("Local diagnostics unavailable")

    def list_windows(self):
        self.target.clear()
        def add(hwnd, _):
            if eligible(hwnd):
                try:
                    pid, started, title = identity(hwnd)
                    self.target.addItem(title[:85], (hwnd,pid,started,title))
                except Exception:
                    return
        win32gui.EnumWindows(add, None)
        self.target.setCurrentIndex(-1)
        self.status.setText("Select one window. Titles stay local.")

    def guard(self):
        try:
            hwnd, pid, started, title = self.binding
            return (not self.cancelled.is_set() and eligible(hwnd) and identity(hwnd) == (pid,started,title)
                    and unlocked() and (self.phase != "execute" or
                    (self.stamp is not None and self.stamp == self.signals.stamp() and not self.signals.held())))
        except Exception:
            return False

    def advance(self):
        if self.worker or self.mic:
            return
        goal = self.goal.text().strip()
        key = self.key.text().strip()
        if self.phase == "inspect":
            self.binding = self.target.currentData()
            if not self.binding or not goal:
                self.status.setText("Choose a window and enter a goal first.")
                return
            self.cancelled = threading.Event()
            if not self.guard():
                self.status.setText("Target changed. Refresh the list.")
                return
            try:
                self.transport = StdioJsonRpcTransport(ORIEL)
                driver = OrielSession(self.transport.call_tool, str(self.binding[0]), self.guard,
                                      lambda: str(win32gui.GetForegroundWindow()))
                self.trial = Trial(driver,self.ledger,self.log,self.model.currentText())
            except Exception:
                self.reset()
                self.status.setText("Verified Oriel unavailable. No request sent.")
                return
        if self.phase == "plan" and not key:
            self.status.setText("Paste a Gemini key above to authorize one request.")
            return
        if self.phase != "execute" and not self.guard():
            self.cancel()
            return
        self.stamp = self.signals.stamp()
        phase, trial, epoch = self.phase, self.trial, self.epoch
        self.ready(False)
        self.status.setText({"inspect":"Reading controls locally…","plan":"Waiting for Gemini…",
                             "execute":"Rechecking the target… Keep mouse and keys still."}[phase])

        def work():
            try:
                if phase == "inspect":
                    result = trial.inspect(goal)
                elif phase == "plan":
                    result = trial.plan(key)
                else:
                    result = trial.execute()
                self.bus.put((epoch, phase, result))
            except BudgetExceeded:
                self.bus.put((epoch, "error", "Budget limit reached. No new call."))
            except PlannerError as exc:
                code = str(exc)
                self.bus.put((epoch,"error",{"http_429":"Gemini quota limit reached.", "http_403":"Gemini denied access.",
                    "http_400":"Gemini rejected the request or key.", "http_404":"Selected model unavailable."}.get(
                        code, "No usable plan returned. No automatic retry.")))
            except Exception as exc:
                detail = {"expired":"Review expired. Inspect again.", "inspect_again":"Preview expired. Inspect again.",
                          "protected_or_missing_target":"Protected or missing control. No action.",
                          "unsupported_or_unsafe_action":"Unsupported action or unsafe target. Nothing executed."}
                self.bus.put((epoch,"error",detail.get(str(exc),
                    {"inspect":"Window could not be read. Check its visibility and permissions.",
                     "plan":"No usable plan. Check access or choose another model.",
                     "execute":"Effect uncertain. Check the window before continuing."}[phase])))

        self.worker = threading.Thread(target=work,daemon=True)
        self.worker.start()

    def poll(self):
        try:
            epoch, phase, result = self.bus.get_nowait()
        except queue.Empty:
            return
        self.worker = None
        self.meter()
        if epoch != self.epoch:
            self.reset()
            return
        if phase == "inspect":
            self.phase = "plan"
            self.caption.setText("Text for Google   ·   includes visible labels and your goal")
            self.preview.setPlainText(result)
            self.primary.setText("Send once to Gemini")
            self.status.setText("Review for private information. Sending may incur charges.")
        elif phase == "plan" and self.trial.proposal:
            self.phase = "execute"
            self.preview.setPlainText(result)
            self.caption.setText("Gemini proposal   ·   one action")
            self.primary.setText("Allow this action")
            self.status.setText("Check the target and effect. Expires in 45 seconds.")
        elif phase == "execute" and self.trial.next_review:
            self.preview.setPlainText(self.trial.next_review)
            self.caption.setText("Next proposed action  ·  no extra model call")
            self.status.setText("Previous effect verified. Review this step separately.")
        else:
            if phase == "execute":
                self.preview.clear()
                label = {"observed":"Effect verified by readback.", "stale":"Target changed or unavailable.",
                         "stopped":"Stopped on local input.", "unverified":"Attempted. Effect unverified. Check the window.",
                         "blocked":"Action blocked."}.get(result.outcome, "No verified effect.")
                self.status.setText(self.trial.adapter.reason or label)
                self.goal.clear()
            else:
                self.preview.setPlainText(result)
                self.status.setText("No desktop action.")
                if phase == "error":
                    self.log.record(event="error", outcome=self.phase)
            self.reset()
        self.ready(True)

    def listen(self):
        if self.mic or self.worker:
            return
        self.goal.clear()
        self.ready(False)
        self.status.setText("Starting local speech… Esc stops the mic.")
        proc = self.mic = QProcess(self)
        proc.setProgram(sys._base_executable)
        proc.setArguments(["-I","-B","-S",str(ROOT/"windows/preview_1221_6/voice.py"),"--practice-mic"])
        proc.readyReadStandardOutput.connect(lambda: self.heard(proc))
        proc.finished.connect(lambda *args: self.mic_failed(proc))
        proc.errorOccurred.connect(lambda *args: self.mic_failed(proc))
        proc.start()
        proc.write(b"practice\n")
        QTimer.singleShot(45000, lambda: self.mic_failed(proc))

    def mic_failed(self, proc):
        if self.mic is proc:
            self.quiet()
            self.status.setText("Mic off. Speech timed out or local assets unavailable. Type instead.")

    def quiet(self):
        proc, self.mic = self.mic, None
        if proc:
            proc.closeWriteChannel()
            if not proc.waitForFinished(250):
                proc.kill()
            proc.deleteLater()
            self.ready(True)

    def heard(self, proc):
        while self.mic is proc and proc.canReadLine():
            kind, value, _ = json.loads(bytes(proc.readLine()))
            if kind in ("fault", "gap", "discard"):
                self.mic_failed(proc)
                return
            if kind == "final":
                self.quiet()
                if 0 < len(value) <= 600:
                    self.goal.setText(value)
                self.status.setText("Mic off. Review the goal before inspecting.")
                return
            if kind in ("ready","start","gap"):
                self.status.setText({"ready":"Listening…","start":"Hearing speech…","gap":"Audio gap. Please restart."}[kind])

    def cancel(self):
        self.epoch += 1
        self.cancelled.set()
        self.quiet()
        self.preview.clear()
        self.goal.clear()
        self.binding = None
        if self.transport:
            self.transport.close()
        if self.worker:
            self.status.setText("Cancelled. Waiting for pending work to settle. Check any in-flight effect.")
        else:
            self.reset()
            self.status.setText("Cancelled  ·  Mic off")

    def clear(self):
        self.cancel()
        self.key.clear()
        self.target.clear()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.cancel()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.clear()
        event.accept()


def main():
    from PySide6.QtCore import QLockFile, QStandardPaths
    app = QApplication.instance() or QApplication(sys.argv)
    lock = QLockFile(str(Path(QStandardPaths.writableLocation(QStandardPaths.TempLocation))/"ZeroGeminiSession.lock"))
    if not lock.tryLock(0):
        return 1
    app.setStyleSheet("""
    QWidget { background:#11191e; color:#e4ecee; font:14px 'Segoe UI'; }
    QLineEdit,QComboBox,QPlainTextEdit { border:1px solid #31414b; border-radius:8px;
        background:#18242b; padding:9px; selection-background-color:#256757; }
    QPlainTextEdit {font:13px 'Cascadia Mono';}
    QPushButton {padding:10px 15px; border:1px solid #394950; border-radius:8px; background:#23323b;}
    QPushButton:hover {background:#314754}
    QPushButton#primary {background:#9ee6c9; color:#0c3229; font-weight:600; border:none;}
    QPushButton:disabled,QPushButton#primary:disabled {color:#789099; background:#1a272e;}
    """)
    panel = Panel()
    panel.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
