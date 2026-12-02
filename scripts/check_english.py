#!/usr/bin/env python3
"""English-only guard: fail if code, docs, Kiro files or bundled demo text contain CJK characters.

Chinese place names must be transliterated at load time; unavoidable literals use \\u escapes.
Usage: python3 scripts/check_english.py [paths...]   (default: whole repository)
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ["src", "app", "tests", "scripts", ".kiro", "docs", "data/demo", "README.md", "pyproject.toml", ".streamlit"]
TEXT = {".py", ".md", ".toml", ".json", ".geojson", ".txt", ".yml", ".yaml", ".cfg", ".csv", ".hook"}
SKIP_DIRS = {".venv", "cache", "runs", "__pycache__", ".git", ".hypothesis", ".pytest_cache"}
CJK = re.compile("[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")


def files(paths):
    for p in paths:
        p = (ROOT / p) if not Path(p).is_absolute() else Path(p)
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and f.suffix in TEXT and not SKIP_DIRS.intersection(f.relative_to(ROOT).parts):
                    yield f


def main(argv):
    hits = []
    for f in files(argv or SCAN):
        try:
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                m = CJK.search(line)
                if m:
                    hits.append(f"{f.relative_to(ROOT)}:{n}:{m.start() + 1}: {line.strip()[:90]}")
        except UnicodeDecodeError:
            continue
    if hits:
        print("Non-English (CJK) text found. Translate it or use \\u escapes:", file=sys.stderr)
        print("\n".join(hits[:50]), file=sys.stderr)
        return 1
    print("English-only check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
