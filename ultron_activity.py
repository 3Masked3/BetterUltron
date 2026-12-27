"""Show observable progress for a task without exposing private model reasoning."""

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from ultron_personality import PERSONALITIES, active_theme, theme_color


class ActivityPanel(QWidget):
    def __init__(self, empty='Aguardando um pedido'):
        super().__init__()
        self.state='idle'
        self.started=0
        self.steps=[]
        self.setMinimumHeight(64)
        self.setAccessibleName('Atividade do Ultron')
        outer=QHBoxLayout(self)
        outer.setContentsMargins(18,11,13,11)
        outer.setSpacing(12)
        labels=QVBoxLayout()
        labels.setSpacing(2)
        outer.addLayout(labels,1)
        self.heading=QLabel('',objectName='activityHeading')
        labels.addWidget(self.heading)
        self.step=QLabel(empty,objectName='activityStep')
        self.step.setTextFormat(Qt.PlainText)
        self.step.setWordWrap(True)
        labels.addWidget(self.step)
        self.elapsed=QLabel('',objectName='activityTime',alignment=Qt.AlignRight|Qt.AlignVCenter)
        outer.addWidget(self.elapsed)
        self.timer=QTimer(self,interval=80)
        self.timer.timeout.connect(self.tick)
        self.set_personality(active_theme())

    def set_personality(self, key):
        name=PERSONALITIES[key].name
        self.heading.setText('ATIVIDADE · '+name.upper())
        self.setAccessibleName('Atividade · '+name)
        self.update()

    def begin(self,message):
        self.started=time.monotonic()
        self.state='working'
        self.steps.clear()
        self.advance(message)
        self.timer.start()

    def advance(self,message):
        self.step.setText(message)
        if not self.steps or self.steps[-1]!=message:
            self.steps.append(message)
            self.setToolTip('\n'.join(self.steps))
            self.setAccessibleDescription(message)
        self.tick()

    def end(self,message,failed=False):
        self.state='failed' if failed else 'done'
        self.timer.stop()
        self.advance(message)
        self.started=0

    def tick(self):
        if self.started:
            seconds=int(time.monotonic()-self.started)
            self.elapsed.setText(f'{seconds//60}:{seconds%60:02d}')
        self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        bounds=self.rect().adjusted(1,1,-1,-1)
        clip=QPainterPath()
        clip.addRoundedRect(QRectF(bounds),12,12)
        painter.fillPath(clip,QColor(theme_color('#231723')))
        painter.setClipPath(clip)
        current=time.monotonic()
        active=self.state=='working'
        pulse=(.5+.5*math.sin(current*2.8)) if active else .38
        origin=QPointF(48+self.width()*.17*pulse,-5)
        glow=QRadialGradient(origin,max(96,min(self.width()*.65,435)))
        hot=QColor(theme_color('#bd2148'))
        hot.setAlpha(int((70 if active else 42)+pulse*45))
        glow.setColorAt(0,hot)
        hot.setAlpha(0)
        glow.setColorAt(1,hot)
        painter.fillRect(bounds,glow)
        if active:
            x=(current*.24 % 1.0)*self.width()
            beam=QLinearGradient(x-46,0,x+46,0)
            beam.setColorAt(0,hot)
            beam.setColorAt(.5,QColor(theme_color('#ff6a80')))
            beam.setColorAt(1,hot)
            painter.fillRect(0,self.height()-4,self.width(),2,beam)
        painter.setClipping(False)
        painter.strokePath(clip,QPen(QColor(theme_color('#aa4559' if self.state=='failed' else '#623448'))))
