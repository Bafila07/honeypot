import fnmatch
import posixpath
import re
import shlex
import time
from .analysis import classify
from .llm import Result, TELEMETRY, terminal_text

HELP = '''Supported virtual commands:
  pwd, ls [-la] [path], cd [path], cat [file ...], head/tail [file]
  whoami, id, hostname, uname [-a], echo [text], env, export KEY=value
  mkdir [-p] path, touch path, find [path] [-name pattern], history
  ps aux, uptime, free -m, df -h  (local AI with safe fallback)
  help, clear, exit
Pipes, redirects, command substitution, scripts and network execution are not supported.
'''


class Engine:
    def __init__(self, store, llm):
        self.store, self.llm = store, llm

    def execute(self, state, raw):
        started = time.monotonic()
        raw = terminal_text(raw[:4097])
        before = state.cwd
        state.pending_baits.clear()
        if len(raw) > 4096:
            result = Result('bash: command exceeds 4096 characters\n', code=2)
        elif not raw.strip():
            return Result()
        else:
            state.history.append(raw)
            state.history[:] = state.history[-200:]
            try:
                result = self.dispatch(state, raw)
            except (ValueError, IndexError) as exc:
                result = Result(f'bash: {exc}\n', code=2)
        result.output = terminal_text(result.output)
        self.store.record(state.session_id, raw, before, state.cwd, result,
                          round((time.monotonic() - started) * 1000, 2),
                          classify(raw), list(state.pending_baits))
        return result

    def dispatch(self, s, raw):
        if any(token in raw for token in (';', '|', '&', '>', '<', '`', '$(', '\n')):
            return Result('bash: compound commands and shell operators are not supported\n', code=2)
        parts = shlex.split(raw)
        if not parts:
            return Result()
        cmd, args = parts[0], parts[1:]
        if cmd in ('exit', 'logout'):
            return Result('logout\n', close=True)
        if cmd == 'help':
            return Result(HELP)
        if cmd == 'clear':
            return Result('\n' * 15)
        if cmd == 'pwd':
            return Result(s.cwd + '\n')
        if cmd == 'whoami':
            return Result('demo\n')
        if cmd == 'id':
            return Result('uid=1000(demo) gid=1000(demo) groups=1000(demo)\n')
        if cmd == 'hostname':
            return Result('atlas-staging\n')
        if cmd == 'uname':
            return Result('Linux atlas-staging 6.8.0-generic #1 SMP x86_64 GNU/Linux\n' if args == ['-a'] else 'Linux\n')
        if cmd == 'echo':
            return Result(' '.join(re.sub(r'\$([A-Za-z_][A-Za-z0-9_]*)', lambda m: s.env.get(m[1], ''), a) for a in args) + '\n')
        if cmd == 'env':
            return Result(''.join(f'{k}={v}\n' for k, v in sorted(s.env.items())))
        if cmd == 'export':
            if len(args) != 1 or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=.*', args[0]):
                raise ValueError('usage: export KEY=value')
            if len(s.env) >= 100:
                raise ValueError('virtual environment variable limit reached')
            key, value = args[0].split('=', 1)
            s.env[key] = value
            return Result()
        if cmd == 'history':
            return Result(''.join(f'{i:4d}  {v}\n' for i, v in enumerate(s.history, 1)))
        if cmd == 'cd':
            if len(args) > 1:
                raise ValueError('cd: too many arguments')
            path = s.path(args[0] if args else '~')
            if not s.permitted(path):
                return Result(f'bash: cd: {path}: Permission denied\n', code=1)
            s.create_bait(path)
            if path not in s.nodes or s.nodes[path] is not None:
                return Result(f'bash: cd: {path}: No such directory\n', code=1)
            s.cwd = path
            return Result()
        if cmd == 'ls':
            flags = [a for a in args if a.startswith('-')]
            if any(set(flag[1:]) - set('lah') for flag in flags):
                raise ValueError('ls: supported options: -l -a -h')
            paths = [a for a in args if not a.startswith('-')]
            if len(paths) > 1:
                raise ValueError('ls: use one path at a time')
            path = s.path(paths[0] if paths else '.')
            if not s.permitted(path):
                return Result('ls: Permission denied\n', code=1)
            s.create_bait(path)
            if path not in s.nodes:
                return Result(f'ls: {path}: No such file or directory\n', code=2)
            entries = s.children(path, hidden=any('a' in f for f in flags)) if s.nodes[path] is None else [posixpath.basename(path)]
            if any('l' in f for f in flags):
                lines = []
                for name in entries:
                    full = posixpath.join(path, name) if s.nodes[path] is None else path
                    value = s.nodes[full]
                    lines.append(f'{"drwxr-xr-x" if value is None else "-rw-r--r--"} 1 demo demo {len(value or ""):5d} Dec 11 08:00 {name}')
                return Result('\n'.join(lines) + ('\n' if lines else ''))
            return Result('  '.join(entries) + ('\n' if entries else ''))
        if cmd in ('cat', 'head', 'tail'):
            if not args or any(a.startswith('-') for a in args):
                raise ValueError(f'usage: {cmd} file [file ...]')
            chunks, code = [], 0
            for arg in args[:20]:
                path = s.path(arg)
                if not s.permitted(path):
                    chunks.append(f'{cmd}: {arg}: Permission denied\n'); code = 1; continue
                s.create_bait(path)
                if path not in s.nodes:
                    chunks.append(f'{cmd}: {arg}: No such file or directory\n'); code = 1; continue
                if s.nodes[path] is None:
                    chunks.append(f'{cmd}: {arg}: Is a directory\n'); code = 1; continue
                content = s.read(path)
                if cmd == 'head':
                    content = ''.join(content.splitlines(keepends=True)[:10])
                elif cmd == 'tail':
                    content = ''.join(content.splitlines(keepends=True)[-10:])
                chunks.append(content)
            return Result(''.join(chunks), code=code)
        if cmd in ('mkdir', 'touch'):
            parents = cmd == 'mkdir' and args[:1] == ['-p']
            targets = args[1:] if parents else args
            if not targets or any(a.startswith('-') for a in targets):
                raise ValueError(f'usage: {cmd} {"[-p] " if cmd == "mkdir" else ""}path')
            if len(s.nodes) + sum(len(t.split('/')) for t in targets) > 500:
                raise ValueError('virtual filesystem limit reached')
            for arg in targets:
                path = s.path(arg)
                if not s.writable(path):
                    return Result(f'{cmd}: {arg}: Permission denied\n', code=1)
                parent = posixpath.dirname(path)
                if parents:
                    segments = parent.strip('/').split('/')
                    cursor = ''
                    for part in segments:
                        cursor += '/' + part
                        if cursor in s.nodes and s.nodes[cursor] is not None:
                            return Result(f'mkdir: {cursor}: Not a directory\n', code=1)
                        s.nodes.setdefault(cursor, None)
                if parent not in s.nodes or s.nodes[parent] is not None:
                    return Result(f'{cmd}: {arg}: No such directory\n', code=1)
                if path in s.nodes:
                    if cmd == 'mkdir' and (not parents or s.nodes[path] is not None):
                        return Result(f'mkdir: {arg}: File exists\n', code=1)
                else:
                    s.nodes[path] = None if cmd == 'mkdir' else ''
            return Result()
        if cmd == 'find':
            root = s.path(args[0] if args and not args[0].startswith('-') else '.')
            rest = args[1:] if args and not args[0].startswith('-') else args
            if rest and (len(rest) != 2 or rest[0] != '-name'):
                raise ValueError('usage: find [path] [-name pattern]')
            if not s.permitted(root):
                return Result('find: Permission denied\n', code=1)
            s.create_bait(root)
            if root not in s.nodes:
                return Result('find: No such file or directory\n', code=1)
            pattern = rest[1] if rest else '*'
            found = [p for p in sorted(s.nodes) if (p == root or p.startswith(root.rstrip('/') + '/'))
                     and s.permitted(p) and fnmatch.fnmatch(posixpath.basename(p), pattern)]
            return Result('\n'.join(found) + ('\n' if found else ''))
        if tuple(parts) in TELEMETRY:
            return self.llm.respond(parts, s)
        return Result(f'bash: {cmd}: command not found\n', code=127)
