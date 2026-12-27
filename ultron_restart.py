"""Transfer the current workspace when the user restarts Ultron."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QListWidgetItem


def atomic_text(path, text):
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as handle:
            temp=Path(handle.name)
            handle.write(text)
        os.replace(temp,path)
    finally:
        if temp and temp.exists():temp.unlink()


def session_state(app, include_attachments=True):
    app.save_draft()
    tasks = []
    for code in app.code_sessions:
        tasks.append({
            'root': str(code.root) if code.root else '',
            'file': code.current.relative_to(code.root).as_posix() if code.current else '',
            'editor': code.editor.toPlainText() if code.editor.document().isModified() else None,
            'request': code.instructions.toPlainText(),
            'studio_request': code.studio_prompt.toPlainText(),
            'tab': code.tabs.currentIndex(),
            'activity': [code.activity.item(i).text() for i in range(code.activity.count())],
            'review': [(path.relative_to(code.root).as_posix(), before, after)
                       for path, before, after in code.pending] if code.root else [],
            'diff': code.diff.toPlainText(),
            'review_notes': code.review_view.toPlainText(),
            'editor_tab': code.editor_tabs.currentIndex(),
        })
    return {
        'chats': app.chats if include_attachments else [dict(chat,page=None) for chat in app.chats],
        'titles': [app.list.item(i).text() for i in range(app.list.count())],
        'chat': app.list.currentRow(),
        'tasks': tasks,
        'task': app.code_sessions.index(app.code_space) if app.code_space else -1,
        'web': app.mode,
        'phase': app.phase,
    }


def launch_reset(app, folder):
    if app.busy or any(code.working for code in app.code_sessions):
        raise RuntimeError('Aguarde a tarefa em andamento terminar e clique novamente.')
    path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', prefix='ultron-reset-', suffix='.json', delete=False
        ) as handle:
            path = Path(handle.name)
            json.dump(session_state(app), handle, ensure_ascii=False)
        environment = {**os.environ, 'ULTRON_RESET_STATE': str(path)}
        subprocess.Popen(
            [sys.executable, str(folder/'Ultron.pyw'), '--restore-session'],
            cwd=folder, env=environment,
        )
    except Exception:
        if path:
            path.unlink(missing_ok=True)
        raise
    app.quit_app()


def restore_reset(app):
    location = os.environ.pop('ULTRON_RESET_STATE', '')
    if not location:
        return
    path = Path(location)
    temp = Path(tempfile.gettempdir()).resolve()
    if path.resolve().parent != temp or not path.name.startswith('ultron-reset-') or path.suffix != '.json':
        return
    with path.open(encoding='utf-8') as handle:
        state = json.load(handle)
    restore_session(app,state)
    path.unlink(missing_ok=True)


def restore_session(app,state):
    from ultron_studio import project_file

    if state['chats']:
        app.list.blockSignals(True)
        app.list.clear()
        app.chats = state['chats']
        app.list.addItems(state['titles'])
        app.list.setCurrentRow(state['chat'])
        app.list.blockSignals(False)
        if hasattr(app,'current'):
            del app.current
        app.choose(max(0,state['chat']))
    for _ in range(state['web']):
        app.toggle_web()
    for task in state['tasks']:
        code = app.new_code()
        if task['root'] and Path(task['root']).is_dir():
            code.select_folder(task['root'])
            if task['file']:
                code.open_file(task['file'])
                if code.current and task['editor'] is not None:
                    code.editor.setPlainText(task['editor'])
                    code.editor.document().setModified(True)
            for relative, before, after in task['review']:
                try:
                    code.pending.append((project_file(code.root, relative), before, after))
                except ValueError:
                    continue
            code.diff.setPlainText(task['diff'])
            code.apply_button.setEnabled(bool(code.pending))
            code.review_button.setEnabled(bool(code.pending))
            code.review_view.setPlainText(task.get('review_notes',''))
            code.editor_tabs.setCurrentIndex(task['editor_tab'])
        code.instructions.setPlainText(task['request'])
        code.studio_prompt.setPlainText(task['studio_request'])
        code.activity.addItems(task['activity'])
        code.tabs.setCurrentIndex(task['tab'])
    if state['task'] >= 0:
        app.code_list.setCurrentRow(state['task'])
    if state.get('phase')!='code':
        app.focus_chat()


def send_instance(folder, command, timeout=550):
    import hmac
    import socket

    try:
        marker=json.loads((folder/'.betterultron-instance.json').read_text(encoding='utf-8'))
        with socket.create_connection(('127.0.0.1',int(marker['port'])),timeout=timeout/1000) as client:
            client.sendall(marker['token'].encode('ascii')+b' '+command+b'\n')
            return hmac.compare_digest(client.recv(16).strip(),b'ok')
    except (OSError,ValueError,TypeError,KeyError):
        return False


def start_instance_server(app, folder):
    import hmac
    import queue
    import secrets
    import socket
    import threading

    inbox=queue.SimpleQueue()
    token=secrets.token_hex(32).encode('ascii')
    listener=socket.socket()
    try:
        listener.bind(('127.0.0.1',0))
        listener.listen(4)
        marker=folder/'.betterultron-instance.json'
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=folder,delete=False) as handle:
            temp=Path(handle.name)
            json.dump(dict(port=listener.getsockname()[1],token=token.decode('ascii')),handle)
        os.replace(temp,marker)
    except OSError:
        listener.close()
        return None

    def listen():
        while True:
            try:
                client,_=listener.accept()
            except OSError:
                return
            with client:
                try:
                    client.settimeout(.6)
                    data=client.makefile('rb').readline(120)
                    supplied,_,action=data.strip().partition(b' ')
                    if hmac.compare_digest(supplied,token) and action in (b'ping',b'show',b'restart',b'ghost'):
                        if action!=b'ping':
                            inbox.put(action)
                        client.sendall(b'ok\n')
                except OSError:
                    continue

    threading.Thread(target=listen,daemon=True).start()
    restart_scheduled=False

    def restart():
        nonlocal restart_scheduled
        if app.busy or app.dictation or any(task.working for task in app.code_sessions):
            QTimer.singleShot(900,restart)
            return
        restart_scheduled=False
        try:
            launch_reset(app,folder)
        except (OSError,RuntimeError) as error:
            app.status.setText('Não foi possível reiniciar: '+str(error))

    def poll():
        nonlocal restart_scheduled
        while not inbox.empty():
            action=inbox.get()
            if action==b'show':
                app.show_from_tray()
            elif action==b'ghost':
                app.activate_ghost(True)
            elif not restart_scheduled:
                restart_scheduled=True
                QTimer.singleShot(60,restart)

    timer=QTimer(app,interval=100)
    timer.timeout.connect(poll)
    timer.start()
    return listener
