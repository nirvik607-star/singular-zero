"""Time-based drawing shared by Windows and offscreen playback."""
import math
import time
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QRect
from PySide6.QtGui import (QColor, QPainter, QPen, QFont, QFontMetricsF, QRadialGradient,
                           QLinearGradient, QPainterPath, QTextLayout, QTextOption)
from PySide6.QtWidgets import QWidget, QApplication, QLineEdit, QPushButton


def bound(area,x,y,w,h):
    return max(area.left(),min(x,area.right()+1-w)),max(area.top(),min(y,area.bottom()+1-h))


def font(px=14,weight=QFont.Medium):
    f = QFont("Segoe UI")
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def ease(x):
    x = max(0,min(1,x))
    return 1-(1-x)**4


def smooth(x):
    x = max(0,min(1,x))
    return x*x*(3-2*x)


def clock(widget,step):
    timer = QTimer(widget)
    timer.setTimerType(Qt.PreciseTimer)
    timer.timeout.connect(step)
    timer.start(16)
    return timer


def shadow(p,box,radius,scale=1):
    p.setPen(Qt.NoPen)
    for n in range(12,0,-1):
        p.setBrush(QColor(0,4,12,round(scale*(1+(12-n)**2*.28))))
        d = n*1.15
        p.drawRoundedRect(box.adjusted(-d*.9,-d*.5,d*.9,d*1.35),radius+d,radius+d)


def orb(p,center,r,t,active=True):
    p.save()
    p.translate(center)
    p.scale(r,r)
    p.setPen(Qt.NoPen)
    path = QPainterPath()
    path.addEllipse(QPointF(),1,1)
    p.setClipPath(path)
    sky = QLinearGradient(-.2,-1,.1,1)
    for k,col in ((0,"#017aff"),(.38,"#49bfff"),(.72,"#b7eeff"),(1,"#f6fcff")):
        sky.setColorAt(k,QColor(col))
    p.fillPath(path,sky)
    for i,col in enumerate(("#1869fa","#e4f9ff","#ffffff","#357aff","#f9fdff")):
        a = t*(1.5 if active else .42)+i*1.67
        x = math.sin(a)*.89
        y = (.45 if i in (1,2,4) else -.27)+math.cos(a*1.32)*.39
        glow = QRadialGradient(x,y,1.34)
        ink = QColor(col)
        glow.setColorAt(0,ink)
        ink.setAlpha(0)
        glow.setColorAt(1,ink)
        p.fillPath(path,glow)
    for i in range(3):
        a=t*(2 if active else .6)+i*1.85
        line=QPainterPath(QPointF(-1.2,.1))
        line.cubicTo(-.35,.9*math.sin(a),.35,.72*math.cos(a),1.2,-.2)
        line.lineTo(1.2,1.1)
        line.lineTo(-1.2,1.1)
        p.fillPath(line,QColor(255,255,255,41))
    p.restore()


class Tool(QPushButton):
    def __init__(self,parent,kind,tip,fn):
        super().__init__(parent)
        self.kind = kind
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(fn)
        self.setFixedSize(31,31)

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(15.5,15.5)
        p.setPen(Qt.NoPen)
        k = self.kind
        if self.underMouse() or k=="go":
            p.setBrush(QColor("#ffffff" if k=="go" else "#48484a" if self.isDown() else "#353537"))
            p.drawEllipse(QPointF(),14,14)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#121212" if k=="go" else "#f2f2f2"),1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        if k=="mic":
            p.drawRoundedRect(QRectF(-3,-8,6,11),3,3)
            p.drawArc(QRectF(-6,-6,12,12),180*16,180*16)
            p.drawLine(0,6,0,8)
            if not self.parent().listening:
                p.drawLine(-7,-7,7,7)
        elif k=="close":
            p.drawLine(-4,-4,4,4)
            p.drawLine(4,-4,-4,4)
        elif k=="go":
            p.drawLine(0,-6,0,6)
            p.drawLine(-5,-1,0,-6)
            p.drawLine(5,-1,0,-6)
        elif k=="stop":
            p.setPen(Qt.NoPen)
            p.setBrush(Qt.white)
            p.drawRoundedRect(QRectF(-5,-5,10,10),1.6,1.6)
        p.end()


class Dock(QWidget):
    def __init__(self,host,reduced):
        super().__init__(host)
        self.host = host
        self.reduced = reduced
        self.listening = False
        self.voice_progress = 0.
        self.open = True
        self.amount = 1.
        self.phase = 0.
        self.label = "Ask Zero"
        self.trace_label = ""
        self.banner = ""
        self.red = False
        self.flat = False
        self.input = QLineEdit(self)
        self.review = QLineEdit(self)
        self.review.setReadOnly(True)
        self.review.setAccessibleName("Local draft preview only")
        self.review.hide()
        self.input.setPlaceholderText("Ask Zero")
        self.input.setStyleSheet("background:transparent;color:white;border:none;font:15px 'Segoe UI';padding:0;selection-background-color:#276acc")
        self.input.returnPressed.connect(host.enter)
        self.voice = Tool(self,"mic","Enable mic",host.listen)
        self.go = Tool(self,"go","Run phrase",host.enter)
        self.stop = Tool(self,"stop","Stop",host.stop)
        self.exit = Tool(self,"close","Close Zero",host.close)
        self.input.textChanged.connect(self.layout_tools)
        self.setCursor(Qt.PointingHandCursor)
        self.last = time.monotonic()
        self.timer = clock(self,self.step)
        if self.reduced:
            self.timer.stop()
        self.advance(0)

    def set_open(self,value):
        self.open = value
        self.advance(0)

    def step(self):
        now = time.monotonic()
        self.advance(now-self.last)
        self.last = now

    def advance(self,dt):
        goal = float(self.open)
        self.phase += 0 if self.reduced else dt
        self.amount = goal if self.reduced else goal+(self.amount-goal)*math.exp(-16*dt)
        target = float(self.listening)
        self.voice_progress = target if self.reduced else target+(self.voice_progress-target)*math.exp(-17*dt)
        expanded = 540-272*self.voice_progress
        if self.banner:
            expanded = min(534,max(268,round(QFontMetricsF(font(14)).horizontalAdvance(self.banner))+194))
        if self.trace_label:
            expanded=max(370,expanded+round(QFontMetricsF(font(14)).horizontalAdvance(self.trace_label)))
        if not self.review.isHidden():
            expanded=534
        limit=QApplication.primaryScreen().availableGeometry().width() if self.flat else self.host.width()-8
        w = round(210+self.amount*(min(expanded,limit)-210))
        if self.flat:
            self.setGeometry(-14,-10,w,76)
            self.host.clip_bar()
        else:
            self.setGeometry((self.host.width()-w)//2,0,w,76)
        self.layout_tools()
        self.update()

    def layout_tools(self):
        ready = self.open and self.amount>.76 and self.voice_progress<.3
        self.input.setVisible(ready and not self.listening and not self.banner)
        self.input.setGeometry(62,16,max(40,self.width()-188),34)
        self.review.setGeometry(62,16,max(40,self.width()-188),34)
        self.voice.move(self.width()-119,18)
        self.stop.move(self.width()-85,18)
        self.go.move(self.stop.pos())
        send = bool(ready and self.input.text() and not self.listening)
        self.stop.setVisible(not send and self.open)
        self.go.setVisible(send)
        self.exit.move(self.width()-51,18)
        if not self.open:
            self.voice.move(self.width()-83,18)

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            if not self.open:
                self.host.expand()
            elif not self.listening:
                self.input.setFocus()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(14,10,self.width()-28,47)
        if not self.flat:
            shadow(p,box,23.5,.53)
        p.setBrush(QColor("#101011"))
        p.setPen(Qt.NoPen if self.flat else QPen(QColor(255,255,255,32),1))
        p.drawRoundedRect(box,23.5,23.5)
        amp = math.sin(self.phase*6)*.8 if self.listening else 0
        orb(p,QPointF(39,33.5),13+amp,self.phase,self.listening)
        if self.input.isHidden() and self.review.isHidden():
            p.setFont(font(14))
            p.setPen(QColor("#ff6565") if self.red else Qt.white)
            width=max(20,self.width()-(184 if self.open else 147))
            value=QFontMetricsF(p.font()).elidedText(self.trace_label+(self.banner or self.label),Qt.ElideRight,width)
            p.drawText(QRectF(62,11,width,45),Qt.AlignVCenter,value)
        p.end()


class Ring(QWidget):
    """Passive caption and pointer. The only interactive surface is the dock."""
    def __init__(self,reduced=False):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|
                         Qt.WindowDoesNotAcceptFocus|Qt.WindowTransparentForInput)
        for flag in (Qt.WA_TranslucentBackground,Qt.WA_ShowWithoutActivating,Qt.WA_TransparentForMouseEvents):
            self.setAttribute(flag)
        self.reduced = reduced
        self.state = "sleep"
        self.line = self.revealed = ""
        self.alpha = self.age = self.phase = 0.
        self.bubble = QRectF()
        self.origin = QPointF()
        self.resize(426,126)
        self.anim = clock(self,self.step)
        self.anim.setInterval(100 if reduced else 16)
        self.last = time.monotonic()
        self.show_state("sleep","")

    def point_at(self,point,label):
        screen=(QApplication.screenAt(point.toPoint()) or QApplication.primaryScreen()).availableGeometry()
        self.resize(min(340,screen.width()),126)
        x=round(point.x())-self.width()//2
        below=point.y()-screen.top()<120
        y=round(point.y())-(12 if below else 114)
        self.move(*bound(screen,x,y,self.width(),self.height()))
        self.tip=point-QPointF(self.pos())
        self.caption=QRectF(10,72 if below else 10,self.width()-20,44)
        self.state="guide"
        self.line=label
        self.age=0
        self.last=time.monotonic()
        self.anim.start()
        self.show()
        self.update()

    def show_state(self,state,message,target=None):
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(426,screen.width()),min(126,screen.height()))
        if state in ("queued","requested","observed"):
            return
        self.state = state
        self.age = 0.
        self.line = "" if state in ("off","sleep","listening") else message
        self.revealed = ""
        self.start_alpha = self.alpha
        self.old_shape = self.bubble if self.alpha>.2 else QRectF()
        self.textfont = font(15,QFont.DemiBold)
        self.layout = QTextLayout(self.line,self.textfont)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.layout.setTextOption(option)
        self.layout.beginLayout()
        self.rows = []
        while True:
            row = self.layout.createLine()
            if not row.isValid():
                break
            row.setLineWidth(min(318,self.width()-94))
            row.setPosition(QPointF(0,21*len(self.rows)))
            self.rows.append(row)
        self.layout.endLayout()
        self.w = max([l.naturalTextWidth() for l in self.rows] or [0])+32
        self.h = 21*len(self.rows)+22
        x,y = screen.center().x()-self.width()//2,screen.top()+72
        if target:
            x,y = target.left()-24,target.top()-self.height()+4
            if y<screen.top():
                y = target.bottom()+3
        self.dest = QPointF(*bound(screen,x,y,self.width(),self.height()))
        self.start = QPointF(self.pos()) if self.alpha>.1 else self.origin-QPointF(24,100)
        if self.origin.isNull():
            self.start = self.dest
        self.advance(0)

    def step(self):
        now = time.monotonic()
        self.advance(now-self.last)
        self.last = now

    def advance(self,dt):
        self.phase += dt if not self.reduced else 0
        self.age += dt
        if self.state=="guide":
            if self.age>5:
                self.hide()
                self.anim.stop()
            return
        a = self.age
        if not self.line:
            self.alpha = 0.
            self.revealed = ""
            self.bubble = QRectF()
            self.update()
            return
        duration = {"confirmed":2.4,"cancelled":2.4,"blocked":5}.get(self.state,1e8)
        fade = 1-smooth((a-duration)/.24)
        self.alpha = float(a<duration) if self.reduced else max(self.start_alpha,ease(a/.14))*fade
        travel = 1 if self.reduced else ease(a/.42)
        current = self.start*(1-travel)+self.dest*travel
        current.setY(current.y()-math.sin(travel*math.pi)*19)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(*bound(screen,round(current.x()),round(current.y()),self.width(),self.height()))
        expand = 1 if self.reduced else ease((a-.075)/.27)
        old_w = self.old_shape.width() or 30
        old_h = self.old_shape.height() or 30
        w = old_w+(self.w-old_w)*expand
        h = old_h+(self.h-old_h)*expand
        self.bubble = QRectF(44,103-h,w,h)
        n = len(self.line) if self.reduced else max(0,int((a-.115)*105))
        self.revealed = self.line[:n]
        self.update()

    def paintEvent(self,event):
        if self.state=="guide":
            p=QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#168aff"),2.5))
            p.drawLine(self.tip,self.caption.center())
            p.setBrush(QColor("white"))
            p.drawEllipse(self.tip,5,5)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#101011"))
            p.drawRoundedRect(self.caption,21,21)
            p.setFont(font(15))
            p.setPen(Qt.white)
            label=QFontMetricsF(p.font()).elidedText(self.line,Qt.ElideRight,self.width()-56)
            p.drawText(self.caption,Qt.AlignCenter,label)
            p.end()
            return
        if not self.alpha:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(self.alpha)
        b = self.bubble
        shadow(p,b,19,.56)
        p.setBrush(QColor("#101011"))
        p.drawRoundedRect(b,min(19,b.height()/2),min(19,b.height()/2))
        p.save()
        p.setClipRect(b.adjusted(10,4,-10,-4))
        p.setFont(self.textfont)
        p.setPen(Qt.white)
        fm = QFontMetricsF(self.textfont)
        for i,row in enumerate(self.rows):
            start = row.textStart()
            if start>=len(self.revealed):
                break
            text = self.revealed[start:start+row.textLength()]
            y = b.top()+11+i*21+fm.ascent()
            p.drawText(QPointF(60,y),text)
            if len(self.revealed)<len(self.line) and start+row.textLength()>=len(self.revealed):
                p.setBrush(Qt.white)
                p.drawEllipse(QPointF(65+fm.horizontalAdvance(text),y-5),2,2)
        p.restore()
        # A separate visual pointer cannot move or click the user's cursor.
        p.translate(19,90)
        p.rotate(-12)
        tip = QPainterPath(QPointF(-3,-9))
        tip.lineTo(13,3)
        tip.lineTo(5,4)
        tip.lineTo(0,11)
        tip.closeSubpath()
        p.setPen(QPen(QColor("white"),1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        p.setBrush(QColor("#111113"))
        p.drawPath(tip)
        p.end()
