"""Persistent, local stdio connection to DeskDive's observation tools."""

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path


class DeskDive:
    def __init__(self, executable=None, native_hud=False):
        self.executable=executable or Path(__file__).with_name('DeskDive')/'deskdive.exe'
        self.native_hud=native_hud
        self.closed=False
        self.process=None
        self.lock=threading.RLock()
        self.responses=queue.Queue()
        self.sequence=0
        self.tools=set()

    def start(self):
        with self.lock:
            if self.closed:
                raise InterruptedError()
            if self.process is not None and self.process.poll() is None and self.tools:
                return
            if self.process is not None:
                self._close_process()
            if not self.executable.is_file():
                raise RuntimeError('O executável do DeskDive não está disponível.')
            self.responses=queue.Queue()
            config=Path(__file__).with_name('deskdive-ghost.toml')
            flags=[] if self.native_hud else ['--headless']
            self.process=subprocess.Popen(
                [str(self.executable),'mcp','--config',str(config),*flags],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                text=True,encoding='utf-8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                env={key:value for key,value in os.environ.items() if key.upper()!='NVIDIA_API_KEY'},
            )
            process,responses=self.process,self.responses

            def receive():
                try:
                    for line in process.stdout:
                        try:
                            value=json.loads(line)
                        except ValueError:
                            continue
                        if isinstance(value,dict) and 'id' in value:
                            responses.put(value)
                except (OSError,ValueError):
                    pass
                finally:
                    responses.put(None)

            threading.Thread(target=receive,daemon=True).start()
            try:
                self.request('initialize',{'protocolVersion':'2024-11-05','capabilities':{},
                    'clientInfo':{'name':'BetterUltron','version':'1.0'}},timeout=8)
                self.write({'method':'notifications/initialized'})
                self.tools={item['name'] for item in self.request('tools/list').get('tools',[])}
                if 'desktop_observe' not in self.tools:
                    raise RuntimeError('O DeskDive não ofereceu a ferramenta de captura.')
            except (RuntimeError,OSError,ValueError,KeyError,TypeError):
                self._close_process()
                raise

    def write(self,message):
        self.process.stdin.write(json.dumps(dict(jsonrpc='2.0',**message))+'\n')
        self.process.stdin.flush()

    def request(self,method,params=None,timeout=5):
        self.sequence+=1
        ident=self.sequence
        self.write(dict(id=ident,method=method,params=params or {}))
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            try:
                answer=self.responses.get(timeout=max(.01,deadline-time.monotonic()))
            except queue.Empty:
                break
            if answer is None:
                raise RuntimeError('O DeskDive encerrou a sessão.')
            if answer.get('id')==ident:
                if 'error' in answer:
                    raise RuntimeError('O DeskDive recusou a solicitação.')
                return answer['result']
        raise RuntimeError('O DeskDive não respondeu a tempo.')

    def observe(self,cancel):
        with self.lock:
            self.start()
            if cancel.is_set():
                raise InterruptedError()
            reply=self.request('tools/call',{'name':'desktop_observe','arguments':{}},timeout=8)
            if cancel.is_set():
                raise InterruptedError()
            for item in reply.get('content',[]):
                if item.get('type')=='image' and item.get('data'):
                    return item.get('mimeType','image/png'),item['data']
            raise RuntimeError('O DeskDive não retornou uma captura legível.')

    def close(self):
        with self.lock:
            self.closed=True
            self._close_process()

    def _close_process(self):
        process=self.process
        self.process=None
        self.tools.clear()
        if process is None:
            return
        try:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(timeout=.8)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=.8)
        except (OSError,subprocess.TimeoutExpired):
            pass
