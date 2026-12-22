"""Read-only foreground control guide. No screenshots, values, clicks or stored labels."""
import re


def locate(io,query):
    from comtypes.client import CreateObject
    from comtypes.gen import UIAutomationClient as ui
    import win32gui
    from ctypes.wintypes import POINT
    h=io.bound[0]
    if win32gui.GetWindow(h,4) or not win32gui.IsWindowEnabled(h):
        return "protected"
    api=CreateObject(ui.CUIAutomation,interface=ui.IUIAutomation)
    root=api.ElementFromHandle(h)
    cond=api.CreatePropertyCondition(30003,50000)
    for kind in (50002,50003,50004,50005,50011,50015,50019,50031):
        cond=api.CreateOrCondition(cond,api.CreatePropertyCondition(30003,kind))
    for prop,state in ((30010,True),(30019,False),(30022,False)):
        cond=api.CreateAndCondition(cond,api.CreatePropertyCondition(prop,state))
    cache=api.CreateCacheRequest()
    for prop in (30005,30001):
        cache.AddProperty(prop)
    items=root.FindAllBuildCache(4,cond,cache)
    tokens=lambda s:re.findall(r"\w+",(s or "").casefold())
    wanted=tokens(query)
    if not wanted or items.Length>700:
        return "guide_missing"
    matches=[]
    for i in range(items.Length):
        e=items.GetElement(i)
        words=tokens(e.CachedName)
        if all(w in words for w in wanted):
            matches.append((words==wanted,e))
    best=[e for exact,e in matches if exact] or [e for _,e in matches]
    if len(best)!=1:
        return "guide_ambiguous" if best else "guide_missing"
    e=best[0]
    b=e.CurrentBoundingRectangle
    x,y=(b.left+b.right)//2,(b.top+b.bottom)//2
    if e.CurrentIsPassword or e.CurrentIsOffscreen or not e.CurrentIsEnabled or e.CurrentName!=e.CachedName:
        return "guide_missing"
    hit=api.ElementFromPoint(POINT(x,y))
    for _ in range(6):
        if not hit:
            break
        if api.CompareElements(e,hit):
            io.check()
            print(f"@{x},{y}",flush=True)
            return "guide_seen"
        hit=api.RawViewWalker.GetParentElement(hit)
    return "guide_missing"
