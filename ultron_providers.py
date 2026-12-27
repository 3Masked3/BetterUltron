import base64
import ctypes
import json
import os
import uuid
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QLabel, QLineEdit, QPushButton

ENDPOINTS = {
    'NVIDIA':'https://integrate.api.nvidia.com/v1',
    'OpenAI':'https://api.openai.com/v1',
    'OpenRouter':'https://openrouter.ai/api/v1',
    'Groq':'https://api.groq.com/openai/v1',
    'Gemini':'https://generativelanguage.googleapis.com/v1beta/openai',
    'Mistral':'https://api.mistral.ai/v1',
    'DeepSeek':'https://api.deepseek.com/v1',
    'Compatível personalizado':'',
}


def detect_provider(key):
    for prefix,name in (
        ('nvapi-','NVIDIA'),('sk-or-','OpenRouter'),('sk-proj-','OpenAI'),
        ('sk-svcacct-','OpenAI'),('gsk_','Groq'),('AIza','Gemini'),
    ):
        if key.startswith(prefix):return name
    return None


class Blob(ctypes.Structure):
    _fields_=[('length',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, decrypt=False):
    """Windows DPAPI, scoped to the current Windows user."""
    keep=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    source=Blob(len(data),keep)
    target=Blob()
    function=ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not function(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):
        raise OSError('O Windows não conseguiu acessar a chave protegida.')
    try:return ctypes.string_at(target.data,target.length)
    finally:
        free=ctypes.windll.kernel32.LocalFree
        free.argtypes=[ctypes.c_void_p]
        free.restype=ctypes.c_void_p
        free(target.data)


def profiles(settings=None):
    if settings is None:settings=QSettings('BetterUltron','Local')
    try:
        value=json.loads(settings.value('providerProfiles','{}'))
        return value if isinstance(value,dict) else {}
    except (ValueError,TypeError):return {}


def endpoint_for(profile_id):
    settings=QSettings('BetterUltron','Local')
    item=profiles(settings).get(profile_id)
    if not item:raise RuntimeError('Configure este provedor em APIs.')
    sealed=settings.value('providerKey/'+profile_id,'')
    if not sealed:raise RuntimeError('Ainda falta salvar a chave deste provedor.')
    return item['url'],item['model'],protect(base64.b64decode(sealed),True).decode('utf-8')


def nvidia_key(settings=None):
    """Resolve NVIDIA credentials for both chat and desktop vision."""
    if key := os.environ.get('NVIDIA_API_KEY', '').strip():
        return key
    if settings is None:
        settings = QSettings('Ultron', 'Local')
    entries = profiles(settings)
    selected = settings.value('nvidiaModel', '')
    candidates = sorted(entries, key=lambda name: name != selected)
    for profile_id in candidates:
        item = entries[profile_id]
        if not isinstance(item, dict) or str(item.get('url', '')).rstrip('/') != ENDPOINTS['NVIDIA']:
            continue
        sealed = settings.value('providerKey/' + profile_id, '')
        if sealed:
            try:
                key = protect(base64.b64decode(sealed, validate=True), True).decode('utf-8').strip()
            except (OSError, ValueError):
                continue
            if key:
                return key

    legacy_path = Path.home() / '.betterultron' / 'cloud-keys.env'
    try:
        lines = legacy_path.read_text(encoding='utf-8-sig').splitlines()
    except (OSError, ValueError):
        return ''
    for line in lines:
        name, _, value = line.partition('=')
        if name.strip() == 'NVIDIA_API_KEY':
            return value.strip()
    return ''


class ProvidersDialog(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings=settings
        self.selected=''
        self.setWindowTitle('Ultron · APIs')
        self.setMinimumWidth(465)
        layout=QFormLayout(self)
        layout.setContentsMargins(23,22,23,20)
        self.key=QLineEdit(echoMode=QLineEdit.Password,placeholderText='Cole a chave aqui')
        self.key.textChanged.connect(self.detect)
        layout.addRow('Chave de API',self.key)
        self.provider=QComboBox()
        self.provider.addItems(ENDPOINTS)
        self.provider.setCurrentText('Compatível personalizado')
        self.provider.currentTextChanged.connect(self.update_url)
        layout.addRow('Provedor',self.provider)
        self.url=QLineEdit(placeholderText='https://provedor.exemplo/v1')
        layout.addRow('URL base',self.url)
        self.model=QLineEdit(placeholderText='ID do modelo fornecido pela API')
        layout.addRow('Modelo',self.model)
        self.status=QLabel('Prefixos conhecidos são detectados. Para outros, escolha o provedor.')
        self.status.setWordWrap(True)
        layout.addRow(self.status)
        save=QPushButton('Salvar e selecionar',objectName='codePrimary')
        save.clicked.connect(self.save)
        layout.addRow(save)

    def detect(self, value):
        name=detect_provider(value.strip())
        if name:self.provider.setCurrentText(name)

    def update_url(self,name):
        self.url.setText(ENDPOINTS[name])
        self.url.setReadOnly(bool(ENDPOINTS[name]))

    def save(self):
        key=self.key.text().strip()
        model=self.model.text().strip()
        url=self.url.text().strip().rstrip('/')
        try:
            parsed=urlsplit(url)
            if (parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password
                    or parsed.query or parsed.fragment):
                raise ValueError('Use a URL HTTPS base da API, sem chave ou parâmetros.')
            if not key or not model or any(char.isspace() for char in key+model):
                raise ValueError('Preencha a chave e o ID do modelo.')
            entries=profiles(self.settings)
            self.selected=next((key for key,item in entries.items()
                                if item['url']==url and item['model']==model),'api:'+uuid.uuid4().hex)
            self.settings.setValue('providerKey/'+self.selected,base64.b64encode(protect(key.encode())).decode())
            entries[self.selected]=dict(url=url,model=model,label=self.provider.currentText()+' · '+model)
            self.settings.setValue('providerProfiles',json.dumps(entries,ensure_ascii=False))
            self.key.clear()
            self.accept()
        except (OSError,ValueError) as error:
            self.status.setText(str(error))
