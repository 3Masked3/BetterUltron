"""Capture only the latest primary-screen frame. Encode it off the UI thread."""

import base64
import time

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication


class ScreenFeed(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.frame = None
        self.captured_at = 0
        self.timer = QTimer(self, interval=450)
        self.timer.timeout.connect(self.capture)

    def start(self):
        self.capture()
        self.timer.start()

    def stop(self):
        self.timer.stop()
        self.frame = None
        self.captured_at = 0

    def capture(self):
        screen = QApplication.primaryScreen()
        if screen is None:
            self.frame = None
            return
        pixmap = screen.grabWindow(0)
        self.frame = None if pixmap.isNull() else pixmap.toImage()
        self.captured_at = time.monotonic()

    def latest(self):
        if not self.timer.isActive():
            raise RuntimeError('Ative a visão local para ler a tela.')
        if self.frame is None or time.monotonic() - self.captured_at > 2:
            raise RuntimeError('Não consegui capturar a tela principal.')
        return self.frame


def encode_frame(frame):
    if frame.width() > 1280 or frame.height() > 800:
        frame = frame.scaled(1280, 800, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    saved = frame.save(buffer, 'JPG', 80)
    buffer.close()
    if not saved:
        raise RuntimeError('Não consegui preparar a captura.')
    return base64.b64encode(bytes(data)).decode('ascii')
