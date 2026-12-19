import os
from pathlib import Path
import queue
import re
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from ultron_studio import studio_install

APP_NAMES = {
    'notepad':'Bloco de Notas', 'calculator':'Calculadora', 'explorer':'Explorador',
    'studio':'Roblox Studio', 'blockbench':'Blockbench', 'vscode':'Visual Studio Code',
}


def launch_app(key):
    if key=='studio':
        os.startfile(str(studio_install()))
        return
    if key in {'notepad','calculator','explorer'}:
        binary={'notepad':'notepad.exe','calculator':'calc.exe','explorer':'explorer.exe'}[key]
        os.startfile(str(Path(os.environ['SystemRoot'])/'System32'/binary))
        return
    local=Path.home()/'AppData/Local/Programs'
    candidates={
        'blockbench':(local/'Blockbench/Blockbench.exe',Path('C:/Program Files/Blockbench/Blockbench.exe')),
        'vscode':(local/'Microsoft VS Code/Code.exe',Path('C:/Program Files/Microsoft VS Code/Code.exe')),
    }
    path=next((p for p in candidates[key] if p.is_file()),None)
    if not path:
        raise RuntimeError(APP_NAMES[key]+' não foi encontrado nas pastas de instalação conhecidas.')
    os.startfile(str(path))


def app_command(text):
    match=re.fullmatch(r'(?:ultron[ ,]+)?(?:abra|abre|abrir|open|inicie)\s+(?:(?:o|a|the)\s+)?(.+?)[.!?]?',text.strip(),re.I)
    if not match:return None
    name=match[1].casefold()
    aliases={'bloco de notas':'notepad','notepad':'notepad','calculadora':'calculator','calculator':'calculator',
             'explorador de arquivos':'explorer','explorador':'explorer','file explorer':'explorer',
             'visual studio code':'vscode','vs code':'vscode','blockbench':'blockbench'}
    return aliases.get(name)


def windows_list():
    import uiautomation as ui
    with ui.UIAutomationInitializerInThread():
        return [(w.NativeWindowHandle,w.Name) for w in ui.GetRootControl().GetChildren()
                if w.NativeWindowHandle and w.Name and w.ProcessId!=os.getpid()
                and w.ControlTypeName=='WindowControl'][:80]


def ui_controls(handle, selected=None):
    import uiautomation as ui
    with ui.UIAutomationInitializerInThread():
        window=ui.ControlFromHandle(handle)
        if not window or not window.Exists(1):raise RuntimeError('A janela foi fechada.')
        if selected=='focus':
            window.SetFocus()
            return []
        found=[]
        visited=0
        queue_items=[(window,0)]
        while queue_items and len(found)<50 and visited<180:
            control,depth=queue_items.pop(0)
            visited+=1
            if depth<5:
                queue_items.extend((child,depth+1) for child in control.GetChildren()[:45])
            if control.ControlTypeName not in ('ButtonControl','MenuItemControl','HyperlinkControl') or not control.Name:
                continue
            pattern=control.GetInvokePattern()
            if pattern:
                signature=(control.ControlTypeName,control.Name,control.AutomationId)
                found.append(signature)
                if selected and len(found)-1==selected[0]:
                    if signature!=selected[1]:
                        raise RuntimeError('Os controles da janela mudaram. Leia a janela novamente.')
                    pattern.Invoke()
                    return []
        if selected:raise RuntimeError('O botão selecionado não está mais disponível.')
        return found


class ComputerUse(QDialog):
    """Explicit selection of a Windows window, a visible control, or an app."""
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Ultron · Usar computador')
        self.resize(630,540)
        self.events=queue.Queue()
        self.busy=False
        layout=QVBoxLayout(self)
        layout.setContentsMargins(21,21,21,18)
        layout.addWidget(QLabel('Usar computador',objectName='codeTitle'))
        description=QLabel('Abra um aplicativo, traga uma janela para frente ou acione um botão que ela expõe ao Windows.')
        description.setWordWrap(True)
        layout.addWidget(description)
        apps=QHBoxLayout()
        layout.addLayout(apps)
        self.app_picker=QComboBox()
        for key,name in APP_NAMES.items():self.app_picker.addItem(name,key)
        apps.addWidget(self.app_picker,1)
        self.button(apps,'Abrir aplicativo',self.open_app)
        self.button(apps,'Abrir pasta…',self.open_folder)
        windows=QHBoxLayout()
        layout.addLayout(windows)
        self.window_picker=QComboBox()
        self.window_picker.currentIndexChanged.connect(lambda _:self.controls.clear())
        self.window_picker.setMinimumContentsLength(22)
        self.window_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        windows.addWidget(self.window_picker,1)
        self.button(windows,'Atualizar janelas',self.refresh)
        self.button(windows,'Trazer à frente',self.focus_window)
        self.controls=QListWidget()
        layout.addWidget(self.controls,1)
        options=QHBoxLayout()
        layout.addLayout(options)
        self.button(options,'Ler botões da janela',self.read_window)
        self.button(options,'Acionar selecionado',self.invoke)
        self.status=QLabel('A leitura da janela é feita no PC.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        layout.addWidget(self.status)
        self.timer=QTimer(self,interval=100)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.refresh()

    @staticmethod
    def button(layout,text,fn):
        button=QPushButton(text,objectName='codeSecondary')
        button.clicked.connect(fn)
        layout.addWidget(button)

    def task(self,fn,done=lambda _:None):
        if self.busy:return
        self.busy=True
        self.status.setText('Consultando o Windows…')
        def worker():
            try:self.events.put((done,fn(),None))
            except Exception as error:self.events.put((None,None,str(error)))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:done,value,error=self.events.get_nowait()
        except queue.Empty:return
        self.busy=False
        self.status.setText(error or 'Pronto')
        if done:done(value)

    def refresh(self):
        def done(windows):
            self.controls.clear()
            self.window_picker.clear()
            for handle,name in windows:self.window_picker.addItem(name[:130],handle)
            self.status.setText(f'{len(windows)} janelas')
        self.task(windows_list,done)

    def open_app(self):
        key=self.app_picker.currentData()
        self.task(lambda:launch_app(key),lambda _:self.status.setText(APP_NAMES[key]+' aberto.'))

    def open_folder(self):
        folder=QFileDialog.getExistingDirectory(self,'Abrir pasta no Explorador')
        if folder:self.task(lambda:os.startfile(folder),lambda _:self.status.setText('Pasta aberta.'))

    def focus_window(self):
        handle=self.window_picker.currentData()
        if handle:self.task(lambda:ui_controls(handle,'focus'))

    def read_window(self):
        handle=self.window_picker.currentData()
        if not handle:return
        def done(controls):
            self.controls.clear()
            if handle!=self.window_picker.currentData():return
            for index,signature in enumerate(controls):
                item=QListWidgetItem(signature[1])
                item.setData(Qt.UserRole,(index,signature))
                self.controls.addItem(item)
            self.status.setText(f'{len(controls)} controles acessíveis')
        self.task(lambda:ui_controls(handle),done)

    def invoke(self):
        item=self.controls.currentItem()
        handle=self.window_picker.currentData()
        if item and handle:
            index,signature=item.data(Qt.UserRole)
            self.task(lambda:ui_controls(handle,(index,tuple(signature))),
                      lambda _:self.status.setText('Controle acionado.'))
