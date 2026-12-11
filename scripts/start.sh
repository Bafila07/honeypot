#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  echo 'Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt'
  exit 1
fi
.venv/bin/python -m honeytrap.server &
SSH_PID=$!
.venv/bin/python -m streamlit run dashboard.py &
DASH_PID=$!
cleanup() {
  kill "$SSH_PID" "$DASH_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
echo 'Dashboard: http://127.0.0.1:8501 | SSH: ssh demo@127.0.0.1 -p 2222 | Password: demo123'
# Exit and clean up both services if either one stops.
while kill -0 "$SSH_PID" 2>/dev/null && kill -0 "$DASH_PID" 2>/dev/null; do
  sleep 2
done
