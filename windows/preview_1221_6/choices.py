"""Short-lived, click-through voice choices. Never captures keyboard focus."""
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QPainter,QColor,QFont,QFontMetrics
from PySide6.QtWidgets import QWidget,QApplication
from workspace import PAGE


class Choices(QWidget):
    def __init__(self):
        super().__init__(None,Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint|
                         Qt.WindowDoesNotAcceptFocus|Qt.WindowTransparentForInput|Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.rows=[]

    def dismiss(self):
        self.hide()
        self.rows=[]

    def present(self,snapshot,anchor):
        self.rows=snapshot.visible()
        self.heading={"windows":"Open windows","discover":"Point only"}.get(snapshot.kind,"Available controls")
        self.page=snapshot.page+1
        self.pages=(len(snapshot.rows)+PAGE-1)//PAGE
        area=QApplication.primaryScreen().availableGeometry()
        self.resize(min(420,area.width()),84+len(self.rows)*38)
        self.move(area.center().x()-self.width()//2,anchor+9)
        self.show()
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#191a20"))
        p.drawRoundedRect(QRectF(self.rect()),18,18)
        def write(x,y,w,value,ink,size=14,bold=False,right=False):
            font=QFont("Segoe UI")
            font.setPixelSize(size)
            font.setWeight(QFont.DemiBold if bold else QFont.Normal)
            p.setPen(QColor(ink))
            p.setFont(font)
            p.drawText(QRectF(x,y,w,26),Qt.AlignVCenter|(Qt.AlignRight if right else Qt.AlignLeft),
                       QFontMetrics(font).elidedText(value,Qt.ElideRight,int(w)))
        width=self.width()
        write(18,10,width-110,self.heading,"#f5f5f8",15,True)
        write(width-96,10,76,f"{self.page} / {self.pages}","#acaabc",12,True,True)
        for i,row in enumerate(self.rows):
            y=44+38*i
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#323045"))
            p.drawRoundedRect(QRectF(17,y,26,26),8,8)
            write(26,y,16,str(i+1),"#c6bcff",13,True)
            write(55,y,width-194,row["name"],"#f5f5fa")
            write(width-136,y,116,row["detail"],"#a2dccd",12,False,True)
        hint="Say “choose two”" + ("   ·   “next page”" if self.page<self.pages else "")+"   ·   “dismiss”"
        write(19,self.height()-36,width-38,hint,"#b4b4c3",12)
        p.end()
