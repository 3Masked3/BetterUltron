"""Coordinate the voice session, local vision, inference, and Windows actions."""

import re
import threading
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import QMessageBox, QSystemTrayIcon

from ultron_audio import speech_output_enabled
from ultron_computer import APP_NAMES, CLOSE_NAMES, GhostDesktop, click_pointer, close_app, launch_app
from ultron_ghost import GhostHUD
from ultron_ghost_actions import move_pointer, parse_command
from ultron_ghost_speech import VoicePhrases
from ultron_ghost_intent import speech_intent
from ultron_ghost_browser import open_web_targets
from ultron_personality import PERSONALITIES, greeting_at
from ultron_skills import desktop_progress


class GhostRuntime(QObject):
    finished = Signal(int, str, object, str, str, bool)
    phrase = Signal(int, object, str, bool)

    def __init__(self, app, answer, describe, speakable):
        super().__init__(app)
        self.app = app
        self.answer = answer
        self.describe = describe
        self.speakable = speakable
        self.desktop = GhostDesktop(self)
        self.muted = False
        self.cloud_vision = False
        self.hud = None
        self.active = False
        self.allow_admin = False
        self.allow_clicks = False
        self.click_permission_until = 0
        self.epoch = 0
        self.jobs = {}
        self.history = []
        self.spoken = deque()
        self.retiring = set()
        self.finished.connect(self.complete, Qt.QueuedConnection)
        self.phrase.connect(self.play_phrase, Qt.QueuedConnection)

    def start(self, vision, resume_mic=False, allow_admin=False, cloud_vision=False):
        app = self.app
        if self.active or app.busy or app.dictation:
            return
        self.previous_mic = app.mic.isChecked() or resume_mic
        self.allow_admin = allow_admin
        self.cloud_vision = cloud_vision
        self.muted = False
        self.allow_clicks = False
        self.click_permission_until = 0
        self.active = True
        self.epoch += 1
        app.commands.ghost.set()
        if not app.mic.isChecked():
            app.mic.setChecked(True)
            if not app.mic.isChecked():
                self.close()
                QMessageBox.information(app, 'Modo Fantasma', 'O microfone está encerrando outra sessão. Tente novamente.')
                return
        app.save_session()
        if dialog := getattr(app, 'computer_use', None):
            dialog.hide()
        if app.tray.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            app.hide()
        if self.hud is None:
            self.hud = GhostHUD(self)
        self.hud.set_personality(app.personality)
        self.desktop.set_vision(vision)
        self.desktop.start_session()
        self.listen_status()

    def close(self):
        if not self.active:
            return
        self.active = False
        self.allow_admin = False
        self.allow_clicks = False
        self.click_permission_until = 0
        self.epoch += 1
        self.history.clear()
        self.interrupt()
        self.desktop.set_vision(False)
        self.desktop.shutdown()
        self.app.commands.ghost.clear()
        if not self.previous_mic:
            self.app.mic.setChecked(False)
        if self.hud:
            self.hud.end()
        self.app.tray.setToolTip(PERSONALITIES[self.app.personality].name+' · BetterUltron')

    def interrupt(self):
        self.app.stop_voice.set()
        self.spoken.clear()
        for cancel in self.jobs.values():
            cancel.set()
        if self.active:
            if self.hud:
                self.hud.end()
            self.listen_status()

    def set_status(self, text):
        if self.active and self.hud and not self.hud.feedback.isActive():
            if not any(slot in self.jobs for slot in ('vision','action')):
                self.hud.show_progress(text)

    def mic_ready(self, name):
        if self.active:
            self.listen_status()

    def listen_status(self):
        name=PERSONALITIES[self.app.personality].name
        self.app.tray.setToolTip(f'{name} · Modo Fantasma')
        if self.hud:
            self.hud.finish_progress()

    def say(self, message, silent=False):
        if not speech_output_enabled(muted=self.muted,silent=silent):return
        clean = self.speakable(message)
        if re.match(r'^(?:ultron|ultrão|j[áa]rvis)\b',clean,re.I):
            clean = 'Em resposta, '+clean
        if len(clean) > 320:
            clean = clean[:320].rsplit(' ', 1)[0] + '.'
        if self.app.speaking.is_set():
            self.spoken.append(clean)
        else:
            self.app.play_voice(clean, fast=True)

    def voice_done(self, error):
        if not self.active:
            return
        if error:
            self.spoken.clear()
            self.set_status('Áudio indisponível')
        elif self.spoken:
            self.app.play_voice(self.spoken.popleft(), fast=True)
        elif not any(not cancel.is_set() for cancel in self.jobs.values()):
            self.listen_status()

    def dispatch(self, question):
        if not self.active:
            return
        intent=speech_intent(question)
        if intent.mute is not None:
            self.muted=intent.mute
            if self.muted:
                self.app.stop_voice.set()
                self.spoken.clear()
            self.hud.show_result('Modo mudo ativo' if self.muted else 'Voz reativada')
            return
        question=intent.command
        if not question:return
        silent=intent.silent or self.muted
        def say(message):
            self.say(message,silent=silent)
        def submit(slot,status,text,run):
            self.submit(slot,status,text,run,silent=silent)
        try:
            command = parse_command(question)
            kind = command.kind
            if kind == 'exit':
                self.app.show_from_tray()
            elif kind == 'interrupt':
                self.interrupt()
                self.hud.show_result('Tarefa interrompida')
            elif kind == 'quit':
                self.app.quit_app()
            elif kind == 'personality':
                self.app.set_personality(command.value)
                if command.value=='jarvis':
                    say(greeting_at(datetime.now().astimezone())+' Jarvis à disposição.')
                else:
                    say('Ultron online.')
            elif kind in {'allow_clicks','deny_clicks','approve_pending'}:
                if kind=='approve_pending' and time.monotonic()>self.click_permission_until:
                    say('Não há uma autorização pendente.')
                    return
                self.allow_clicks=kind!='deny_clicks'
                self.click_permission_until=0
                say('Cliques por voz autorizados nesta sessão.' if self.allow_clicks else 'Cliques por voz desativados.')
            elif kind == 'click':
                if not self.allow_clicks:
                    self.click_permission_until=time.monotonic()+30
                    message='Preciso de autorização para clicar. Diga “eu autorizo”.'
                    self.hud.show_result(message)
                    say(message)
                    return
                point=QCursor.pos()
                click_pointer()
                self.hud.mark(point)
                self.hud.show_result('Clique enviado')
            elif kind == 'browser':
                self.hud.show_progress('Abrindo navegador')
                result=open_web_targets(command.value)
                self.hud.show_result(result)
                say(result)
            elif kind == 'test_mic':
                self.hud.show_result('Comando reconhecido')
                say('Recebi seu comando. O microfone está funcionando.')
            elif kind == 'controls':
                self.app.show_from_tray()
                self.app.open_computer()
            elif kind in {'pause_vision', 'enable_vision'}:
                enabled = kind == 'enable_vision'
                self.desktop.set_vision(enabled)
                if not enabled and (cancel := self.jobs.get('vision')):
                    cancel.set()
                result='Visão local ligada.' if enabled else 'Visão local pausada.'
                self.hud.show_result(result)
                say(result)
            elif kind == 'move':
                self.hud.mark(move_pointer(*command.value))
                self.hud.show_result('Cursor movido')
            elif kind in {'mail', 'draft'}:
                opened = QDesktopServices.openUrl(command.value)
                if opened:
                    say('Compositor solicitado ao Windows. Revise a mensagem no aplicativo.')
                else:
                    say('O Windows não abriu o aplicativo de e-mail.')
            elif kind == 'launch':
                submit('action', 'Abrindo aplicativo', question, lambda _: self.launch(command.value))
            elif kind == 'close':
                key,query=command.value
                label=CLOSE_NAMES.get(key,query)
                allow_admin=self.allow_admin
                submit('action','Fechando '+label,question,lambda _:close_app(key,query,allow_admin=allow_admin))
            elif kind == 'vision':
                frame=self.desktop.prepare_observation()
                personality=self.app.personality
                cloud=self.cloud_vision
                submit('vision','Lendo a tela',question,
                       lambda cancel:self.observe_and_describe(question,frame,personality,cloud,cancel))
            else:
                model = self.app.model_picker.currentData()
                history = self.history.copy()
                web_mode = self.app.mode
                self.submit_chat(question, history, model, web_mode,silent=silent)
        except (OSError, RuntimeError, ValueError) as error:
            self.hud.show_result(str(error))
            say(str(error))

    def observe_and_describe(self,question,frame,personality,cloud,cancel):
        mime,image,source=self.desktop.observe(frame,cancel)
        if cloud:
            try:
                return self.app.describe_nvidia(question,mime,image,cancel,personality,source)
            except InterruptedError:
                raise
            except (OSError,RuntimeError,ValueError):
                return 'NVIDIA indisponível. Usei a visão local. '+self.describe(question,image,cancel,personality,source)
        return self.describe(question,image,cancel,personality,source)

    @staticmethod
    def launch(key):
        launch_app(key)
        return 'Abri ' + APP_NAMES[key] + '.'

    def accept_voice(self, question, during_playback=False):
        if during_playback or self.app.speaking.is_set():
            self.app.stop_voice.set()
            self.spoken.clear()
            for slot in ('chat','vision'):
                if cancel := self.jobs.get(slot):
                    cancel.set()
        self.dispatch(question)

    def submit_chat(self, question, history, model, web_mode, silent=False):
        personality=self.app.personality
        if previous := self.jobs.get('chat'):
            if len(self.retiring) >= 2:
                self.say('Ainda estou encerrando os pedidos anteriores.',silent=silent)
                return
            previous.set()
            self.retiring.add(previous)
            del self.jobs['chat']
        self.submit('chat','Respondendo',question,
                    lambda cancel,publish:self.answer(history,question,model,web_mode,cancel,publish,personality),
                    stream=True,silent=silent)

    def play_phrase(self, epoch, cancel, text, silent):
        if self.active and self.epoch == epoch and not cancel.is_set():
            self.say(text,silent=silent)

    def submit(self, slot, status, question, run, stream=False,silent=False):
        if slot in self.jobs:
            if self.jobs[slot].is_set():
                self.say('Ainda estou encerrando o pedido anterior.',silent=silent)
            return
        cancel = threading.Event()
        self.jobs[slot] = cancel
        self.hud.show_progress(status)
        epoch = self.epoch

        def worker():
            answer = ''
            published = False
            def publish(text):
                nonlocal published
                published = True
                self.phrase.emit(epoch,cancel,text,silent)
            try:
                if not cancel.is_set():
                    if stream:
                        phrases=VoicePhrases(publish)
                        answer=run(cancel,phrases.feed)
                        if not cancel.is_set():
                            phrases.flush()
                    else:
                        answer=run(cancel)
            except (RuntimeError,ValueError) as error:
                answer = str(error)
            except Exception:
                answer = 'Não consegui concluir o pedido.'
            if stream and not published and not cancel.is_set():
                publish(answer or 'Não recebi uma resposta.')
            self.finished.emit(epoch,slot,cancel,question if stream else '',answer,silent)

        threading.Thread(target=worker, daemon=True).start()
        if slot in {'action','vision'}:
            self.say(desktop_progress(slot,status,self.app.personality),silent=silent)

    def complete(self, epoch, slot, cancel, question, answer,silent):
        self.retiring.discard(cancel)
        if self.jobs.get(slot) is cancel:
            del self.jobs[slot]
        if not self.active or epoch != self.epoch or cancel.is_set():
            return
        if question and answer:
            self.history = [*self.history[-6:], dict(role='user', content=question),
                            dict(role='assistant', content=answer,personality=self.app.personality)]
        if silent or slot in {'action','vision'}:
            self.hud.show_result(answer or 'Não recebi uma resposta.')
        if slot != 'chat':
            self.say(answer or 'Não recebi uma resposta.',silent=silent)
        elif not self.app.speaking.is_set() and not self.spoken:
            self.voice_done('')
