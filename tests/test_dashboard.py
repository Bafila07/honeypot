from pathlib import Path
from streamlit.testing.v1 import AppTest
from honeytrap.storage import Store
from honeytrap.state import State
from honeytrap.engine import Engine
from honeytrap.llm import Result

class Model:
    def respond(self, *args): return Result('demo\n', 'fallback', error='Test model unavailable')


def test_empty_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv('HONEYTRAP_DATA', str(tmp_path))
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / 'dashboard.py').run(timeout=20)
    assert not app.exception
    assert app.metric[0].value == '0'
    assert app.info


def test_populated_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv('HONEYTRAP_DATA', str(tmp_path))
    store = Store(tmp_path / 'events.sqlite3')
    state = State(store.start('127.0.0.1', 'demo'))
    engine = Engine(store, Model())
    for command in ['whoami', 'cd /opt/atlas', 'cat .env', 'ps aux']:
        engine.execute(state, command)
    store.end(state.session_id)
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / 'dashboard.py').run(timeout=20)
    assert not app.exception
    assert app.metric[0].value == '1'
    assert app.metric[2].value == '4'
    assert len(app.tabs) == 5
