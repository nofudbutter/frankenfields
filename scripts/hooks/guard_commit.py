#!/usr/bin/env python3
"""PreToolUse hook: before any `git commit`, require the English-only check and the fast tests.

Reads the hook event JSON from stdin. Exit 2 blocks the tool call and sends stderr to the agent.
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
raw = sys.stdin.read()
try:
    event = json.loads(raw or "{}")
except json.JSONDecodeError:
    event = {}
if "git commit" not in json.dumps(event) and "git commit" not in raw:
    sys.exit(0)

checks = [
    ["python3", "scripts/check_english.py"],
    [str(ROOT / ".venv/bin/python"), "-m", "pytest", "-m", "not network", "-q", "-x", "-p", "no:cacheprovider"],
]
for cmd in checks:
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"Commit blocked: `{' '.join(cmd[-6:])}` failed.\n{(r.stdout + r.stderr)[-2500:]}", file=sys.stderr)
        sys.exit(2)
sys.exit(0)
