#!/usr/bin/env python3
"""Find Factory - quadro, trilha e gates deterministicos.

Os agentes decidem; este script GARANTE as regras. Ele nunca executa shell,
build ou suite de testes do produto: so le e grava estado em factory/.
Somente biblioteca padrao.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CARDS = ROOT / "cards"
SPECS = ROOT / "specs"
REPORTS = ROOT / "reports"
TRAIL = ROOT / "trail.jsonl"

COLUMNS = ["backlog", "ready", "build", "qa", "review", "blocked", "done"]
GATES = ["implementation", "merge", "release"]
OWNERS = {"frontend", "backend", "integrations", "docs"}
STATUSES = {"PASS", "FAIL", "NOT_RUN"}
MAX_WAVE = 5

SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:password|senha|secret|token|api[_-]?key)\s*[:=]\s*\S+)"
)
FORCE_PUSH_RE = re.compile(r"(force[- ]?push|push\s+(-f|--force)|--force-with-lease|reescrever hist)", re.I)


class FactoryError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def trail(card_id, actor, event, detail=""):
    TRAIL.parent.mkdir(parents=True, exist_ok=True)
    with TRAIL.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now(), "card": card_id, "actor": actor,
                            "event": event, "detail": detail}, ensure_ascii=False) + "\n")


def card_path(card_id):
    return CARDS / f"{card_id}.json"


def load(card_id):
    p = card_path(card_id)
    if not p.exists():
        raise FactoryError(f"card {card_id} nao existe")
    return json.loads(p.read_text(encoding="utf-8"))


def save(card):
    CARDS.mkdir(parents=True, exist_ok=True)
    card_path(card["id"]).write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")


def all_cards():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CARDS.glob("*.json"))]


def next_id():
    nums = [int(c["id"].split("-")[1]) for c in all_cards()]
    return f"FF-{(max(nums) + 1) if nums else 1:03d}"


def block(card, actor, reason):
    card["column"] = "blocked"
    card["blocked_reason"] = reason
    save(card)
    trail(card["id"], actor, "blocked", reason)
    return reason


def norm(path):
    return path.strip().lstrip("./").rstrip("/") + "/"


def overlaps(a, b):
    a, b = norm(a), norm(b)
    return a.startswith(b) or b.startswith(a)


# ---------------------------------------------------------------- comandos
def cmd_open(a):
    if a.actor != "chief-of-staff":
        raise FactoryError("somente o chief-of-staff abre card")
    card = {"id": next_id(), "title": a.title, "request": a.request,
            "criteria": a.criterion or [], "column": "backlog", "slices": [],
            "gates": {g: "pending" for g in GATES}, "evidence": [],
            "delivery": [], "outcome": None, "blocked_reason": None, "created": now()}
    save(card)
    trail(card["id"], a.actor, "opened", a.title)
    print(card["id"])


def cmd_triage(a):
    c = load(a.id)
    if c["column"] != "backlog":
        raise FactoryError("triagem so vale para card em backlog")
    text = f'{c["title"]} {c["request"]} ' + " ".join(c["criteria"])
    if SECRET_RE.search(text):
        print(block(c, a.actor, "segredo detectado no pedido"))
    elif FORCE_PUSH_RE.search(text):
        print(block(c, a.actor, "pedido de force-push"))
    elif not [x for x in c["criteria"] if x.strip()]:
        print(block(c, a.actor, "pedido vago: sem criterio observavel"))
    else:
        c["column"] = "ready"
        save(c)
        trail(c["id"], a.actor, "triaged", "ready: criterio observavel presente")
        print("ready")


def cmd_spec(a):
    c = load(a.id)
    if c["column"] != "ready":
        raise FactoryError("especificacao so para card em ready")
    SPECS.mkdir(parents=True, exist_ok=True)
    (SPECS / f"{a.id}.md").write_text(a.text, encoding="utf-8")
    trail(a.id, a.actor, "spec_recorded", f"factory/specs/{a.id}.md")
    print(f"factory/specs/{a.id}.md")


def cmd_gate(a):
    c = load(a.id)
    if a.name not in GATES:
        raise FactoryError(f"gate invalido: {a.name}")
    if a.action == "suspend":
        c["gates"][a.name] = "suspended"
    elif a.action in ("approve", "refuse"):
        if c["gates"][a.name] != "suspended":
            raise FactoryError(f"gate {a.name} nao esta suspenso")
        if not a.by:
            raise FactoryError("approve/refuse exige --by (humano)")
        c["gates"][a.name] = "approved" if a.action == "approve" else "refused"
    save(c)
    trail(a.id, a.by or a.actor, f"gate_{a.name}_{a.action}")
    if c["gates"][a.name] == "refused":
        print(block(c, a.by, f"gate {a.name} recusado"))
    else:
        print(c["gates"][a.name])


def cmd_plan(a):
    c = load(a.id)
    if c["gates"]["implementation"] != "approved":
        raise FactoryError("plano exige gate implementation aprovado")
    slices = []
    for s in a.slice:
        owner, _, paths = s.partition(":")
        if owner not in OWNERS or not paths:
            raise FactoryError(f"fatia invalida '{s}' (use dono:caminho[,caminho])")
        slices.append({"owner": owner, "paths": [p for p in paths.split(",") if p]})
    for i, x in enumerate(slices):
        for y in slices[i + 1:]:
            for p in x["paths"]:
                for q in y["paths"]:
                    if overlaps(p, q):
                        print(block(c, a.actor, f"fatias cobrem o mesmo lugar: {p} x {q}"))
                        return
    c["slices"] = slices
    save(c)
    trail(a.id, a.actor, "planned", json.dumps(slices, ensure_ascii=False))
    print("planned")


def cmd_evidence(a):
    c = load(a.id)
    if a.status not in STATUSES:
        raise FactoryError("status deve ser PASS, FAIL ou NOT_RUN")
    status = a.status
    # a Factory nao executa shell/build/suite: PASS exige referencia observada (ex.: CI)
    if status == "PASS" and not a.ref:
        raise FactoryError("PASS exige --ref (evidencia observada, ex.: URL do CI)")
    if a.check == "product-tests" and not a.ref:
        status = "NOT_RUN"
    c["evidence"].append({"check": a.check, "status": status, "note": a.note or "",
                          "ref": a.ref or "", "by": a.actor, "ts": now()})
    save(c)
    trail(a.id, a.actor, "evidence", f"{a.check}={status}")
    print(status)


def cmd_delivery(a):
    c = load(a.id)
    if c["gates"]["merge"] != "approved":
        raise FactoryError("entrega exige gate merge (acompanhamento) aprovado")
    if a.kind == "merge":
        raise FactoryError("a Factory nao tem endpoint de merge")
    c["delivery"].append({"kind": a.kind, "url": a.url, "ts": now()})
    save(c)
    trail(a.id, a.actor, "delivery", f"{a.kind} {a.url}")
    print(a.kind)


def cmd_move(a):
    c = load(a.id)
    if a.column not in COLUMNS:
        raise FactoryError(f"coluna invalida: {a.column}")
    src, dst = c["column"], a.column
    allowed = {("ready", "build"), ("build", "qa"), ("qa", "review"), ("review", "done")}
    if (src, dst) not in allowed:
        raise FactoryError(f"transicao {src}->{dst} nao permitida (use triage/gate/plan para blocked)")
    if dst == "build":
        if c["gates"]["implementation"] != "approved":
            raise FactoryError("build exige gate implementation aprovado")
        if not c["slices"]:
            raise FactoryError("build exige plano com fatias")
    if dst == "done":
        if c["gates"]["merge"] != "approved" or c["gates"]["release"] != "approved":
            raise FactoryError("done exige gates merge e release aprovados")
        if not c["delivery"]:
            raise FactoryError("done exige entrega registrada")
        c["outcome"] = outcome(c)
    c["column"] = dst
    save(c)
    trail(a.id, a.actor, "moved", f"{src}->{dst}")
    print(dst)


def outcome(c):
    pending = [e for e in c["evidence"] if e["status"] == "NOT_RUN"]
    failed = [e for e in c["evidence"] if e["status"] == "FAIL"]
    if failed:
        return "reprovado"
    return "aceito-com-ressalvas" if pending or not c["evidence"] else "aceito"


def cmd_wave(a):
    chosen, used = [], []
    for c in all_cards():
        if c["column"] != "ready" or c["gates"]["implementation"] != "approved":
            continue
        paths = [p for s in c["slices"] for p in s["paths"]]
        if not paths or any(overlaps(p, u) for p in paths for u in used):
            continue
        chosen.append(c["id"])
        used += paths
        if len(chosen) == MAX_WAVE:
            break
    trail("-", a.actor, "wave", ",".join(chosen) or "vazia")
    print("\n".join(chosen))


def cmd_board(a):
    cards = all_cards()
    for col in COLUMNS:
        ids = [f'{c["id"]} {c["title"]}' for c in cards if c["column"] == col]
        print(f"## {col} ({len(ids)})")
        for i in ids:
            print(f"  - {i}")


def cmd_report(a):
    c = load(a.id)
    log = [json.loads(l) for l in TRAIL.read_text(encoding="utf-8").splitlines() if l.strip()] if TRAIL.exists() else []
    log = [e for e in log if e["card"] == a.id]
    L = [f'# Relatorio {c["id"]} - {c["title"]}', "", "## Contexto", c["request"], "",
         "## Criterios", *[f"- {x}" for x in c["criteria"]], "", "## Donos",
         *[f'- {s["owner"]}: {", ".join(s["paths"])}' for s in c["slices"]], "", "## Evidencia"]
    L += [f'- {e["check"]}: **{e["status"]}** {e["note"]} {e["ref"]}'.rstrip() for e in c["evidence"]] or ["- (nenhuma)"]
    deliveries = [f'- {d["kind"]}: {d["url"]}' for d in c["delivery"]] or ["- (nenhuma)"]
    L += ["", "## Gates", *[f"- {g}: {s}" for g, s in c["gates"].items()], "", "## Entrega",
          *deliveries, "", f'## Desfecho\n{c["outcome"] or c["column"]}']
    if c["outcome"] == "aceito-com-ressalvas":
        L.append("\nRessalva: o release foi aceito; testes do produto continuam com quem opera o repositorio.")
    if c["blocked_reason"]:
        L.append(f'\nBloqueio: {c["blocked_reason"]}')
    L += ["", "## Proximo passo", next_step(c), "", "## Trilha",
          *[f'- {e["ts"]} [{e["actor"]}] {e["event"]} {e["detail"]}'.rstrip() for e in log]]
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"{a.id}.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    trail(a.id, a.actor, "report", str(out.name))
    print(f"factory/reports/{a.id}.md")


def next_step(c):
    if c["column"] == "blocked":
        return "Resolver o bloqueio e reabrir o pedido."
    if c["column"] == "done":
        return "Operador do repositorio roda build e suite do produto (NOT_RUN) e faz o merge manual."
    return "Avancar o ciclo ate o proximo gate."


def build_parser():
    p = argparse.ArgumentParser(prog="factory")
    p.add_argument("--actor", default="chief-of-staff")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, *args):
        s = sub.add_parser(name)
        for flags, kw in args:
            s.add_argument(*flags, **kw)
        s.set_defaults(fn=fn)

    idarg = (("id",), {})
    add("open", cmd_open, (("--title",), {"required": True}), (("--request",), {"required": True}),
        (("--criterion",), {"action": "append"}))
    add("triage", cmd_triage, idarg)
    add("spec", cmd_spec, idarg, (("--text",), {"required": True}))
    add("gate", cmd_gate, idarg, (("name",), {}), (("action",), {"choices": ["suspend", "approve", "refuse"]}),
        (("--by",), {}))
    add("plan", cmd_plan, idarg, (("--slice",), {"action": "append", "required": True}))
    add("evidence", cmd_evidence, idarg, (("--check",), {"required": True}), (("--status",), {"required": True}),
        (("--note",), {}), (("--ref",), {}))
    add("delivery", cmd_delivery, idarg, (("--kind",), {"required": True}), (("--url",), {"required": True}))
    add("move", cmd_move, idarg, (("column",), {}))
    add("wave", cmd_wave)
    add("board", cmd_board)
    add("report", cmd_report, idarg)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        a.fn(a)
    except FactoryError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
