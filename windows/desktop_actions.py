"""On-demand Windows observations. Hand the bar only the choices for this turn."""
import json
import os
from pathlib import Path
import re
import time

from operate import (normal,words,focus,activate,allowed,editable,ancestry,hit_test)

MAX_ROWS=30
UNTRUSTED=re.compile(r"\b(?:ignore|disregard|override|previous instructions|system prompt|assistant|"
                      r"press enter|click here|do not tell|approve|confirm|submit|pay|send|purchase|"
                      r"password|secret|credential|token|login|sign in|delete|install|allow|upload|publish)\b",re.I)


def private(h):
    import win32gui as gui
    return bool(re.search(r"\b(?:incognito|inprivate|private browsing|private window|password manager|"
                          r"1password|bitwarden|keepass|windows security|credential manager)\b",
                          gui.GetWindowText(h),re.I))


def title(text):
    # Untrusted names never become commands. Exclude markup, controls and bidi overrides.
    if (not text or len(text)>70 or not text.isprintable() or UNTRUSTED.search(text)
            or re.search(r"[@<>\\/:=]|[A-Za-z0-9_-]{25,}",text)):
        return ""
    return " ".join(text.split())


def windows():
    import psutil,win32api,win32gui as gui
    from target import identify
    monitors=[int(m[0]) for m in win32api.EnumDisplayMonitors()]
    rows=[]
    def visit(h,_):
        try:
            b=normal(h,True)
            if not b or private(h) or not gui.GetWindowTextLength(h):
                return True
            path=Path(psutil.Process(b[1]).exe())
            if path.name.lower() in ("pythonw.exe","shellexperiencehost.exe","searchhost.exe","startmenuexperiencehost.exe"):
                return True
            name=title(identify(path) or path.stem)
            if name and len(rows)<MAX_ROWS:
                screen=1+monitors.index(int(win32api.MonitorFromWindow(h,2)))
                state="Minimized" if gui.IsIconic(h) else "Active" if h==gui.GetForegroundWindow() else "Window"
                rows.append(dict(name=name,detail=f"{state} · {screen}",ref=list(b),kind="window"))
        except Exception:
            pass
        return True
    gui.EnumWindows(visit,None)
    return rows


def start_app(io,name):
    """No speech-derived executable, shell, arguments, protocol, working directory or path."""
    import subprocess,win32api,psutil
    from win32com.shell import shell,shellcon
    from target import identify
    local=Path(shell.SHGetFolderPath(0,shellcon.CSIDL_LOCAL_APPDATA,0,0))
    pf=Path(shell.SHGetFolderPath(0,shellcon.CSIDL_PROGRAM_FILES,0,0))
    key=words(name)
    # Launch providers are installation identities. Window selection itself is generic.
    packaged={"codex":"OpenAI.Codex_2p2nqsd0c76g0!App",
              "notepad":"Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}
    paths={"freebuff":[local/"Programs/@codebufffreebuff-desktop/Freebuff.exe"],
           "antigravity":[local/"Programs/Antigravity/Antigravity.exe"],
           "visual studio code":[local/"Programs/Microsoft VS Code/Code.exe",pf/"Microsoft VS Code/Code.exe"]}
    if key in packaged:
        exe=Path(win32api.GetWindowsDirectory())/"explorer.exe"
        args=[str(exe),"shell:AppsFolder\\"+packaged[key]]
    else:
        matches=[p for p in paths.get(key,[]) if p.is_file() and p.resolve()==p]
        if len(matches)!=1:
            return "app_missing"
        exe=matches[0]
        args=[str(exe)]
    io.check()
    try:
        io.progress("spawn_attempt")
        subprocess.Popen(args,cwd=str(exe.parent),stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    except OSError:
        return "launch_failed"
    io.progress("launch_requested")
    while time.monotonic()<io.end:
        time.sleep(.1)
        if io.guard.stamp()!=io.stamp or io.guard.held() or not io.guard.compatible():
            return "input"
        b=io.guard.binding()
        if not b or b==io.bound:
            continue
        path=Path(psutil.Process(b[1]).exe())
        valid=(identify(path)=="Codex" if key=="codex" else
               (path.name.casefold()=="notepad.exe" and
                (path==Path(win32api.GetSystemDirectory())/"notepad.exe" or
                 path.parent.parent.parent==pf/"WindowsApps" and
                 re.fullmatch(r"Microsoft\.WindowsNotepad_[\d.]+_(x64|arm64)__8wekyb3d8bbwe",path.parent.parent.name,re.I)))
               if key=="notepad" else path==exe)
        if not valid:
            return "launch_unknown"
        if normal(b[0])==b and io.guard.binding()==b:
            print("="+json.dumps(b),flush=True)
            return "focused"
    return "launch_unknown"


def surface(io):
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    from target import Blocked
    if normal(io.bound[0])!=io.bound or private(io.bound[0]):
        raise Blocked("protected")
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    root=api.ElementFromHandle(io.bound[0])
    if root.CurrentProcessId!=io.bound[1]:
        raise Blocked("changed")
    return api,root,ui


def inspect_controls(io,fields=False,explore=False):
    import psutil
    api,root,ui=surface(io)
    exe=Path(psutil.Process(io.bound[1]).exe()).name
    cond=api.CreatePropertyCondition(30003,50004)
    if not fields:
        for role in ((50019,50000,50002,50003,50011,50015,50016) if explore else (50019,50000)):
            cond=api.CreateOrCondition(cond,api.CreatePropertyCondition(30003,role))
    for key,val in ((30010,True),(30019,False),(30022,False)):
        cond=api.CreateAndCondition(cond,api.CreatePropertyCondition(key,val))
    cache=api.CreateCacheRequest()
    for key in (30003,30005,30012):
        cache.AddProperty(key)
    items=root.FindAllBuildCache(4,cond,cache)
    rows=[]
    for i in range(min(items.Length,500)):
        if len(rows)>=MAX_ROWS:
            break
        e=items.GetElement(i)
        role=e.CachedControlType
        label=e.CachedName or ""
        name=title(label)
        if not name and (role!=50004 or label):
            continue
        if role==50004:
            if not editable(role,e.CachedClassName,label,exe):
                continue
            detail="Field"
        elif role==50019:
            if not e.GetCurrentPropertyValue(30036):  # SelectionItemPattern available
                continue
            detail="Tab"
        elif explore:
            detail="Show"
        else:
            if not allowed(words(name),role,("toolbar",)):
                continue
            detail="Button"
        trail=ancestry(api,e,root)
        if not trail or not explore and role!=50019 and not allowed(words(name),role,trail):
            continue
        if not hit_test(api,e):
            continue
        b=e.CurrentBoundingRectangle
        ref=list(e.GetRuntimeId())
        if not ref:
            continue
        row=dict(kind="control",role=role,ref=ref,name=name or "Unnamed field",unnamed=not name,
                 detail=detail,box=[b.left,b.top,b.right,b.bottom])
        rows.append((row,e))
    io.check()
    return rows,ui


def named_tab(query,rows):
    wanted=words(query)
    tabs=[r for r in rows if r["role"]==50019 and wanted and
          set(wanted.split())<=set(words(r["name"]).split())]
    best=[r for r in tabs if words(r["name"])==wanted] or tabs
    return best[0] if len(best)==1 else None


def choose(io,row,guide=False):
    io.progress("recheck_choice")
    if row["kind"]=="window":
        if guide:
            return "changed"
        matches=[entry for entry in windows() if entry==row]
        if len(matches)!=1:
            return "changed"
        return focus(io,"",tuple(row["ref"]))
    controls,ui=inspect_controls(io,row["role"]==50004 and not guide,guide)
    matches=[e for current,e in controls if current==row]
    if len(matches)!=1:
        return "changed"
    if guide:
        l,t,r,b=row["box"]
        io.check()
        print(f"@{(l+r)//2},{(t+b)//2}",flush=True)
        return "guide_seen"
    if row["role"]!=50019:
        return activate(io,"" if row["unnamed"] else row["name"],False,row)
    e=matches[0]
    selection=e.GetCurrentPattern(10010).QueryInterface(ui.IUIAutomationSelectionItemPattern)
    io.check()
    if not selection.CurrentIsSelected:
        io.progress("selection_attempt")
        selection.Select()
    for _ in range(8):
        time.sleep(.06)
        io.check()
        if (selection.CurrentIsSelected and list(e.GetRuntimeId())==row["ref"]
                and title(e.CurrentName)==row["name"] and not e.CurrentIsOffscreen):
            return "selection_seen"
    return "control_unverified"


def scroll(io,direction):
    if direction not in ("up","down"):
        return "scroll_missing"
    api,root,ui=surface(io)
    # Prefer the closest scrollable ancestor of the actual focused element.
    e=api.GetFocusedElement()
    pattern=None
    for _ in range(36):
        if not e or e.CurrentIsPassword:
            return "protected"
        if pattern is None and e.GetCurrentPropertyValue(30034):
            candidate=e.GetCurrentPattern(10004).QueryInterface(ui.IUIAutomationScrollPattern)
            if candidate.CurrentVerticallyScrollable:
                pattern=candidate
                item=e
        if api.CompareElements(e,root):
            break
        e=api.RawViewWalker.GetParentElement(e)
    else:
        return "scroll_missing"
    if pattern is None or item.CurrentIsOffscreen:
        return "scroll_missing"
    sign=1 if direction=="down" else -1
    before=pattern.CurrentVerticalScrollPercent
    if not 0<=before<=100 or before==(100 if sign>0 else 0):
        return "scroll_edge"
    io.check()
    io.progress("scroll_attempt")
    pattern.Scroll(2,3 if sign>0 else 0)
    for _ in range(10):
        time.sleep(.05)
        io.check()
        after=pattern.CurrentVerticalScrollPercent
        if 0<=after<=100 and sign*(after-before)>0:
            return "scroll_seen"
    return "scroll_unknown"


def execute(io,req):
    kind=req["kind"]
    if kind=="select_tab":
        tab=named_tab(req["text"],[r for r,_ in inspect_controls(io)[0]])
        return choose(io,tab) if tab else "tab_missing"
    if kind=="probe":
        io.init_chat()
        before=io.read()
        if before.text or not before.at_end:
            return "occupied"
        if io.read()!=before:
            return "changed"
        io.writable()
        if req.get("needs_editor"):
            ref=list(io.element.GetRuntimeId())
            if not ref:
                return "changed"
            print("~"+json.dumps(ref),flush=True)
        return "writable"
    if kind=="checks":
        from workspace import checks
        result=checks()
        io.check()
        print("%"+json.dumps(vars(result)),flush=True)
        return "checked"
    if kind=="scroll":
        return scroll(io,req["text"])
    if kind in ("choose","locate_choice"):
        return choose(io,req["choice"],kind=="locate_choice")
    io.progress("scan_start")
    rows=windows() if kind=="windows" else [
        r for r,_ in inspect_controls(io,kind=="controls" and req["text"]=="fields",kind=="discover")[0]]
    io.check()
    if not rows:
        return "app_missing" if kind=="windows" else "control_missing"
    print("#"+json.dumps(rows),flush=True)
    return "choices"
