import re
import unicodedata
import ast
import http.client
import ipaddress
import operator
import socket
import ssl
from urllib.parse import urljoin, urlsplit
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit,
    QPushButton, QSpinBox, QTextBrowser, QVBoxLayout,
)

PLAYBOOK = Path(__file__).with_name('Ultron Skills.md')
SKILL_TRIGGERS = {
    'Lógica': r'\b(?:calcule|calcular|compare|comparar|logica|raciocinio|por que|prove|deduza|quanto|passo a passo)\b',
    'Pesquisa': r'\b(?:pesquis\w*|fontes?|documentacao|verific\w*|noticias?|atualizad\w*|evidencias?)\b',
    'Programação': r'\b(?:programa\w*|codigo|scripts?|python|javascript|html|software|debug|erro)\b',
    'Revisão': r'\b(?:revise|revisao|audite|bug|regressao|testes?)\b',
    'Texturas': r'\b(?:texturas?|pixel art|uvs?|atlas|seamless|png|paleta)\b',
    'Minecraft e mods': r'\b(?:minecraft|fabric|neoforge|mods?|datapack|resource pack)\b',
    'Blockbench': r'\b(?:blockbench|bbmodel|pivo|modelo 3d)\b',
    'Roblox Studio': r'\b(?:roblox studio|luau|server script|mcp)\b',
    'Uso do computador': r'\b(?:computador|janela|explorador|calculadora)\b',
    'Criação': r'\b(?:crie|criar|gere|gerar|construa|implemente|produza)\b',
}


def read_skills():
    text=PLAYBOOK.read_text(encoding='utf-8')
    sections={}
    for block in re.split(r'(?m)^## ',text)[1:]:
        name,_,body=block.partition('\n')
        sections[name.strip()]=body.strip()
    return sections


def active_skills(question, has_sources=False):
    normalized=''.join(c for c in unicodedata.normalize('NFD',question.casefold()) if not unicodedata.combining(c))
    selected=[name for name,pattern in SKILL_TRIGGERS.items() if re.search(pattern,normalized)]
    if has_sources and 'Pesquisa' not in selected:selected.insert(0,'Pesquisa')
    if not selected and len(normalized.split())>10:selected.append('Lógica')
    return ['Fatos e ações',*selected[:4]]


def skill_prompt(question, preferences='', has_sources=False, profile=None, greeting=''):
    sections=read_skills()
    names=active_skills(question,has_sources)
    rules='\n\n'.join(f'{name}\n{sections[name]}' for name in names)
    if preferences:
        rules+='\n\nPreferências locais do usuário (tom, formato e prioridades):\n'+preferences[:2200]
    rules+='\nAplique estas skills sem alterar o formato solicitado. Registre o uso de ferramentas apenas a partir dos resultados fornecidos pela interface.'
    if profile is not None:
        from ultron_personality import identity_rules

        label='Identidade · '+profile.name
        rules+='\n\n'+label+'\n'+profile.style+' '+identity_rules(profile)
        if greeting:
            rules+=f' Neste primeiro contato, use “{greeting}” quando couber. Preserve formatos como código e JSON.'
        elif profile.name=='Jarvis':
            rules+=' Em conversa já iniciada, use “senhor” com naturalidade e cumprimente quando o usuário cumprimentar.'
        names=[label,*names]
    return rules,names


def desktop_progress(slot, status, personality):
    if personality == 'jarvis':
        return 'Vou conferir a tela, senhor.' if slot == 'vision' else status + ', senhor.'
    return 'Analisando a tela.' if slot == 'vision' else status + '.'


def desktop_vision_prompt(profile, source):
    from ultron_personality import identity_rules

    rules = read_skills()['Uso do computador']
    capture = 'DeskDive' if source == 'deskdive' else 'captura local do Qt'
    return (f'{profile.style} {identity_rules(profile)}\n{rules}\n'
            f'A interface forneceu somente uma imagem via {capture}. '
            'Responda em português brasileiro em até duas frases sobre o que está visível. '
            'Se a imagem for insuficiente, indique o que não pôde verificar.')


def calculate(question):
    """Evaluate a short arithmetic expression without executing Python."""
    match=re.fullmatch(r'\s*(?:quanto é|quanto e|calcule|calcular)\s+([0-9.,+*/%()×÷− \t-]{1,70})\s*[?=]?\s*',
                       question,flags=re.IGNORECASE)
    if not match:return None
    expression=match[1].replace(',','.').translate(str.maketrans({'×':'*','÷':'/','−':'-'})).strip()
    binary={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
            ast.Div:operator.truediv,ast.Mod:operator.mod,ast.FloorDiv:operator.floordiv}
    def number(node):
        if isinstance(node,ast.Constant) and type(node.value) in (int,float):
            value=node.value
        elif isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            value=number(node.operand) * (-1 if isinstance(node.op,ast.USub) else 1)
        elif isinstance(node,ast.BinOp) and type(node.op) in binary:
            value=binary[type(node.op)](number(node.left),number(node.right))
        else:
            raise ValueError('operador não suportado')
        if abs(value)>10**14:raise ValueError('resultado muito grande')
        return value
    try:
        value=number(ast.parse(expression,mode='eval').body)
    except ZeroDivisionError:
        return 'Não dá para dividir por zero.'
    except (ValueError,SyntaxError,OverflowError):
        return None
    formatted = f'{value:.12g}'.replace('.',',') if isinstance(value,float) and not value.is_integer() else str(int(value))
    return f'O resultado é {formatted}.'


def read_public_article(url):
    """Fetch a small public HTTPS page with no browser profile or credentials."""
    from lxml import html

    for _ in range(3):
        parts=urlsplit(url)
        if parts.scheme!='https' or not parts.hostname or parts.username or parts.password or parts.port not in (None,443):
            raise ValueError('Página fora do acesso HTTPS público.')
        addresses=socket.getaddrinfo(parts.hostname,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise ValueError('O endereço não é público.')
        endpoint=next((item for item in addresses if item[0]==socket.AF_INET),addresses[0])[4][0]
        connection=http.client.HTTPSConnection(parts.hostname,443,timeout=6,context=ssl.create_default_context())
        # Pin the address already checked above. TLS still validates the original hostname.
        connection._create_connection=lambda _address,timeout,source:socket.create_connection((endpoint,443),timeout,source)
        try:
            request_path=(parts.path or '/')+('?' + parts.query if parts.query else '')
            connection.request('GET',request_path,headers={'User-Agent':'Mozilla/5.0 Ultron Local','Accept':'text/html'})
            response=connection.getresponse()
            if response.status in (301,302,303,307,308) and response.getheader('Location'):
                url=urljoin(url,response.getheader('Location'))
                continue
            if response.status!=200 or 'html' not in response.getheader('Content-Type','').lower():
                raise ValueError('A página não retornou conteúdo HTML.')
            document=html.fromstring(response.read(260_000))
        finally:
            connection.close()
        for node in document.xpath('//script|//style|//nav|//header|//footer|//aside|//noscript'):
            node.drop_tree()
        sections=document.xpath('//article|//main|//*[@role="main"]')
        return ' '.join((sections[0] if sections else document).text_content().split())
    raise ValueError('Limite de redirecionamentos atingido.')


class SkillsDialog(QDialog):
    def __init__(self,parent,settings):
        super().__init__(parent)
        self.settings=settings
        self.setWindowTitle('Ultron · Skills')
        self.resize(780,640)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,16)
        layout.addWidget(QLabel('Skills do Ultron',objectName='codeTitle'))
        docs=QTextBrowser()
        docs.setMarkdown(PLAYBOOK.read_text(encoding='utf-8'))
        layout.addWidget(docs,1)
        layout.addWidget(QLabel('Instruções locais para o Ultron',objectName='codeSection'))
        self.preferences=QPlainTextEdit(placeholderText='Ex.: para meus projetos, cite sempre a versão e proponha um teste pequeno.')
        self.preferences.setObjectName('codePrompt')
        self.preferences.setFixedHeight(85)
        self.preferences.setPlainText(settings.value('skillPreferences',''))
        layout.addWidget(self.preferences)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        actions.addStretch()
        save=QPushButton('Salvar instruções',objectName='codePrimary')
        save.clicked.connect(self.save)
        actions.addWidget(save)

    def save(self):
        self.settings.setValue('skillPreferences',self.preferences.toPlainText().strip()[:2200])
        self.accept()


MATERIALS = {
    'Pedra':((101,106,117), (29,32,35)),
    'Madeira':((149,99,57), (48,37,29)),
    'Cristal':((80,160,177), (46,63,67)),
    'Terra':((117,83,65), (48,32,23)),
}


def create_texture(material, size, seed):
    import numpy as np
    from PIL import Image

    light,variation=MATERIALS[material]
    rng=np.random.default_rng(seed)
    y,x=np.mgrid[:size,:size]*2*np.pi/size
    detail=rng.random((size,size))-.5
    smooth=detail.copy()
    for _ in range(max(1,size//16)):
        smooth=(smooth+np.roll(smooth,1,0)+np.roll(smooth,-1,0)+
                np.roll(smooth,1,1)+np.roll(smooth,-1,1))/5
    if material=='Madeira':
        pattern=.47*np.sin(y*5+.9*np.sin(x*2)+smooth*9)+.18*np.sin(y*11)
    elif material=='Cristal':
        planes=np.sin(3*x+3*y)+.55*np.sin(5*x-4*y+1.1)
        pattern=np.round(planes*2)/4+.18*np.sin(11*x+7*y)
    else:
        base=np.sin(3*x+2*y)*np.cos(2*x-3*y)+.35*np.sin(6*x+5*y)
        pattern=np.round(base*3)/4
    values=pattern+smooth*1.1+detail*.36
    rgb=np.array(light)+values[:,:,None]*np.array(variation)
    return Image.fromarray(np.clip(rgb,0,255).astype('uint8'))


class TextureDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Ultron · Criar textura')
        self.resize(475,550)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(21,19,21,17)
        layout.addWidget(QLabel('Criar textura de bloco',objectName='codeTitle'))
        controls=QHBoxLayout()
        layout.addLayout(controls)
        self.material=QComboBox()
        self.material.addItems(MATERIALS)
        self.material.setAccessibleName('Material')
        controls.addWidget(self.material,2)
        self.size=QComboBox()
        for n in (16,32,64,128):self.size.addItem(f'{n} × {n}',n)
        self.size.setCurrentIndex(1)
        self.size.setAccessibleName('Resolução')
        controls.addWidget(self.size,1)
        self.seed=QSpinBox()
        self.seed.setRange(0,9999999)
        self.seed.setValue(42)
        self.seed.setAccessibleName('Semente')
        self.seed.setToolTip('Mude a semente para variar o padrão')
        controls.addWidget(self.seed,1)
        self.preview=QLabel(alignment=Qt.AlignCenter)
        layout.addWidget(self.preview,1)
        self.info=QLabel('Prévia em repetição 2 × 2',objectName='codeMuted')
        layout.addWidget(self.info)
        button=QPushButton('Salvar PNG…',objectName='codePrimary')
        button.clicked.connect(self.save)
        layout.addWidget(button)
        self.material.currentIndexChanged.connect(self.generate)
        self.size.currentIndexChanged.connect(self.generate)
        self.seed.valueChanged.connect(self.generate)
        self.generate()

    def generate(self):
        from PIL import Image

        n=self.size.currentData()
        self.image=create_texture(self.material.currentText(),n,self.seed.value())
        tile=Image.new('RGB',(n*2,n*2))
        for x,y in ((0,0),(n,0),(0,n),(n,n)):
            tile.paste(self.image,(x,y))
        preview=tile.resize((320,320),Image.Resampling.NEAREST)
        qimage=QImage(preview.tobytes(),320,320,960,QImage.Format_RGB888)
        self.preview.setPixmap(QPixmap.fromImage(qimage))

    def save(self):
        path,_=QFileDialog.getSaveFileName(self,'Salvar textura',self.material.currentText().casefold()+'.png','PNG (*.png)')
        if not path:return
        try:
            target=Path(path)
            if target.suffix.casefold()!='.png':target=target.with_suffix('.png')
            self.image.save(target,format='PNG')
            self.info.setText('PNG salvo em '+str(target))
        except OSError as error:
            self.info.setText(str(error))
