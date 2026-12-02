"""Utilitarios dos hooks da Find Factory (somente biblioteca padrao)."""
import json
import os
import re
import sys
from pathlib import Path

PROJECT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
FACTORY_DIR = PROJECT / "factory"
sys.path.insert(0, str(FACTORY_DIR))

# Formatos conhecidos de credencial (nao e um scanner completo: e a ultima barreira antes do contexto/trilha).
STRONG_SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}"
    r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{20,}"
    r"|sk-[A-Za-z0-9_-]{20,}|sk_(live|test)_[A-Za-z0-9]{16,}|npm_[A-Za-z0-9]{30,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY( BLOCK)?-----"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)


def factory_home():
    return Path(os.environ["FACTORY_HOME"]) if os.environ.get("FACTORY_HOME") else FACTORY_DIR


def read_input():
    try:
        data = json.load(sys.stdin)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def deny(msg):
    """Bloqueia a chamada: exit 2 + stderr volta como feedback ao modelo."""
    print(f"[Find Factory] BLOQUEADO: {msg}", file=sys.stderr)
    sys.exit(2)
