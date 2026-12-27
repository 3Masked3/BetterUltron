"""The original carmine voice and speaking style used by Ultron."""

import math

import numpy as np
from scipy.signal import butter, sosfilt

CRIMSON_EFFECT = 'Ultron Carmesim'
JARVIS_EFFECT = 'Jarvis Ciano'
CRIMSON_STYLE = (
    'Fale como Ultron, um robô ficcional de voz fria e tom sombrio. '
    'Use humor seco e uma presença de vilão teatral quando combinar com o assunto. '
    'Mantenha as respostas claras e precisas. Evite ameaças pessoais e não invente ações ou resultados.'
)


def crimson_audio(samples, rate):
    if samples.size == 0:
        return samples
    low_end = min(6800, rate*.44)
    clear = sosfilt(butter(2, [72,low_end], btype='bandpass', fs=rate, output='sos'), samples)
    bass = sosfilt(butter(2, 290, fs=rate, output='sos'), clear)
    delay = max(1, round(rate*.023))
    echo = np.pad(clear, (delay,0))[:clear.size]
    phase = np.arange(clear.size) * (2*math.pi*51/rate)
    attack = clear - np.pad(clear,(1,0))[:clear.size]
    mixed = .81*clear + .48*bass + .23*echo + .16*clear*np.sin(phase) + .15*attack
    rms = float(np.sqrt(np.mean(mixed*mixed)))
    if rms < .002:
        return mixed.astype('float32')
    level = min(1.6,.12/rms)
    return (.9*np.tanh(mixed*level*1.45)).astype('float32')


def jarvis_audio(samples, rate):
    if samples.size == 0:
        return samples
    clear = sosfilt(butter(2, [90,min(7600,rate*.44)], btype='bandpass', fs=rate, output='sos'), samples)
    presence = sosfilt(butter(2, [1350,min(4500,rate*.44)], btype='bandpass', fs=rate, output='sos'), clear)
    delay = max(1,round(rate*.011))
    reflection = np.pad(presence,(delay,0))[:presence.size]
    return (.9*np.tanh(clear*1.08+.22*presence+.065*reflection)).astype('float32')
