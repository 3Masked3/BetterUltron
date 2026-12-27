"""Match explicit voice commands to the Windows actions exposed by the app."""

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from PySide6.QtCore import QPoint, QUrl
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from ultron_computer import CLOSE_ALIASES, app_command
from ultron_ghost_browser import browser_targets


@dataclass(frozen=True)
class Command:
    kind: str
    value: object = None


UNITS = ('zero', 'um', 'dois', 'tres', 'quatro', 'cinco', 'seis', 'sete', 'oito', 'nove',
         'dez', 'onze', 'doze', 'treze', 'quatorze', 'quinze', 'dezesseis', 'dezessete', 'dezoito', 'dezenove')
TENS = ('vinte', 'trinta', 'quarenta', 'cinquenta', 'sessenta', 'setenta', 'oitenta', 'noventa')
NUMBERS = {name: value for value, name in enumerate(UNITS)}
NUMBERS.update({
    name + (' e ' + UNITS[unit] if unit else ''): tens + unit
    for name, tens in zip(TENS, range(20, 100, 10)) for unit in range(10)
})
NUMBERS['cem'] = 100


def parse_command(question):
    text = ''.join(c for c in unicodedata.normalize('NFD', question.casefold()) if not unicodedata.combining(c))
    plain = text.strip(' .!?')
    switch = re.fullmatch(r'(?:vire|seja|se torne|transforme-se em|ative|mude para|troque para|modo) (?:o )?(ultron|jarvis)',plain)
    if switch:
        return Command('personality',switch[1])
    if plain in {'autorizo cliques','autorizo o clique','permito cliques','tem permissao para clicar'}:
        return Command('allow_clicks')
    if plain in {'eu autorizo','autorizo','eu permito','voce tem permissao','voce tem minha permissao','tem permissao'}:
        return Command('approve_pending')
    if plain in {'revogue cliques','desative cliques','pare de clicar'}:
        return Command('deny_clicks')
    if plain in {'clique aqui','clique','clique no cursor','clique onde esta o cursor'}:
        return Command('click')
    targets = browser_targets(question.strip().strip('!?'))
    if targets:
        return Command('browser',targets)
    if plain in {'sair do modo fantasma', 'voltar', 'abra o ultron', 'abrir ultron', 'abra o jarvis',
                 'abrir jarvis', 'mostrar janela'}:
        return Command('exit')
    if plain in {'pare', 'pare a tarefa', 'cancele a tarefa', 'interrompa a tarefa'}:
        return Command('interrupt')
    if plain in {'pause a visao', 'desligue a visao', 'pare de capturar a tela'}:
        return Command('pause_vision')
    if plain in {'ligue a visao', 'ative a visao', 'retome a visao'}:
        return Command('enable_vision')
    if plain in {'abrir controles do computador', 'abra os controles do computador'}:
        return Command('controls')
    if plain in {'teste o microfone','testar microfone','teste de microfone','voce me ouve','esta me ouvindo'}:
        return Command('test_mic')
    close = re.fullmatch(r'(?:por favor[ ,]+)?(?:feche|fecha|fechar|encerre|encerra|encerrar|saia d[oe]|close)'
                         r'\s+(?:(?:o|a|the)\s+)?(.+?)(?:\s+agora)?(?:[ ,]+por favor)?',plain)
    if close:
        requested = close[1].strip()
        if requested in {'janela','aplicativo','esta janela','essa janela','janela atual','aplicativo atual','programa atual'}:
            return Command('close',('foreground','janela atual'))
        if requested in {'ultron','ultron local','betterultron','jarvis'}:
            return Command('quit')
        return Command('close',(CLOSE_ALIASES.get(requested),requested))
    if re.match(r'^(?:mova|mover|posicione|leve) (?:o )?(?:mouse|cursor)\b', plain):
        tail = re.sub(r'^.*?\b(?:mouse|cursor)\s*(?:para\s+)?', '', plain)
        match = re.fullmatch(r'(\d{1,3})\s*%?(?:\s*,\s*|\s+e\s+|\s+)(\d{1,3})\s*%?', tail)
        if match:
            point = tuple(map(int, match.groups()))
        else:
            parts = re.fullmatch(r'(.+?)\s*(?:%| por cento)\s*(?:,\s*|e\s+)?(.+?)\s*(?:%| por cento)', tail)
            point = tuple(int(value) if value.isdecimal() else NUMBERS.get(value, -1)
                          for value in parts.groups()) if parts else ()
        if not point or any(not 0 <= value <= 100 for value in point):
            raise ValueError('Diga “mova o cursor para cinquenta por cento e quarenta por cento”, usando números de zero a cem.')
        return Command('move', point)
    if plain in {'abra o e-mail', 'abra o email', 'abrir e-mail', 'abrir email'}:
        return Command('mail', QUrl('mailto:'))
    draft = re.fullmatch(r'(?:escreva|escrever|redija|prepare|rascunhe) (?:um )?(?:e-mail|email) para (.+?)'
                         r'(?:(?:,? com assunto |, assunto )(.+?))?[, ]+(?:e )?(?:dizendo|mensagem|com a mensagem)[: ]+(.+)',
                         question.strip(), re.I)
    if draft:
        address = re.sub(r'\s+ponto\s+', '.', re.sub(r'\s+arroba\s+', '@', draft[1].strip(), flags=re.I), flags=re.I)
        if not re.fullmatch(r'[a-z0-9._+\-]+@[a-z0-9\-]+(?:\.[a-z0-9\-]+)+', address, re.I):
            raise ValueError('Informe o endereço completo e diga “dizendo” antes do texto do rascunho.')
        fields={'body':draft[3]}
        if draft[2]:
            fields['subject']=draft[2].strip()
        url = QUrl.fromEncoded(('mailto:' + quote(address, safe='@.+') + '?' + urlencode(fields,quote_via=quote)).encode('ascii'))
        return Command('draft', url)
    if re.match(r'^(?:escreva|escrever|redija|prepare|rascunhe) (?:um )?(?:e-mail|email)\b',plain):
        raise ValueError('Diga o endereço completo e use “dizendo” antes da mensagem.')
    if re.match(r'^(?:responda|responder|envie|enviar|mande)\b', plain):
        raise ValueError('Posso abrir um rascunho com o endereço completo e o texto. Revise e envie no seu aplicativo.')
    key = 'studio' if re.fullmatch(r'(?:abra|abre|abrir|inicie) (?:o )?roblox studio', plain) else app_command(question)
    if key:
        return Command('launch', key)
    if re.match(r'^(?:abra|abre|abrir|open|inicie)\b',plain):
        raise ValueError('Ainda não tenho uma ação de abertura para esse aplicativo.')
    if re.search(r'\b(?:na tela|minha tela|nesta tela|descreva a tela|leia a tela|vendo agora)\b', plain):
        return Command('vision')
    return Command('chat')


def move_pointer(horizontal, vertical):
    screen = QApplication.primaryScreen()
    if screen is None:
        raise RuntimeError('Nenhuma tela disponível.')
    area = screen.geometry()
    point = QPoint(area.left() + round((area.width() - 1) * horizontal / 100),
                   area.top() + round((area.height() - 1) * vertical / 100))
    QCursor.setPos(point)
    return QCursor.pos()
