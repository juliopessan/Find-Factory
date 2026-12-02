"""Utilitarios dos hooks da Find Factory (somente biblioteca padrao)."""
import json
import os
import re
import sys
from pathlib import Path

PROJECT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
FACTORY_DIR = PROJECT / "factory"
sys.path.insert(0, str(FACTORY_DIR))

STRONG_SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)


def factory_home():
    return Path(os.environ["FACTORY_HOME"]) if os.environ.get("FACTORY_HOME") else FACTORY_DIR


def read_input():
    try:
        return json.load(sys.stdin)
    except Exception:
        return {}


def deny(msg):
    """Bloqueia a chamada: exit 2 + stderr volta como feedback ao modelo."""
    print(f"[Find Factory] BLOQUEADO: {msg}", file=sys.stderr)
    sys.exit(2)
