# Prototype validation — 11 December 2026

## Local setup

- Python 3.14; project dependencies installed in `.venv`.
- Ollama 0.40.21; installed model `qwen3:4b` verified through the local API.
- Docker Desktop started; Docker Engine 29.9.3.

## Automated checks

27 tests passed in the final suite run. Tests cover virtual state, session isolation, stable decoys, command rejection, host-file isolation, model output validation/caching/fallback, database exports, Streamlit rendering, interactive SSH, exec channels, forwarding rejection and authentication logging.

## Live local demonstration

Session `8e97d75a` contains 15 commands sent through a real SSH connection. The dashboard was checked in the browser, including transcript, decoy audit and threat evidence views.

| Command | Response source | Processing time |
|---|---|---:|
| `whoami` | rules | 0.13 ms |
| `uname -a` | rules | 0.15 ms |
| `pwd` | rules | 0.12 ms |
| `mkdir investigation` | rules | 0.42 ms |
| `cd investigation` | rules | 0.23 ms |
| `touch notes.txt` | rules | 0.24 ms |
| `ls` | rules | 0.10 ms |
| `cd /opt/atlas` | rules | 0.16 ms |
| `ls -la` | rules | 0.20 ms |
| `cat .env` | rules | 0.21 ms |
| `cat .env` | rules | 0.22 ms |
| `ps aux` | ai | 6187.37 ms |
| `ps aux` | ai-cache | 0.15 ms |
| `uptime` | fallback | 2948.25 ms |
| `exit` | rules | 0.15 ms |

Times measure command processing before SQLite commit and SSH delivery. They are a demonstration sample, not a statistical benchmark. Fallbacks are explicitly recorded; the prototype does not claim the report's sub-1.5-second AI target.

## Docker runtime

- Images built and services launched successfully on temporary local ports 2223/8502.
- SSH `whoami` returned `demo` with exit status 0.
- Dashboard health endpoint returned `ok`.
- Container runs as UID 10001.
- Ollama model discovery and a real `ps aux` AI response succeeded via the restricted gateway.
- Outbound TCP connection to 1.1.1.1:443 failed with no external route.
- Non-allowlisted Ollama `/api/pull` endpoint returned HTTP 403.
- Containers were stopped after verification; images and the event volume remain available.

## Limits

These checks validate the bounded local demonstration. They are not a penetration test or a proof of production containment. Full command coverage, threat precision against a labeled dataset, comparative engagement, and sustained resource measurements remain outside this prototype. The model handles four read-only telemetry commands; filesystem state and bait content are deterministic.
