"""Per-request speech controls. Keep the desktop status visible while muted."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SpeechIntent:
    command: str
    silent: bool = False
    mute: bool | None = None


def speech_intent(text):
    command=text.strip().rstrip('!.?').strip()
    normalized=command.casefold()
    if normalized in {'modo mudo','ative o modo mudo','silenciar resposta','fique em silêncio'}:
        return SpeechIntent('',mute=True)
    if normalized in {'desative o modo mudo','desligue o modo mudo','volte a falar','reative a voz'}:
        return SpeechIntent('',mute=False)
    prefix = re.match(r'^(?:n[ãa]o diga nada|sem dizer nada|sem falar|em sil[êe]ncio)'
                      r'(?:\s*[,;]\s*|\s+e\s+)(.+)$', command, re.I)
    if prefix:
        return SpeechIntent(prefix[1], silent=True)
    tail=r'(?:(?:\s+e\s+)|(?:[,;]\s*)|\s+)(?:n[ãa]o diga nada|sem dizer nada|sem falar|em sil[êe]ncio)$'
    ending=re.search(tail,command,re.I)
    if ending:
        return SpeechIntent(command[:ending.start()].rstrip(' ,;'),silent=True)
    return SpeechIntent(text)
