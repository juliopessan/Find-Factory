#!/usr/bin/env python3
"""PreToolUse(Write|Edit|MultiEdit|NotebookEdit).

1. Estado da Factory (cards, specs, reports, trilha) nunca e escrito por Write/Edit: so via CLI.
2. Em branch `factory/FF-NNN` o card esta em construcao: so e permitido escrever dentro das
   fatias do card, e so enquanto ele estiver na coluna `build`. Isso aplica por maquina o
   que antes era so instrucao de prompt ("escreva somente nos caminhos da fatia").
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from _common import deny, factory_home, read_input

STATE_NAMES = ("cards", "specs", "reports")
STATE_FILES = ("trail.jsonl", "dispatch.jsonl", ".lock")


def toplevel(start):
    p = Path(start)
    for d in [p, *p.parents]:
        if (d / ".git").exists():
            return d
    return None


def branch_of(top):
    for cmd in (["symbolic-ref", "--short", "HEAD"], ["rev-parse", "--abbrev-ref", "HEAD"]):
        try:
            out = subprocess.run(["git", "-C", str(top), *cmd], capture_output=True, text=True, timeout=5)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except Exception:
            pass
    return ""


def main():
    inp = read_input()
    ti = inp.get("tool_input") or {}
    raw = ti.get("file_path") or ti.get("notebook_path")
    if not raw:
        return
    path = Path(raw)
    if not path.is_absolute():
        path = Path(inp.get("cwd") or ".") / path
    path = Path(os.path.realpath(path))

    home = Path(os.path.realpath(factory_home()))
    if path.parent == home and path.name in STATE_FILES or any(
            home / n in (path, *path.parents) for n in STATE_NAMES):
        deny("estado da Factory so muda via `python3 factory/factory.py` (nunca Write/Edit)")

    top = toplevel(path.parent)
    if top is None:
        return
    m = re.fullmatch(r"factory/(FF-\d+)", branch_of(top))
    if not m:
        return  # branch que nao e de card: sem restricao de escopo
    card_file = home / "cards" / f"{m.group(1)}.json"
    if not card_file.exists():
        deny(f"branch {m.group(0)} sem card correspondente em {card_file}")
    card = json.loads(card_file.read_text(encoding="utf-8"))
    if card["column"] != "build":
        deny(f"{card['id']} esta em '{card['column']}': so se escreve codigo com o card em 'build'")
    import factory as F  # noqa: E402  (modulo da Factory, resolvido via _common)
    rel = os.path.relpath(path, top)
    bad = F.scope_violations(card, [rel])
    if bad:
        allowed = ", ".join(p for s in card["slices"] for p in s["paths"]) or "(nenhuma fatia)"
        deny(f"{bad[0]}. Fatias de {card['id']}: {allowed}")


if __name__ == "__main__":
    main()
    sys.exit(0)
