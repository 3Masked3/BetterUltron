import asyncio
import io
import math
import os
import queue
import re
import threading
import unicodedata
from collections import deque
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from ultron_language import VOCABULARY, english_sentence, normalize_transcript, spanish_sentence
from ultron_mic import input_config, to_whisper_rate
from ultron_voice_profile import CRIMSON_EFFECT, JARVIS_EFFECT, crimson_audio, jarvis_audio
from ultron_personality import theme_color

CACHE = Path(os.environ.get('ULTRON_WHISPER_CACHE', str(Path.home() / '.cache/huggingface/hub/models--Systran--faster-whisper-base/snapshots')))
SMALL_CACHE = CACHE.parent.parent/'models--Systran--faster-whisper-small'/'snapshots'
EFFECTS = {
    CRIMSON_EFFECT: ('-50Hz', '-11%', 0),
    JARVIS_EFFECT: ('+5Hz', '+5%', 0),
    'Natural': ('+0Hz', '+0%', 0),
    'Ultron': ('-12Hz', '-6%', 1),
    'Grave': ('-24Hz', '-10%', 0.35),
    'Rádio': ('+0Hz', '+0%', 0),
    'Cinema': ('-10Hz', '-4%', .1),
    'Digital': ('+6Hz', '+1%', .5),
}


def speech_output_enabled(*, muted=False, silent=False):
    return not (muted or silent)


@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel
    roots=(CACHE,) if os.environ.get('ULTRON_WHISPER_CACHE') else (SMALL_CACHE,CACHE)
    for root in roots:
        for snapshot in sorted(root.glob('*'),key=lambda f:f.stat().st_mtime,reverse=True):
            if not all((snapshot/name).is_file() for name in ('config.json','model.bin','tokenizer.json')):
                continue
            try:
                return WhisperModel(str(snapshot),device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
            except (OSError,RuntimeError,ValueError):
                if root==CACHE:raise
    if os.environ.get('ULTRON_WHISPER_DOWNLOAD')=='1':
        return WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=4)
    raise RuntimeError('O modelo offline de reconhecimento de voz não foi encontrado.')


def speech_level(audio):
    peak=float(np.percentile(np.abs(audio),96))
    if .003 < peak < .22:
        return np.clip(audio*min(3.,.30/peak),-.96,.96).astype('float32')
    return audio


def transcribe_dictation(audio, rate, mode='mixed'):
    audio=to_whisper_rate(audio,rate)
    if audio.size<4000 or float(np.sqrt(np.mean(audio**2)))<.0015:
        return ''
    language={'mixed':'pt','auto':None,'en':'en','es':'es'}.get(mode,'pt')
    segments,_=speech_model().transcribe(speech_level(audio),language=language,beam_size=4,
                                         condition_on_previous_text=False,vad_filter=True,
                                         hotwords=VOCABULARY,
                                         vad_parameters={'min_silence_duration_ms':420,'speech_pad_ms':200})
    return normalize_transcript(' '.join(segment.text.strip() for segment in segments if segment.text.strip()).strip())


class Dictation:
    """Record one message on demand and transcribe it locally."""
    def __init__(self,events,language='mixed',selection=''):
        self.events=events
        self.language=language
        self.selection=selection
        self.stop=threading.Event()
        self.cancel=threading.Event()

    def start(self,prior_command=None,speaking=None):
        threading.Thread(target=self.record,args=(prior_command,speaking),daemon=True).start()

    def record(self,prior_command,speaking):
        import time
        try:
            import sounddevice as sd
            if prior_command and prior_command.is_alive():
                prior_command.join(timeout=4)
                if prior_command.is_alive():
                    raise RuntimeError('O comando de voz ainda está finalizando. Tente novamente.')
            if speaking:
                limit=time.monotonic()+6
                while speaking.is_set() and time.monotonic()<limit:
                    if self.stop.wait(.06):break
                if speaking.is_set() and not self.stop.is_set():
                    raise RuntimeError('O áudio anterior ainda está finalizando. Tente novamente.')
            if self.stop.is_set():
                self.events.put(('dictation_done',None,''))
                return
            device,rate,_=input_config(sd,self.selection)
            blocks=[]

            def on_audio(data,*_):
                if self.stop.is_set():return
                samples=data[:,0].copy()
                blocks.append(samples)
                level=min(1.,float(np.sqrt(np.mean(samples**2)))*13)
                self.events.put(('level',None,level))

            stream=sd.InputStream(device=device,channels=1,dtype='float32',samplerate=rate,
                                  blocksize=rate//10,callback=on_audio)
            with stream:
                self.events.put(('dictation_status',None,'Gravando… clique no microfone para terminar'))
                self.stop.wait(45)
            if self.cancel.is_set() or not blocks:
                self.events.put(('dictation_done',None,''))
                return
            self.events.put(('dictation_status',None,'Transcrevendo no PC…'))
            text=transcribe_dictation(np.concatenate(blocks),rate,self.language)
            self.events.put(('dictation_done',None,'' if self.cancel.is_set() else text))
        except Exception as error:
            self.events.put(('dictation_error',None,str(error)[:250]))


def is_new_chat(text):
    plain = ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                    if not unicodedata.combining(c))
    plain = re.sub(r'^\s*(?:ultron|o outro)\s*[,!:]\s*', '', plain)
    plain = re.sub(r'[^\w\s]', ' ', plain)
    return ' '.join(plain.split()) in {
        'abrir outro', 'abre outro', 'abrir outra', 'abre outra',
        'abrir outra conversa', 'nova conversa', 'ultron abrir outro',
        'ultron abre outro', 'ultron nova conversa',
    }


def is_open_studio(text):
    plain = ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                    if not unicodedata.combining(c))
    plain = ' '.join(re.sub(r'[^\w\s]', ' ', plain).split())
    return bool(re.fullmatch(r'(?:ultron )?(?:abre|abra|abrir|inicia|inicie) (?:o )?roblox studio(?: e (?:conecte|conecta)(?: ao mcp)?)?',plain))


def ghost_command(text):
    match=re.fullmatch(r'\s*(?:(?:ô|ó|o|ei|hey)[\s,]+)?(?:ultron|ultrão|jarvis|j\u00e1rvis)\b'
                       r'[\s,.:!–-]*(\S.*?)\s*',text,re.I)
    return match[1].strip() if match else ''


def synth_audio(text, effect, fast=False):
    import edge_tts
    import soundfile
    from scipy.signal import butter, sosfilt
    pitch, rate, metal = EFFECTS[effect]
    if fast:rate='+2%' if effect==CRIMSON_EFFECT else '+18%'
    voice='es-ES-AlvaroNeural' if spanish_sentence(text) else 'en-US-AndrewNeural' if english_sentence(text) else 'pt-BR-AntonioNeural'

    async def download():
        audio = bytearray()
        async for chunk in edge_tts.Communicate(
            text, voice, pitch=pitch, rate=rate
        ).stream():
            if chunk['type'] == 'audio':
                audio.extend(chunk['data'])
        return audio

    samples, sr = soundfile.read(io.BytesIO(asyncio.run(download())), dtype='float32')
    audio=np.mean(samples,axis=1) if samples.ndim>1 else samples
    if effect==CRIMSON_EFFECT:
        return crimson_audio(audio,sr),sr
    if effect==JARVIS_EFFECT:
        return jarvis_audio(audio,sr),sr
    if metal:
        delay=max(1,round(sr*.013))
        reflected=np.pad(audio,(delay,0))[:audio.size]
        wave=np.sin(np.arange(audio.size)*2*np.pi*47/sr)
        audio=(1-.17*metal)*audio+.22*metal*reflected+.12*metal*audio*wave
    if effect == 'Rádio':
        audio = sosfilt(butter(3, [450, 2850], btype='bandpass', fs=sr, output='sos'), audio)
        audio = np.tanh(audio * 4)
    elif effect=='Cinema':
        delay=round(sr*.065)
        audio=np.pad(audio,(0,delay))+.17*np.pad(audio,(delay,0))
    elif effect=='Digital':
        t=np.arange(audio.size)/sr
        audio=.78*audio+.18*audio*np.sin(2*np.pi*38*t)
    audio=np.clip(audio,-.97,.97)
    return audio.astype('float32'), sr


def output_audio(samples,rate,sd):
    try:
        sd.check_output_settings(channels=1,dtype='float32',samplerate=rate)
        return samples,rate
    except sd.PortAudioError:
        from scipy.signal import resample_poly

        native=int(sd.query_devices(kind='output')['default_samplerate'])
        divisor=math.gcd(native,rate)
        return resample_poly(samples,native//divisor,rate//divisor).astype('float32'),native


class Meter(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(195)
        self.level = 0.0
        self.target = 0.0
        self.phase = 0.0
        self.accent = '#ff546a'
        self.motion = True
        self.timer = QTimer(self, interval=32)
        self.timer.timeout.connect(self.advance)
        self.timer.start()

    def advance(self):
        if (self.level>.005 or self.target>.005) and self.isVisible():
            self.level += (self.target-self.level)*.35
            self.target *= .92
            self.phase += .28
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        center=QPointF(self.width()/2, self.height()/2-12)
        tint=QColor(self.accent)
        mood=max(0,min(1,self.level)) if self.motion else 0
        shade=QColor(self.accent)
        shade.setAlpha(55+int(mood*100))
        gradient=QRadialGradient(center, min(self.width(),self.height())*.58)
        gradient.setColorAt(0,shade)
        reflected=QColor(self.accent).darker(180)
        reflected.setAlpha(45+int(mood*94))
        gradient.setColorAt(.29,reflected)
        gradient.setColorAt(.58,QColor(theme_color('#20151f')))
        gradient.setColorAt(1,QColor(theme_color('#171117')))
        p.setBrush(gradient)
        p.drawRoundedRect(self.rect().adjusted(1,1,-1,-1),17,17)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme_color('#543446')),1))
        p.drawRoundedRect(self.rect().adjusted(1,1,-1,-1),17,17)
        for i in range(4):
            radius=25+i*13+(math.sin(self.phase+i)*5+7)*mood
            color=QColor.fromHsv((tint.hsvHue()+i*4)%360,175,248,60+int(mood*135)-i*12)
            halo=QColor(color)
            halo.setAlpha(16+int(mood*25))
            p.setPen(QPen(halo,8))
            p.drawEllipse(center,radius,radius)
            p.setPen(QPen(color,1.25+i*.12))
            p.drawEllipse(center,radius,radius)
        beam=QLinearGradient(center.x()-70,0,center.x()+70,0)
        beam.setColorAt(0,tint.darker(160))
        beam.setColorAt(.48,tint.lighter(160))
        beam.setColorAt(1,tint.lighter(122))
        p.setPen(QPen(beam,2.6,Qt.SolidLine,Qt.RoundCap))
        for i in range(21):
            x=center.x()+(i-10)*6
            envelope=max(0,1-abs(i-10)/11)
            height=2+envelope*(5+mood*(18+60*abs(math.sin(i*.65+self.phase))))
            p.drawLine(QPointF(x,center.y()-height/2),QPointF(x,center.y()+height/2))


def response_sound():
    import sounddevice as sd
    sr=24000
    audio=np.zeros(int(sr*.24),dtype='float32')
    for start,hz in ((0,523.25),(.075,783.99)):
        index=int(start*sr)
        t=np.arange(min(int(.16*sr),len(audio)-index))/sr
        envelope=np.minimum(t/.009,1)*np.exp(-t*32)*np.minimum((.16-t)/.035,1)
        audio[index:index+len(t)]+=.075*np.sin(2*np.pi*hz*t)*envelope
    with sd.OutputStream(samplerate=sr,channels=1,dtype='float32') as stream:
        stream.write(audio.reshape(-1,1))


class VoiceCommands:
    def __init__(self, events, speaking):
        self.events = events
        self.speaking = speaking
        self.stop = None
        self.thread = None
        self.ghost = threading.Event()
        self.device_name = ''

    def toggle(self, on, selection=''):
        if on:
            if self.thread and self.thread.is_alive():
                return False
            self.stop = threading.Event()
            self.device_name = ''
            self.thread = threading.Thread(target=self.listen, args=(self.stop,selection), daemon=True)
            self.thread.start()
        elif self.stop:
            self.stop.set()
        return True

    def listen(self, stop, selection):
        try:
            import sounddevice as sd
            device,rate,device_name=input_config(sd,selection)
            model = speech_model()
            if stop.is_set():
                return
            blocks = queue.Queue(maxsize=60)

            def on_audio(data, *_):
                if self.speaking.is_set() and not self.ghost.is_set():
                    return
                try:
                    blocks.put_nowait(data[:, 0].copy())
                except queue.Full:
                    pass

            recording = []
            lead = deque(maxlen=4)
            quiet = 0
            began_during_playback = False
            rms_floor = .004
            with sd.InputStream(device=device, samplerate=rate, channels=1, dtype='float32', blocksize=rate//20, callback=on_audio):
                self.device_name = device_name
                self.events.put(('mic', None, device_name))
                while not stop.is_set():
                    try:
                        audio = blocks.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if self.speaking.is_set() and not self.ghost.is_set():
                        recording.clear()
                        lead.clear()
                        continue
                    rms = float(np.sqrt(np.mean(audio ** 2)))
                    ghost = self.ghost.is_set()
                    active = rms > max(.004 if ghost else .009, 3 * rms_floor)
                    if active and not recording and ghost:
                        began_during_playback = self.speaking.is_set()
                        recording.extend(lead)
                        lead.clear()
                    if active or recording:
                        recording.append(audio)
                        quiet = 0 if active else quiet + 1
                    else:
                        if ghost:lead.append(audio)
                        rms_floor = .98 * rms_floor + .02 * rms
                        quiet = 0
                    end_silence = (8 if len(recording)<90 else 10) if ghost else 10
                    if recording and (quiet >= end_silence or len(recording) >= (400 if ghost else 90)):
                        segment = np.concatenate(recording)
                        recording.clear()
                        if segment.size < rate*.55 or stop.is_set():
                            continue
                        samples=speech_level(to_whisper_rate(segment,rate))
                        lines, _ = model.transcribe(samples, language='pt', beam_size=2 if ghost else 1,
                                                    condition_on_previous_text=False,
                                                    hotwords=VOCABULARY+', Google, 2048, teste o microfone' if ghost else None)
                        text = normalize_transcript(' '.join(line.text for line in lines if line.no_speech_prob < .65))
                        if not stop.is_set() and self.ghost.is_set():
                            command=ghost_command(text)
                            if command:
                                action=re.sub(r'[^\w\s]', '', command.casefold()).strip()
                                if action in {'pare','para','silêncio','silencio','cale a boca','parar','pare de falar','pare a fala'}:
                                    self.events.put(('ghost_stop',None,None))
                                else:
                                    during_playback=began_during_playback or self.speaking.is_set()
                                    self.events.put(('ghost_command',during_playback,command))
                        elif not stop.is_set() and not self.speaking.is_set():
                            if is_new_chat(text):
                                self.events.put(('new_voice', None, None))
                            elif is_open_studio(text):
                                self.events.put(('studio_voice', None, None))
        except Exception as error:
            if not stop.is_set():
                detail=str(error) if isinstance(error,RuntimeError) else 'Confira a entrada selecionada nas opções do Modo Fantasma.'
                self.events.put(('mic_error', None, 'Microfone indisponível. '+detail))
        finally:
            self.device_name = ''
