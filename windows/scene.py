"""On-demand coding workspace summary. Never retain window titles or control labels."""
import json
import time


def decision(labels):
    actions={s.strip().casefold() for s in labels}
    if actions & {"approve","approve once","allow","allow once","run command","accept"} and actions & {
            "deny","reject","decline","don't allow","reject command"}:
        return "review"
    if actions & {"answer","submit answers","submit answer","reply to question"}:
        return "question"
    return "unknown"


def observe(seconds=2.0):
    import win32api,win32gui as gui
    from layout import candidate
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    end=time.monotonic()+seconds
    windows=[]
    def visit(h,_):
        if len(windows)<12:
            c=candidate(h)
            if c:
                windows.append(c)
        return True
    gui.EnumWindows(visit,None)
    monitors=[int(m[0]) for m in win32api.EnumDisplayMonitors()]
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    buttons=api.CreatePropertyCondition(30003,50000)
    for key,val in ((30010,True),(30019,False),(30022,False)):
        buttons=api.CreateAndCondition(buttons,api.CreatePropertyCondition(key,val))
    cache=api.CreateCacheRequest()
    cache.AddProperty(30005)
    rows=[]
    for window in windows:
        h,pid,_,app=window
        try:
            screen=1+monitors.index(int(win32api.MonitorFromWindow(h,2)))
            row=dict(app=app,screen=screen,active=h==gui.GetForegroundWindow(),status="unknown")
            rows.append(row)
            if gui.IsIconic(h) or time.monotonic()>=end:
                continue
            root=api.ElementFromHandle(h)
            if root.CurrentProcessId!=pid:
                continue
            items=root.FindAllBuildCache(4,buttons,cache)
            if candidate(h)==window:
                row["status"]=decision((items.GetElement(i).CachedName or "")[:64] for i in range(min(250,items.Length)))
        except Exception:
            continue
    return sorted(rows,key=lambda row:(row["status"]=="unknown",row["active"]))


def summary(rows):
    if not rows:
        return "No supported coding windows found"
    row=rows[0]
    if row["status"]=="unknown":
        return f"{len(rows)} coding windows · no clear request seen"
    return f'{row["app"]} · screen {row["screen"]} · possible {row["status"]}'
