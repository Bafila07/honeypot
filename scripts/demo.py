"""Run a repeatable SSH demonstration against the local prototype."""
import os
import time
from pathlib import Path
import paramiko

COMMANDS = ['whoami', 'uname -a', 'pwd', 'mkdir investigation', 'cd investigation',
            'touch notes.txt', 'ls', 'cd /opt/atlas', 'ls -la', 'cat .env', 'cat .env',
            'ps aux', 'ps aux', 'uptime', 'exit']


def main():
    client = paramiko.SSHClient()
    key = paramiko.RSAKey.from_private_key_file(str(Path(__file__).resolve().parent.parent / 'data/ssh_host_rsa_key'))
    client.get_host_keys().add('[127.0.0.1]:2222', key.get_name(), key)
    client.connect('127.0.0.1', port=2222, username='demo', password=os.getenv('HONEYTRAP_PASSWORD', 'demo123'),
                   look_for_keys=False, allow_agent=False, timeout=5)
    try:
        channel = client.invoke_shell()
        channel.settimeout(35)
        def receive():
            output = ''
            while True:
                chunk = channel.recv(4096)
                if not chunk:
                    break
                output += chunk.decode(errors='replace')
                if output.endswith('$ '):
                    break
            print(output, end='', flush=True)
        receive()
        for command in COMMANDS:
            channel.sendall((command + '\n').encode())
            receive()
            time.sleep(0.2)
    finally:
        client.close()

if __name__ == '__main__':
    main()
