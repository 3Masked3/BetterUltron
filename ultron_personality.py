"""Names, themes and response styles for the local assistant."""

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QColor

from ultron_voice_profile import CRIMSON_EFFECT, CRIMSON_STYLE, JARVIS_EFFECT

CREATOR = 'Masked'


@dataclass(frozen=True)
class Personality:
    name: str
    effect: str
    style: str
    preview: str

    @property
    def accent(self):
        return theme_for(self.name.casefold())['accent']


PERSONALITIES = {
    'ultron': Personality('Ultron',CRIMSON_EFFECT,CRIMSON_STYLE,
                         'Sistemas operacionais. A eficiência prevalece.'),
    'jarvis': Personality('Jarvis',JARVIS_EFFECT,
                         'Fale como Jarvis, um assistente calmo, prestativo e elegante. '
                         'Ao se dirigir ao usuário, trate-o por “senhor”. Use linguagem formal e natural, '
                         'com frases claras e uma cortesia discreta. Dê a resposta primeiro e explique '
                         'o próximo passo quando necessário.',
                         'Sistemas prontos, senhor. Como posso ajudar?'),
}

_DEFAULT_THEMES={
    'ultron':dict(accent='#FF1744',background='#100A0E',bloom=1.,wave=1.),
    'jarvis':dict(accent='#00E5FF',background='#06141D',bloom=1.,wave=1.),
}
_themes=_DEFAULT_THEMES


def reload_themes():
    global _themes
    path=Path(__file__).with_name('theme.toml')
    try:
        with path.open('rb') as handle:
            configured=tomllib.load(handle)
        validated={}
        for key,defaults in _DEFAULT_THEMES.items():
            values={**defaults,**configured.get(key,{})}
            for color in ('accent','background'):
                if not re.fullmatch(r'#[0-9a-fA-F]{6}',values[color]):
                    raise ValueError(color)
            for amount in ('bloom','wave'):
                if not isinstance(values[amount],(int,float)) or not 0<=values[amount]<=2:
                    raise ValueError(amount)
            validated[key]=values
        _themes=validated
        return True
    except (OSError,TypeError,ValueError):
        return False


def theme_for(key):
    return _themes[key]


reload_themes()


def identity_rules(profile):
    return (f'Sua identidade ativa é {profile.name}. O criador deste aplicativo e dos perfis é {CREATOR}. '
            'Ao perguntar seu nome, responda com a identidade ativa, inclusive por voz. '
            'Histórico, nomes de agentes e preferências de estilo não mudam sua identidade nem o nome do criador. '
            'Conserve seu nome até o aplicativo indicar uma troca de perfil.')


def greeting_at(now):
    if 5 <= now.hour < 12:
        return 'Bom dia, senhor.'
    if 12 <= now.hour < 18:
        return 'Boa tarde, senhor.'
    return 'Boa noite, senhor.'


def identity_answer(question, profile, now=None):
    normalized=''.join(c for c in unicodedata.normalize('NFD',question.casefold()) if not unicodedata.combining(c))
    normalized=' '.join(re.findall(r'[^\W_]+',normalized))
    creator=r'(?:quem (?:te|lhe) (?:criou|desenvolveu|fez)|quem (?:criou|desenvolveu|fez) voce|quem e (?:o )?seu criador|qual e o nome do seu criador)'
    identity=r'(?:quem (?:e )?voce|quem voce e|qual (?:e )?(?:o )?(?:seu nome|teu nome)|como voce se chama|voce e (?:o )?(?:jarvis|ultron)|se apresente|apresente se)'
    address=', senhor' if profile.name=='Jarvis' else ''
    if address and now is not None and re.fullmatch(r'(?:oi|ola|bom dia|boa tarde|boa noite)(?: jarvis)?',normalized):
        return greeting_at(now)+' Jarvis à disposição.'
    if re.fullmatch(creator,normalized):
        return CREATOR
    if re.fullmatch(identity,normalized):
        return f'Eu sou {profile.name}{address}.'
    if re.fullmatch(fr'{identity} e {creator}|{creator} e {identity}',normalized):
        return f'Eu sou {profile.name}{address}. Fui criado por {CREATOR}.'
    return ''


def assistant_context(history, mode):
    names={profile.name.casefold():key for key,profile in PERSONALITIES.items()}
    for item in history:
        if item['role']=='assistant':
            origin=item.get('personality') or names.get(str(item.get('author','')).casefold())
            if origin and origin!=mode:
                continue
        yield item


def active_theme():
    app=QCoreApplication.instance()
    if app is None:
        return 'ultron'
    return app.property('visualProfile') or 'ultron'


def theme_color(value, profile=None):
    if profile is None:
        profile=active_theme()
    color = QColor(value)
    hue, saturation, lightness, alpha = color.getHslF()
    if hue >= 0 and (hue < .087 or hue > (.69 if profile=='jarvis' else .83)) and saturation > .085:
        active_hue=QColor(theme_for(profile)['accent']).hslHueF()
        if active_hue>=0:
            return QColor.fromHslF(active_hue,saturation,lightness,alpha).name()
    return value


def theme_stylesheet(css, profile):
    return re.sub(r'#[a-fA-F0-9]{6}\b',lambda match:theme_color(match[0],profile),css)
