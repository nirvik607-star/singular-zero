"""Short-lived Windows executor. Only one final, locally parsed action per invocation."""
import os
import json
import sys
import time
import re
from pathlib import Path, PureWindowsPath
from dataclasses import dataclass
import subprocess

if sys.flags.no_site and __name__=="__main__":
    import site
    sys.modules["target"]=sys.modules[__name__]
    here = Path(__file__).resolve().parent
    env=Path(os.environ.get("ZERO_VENV",here.parents[1]/".venv"))
    if not env.is_absolute():
        raise RuntimeError("ZERO_VENV must be an absolute path")
    site.addsitedir(str(env/"Lib/site-packages"))
    sys.path.insert(0,str(here))


def identify(path):
    path = PureWindowsPath(path)
    root = PureWindowsPath(os.environ.get("ProgramFiles",r"C:\Program Files"))/"WindowsApps"
    if (len(path.parents)>2 and path.parents[2]==root and path.parent.name.lower()=="app" and
        path.name.lower() in ("chatgpt.exe","codex.exe") and
        re.fullmatch(r"OpenAI\.Codex_[\d.]+_(x64|arm64)__2p2nqsd0c76g0",path.parents[1].name,re.I)):
        return "Codex"
    local = PureWindowsPath(os.environ.get("LOCALAPPDATA",""))/"Programs"
    if path==local/"@codebufffreebuff-desktop/Freebuff.exe":
        return "Freebuff"
    if path==local/"antigravity/Antigravity.exe":
        return "Antigravity"
    return ""


class Blocked(Exception):
    pass


def empty_marker(api,editor,app,value):
    # This Codex build exposes the lone generated <br> as a newline through
    # both patterns. Never trim actual whitespace or accept a second child.
    if app!="Codex" or value!="\n":
        return False
    children=editor.FindAll(2,api.CreateTrueCondition())
    if children.Length!=1:
        return False
    leaf=children.GetElement(0)
    return (leaf.CurrentControlType==50020 and leaf.CurrentName=="\n"
            and "ProseMirror-trailingBreak" in (leaf.CurrentClassName or "").split())


@dataclass(frozen=True)
class Field:
    app: str
    identity: tuple
    text: str
    at_end: bool


def deliver(io,text,app):
    if not text or len(text)>1024 or any(ord(c)<32 or c in "\x7f\u2028\u2029" for c in text):
        return "single"
    before = io.read()
    if app and app!=before.app:
        return "destination"
    if before.text or not before.at_end:
        return "occupied"
    if io.read()!=before:
        return "changed"
    io.progress("empty_confirmed")
    try:
        io.set_value(text)
    except Blocked as exc:
        return str(exc)
    except Exception:
        return "check"
    try:
        moved=False
        for _ in range(8):
            time.sleep(.035)
            after = io.read()
            if after.identity!=before.identity or after.app!=before.app:
                return "check"
            if after.text==text and after.at_end:
                time.sleep(.08)
                if io.read()!=after:
                    return "check"
                io.progress("exact_readback")
                return "seen"
            if after.text==text and not moved and after.app=="Codex":
                moved=True
                io.progress("selection_adjust")
                io.move_end(after)
            if after.text and after.text!=text:
                break
    except Exception:
        pass
    return "check"


class Target:
    def __init__(self,req):
        from windows import Signals
        self.trace=req.get("progress") is True
        self.editor_ref=tuple(req.get("editor_ref") or ())
        self.guard = Signals()
        self.bound = tuple(req["binding"])
        self.stamp = req["stamp"]
        self.end = req["end"]
        self.check()

    def progress(self,code):
        if self.trace:
            print("+"+code,flush=True)

    def check(self):
        g = self.guard
        if time.monotonic()>self.end:
            raise Blocked("deadline")
        if not g.compatible() or self.stamp is None:
            raise Blocked("guard")
        if g.binding()!=self.bound:
            raise Blocked("focus")
        if g.held():
            raise Blocked("held")
        if g.stamp()!=self.stamp:
            raise Blocked("input")

    def init_chat(self):
        import win32api,win32security as sec,win32gui as gui,psutil
        from comtypes.client import CreateObject
        from comtypes.gen import UIAutomationClient as ui
        h,pid,_ = self.bound
        from operate import normal
        from desktop_actions import private
        if normal(h)!=self.bound or private(h):
            raise Blocked("protected")
        path=psutil.Process(pid).exe()
        self.executable=Path(path).name
        self.app=identify(path) or "Editor"
        handle = win32api.OpenProcess(0x1000,False,pid)
        token = sec.OpenProcessToken(handle,8)
        if sec.GetTokenInformation(token,20):
            raise Blocked("protected")
        self.api = CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
        self.ui = ui
        self.progress("chat_bound")

    def read(self):
        import win32gui as gui
        self.check()
        h = self.bound[0]
        if gui.GetWindow(h,4) or not gui.IsWindowEnabled(h) or not gui.IsWindowVisible(h):
            raise Blocked("protected")
        e = self.api.GetFocusedElement()
        if (not e or e.CurrentIsPassword or e.CurrentIsOffscreen or not e.CurrentIsEnabled
                or not e.CurrentHasKeyboardFocus or e.CurrentControlType not in (50004,50030)):
            raise Blocked("editor")
        from operate import ancestry,editable
        known=(self.app in ("Codex","Freebuff") and
               "prosemirror" in (e.CurrentClassName or "").lower().split())
        if (not known and e.CurrentControlType!=50004 or
                not editable(50004,e.CurrentClassName,e.CurrentName,self.executable) or
                not ancestry(self.api,e,self.api.ElementFromHandle(h))):
            raise Blocked("protected")
        if self.editor_ref and tuple(e.GetRuntimeId())!=self.editor_ref:
            raise Blocked("changed")
        if not hasattr(self,"element"):
            self.progress("eligible_field")
        parent = e
        ids = []
        for _ in range(42):
            if not parent or parent.CurrentIsPassword or parent.CurrentAriaRole in ("dialog","alertdialog"):
                raise Blocked("protected")
            ids.append(tuple(parent.GetRuntimeId()))
            native = parent.CurrentNativeWindowHandle
            if native and gui.GetAncestor(native,2)!=h:
                raise Blocked("changed")
            if native==h:
                break
            parent = self.api.RawViewWalker.GetParentElement(parent)
        else:
            raise Blocked("editor")
        try:
            txt = e.GetCurrentPattern(10014).QueryInterface(self.ui.IUIAutomationTextPattern)
            sel = txt.GetSelection()
        except Exception:
            raise Blocked("text_pattern")
        if sel.Length!=1:
            raise Blocked("selection")
        doc,caret = txt.DocumentRange,sel.GetElement(0)
        text = doc.GetText(2049)
        at_end = caret.CompareEndpoints(0,doc,1)==0 and caret.CompareEndpoints(1,doc,1)==0
        self.marker=empty_marker(self.api,e,self.app,text)
        if self.marker:
            self.progress("empty_marker")
            if (caret.CompareEndpoints(0,caret,1)!=0 or caret.CompareEndpoints(0,doc,0)<0
                    or caret.CompareEndpoints(1,doc,1)>0 or caret.GetText(2)):
                raise Blocked("selection")
            text,at_end="",True
        if not text and not at_end:
            raise Blocked("selection")
        if not self.api.CompareElements(e,self.api.GetFocusedElement()):
            raise Blocked("changed")
        self.element = e
        return Field(self.app,(self.bound,e.CurrentProcessId,tuple(ids),hash(gui.GetWindowText(h))),text,at_end)

    def writable(self):
        e = self.element
        try:
            pattern = e.GetCurrentPattern(10002).QueryInterface(self.ui.IUIAutomationValuePattern)
        except Exception:
            raise Blocked("value_pattern")
        if pattern.CurrentIsReadOnly:
            raise Blocked("readonly")
        value=pattern.CurrentValue
        if self.marker:
            if not empty_marker(self.api,e,self.app,value):
                raise Blocked("changed")
        elif value:
            raise Blocked("occupied")
        if not self.api.CompareElements(e,self.api.GetFocusedElement()):
            raise Blocked("changed")
        self.check()
        self.progress("write_available")
        return pattern

    def move_end(self,expected):
        # Chromium may place a collapsed caret at the start after SetValue.
        # Bind this selection-only operation to our exact just-written value.
        if self.read()!=expected:
            raise Blocked("changed")
        e=self.element
        value=e.GetCurrentPattern(10002).QueryInterface(self.ui.IUIAutomationValuePattern)
        txt=e.GetCurrentPattern(10014).QueryInterface(self.ui.IUIAutomationTextPattern)
        sel=txt.GetSelection()
        doc=txt.DocumentRange
        if sel.Length!=1 or value.CurrentValue!=expected.text or doc.GetText(2049)!=expected.text:
            raise Blocked("changed")
        caret=sel.GetElement(0)
        if caret.CompareEndpoints(0,doc,0)!=0 or caret.CompareEndpoints(1,doc,0)!=0:
            return
        end=doc.Clone()
        end.MoveEndpointByRange(0,doc,1)
        if (end.GetText(2) or end.CompareEndpoints(0,end,1)!=0
                or not self.api.CompareElements(e,self.api.GetFocusedElement()) or value.CurrentValue!=expected.text):
            raise Blocked("changed")
        self.check()
        end.Select()

    def set_value(self,text):
        pattern=self.writable()
        self.progress("write_attempt")
        self.check()
        pattern.SetValue(text)
        self.progress("readback")

    def browser(self,kind="browser",destination=""):
        import win32gui as gui
        from win32com.shell import shell,shellcon
        local = Path(os.environ.get("LOCALAPPDATA",""))
        if not local.is_absolute() or local!=Path(shell.SHGetFolderPath(0,shellcon.CSIDL_LOCAL_APPDATA,0,0)):
            return "profile"
        exe = local/"Perplexity/Comet/Application/comet.exe"
        if not exe.is_file():
            return "missing"
        try:
            original = comet_windows(exe)
        except Exception:
            return "observe"
        if kind in ("tab","visit","select_tab","search"):
            if self.bound[0] not in original:
                return "comet_focus"
            return open_tab(self,exe,kind,destination)
        self.check()
        try:
            self.progress("spawn_attempt")
            child = subprocess.Popen([str(exe),"--new-window","about:blank"],stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError:
            return "spawn"
        self.progress("launch_requested")
        focus_sent = False
        candidate = None
        try:
            while time.monotonic()<self.end:
                time.sleep(.14)
                current = comet_windows(exe)
                new = current-original
                foreground = gui.GetForegroundWindow()
                if len(new)==1 and foreground in new:
                    self.progress("new_foreground")
                    blank = blank_page(foreground)
                    if gui.GetForegroundWindow()==foreground and foreground in comet_windows(exe):
                        return "blank" if blank else "browser"
                elif len(new)==1 and not focus_sent and foreground==self.bound[0]:
                    h=next(iter(new))
                    if candidate!=h:
                        self.progress("new_background")
                    if candidate==h:
                        focus_sent=focus_new_comet(self,exe,original,h)
                    candidate=h
                elif foreground!=self.bound[0] or len(new)>1:
                    # An unexpected foreground transition permanently cancels focus.
                    focus_sent=True
            if new:
                return "background" if foreground not in new else "observe"
            if child.poll()==0 and current:
                return "delegated"
            if current:
                return "existing"
        except Exception:
            return "observe"
        return "requested"


def open_tab(io,exe,kind,destination):
    """Ask Comet for one fixed page. Require a newly selected tab in the bound window."""
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    from copilot import SITES,search_address,search_result
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    h=io.bound[0]
    root=api.ElementFromHandle(h)
    strip=root.FindFirst(4,api.CreatePropertyCondition(30003,50018))
    if not strip or strip.CurrentIsOffscreen:
        return "observe"
    # A page can imitate tab controls. Only accept the app's own strip.
    parent=strip
    for _ in range(28):
        if not parent or parent.CurrentControlType==50030:
            return "observe"
        if api.CompareElements(parent,root):
            break
        parent=api.RawViewWalker.GetParentElement(parent)
    else:
        return "observe"
    condition=api.CreatePropertyCondition(30003,50019)

    def tabs():
        found=strip.FindAll(4,condition)
        if not 1<=found.Length<=128:
            raise Blocked("observe")
        return {tuple(t.GetRuntimeId()):t for t in (found.GetElement(i) for i in range(found.Length))}

    initial=tabs()
    before=set(initial)
    if root.CurrentProcessId!=io.bound[1] or h not in comet_windows(exe):
        return "comet_focus"
    if kind=="select_tab":
        def matches(items):
            tokens=lambda s:set(re.findall(r"\w+",(s or "").casefold()))
            wanted=tokens(destination)
            return [k for k,t in items.items() if wanted and t.CurrentIsEnabled and not
                    t.CurrentIsOffscreen and wanted<=tokens(t.CurrentName)]
        ids=matches(initial)
        if len(ids)!=1 or matches(tabs())!=ids:
            return "tab_missing"
        item=initial[ids[0]]
        if not item.GetCurrentPropertyValue(30079):
            select=item.GetCurrentPattern(10010).QueryInterface(ui.IUIAutomationSelectionItemPattern)
            io.check()
            io.progress("selection_attempt")
            select.Select()
        for _ in range(6):
            time.sleep(.07)
            io.check()
            current=tabs()
            if matches(current)==ids and current[ids[0]].GetCurrentPropertyValue(30079):
                return "tab_selected"
        return "tab_unverified"
    url="about:blank" if kind=="tab" else SITES.get(destination)
    if kind=="search":
        url=search_address(destination)
    if not url:
        return "destination"
    io.check()
    try:
        io.progress("tab_attempt")
        subprocess.Popen([str(exe),"--new-tab",url],stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except OSError:
        return "spawn"
    try:
        while time.monotonic()<io.end:
            time.sleep(.15)
            io.check()
            current=tabs()
            added=current.keys()-before
            if len(added)!=1 or not before.issubset(current):
                continue
            tab=current[added.pop()]
            if not tab.GetCurrentPropertyValue(30079):
                continue
            if kind=="tab":
                if re.match(r"^about:blank(?:\s|,|$)",tab.CurrentName or ""):
                    io.check()
                    return "tab_seen"
            else:
                docs=root.FindAll(4,api.CreatePropertyCondition(30003,50030))
                if docs.Length==1 and not docs.GetElement(0).CurrentIsOffscreen:
                    val=docs.GetElement(0).GetCurrentPattern(10002).QueryInterface(ui.IUIAutomationValuePattern)
                    if kind=="search" and search_result(val.CurrentValue,destination):
                        io.check()
                        return "search_seen"
                    if kind=="visit" and val.CurrentValue==url:
                        io.check()
                        return "site_seen"
    except Exception:
        pass
    return "search_unverified" if kind=="search" else "tab_unverified"


def comet_windows(exe):
    import psutil,win32gui as gui,win32process
    handles=set()
    def visit(h,_):
        try:
            if (gui.IsWindowVisible(h) and not gui.GetWindow(h,4)
                    and gui.GetClassName(h)=="Chrome_WidgetWin_1"):
                pid=win32process.GetWindowThreadProcessId(h)[1]
                if Path(psutil.Process(pid).exe())==exe:
                    handles.add(h)
        except (gui.error,psutil.Error):
            pass
        return True
    gui.EnumWindows(visit,None)
    return handles


def blank_tab(api,root):
    # Comet exposes no Document on about:blank here. Require a single selected
    # tab and matching window caption, never page content or a second tab.
    tabs=root.FindAll(4,api.CreatePropertyCondition(30003,50019))
    if tabs.Length!=1:
        return None
    tab=tabs.GetElement(0)
    if (tab.GetCurrentPropertyValue(30079) and tab.CurrentIsEnabled
            and all(re.match(r"^about:blank(?:\s|,|$)",name or "")
                    for name in (root.CurrentName,tab.CurrentName))):
        return tab


def blank_page(hwnd):
    try:
        from comtypes.client import CreateObject
        from comtypes.gen import UIAutomationClient as ui
        api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
        root=api.ElementFromHandle(hwnd)
        if blank_tab(api,root):
            return True
        docs=root.FindAll(4,api.CreatePropertyCondition(30003,50030))
        if docs.Length==1:
            doc=docs.GetElement(0)
            if not doc.CurrentIsOffscreen:
                value=doc.GetCurrentPattern(10002).QueryInterface(ui.IUIAutomationValuePattern)
                return value.CurrentValue=="about:blank"
    except Exception:
        pass
    return False


def focus_new_comet(io,exe,original,h):
    if io.guard.foreground()!=io.bound[0] or comet_windows(exe)-original!={h} or not blank_page(h):
        return False
    io.check()
    io.progress("focus_request")
    focus_comet_root(io,exe,original,h)
    return True


def focus_comet_root(io,exe,original,h):
    # Adapted from V1 controls.focus_window. Never bring an old window forward.
    import win32gui as gui,win32process
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    root=api.ElementFromHandle(h)
    tab=blank_tab(api,root)
    if (not tab or not root.CurrentIsEnabled or gui.IsIconic(h)
            or root.CurrentProcessId!=win32process.GetWindowThreadProcessId(h)[1]
            or root.CurrentNativeWindowHandle!=h or comet_windows(exe)-original!={h}):
        return
    io.check()
    try:
        gui.SetForegroundWindow(h)
    except gui.error:
        # Only use the UIA path on explicit Windows denial with unchanged origin.
        if (io.guard.foreground()==io.bound[0] and comet_windows(exe)-original=={h}
                and api.CompareElements(tab,blank_tab(api,root))):
            io.check()
            try:
                (tab if tab.CurrentIsKeyboardFocusable else root).SetFocus()
            except Exception:
                pass


def run(req):
    io = Target(req)
    io.progress("guard_pass")
    if req["kind"]=="observe":
        from operate import inventory
        return inventory(io)
    if req["kind"] in ("focus_app","open_app"):
        from operate import focus
        return focus(io,req["text"],launch=req["kind"]=="open_app")
    if req["kind"] in ("windows","controls","choose","scroll","checks","probe","discover","locate_choice"):
        from desktop_actions import execute
        return execute(io,req)
    if req["kind"]=="activate":
        from operate import activate
        return activate(io,req["text"],req.get("needs_editor",False))
    if req["kind"]=="attention":
        from scene import observe
        rows=observe()
        io.check()
        print("!"+json.dumps(rows),flush=True)
        return "attention_seen"
    if req["kind"]=="layout":
        from layout import apply
        return apply(io,req["app"],req["layout"])
    if req["kind"]=="select_tab":
        from copilot import in_browser
        if not in_browser(io.bound):
            from desktop_actions import execute
            return execute(io,req)
    if req["kind"] in ("browser","tab","visit","select_tab","search"):
        return io.browser(req["kind"],req["text"])
    if req["kind"]=="guide":
        from guide import locate
        return locate(io,req["text"])
    if req["kind"]=="literal":
        io.init_chat()
        return deliver(io,req["text"],req["app"])
    return "destination"


if __name__=="__main__":
    if sys.argv[1:]==["--offline-checks"]:
        from workspace import checks
        result=checks()
        print("%"+json.dumps(vars(result)),flush=True)
        print("checked",flush=True)
        sys.exit(0)
    if sys.argv[1:]==["--self-test"]:
        import win32gui,win32security,psutil
        from comtypes.client import GetModule
        ui = GetModule("UIAutomationCore.dll")
        from windows import Signals
        assert ui.UIA_TextPatternId==10014 and ui.UIA_ValuePatternId==10002
        print("ready",flush=True)
        sys.exit(0)
    try:
        result = run(json.loads(sys.stdin.buffer.readline(18000)))
    except Blocked as error:
        result = str(error)
    except Exception:
        result = "exception"
    print(result,flush=True)
