"""Normalize game and tool names in typed text and mixed-language dictation."""

import re

ALIASES = {
    'Blox Fruits': r'blox\s*fruits?|blocks?\s*fruits?|blogs?\s*fruits?|bloques?\s*fruits?',
    'Death Step': r'dea?th?\s*step|dea[fd]\s*step|deff?\s*step|d[eé][fs][i]?\s*st[eé]p|d[eé]th\s*step',
    'Dark Step': r'dark\s*step|darc\s*step|d[aá]rk\s*st[eé]p',
    'Blockbench': r'block\s*bench|bloc\s*bench|block\s*b[eé]nch',
    'Roblox Studio': r'roblox\s*studio|roblox\s*est[uú]dio',
}
VOCABULARY = (', '.join(ALIASES) + ', Ultron, Jarvis, Masked, Dom Pedro I, Dom Pedro II, '
              'Godhuman, Electric Claw, Minecraft, Luau, Fabric, NeoForge')
LANGUAGE_OPTIONS = {
    'Português + termos em inglês':'mixed',
    'Detectar idioma':'auto',
    'English':'en',
    'Español':'es',
}
DEATH_STEP_SOURCE = {
    'url':'https://bloxfruitswiki.org/wiki/death-step/',
    'host':'Blox Fruits Wiki',
    'title':'Death Step',
    'date':'',
}


def normalize_terms(text):
    protected = re.split(r'(\x60{3}[\s\S]*?\x60{3}|\x60[^\x60]*\x60|https?://\S+|[A-Za-z]:[\\/]\S+)',text)
    for index in range(0,len(protected),2):
        part = protected[index]
        for correct, pattern in ALIASES.items():
            part=re.sub(r'(?<![\w-])(?:'+pattern+r')(?![\w-]|\.[a-z0-9])',lambda _:correct,part,flags=re.IGNORECASE)
        protected[index]=part
    result=''.join(protected)
    return re.sub(r'^\s*(?:ultram|ultronh)(?=\s*[,!:]|\s+(?:abra|abre|explique|me diga))',
                  'Ultron',result,flags=re.IGNORECASE)


def normalize_transcript(text):
    text=normalize_terms(text)
    names=(
        (r'\bdom\s+pedro\s+(?:ii|2|segund[oa]|dois)(?![\w-])','Dom Pedro II'),
        (r'\bdom\s+pedro\s+(?:i|1|primeir[oa]|um)(?![\w-])','Dom Pedro I'),
    )
    for pattern,name in names:
        text=re.sub(pattern,name,text,flags=re.IGNORECASE)
    return text


def english_sentence(text):
    words=re.findall(r"[a-z]+(?:'[a-z]+)?",text.casefold())
    if len(words)<4 or re.search(r'[ãõçáéíóúâêôà]',text.casefold()):
        return False
    english={'i','you','your','this','that','what','where','when','how','does','is','are','the',
             'and','with','for','in','to','from','can','could','should','would','hello','please',
             'tell','explain','open','want','my','it','we','which','let','me','use','learn',
             'of','was','were','will','there','these','those','because','not'}
    portuguese={'eu','que','qual','como','onde','quando','por','para','meu','minha','voce','isso',
                'esse','essa','ele','ela','com','uma','tem','quero','funciona','no','na','fala','diga','porque'}
    eng=sum(word in english for word in words)
    pt=sum(word in portuguese for word in words)
    return eng>=3 and eng>=pt*2+2


def spanish_sentence(text):
    words=set(re.findall(r'\w+',text.casefold()))
    anchors={'puedes','quiero','necesito','también','cuéntame','archivo','ordenador','gracias','dime','cómo','cuál','cuáles'}
    return bool(re.search(r'[¿¡ñ]',text.casefold()) or len(words & anchors)>=2)


def death_step_definition(question):
    if not re.search(r'\bDeath Step\b',question,re.I):
        return None
    if re.search(r'\b(?:como (?:peg|consegu|desbloque|obte)|how (?:do|can|to)|dano|combo|build|compar|versus|habilidades)\w*',question,re.I):
        return None
    if not re.search(r'\b(?:o que (?:é|e|significa)|what (?:is|does)|explique o que)\b',question,re.I):
        return None
    if english_sentence(question) or re.search(r'\bwhat is\b',question,re.I):
        return 'In Blox Fruits, Death Step is a fighting style based on fast kicks. It is the upgraded version of Dark Step. [1]'
    return 'No Blox Fruits, Death Step é um estilo de luta baseado em chutes rápidos. É a evolução do Dark Step. [1]'
