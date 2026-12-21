"""Zero's single-threaded policy. Workers return data, never executable steps."""
from collections import deque
from dataclasses import dataclass, replace
from time import monotonic
from uuid import uuid4
import re


@dataclass(frozen=True)
class View:
    app: str = "Codex"
    project: str = "Singular"
    thread: str = "practice"
    window: int = 1
    instance: int = 1
    composer: str = "draft"
    focus_epoch: int = 0
    mode: str = "normal"
    text: str = ""
    changes: int = 0
    caret: int = 0
    selection: int = 0
    sent: int = 0
    dpi: int = 96
    unique: bool = True
    primary: bool = True
    monitor: bool = True
    focused: bool = True
    enabled: bool = True
    held: bool = False
    password: bool = False
    admin: bool = False
    dialog: bool = False

    def safe(self):
        return (self.app in APPS.values() and self.project and self.thread and self.window
                and self.instance and self.unique and self.primary and self.monitor and self.focused
                and self.enabled and not (self.admin or self.password or self.dialog or self.held))

    def empty(self):
        return self.safe() and self.composer and not (self.text or self.caret or self.selection)


@dataclass(frozen=True)
class Intent:
    app: str = ""
    layout: str = ""
    kind: str = ""
    value: str = ""


APPS = {"codex":"Codex", "codecs":"Codex", "freebuff":"Freebuff",
        "free buff":"Freebuff", "antigravity":"Antigravity", "anti gravity":"Antigravity"}
APP = r"(codex|codecs|free ?buff|anti ?gravity)"
FULL = r"full ?screen"
PREFIX = r"^(?:please |i want you to |can you |could you )"
DANGER = r"\b(?:send|submit|approve|press enter|press return|confirm|click allow)\b"


def clean(s):
    return " ".join(s.casefold().split()).rstrip(" .!?")


def plan(raw, chained=False):
    raw = re.sub(PREFIX, "", raw.lstrip(), count=1, flags=re.I)
    s = clean(raw)
    literal = re.match(r"(?:type literally|dictate literally) (.+)\Z", raw, re.I | re.S)
    if literal:
        return Intent(kind="literal", value=literal[1])
    if re.search(DANGER, s):
        return Intent()
    command = re.sub(r"(?:,? please| for me)$","",s)
    if re.fullmatch(r"(?:open|launch|start)(?: up)? (?:(?:a|the|my|a new|my default) )?(?:(?:web |internet )?browser|comet(?: browser)?)",command):
        return Intent(kind="browser")
    if re.fullmatch(r"(?:make|turn|change|set|color) (?:it|that|this|(?:the |my |this |that )?text(?: colou?r)?)(?: to| into)? red",command):
        return Intent(kind="red")
    m = re.fullmatch(r"(?:type|put) this (?:in|into) (?:the )?"+APP+r"(?: box| composer)?", s)
    if m:
        return Intent(APPS[m[1]], kind="referent")
    m = re.fullmatch(r"(?:type|dictate) (.+)", raw, re.I | re.S)
    if m:
        value = m[1]
        addressed = re.fullmatch(r"(.+?) (?:in|into) (?:the )?"+APP+
                                 r"(?: box| composer| chat| chat box)?[.!?]?",value,re.I)
        if addressed and clean(addressed[1]) not in ("this","it","that") and not re.search(
                r"\b(?:actually|instead|and then)\b",addressed[1],re.I):
            return Intent(APPS[clean(addressed[2])],kind="literal",value=addressed[1])
        if chained:
            value = re.sub(r" in (?:the )?box[.!?]?$", "", value, flags=re.I)
        if clean(value) in ("it","this","that","this in the box","") or re.search(
                r"\b(?:actually|instead|and then)\b| (?:in|into) (?:the )?"+APP+r"\b", value, re.I):
            return Intent(kind="referent")
        return Intent(kind="literal", value=value)
    m = re.fullmatch(r"(?:help me (?:write|draft)|write|draft|create) (?:a )?prompt (?:to |for )?(.+)", raw, re.I | re.S)
    if m:
        return Intent(kind="author", value=m[1])
    m = re.fullmatch(r"brief "+APP+r" (.+)", raw, re.I | re.S)
    if m:
        return Intent(APPS[clean(m[1])],kind="author",value=m[2])
    if not chained:
        parts = re.split(r",? and ", raw, maxsplit=1, flags=re.I)
        if len(parts)==2:
            first, second = (plan(p, True) for p in parts)
            if first.layout and second.kind in ("literal","author") and not second.app:
                return replace(second, app=first.app, layout=first.layout)
            return Intent()
    for pattern, op in (
            (FULL+r" (?:the )?"+APP+r"(?: window)?","fullscreen"),
            (r"(?:put|make) (?:the )?"+APP+r"(?: window)? (?:in )?"+FULL+r"(?: mode)?","fullscreen"),
            (r"maximize (?:the )?"+APP+r"(?: window)?","maximize"),
            (r"(?:switch to|focus) (?:the )?"+APP+r"(?: window)?","focus"),
            (r"take "+APP+r" out of "+FULL,"normal"),
            (r"actually[ ,]+use "+APP,"rebind")):
        m = re.fullmatch(pattern,s)
        if m:
            return Intent(APPS[m[1]],layout=op) if op!="rebind" else Intent(APPS[m[1]],kind=op)
    if re.fullmatch(r"exit full ?screen|restore this window",s):
        return Intent(layout="normal")
    if s=="make this window full screen":
        return Intent(layout="fullscreen")
    return Intent()


@dataclass(frozen=True)
class Job:
    id: str
    epoch: int
    revision: int
    target: View
    goal: str
    answer: str
    outline: bool
    started: float
    deadline: float


def template(j):
    parts = [j.goal]
    if j.answer:
        parts.append(j.answer)
    if re.search(r"voice recognition|dictation|speech",j.goal,re.I):
        parts.append("Trace the failure from speech detection through final transcription and delivery. "
                     "Find the first stage where the expected words or command differ. "
                     "Reproduce it with a failing fixture and a nearby passing case. "
                     "Make the smallest fix and report what you verified.")
        if re.search(r"endings|last few words",j.answer,re.I):
            parts.append("Start with a phrase whose final words change its meaning. "
                         "Compare the retained ending and the delivered text before and after the fix.")
    elif not j.outline:
        parts.append("Explain your approach and how to check the result.")
    return "\n\n".join(parts)


class Zero:
    def __init__(self, body, submit, notify=lambda *_:None, save=lambda *_:None,
                 clock=monotonic, idle=45, writer="Offline template", cancel=lambda:None):
        self.body, self.submit, self.notify, self.save = body, submit, notify, save
        self.clock, self.idle, self.writer, self.cancel = clock, idle, writer, cancel
        self.events = deque(maxlen=240)
        self.session = uuid4().hex
        self.epoch = self.turn = self.task = self.rev = self.op = 0
        self.until = 0
        self.job = self.brief = self.question = None
        self.pending = None
        self.state, self.message, self.draft = "sleep", "Say Zero", ""
        self.seen = deque(maxlen=256)
        self.uncertain = set()

    def show(self, state, message):
        self.state, self.message = state, message
        self.events.append((self.clock(), self.session,self.turn,self.task,self.rev,self.op,self.epoch,state))
        self.notify(state,message)

    def invalidate(self):
        self.epoch += 1
        self.job = self.question = None
        self.pending = None
        self.cancel()

    def takeover(self):
        self.invalidate()
        self.until = 0
        self.brief = None
        self.show("cancelled","Paused · say Zero to resume")

    def tick(self,observe=True):
        if observe and self.pending:
            before,intent,end = self.pending
            v = self.read(before.app)
            if self.clock()>=end or not v or replace(v,mode=before.mode)!=before:
                self.pending = None
                self.show("blocked","Layout unverified · stopped")
            elif v.mode==intent.layout:
                self.pending = None
                self.show("confirmed",v.app+" · "+v.mode)
                self.continue_task(v,intent,None)
        if self.job and self.clock() >= self.job.deadline:
            self.done(self.job,None)
        if self.until and self.clock() >= self.until:
            self.takeover()
            self.show("sleep","Asleep · say Zero")

    def read(self, app):
        try:
            v = self.body.observe(app)
            if v and v.safe() and (not app or v.app==app):
                return v
        except Exception:
            pass
        return None

    def hold(self, value, reason="Draft held · check destination"):
        self.draft = value
        self.show("blocked",reason)

    def dispatch(self, v, op, value="", intent=None):
        self.op += 1
        epoch, end = self.epoch, self.clock()+1.2
        def valid():
            return self.epoch==epoch and self.clock()<end
        insert = op=="insert"
        if insert:
            self.draft = value
            key = (v.instance,v.window,v.project,v.thread,v.composer)
            if not v.empty() or key in self.uncertain:
                return self.hold(value)
            try:
                self.save(value)
            except Exception:
                return self.hold(value,"Recovery unavailable · draft held")
        if not insert and (op==v.mode or op=="focus"):
            self.show("confirmed",v.app+" · "+("focused" if op=="focus" else op))
            return v
        self.show("queued","Checking "+v.app)
        if self.read(v.app)!=v or not valid():
            self.show("blocked","Target changed · stopped")
            return
        self.show("requested","Inserting · unsent" if insert else "Adjusting "+v.app)
        if insert:
            self.uncertain.add(key)
        try:
            if valid():
                dispatched = self.body.execute(op,v,value,valid)
                if insert and dispatched is False:
                    self.uncertain.discard(key)
        except Exception:
            pass
        after = self.read(v.app)
        if self.epoch!=epoch:
            return
        self.show("observed","Checking result")
        if insert:
            ok = after and after.changes>v.changes and after==replace(
                v,text=value,caret=len(value),changes=after.changes)
        else:
            ok = after==replace(v,mode=op)
            if not ok and after==replace(v,mode="pending") and valid() and intent:
                self.pending = v,intent,end
                return
        if not ok or not valid():
            if insert and after and after.text!=value and after.text==value.replace("\r\n","\n"):
                self.show("blocked","Line endings changed · check field")
                return
            self.show("blocked","Check field · no retry" if insert else "Layout unverified · stopped")
            return
        if insert:
            self.uncertain.discard(key)
        self.show("confirmed","Draft inserted · unsent" if insert else v.app+" · "+op)
        return after

    def start(self, v, goal, answer="", ask=False):
        if not v.empty() or self.read(v.app)!=v:
            return self.hold("\n\n".join(filter(None,(goal,answer))))
        self.rev += 1
        now = self.clock()
        j = Job(uuid4().hex,self.epoch,self.rev,v,goal,answer,ask,now,now+12)
        self.brief = j
        self.draft = template(j)
        self.job = j
        if ask:
            self.question = j
            self.show("question","What's failing most — missed words, wrong commands, or both?")
        else:
            self.show("thinking",self.writer+" · "+v.project)
        self.submit(j)

    def done(self, job, value):
        if job!=self.job or job.epoch!=self.epoch:
            return
        self.job = None
        if job.outline:
            return
        if self.clock()>=job.deadline or not value or len(value)>8192 or job.goal not in value or job.answer not in value:
            self.cancel()
            return self.hold(template(job),"Writer unavailable · local draft held")
        if self.read(job.target.app)!=job.target:
            return self.hold(value)
        self.dispatch(job.target,"insert",value)

    def final(self, raw, epoch=None, token=None):
        self.tick(observe=False)
        if (epoch is not None and epoch!=self.epoch) or not raw.strip() or len(raw)>4096 or "\x00" in raw:
            return
        if token is not None:
            if token in self.seen:
                return
            self.seen.append(token)
        self.turn += 1
        wake = re.match(r"^\s*zero\b[,!.:\s-]*",raw,re.I)
        if wake:
            raw = raw[wake.end():]
        s = clean(raw)
        if s in ("stop","cancel","sleep","stop listening","mic off","never mind","actually never mind"):
            self.takeover()
            self.show("off" if s in ("mic off","stop listening") else "sleep","Stopped")
            return
        if not self.until and not wake:
            return
        if wake and not s:
            self.until = self.clock()+self.idle
            self.show("listening","Listening")
            return
        intent = plan(raw)
        j = self.brief
        if not intent.kind and not intent.layout:
            answer_like = (s in ("a","b","c","both","use your judgment") or re.match(
                r"^(?:both[,.:]|both especially\b|missed words\b|wrong commands\b|"
                r"actually[, ]+focus on\b|focus on\b|answer |keep it local\b)",s))
            if not j or not (self.question or self.job) or not answer_like or re.search(DANGER,s):
                if wake and not (self.question or self.job):
                    self.show("blocked","Unclear request · no action")
                return
            answer = {"a":"Missed words","b":"Wrong commands","c":"Both"}.get(s,raw)
            if not self.question:
                answer = j.answer+"\n"+answer
            self.invalidate()
            self.until = self.clock()+self.idle
            return self.start(j.target,j.goal,answer)
        self.until = self.clock()+self.idle
        self.invalidate()
        self.brief = None
        self.task += 1
        self.rev = 0
        self.show("thinking","Finding destination")
        if intent.kind=="referent":
            return self.show("question","What should I type? Say “type” followed by the text.")
        v = self.read(intent.app)
        if not v:
            if intent.value:
                self.draft = intent.value
            return self.show("blocked","Choose one safe window")
        if intent.layout:
            v = self.dispatch(v,intent.layout,intent=intent)
            if not v:
                return
        self.continue_task(v,intent,j)

    def continue_task(self,v,intent,j):
        if intent.kind=="literal":
            self.dispatch(v,"insert",intent.value)
        elif intent.kind=="author":
            ask = bool(re.search(r"voice recognition|dictation|speech",intent.value,re.I)
                       and not re.search(r"missed|missing|wrong commands|both|endings",intent.value,re.I))
            self.start(v,intent.value,ask=ask)
        elif intent.kind=="rebind":
            if not j or j.target.project!=v.project:
                return self.show("blocked","Confirm project and repeat the request")
            self.start(v,j.goal,j.answer,j.outline)
