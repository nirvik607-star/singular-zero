"""Local Windows safety signals. No hooks, hotkeys, clipboard, input or screen capture."""
import ctypes as ct
from ctypes import wintypes as wt

user = ct.WinDLL("user32",use_last_error=True)
kernel = ct.WinDLL("kernel32",use_last_error=True)


class Last(ct.Structure):
    _fields_ = [("cbSize",wt.UINT),("dwTime",wt.DWORD)]


def unlocked():
    # Request read-only access to the current input desktop. Never switch it.
    user.OpenInputDesktop.restype = wt.HANDLE
    desktop = user.OpenInputDesktop(0,False,1)
    if not desktop:
        return False
    try:
        name = ct.create_unicode_buffer(128)
        size = wt.DWORD()
        return bool(user.GetUserObjectInformationW(wt.HANDLE(desktop),2,name,ct.sizeof(name),
                                                    ct.byref(size)) and name.value.lower()=="default")
    finally:
        user.CloseDesktop(wt.HANDLE(desktop))


def conflict():
    kernel.OpenMutexW.restype = wt.HANDLE
    handle = kernel.OpenMutexW(0x100000,False,r"Local\SingularVoiceMain")
    if handle:
        kernel.CloseHandle(wt.HANDLE(handle))
        return True
    return ct.get_last_error()!=2


class Signals:
    def stamp(self):
        t = Last(ct.sizeof(Last),0)
        if not user.GetLastInputInfo(ct.byref(t)):
            return None
        return t.dwTime

    def foreground(self):
        user.GetForegroundWindow.restype = wt.HWND
        return user.GetForegroundWindow()

    def binding(self):
        import win32process, psutil
        h = self.foreground()
        if h:
            try:
                pid = win32process.GetWindowThreadProcessId(h)[1]
                return h,pid,psutil.Process(pid).create_time()
            except Exception:
                return None

    def held(self):
        # Transient down-state only. No key history is collected.
        return any(user.GetAsyncKeyState(i)&0x8000 for i in range(1,255))

    def available(self):
        import psutil
        return (self.compatible()
                and psutil.virtual_memory().available>1_800_000_000)

    def compatible(self):
        return not conflict() and unlocked() and self.stamp() is not None

class Guard(Signals):
    def __init__(self):
        kernel.CreateMutexW.restype = wt.HANDLE
        self.lock = kernel.CreateMutexW(None,False,r"Local\SingularZeroPractice")
        if not self.lock or ct.get_last_error()==183:
            raise RuntimeError("Zero is already open or unavailable")


def inspect_codex():
    """Read only, bounded by the caller's process timeout."""
    from target import Target,Blocked
    import time
    g = Signals()
    try:
        io = Target(dict(binding=g.binding(),stamp=g.stamp(),end=time.monotonic()+3))
        io.init_chat()
        field = io.read()
        if field.app!="Codex" or field.text or not field.at_end or io.read()!=field:
            return "blocked · focus a stable empty Codex chat"
        io.writable()
        return "Empty editor with ValuePattern · project, thread and submission state unverified"
    except Blocked as e:
        return "blocked · "+str(e)
    except Exception:
        return "blocked · editor unavailable"
