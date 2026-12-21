"""Disposable Qt target and non-activating companion. No keyboard or pointer synthesis."""
import os
import sys
import time
import json
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QPointF, QPoint, QProcess, QEvent, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPlainTextEdit,
                               QPushButton,QApplication,QGraphicsOpacityEffect)
from motion import Ring, Dock, bound
from engine import Zero, View
from writer import Writer

HERE = Path(__file__).resolve().parent
FIRST = "Zero, put Codex full screen and help me write a prompt to fix voice recognition in Singular."
SECOND = "Both, especially the last few words. Keep it local. Actually, focus on missing endings first."


class Composer(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.sends = self.changes = self.keys = 0
        self.textChanged.connect(self.changed)
        self.setPlaceholderText("Your unsent draft will appear here")

    def changed(self):
        self.changes += 1

    def keyPressEvent(self,e):
        self.keys += 1
        if e.key() in (Qt.Key_Return,Qt.Key_Enter):
            self.sends += 1
        super().keyPressEvent(e)


class Practice:
    def __init__(self, host):
        self.host = host
        self.focus_epoch = 0
        self.fault = ""

    def observe(self,app):
        h = self.host
        c = h.composer
        if app and app!="Codex":
            return None
        cursor = c.textCursor()
        text = c.toPlainText()
        mode = "fullscreen" if h.isFullScreen() else "maximize" if h.isMaximized() else "normal"
        if h.isVisible() and mode=="fullscreen" and h.geometry()!=h.screen().geometry():
            mode = "pending"
        focused = h.isActiveWindow() and c.hasFocus() if h.isVisible() else h.test
        return View(window=id(h),instance=os.getpid(),composer=str(id(c)),changes=c.changes,
                    caret=len(text) if cursor.atEnd() else cursor.position(),selection=len(cursor.selectedText()),
                    focus_epoch=self.focus_epoch,mode=mode,text=text,sent=c.sends,
                    enabled=c.isEnabled() and not c.isReadOnly(),focused=focused,
                    primary=h.screen()==QApplication.primaryScreen(),dpi=round(96*h.devicePixelRatio()),
                    monitor=h.guarded(),held=h.held())

    def execute(self,op,before,value,valid):
        h = self.host
        c = h.composer
        if self.fault=="focus":
            self.focus_epoch += 1
        if before!=self.observe(before.app) or not valid():
            return False
        if op=="insert":
            if self.fault=="delayed":
                QTimer.singleShot(40,lambda:c.insertPlainText(value))
                return
            c.insertPlainText(value)
        elif op in ("fullscreen","maximize","normal"):
            if h.test and not h.isVisible():
                h.setWindowState({"fullscreen":Qt.WindowFullScreen,"maximize":Qt.WindowMaximized,
                                  "normal":Qt.WindowNoState}[op])
            else:
                {"fullscreen":h.showFullScreen,"maximize":h.showMaximized,"normal":h.showNormal}[op]()


STYLE = """
QWidget { background:transparent; color:#202124; font:14px 'Segoe UI'; }
QWidget#paper { background:#fbfbfc; border-radius:24px; border:1px solid #e3e4e8; }
QLabel#title { font:600 15px 'Segoe UI'; }
QLabel#hint { color:#74777d; font-size:12px; }
QPlainTextEdit { background:white; border:1px solid #dedfe3; border-radius:16px; padding:12px;
                 font-size:15px; selection-background-color:#b9d7ff; selection-color:black; }
QPushButton { color:#35373c; border:0; padding:6px 10px; border-radius:12px; font-size:13px; }
QPushButton:hover { background:#e8e9ec; }
QPushButton#action { background:#ebedf0; }
QPushButton#action:hover { background:#dee1e6; }
"""

class Studio(QWidget):
    def __init__(self, *, test=False, reduced=False, writer=None, guard=None, slot=None, idle=45):
        super().__init__()
        self.setWindowTitle("Zero · practice")
        self.setWindowFlags(Qt.Window|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(660,490)
        self.reduced = reduced
        self.setStyleSheet(STYLE)
        self.test, self.guard = test,guard
        self.stamp = None
        self.mic = None
        self.mic_ready = False
        self.local_standby = False
        self.start_once = QTimer(self)
        self.start_once.setSingleShot(True)
        self.start_once.timeout.connect(self.start_if_active)
        self.capture = None
        self.started = 0
        self.ring = Ring(reduced)
        self.writer = writer or Writer()
        self.composer = Composer()
        self.body = Practice(self)
        self.next_check = 0
        self.frame_deadline = float("inf")
        self.slot = slot
        self.z = Zero(self.body,self.writer.submit,self.status,writer=self.writer.label,
                      cancel=self.writer.cancel,idle=idle,save=slot.save if slot else lambda _:None)
        self.dock = Dock(self,reduced)
        self.input = self.dock.input
        self.voice = self.dock.voice
        self.panel = QWidget(self)
        self.panel.setObjectName("paper")
        self.panel.setAttribute(Qt.WA_StyledBackground)
        box = QVBoxLayout(self.panel)
        box.setContentsMargins(20,14,20,15)
        box.setSpacing(12)

        def label(text,name):
            item = QLabel(text)
            item.setObjectName(name)
            item.setTextFormat(Qt.PlainText)
            row.addWidget(item)
            return item

        def button(name,fn,style=""):
            b = QPushButton(name)
            b.setObjectName(style)
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(fn)
            row.addWidget(b)
            return b

        row = QHBoxLayout()
        box.addLayout(row)
        label("Codex   /   Singular","title")
        label("Practice","hint")
        row.addStretch()
        button("Review",self.review)
        button("Reset",self.reset)
        button("Hide",self.collapse)
        box.addWidget(self.composer,1)
        self.reviewbox = QPlainTextEdit()
        self.reviewbox.setReadOnly(True)
        self.reviewbox.setMaximumHeight(86)
        self.reviewbox.hide()
        box.addWidget(self.reviewbox)
        row = QHBoxLayout()
        box.addLayout(row)
        button("Start prompt",lambda:self.accept(FIRST),"action")
        button("Answer",lambda:self.accept(SECOND),"action")
        button("Literal",lambda:self.accept("Zero type literally full screen Codex"),"action")
        row.addStretch()
        self.hint = label(self.writer.label+"  ·  Unsent","hint")
        self.hint.setMaximumWidth(220)
        self.panel_fx = QGraphicsOpacityEffect(self.panel)
        self.panel_fx.setOpacity(1.)
        self.panel.setGraphicsEffect(self.panel_fx)
        self.fade = QPropertyAnimation(self.panel_fx,b"opacity",self)
        self.fade.setDuration(230)
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fold_timer = QTimer(self)
        self.fold_timer.setSingleShot(True)
        self.fold_timer.timeout.connect(self.compact)
        self.place()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pump)
        self.timer.start(20)
        self.composer.installEventFilter(self)
        self.input.installEventFilter(self)
        self.ring.show_state("sleep","")

    def place(self):
        if not hasattr(self,"panel"):
            return
        w = min(628,self.width()-24)
        self.panel.setGeometry((self.width()-w)//2,161,w,min(398,max(200,self.height()-176)))
        self.dock.advance(0)

    def resizeEvent(self,e):
        self.place()
        super().resizeEvent(e)

    def center_top(self,w,h):
        area = QApplication.primaryScreen().availableGeometry()
        w,h = min(w,area.width()),min(h,area.height())
        self.setGeometry(area.center().x()-w//2,area.top()+1,w,h)

    def collapse(self):
        if self.reduced:
            return self.compact()
        self.stop()
        self.dock.set_open(False)
        self.panel.setEnabled(False)
        self.fade.stop()
        self.fade.setStartValue(1.)
        self.fade.setEndValue(0.)
        self.fade.start()
        self.fold_timer.start(280)

    def compact(self):
        self.fold_timer.stop()
        self.stop()
        self.fade.stop()
        self.panel.hide()
        self.input.clearFocus()
        self.dock.set_open(False)
        self.dock.amount = 0
        self.dock.advance(0)
        if self.isFullScreen() or self.isMaximized():
            self.showNormal()
        self.center_top(214,76)
        self.place()

    def expand(self):
        if not self.dock.open:
            self.fold_timer.stop()
            self.fade.stop()
            self.panel.setEnabled(True)
            if self.isFullScreen() or self.isMaximized():
                self.showNormal()
            self.center_top(660,552)
            self.dock.set_open(True)
            self.panel.show()
            self.place()
            if not self.reduced:
                self.fade.setStartValue(0.)
                self.fade.setEndValue(1.)
                self.fade.start()
        if not self.mic:
            self.input.setFocus()
            if not self.reduced:
                QTimer.singleShot(120,self.focus_entry)

    def focus_entry(self):
        if self.dock.open and not self.mic and not self.z.job and not self.z.question and not self.z.until:
            self.input.setFocus()

    def prepare_test(self,auto_listen=False):
        self.local_standby = bool(auto_listen and not self.writer.port)
        self.expand()
        self.status("off","Mic off")
        self.input.setPlaceholderText("Mic off    ·    Click the microphone or type here")
        if self.local_standby:
            self.start_once.start(220)

    def start_if_active(self):
        if (self.local_standby or self.isActiveWindow()) and self.panel.isVisible() and not self.mic:
            self.listen()

    def eventFilter(self,obj,e):
        if e.type()==QEvent.KeyPress and e.key()==Qt.Key_Escape:
            self.stop()
        if obj==self.input and e.type()==QEvent.KeyRelease and e.key() in (Qt.Key_Return,Qt.Key_Enter):
            if getattr(self,"pending",None):
                phrase,self.pending = self.pending,None
                self.accept(phrase)
        if obj==self.composer and e.type()==QEvent.FocusOut:
            if self.z.question and not self.mic and QApplication.focusWidget()==self.input:
                # The practice question has an explicit, dedicated answer field.
                return super().eventFilter(obj,e)
            self.body.focus_epoch += 1
        if obj==self.input and e.type()==QEvent.FocusOut and QApplication.focusWidget()!=self.composer:
            self.body.focus_epoch += 1
        return super().eventFilter(obj,e)

    def changeEvent(self,event):
        if event.type()==QEvent.ActivationChange and hasattr(self,"body") and not self.isActiveWindow():
            self.body.focus_epoch += 1
            if self.local_standby:
                # A passive choices window can cause a Qt activation event. Only
                # ignore it when the original Windows foreground and stamp agree.
                menu=getattr(self,"snapshot",None)
                if (menu and menu.valid(self.guard.binding(),self.guard.stamp(),time.monotonic())
                        and not self.held()):
                    return super().changeEvent(event)
                if (getattr(self,"work",None) is not None and getattr(self,"effect_kind","") in ("focus_app","open_app","choose","browser")
                        and self.guarded() and not self.held()):
                    return super().changeEvent(event)
                interrupted = self.capture is not None or getattr(self,"work",None) is not None
                self.stamp = self.capture = None
                self.started = time.monotonic()
                self.z.takeover()
                if interrupted:
                    self.note("invalidated","activation")
                    self.status("blocked","Focus changed · check last action")
            elif self.mic:
                self.stop()
        super().changeEvent(event)

    def guarded(self):
        return self.test or (self.guard is not None and self.stamp is not None and self.guard.stamp()==self.stamp)

    def held(self):
        return self.guard.held() if self.guard else False

    def status(self,state,line):
        self.dock.listening = bool(self.mic)
        self.dock.label = ("Listening" if self.mic_ready else "Starting…") if self.mic else "Ask Zero"
        mode = self.dock.label if self.mic else "Mic off"
        self.setWindowTitle("Zero · practice · "+mode)
        self.dock.advance(0)
        self.dock.update()
        rect = self.panel.rect()
        rect.moveTopLeft(self.panel.mapToGlobal(QPoint(23,0)))
        self.ring.origin = QPointF(self.dock.mapToGlobal(QPoint(39,34)))
        self.ring.show_state(state,line,rect)
        if self.isVisible() and QApplication.platformName()!="offscreen":
            self.ring.show()

    def accept(self,phrase):
        if self.mic:
            self.stop()
        self.composer.setFocus()
        self.stamp = self.guard.stamp() if self.guard else None
        self.z.final(phrase)

    def enter(self):
        phrase = self.input.text()
        self.input.clear()
        if self.guard and self.held():
            self.pending = phrase
            return
        self.accept(phrase)

    def review(self):
        self.stop()
        try:
            text = self.z.draft or (self.slot.read() if self.slot else "")
        except Exception:
            text = "Recovery unavailable."
        self.reviewbox.setPlainText(text or "No draft in this session.")
        self.reviewbox.setVisible(not self.reviewbox.isVisible())

    def reset(self):
        self.stop()
        self.composer.clear()
        self.reviewbox.hide()
        self.z.uncertain.clear()
        self.hint.setText(self.writer.label+"  ·  Unsent")
        if self.isVisible():
            self.showNormal()
        self.composer.setFocus()

    def pump(self,check_only=False):
        if self.mic and not self.local_standby and not self.isActiveWindow():
            self.stop()
            self.status("blocked","Practice lost focus · mic off")
            return
        if self.mic and time.monotonic()>=self.next_check:
            self.next_check = time.monotonic()+1
            if time.monotonic()>self.frame_deadline:
                self.audio_fault("frames")
                return
            if not self.guard.compatible():
                self.note("blocked","guard")
                self.stop()
                self.status("blocked","Session unavailable · mic off")
        if self.guard and self.stamp is not None and not self.guarded():
            interrupted = self.capture is not None or getattr(self,"work",None) is not None
            self.stamp = None
            self.capture = None
            self.started = time.monotonic()
            if self.mic or self.z.pending or (self.z.job and not self.z.question):
                self.z.takeover()
            elif self.z.question:
                # No edit is armed. A manual answer must still match the initial editor.
                self.writer.cancel()
                self.z.job = None
            if interrupted:
                self.note("invalidated","input")
                self.status("blocked","Input changed · check before retrying")
        if check_only or self.capture is not None:
            return
        self.z.tick()
        while not self.writer.results.empty():
            self.z.done(*self.writer.results.get_nowait())
        if self.z.state=="blocked" and self.z.draft:
            self.hint.setText("Draft held · Review")

    def listen(self):
        self.start_once.stop()
        if not self.dock.open:
            self.expand()
        if self.mic:
            return self.stop()
        if not self.guard or not self.guard.available() or self.held():
            self.note("blocked","guard_or_held")
            return self.status("blocked","Check V1, free memory and held keys")
        self.z.takeover()
        self.composer.setFocus()
        self.stamp = self.guard.stamp()
        self.started = time.monotonic()
        self.frame_deadline = self.started+35
        self.note("mic","starting")
        self.mic = p = QProcess(self)
        p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(lambda:self.consume(p))
        p.finished.connect(lambda *_:self.ended(p))
        p.errorOccurred.connect(lambda *_:self.ended(p))
        self.voice.setToolTip("Mic off")
        self.status("thinking","Loading local speech")
        p.started.connect(lambda:p.write(b"practice\n") if self.mic is p else None)
        timing=["--timing"] if getattr(self,"trial",None) and self.trial.buffer is not None else []
        p.start(str(Path(sys._base_executable).with_name("python.exe")),
                ["-I","-S","-B",str(HERE/"voice.py"),"--practice-mic"]+timing)

    def note(self,stage,reason=""):
        pass

    def audio_fault(self,reason):
        errors = {"frames":"No mic frames","device":"Mic could not open","model":"Speech model failed",
                  "decoder":"Recognition failed","startup":"Speech worker failed","exit":"Speech worker exited"}
        self.stop()
        self.note("fault",reason if reason in errors else "unknown")
        self.status("blocked",errors.get(reason,"Mic error")+" · mic off")

    def consume(self,p):
        while self.mic is p and p.canReadLine():
            kind,text,when = json.loads(bytes(p.readLine()))
            if kind in ("ready","pulse"):
                self.frame_deadline = when+5
                if kind=="pulse":
                    continue
            if kind=="fault":
                return self.audio_fault(text)
            self.pump(check_only=True)
            if self.mic is not p:
                continue
            if kind=="ready":
                self.mic_ready = True
                self.note("frames","waiting_vad")
                self.status("listening","Say Zero")
            elif kind=="decode":
                if getattr(self,"trial",None):
                    self.detail("parakeet",segment_ms=text[0],decode_ms=text[1],
                                queue_ms=max(0,round((time.monotonic()-when)*1000)))
            elif kind in ("gap","discard"):
                self.capture = None
                self.z.takeover()
                self.note("invalidated",kind)
                if kind=="gap":
                    self.status("blocked","Audio gap · phrase skipped")
                else:
                    self.status("listening","Listening")
            elif when<self.started or time.monotonic()-when>2:
                self.note("invalidated","stale")
                self.capture = None
                self.status("blocked","Delayed speech · skipped")
            elif kind=="start":
                self.begin_phrase()
            elif kind=="final" and self.capture is not None:
                self.note("final")
                self.finish_phrase(text,token=(id(p),when))
                self.capture = None
            else:
                self.note("invalidated","no_start")
                self.capture = None

    def begin_phrase(self):
        if self.stamp is None:
            self.stamp = self.guard.stamp()
        self.capture = self.z.epoch
        self.status("listening","Listening")

    def finish_phrase(self,text,token):
        self.z.final(text,epoch=self.capture,token=token)
        if self.z.state=="off":
            self.stop()

    def ended(self,p):
        if self.mic is p:
            self.audio_fault("exit" if self.mic_ready else "startup")

    def stop(self):
        self.start_once.stop()
        unconfirmed = self.writer.port and self.z.job is not None
        self.pending = None
        p,self.mic = self.mic,None
        self.mic_ready = False
        if p:
            p.kill()
            p.waitForFinished(1000)
            p.deleteLater()
            self.note("mic","off")
        self.capture = self.stamp = None
        self.voice.setToolTip("Enable mic")
        self.z.takeover()
        self.status("off","Local stop · writer cancellation unconfirmed" if unconfirmed else "Stopped · mic off")

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape:
            self.stop()
        super().keyPressEvent(event)

    def closeEvent(self,event):
        self.fold_timer.stop()
        self.timer.stop()
        self.ring.anim.stop()
        self.dock.timer.stop()
        self.stop()
        self.writer.close()
        self.ring.close()
        super().closeEvent(event)
