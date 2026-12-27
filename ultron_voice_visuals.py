"""Paint the carmine and cyan voice scenes from the playback envelope."""

import math
from collections import deque

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from ultron_personality import PERSONALITIES, theme_for


def illuminated(color, alpha):
    light = QColor(color)
    light.setAlpha(max(0,min(255,int(alpha))))
    return light


class VoiceScene(QObject):
    changed = Signal()

    def __init__(self, owner):
        super().__init__(owner)
        self.profile = 'ultron'
        self.motion = True
        self.level = self.target = self.phase = 0.
        self.samples = deque([0.] * 48,maxlen=48)
        self.backdrop = QPixmap()
        self.timer = QTimer(self,interval=32)
        self.timer.timeout.connect(self.advance)

    def set_profile(self, key):
        self.profile = key
        self.backdrop = QPixmap()
        self.changed.emit()

    def set_motion(self, enabled):
        self.motion = enabled
        if not enabled:
            self.timer.stop()
            self.level = self.target = self.phase = 0.
            self.samples = deque([0.] * 48,maxlen=48)
        self.changed.emit()

    def feed(self, amplitude):
        if self.motion:
            self.target = min(1.,max(0.,amplitude*1.27))
            if not self.timer.isActive():
                self.timer.start()

    def release(self):
        self.target = 0.

    def advance(self):
        self.level += (self.target-self.level)*(.55 if self.target>self.level else .2)
        self.target *= .91
        self.samples.append(self.level)
        self.phase += .13
        if self.level<.008 and self.target<.008 and max(self.samples)<.022:
            self.level = self.target = 0.
            self.timer.stop()
        self.changed.emit()

    @property
    def accent(self):
        return PERSONALITIES[self.profile].accent

    def ambient(self, painter, bounds):
        size = bounds.size()
        if not size.isValid() or not size.width() or not size.height():
            return
        if self.backdrop.size()!=size:
            self.backdrop=QPixmap(size)
            palette=theme_for(self.profile)
            self.backdrop.fill(QColor(palette['background']))
            canvas=QPainter(self.backdrop)
            width,height=size.width(),size.height()
            for x,y,scale,alpha in ((.60,.34,.64,55),(.98,.76,.52,41),(.19,.81,.50,31),(.79,.03,.40,37)):
                center=QPointF(width*x,height*y)
                halo=QRadialGradient(center,max(width,height)*scale)
                halo.setColorAt(0,illuminated(self.accent,alpha*palette['bloom']))
                halo.setColorAt(.44,illuminated(self.accent,alpha*.27*palette['bloom']))
                halo.setColorAt(1,illuminated(self.accent,0))
                canvas.fillRect(self.backdrop.rect(),halo)
            canvas.end()
        painter.drawPixmap(bounds.topLeft(),self.backdrop)

    def wave(self,painter,bounds,compact=False):
        area=QRectF(bounds)
        if area.width()<12 or area.height()<8:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(area)
        history=list(self.samples)
        carmine=self.profile=='ultron'
        palette=theme_for(self.profile)
        for lane in range(3):
            spine=QPainterPath()
            center=area.top()+area.height()*(.52+(.05 if carmine else .033)*(lane-1))
            for index,level in enumerate(history):
                t=index/(len(history)-1)
                taper=math.sin(math.pi*t)**.68
                amplitude=area.height()*(.02+.19*level+.08*self.level)*taper*palette['wave']
                phase=t*(13.5 if carmine else 10.5)+self.phase*(1.55 if carmine else 1)+lane*.73
                harmonic=.22*math.sin(phase*3.25) if carmine else .16*math.sin(phase*1.8)
                point=QPointF(area.left()+area.width()*t,center+amplitude*(math.sin(phase)+harmonic))
                if index:
                    spine.lineTo(point)
                else:
                    spine.moveTo(point)
            energy=self.level
            for width,alpha in ((27,7+energy*18),(13,13+energy*32),(6,25+energy*52),(1.5,80+energy*120)):
                blur=max(1.,width*(.43 if compact else 1.))
                gradient=QLinearGradient(area.left(),0,area.right(),0)
                color=illuminated(self.accent,alpha*(1.-.15*lane)*(palette['bloom'] if width>2 else 1.))
                for stop,tint in ((0,illuminated(self.accent,0)),(.12,color),(.88,color),(1,illuminated(self.accent,0))):
                    gradient.setColorAt(stop,tint)
                painter.setPen(QPen(gradient,blur,Qt.SolidLine,Qt.RoundCap))
                painter.drawPath(spine)
        painter.restore()


class VoiceCore(QWidget):
    def __init__(self, scene):
        super().__init__()
        self.scene=scene
        self.setMinimumHeight(120)
        self.setAccessibleName('Visualização da voz')
        scene.changed.connect(self.update)

    def sizeHint(self):
        return QSize(380,174)

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center=QPointF(self.width()/2,self.height()/2)
        radius=min(self.height()*.46,self.width()*.24)
        halo=QRadialGradient(center,radius*1.44)
        for stop,alpha in ((0,104),(.36,49),(.76,12),(1,0)):
            halo.setColorAt(stop,illuminated(self.scene.accent,alpha))
        painter.setPen(Qt.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center,radius*1.44,radius*1.44)
        painter.setBrush(Qt.NoBrush)
        for index,scale in enumerate((.46,.62,.76,.94,1.1)):
            width=radius*(scale+self.scene.level*.13)
            height=width*(.63 if self.scene.profile=='jarvis' else .85)
            painter.setPen(QPen(illuminated(self.scene.accent,133-index*19),1.15))
            painter.drawEllipse(center,width,height)
        wave=QRectF(center.x()-radius*2.35,center.y()-radius*.75,radius*4.7,radius*1.5)
        self.scene.wave(painter,wave)
