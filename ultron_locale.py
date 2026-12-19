from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QMenu, QPlainTextEdit, QTabWidget

LANGUAGES={'pt':'Português (Brasil)','en':'English','es':'Español'}
LABELS={
    'Arquivo':('File','Archivo'),'Editar':('Edit','Editar'),'Exibir':('View','Ver'),'Ajuda':('Help','Ayuda'),
    'Código':('Code','Código'),'Chat':('Chat','Chat'),'Nova conversa':('New chat','Nuevo chat'),
    'Buscar conversas':('Search chats','Buscar chats'),'Agentes':('Agents','Agentes'),
    'CONVERSAS':('CHATS','CHATS'),'Nova tarefa':('New task','Nueva tarea'),
    'TAREFAS DE CÓDIGO':('CODE TASKS','TAREAS DE CÓDIGO'),'Computador':('Computer','Computadora'),
    'Projeto':('Project','Proyecto'),'Área de código':('Code workspace','Área de código'),
    'Abrir pasta':('Open folder','Abrir carpeta'),'Criar projeto':('Create project','Crear proyecto'),
    'Explorador':('Explorer','Explorador'),'Arquivos alterados':('Changed files','Archivos modificados'),
    'Todos os arquivos':('All files','Todos los archivos'),'Editor':('Editor','Editor'),
    'Alterações':('Changes','Cambios'),'Revisão':('Review','Revisión'),
    'Propor alterações':('Propose changes','Proponer cambios'),
    'Revisar com agente':('Review with agent','Revisar con un agente'),
    'Aplicar alterações':('Apply changes','Aplicar cambios'),'Salvar':('Save','Guardar'),
    'Escolha uma pasta para começar':('Choose a folder to start','Elige una carpeta para empezar'),
    'Comece com um projeto':('Start with a project','Empieza con un proyecto'),
    'Tarefa de código':('Coding task','Tarea de código'),'Voz':('Voice','Voz'),
    'Precisão':('Precision','Precisión'),'Ouvir':('Listen','Escuchar'),
    'Página':('Web page','Página'),'Texturas':('Textures','Texturas'),
    'Configurar APIs':('Configure APIs','Configurar API'),'Idioma':('Language','Idioma'),
    'Voz do Ultron':('Ultron voice','Voz de Ultron'),'Efeito da voz':('Voice effect','Efecto de voz'),
    'Leitura automática':('Read replies aloud','Leer respuestas en voz alta'),
    'Som de resposta':('Response sound','Sonido de respuesta'),
    'Idioma do ditado':('Dictation language','Idioma del dictado'),
    'O que vamos criar?':('What shall we build?','¿Qué vamos a crear?'),
    'O que quer mudar no projeto?':('What should change in the project?','¿Qué quieres cambiar en el proyecto?'),
    'Filtrar arquivos…':('Filter files…','Filtrar archivos…'),
    'Nome do projeto':('Project name','Nombre del proyecto'),
}


def translated(value, language):
    key=value.strip()
    if key not in LABELS or language=='pt':return value
    return value[:len(value)-len(value.lstrip())]+LABELS[key][0 if language=='en' else 1]


def apply_language(root, language):
    for item in root.findChildren(QLabel):
        translate_property(item,'text','setText',language)
    for cls,read,write in ((QAbstractButton,'text','setText'),(QLineEdit,'placeholderText','setPlaceholderText'),
                          (QPlainTextEdit,'placeholderText','setPlaceholderText'),(QMenu,'title','setTitle'),
                          (QAction,'text','setText')):
        for item in root.findChildren(cls):
            translate_property(item,read,write,language)
    for tabs in root.findChildren(QTabWidget):
        for index in range(tabs.count()):
            widget=tabs.widget(index)
            source=widget.property('ultron_tab_label') or tabs.tabText(index)
            widget.setProperty('ultron_tab_label',source)
            tabs.setTabText(index,translated(source,language))


def translate_property(widget, accessor, setter, language):
    current=getattr(widget,accessor)()
    key='ultron_locale_'+accessor
    original=widget.property(key)
    if original is None:
        if current.strip() not in LABELS:return
        original=current
        widget.setProperty(key,original)
    getattr(widget,setter)(translated(original,language))
