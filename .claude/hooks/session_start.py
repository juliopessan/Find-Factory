#!/usr/bin/env python3
"""SessionStart: devolve ao modelo o estado do quadro, gates pendentes e integridade da trilha.
Assim uma sessao retomada sabe onde parou, sem depender de memoria da conversa."""
import json
import sys

from _common import read_input


def main():
    read_input()
    try:
        import factory as F
        board = F.board_data()
        cards = F.all_cards()
        lines = ["[Find Factory] Estado do quadro: " + ", ".join(f"{c} {len(v)}" for c, v in board.items())]
        for c in cards:
            pend = [g for g, s in c["gates"].items() if s == "suspended"]
            if pend and c["column"] not in ("done", "blocked"):
                lines.append(f"- {c['id']} ({c['column']}) AGUARDA decisao humana no gate: {', '.join(pend)}")
            if c["column"] == "blocked":
                lines.append(f"- {c['id']} BLOQUEADO: {c['blocked_reason']}")
            if c.get("attempts"):
                lines.append(f"- {c['id']} retentativas: {c['attempts']}/{F.MAX_ATTEMPTS}")
        v = F.verify_trail()
        if not v["ok"]:
            lines.append(f"- ALERTA: trilha adulterada na linha {v['broken_at']} ({v['reason']})")
        ctx = "\n".join(lines)
    except Exception as e:  # nunca derruba a sessao por causa do hook
        ctx = f"[Find Factory] estado indisponivel: {e}"
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": ctx}}))


if __name__ == "__main__":
    main()
    sys.exit(0)
