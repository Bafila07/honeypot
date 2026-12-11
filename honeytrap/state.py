import hashlib
import posixpath
from dataclasses import dataclass, field

@dataclass
class State:
    session_id: str
    cwd: str = '/home/demo'
    env: dict = field(default_factory=lambda: {'USER': 'demo', 'HOME': '/home/demo', 'SHELL': '/bin/bash', 'PATH': '/usr/bin:/bin'})
    nodes: dict = field(default_factory=lambda: {
        '/': None, '/home': None, '/home/demo': None,
        '/home/demo/README.txt': 'Atlas staging server. Application files: /opt/atlas\n',
        '/opt': None, '/opt/atlas': None,
        '/opt/atlas/README.md': 'Atlas staging application\nConfiguration: .env\nLogs: /var/log/atlas.log\n',
        '/etc': None, '/etc/hostname': 'atlas-staging\n',
        '/etc/os-release': 'NAME="Ubuntu"\nVERSION="24.04 LTS (Noble Numbat)"\nID=ubuntu\n',
        '/etc/passwd': 'root:x:0:0:root:/root:/bin/bash\ndemo:x:1000:1000:Demo:/home/demo:/bin/bash\n',
        '/var': None, '/var/log': None,
        '/var/log/atlas.log': '2026-12-11T08:00:00Z INFO atlas staging worker ready\n',
        '/tmp': None, '/root': None,
    })
    bait: set = field(default_factory=set)
    pending_baits: list = field(default_factory=list)
    cache: dict = field(default_factory=dict)
    history: list = field(default_factory=list)

    @property
    def prompt(self):
        path = '~' + self.cwd[len('/home/demo'):] if self.cwd == '/home/demo' or self.cwd.startswith('/home/demo/') else self.cwd
        return f'demo@atlas-staging:{path}$ '

    def path(self, text):
        if text == '~' or text.startswith('~/'):
            text = '/home/demo' + text[1:]
        return '/' + posixpath.normpath(posixpath.join(self.cwd, text)).lstrip('/')

    def permitted(self, path):
        return not (path == '/root' or path.startswith('/root/'))

    def writable(self, path):
        return any(path.startswith(root + '/') for root in ('/home/demo', '/tmp'))

    def children(self, path, hidden=False):
        return sorted(posixpath.basename(p) for p in self.nodes
                      if p != path and posixpath.dirname(p) == path
                      and (hidden or not posixpath.basename(p).startswith('.')))

    def create_bait(self, path):
        targets = {'/opt/atlas', '/opt/atlas/.env', '/home/demo/.aws', '/home/demo/.aws/credentials'}
        if path not in targets:
            return
        if path.startswith('/opt/'):
            target = '/opt/atlas/.env'
            content = ('# FICTIONAL HONEYPOT DECOY - NOT VALID CREDENTIALS\n'
                       'APP_ENV=staging\nDB_HOST=database.example.invalid\nDB_USER=atlas_demo\n'
                       f'DB_PASSWORD=FAKE-DECOY-{self.session_id[:8]}\n')
        else:
            self.nodes['/home/demo/.aws'] = None
            target = '/home/demo/.aws/credentials'
            content = ('# FICTIONAL HONEYPOT DECOY - NOT VALID CREDENTIALS\n[staging]\n'
                       'aws_access_key_id=FAKE_NOT_A_REAL_KEY\n'
                       f'aws_secret_access_key=FAKE-DECOY-{self.session_id[:8]}\n')
        if target not in self.nodes:
            self.nodes[target] = content
            self.bait.add(target)
            self.pending_baits.append((target, 'created', hashlib.sha256(content.encode()).hexdigest()))

    def read(self, path):
        self.create_bait(path)
        if path in self.bait:
            self.pending_baits.append((path, 'accessed', hashlib.sha256(self.nodes[path].encode()).hexdigest()))
        return self.nodes[path]
