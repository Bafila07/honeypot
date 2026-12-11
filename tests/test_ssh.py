import socket
import threading
import time
import paramiko
import pytest
from honeytrap.config import Config
from honeytrap.server import Server

@pytest.fixture
def server(tmp_path):
    instance = Server(Config(data_dir=tmp_path, port=0))
    worker = threading.Thread(target=instance.serve, daemon=True)
    worker.start()
    for _ in range(100):
        if instance.listener and instance.listener.getsockname()[1]:
            break
        time.sleep(.02)
    yield instance
    instance.shutdown()
    worker.join(timeout=5)
    assert not worker.is_alive()


def connect(server, password='demo123'):
    port = server.listener.getsockname()[1]
    client = paramiko.SSHClient()
    client.get_host_keys().add(f'[127.0.0.1]:{port}', server.key.get_name(), server.key)
    try:
        client.connect('127.0.0.1', port=port, username='demo', password=password,
                       look_for_keys=False, allow_agent=False, timeout=5)
        return client
    except Exception:
        client.close()
        raise


def read_prompt(channel):
    text = ''
    while not text.endswith('$ '):
        data = channel.recv(4096)
        if not data: break
        text += data.decode()
    return text


def test_interactive_session(server):
    client = connect(server)
    try:
        channel = client.invoke_shell()
        channel.settimeout(5)
        assert 'atlas-staging' in read_prompt(channel)
        for command, expected in [('mkdir sample', '$ '), ('cd sample', '~/sample$ '),
                                  ('touch proof.txt', '$ '), ('ls', 'proof.txt'),
                                  ('cd /opt/atlas', '/opt/atlas$ '), ('cat .env', 'FAKE-DECOY-')]:
            channel.sendall((command + '\r\n').encode())
            assert expected in read_prompt(channel)
        channel.sendall(b'exit\n')
        while channel.recv(4096): pass
    finally:
        client.close()
    for _ in range(50):
        rows = server.store.query('SELECT * FROM sessions')
        if rows and rows[0]['status'] == 'closed': break
        time.sleep(.02)
    assert rows[0]['status'] == 'closed'
    assert len(server.store.query('SELECT * FROM commands')) == 7


def test_exec_and_forwarding_denied(server):
    client = connect(server)
    try:
        transport = client.get_transport()
        with pytest.raises(paramiko.ChannelException):
            transport.open_channel('direct-tcpip', ('example.com', 80), ('127.0.0.1', 12345))
        with pytest.raises(paramiko.SSHException):
            transport.request_port_forward('127.0.0.1', 0)
        _, stdout, _ = client.exec_command('whoami')
        assert stdout.read() == b'demo\n'
        assert stdout.channel.recv_exit_status() == 0
    finally:
        client.close()


def test_invalid_password_logged_without_secret(server):
    with pytest.raises(paramiko.AuthenticationException):
        connect(server, 'wrong-secret')
    events = server.store.query('SELECT * FROM auth_events')
    assert events[-1]['accepted'] == 0
    assert 'wrong-secret' not in str(events)
