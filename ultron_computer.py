import os
import ctypes
import hashlib
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import unicodedata
from ctypes import wintypes

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QVBoxLayout,
)

from ultron_deskdive import DeskDive
from ultron_ghost_vision import ScreenFeed, encode_frame
from ultron_studio import studio_install


class GhostDesktop:
    """Own the warm desktop connection and the Qt capture fallback."""

    def __init__(self, owner):
        self.deskdive = None
        self.feed = ScreenFeed(owner)

    @staticmethod
    def prewarm(deskdive):
        try:
            deskdive.start()
        except (OSError, RuntimeError, ValueError):
            pass

    def start_session(self):
        self.deskdive = DeskDive(native_hud=True)
        threading.Thread(target=self.prewarm,args=(self.deskdive,),daemon=True).start()

    def set_vision(self, enabled):
        (self.feed.start if enabled else self.feed.stop)()

    def prepare_observation(self):
        if not self.feed.timer.isActive():
            raise RuntimeError('Ative a visão para ler a tela.')
        try:
            frame = self.feed.latest()
        except RuntimeError:
            frame = None
        return self.deskdive, frame

    def observe(self, capture, cancel):
        deskdive, fallback_frame = capture
        try:
            if cancel.is_set():
                raise InterruptedError()
            if deskdive is None:
                raise RuntimeError('DeskDive indisponível.')
            mime, image = deskdive.observe(cancel)
            return mime, image, 'deskdive'
        except InterruptedError:
            raise
        except (OSError, RuntimeError, ValueError):
            if fallback_frame is None:
                raise RuntimeError('Nenhuma captura de tela disponível.')
            return 'image/jpeg', encode_frame(fallback_frame), 'qt'

    def shutdown(self):
        if deskdive := self.deskdive:
            self.deskdive = None
            threading.Thread(target=deskdive.close,daemon=True).start()

APP_NAMES = {
    'notepad':'Bloco de Notas', 'calculator':'Calculadora', 'explorer':'Explorador',
    'studio':'Roblox Studio', 'blockbench':'Blockbench', 'vscode':'Visual Studio Code',
}
APP_ALIASES = {
    'bloco de notas':'notepad','notepad':'notepad','calculadora':'calculator','calculator':'calculator',
    'explorador de arquivos':'explorer','explorador':'explorer','file explorer':'explorer',
    'visual studio code':'vscode','vs code':'vscode','blockbench':'blockbench',
}
CLOSE_NAMES = {**APP_NAMES,'minecraft':'Minecraft'}
CLOSE_ALIASES = {**APP_ALIASES,'roblox studio':'studio','minecraft':'minecraft',
                 'minecraft java':'minecraft','minecraft bedrock':'minecraft','mine craft':'minecraft',
                 'main craft':'minecraft','maincraft':'minecraft'}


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
    return APP_ALIASES.get(match[1].casefold())


def windows_list():
    import uiautomation as ui
    with ui.UIAutomationInitializerInThread():
        return [(w.NativeWindowHandle,w.Name) for w in ui.GetRootControl().GetChildren()
                if w.NativeWindowHandle and w.Name and w.ProcessId!=os.getpid()
                and w.ControlTypeName=='WindowControl'][:80]


def minecraft_window(title, executable):
    name=Path(executable).name.casefold()
    if name=='minecraft.windows.exe':
        return True
    return name in {'java.exe','javaw.exe'} and bool(re.search(r'\bminecraft\b',title,re.I))


def matches_app(key,title,executable,window_class):
    if key=='minecraft':
        return minecraft_window(title,executable)
    name=Path(executable).name.casefold()
    if key=='explorer':
        return name=='explorer.exe' and window_class in {'CabinetWClass','ExploreWClass'}
    if key=='calculator' and name=='applicationframehost.exe':
        return title.casefold() in {'calculator','calculadora'}
    return name in {
        'notepad':{'notepad.exe'},
        'calculator':{'calculatorapp.exe','calculator.exe','calc.exe'},
        'studio':{'robloxstudiobeta.exe'},
        'blockbench':{'blockbench.exe'},
        'vscode':{'code.exe'},
    }.get(key,set())


def window_words(value):
    value=''.join(c for c in unicodedata.normalize('NFD',value.casefold()) if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+',value))


def window_match_score(key,query,title,executable,window_class):
    name=Path(executable).name.casefold()
    if (window_class in {'Shell_TrayWnd','Shell_SecondaryTrayWnd','Progman','WorkerW'}
            or name in {'winlogon.exe','logonui.exe','dwm.exe','shellexperiencehost.exe','startmenuexperiencehost.exe'}):
        return 0
    if key=='foreground':
        return 4
    if key:
        return 4 if matches_app(key,title,executable,window_class) else 0
    if not query:
        return 0
    wanted=window_words(query.removesuffix('.exe'))
    aliases={'microsoft excel':'excel','microsoft word':'winword','microsoft powerpoint':'powerpnt',
             'google chrome':'chrome','mozilla firefox':'firefox','microsoft edge':'msedge','obs studio':'obs64'}
    if window_words(Path(executable).stem)==aliases.get(wanted,wanted):
        return 3
    if window_words(title)==wanted:
        return 2
    suffix=re.split(r'\s+[-–—|•]\s+',title)[-1]
    return 1 if suffix!=title and window_words(suffix)==wanted else 0


def request_admin_close(window,pid,title):
    helper=Path(__file__).resolve().with_name('ultron_admin_close.py')
    digest=hashlib.sha256(title.encode('utf-8')).hexdigest()
    args=subprocess.list2cmdline(['-I','-S',str(helper),str(window),str(pid),digest])
    run=ctypes.WinDLL('shell32',use_last_error=True).ShellExecuteW
    run.argtypes=[wintypes.HWND,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.LPCWSTR,ctypes.c_int]
    run.restype=wintypes.HINSTANCE
    system=str(Path(os.environ['SystemRoot'])/'System32')
    result=run(None,'runas',sys.executable,args,system,0)
    return bool(result and result>32)


def close_app(key=None,query='',allow_admin=False):
    """Request regular Windows close on a verified app window."""
    label='janela atual' if key=='foreground' else CLOSE_NAMES.get(key,query)
    subject='a janela atual' if key=='foreground' else f'a janela de {label}'
    user=ctypes.WinDLL('user32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype=wintypes.DWORD
    user.GetForegroundWindow.restype=wintypes.HWND
    foreground=user.GetForegroundWindow()
    user.IsWindowVisible.argtypes=[wintypes.HWND]
    user.IsWindowVisible.restype=wintypes.BOOL
    user.GetWindowTextW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    user.GetWindowTextW.restype=ctypes.c_int
    user.GetClassNameW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    user.GetClassNameW.restype=ctypes.c_int
    user.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    user.PostMessageW.restype=wintypes.BOOL
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype=wintypes.BOOL
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]

    def process_id(window):
        pid=wintypes.DWORD()
        user.GetWindowThreadProcessId(window,ctypes.byref(pid))
        return pid.value

    enum_callback=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    user.EnumWindows.argtypes=[enum_callback,wintypes.LPARAM]
    user.EnumWindows.restype=wintypes.BOOL
    candidates=[]

    @enum_callback
    def visit(window,_):
        title=ctypes.create_unicode_buffer(256)
        if not user.IsWindowVisible(window) or not user.GetWindowTextW(window,title,len(title)):
            return True
        pid=process_id(window)
        if pid==os.getpid() or (key=='foreground' and window!=foreground):
            return True
        process=kernel.OpenProcess(0x1000,False,pid)
        if not process:
            return True
        try:
            image=ctypes.create_unicode_buffer(32768)
            size=wintypes.DWORD(len(image))
            if kernel.QueryFullProcessImageNameW(process,0,image,ctypes.byref(size)):
                window_class=ctypes.create_unicode_buffer(128)
                user.GetClassNameW(window,window_class,len(window_class))
                score=window_match_score(key,query,title.value,image.value,window_class.value)
                if score:
                    candidates.append((score,window,pid,title.value))
        finally:
            kernel.CloseHandle(process)
        return True

    if not user.EnumWindows(visit,0):
        return 'O Windows não conseguiu listar as janelas.'
    if not candidates:
        return f'Não encontrei {subject}.'
    best=max(item[0] for item in candidates)
    candidates=[item for item in candidates if item[0]==best]
    selected=next((item for item in candidates if item[1]==foreground),None)
    if selected is None:
        if len(candidates)>1:
            return f'Encontrei mais de uma janela de {label}. Traga a janela desejada para frente e repita.'
        selected=candidates[0]
    _,window,pid,title=selected
    if key=='foreground' and user.GetForegroundWindow()!=window:
        return 'A janela em foco mudou. Repita o comando.'
    current_title=ctypes.create_unicode_buffer(256)
    user.GetWindowTextW(window,current_title,len(current_title))
    if current_title.value!=title or process_id(window)!=pid:
        return 'A janela mudou. Repita o comando.'
    ctypes.set_last_error(0)
    if not user.PostMessageW(window,0x0010,0,0):
        if ctypes.get_last_error()==5:
            if not allow_admin:
                return 'Essa janela exige permissão de administrador. Você pode habilitar a opção ao abrir o Modo Fantasma.'
            if not request_admin_close(window,pid,title):
                return 'O Windows não autorizou o fechamento como administrador.'
        else:
            return f'O Windows não aceitou o pedido de fechar {subject}.'
    deadline=time.monotonic()+4
    while time.monotonic()<deadline:
        if process_id(window)!=pid:
            return f'Fechei {subject}.'
        time.sleep(.15)
    return f'Pedi para fechar {subject}. Se houver uma confirmação, termine no aplicativo.'


def click_pointer():
    class MouseInput(ctypes.Structure):
        _fields_=[('dx',wintypes.LONG),('dy',wintypes.LONG),('data',wintypes.DWORD),
                  ('flags',wintypes.DWORD),('time',wintypes.DWORD),('extra',ctypes.c_size_t)]

    class Input(ctypes.Structure):
        _fields_=[('type',wintypes.DWORD),('mouse',MouseInput)]

    user=ctypes.WinDLL('user32',use_last_error=True)
    user.SendInput.argtypes=[wintypes.UINT,ctypes.POINTER(Input),ctypes.c_int]
    user.SendInput.restype=wintypes.UINT
    sequence=(Input*2)(Input(0,MouseInput(flags=2)),Input(0,MouseInput(flags=4)))
    inserted=user.SendInput(2,sequence,ctypes.sizeof(Input))
    if inserted==1:
        release=Input(0,MouseInput(flags=4))
        user.SendInput(1,ctypes.byref(release),ctypes.sizeof(Input))
    if inserted!=2:
        raise RuntimeError('O Windows não confirmou o clique naquela janela.')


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
