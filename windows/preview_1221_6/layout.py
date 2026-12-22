"""Scoped Windows layout operations. Adapted from Singular window_ops.py."""
import ctypes as ct
from ctypes import wintypes as wt
import time
import psutil
import win32api
import win32gui as gui
import win32process
import win32security as sec
from windows import user
from target import identify,Blocked


def candidate(h):
    try:
        if (not gui.IsWindowVisible(h) or gui.GetWindow(h,4) or not gui.IsWindowEnabled(h)
            or gui.GetWindowLong(h,-20)&0x80 or not gui.GetClassName(h).startswith("Chrome_WidgetWin")):
            return
        pid=win32process.GetWindowThreadProcessId(h)[1]
        proc=psutil.Process(pid)
        app=identify(proc.exe())
        if not app:
            return
        handle=win32api.OpenProcess(0x1000,False,pid)
        if sec.GetTokenInformation(sec.OpenProcessToken(handle,8),20):
            return
        cloaked=ct.c_int()
        if (ct.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h),14,ct.byref(cloaked),4)
                or cloaked.value):
            return
        return (h,pid,proc.create_time(),app)
    except (psutil.Error,win32api.error,OSError):
        return


def visible_bounds(h):
    b=wt.RECT()
    if ct.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h),9,ct.byref(b),ct.sizeof(b)):
        raise Blocked("layout_failed")
    return b.left,b.top,b.right,b.bottom


def half(work,right):
    l,t,r,b=work
    mid=(l+r)//2
    return (mid,t,r,b) if right else (l,t,mid,b)


def apply(io,app,op):
    if op not in ("focus","maximize","normal","snap left","snap right"):
        return "layout_failed"
    # Keep candidate() restricted to coding windows for the attention scanner.
    # Layout of the current foreground requires a normal, non-elevated window.
    from operate import normal
    def current(h):
        if op=="focus" or app:
            return candidate(h)
        return normal(h)
    target=current(io.bound[0])
    if op=="focus" and app and (not target or target[-1]!=app):
        choices=[]
        def visit(h,_):
            c=candidate(h)
            if c and c[-1]==app:
                choices.append(c)
            return True
        gui.EnumWindows(visit,None)
        if len(choices)!=1:
            return "ambiguous"
        target=choices[0]
    if not target or (app and target[-1]!=app):
        return "layout_target"
    h=target[0]
    if gui.IsIconic(h):
        return "layout_target"
    if current(h)!=target:
        return "changed"
    zoom=lambda:bool(user.IsZoomed(wt.HWND(h)))
    if op=="focus":
        io.check()
        if io.guard.foreground()!=h:
            io.progress("focus_attempt")
            user.SetForegroundWindow(wt.HWND(h))
        observed=lambda:io.guard.foreground()==h
    elif op in ("maximize","normal"):
        maximize=op=="maximize"
        io.check()
        if zoom()!=maximize:
            io.progress("layout_attempt")
            user.ShowWindowAsync(wt.HWND(h),3 if maximize else 9)
        observed=lambda:zoom()==maximize and not gui.IsIconic(h)
    else:
        if zoom():
            return "restore_first"
        area=win32api.GetMonitorInfo(win32api.MonitorFromWindow(h,2))["Work"]
        goal=half(area,op=="snap right")
        x,y,r,b=[t+a-v for t,a,v in zip(goal,gui.GetWindowRect(h),visible_bounds(h))]
        io.check()
        io.progress("layout_attempt")
        gui.SetWindowPos(h,0,x,y,r-x,b-y,0x4014)
        observed=lambda:all(abs(x-y)<=2 for x,y in zip(goal,visible_bounds(h)))
    for _ in range(18):
        time.sleep(.04)
        if io.guard.stamp()!=io.stamp or io.guard.held() or current(h)!=target:
            return "layout_failed"
        if observed() and io.guard.foreground()==h:
            return "layout_seen"
    return "layout_failed"
