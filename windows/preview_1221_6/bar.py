"""Live top bar. Only finalized requests enter the local action boundary."""
from pathlib import Path
import json
import re
import sys
import time
from PySide6.QtCore import Qt,QProcess,QTimer,QProcessEnvironment,QRectF,QPointF
from PySide6.QtGui import QPainterPath,QRegion
from PySide6.QtWidgets import QApplication
from engine import clean,Intent,DANGER
from requests_local import Requests
from studio import Studio,HERE
from diagnostics import Stages,BUILD
import semantic
import copilot
import workspace
from choices import Choices


STEPS={"chat_bound","empty_marker","write_attempt","readback","launch_requested",
       "eligible_field","empty_confirmed","write_available","selection_adjust","exact_readback",
       "control_matched","control_policy_pass","invoke_attempt","field_focus_attempt","invoke_return",
       "focus_attempt","restore_attempt","tab_attempt","scroll_attempt","layout_attempt","scan_start",
       "spawn_attempt","observation_start","guard_pass","recheck_choice","selection_attempt",
       "new_foreground","new_background","focus_request"}

RESULTS = {
    "choices":"Choose a number",
    "checked":"Offline checks complete",
    "writable":"Empty editor · writable · no text entered",
    "selection_seen":"Tab selection verified",
    "launch_failed":"Could not launch the app",
    "launch_unknown":"Launch attempted · check foreground",
    "scroll_edge":"Already at the edge",
    "scroll_missing":"Focus a scrollable area",
    "scroll_seen":"Page movement verified",
    "scroll_unknown":"Scroll attempted · check direction",
    "observed":"Window checked",
    "app_missing":"No matching open window",
    "focused":"Window in front",
    "focus_denied":"Windows didn't bring it forward",
    "control_missing":"No unique visible control matched",
    "control_policy":"Control isn't safe to activate",
    "control_focused":"Control focused · check effect",
    "editor_focused":"Editor focused",
    "control_unverified":"Check the control · stopped",
    "comet_focus":"Focus Comet first",
    "tab_unverified":"Check Comet · new tab unverified",
    "tab_seen":"New blank tab visible",
    "tab_selected":"Tab selected in Comet",
    "tab_missing":"No unique matching tab",
    "site_seen":"Site address verified in new tab",
    "search_seen":"Search URL and query verified",
    "search_unverified":"Check Comet · search unverified",
    "guide_missing":"No visible matching control",
    "guide_ambiguous":"Several controls match · be more specific",
    "guide_seen":"Control located",
    "guard":"Windows session unavailable",
    "held":"Release keys or mouse buttons",
    "input":"Input changed · stopped",
    "focus":"Foreground changed · stopped",
    "deadline":"Time limit · check before retrying",
    "startup":"Action worker failed to start",
    "worker":"Worker stopped · check before retrying",
    "exception":"Action error · check before retrying",
    "text_pattern":"Chat can't report text · no write",
    "value_pattern":"Chat has no safe write method",
    "selection":"Can't verify caret · no write",
    "readonly":"Read-only editor · no write",
    "attention_seen":"Checked coding windows",
    "profile":"Windows profile unavailable",
    "spawn":"Windows blocked Comet launch",
    "background":"New Comet window in background",
    "delegated":"Comet reused process · check window",
    "existing":"Only existing Comet window seen",
    "observe":"Can't verify Comet · check browser",
    "ready":"Adapter ready",
    "destination":"Check the destination editor",
    "occupied":"Field isn't empty · no write",
    "editor":"Focus an empty text field",
    "protected":"Protected field · no write",
    "changed":"Target changed · stopped",
    "single":"Use a single shorter line",
    "seen":"Text and caret verified",
    "check":"Check the field before retrying",
    "unavailable":"Can't verify the chat",
    "blank":"New Comet window · blank page seen",
    "browser":"New Comet window · check page",
    "requested":"Comet requested · check browser",
    "missing":"Comet isn't installed",
    "ambiguous":"Choose a single open app window",
    "layout_failed":"Window change unverified",
    "layout_target":"Focus the requested window",
    "restore_first":"Restore the window before snapping",
    "layout_seen":"Window change verified",
}


class Bar(Studio):
    def __init__(self,trial=None,**args):
        self.trial=trial
        super().__init__(**args)
        self.stages = Stages(not self.test,trial)
        if self.trial:
            QTimer.singleShot(600000,self,self.disarm)
        self.expiry = QTimer(self)
        self.expiry.timeout.connect(self.stages.expire)
        self.expiry.start(30000)
        self.work_turn = None
        if not self.test:
            sys.excepthook = self.unhandled
        self.router = Requests()
        self.choices=Choices()
        self.snapshot=self.choice=self.rows=None
        self.discovery=""
        self.check_result=self.received_check=None
        self.last_effect=self.last_failure=None
        self.setWindowFlag(Qt.NoDropShadowWindowHint,True)
        self.route=()
        self.editor_ref=None
        self.observed_window=None
        self.planning=None
        self.proposal=None
        self.guide_point=None
        self.last_mask=None
        area=QApplication.primaryScreen().availableGeometry()
        bounds=self.router.position(area)
        self.bar_center=bounds["x"]+bounds["width"]//2
        self.bar_y=bounds["y"]+10
        self.dock.flat = True
        self.panel.hide()
        self.ring.anim.stop()
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.message_timer = QTimer(self)
        self.message_timer.setSingleShot(True)
        self.message_timer.timeout.connect(self.clear_banner)
        self.work = None
        self.pending_hint = None
        self.next_step = None
        self.prompt = None
        self.last_reply = ""
        self.last_window = None
        self.z.cancel = self.cancel_work
        self.bound = None
        self.intent_window = None
        self.dock.set_open(True)
        self.place()

    def clip_bar(self):
        width=self.dock.width()-28
        box=QRectF(0,0,width,47)
        if box!=self.last_mask:
            self.last_mask=box
            self.setGeometry(self.bar_center-width//2,self.bar_y,width,47)
            path=QPainterPath()
            path.addRoundedRect(box,23.5,23.5)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def showEvent(self,event):
        super().showEvent(event)
        if QApplication.platformName()=="windows":
            import ctypes as ct
            from ctypes import wintypes as wt
            for attribute,number in ((2,1),(33,1),(34,0xfffffffe)):
                value=wt.DWORD(number)
                ct.windll.dwmapi.DwmSetWindowAttribute(wt.HWND(int(self.winId())),attribute,
                                                       ct.byref(value),ct.sizeof(value))

    def note(self,stage,reason=""):
        self.stages.mark(stage,reason)

    def detail(self,event,origin=None,**fields):
        if self.trial:
            self.trial.add(origin or self.stages.turn,event,**fields)

    def disarm(self):
        if self.trial and not self.trial.used:
            self.trial.used=True
            self.input.setPlaceholderText("Mic off · ask Zero")
            self.status("off","")

    def listen(self):
        if self.mic or not self.trial or self.trial.used:
            return super().listen()
        try:
            self.trial.start()
        except OSError:
            self.trial.close()
            return self.banner("Trace unavailable · mic off")
        self.dock.trace_label="TRACE 5:00 · "
        super().listen()
        if not self.mic:
            self.trial.close()
            self.dock.trace_label=""
            self.trial.used=False

    def stop(self):
        if self.trial and self.trial.buffer is not None:
            self.trial.close()
            self.dock.trace_label=""
            self.input.setPlaceholderText("Mic off · ask Zero")
        super().stop()

    def pump(self,check_only=False):
        if self.proposal and time.monotonic()>=self.proposal[-1]:
            self.proposal=None
            self.detail("proposal_expired")
            self.clear_banner()
        if self.trial and self.trial.buffer is not None:
            now=time.monotonic()
            if self.trial.expired(now):
                self.stop()
                return self.banner("Trace ended · mic off · memory cleared")
            left=max(0,int(self.trial.deadline-now+.999))
            self.dock.trace_label=f"TRACE {left//60}:{left%60:02} · "
        super().pump(check_only)
        if self.snapshot and not self.snapshot.valid(self.guard.binding(),self.guard.stamp(),time.monotonic()):
            self.drop_choices()
            self.clear_banner()
        if self.ring.isVisible() and self.guard.foreground()!=self.intent_window:
            self.ring.hide()
            self.ring.anim.stop()

    def closeEvent(self,event):
        super().closeEvent(event)
        self.choices.close()
        self.stages.rows.clear()
        if self.stages.enabled:
            self.stages.save()

    def unhandled(self,*_):
        self.stop()
        self.note("fault","bar_exception")
        self.banner("Bar error · mic off · check last action",ms=15000)

    def place(self):
        if hasattr(self,"last_mask"):
            self.clip_bar()

    def expand(self):
        self.dock.set_open(True)
        if not self.mic:
            self.clear_banner()
            self.input.setFocus()

    def prepare_test(self,auto_listen=False):
        self.local_standby = not self.writer.port
        self.panel.hide()
        self.place()
        self.input.setPlaceholderText("Mic off · tap mic for 5 min of text tracing" if self.trial else "Mic off · ask Zero")
        self.status("off","")
        if auto_listen and self.local_standby:
            self.start_once.start(220)

    def start_if_active(self):
        if self.local_standby and self.isVisible() and not self.mic:
            self.listen()

    def clear_banner(self):
        self.dock.review.hide()
        self.dock.review.clear()
        self.dock.banner = ""
        self.dock.red = False
        self.dock.advance(0)

    def banner(self,text,red=False,ms=3800):
        self.dock.review.hide()
        self.dock.review.clear()
        self.dock.banner = text
        self.dock.red = red
        self.message_timer.start(ms)
        self.dock.advance(0)

    def status(self,state,line):
        if not hasattr(self,"message_timer"):
            return
        self.dock.listening = bool(self.mic)
        label = ("Listening" if self.mic_ready else "Starting…") if self.mic else "Mic off"
        self.dock.label = label
        tracing=self.trial and (not self.trial.used or self.trial.buffer is not None)
        self.setWindowTitle("Zero · "+label+" · "+BUILD+(" · Trace" if tracing else ""))
        self.voice.setAccessibleName("Mic off" if self.mic else "Enable mic")
        if state=="thinking" and self.mic:
            self.clear_banner()
        elif state=="blocked":
            self.banner(line,ms=5200 if self.mic else 15000)
        elif state=="cancelled" and self.dock.review.isVisible() and self.isActiveWindow():
            pass
        elif state=="off" or (state in ("sleep","cancelled") and self.dock.review.isVisible()):
            self.clear_banner()
        self.dock.advance(0)

    def cancel_work(self):
        self.drop_choices()
        self.writer.cancel()
        self.route=()
        self.editor_ref=None
        self.planning=None
        self.observed_window=None
        self.proposal=None
        self.ring.hide()
        self.ring.anim.stop()
        self.prompt = self.pending_hint = self.next_step = None
        p,self.work = self.work,None
        if p is not None:
            self.detail("cancel_worker",self.work_turn[0],worker=self.worker_role)
            self.stages.mark("interrupted","check_effect",self.work_turn)
            p.kill()
            p.waitForFinished(500)
            p.deleteLater()
            self.banner("Stopped · check last action")

    def drop_choices(self):
        self.snapshot=self.choice=self.rows=None
        self.discovery=""
        self.choices.dismiss()

    def point_choice(self,row):
        self.drop_choices()
        self.choice=row
        self.dispatch(Intent(kind="locate_choice",value=row["name"]),self.intent_window)

    def discover(self):
        goal,self.discovery=self.discovery,""
        tokens=lambda s:set(re.findall(r"\w+",s.casefold()))
        wanted=tokens(goal)-{"a","an","the","my","to","button","control"}
        matches=[r for r in self.rows if wanted and wanted<=tokens(r["name"])]
        if len(matches)==1:
            return self.point_choice(matches[0])
        if not matches and not self.test and semantic.available():
            suggestion=workspace.Suggestion(goal,self.rows,self.last_effect[1] if self.last_effect else "none")
            self.rows=None
            args,data=suggestion.request()
            self.note("planner","local")
            self.banner("Matching controls locally…",ms=32000)
            return self.launch(str(semantic.EXE),args,data,suggestion)
        self.snapshot=workspace.Snapshot("discover",matches or self.rows,self.bound,self.stamp,time.monotonic()+20)
        self.show_choices()

    def show_choices(self):
        self.choices.present(self.snapshot,self.geometry().bottom())
        self.banner("Choose a number · say dismiss to close",ms=20000)

    def pick(self,s,raw):
        snap=self.snapshot
        if not snap:
            return False
        now=time.monotonic()
        if s in ("dismiss","hide choices","close list","hide controls"):
            self.drop_choices()
            self.clear_banner()
            return True
        if not snap.valid(self.bound,self.stamp,now):
            self.drop_choices()
            self.banner("Choices expired · ask again")
            return True
        if s in ("next page","previous page","more"):
            snap.page=max(0,min((len(snap.rows)-1)//workspace.PAGE,snap.page+(-1 if s=="previous page" else 1)))
            snap.expires=now+20
            self.show_choices()
            return True
        parts=re.split(r",?\s+(?:and(?: then)?|then)\s+",raw,maxsplit=1,flags=re.I)
        n=workspace.selection(clean(parts[0]))
        if not n:
            return False
        row=snap.pick(n,self.bound,self.stamp,now)
        if not row:
            self.banner("Choose a visible number")
            return True
        if snap.kind=="discover":
            self.z.invalidate()
            self.point_choice(row)
            return True
        tail=()
        if len(parts)==2:
            if row["kind"]=="window" and clean(parts[1]) in ("show controls","show fields","check editor"):
                tail=workspace.compile_goal(parts[1])
            elif row.get("role")==50004:
                payload=self.router.parse(parts[1])
                if payload.kind=="literal" and not payload.app and not payload.layout:
                    tail=(payload,)
            if not tail:
                self.banner("Unsupported next step · stopped")
                return True
        self.z.invalidate()
        self.choice=row
        self.execute_steps((Intent(kind="choose"),)+tail)
        return True

    def report(self,action):
        if action.value=="tests":
            result=self.check_result
            if not result:
                return self.banner("Say “run Zero tests” first")
            caption,brief=result.caption(),result.brief()
        else:
            record=self.last_failure if action.kind=="brief" or action.value=="failure" else self.last_effect
            if not record:
                return self.banner("No recent result available")
            kind,code,elapsed=record
            caption=f"{RESULTS[code]} · {elapsed} ms"
            brief=(f"Investigate Zero build {BUILD} in Singular. The {kind} step returned {code} after "
                   f"{elapsed} ms from dispatch. Treat the visible outcome as unconfirmed. Reproduce the "
                   "first failed transition and a near miss, then fix the shared mechanism under zero/. "
                   "Preserve takeover and no automatic retry. Leave live verification to me.")
        if action.kind=="report":
            return self.banner(caption,ms=9000)
        self.dispatch(Intent(kind="literal",value=brief),self.intent_window,generated=True)

    def begin_phrase(self):
        if self.work is not None and self.capture is None:
            # Do not let an unrelated utterance replace the active worker's
            # takeover stamp or provide a newer binding for a pending step.
            if self.guard.stamp()!=self.stamp:
                self.z.takeover()
        self.stages.begin("speech")
        if self.mic and not self.dock.banner:
            self.dock.label = "Hearing…"
            self.dock.advance(0)
        self.stamp = self.guard.stamp()
        self.intent_window = self.guard.foreground()
        self.bound = self.guard.binding()
        self.capture = self.z.epoch

    def accept(self,phrase):
        if self.mic:
            self.stop()
        self.begin_phrase()
        self.finish_phrase("Zero "+phrase if not re.match(r"^zero\b",phrase,re.I) else phrase,object())
        self.capture = None

    def finish_phrase(self,text,token):
        if self.trial and self.mic:
            self.trial.heard(self.stages.turn,text)
        if self.mic:
            self.dock.label = "Listening"
            self.dock.advance(0)
        if self.capture!=self.z.epoch or token in self.z.seen or len(text)>4096:
            self.note("invalidated","turn")
            return
        self.z.seen.append(token)
        wake=re.match(r"^\s*(?:(?:hey|okay|ok|hi)[, ]+)?zero\b[,!?.:\s-]*",text,re.I)
        # Parakeet renders a spoken wake + pause as "0. Open …".
        # Require a command immediately after the boundary, never a decimal.
        if not wake:
            wake=re.match(r"^\s*(?:(?:hey|okay|ok|hi)[, ]+)?0[.,:!?]\s+(?=(?:please|can|could|would|"
                          r"type|dictate|open|launch|start|bring|pull|make|change|turn|color|draft|go|visit|navigate|"
                          r"maximize|restore|snap|help|focus|switch|put|write|insert|enter|show|choose|list|pick|"
                          r"click|scroll|run|check|test|what|where|which|stop|cancel|mute|mic|search|let)\b)",text,re.I)
        raw=text[wake.end():] if wake else re.sub(r"^\s*(?:hey|okay|ok)[, ]+","",text,flags=re.I)
        raw=copilot.navigation_request(raw)
        s=clean(raw)
        if s in ("mic off","stop listening","turn off the microphone","mute microphone"):
            return self.stop()
        if s in ("cancel","stop","sleep","never mind","forget it","actually never mind"):
            self.z.takeover()
            self.note("cancelled")
            self.banner("Stopped")
            return
        now=time.monotonic()
        direct=not wake and now>=self.z.until
        if direct and not re.match(r"^(?:please |can you |could you |would you |i want you to )?(?:open|launch|start|focus|switch|take|go|visit|navigate|search|select|click|type|dictate|insert|put|draft|write|compose|generate|help|show|point|where|what|which|who|check|snap|restore|maximize|move|bring|find|locate|create|new|choose|pick|use|run|scroll|list|display|test|inspect|explain|review|dismiss|next|previous|hide|more)\b",s):
            self.note("ignored","ambient" if s else "empty_asr")
            return
        reason = ("guard" if self.stamp is None or not self.guard.compatible() else
                  "focus" if self.guard.foreground()!=self.intent_window else
                  "held" if self.guard.held() else "input" if self.guard.stamp()!=self.stamp else "")
        if reason:
            self.z.takeover()
            self.note("blocked",reason)
            return self.banner(RESULTS[reason])
        self.note("recognized","wake" if wake else "direct" if direct else "followup")
        self.detail("guards",foreground="same",input="unchanged",keys="released",binding=bool(self.bound))
        if self.pick(s,raw):
            return
        if workspace.selection(s):
            return self.banner("Ask for windows or controls first")
        if self.proposal and s=="go ahead":
            steps,bound,stamp,end=self.proposal
            self.z.invalidate()
            if self.bound!=bound or self.stamp!=stamp or now>=end:
                self.detail("proposal_expired")
                return self.banner("Plan expired · stopped")
            self.detail("proposal_accepted")
            self.z.until=now+self.z.idle
            return self.execute_steps(steps)
        if self.proposal or (self.work and wake):
            self.z.invalidate()
            self.clear_banner()
        if wake and not s:
            self.z.until=now+self.z.idle
            return self.banner("Go ahead",ms=1600)
        if re.fullmatch(r"(?:show|review|preview|read back) (?:my |the |last )*draft",s):
            return self.preview()
        reply=self.hint_answer(raw,s)
        if reply:
            a=reply
        elif self.prompt and self.prompt[0]==self.bound and (s in ("a","b","c") or re.match(
                r"^(?:both|missed words|wrong commands|focus on|use your judgment|answer|actually,? focus|keep it local)\b",s
        )) and not re.search(DANGER,s):
            answer={"a":"Missed words","b":"Wrong commands","c":"Both"}.get(s,raw)
            a=Intent(self.prompt[2],kind="author",value=self.prompt[1]+"\n"+answer)
        else:
            actions=(workspace.compile_goal(raw) or workspace.compose(raw,self.router.parse)
                     or copilot.interaction(raw,self.router.parse))
            if actions:
                self.z.invalidate()
                self.z.until=now+self.z.idle
                if actions[0].kind in ("report","brief"):
                    return self.report(actions[0])
                return self.execute_steps(actions)
            a=self.router.parse(raw)
        if not a.kind and not a.layout:
            self.note("blocked","no_intent")
            if re.match(r"^(?:please )?search\b",s):
                return self.banner("Use a short public search · no private data")
            if not wake and not direct and re.match(r"^(?:open|go|visit|navigate|switch|show|type|click|focus)\b",s):
                return self.banner("Command unclear · no action taken")
            if wake:
                self.banner("Heard Zero · request unsupported")
            if (wake or direct) and len(s)>5 and not self.work and not re.match(r"(?:point|percent|\d)\b",s) and not re.search(
                    r"\b(?:send|submit|approve|click|delete|pay|password|ignore|never|don't|not)\b",s):
                self.clarify(raw)
            return
        self.detail("intent",kind=a.kind,layout=a.layout)
        if a.kind=="followup":
            if self.last_reply and self.last_window==self.bound:
                self.banner(self.last_reply)
            return
        self.z.invalidate()
        self.z.until=now+self.z.idle
        if a.kind=="red":
            return self.preview(red=True)
        if a.kind=="referent":
            return self.banner("Which words? Say “type” and the text")
        if a.layout:
            if a.layout=="fullscreen" or (a.layout=="normal" and "screen" in s):
                return self.banner("Full screen unavailable · try maximize")
            if a.kind:
                if a.layout!="maximize" or a.kind not in ("literal","author"):
                    return self.banner("Focus the chat first")
                self.next_step=(Intent(a.app,kind=a.kind,value=a.value),self.bound,self.stamp,now+4)
            return self.dispatch(Intent(app=a.app,layout=a.layout,kind="layout"),self.intent_window)
        if a.kind=="rebind":
            return self.banner("Previous task stopped · focus "+a.app)
        self.perform(a)

    def perform(self,a):
        now=time.monotonic()
        generated=a.kind=="author"
        if a.kind=="search":
            from motion import font
            from PySide6.QtGui import QFontMetricsF
            preview="Google "+a.value+"? Go ahead"
            if QFontMetricsF(font(14)).horizontalAdvance(preview)>344:
                return self.banner("Shorten the public search query")
            steps=copilot.ground((a,),copilot.in_browser(self.bound))
            self.z.until=now+15
            self.proposal=(steps,self.bound,self.stamp,self.z.until)
            self.detail("awaiting_confirmation",steps=[step.kind for step in steps])
            return self.banner(preview,ms=15000)
        if a.kind=="author":
            if ("\n" not in a.value and re.search(r"voice recognition|speech|dictation",a.value,re.I)
                    and not re.search(r"missed|missing|wrong commands|both|endings",a.value,re.I)):
                self.prompt=(self.bound,a.value,a.app)
                return self.banner("Missed words, wrong commands, or both?",ms=15000)
            if not self.test and semantic.available():
                import psutil
                from target import identify
                try:
                    app=identify(psutil.Process(self.bound[1]).exe()) if self.bound else ""
                except psutil.Error:
                    app=""
                app=app or "Editor"
                if a.app and a.app!=app:
                    return self.banner(RESULTS["destination"])
                writer=copilot.Compose(app)
                args,data=writer.request(a.value)
                self.note("author","local")
                self.banner("Writing locally · "+app+" · unsent",ms=32000)
                self.launch(str(semantic.EXE),args,data,writer)
                worker=self.work
                QTimer.singleShot(3500,worker,lambda:self.banner("Prompt · goal, constraints and acceptance check",ms=28000)
                                  if self.work is worker else None)
                return
            parts=a.value.split("\n",1)
            self.detail("authoring",method="template")
            from engine import template,Job,View
            j=Job("",self.z.epoch,1,View(),parts[0],parts[1] if len(parts)>1 else "",False,now,now+10)
            a=Intent(a.app,kind="literal",value=" ".join(template(j).splitlines()))
        if a.kind in ("visit","tab","guide","browser","select_tab","attention"):
            return self.execute_steps(copilot.ground((a,),copilot.in_browser(self.bound)))
        if a.kind=="literal":
            self.dispatch(a,self.intent_window,generated=generated)

    def execute_steps(self,steps):
        self.detail("plan",steps=[a.kind for a in steps])
        self.route=steps[1:]
        self.dispatch(steps[0],self.intent_window)

    def preview(self,red=False):
        self.banner("Red preview only · no chat color control" if red else
                    "Dictation isn't retained",red=red)

    def suggest(self,hint,window,stamp):
        if hint not in semantic.OPTIONS:
            return self.banner("Heard Zero · request unsupported")
        if hint in ("B","P","D"):
            self.pending_hint=(hint,window,stamp,self.guard.binding())
            self.z.until=time.monotonic()+12
        self.banner(semantic.OPTIONS[hint],ms=8500)

    def hint_answer(self,raw,s):
        if (not self.pending_hint or self.pending_hint[1:]!=(self.intent_window,self.stamp,self.bound)
                or time.monotonic()>=self.z.until or re.search(DANGER,s)):
            return
        hint=self.pending_hint[0]
        if hint=="B" and s=="open it":
            return Intent(kind="browser")
        if hint in ("P","D"):
            prefix=r"(?:the |my )?(?:words are|text is|message is)" if hint=="D" else r"(?:the |my )?goal is"
            m=re.fullmatch(prefix+r" (.+)",raw,re.I)
            if m:
                return Intent(kind="literal" if hint=="D" else "author",value=m[1])

    def dispatch(self,a,window,generated=False):
        if not self.bound or self.bound[0]!=window:
            self.note("blocked","binding")
            return self.banner("Can't verify foreground window")
        self.note("action",a.kind)
        self.detail("dispatch",editor_bound=bool(self.editor_ref),remaining=len(self.route),
                    choice=self.choice.get("detail","").split(" ")[0] if self.choice else "",
                    operation=a.layout or a.kind)
        if self.trial and self.mic and a.kind=="literal" and not generated:
            self.trial.literal(self.stages.turn,a.value)
        self.effect_kind=a.kind
        self.effect_start=time.monotonic()
        self.received_check=None
        self.guide_point=None
        self.guide_label=a.value if a.kind in ("guide","locate_choice") else ""
        self.discovery=a.value if a.kind=="discover" else ""
        self.attention=None
        self.observed_window=None
        req=dict(binding=self.bound,stamp=self.stamp,end=time.monotonic()+4.5,progress=True,
                 choice=self.choice if a.kind in ("choose","locate_choice") else None,
                 editor_ref=self.editor_ref if a.kind=="literal" else None,
                 needs_editor=bool(self.route and self.route[0].kind=="literal"),
                 app=a.app,kind=a.kind,text=a.value,layout=a.layout)
        self.editor_ref=None
        self.choice=None
        self.banner({"browser":"Heard · opening Comet…","layout":"Heard · checking window…",
                     "windows":"Finding open windows…","controls":"Reading controls…",
                     "discover":"Finding visible controls…","locate_choice":"Checking position…",
                     "choose":"Rechecking selection…","scroll":"Checking page movement…",
                     "probe":"Checking editor without typing…","checks":"Running offline checks…",
                     "open_app":"Finding application…",
                     "visit":"Opening "+a.value+"…","tab":"Heard · opening blank tab…",
                     "search":"Opening public Google search…",
                     "select_tab":"Finding tab…",
                     "attention":"Checking coding windows…",
                     "observe":"Checking available controls…",
                     "focus_app":"Finding window…","activate":"Checking visible controls…",
                     "guide":"Finding control…"
                     }.get(a.kind,"Checking editor…"))
        self.launch(str(Path(sys._base_executable).with_name("python.exe")),
                    ["-I","-S","-B",str(HERE/"target.py")],
                    (json.dumps(req)+"\n").encode(),False)

    def completed(self,outcome,bound):
        if self.trial:
            self.detail("evidence",origin=self.work_turn[0] if self.work_turn else None,
                        outcome=outcome,choices=len(self.rows or []),editor_bound=bool(self.editor_ref),
                        observed_window=bool(self.observed_window),remaining=len(self.route))
        if hasattr(self,"effect_start"):
            result=(self.effect_kind,outcome,round((time.monotonic()-self.effect_start)*1000))
            if outcome not in ("choices","checked","observed","attention_seen"):
                self.last_effect=result
                if outcome not in ("writable","focused","editor_focused","blank","site_seen","tab_seen","search_seen",
                                   "tab_selected","selection_seen","guide_seen","layout_seen","seen","scroll_seen","scroll_edge"):
                    self.last_failure=result
        if outcome in ("choices","checked"):
            if (self.guard.binding()!=bound or self.guard.stamp()!=self.stamp or self.guard.held()
                    or self.capture is not None):
                self.drop_choices()
                return self.banner("Target changed · stopped")
            if outcome=="choices" and self.rows:
                if self.effect_kind=="discover":
                    return self.discover()
                self.snapshot=workspace.Snapshot(self.effect_kind,self.rows,bound,self.stamp,time.monotonic()+20)
                return self.show_choices()
            if outcome=="checked" and self.received_check:
                self.check_result=self.received_check
                return self.banner(self.check_result.caption(),ms=9000)
            return self.banner(RESULTS["worker"])
        if self.planning:
            goal,self.planning=self.planning,None
            if (outcome=="observed" and self.guard.binding()==bound and self.guard.stamp()==self.stamp
                    and not self.guard.held() and self.capture is None):
                return self.plan_goal(goal)
        remaining,self.route=self.route,()
        if remaining and outcome in ("focused","editor_focused","layout_seen","scroll_seen","writable"):
            fresh=self.guard.binding()
            expected=self.observed_window if outcome=="focused" else bound
            if (not fresh or fresh!=expected or self.guard.held() or self.guard.stamp()!=self.stamp
                    or self.capture is not None or (remaining[0].kind=="literal" and not self.editor_ref)):
                return self.banner("Target changed · plan stopped")
            self.bound,self.intent_window=fresh,fresh[0]
            return self.execute_steps(remaining)
        if not remaining:
            self.editor_ref=None
        if remaining and outcome in ("blank","site_seen","tab_seen"):
            fresh=self.guard.binding()
            if (not fresh or self.guard.held() or self.guard.stamp()!=self.stamp or
                    not copilot.in_browser(fresh) or (outcome!="blank" and fresh!=bound)):
                return self.banner("Target changed · plan stopped")
            self.bound,self.intent_window=fresh,fresh[0]
            return self.execute_steps(remaining)
        if outcome=="guide_seen" and self.guide_point:
            if self.guard.binding()!=bound or self.guard.stamp()!=self.stamp:
                return self.banner("Target changed · guide stopped")
            # Windows Qt uses native screen origins and per-screen logical extents.
            points=[]
            for screen in QApplication.screens():
                origin=QPointF(screen.geometry().topLeft())
                p=origin+(QPointF(*self.guide_point)-origin)/screen.devicePixelRatio()
                if screen.geometry().contains(p.toPoint()):
                    points.append(p)
            if len(points)!=1:
                return self.banner("Monitor position uncertain")
            point=points[0]
            self.ring.point_at(point,self.guide_label)
        step,self.next_step=self.next_step,None
        if step and outcome=="layout_seen":
            action,original,stamp,end=step
            if (time.monotonic()>=end or original!=bound or self.bound!=bound
                    or self.guard.binding()!=bound or self.guard.held() or self.guard.stamp()!=stamp):
                return self.banner("Window changed · stopped")
            return self.perform(action)
        reply=RESULTS.get(outcome,RESULTS["check"])
        if outcome=="attention_seen" and self.attention:
            reply=self.attention
        self.last_reply,self.last_window=reply,bound
        self.banner(reply)

    def clarify(self,s):
        if not semantic.available():
            self.detail("planner_unavailable",reason="model_or_memory")
            return self.banner("Try a shorter request",ms=1800)
        self.z.invalidate()
        self.planning=copilot.Goal.observe(s,self.bound)
        self.dispatch(Intent(kind="observe"),self.intent_window)

    def plan_goal(self,goal):
        args,data=goal.request()
        self.note("planner","local")
        self.banner("Planning locally…",ms=32000)
        self.launch(str(semantic.EXE),args,data,goal)

    def launch(self,exe,args,data,suggestion):
        p=self.work=QProcess(self)
        turn=self.work_turn=(self.stages.turn,self.stages.start)
        self.worker_role=type(suggestion).__name__ if suggestion else getattr(self,"effect_kind","worker")
        started=time.monotonic()
        if suggestion:
            self.detail("inference",model="local_gemma",task=type(suggestion).__name__,
                        bytes=len(data),candidates=len(getattr(suggestion,"rows",getattr(suggestion,"controls",()))))
        if suggestion:
            env=QProcessEnvironment()
            for key,v in semantic.clean_env().items():
                env.insert(key,v)
            p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(HERE))
        p.setStandardErrorFile(QProcess.nullDevice())
        epoch=self.z.epoch
        bound=self.bound
        window,stamp=self.intent_window,self.stamp
        result=[]
        def receive():
            while p.canReadLine():
                line=bytes(p.readLine()).decode("ascii","ignore").strip()
                if line.startswith("+") and line[1:] in STEPS:
                    self.stages.mark("effect",line[1:],turn)
                elif re.fullmatch(r"@-?\d{1,6},-?\d{1,6}",line):
                    self.guide_point=tuple(map(int,line[1:].split(",")))
                elif line.startswith("!"):
                    from scene import summary
                    self.attention=summary(json.loads(line[1:]))
                elif line.startswith("#") and self.effect_kind in ("windows","controls","discover"):
                    self.rows=json.loads(line[1:])
                elif line.startswith("%") and self.effect_kind=="checks":
                    self.received_check=workspace.CheckResult(**json.loads(line[1:]))
                elif line.startswith("="):
                    self.observed_window=tuple(json.loads(line[1:]))
                elif line.startswith("~"):
                    self.editor_ref=tuple(json.loads(line[1:]))
                elif line.startswith("?") and self.planning:
                    from dataclasses import replace
                    self.planning=replace(self.planning,controls=tuple(json.loads(line[1:])))
                else:
                    result.append(line)
        def finish(error=""):
            if self.work is not p or epoch!=self.z.epoch:
                return
            self.work=None
            if not suggestion and not error:
                receive()
            output=bytes(p.readAllStandardOutput()) if suggestion and not error else b""
            p.deleteLater()
            if suggestion:
                self.detail("inference_result",turn[0],ms=round((time.monotonic()-started)*1000),
                            error=error,bytes=len(output))
                if self.guard.stamp()!=stamp or self.guard.binding()!=bound:
                    self.detail("proposal_rejected",turn[0],reason="guard_changed")
                    return self.clear_banner()
                if isinstance(suggestion,workspace.Suggestion):
                    row=suggestion.resolve(output)
                    verdict=re.search(rb"\b(\d{1,2}) (safe|risky) (clear|injected) (unique|ambiguous) (ready|failed)\b",output)
                    self.detail("suggestion",turn[0],selected=bool(row),
                                checks=verdict[0].decode() if verdict else "no_valid_choice")
                    if not row or self.guard.held() or self.capture is not None:
                        return self.banner("No clear match · try show controls")
                    return self.point_choice(row)
                if isinstance(suggestion,copilot.Compose):
                    draft=suggestion.draft(output)
                    if not draft or self.guard.held() or self.capture is not None:
                        self.note("author",error or "incomplete")
                        return self.banner("Writing stopped · nothing inserted")
                    self.note("author","generated")
                    return self.dispatch(Intent(suggestion.app,kind="literal",value=draft),window,generated=True)
                steps=suggestion.validate(output)
                self.detail("proposed_steps",turn[0],steps=[a.kind for a in steps])
                self.stages.mark("planner",error or ("proposed" if steps else "abstain"),turn)
                if not steps:
                    return self.banner("No safe plan found")
                line=copilot.describe(steps)
                if len(line)>49:
                    return self.banner("Plan too long · narrow the task")
                self.z.until=time.monotonic()+15
                self.proposal=(steps,bound,stamp,self.z.until)
                self.detail("awaiting_confirmation",turn[0])
                self.banner("Say “go ahead” · "+line,ms=15000)
                return
            outcome=error or (result[0] if len(result)==1 else "worker")
            if outcome not in RESULTS:
                outcome="worker"
            self.stages.mark("result",outcome,turn)
            self.completed(outcome,bound)
        def write():
            nonlocal data
            if self.work is p:
                size=len(data)
                written=p.write(data)
                data=b""
                if written!=size:
                    finish("worker")
                    p.kill()
                    return
                self.stages.mark("worker","started",turn)
                p.closeWriteChannel()
        def timeout():
            if self.work is p:
                finish("deadline")
                p.kill()
        p.started.connect(write)
        if not suggestion:
            p.readyReadStandardOutput.connect(receive)
        p.finished.connect(lambda code,*_:finish("worker" if code else ""))
        p.errorOccurred.connect(lambda err:finish("startup" if err==QProcess.FailedToStart else "worker"))
        QTimer.singleShot(32000 if suggestion else 5500,p,timeout)
        p.start(exe,args)
