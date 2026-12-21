"""Shared Windows UIA operations. All references expire at the end of the turn."""
import json
import re
import time
from pathlib import Path


def words(label):
    return " ".join(re.findall(r"\w+",(label or "").casefold()))


def normal(h,include_minimized=False):
    import win32gui as gui,win32process,win32api,win32security as sec,psutil
    import ctypes as ct
    from ctypes.wintypes import HWND
    if (not h or gui.GetWindow(h,4) or (gui.IsIconic(h) and not include_minimized) or not gui.IsWindowVisible(h)
            or not gui.IsWindowEnabled(h) or gui.GetWindowLong(h,-20)&0x80):
        return
    cloaked=ct.c_int()
    if ct.windll.dwmapi.DwmGetWindowAttribute(HWND(h),14,ct.byref(cloaked),4) or cloaked.value:
        return
    pid=win32process.GetWindowThreadProcessId(h)[1]
    handle=win32api.OpenProcess(0x1000,False,pid)
    if sec.GetTokenInformation(sec.OpenProcessToken(handle,8),20):
        return
    proc=psutil.Process(pid)
    return h,pid,proc.create_time()


def window_names(binding):
    import psutil,win32api
    from target import identify
    path=Path(psutil.Process(binding[1]).exe())
    names={words(path.stem),words(identify(path))}
    try:
        lang,cp=win32api.GetFileVersionInfo(str(path),r"\VarFileInfo\Translation")[0]
        for prop in ("ProductName","FileDescription"):
            names.add(words(win32api.GetFileVersionInfo(str(path),fr"\StringFileInfo\{lang:04x}{cp:04x}\{prop}")))
    except Exception:
        pass
    return names-{""}


def focus(io,name,selected=None,launch=False):
    import win32gui as gui
    matches=[]
    def visit(h,_):
        try:
            b=normal(h,True)
            if b and (b==selected if selected else words(name) in window_names(b)):
                matches.append(b)
        except Exception:
            pass
        return True
    gui.EnumWindows(visit,None)
    if io.bound in matches:
        dest=io.bound
    elif len(matches)==1:
        dest=matches[0]
    else:
        if not matches and launch and not selected:
            from desktop_actions import start_app
            return start_app(io,name)
        return "ambiguous" if matches else "app_missing"
    io.check()
    if dest!=io.bound:
        if normal(dest[0],True)!=dest:
            return "changed"
        if gui.IsIconic(dest[0]):
            from windows import user,wt
            io.check()
            io.progress("restore_attempt")
            user.ShowWindowAsync(wt.HWND(dest[0]),9)
            for _ in range(15):
                time.sleep(.04)
                if (io.guard.binding() not in (io.bound,dest) or io.guard.stamp()!=io.stamp
                        or io.guard.held() or not io.guard.compatible()):
                    return "changed"
                if not gui.IsIconic(dest[0]):
                    break
            if normal(dest[0])==dest and io.guard.binding()==dest:
                print("="+json.dumps(dest),flush=True)
                return "focused"
        if normal(dest[0])!=dest:
            return "changed"
        io.check()
        try:
            io.progress("focus_attempt")
            gui.SetForegroundWindow(dest[0])
        except gui.error:
            if io.guard.foreground()==io.bound[0]:
                from comtypes.client import CreateObject
                from comtypes.gen import UIAutomationClient as ui
                root=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation).ElementFromHandle(dest[0])
                if root.CurrentProcessId==dest[1] and normal(dest[0])==dest:
                    io.check()
                    try:
                        root.SetFocus()
                    except Exception:
                        pass
    for _ in range(12):
        if io.guard.held() or io.guard.stamp()!=io.stamp or not io.guard.compatible():
            return "input"
        if io.guard.binding() not in (io.bound,dest):
            return "changed"
        if io.guard.binding()==dest and normal(dest[0])==dest:
            print("="+json.dumps(dest),flush=True)
            return "focused"
        time.sleep(.04)
    return "focus_denied"


def children(api,root,role):
    cond=api.CreatePropertyCondition(30003,role)
    for key,val in ((30010,True),(30019,False),(30022,False)):
        cond=api.CreateAndCondition(cond,api.CreatePropertyCondition(key,val))
    found=root.FindAll(4,cond)
    if found.Length>500:
        raise ValueError("scope")
    return [found.GetElement(i) for i in range(found.Length)]


def ancestry(api,e,root):
    roles=[]
    for _ in range(48):
        if not e or e.CurrentIsPassword:
            return ()
        if api.CompareElements(e,root):
            return tuple(roles)
        role=(e.CurrentAriaRole or "").lower()
        if role in ("dialog","alertdialog","log","article") or e.CurrentControlType==50032:
            return ()
        roles.append(role or str(e.CurrentControlType))
        e=api.RawViewWalker.GetParentElement(e)
    return ()


def hit_test(api,item):
    from ctypes.wintypes import POINT
    b=item.CurrentBoundingRectangle
    hit=api.ElementFromPoint(POINT((b.left+b.right)//2,(b.top+b.bottom)//2))
    for _ in range(6):
        if not hit:
            break
        if api.CompareElements(item,hit):
            return True
        hit=api.RawViewWalker.GetParentElement(hit)
    return False


def editable(role,cls,name,executable):
    if role!=50004 or re.search(r"terminal|powershell|cmd\.exe|pwsh\.exe|conhost|mintty|wezterm|keepass|1password|bitwarden",executable,re.I):
        return False
    return not re.search(r"terminal|password|passcode|secret|token|credit.?card|security.?code|command.?line|"
                         r"omnibox|address (?:and search|bar)|api.?key|authentication|verification.?code|"
                         r"\b(?:otp|pin|cvv|shell|console|login|payment|iban|bank)\b",
                         (cls or "")+" "+(name or ""),re.I)


def allowed(label,role,ancestors):
    if not ancestors or re.search(r"\b(approve|send|submit|confirm|allow|password|pay|buy|login|delete|run|agree|accept|install|sign|token|secret|order|publish)\b",label):
        return False
    if role==50004:
        return True
    if role==50000:
        # Only navigation and creation of local editing surfaces. UI text never
        # authorizes actions. The entire label must match the spoken target.
        return bool(re.fullmatch(r"new (?:chat|thread|conversation|note|document|draft|file|tab)|settings|preferences|help|tools|view",label)
                    and set(ancestors)&{"navigation","toolbar","menubar","50021","50010"})
    return False


def inventory(io):
    """Project only unique permitted affordances. No arbitrary labels reach a planner."""
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    if normal(io.bound[0])!=io.bound:
        return "protected"
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    root=api.ElementFromHandle(io.bound[0])
    cache=api.CreateCacheRequest()
    cache.AddProperty(30005)
    cond=api.CreatePropertyCondition(30003,50000)
    items=root.FindAllBuildCache(4,cond,cache)
    names=[]
    for i in range(min(items.Length,400)):
        item=items.GetElement(i)
        name=words(item.CachedName)
        if (allowed(name,50000,("navigation",)) and not item.CurrentIsPassword
                and not item.CurrentIsOffscreen and item.CurrentIsEnabled
                and allowed(name,50000,ancestry(api,item,root))):
            names.append(name)
    io.check()
    print("?"+json.dumps([n for n in names if names.count(n)==1][:12]),flush=True)
    return "observed"


def activate(io,label,needs_editor,expected=None):
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    h=io.bound[0]
    if normal(h)!=io.bound:
        return "protected"
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    root=api.ElementFromHandle(h)
    if root.CurrentProcessId!=io.bound[1]:
        return "protected"
    name=words(label)
    if not name and not expected:
        return "control_missing"
    edits=children(api,root,50004)
    candidates=[e for e in edits+children(api,root,50000) if words(e.CurrentName)==name]
    if expected:
        candidates=[e for e in candidates if list(e.GetRuntimeId())==expected["ref"] and
                    e.CurrentControlType==expected["role"]]
    if len(candidates)!=1:
        return "control_missing"
    item=candidates[0]
    io.progress("control_matched")
    role=item.CurrentControlType
    if role==50004:
        import psutil
        if not editable(role,item.CurrentClassName,name,Path(psutil.Process(io.bound[1]).exe()).name):
            return "protected"
    if not allowed(name,role,ancestry(api,item,root)):
        return "control_policy"
    before={tuple(e.GetRuntimeId()) for e in edits}
    ref=tuple(item.GetRuntimeId())
    invoke=item.GetCurrentPattern(10000).QueryInterface(ui.IUIAutomationInvokePattern) if role==50000 else None
    if (not hit_test(api,item) or words(item.CurrentName)!=name or not item.CurrentIsEnabled
            or item.CurrentIsOffscreen or normal(h)!=io.bound or not allowed(name,role,ancestry(api,item,root))):
        return "changed"
    io.check()
    io.progress("control_policy_pass")
    if invoke is None:
        io.progress("field_focus_attempt")
        item.SetFocus()
    else:
        io.progress("invoke_attempt")
        invoke.Invoke()
    io.progress("invoke_return")
    # No retry. Reobserve focus and accessible identity in the same process.
    try:
        while time.monotonic()<io.end:
            time.sleep(.09)
            io.check()
            e=api.GetFocusedElement()
            if not e or e.CurrentIsPassword or not e.CurrentHasKeyboardFocus or not ancestry(api,e,root):
                continue
            rid=tuple(e.GetRuntimeId())
            if e.CurrentControlType==50004 and not e.CurrentIsOffscreen and e.CurrentIsEnabled:
                if (role==50004 and rid==ref) or (role==50000 and rid not in before):
                    time.sleep(.12)
                    io.check()
                    if api.CompareElements(e,api.GetFocusedElement()):
                        print("~"+json.dumps(rid),flush=True)
                        return "editor_focused"
            if not needs_editor and invoke and item.CurrentHasKeyboardFocus:
                return "control_focused"
    except Exception:
        pass
    return "control_unverified"
