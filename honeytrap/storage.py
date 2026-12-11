import json
from contextlib import contextmanager
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, client_ip TEXT, username TEXT,
                started_at TEXT, ended_at TEXT, status TEXT DEFAULT 'active');
            CREATE TABLE IF NOT EXISTS commands (
                id INTEGER PRIMARY KEY, session_id TEXT, timestamp TEXT,
                cwd_before TEXT, cwd_after TEXT, command TEXT, output TEXT,
                source TEXT, latency_ms REAL, exit_code INTEGER, ai_error TEXT);
            CREATE TABLE IF NOT EXISTS bait_events (
                id INTEGER PRIMARY KEY, session_id TEXT, timestamp TEXT,
                path TEXT, action TEXT, content_hash TEXT);
            CREATE TABLE IF NOT EXISTS findings (
                id INTEGER PRIMARY KEY, session_id TEXT, command_id INTEGER,
                technique_id TEXT, technique TEXT, tactic TEXT,
                evidence TEXT, confidence TEXT);
            CREATE TABLE IF NOT EXISTS auth_events (
                id INTEGER PRIMARY KEY, timestamp TEXT, client_ip TEXT,
                username TEXT, accepted INTEGER);
            CREATE INDEX IF NOT EXISTS commands_session ON commands(session_id);
            CREATE INDEX IF NOT EXISTS findings_session ON findings(session_id);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def query(self, sql, params=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def start(self, ip, username):
        sid = uuid.uuid4().hex
        with self.connect() as db:
            db.execute('INSERT INTO sessions(id,client_ip,username,started_at) VALUES(?,?,?,?)',
                       (sid, ip, username, now()))
        return sid

    def end(self, sid):
        with self.connect() as db:
            db.execute("UPDATE sessions SET ended_at=?,status='closed' WHERE id=?", (now(), sid))

    def recover(self):
        with self.connect() as db:
            db.execute("UPDATE sessions SET ended_at=?,status='interrupted' WHERE status='active'", (now(),))

    def auth(self, ip, username, accepted):
        with self.connect() as db:
            db.execute('INSERT INTO auth_events(timestamp,client_ip,username,accepted) VALUES(?,?,?,?)',
                       (now(), ip, username[:80], int(accepted)))

    def record(self, sid, raw, before, after, result, latency, findings, baits):
        with self.connect() as db:
            cid = db.execute('''INSERT INTO commands(session_id,timestamp,cwd_before,cwd_after,
                command,output,source,latency_ms,exit_code,ai_error) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                (sid, now(), before, after, raw, result.output, result.source,
                 latency, result.code, result.error)).lastrowid
            for f in findings:
                db.execute('''INSERT INTO findings(session_id,command_id,technique_id,technique,
                    tactic,evidence,confidence) VALUES(?,?,?,?,?,?,?)''', (sid, cid, *f))
            for path, action, digest in baits:
                db.execute('INSERT INTO bait_events(session_id,timestamp,path,action,content_hash) VALUES(?,?,?,?,?)',
                           (sid, now(), path, action, digest))
        return cid

    def export(self, sid):
        return json.dumps({
            'session': self.query('SELECT * FROM sessions WHERE id=?', (sid,)),
            'commands': self.query('SELECT * FROM commands WHERE session_id=? ORDER BY id', (sid,)),
            'bait_events': self.query('SELECT * FROM bait_events WHERE session_id=? ORDER BY id', (sid,)),
            'findings': self.query('SELECT * FROM findings WHERE session_id=? ORDER BY id', (sid,)),
        }, indent=2)
