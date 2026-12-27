"""Map spoken browser requests to explicit web destinations."""

import re
from urllib.parse import quote_plus, urlsplit

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

SITES = {
    'google': ('Google','https://www.google.com/'),
    '2048': ('2048','https://classic.play2048.co/'),
    '2048 ezer': ('2048','https://classic.play2048.co/'),
    'dois mil e quarenta e oito': ('2048','https://classic.play2048.co/'),
}


def browser_targets(text):
    text = re.sub(r'^(?:ultron|jarvis)\b[, :]+','',text,flags=re.I)
    searches = re.fullmatch(r'(?:pesquise|procure|busque) no google(?: por)?\s+(.+)',text,re.I)
    if searches:
        url = 'https://www.google.com/search?q=' + quote_plus(searches[1])
        return [('pesquisa no Google',QUrl(url))]
    parts = re.split(r'\s+e\s+(?=(?:abra|abre|abrir|acesse|entre)\b)',text,flags=re.I)
    targets = []
    for part in parts:
        opening = re.fullmatch(r'(?:abra|abre|abrir|acesse|entre em)\s+(?:(?:o|a)\s+)?(?:site\s+)?(.+)',part.strip(),re.I)
        if not opening:
            return None
        destination = opening[1].strip().rstrip('.,!?')
        alias = destination.casefold().removeprefix('jogo ')
        if alias in SITES:
            label,address = SITES[alias]
        else:
            address = destination
            if any(c.isspace() for c in address) or '\\' in address:
                return None
            try:
                parsed = urlsplit(address)
            except ValueError:
                return None
            if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password:
                return None
            label = parsed.hostname
        targets.append((label,QUrl(address)))
    return targets or None


def open_web_targets(targets):
    opened,failed=[],[]
    for label,url in targets:
        (opened if QDesktopServices.openUrl(url) else failed).append(label)
    status='Abri '+ ' e '.join(opened)+' no navegador.' if opened else ''
    if failed:
        status+=' Não consegui abrir '+' e '.join(failed)+'.'
    return status.strip()
