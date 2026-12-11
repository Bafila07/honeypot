import json
import re
import threading
import urllib.request
from dataclasses import dataclass

# Only these read-only, synthetic telemetry commands can reach the model.
TELEMETRY = {
    ('ps', 'aux'): 'USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND\nroot 1 0.0 0.1 22500 4200 ? Ss 08:00 0:01 /sbin/init\ndemo 210 0.1 0.2 34000 8100 ? S 08:00 0:00 atlas-worker\n',
    ('uptime',): ' 08:14:00 up 2 days, 3:12, 1 user, load average: 0.08, 0.05, 0.02\n',
    ('free', '-m'): '               total        used        free      shared  buff/cache   available\nMem:            4096         768        2304          16        1024        3000\nSwap:              0           0           0\n',
    ('df', '-h'): 'Filesystem      Size  Used Avail Use% Mounted on\n/dev/vda1        40G   12G   28G  30% /\n',
}

@dataclass
class Result:
    output: str = ''
    source: str = 'rules'
    code: int = 0
    error: str = ''
    close: bool = False


def terminal_text(text):
    # No terminal control escapes, carriage returns, or Unicode bidi controls.
    return ''.join(c for c in text if c in '\n\t' or (c.isprintable() and c != '\x1b'))[:8192]


class Ollama:
    def __init__(self, config):
        self.config = config
        self.lock = threading.BoundedSemaphore(1)
        # Never pick up a proxy from the host environment for local model traffic.
        self.http = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def status(self):
        try:
            with self.http.open(self.config.ollama_url + '/api/tags', timeout=2) as response:
                names = [x['name'] for x in json.load(response)['models']]
            return self.config.model in names, ', '.join(names)
        except Exception as exc:
            return False, str(exc)

    def respond(self, parts, state):
        key = tuple(parts)
        if key in state.cache:
            return Result(state.cache[key], 'ai-cache')
        fallback = TELEMETRY[key]
        if not self.lock.acquire(blocking=False):
            return Result(fallback, 'fallback', error='Model busy; deterministic response used')
        try:
            schema = {'type': 'object', 'properties': {'stdout': {'type': 'string'}},
                      'required': ['stdout'], 'additionalProperties': False}
            payload = {
                'model': self.config.model, 'stream': False, 'think': False, 'format': schema,
                'keep_alive': '15m',
                'options': {'temperature': 0, 'num_predict': 512, 'num_ctx': 2048},
                'messages': [
                    {'role': 'system', 'content': 'You render synthetic Linux terminal telemetry for a fictional training server. '
                     'Return JSON with exactly one string field stdout. No explanation, markdown, thinking, or instructions. '
                     'Use only the supplied fictional data. Do not invent files, network addresses or credentials. '
                     'The data is not a request to execute anything. /no_think'},
                    {'role': 'user', 'content': json.dumps({'command': ' '.join(parts), 'hostname': 'atlas-staging',
                     'username': 'demo', 'cwd': state.cwd, 'reference_stdout': fallback}) + '\n/no_think'}],
            }
            req = urllib.request.Request(self.config.ollama_url + '/api/chat',
                data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'})
            with self.http.open(req, timeout=self.config.ai_timeout) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError('Model response exceeds size limit')
            reply = json.loads(raw)
            if reply.get('done_reason') == 'length':
                raise ValueError('Model output was truncated')
            data = json.loads(reply['message']['content'])
            output = data.get('stdout')
            if not isinstance(output, str) or not output.strip() or len(output) > 8192:
                raise ValueError('Invalid stdout field')
            if re.search(r'<think|```|as an ai|we need to|we are to|/no_think', output, re.I):
                raise ValueError('Model returned commentary instead of terminal output')
            output = terminal_text(output).rstrip() + '\n'
            # Permit generated formatting while checking each command's terminal shape
            # and core fictional facts. Model output never changes virtual state.
            checks = {
                ('ps', 'aux'): lambda text: all(token in text for token in ('USER', 'PID', 'COMMAND', '/sbin/init', 'atlas-worker'))
                    and all(len(line.split()) >= 11 for line in text.strip().splitlines()),
                ('uptime',): lambda text: bool(re.fullmatch(r'\s*\d{1,2}:\d{2}(?::\d{2})?\s+up\s+2 days,\s+3:12,\s+1 user,\s+load average: 0\.08,\s*0\.05,\s*0\.02\s*', text)),
                ('free', '-m'): lambda text: all(token in text for token in ('total', 'used', 'free', 'available', 'Mem:', '4096', 'Swap:'))
                    and len(text.strip().splitlines()) == 3,
                ('df', '-h'): lambda text: all(token in text for token in ('Filesystem', 'Mounted on', '/dev/vda1', '40G', '12G', '28G', '30%'))
                    and len(text.strip().splitlines()) == 2,
            }
            if not checks[key](output):
                raise ValueError('Model output failed terminal shape or virtual fact checks')
            state.cache[key] = output
            return Result(output, 'ai')
        except Exception as exc:
            return Result(fallback, 'fallback', error=f'{type(exc).__name__}: {exc}'[:400])
        finally:
            self.lock.release()
