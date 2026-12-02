#!/usr/bin/env python3
"""Find Factory - quadro, trilha e gates deterministicos.

Os agentes decidem; este script GARANTE as regras. Ele nunca executa shell,
build ou suite de testes do produto: so le e grava estado em factory/.
Somente biblioteca padrao. Estado em $FACTORY_HOME (padrao: pasta deste arquivo).
"""
import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover (Windows)
    fcntl = None

ROOT = Path(os.environ.get("FACTORY_HOME") or Path(__file__).resolve().parent)
CARDS = ROOT / "cards"
SPECS = ROOT / "specs"
REPORTS = ROOT / "reports"
TRAIL = ROOT / "trail.jsonl"
DISPATCH = ROOT / "dispatch.jsonl"
LOCK = ROOT / ".lock"

COLUMNS = ["backlog", "ready", "build", "qa", "review", "blocked", "done"]
GATES = ["implementation", "merge", "release"]
OWNERS = {"frontend", "backend", "integrations", "docs"}
STATUSES = {"PASS", "FAIL", "NOT_RUN"}
KINDS = {"read", "ci", "observed", "operator"}
EXECUTED_KINDS = {"ci", "observed"}  # unicas que contam como execucao observada
ROLES = {"chief-of-staff", "architect", "frontend", "backend", "integrations",
         "qa", "security", "docs", "builder", "pr-review"}
# tipos de evidencia que cada papel pode declarar como PASS (FAIL e NOT_RUN sempre valem)
ROLE_PASS_KINDS = {"qa": {"read", "ci"}, "security": {"read"}, "pr-review": {"read", "ci"},
                   "integrations": {"observed"}, "chief-of-staff": {"read", "ci", "observed", "operator"}}
FORBIDDEN_WRITE = (".git/", ".claude/", "factory/", ".mcp.json")
MAX_WAVE = 5
MAX_ATTEMPTS = 2

SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:password|senha|secret|token|api[_-]?key)\s*[:=]\s*\S+)"
)
FORCE_PUSH_RE = re.compile(r"(force[- ]?push|push\s+(-f|--force)|--force-with-lease|reescrever hist)", re.I)


class FactoryError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextlib.contextmanager
def locked():
    """Lock exclusivo do estado (varios agentes em paralelo escrevem via CLI/MCP)."""
    ROOT.mkdir(parents=True, exist_ok=True)
    if fcntl is None:
        yield
        return
    with LOCK.open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


# ------------------------------------------------------------------ trilha
def _digest(prev, core):
    return hashlib.sha256((prev + json.dumps(core, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()


def _trail_lines():
    if not TRAIL.exists():
        return []
    return [l for l in TRAIL.read_text(encoding="utf-8").splitlines() if l.strip()]


def trail(card_id, actor, event, detail=""):
    """Append-only e encadeada por hash: alterar uma linha antiga quebra verify_trail."""
    TRAIL.parent.mkdir(parents=True, exist_ok=True)
    lines = _trail_lines()
    prev = json.loads(lines[-1]).get("hash", "") if lines else ""
    core = {"ts": now(), "card": card_id, "actor": actor, "event": event, "detail": detail}
    entry = dict(core, prev=prev, hash=_digest(prev, core))
    with TRAIL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def verify_trail():
    prev, chained, legacy = "", 0, 0
    for i, line in enumerate(_trail_lines(), 1):
        e = json.loads(line)
        if "hash" not in e:
            if chained:
                return {"ok": False, "broken_at": i, "reason": "linha sem hash apos trecho encadeado"}
            legacy += 1
            continue
        core = {k: v for k, v in e.items() if k not in ("prev", "hash")}
        if e.get("prev") != prev or e["hash"] != _digest(prev, core):
            return {"ok": False, "broken_at": i, "reason": "hash nao confere (linha alterada, removida ou reordenada)"}
        prev, chained = e["hash"], chained + 1
    return {"ok": True, "chained": chained, "legacy_unchained": legacy}


# ------------------------------------------------------------------- cards
def card_path(card_id):
    return CARDS / f"{card_id}.json"


def load(card_id):
    p = card_path(card_id)
    if not p.exists():
        raise FactoryError(f"card {card_id} nao existe")
    return json.loads(p.read_text(encoding="utf-8"))


def save(card):
    CARDS.mkdir(parents=True, exist_ok=True)
    tmp = card_path(card["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, card_path(card["id"]))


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
    return re.sub(r"^(\./)+", "", path.strip()).rstrip("/") + "/"


def overlaps(a, b):
    a, b = norm(a), norm(b)
    return a.startswith(b) or b.startswith(a)


def scope_violations(card, paths):
    """Caminhos fora das fatias do card, ou em areas sempre proibidas (factory/, .claude/, .git/)."""
    allowed = [norm(p) for s in card["slices"] for p in s["paths"]]
    bad = []
    for p in paths:
        n = norm(p)
        if n.startswith(("/", "../")) or ".." in n.split("/"):
            bad.append(f"{p} (caminho absoluto ou com ..)")
        elif any(n.startswith(f) for f in FORBIDDEN_WRITE):
            bad.append(f"{p} (area proibida)")
        elif not any(n.startswith(a) for a in allowed):
            bad.append(f"{p} (fora das fatias)")
    return bad


def effective(card):
    """Ultima evidencia de cada checagem (uma nova substitui a antiga: FAIL corrigido deixa de pesar)."""
    return {e["check"]: e for e in card["evidence"]}.values()


def outcome(c):
    ev = list(effective(c))
    if any(e["status"] == "FAIL" for e in ev):
        return "reprovado"
    executed = any(e["status"] == "PASS" and e.get("kind") in EXECUTED_KINDS for e in ev)
    pending = any(e["status"] == "NOT_RUN" for e in ev)
    return "aceito" if executed and not pending else "aceito-com-ressalvas"


def add_evidence(c, check, status, note="", ref="", kind="read", actor="chief-of-staff"):
    if status not in STATUSES:
        raise FactoryError("status deve ser PASS, FAIL ou NOT_RUN")
    if kind not in KINDS:
        raise FactoryError(f"kind invalido: {kind} (use {sorted(KINDS)})")
    if status == "PASS" and not ref:
        raise FactoryError("PASS exige --ref (evidencia observada, ex.: URL do CI ou commit)")
    if kind in EXECUTED_KINDS and status == "PASS" and not re.match(r"https?://", ref):
        raise FactoryError(f"kind={kind} exige ref em URL (CI/execucao observavel)")
    if check == "product-tests" and status == "PASS" and kind not in EXECUTED_KINDS:
        status = "NOT_RUN"  # leitura ou operador nao transformam NOT_RUN em PASS
        note = (note + " [rebaixado: so ci/observed provam execucao]").strip()
    c["evidence"].append({"check": check, "status": status, "kind": kind, "note": note,
                          "ref": ref, "by": actor, "ts": now()})
    trail(c["id"], actor, "evidence", f"{check}={status}/{kind}")
    return status


# --------------------------------------------------------- relatorio de agente
def ingest(card_id, report, actor=None):
    """Registra um relatorio estruturado (docs/specs/agent-report.schema.json)."""
    c = load(card_id)
    role = report.get("role")
    if role not in ROLES:
        raise FactoryError(f"role invalido: {role}")
    if report.get("card") not in (None, card_id):
        raise FactoryError("relatorio de outro card")
    actor = actor or role
    recorded, violations = [], []
    for ch in report.get("checks", []):
        status, kind = ch.get("status"), ch.get("kind", "read")
        if status == "PASS" and kind not in ROLE_PASS_KINDS.get(role, set()):
            raise FactoryError(f"{role} nao pode declarar PASS com kind={kind}")
        recorded.append({"check": ch["check"], "status": add_evidence(
            c, ch["check"], status, ch.get("note", ""), ch.get("ref", ""), kind, actor)})
    for f in report.get("findings", []):
        trail(card_id, actor, "finding", f'[{f.get("severity", "info")}] {f.get("where", "")} {f.get("text", "")}'.strip())
    files = report.get("files_changed")
    if files is not None:
        if role != "builder":
            raise FactoryError("files_changed so vale para o builder")
        violations = scope_violations(c, files)
        if violations:
            add_evidence(c, "escopo-do-builder", "FAIL", "; ".join(violations), "", "read", actor)
        else:
            trail(card_id, actor, "scope_ok", f"{len(files)} arquivo(s) dentro das fatias")
    save(c)
    return {"recorded": recorded, "scope_violations": violations}


# ---------------------------------------------------------------- comandos
def cmd_open(a):
    if a.actor != "chief-of-staff":
        raise FactoryError("somente o chief-of-staff abre card")
    card = {"id": next_id(), "title": a.title, "request": a.request,
            "criteria": a.criterion or [], "column": "backlog", "slices": [],
            "gates": {g: "pending" for g in GATES}, "evidence": [], "attempts": 0,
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
        if a.by.strip().lower() in ROLES:
            raise FactoryError("gate so e decidido por humano; agente nao pode aprovar nem recusar")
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
    for sl in slices:
        for p in sl["paths"]:
            if norm(p).startswith(FORBIDDEN_WRITE):
                raise FactoryError(f"fatia aponta para area proibida: {p}")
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
    status = add_evidence(c, a.check, a.status, a.note or "", a.ref or "", a.kind, a.actor)
    save(c)
    print(status)


def cmd_ingest(a):
    if a.json:
        raw = a.json
    elif a.file == "-":
        raw = sys.stdin.read()
    else:
        raw = Path(a.file).read_text(encoding="utf-8")
    try:
        report = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FactoryError(f"relatorio nao e JSON valido: {e}")
    print(json.dumps(ingest(a.id, report, a.actor if a.actor != "chief-of-staff" else None), ensure_ascii=False))


def cmd_scope_check(a):
    c = load(a.id)
    paths = [l.strip() for l in sys.stdin.read().splitlines() if l.strip()] if a.paths == ["-"] else a.paths
    bad = scope_violations(c, paths)
    if bad:
        for b in bad:
            print(f"FORA DO ESCOPO: {b}", file=sys.stderr)
        raise FactoryError(f"{len(bad)} violacao(oes) de escopo")
    print(f"ok: {len(paths)} caminho(s) dentro das fatias de {a.id}")


def cmd_rework(a):
    c = load(a.id)
    if c["column"] not in ("qa", "review"):
        raise FactoryError("rework so volta card de qa/review para build")
    c["attempts"] = c.get("attempts", 0) + 1
    if c["attempts"] > MAX_ATTEMPTS:
        print(block(c, a.actor, f"limite de {MAX_ATTEMPTS} retentativas excedido: {a.reason}"))
        return
    c["column"] = "build"
    save(c)
    trail(a.id, a.actor, "rework", f"tentativa {c['attempts']}/{MAX_ATTEMPTS}: {a.reason}")
    print(f"build (tentativa {c['attempts']}/{MAX_ATTEMPTS})")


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
        raise FactoryError(f"transicao {src}->{dst} nao permitida (use triage/gate/plan/rework)")
    if dst == "build":
        if c["gates"]["implementation"] != "approved":
            raise FactoryError("build exige gate implementation aprovado")
        if not c["slices"]:
            raise FactoryError("build exige plano com fatias")
    if dst == "review" and not c["evidence"]:
        raise FactoryError("review exige evidencia registrada (use evidence/ingest)")
    if dst == "done":
        if c["gates"]["merge"] != "approved" or c["gates"]["release"] != "approved":
            raise FactoryError("done exige gates merge e release aprovados")
        if not c["delivery"]:
            raise FactoryError("done exige entrega registrada")
        c["outcome"] = outcome(c)
        if c["outcome"] == "reprovado":
            raise FactoryError("ha evidencia FAIL vigente: use rework ou bloqueie o card")
    c["column"] = dst
    save(c)
    trail(a.id, a.actor, "moved", f"{src}->{dst}")
    print(dst)


def compute_wave():
    chosen, used = [], []
    for c in all_cards():
        if c["column"] != "ready" or c["gates"]["implementation"] != "approved":
            continue
        paths = [p for s in c["slices"] for p in s["paths"]]
        if not paths or any(overlaps(p, u) for p in paths for u in used):
            continue
        chosen.append({"id": c["id"], "title": c["title"], "slices": c["slices"]})
        used += paths
        if len(chosen) == MAX_WAVE:
            break
    return chosen


def cmd_wave(a):
    chosen = compute_wave()
    trail("-", a.actor, "wave", ",".join(c["id"] for c in chosen) or "vazia")
    print(json.dumps(chosen, ensure_ascii=False, indent=2) if a.json else "\n".join(c["id"] for c in chosen))


def board_data():
    cards = all_cards()
    return {col: [{"id": c["id"], "title": c["title"], "gates": c["gates"], "attempts": c.get("attempts", 0)}
                  for c in cards if c["column"] == col] for col in COLUMNS}


def cmd_board(a):
    data = board_data()
    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    for col in COLUMNS:
        print(f"## {col} ({len(data[col])})")
        for c in data[col]:
            print(f'  - {c["id"]} {c["title"]}')


def cmd_show(a):
    print(json.dumps(load(a.id), ensure_ascii=False, indent=2))


def cmd_verify_trail(a):
    r = verify_trail()
    print(json.dumps(r, ensure_ascii=False))
    if not r["ok"]:
        raise FactoryError("trilha adulterada")


def dispatch_stats():
    ev = [json.loads(l) for l in DISPATCH.read_text(encoding="utf-8").splitlines() if l.strip()] if DISPATCH.exists() else []
    live, peak, starts, durs, by = 0, 0, {}, [], {}
    for e in sorted(ev, key=lambda x: x["ts"]):
        if e["event"] == "start":
            live += 1
            peak = max(peak, live)
            starts[e.get("agent_id")] = e["ts"]
            by[e.get("agent_type", "?")] = by.get(e.get("agent_type", "?"), 0) + 1
        elif e["event"] == "stop":
            live = max(0, live - 1)
            s = starts.pop(e.get("agent_id"), None)
            if s:
                durs.append((datetime.fromisoformat(e["ts"]) - datetime.fromisoformat(s)).total_seconds())
    return {"dispatches": sum(by.values()), "by_agent": by, "peak_parallel": peak,
            "avg_seconds": round(sum(durs) / len(durs), 1) if durs else None}


def cmd_stats(a):
    cards = all_cards()
    print(json.dumps({"cards": {col: sum(c["column"] == col for c in cards) for col in COLUMNS},
                      "dispatch": dispatch_stats(), "trail": verify_trail()}, ensure_ascii=False, indent=2))


def cmd_report(a):
    c = load(a.id)
    log = [e for e in map(json.loads, _trail_lines()) if e["card"] == a.id]
    L = [f'# Relatorio {c["id"]} - {c["title"]}', "", "## Contexto", c["request"], "",
         "## Criterios", *[f"- {x}" for x in c["criteria"]], "", "## Donos",
         *[f'- {s["owner"]}: {", ".join(s["paths"])}' for s in c["slices"]], "", "## Evidencia"]
    L += [f'- {e["check"]}: **{e["status"]}** ({e.get("kind", "read")}) {e["note"]} {e["ref"]}'.rstrip()
          for e in c["evidence"]] or ["- (nenhuma)"]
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


READ_ONLY = {"board", "show", "scope-check", "verify-trail", "stats"}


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
        (("--note",), {}), (("--ref",), {}), (("--kind",), {"default": "read"}))
    add("ingest", cmd_ingest, idarg, (("--file",), {"default": "-"}), (("--json",), {}))
    add("scope-check", cmd_scope_check, idarg, (("paths",), {"nargs": "+"}))
    add("rework", cmd_rework, idarg, (("--reason",), {"required": True}))
    add("delivery", cmd_delivery, idarg, (("--kind",), {"required": True}), (("--url",), {"required": True}))
    add("move", cmd_move, idarg, (("column",), {}))
    add("wave", cmd_wave, (("--json",), {"action": "store_true"}))
    add("board", cmd_board, (("--json",), {"action": "store_true"}))
    add("show", cmd_show, idarg)
    add("verify-trail", cmd_verify_trail)
    add("stats", cmd_stats)
    add("report", cmd_report, idarg)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    try:
        with locked():
            a.fn(a)
    except FactoryError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
