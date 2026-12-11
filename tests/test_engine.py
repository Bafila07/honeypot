import hashlib
import json
import pytest
from honeytrap.config import Config
from honeytrap.engine import Engine
from honeytrap.llm import Ollama, Result, TELEMETRY
from honeytrap.state import State
from honeytrap.storage import Store

class FakeModel:
    def respond(self, parts, state):
        return Result(TELEMETRY[tuple(parts)], 'ai')

@pytest.fixture
def setup(tmp_path):
    store = Store(tmp_path / 'events.sqlite3')
    state = State(store.start('127.0.0.1', 'demo'))
    return Engine(store, FakeModel()), state, store


def test_state_and_session_isolation(setup):
    engine, state, store = setup
    for command in ['mkdir -p work/nested', 'cd work/nested', 'touch report.txt']:
        assert engine.execute(state, command).code == 0
    assert engine.execute(state, 'pwd').output == '/home/demo/work/nested\n'
    assert engine.execute(state, 'ls').output == 'report.txt\n'
    other = State(store.start('127.0.0.2', 'demo'))
    assert engine.execute(other, 'ls work').code != 0
    assert engine.execute(state, 'cd ../../../..').code == 0
    assert state.cwd == '/'
    assert engine.execute(state, 'cd root').code == 1


def test_bait_persistence_and_audit(setup):
    engine, state, store = setup
    assert '/opt/atlas/.env' not in state.nodes
    engine.execute(state, 'cd /opt/atlas')
    first = engine.execute(state, 'cat .env').output
    assert 'FAKE-DECOY-' in first and '.invalid' in first
    assert engine.execute(state, 'cat .env').output == first
    events = store.query('SELECT * FROM bait_events')
    assert [e['action'] for e in events] == ['created', 'accessed', 'accessed']
    assert all(e['content_hash'] == hashlib.sha256(first.encode()).hexdigest() for e in events)
    assert store.query("SELECT * FROM findings WHERE technique_id='T1552.001'")


@pytest.mark.parametrize('command', [
    'echo hello; touch /tmp/HONEYTRAP_ESCAPE', '$(id)', '`id`',
    'cat /etc/passwd | head', 'echo secret > /tmp/HONEYTRAP_ESCAPE',
    'curl https://example.com', 'wget https://example.com',
    'python -c "print(1)"', 'sh', 'sudo id', 'find / -exec id',
])
def test_no_execution_paths(setup, command, monkeypatch):
    import os
    import subprocess
    import socket
    def forbidden(*args, **kwargs):
        pytest.fail('Attempted host execution or network access')
    monkeypatch.setattr(os, 'system', forbidden)
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    engine, state, store = setup
    assert engine.execute(state, command).code != 0
    assert store.query('SELECT COUNT(*) AS n FROM commands')[0]['n'] == 1


def test_virtual_files_never_touch_host(setup, tmp_path):
    engine, state, _ = setup
    host_file = tmp_path / 'private.txt'
    host_file.write_text('HOST SECRET')
    assert 'HOST SECRET' not in engine.execute(state, f'cat {host_file}').output
    engine.execute(state, 'touch /tmp/honeytrap-virtual-test-only')
    assert '/tmp/honeytrap-virtual-test-only' in state.nodes
    assert not __import__('pathlib').Path('/tmp/honeytrap-virtual-test-only').exists()


def test_limits_and_file_directory_conflict(setup):
    engine, state, _ = setup
    engine.execute(state, 'touch file')
    assert engine.execute(state, 'mkdir -p file/sub').code == 1
    assert engine.execute(state, 'cd file').code == 1
    assert engine.execute(state, 'a' * 5000).code == 2
    assert engine.execute(state, 'echo "unfinished').code == 2
    assert '\x1b' not in engine.execute(state, 'echo \x1b[31mhello').output


def test_database_export_and_close(setup):
    engine, state, store = setup
    engine.execute(state, 'whoami')
    store.end(state.session_id)
    data = json.loads(store.export(state.session_id))
    assert data['session'][0]['status'] == 'closed'
    assert data['commands'][0]['output'] == 'demo\n'
    assert data['findings'][0]['technique_id'] == 'T1033'


class Response:
    def __init__(self, stdout=None, raw=None):
        self.raw = raw or json.dumps({'message': {'content': json.dumps({'stdout': stdout})}, 'done_reason': 'stop'}).encode()
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, size): return self.raw


def test_ai_valid_output_cache_and_prompt(tmp_path, monkeypatch):
    llm = Ollama(Config(data_dir=tmp_path))
    calls = []
    def response(req, timeout):
        calls.append(json.loads(req.data))
        return Response(TELEMETRY[('ps', 'aux')])
    monkeypatch.setattr(llm.http, 'open', response)
    state = State('test')
    assert llm.respond(['ps', 'aux'], state).source == 'ai'
    assert llm.respond(['ps', 'aux'], state).source == 'ai-cache'
    assert len(calls) == 1 and calls[0]['think'] is False
    assert 'tools' not in calls[0]


@pytest.mark.parametrize('raw', [b'not json', b'{"message":{"content":"not json"}}',
    json.dumps({'message': {'content': json.dumps({'stdout': '<think>thinking</think>'})}}).encode(),
    json.dumps({'message': {'content': json.dumps({'stdout': 'invented output'})}}).encode()])
def test_malformed_ai_falls_back(tmp_path, monkeypatch, raw):
    llm = Ollama(Config(data_dir=tmp_path))
    monkeypatch.setattr(llm.http, 'open', lambda *a, **kw: Response(raw=raw))
    result = llm.respond(['ps', 'aux'], State('test'))
    assert result.source == 'fallback'
    assert result.error and result.output == TELEMETRY[('ps', 'aux')]


def test_model_timeout_and_busy(tmp_path, monkeypatch):
    llm = Ollama(Config(data_dir=tmp_path))
    def timeout(*args, **kwargs): raise TimeoutError('timeout')
    monkeypatch.setattr(llm.http, 'open', timeout)
    assert llm.respond(['uptime'], State('test')).source == 'fallback'
    llm.lock.acquire()
    try:
        assert 'busy' in llm.respond(['uptime'], State('test')).error
    finally:
        llm.lock.release()
