import asyncio
import io
import math
import os
import queue
import re
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget
from ultron_language import VOCABULARY, english_sentence, normalize_terms, spanish_sentence

CACHE=Path(os.environ.get('ULTRON_WHISPER_CACHE',str(Path.home()/'.cache/huggingface/hub/models--Systran--faster-whisper-base/snapshots')))
EFFECTS = {
    'Natural': ('+0Hz', '+0%', 0),
    'Ultron': ('-12Hz', '-6%', 1),
    'Grave': ('-24Hz', '-10%', 0.35),
    'Rádio': ('+0Hz', '+0%', 0),
    'Cinema': ('-10Hz', '-4%', .1),
    'Digital': ('+6Hz', '+1%', .5),
}


@lru_cache(maxsize=1)
def speech_model():
    from faster_whisper import WhisperModel
    snapshot = next((p for p in CACHE.glob('*') if (p/'model.bin').is_file()),None)
    if snapshot is None:
        if os.environ.get('ULTRON_WHISPER_DOWNLOAD')=='1':
            return WhisperModel('base',device='cpu',compute_type='int8',cpu_threads=2)
        raise RuntimeError('O modelo offline de reconhecimento de voz não foi encontrado.')
    return WhisperModel(str(snapshot),device='cpu',compute_type='int8',cpu_threads=2,local_files_only=True)


def transcribe_dictation(audio, rate, mode='mixed'):
    from scipy.signal import resample_poly
    if rate!=16000:
        divisor=math.gcd(rate,16000)
        audio=resample_poly(audio,16000//divisor,rate//divisor).astype('float32')
    if audio.size<4000 or float(np.sqrt(np.mean(audio**2)))<.0015:
        return ''
    language={'mixed':'pt','auto':None,'en':'en','es':'es'}.get(mode,'pt')
    segments,_=speech_model().transcribe(audio,language=language,beam_size=3,
                                         condition_on_previous_text=False,vad_filter=True,
                                         hotwords=VOCABULARY,
                                         vad_parameters={'min_silence_duration_ms':420})
    return normalize_terms(' '.join(segment.text.strip() for segment in segments if segment.text.strip()).strip())


class Dictation:
    """Record one message on demand and transcribe it locally."""
    def __init__(self,events,language='mixed'):
        self.events=events
        self.language=language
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
            device=sd.query_devices(kind='input')
            rate=16000
            try:sd.check_input_settings(channels=1,dtype='float32',samplerate=rate)
            except sd.PortAudioError:
                rate=int(device['default_samplerate'])
            blocks=[]

            def on_audio(data,*_):
                if self.stop.is_set():return
                samples=data[:,0].copy()
                blocks.append(samples)
                level=min(1.,float(np.sqrt(np.mean(samples**2)))*13)
                self.events.put(('level',None,level))

            stream=sd.InputStream(channels=1,dtype='float32',samplerate=rate,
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


def synth_audio(text, effect):
    import edge_tts
    import soundfile
    from scipy.signal import butter, sosfilt
    pitch, rate, metal = EFFECTS[effect]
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
        red=QColor('#a52b49')
        red.setAlpha(35+int(mood*82))
        gradient.setColorAt(.29,red)
        gradient.setColorAt(.58,QColor('#18131f'))
        gradient.setColorAt(1,QColor('#111116'))
        p.setBrush(gradient)
        p.drawRoundedRect(self.rect().adjusted(1,1,-1,-1),17,17)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor('#302934'),1))
        p.drawRoundedRect(self.rect().adjusted(1,1,-1,-1),17,17)
        for i in range(4):
            radius=25+i*13+(math.sin(self.phase+i)*5+7)*mood
            color=QColor.fromHsv((tint.hsvHue()+i*23+int(self.phase*8*mood))%360,175,248,60+int(mood*135)-i*12)
            p.setPen(QPen(color,1.25+i*.12))
            p.drawEllipse(center,radius,radius)
        beam=QLinearGradient(center.x()-70,0,center.x()+70,0)
        beam.setColorAt(0,QColor('#fa776c'))
        beam.setColorAt(.48,tint.lighter(160))
        beam.setColorAt(1,QColor('#9097ff'))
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

    def toggle(self, on):
        if on:
            if self.thread and self.thread.is_alive():
                return False
            self.stop = threading.Event()
            self.thread = threading.Thread(target=self.listen, args=(self.stop,), daemon=True)
            self.thread.start()
        elif self.stop:
            self.stop.set()
        return True

    def listen(self, stop):
        try:
            import sounddevice as sd
            model = speech_model()
            if stop.is_set():
                return
            blocks = queue.Queue(maxsize=30)

            def on_audio(data, *_):
                if self.speaking.is_set():
                    return
                try:
                    blocks.put_nowait(data[:, 0].copy())
                except queue.Full:
                    pass

            recording = []
            quiet = 0
            rms_floor = .004
            with sd.InputStream(samplerate=16000, channels=1, dtype='float32', blocksize=1600, callback=on_audio):
                self.events.put(('mic', None, 'Microfone ativo · escuta local'))
                while not stop.is_set():
                    try:
                        audio = blocks.get(timeout=.2)
                    except queue.Empty:
                        continue
                    if self.speaking.is_set():
                        recording.clear()
                        continue
                    rms = float(np.sqrt(np.mean(audio ** 2)))
                    active = rms > max(.009, 3 * rms_floor)
                    if active or recording:
                        recording.append(audio)
                        quiet = 0 if active else quiet + 1
                    else:
                        rms_floor = .96 * rms_floor + .04 * rms
                        quiet = 0
                    if recording and (quiet >= 5 or len(recording) >= 45):
                        segment = np.concatenate(recording)
                        recording.clear()
                        if segment.size < 8800 or stop.is_set():
                            continue
                        lines, _ = model.transcribe(segment, language='pt', beam_size=1, condition_on_previous_text=False)
                        text = ' '.join(line.text for line in lines if line.no_speech_prob < .65)
                        if not stop.is_set() and not self.speaking.is_set():
                            if is_new_chat(text):
                                self.events.put(('new_voice', None, None))
                            elif is_open_studio(text):
                                self.events.put(('studio_voice', None, None))
                        while not blocks.empty():
                            blocks.get_nowait()
        except Exception:
            self.events.put(('mic_error', None, 'Microfone indisponível. Confira o dispositivo padrão do Windows.'))
