import logging
import signal
import socket
import threading
import time

import paramiko
from .config import Config
from .engine import Engine
from .llm import Ollama
from .state import State
from .storage import Store

log = logging.getLogger('honeytrap')


class SSHInterface(paramiko.ServerInterface):
    def __init__(self, config, store, ip):
        self.config, self.store, self.ip = config, store, ip
        self.ready = threading.Event()
        self.command = None
        self.claimed = False

    def check_auth_password(self, username, password):
        accepted = username == self.config.username and password == self.config.password
        self.store.auth(self.ip, username, accepted)
        return paramiko.AUTH_SUCCESSFUL if accepted else paramiko.AUTH_FAILED

    def get_allowed_auths(self, username):
        return 'password'

    def check_channel_request(self, kind, chanid):
        if kind == 'session' and not self.claimed:
            self.claimed = True
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_pty_request(self, channel, term, width, height, pixelwidth, pixelheight, modes):
        return True

    def check_channel_shell_request(self, channel):
        self.ready.set()
        return True

    def check_channel_exec_request(self, channel, command):
        self.command = command.decode('utf-8', errors='replace')
        self.ready.set()
        return True

    # Forwarding, SFTP, agent forwarding, environment injection and other requests
    # retain Paramiko's deny-by-default ServerInterface implementations.


class Server:
    def __init__(self, config=None):
        self.config = config or Config()
        self.store = Store(self.config.db_path)
        self.engine = Engine(self.store, Ollama(self.config))
        self.stop = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        self.transports = set()
        self.lock = threading.Lock()
        self.threads = []
        self.listener = None
        key_path = self.config.data_dir / 'ssh_host_rsa_key'
        if not key_path.exists():
            paramiko.RSAKey.generate(2048).write_private_key_file(str(key_path))
            key_path.chmod(0o600)
        self.key = paramiko.RSAKey.from_private_key_file(str(key_path))

    def serve(self):
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind((self.config.host, self.config.port))
        self.listener.listen(8)
        self.listener.settimeout(1)
        self.store.recover()
        log.info('SSH honeypot listening on %s:%s', self.config.host, self.config.port)
        try:
            while not self.stop.is_set():
                try:
                    client, addr = self.listener.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if self.stop.is_set():
                        break
                    raise
                if not self.slots.acquire(blocking=False):
                    client.close()
                    continue
                worker = threading.Thread(target=self.handle, args=(client, addr), daemon=True)
                self.threads = [t for t in self.threads if t.is_alive()]
                self.threads.append(worker)
                worker.start()
        finally:
            self.shutdown()
            for worker in self.threads:
                worker.join(timeout=self.config.ai_timeout + 2)

    def shutdown(self):
        self.stop.set()
        if self.listener:
            self.listener.close()
        with self.lock:
            active = list(self.transports)
        for transport in active:
            transport.close()

    def handle(self, client, addr):
        transport, sid = None, None
        try:
            client.settimeout(15)
            transport = paramiko.Transport(client)
            transport.banner_timeout = 10
            transport.auth_timeout = 15
            transport.add_server_key(self.key)
            with self.lock:
                self.transports.add(transport)
            iface = SSHInterface(self.config, self.store, addr[0])
            transport.start_server(server=iface)
            channel = None
            deadline = time.monotonic() + 20
            while not self.stop.is_set() and transport.is_active() and time.monotonic() < deadline:
                channel = transport.accept(.5)
                if channel is not None:
                    break
            if channel is None:
                return
            deadline = time.monotonic() + 10
            while not iface.ready.wait(.2):
                if self.stop.is_set() or not transport.is_active() or time.monotonic() > deadline:
                    return
            channel.settimeout(1)
            sid = self.store.start(addr[0], self.config.username)
            state = State(sid)
            if iface.command is not None:
                result = self.engine.execute(state, iface.command)
                channel.sendall(result.output.encode())
                channel.send_exit_status(result.code)
            else:
                self.shell(channel, state)
            channel.close()
        except (EOFError, OSError, paramiko.SSHException) as exc:
            log.info('Connection ended: %s', type(exc).__name__)
        except Exception:
            log.exception('Session error')
        finally:
            if sid:
                self.store.end(sid)
            if transport:
                with self.lock:
                    self.transports.discard(transport)
                transport.close()
            client.close()
            self.slots.release()

    def shell(self, channel, state):
        def send(text):
            channel.sendall(text.replace('\n', '\r\n').encode())
        send('Welcome to Ubuntu 24.04 LTS (atlas-staging)\nType help for available commands.\n\n')
        send(state.prompt)
        buffer = bytearray()
        last_active = time.monotonic()
        count, skip_lf, escape = 0, False, 0
        while not self.stop.is_set() and not channel.closed and count < 200:
            if time.monotonic() - last_active > 300:
                send('\nIdle timeout.\n'); break
            try:
                data = channel.recv(1024)
            except socket.timeout:
                continue
            if not data:
                break
            last_active = time.monotonic()
            for byte in data:
                if escape:
                    # Consume ANSI cursor/function-key sequences instead of executing them.
                    if escape == 1 and byte in (91, 79):
                        escape = 2
                    elif escape == 1 or 64 <= byte <= 126:
                        escape = 0
                    continue
                if byte == 27:
                    escape = 1; continue
                if byte == 10 and skip_lf:
                    skip_lf = False; continue
                skip_lf = False
                if byte in (10, 13):
                    skip_lf = byte == 13
                    send('\n')
                    result = self.engine.execute(state, buffer.decode('utf-8', errors='replace'))
                    buffer.clear()
                    count += 1
                    send(result.output)
                    if result.close:
                        return
                    if count >= 200:
                        send('Session command limit reached.\n'); return
                    send(state.prompt)
                elif byte in (8, 127):
                    if buffer:
                        buffer.pop()
                        channel.sendall(b'\b \b')
                elif byte == 3:
                    buffer.clear(); send('^C\n' + state.prompt)
                elif byte == 4 and not buffer:
                    send('logout\n'); return
                elif byte >= 32 or byte == 9:
                    if len(buffer) >= 4096:
                        send('\nInput limit exceeded; closing session.\n'); return
                    buffer.append(byte)
                    channel.sendall(bytes([byte]))


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    server = Server()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: server.shutdown())
    server.serve()


if __name__ == '__main__':
    main()
