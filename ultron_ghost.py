"""Ghost Mode settings and click-through annotations at the cursor."""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget
from ultron_mic import input_devices
from ultron_personality import theme_for


def exclude_overlay(widget):
    if sys.platform!='win32':
        return
    user=ctypes.WinDLL('user32',use_last_error=True)
    setting=user.SetWindowDisplayAffinity
    setting.argtypes=[wintypes.HWND,wintypes.DWORD]
    setting.restype=wintypes.BOOL
    setting(int(widget.winId()),0x11)


def ghost_options(parent, selection):
    dialog=QDialog(parent)
    dialog.setWindowTitle('Modo Fantasma')
    layout=QVBoxLayout(dialog)
    info=QLabel('Diga “Ultron” ou “Jarvis” antes de cada pedido. O reconhecimento usa o microfone local. '
                'O DeskDive mostra um indicador compacto quando está disponível. Use o ícone da bandeja para voltar.')
    info.setWordWrap(True)
    layout.addWidget(info)
    microphones=QComboBox()
    microphones.setAccessibleName('Microfone do Ultron')
    microphones.addItem('Padrão do Windows','')
    try:
        import sounddevice as sd
        for _,key,name in input_devices(sd):
            microphones.addItem(name,key)
    except (ImportError,OSError,RuntimeError,ValueError):
        layout.addWidget(QLabel('O Windows não listou os dispositivos de áudio.'))
    selected=microphones.findData(selection)
    if selected < 0:
        microphones.addItem('Microfone salvo (desconectado)',selection)
        selected=microphones.count()-1
    microphones.setCurrentIndex(selected)
    layout.addWidget(QLabel('Entrada de áudio'))
    layout.addWidget(microphones)
    hint=QLabel('Ao ativar, fale e observe o medidor no HUD. Diga “Ultron, teste o microfone” para confirmar o reconhecimento.')
    hint.setWordWrap(True)
    layout.addWidget(hint)
    cloud=QCheckBox('Analisar capturas solicitadas com NVIDIA')
    cloud.setToolTip('A imagem é enviada à NVIDIA apenas ao pedir a leitura da tela.')
    layout.addWidget(cloud)
    screen=QCheckBox('Acompanhar tela principal no PC')
    layout.addWidget(screen)
    hint=QLabel('Com a visão ativa, a última captura fica só na memória. '
                'Diga “Ultron, o que está na tela?” para analisá-la com o modelo local.')
    hint.setWordWrap(True)
    layout.addWidget(hint)
    admin=QComboBox()
    admin.setAccessibleName('Permitir pedir acesso de administrador')
    admin.addItem('Não',False)
    admin.addItem('Sim',True)
    layout.addWidget(QLabel('Permitir pedir acesso de administrador?'))
    layout.addWidget(admin)
    hint=QLabel('Se uma janela exigir essa permissão, o Windows pede sua confirmação para fechá-la.')
    hint.setWordWrap(True)
    layout.addWidget(hint)
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText('Ativar Modo Fantasma')
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return (screen.isChecked(),microphones.currentData(),admin.currentData(),cloud.isChecked()) if dialog.exec()==QDialog.Accepted else None


class GhostHUD(QObject):
    """Show cursor-local work and results without a persistent app panel."""

    def __init__(self, parent):
        super().__init__(parent)
        self.personality = 'ultron'
        self.text = ''
        self.notice = QLabel(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                             | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.notice.setObjectName('ghostCursorNotice')
        self.notice.setAttribute(Qt.WA_ShowWithoutActivating)
        self.notice.setAttribute(Qt.WA_TranslucentBackground)
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.notice.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.notice.setContentsMargins(12, 8, 12, 8)
        self.marker = CursorMarker(None)
        self.follow = QTimer(self, interval=35)
        self.follow.timeout.connect(self.place_notice)
        self.feedback = QTimer(self, interval=6500, singleShot=True)
        self.feedback.timeout.connect(self.hide_notice)
        self.set_personality('ultron')

    def set_personality(self, key):
        self.personality = key
        self.marker.personality = key
        self.marker.update()
        theme = theme_for(key)
        self.notice.setStyleSheet(
            'QLabel#ghostCursorNotice { color: #f7f5ff; border: 1px solid '
            + theme['accent'] + '; background: ' + theme['background']
            + '; border-radius: 11px; font-size: 13px; }')

    def show_progress(self, text):
        self.feedback.stop()
        self.show_notice(text)

    def finish_progress(self):
        if not self.feedback.isActive():
            self.hide_notice()

    def show_result(self, text):
        self.show_notice(text)
        self.feedback.start()

    def show_notice(self, text):
        self.text = ' '.join(text.split())
        if len(self.text) > 320:
            self.text = self.text[:317].rstrip() + '…'
        self.notice.setText(self.text)
        self.place_notice()
        if not self.notice.isVisible():
            self.notice.show()
            exclude_overlay(self.notice)
        self.follow.start()

    def place_notice(self):
        point = QCursor.pos()
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        width = min(396, area.width(), max(80, self.notice.fontMetrics().horizontalAdvance(self.text) + 26))
        content = self.notice.fontMetrics().boundingRect(
            QRect(0, 0, width - 24, area.height()), Qt.TextWordWrap, self.text)
        height = min(area.height(), content.height() + 18)
        x = point.x() + 24
        if x + width > area.right():
            x = point.x() - width - 18
        y = point.y() + 22
        if y + height > area.bottom():
            y = point.y() - height - 18
        self.notice.setGeometry(max(area.left(), min(x, area.right() - width + 1)),
                                max(area.top(), min(y, area.bottom() - height + 1)), width, height)

    def hide_notice(self):
        self.follow.stop()
        self.notice.hide()

    def end(self):
        self.feedback.stop()
        self.hide_notice()
        self.marker.timer.stop()
        self.marker.hide()

    def mark(self, point):
        self.marker.flash(point)


class CursorMarker(QWidget):
    def __init__(self, owner):
        super().__init__(owner, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(62, 62)
        self.personality='ultron'
        self.timer = QTimer(self, interval=700, singleShot=True)
        self.timer.timeout.connect(self.hide)

    def flash(self, point):
        self.move(point.x() - self.width() // 2, point.y() - self.height() // 2)
        self.show()
        self.timer.start()

    def showEvent(self,event):
        super().showEvent(event)
        exclude_overlay(self)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QPointF(31, 31)
        glow = QRadialGradient(center, 29)
        theme=theme_for(self.personality)
        color=QColor(theme['accent'])
        for stop,alpha in ((0,28),(.6,188),(1,0)):
            color.setAlpha(min(255,round(alpha*theme['bloom'])))
            glow.setColorAt(stop,color)
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, 29, 29)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(theme['accent']), 2.5))
        painter.drawEllipse(center, 15, 15)
