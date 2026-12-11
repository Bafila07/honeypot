# Honeytrap — Autonomous Deception Agent

A local academic prototype of the report's hybrid SSH honeypot. Connect with a real SSH client, explore a session-specific virtual Linux filesystem, trigger fictional decoys, and inspect the event trail in a live analyst dashboard.

## Requirements

- **Python 3.12 or newer** with `pip` and `venv` (tested locally with Python 3.14).
- **Git** to clone this repository.
- **Ollama** installed from [ollama.com](https://ollama.com/) and running locally.
- The **Qwen3 4B** model (`qwen3:4b`); the model download is approximately 2.5 GB. Inference speed and memory use depend on your machine.
- An **SSH client** and a web browser.
- **macOS or Linux** for the included shell launcher. Windows users can use WSL or the manual PowerShell commands below; native Windows has not been tested.
- **Docker Desktop / Docker Engine with Compose** only if using the optional container deployment.

Python application dependencies are in [`requirements.txt`](requirements.txt): Paramiko for SSH and Streamlit for the dashboard. SQLite and the HTTP client are included with Python. [`requirements-dev.txt`](requirements-dev.txt) adds pytest for testing.

## Installation and quick start

### 1. Clone the project

```bash
git clone https://github.com/Bafila07/honeypot.git
cd honeypot
```

### 2. Prepare Ollama

Open the Ollama application, or run `ollama serve` in a separate terminal if the service is not already running. Download the model once and verify its name:

```bash
ollama pull qwen3:4b
ollama list
```

The default API endpoint is `http://127.0.0.1:11434`. No cloud API key is required. Installation and model download require Internet access; the local demo can run offline once dependencies and the model are installed.

### 3. Install Python dependencies

From the repository directory on macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### 4. Start SSH and the dashboard

```bash
./scripts/start.sh
```

Keep this terminal open. Open **http://127.0.0.1:8501** in your browser and click **Check Ollama** in the sidebar. Ctrl+C in the startup terminal stops both services. If they are already running, use them without starting another copy.

### 5. Connect to the honeypot

In another terminal:

```bash
ssh demo@127.0.0.1 -p 2222
```

The username is **demo** and the demonstration password is **demo123**. Accept the generated SSH host key on the first connection to this local server. Password characters do not appear while you type. Enter `help` to see available virtual commands, and `exit` to close the SSH session.

### Manual startup / Windows PowerShell

On macOS/Linux you can start the two components separately in two terminals:

```bash
# Terminal 1, from the repository directory:
.venv/bin/python -m honeytrap.server
```

```bash
# Terminal 2, from the repository directory:
.venv/bin/python -m streamlit run dashboard.py
```

For native Windows PowerShell, install Python 3.12+, Git, Ollama and the OpenSSH client, clone the project, and use:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m honeytrap.server
```

In a second PowerShell window opened in the repository directory:

```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard.py
```

The dashboard URL, SSH command and demo credentials are the same. Use Ctrl+C in each service terminal to stop it. Windows instructions are provided as an alternative; the verified setup was macOS and Linux containers.

## Automated demonstration

Run a repeatable 15-command demonstration:

```bash
.venv/bin/python scripts/demo.py
```

The demo validates the server's local host key and adds a genuine SSH session to the dashboard. It uses local mode's default port and data directory. Session JSON can be downloaded from the dashboard.

## Five-minute presentation

1. Show the dashboard and explain that the target is fictional.
2. Connect over SSH and run `whoami`, `uname -a`, and `pwd`.
3. Run `mkdir investigation`, `cd investigation`, `touch notes.txt`, and `ls`. Show that state persists without changing laptop files.
4. Run `cd /opt/atlas`, `ls -la`, then `cat .env` twice. The configuration decoy is created on exploration; its contents and hash remain stable within the session.
5. Run `ps aux` twice. The first response uses Ollama when valid; the second uses the session cache. `uptime`, `free -m`, and `df -h` also use the AI path. Allow several seconds on the first request.
6. Show Session replay, Decoy activity, Threat evidence, and Performance. Explain the `rules`, `ai`, `ai-cache`, and `fallback` labels.
7. Run `exit`. The session closes and remains available for export.

## Architecture

```text
SSH client -> Paramiko listener -> bounded parser -> per-session virtual state
                                      |              |
                                      |              +-> template-based decoys
                                      +-> selected telemetry -> Ollama/Qwen3
                                      |                         |
                                      +<- validated text / fallback
                                      |
                                      +-> SQLite commands, bait events, findings
                                                     |
                                               Streamlit dashboard
```

- `honeytrap/server.py`: SSH authentication, shell/exec channels, session limits, shutdown.
- `honeytrap/engine.py` and `state.py`: synthetic command handling, virtual files, environment, bait.
- `honeytrap/llm.py`: local Ollama API, structured output, validation, caching and fallback.
- `honeytrap/storage.py`: SQLite persistence, transactions and export.
- `honeytrap/analysis.py`: five explainable ATT&CK candidate mappings.
- `dashboard.py`: live metrics, transcript, decoys, findings and response latency.

Python is authoritative for files and directory changes. Qwen3 renders bounded synthetic telemetry for four explicitly supported commands. It receives a small fictional context and no tools, real host files, or credentials. The prototype intentionally does not send arbitrary unsupported commands to the model. AI output never mutates virtual state. JSON shape and command-specific checks reduce malformed output; they do not guarantee perfect realism. Rejected, busy, timed-out, or unavailable inference requests use a labeled deterministic fallback.

The integration uses Ollama's [chat API](https://docs.ollama.com/api/chat) and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs), with thinking disabled and bounded generation.

## Supported command subset

`pwd`, `ls [-lah] [path]`, `cd [path]`, `cat`, `head`, `tail`, `whoami`, `id`, `hostname`, `uname [-a]`, `echo`, `env`, `export KEY=value`, `mkdir [-p]`, `touch`, `find [path] [-name pattern]`, `history`, `help`, `clear`, `exit`, `logout`, `ps aux`, `uptime`, `free -m`, `df -h`.

This is a subset, not a POSIX shell. Pipes, redirection, command substitution, arbitrary scripts, downloads, SSH forwarding, SFTP, and host execution are unavailable. The `/root` directory is inaccessible; virtual file creation is limited to `/home/demo` and `/tmp`. Backspace, Ctrl+C and Ctrl+D are supported; arrow-key history and interactive programs are not.

Decoy locations: `/opt/atlas/.env` and `/home/demo/.aws/credentials`. Exploring the configured directory or reading the target creates the decoy. Values are explicitly fictional and use `.invalid` domains. The bait generator is deterministic/template-based, not an LLM credential generator.

## Configuration

Set environment variables before starting the services:

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_MODEL` | `qwen3:4b` | Exact installed Ollama model tag |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Trusted local inference endpoint |
| `OLLAMA_TIMEOUT` | `20` | HTTP timeout in seconds |
| `HONEYTRAP_HOST` | `127.0.0.1` | SSH bind address; retain loopback for local demos |
| `HONEYTRAP_PORT` | `2222` | SSH port |
| `HONEYTRAP_PASSWORD` | `demo123` | Demo account password |
| `HONEYTRAP_DATA` | project `data/` | Database and generated host key |

Passwords from authentication attempts are never persisted. The database stores command text and output, so enter only demonstration data. The dashboard has no application authentication and is bound to loopback. Session state is temporary; transcripts persist across restarts. Interrupted sessions are marked on the next server startup. Use only one SSH server process per data directory.

## Docker deployment

Docker Desktop must be running. Stop local services first to free ports 2222 and 8501:

```bash
docker compose up --build -d
docker compose logs -f
# Stop containers and retain captured events:
docker compose down
```

The same SSH command and dashboard URL apply. Docker uses its own persistent `events` volume and SSH host key, separate from local mode. Avoid confusing SSH host-key warnings when switching modes: use a separate known-hosts file, for example `ssh -o UserKnownHostsFile=~/.ssh/honeytrap_docker_known_hosts demo@127.0.0.1 -p 2222`.

The SSH service runs as an unprivileged user on an internal network with no external default route, read-only root filesystem, dropped capabilities, process/memory/CPU limits, and a writable event volume. A small gateway allows only `/api/chat` and `/api/tags` to the host's Ollama service. That gateway also proxies loopback-published SSH and dashboard traffic into the internal network. Its model API listener is not published. Docker Desktop must be able to reach Ollama via `host.docker.internal`; if it cannot, inference falls back and the reason appears in Performance. The dashboard is on the internal network and is reached through the gateway. Docker SSH client IPs reflect the gateway, so use local mode to demonstrate direct client-IP capture. These are containment measures, not a production security guarantee.

To run Docker beside local mode, choose alternate published ports:

```bash
SSH_BIND_PORT=2223 DASHBOARD_BIND_PORT=8502 docker compose up -d
```

Then use port 2223 and http://127.0.0.1:8502. The dashboard's SSH hint assumes the default port.

## Verification

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

The suite covers state continuity, session isolation, decoy hashes and audit events, host-file isolation, rejected execution syntax, inference caching and malformed/timeout fallback, empty/populated dashboards, real SSH shell and exec sessions, rejected forwarding, and failed authentication without password storage. Tests use temporary databases. SSH tests require permission to bind loopback sockets.

The report's research targets (100-command coverage, 50-script threat precision, engagement improvements, resource targets, and sub-1.5-second AI latency) are not established by this prototype. The dashboard reports actual observations; latency is command-processing time before database persistence and SSH delivery, not full network round-trip time. Cached and rule-based responses are much faster than initial inference. Full Internet exposure and production operation are outside this demonstration's scope.


## Troubleshooting

| Symptom | What to check |
|---|---|
| SSH connection refused | Start `./scripts/start.sh`; check that you are using port 2222. |
| Address already in use | An existing instance may already be running. Stop that instance before launching another, or configure different ports. |
| Ollama unavailable | Open Ollama or run `ollama serve`, run `ollama list`, and confirm `qwen3:4b` is installed. |
| First AI response is slow | Loading and inference can take several seconds. Check Performance for the measured time and response source. |
| Response marked `fallback` | Read the reason in Performance. The terminal continues working when inference is unavailable or output validation fails. |
| Dashboard shows an earlier session | Choose the latest connection in **Inspect a session**; views refresh about every three seconds. |
| SSH host-key warning after switching local/Docker mode | These modes use separate generated host keys. Use the separate known-hosts file shown in the Docker instructions and verify the destination is your local prototype. |
| Docker cannot reach Ollama | Confirm Docker Desktop and host Ollama are running; inspect `docker compose logs` and the dashboard's fallback reason. |

## Project data and validation

The application creates `data/` on first startup for its SQLite event database and SSH host key. This folder, virtual environments, local configuration secrets, and generated logs are excluded from Git. Every new installation generates its own host key and begins with an empty event database. Docker keeps its data in a separate named volume.

See [`VALIDATION.md`](VALIDATION.md) for the original local test results and measured demonstration timings. Those observations are historical results, not a performance guarantee for another machine.
