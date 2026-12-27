"""Split incremental answer text into short, speakable phrases."""

import re


class VoicePhrases:
    def __init__(self, emit, limit=320):
        self.emit = emit
        self.remaining = limit
        self.pending = ''

    def feed(self, text):
        if self.remaining <= 0:
            return
        self.pending += text
        while self.pending and self.remaining > 0:
            boundary = re.search(r'[.!?](?=\s)|\n\n', self.pending)
            if boundary and boundary.end() <= self.remaining:
                self.flush(boundary.end())
            elif len(self.pending) >= min(150,self.remaining):
                end = self.pending.rfind(' ', 0, min(150,self.remaining)+1)
                if end <= 0:
                    return
                self.flush(end)
            else:
                return

    def flush(self, end=None):
        if end is None:
            end = min(len(self.pending),self.remaining)
            if end < len(self.pending):
                end = self.pending.rfind(' ',0,end+1)
        if end <= 0:
            return
        phrase = self.pending[:end].strip()
        self.pending = self.pending[end:].lstrip()
        self.remaining -= len(phrase)
        if phrase:
            self.emit(phrase)
