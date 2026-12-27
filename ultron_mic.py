"""Resolve the Windows input used by dictation and voice commands."""

import json
import math


def input_devices(sd):
    hosts = sd.query_hostapis()
    for index, device in enumerate(sd.query_devices()):
        if device['max_input_channels'] <= 0:
            continue
        host = hosts[device['hostapi']]['name']
        name = device['name']
        yield index, json.dumps([host, name]), f'{name} · {host}'


def input_config(sd, selection):
    index = None
    if selection:
        index = next((index for index, key, _ in input_devices(sd) if key == selection), None)
        if index is None:
            raise RuntimeError('O microfone selecionado está desconectado. Escolha outro em Modo Fantasma.')
    device = sd.query_devices(index, 'input')
    native = int(device['default_samplerate'])
    try:
        sd.check_input_settings(device=index, channels=1, dtype='float32', samplerate=16000)
        rate = 16000
    except sd.PortAudioError:
        rate = native
    return index, rate, device['name']


def to_whisper_rate(audio, rate):
    if rate == 16000:
        return audio
    from scipy.signal import resample_poly

    divisor = math.gcd(rate, 16000)
    return resample_poly(audio, 16000 // divisor, rate // divisor).astype('float32')
