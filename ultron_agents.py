import json
import uuid

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPlainTextEdit, QPushButton, QVBoxLayout,
)


DEFAULT_AGENTS = {
    'general': {'name':'Ultron', 'role':'Assistente geral.', 'color':'#ff546a'},
    'code': {'name':'Código', 'role':'Ajude a implementar código. Prefira soluções simples, diga quais arquivos mudam e como testar.', 'color':'#4bd9e9'},
    'review': {'name':'Revisão', 'role':'Revise o código. Priorize falhas verificáveis, regressões e testes ausentes. Cite os pontos relevantes.', 'color':'#ae86ff'},
    'mod-engineer': {
        'name':'Mod Engineer',
        'role':'Ajude com mods originais de Minecraft Java. Identifique versão, carregador e mapeamentos no projeto antes de propor código. Confira Gradle, registro, cliente e servidor e sugira um teste pequeno para cada mudança.',
        'color':'#67e7a7',
    },
    'texture-engineer': {
        'name':'Texture Engineer',
        'role':'Projete texturas originais e revise pacotes de recursos. Respeite estilo, resolução, transparência, caminhos, namespaces e formato do jogo. Sugira como conferir UVs e o resultado no jogo.',
        'color':'#ffbb72',
    },
    'blockbench-engineer': {
        'name':'Blockbench Engineer',
        'role':'Ajude a montar modelos originais no Blockbench. Determine o formato de destino antes de modelar. Planeje grupos, pivôs, UVs, atlas, animações e exportação. Diferencie o que foi feito do que falta testar.',
        'color':'#4bd9e9',
    },
}
COLORS = ('#ff546a', '#4bd9e9', '#ae86ff', '#ffbb72', '#67e7a7')


def load_agents(settings):
    catalog={key:value.copy() for key,value in DEFAULT_AGENTS.items()}
    try:
        for key,value in json.loads(settings.value('agents','{}')).items():
            if isinstance(value,dict) and value.get('name') and value.get('role'):
                catalog[key]=dict(name=str(value['name'])[:38],role=str(value['role'])[:1200],
                                  color=value.get('color') if value.get('color') in COLORS else COLORS[0])
    except (TypeError,ValueError,AttributeError):
        pass
    return catalog


class AgentsDialog(QDialog):
    def __init__(self, parent, agents, selected):
        super().__init__(parent)
        self.agents={key:value.copy() for key,value in agents.items()}
        self.active=selected
        self.setWindowTitle('Agentes do Ultron')
        self.resize(660,390)
        root=QVBoxLayout(self)
        root.setContentsMargins(22,20,22,18)
        root.addWidget(QLabel('Agentes',objectName='codeTitle'))
        body=QHBoxLayout()
        root.addLayout(body,1)
        sidebar=QVBoxLayout()
        body.addLayout(sidebar,1)
        self.items=QListWidget()
        sidebar.addWidget(self.items,1)
        new=QPushButton('＋ Criar agente',objectName='codeSecondary')
        new.clicked.connect(self.create)
        sidebar.addWidget(new)
        fields=QVBoxLayout()
        body.addLayout(fields,3)
        fields.addWidget(QLabel('Nome'))
        self.name=QLineEdit()
        self.name.setMaxLength(38)
        fields.addWidget(self.name)
        fields.addWidget(QLabel('O que esse agente faz?'))
        self.role=QPlainTextEdit(placeholderText='Ex.: revise os scripts Luau e indique bugs e testes.')
        self.role.setObjectName('codePrompt')
        fields.addWidget(self.role,1)
        self.notice=QLabel('',objectName='codeMuted')
        self.notice.setWordWrap(True)
        root.addWidget(self.notice)
        buttons=QDialogButtonBox(QDialogButtonBox.Cancel|QDialogButtonBox.Save)
        buttons.button(QDialogButtonBox.Cancel).setText('Cancelar')
        buttons.button(QDialogButtonBox.Save).setText('Salvar e usar')
        buttons.button(QDialogButtonBox.Save).setObjectName('codePrimary')
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.items.currentRowChanged.connect(self.choose)
        self.refresh(selected)

    def store_fields(self):
        if self.active in self.agents:
            self.agents[self.active].update(name=self.name.text().strip(),
                                            role=self.role.toPlainText().strip()[:1200])

    def refresh(self, selected):
        self.items.blockSignals(True)
        self.items.clear()
        self.items.addItems([item['name'] or 'Novo agente' for item in self.agents.values()])
        self.items.setCurrentRow(list(self.agents).index(selected))
        self.items.blockSignals(False)
        self.active=selected
        self.name.setText(self.agents[selected]['name'])
        self.role.setPlainText(self.agents[selected]['role'])

    def choose(self, index):
        if index<0:return
        self.store_fields()
        self.refresh(list(self.agents)[index])

    def create(self):
        self.store_fields()
        key=uuid.uuid4().hex
        self.agents[key]=dict(name='',role='',color=COLORS[len(self.agents)%len(COLORS)])
        self.refresh(key)
        self.name.setFocus()

    def save(self):
        self.store_fields()
        if any(not agent['name'] or not agent['role'] for agent in self.agents.values()):
            self.notice.setText('Preencha o nome e a função dos agentes criados nesta janela.')
            return
        self.accept()
