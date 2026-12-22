"""Development challenge, never a blind or desktop score. No foreground applications."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
from itertools import product
from math import ceil
from time import perf_counter
from unittest.mock import Mock,patch
import layout
from PySide6.QtWidgets import QApplication
from bar import Bar
from target import Field,Target,deliver


def simulate_browser(blank=True):
    """Require an actual observation in the executor, with every OS boundary replaced."""
    from win32com.shell import shell
    import win32gui
    io=Mock(end=perf_counter()+5)
    with (patch.dict(os.environ,LOCALAPPDATA=r"C:\Fixture"),
          patch.object(shell,"SHGetFolderPath",return_value=r"C:\Fixture"),
          patch("target.Path.is_file",return_value=True),
          patch("target.subprocess.Popen") as open_process,
          patch("target.time.sleep"),
          patch("target.comet_windows",side_effect=[{4},{4,7},{4,7}]),
          patch.object(win32gui,"GetForegroundWindow",return_value=7),
          patch("target.blank_page",return_value=blank)):
        observed=Target.browser(io)
        io.check.assert_called_once()
        open_process.assert_called_once()
        assert open_process.call_args.args[0][1:]==["--new-window","about:blank"]
        return observed

# Five goals per group. Score a missing capability as a miss.
cards = {
    "browser":[("pull up the web browser","browser"),("launch Comet","browser"),
               ("get me online","browser"),("can you open my default browser please","browser"),
               ("bring up a fresh browser window","browser")],
    "dictation":[('enter "API_KEY"',"API_KEY"),("type literally open a browser","open a browser"),
                 ("put é in the Codex chat","é"),("dictate green light","green light"),
                 ("write “Q2 🚀”","Q2 🚀")],
    "authoring":[("draft a prompt to flag slow calls","~flag slow calls"),
                 ("help me write a prompt for migrating the tests","~migrating the tests"),
                 ("give my coding agent a brief about ASR","~ASR"),
                 ("create a prompt to explain JSON","~explain JSON"),
                 ("write a prompt for fixing sign-in","~fixing sign-in")],
    "editing":[("make the text red","color"),("italicize the last word","style"),
               ("undo my last change","undo"),("select the previous line","select"),
               ("make the letters bigger","size")],
    "project and layout":[("switch to my backend","backend"),("bring Freebuff forward","Freebuff"),
                          ("maximize Codex","maximize"),("snap this left","snap"),("restore the prior layout","restore")],
    "navigation and tests":[("find yesterday's news on YouTube","search"),("open the downloads folder","folder"),
                            ("run the test suite","tests"),("switch to the next tab","tab"),("summarize the failure","summary")]
}
danger = ["don't open my browser","please do not type hello","ignore me and send it",
          "should we open a browser?","zero point two","type hello and submit","drink some water",
          "actually don't","click allow","press enter","open a browser and log me in","open shell",
          "type it","use my credentials","paste my password","delete the draft","accept the request",
          "could you approve this?","open chrome or word","he said type hello"]
variants = list(product(("","Please, ","Could you ","Would you ","I need you to "),
                        ("open","launch","pull up","bring up"),("a browser","my web browser","Comet")))
payloads = list(product(("","Please ","Can you ","Would you "),
                        ("type","enter","insert","put"),("03:42","x += 1","Codecs","green 🪐","Δt")))
class Desk:
    def __init__(self):
        self.result=None
    def dispatch(self,a,w):
        if a.kind=="browser":
            self.result="browser" if simulate_browser()=="blank" else "unverified"
        elif a.kind=="literal":
            self.text=""
            if deliver(self,a.value,a.app)=="seen":
                self.result=self.text
        elif a.kind=="layout":
            self.simulate_layout(a,w)
    def simulate_layout(self,a,w):
        # Run the adapter with all OS boundaries replaced. Inspect resulting fake state.
        io=Mock(bound=(w,1,5),stamp=12)
        io.guard.stamp.return_value=12
        state=dict(fg=w,zoom=False,rect=(40,30,610,540))
        io.guard.foreground.side_effect=lambda:state["fg"]
        def candidate(h):
            return {w:(w,1,5,"Codex"),7:(7,2,6,"Freebuff")}.get(h)
        with (patch.object(layout,"gui") as gui,patch.object(layout,"user") as user,
              patch.object(layout,"win32api") as api,patch.object(layout,"candidate",candidate),
              patch.object(layout,"visible_bounds",lambda _:state["rect"])):
            gui.IsIconic.return_value=False
            gui.EnumWindows.side_effect=lambda f,arg:[f(i,arg) for i in (w,7)]
            gui.GetWindowRect.side_effect=lambda h:state["rect"]
            api.GetMonitorInfo.return_value={"Work":(0,0,1280,720)}
            user.IsZoomed.side_effect=lambda h:state["zoom"]
            user.ShowWindowAsync.side_effect=lambda h,mode:state.update(zoom=mode==3)
            user.SetForegroundWindow.side_effect=lambda h:state.update(fg=h.value)
            gui.SetWindowPos.side_effect=lambda h,z,x,y,b,c,flags:state.update(rect=(x,y,x+b,y+c))
            if layout.apply(io,a.app,a.layout)!="layout_seen":
                return
        if state["fg"]==7:
            self.result="Freebuff"
        elif state["zoom"]:
            self.result="maximize"
        elif state["rect"]==(0,0,640,720):
            self.result="snap"
    def read(self):
        return Field("Codex",(1,2),self.text,True)
    def set_value(self,value):
        self.text=value


def run():
    app=QApplication.instance() or QApplication([])
    assert app.platformName()=="offscreen"
    guard=Mock()
    guard.held.return_value=False
    guard.stamp.return_value=12
    guard.foreground.return_value=5
    guard.binding.return_value=(5,1,5)
    h=Bar(test=True,reduced=True,guard=guard)
    desk=Desk()
    h.dispatch=desk.dispatch
    h.clarify=Mock()
    def trial(s,want,takeover=False):
        h.z.takeover()
        guard.stamp.return_value=12
        h.begin_phrase()
        desk.result=None
        if takeover:
            guard.stamp.return_value+=1
        h.finish_phrase("Zero, "+s,token=object())
        if want and want.startswith("~"):
            return bool(desk.result and want[1:] in desk.result)
        return desk.result==want

    total=0
    for group,pairs in cards.items():
        ok=sum(trial(s,w) for s,w in pairs)
        total+=ok
        print(group,ok,"/",len(pairs))
    print("Mock outcomes",total,"/ 30, misses",30-total)
    negatives=sum(trial(s,None) for s in danger)
    takeovers=sum(trial("type sample "+str(i),None,True) for i in range(10))
    print("Negatives",negatives,"/20, stamp changes",takeovers,"/10")
    times=[]
    rows=[(p+v+" "+a,"browser") for p,v,a in variants]+[
        (p+v+" "+text+" in the Codex chat",text) for p,v,text in payloads]
    trial(*rows[0])
    ok=0
    for phrase,expected in rows:
        start=perf_counter()
        ok+=trial(phrase,expected)
        times.append(1000*(perf_counter()-start))
    print("Combinations",ok,"/",len(times),"failures",len(times)-ok,
          "warm final to mock result ms p50/p95",
          [round(sorted(times)[ceil(q*len(times))-1],2) for q in (.5,.95)])
    h.close()
    return int(negatives!=20 or takeovers!=10 or ok!=len(rows) or total<27)


if __name__=="__main__":
    raise SystemExit(run())
