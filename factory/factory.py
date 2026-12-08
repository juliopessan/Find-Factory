#!/usr/bin/env python3
"""Find Factory - quadro, trilha e gates deterministicos.

Os agentes decidem; este script GARANTE as regras. Ele nunca executa shell,
build ou suite de testes do produto: so le e grava estado em factory/.
Somente biblioteca padrao. Estado em $FACTORY_HOME (padrao: pasta deste arquivo).

Limite estrutural (documentado em docs/specs/factory-spec.md): `--actor` e declarativo.
A identidade real dos agentes vem das `tools` de cada agente e dos hooks do harness;
o gate humano vem da regra `ask` do settings.json. Aqui ficam as regras que nao dependem disso.
"""
import argparse
import contextlib
import hashlib
import hmac
import json
import os
import posixpath
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # macOS/Linux
    msvcrt = None

ROOT = Path(os.environ.get("FACTORY_HOME") or Path(__file__).resolve().parent)
CARDS = ROOT / "cards"
SPECS = ROOT / "specs"
REPORTS = ROOT / "reports"
TRAIL = ROOT / "trail.jsonl"
DISPATCH = ROOT / "dispatch.jsonl"
LOCK = ROOT / ".lock"

COLUMNS = ["backlog", "ready", "build", "qa", "review", "blocked", "done"]
GATES = ["implementation", "merge", "release"]
# colunas em que cada gate pode ser suspenso/decidido
GATE_COLUMNS = {"implementation": {"ready"}, "merge": {"qa", "review"}, "release": {"review"}}
OWNERS = {"frontend", "backend", "integrations", "docs"}
STATUSES = {"PASS", "FAIL", "NOT_RUN"}
KINDS = {"read", "ci", "observed", "operator"}
EXECUTED_KINDS = {"ci", "observed"}  # unicas que contam como execucao observada
DELIVERY_KINDS = {"issue", "workitem", "draft-pr", "comment", "branch"}  # allowlist: nao existe 'merge'
ROLES = {"chief-of-staff", "architect", "frontend", "backend", "integrations",
         "qa", "security", "docs", "builder", "pr-review"}
# tipos de evidencia que cada papel pode declarar como PASS (FAIL e NOT_RUN sempre valem)
ROLE_PASS_KINDS = {"qa": {"read", "ci"}, "security": {"read"}, "pr-review": {"read", "ci"},
                   "integrations": {"observed"}, "docs": {"read"}}
# areas que builder nunca escreve (gate furado via workflow/hook/regras de agente)
FORBIDDEN_WRITE = (".git", ".github", ".claude", "factory", ".mcp.json", "claude.md")
MAX_WAVE = 5
MAX_ATTEMPTS = 2
DEFAULT_CONFIG = {"docs_after_qa": False, "wiki_dir": "openwiki",
                  "review_diff_from_branch": False, "base_branch": "origin/main"}
REPO = Path(__file__).resolve().parent.parent  # raiz do repositorio (git)
DOCS_CHECK = "openwiki-update"

SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:password|senha|secret|token|api[_-]?key)\s*[:=]\s*\S+)"
)
STRONG_SECRET_RE = re.compile(
    r"(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-[A-Za-z0-9]{20,}|xox[bap]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
FORCE_PUSH_RE = re.compile(r"(force[- ]?push|push\s+(-f|--force)|--force-with-lease|reescrever hist)", re.I)
CARD_ID_RE = re.compile(r"FF-\d{3,}")


class FactoryError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config():
    """factory/config.json (versionado). Sem arquivo: docs_after_qa desligado."""
    try:
        data = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    return {**DEFAULT_CONFIG, **{k: v for k, v in data.items() if k in DEFAULT_CONFIG}}


@contextlib.contextmanager
def locked():
    """Lock exclusivo do estado (varios agentes em paralelo escrevem via CLI/MCP)."""
    ROOT.mkdir(parents=True, exist_ok=True)
    if fcntl is None and msvcrt is None:
        raise FactoryError("sem mecanismo de lock (fcntl/msvcrt): recuso escrever o estado sem exclusao mutua")
    with LOCK.open("a+b") as f:
        if fcntl is not None:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:  # Windows: trava 1 byte; LK_LOCK tenta ~10s e levanta OSError, entao repete ate conseguir
            f.seek(0)
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    continue
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(f, fcntl.LOCK_UN)
            else:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


# -------------------------------------------------------------- normalizacao
def slug(text):
    """NFKC + casefold + tudo que nao e letra/numero vira '-': derruba variacoes de caixa/unicode/invisiveis."""
    return re.sub(r"[\W_]+", "-", unicodedata.normalize("NFKC", str(text)).casefold()).strip("-")


def is_human(by):
    """Humano = nome nao vazio que nao se parece com nenhum papel de agente.
    Se FACTORY_HUMANS (lista separada por virgula) estiver definida, vira allowlist."""
    n = slug(by)
    if not n:
        return False
    if any(n == r or n.startswith(r + "-") or n.endswith("-" + r) for r in map(slug, ROLES)):
        return False
    allow = [slug(h) for h in os.environ.get("FACTORY_HUMANS", "").split(",") if slug(h)]
    return n in allow if allow else True


def is_url(ref):
    """URL http(s) com host de verdade (sem espacos, sem 'https://' vazio)."""
    if not isinstance(ref, str) or re.search(r"\s", ref):
        return False
    u = urlparse(ref)
    return u.scheme in ("http", "https") and bool(u.hostname)


# Segmento de rota dinamica do Next.js: [param], [...param] ou [[...param]].
# Colchete fora desse formato continua invalido (pode ser classe de glob).
_NEXT_DYNAMIC_SEGMENT = re.compile(r"\[(\.\.\.)?[a-z][a-z0-9_]*\]|\[\[\.\.\.[a-z][a-z0-9_]*\]\]")


def canon(path):
    """Caminho canonico (posix, casefold, sem '..'/absoluto/glob). None = invalido.
    Colchetes so valem como segmento inteiro de rota dinamica do Next.js (Find-Factory#17)."""
    if not isinstance(path, str):
        return None
    p = unicodedata.normalize("NFKC", path).strip().replace("\\", "/").casefold()
    if not p or p.startswith(("/", "~")) or re.search(r"[*?{}\x00-\x1f:]", p):
        return None
    if ("[" in p or "]" in p) and not all(
        _NEXT_DYNAMIC_SEGMENT.fullmatch(seg) for seg in p.split("/") if "[" in seg or "]" in seg
    ):
        return None
    n = posixpath.normpath(p)
    if n in (".", "") or n == ".." or n.startswith("../") or ".." in n.split("/"):
        return None
    return n


def within(child, parent):
    return child == parent or child.startswith(parent + "/")


def overlaps(a, b):
    ca, cb = canon(a), canon(b)
    if ca is None or cb is None:
        return True  # conservador: caminho invalido nunca e "disjunto"
    return within(ca, cb) or within(cb, ca)


def scope_violations(card, paths, owner=None, not_owner=None):
    """Caminhos fora das fatias do card, ou em areas sempre proibidas.
    owner/not_owner restringem quais fatias valem (builder: nao-docs; docs: so docs)."""
    slices = [s for s in card["slices"] if (owner is None or s["owner"] == owner) and (not_owner is None or s["owner"] != not_owner)]
    allowed = [c for c in (canon(p) for s in slices for p in s["paths"]) if c]
    bad = []
    for p in paths:
        c = canon(p)
        if c is None:
            bad.append(f"{p} (caminho invalido)")
        elif any(within(c, f) for f in FORBIDDEN_WRITE):
            bad.append(f"{p} (area proibida)")
        elif not any(within(c, a) for a in allowed):
            bad.append(f"{p} (fora das fatias)")
    return bad


# ------------------------------------------------------------------ trilha
def _digest(prev, core):
    msg = (prev + json.dumps(core, sort_keys=True, ensure_ascii=False)).encode()
    key = os.environ.get("FACTORY_TRAIL_KEY")
    return hmac.new(key.encode(), msg, hashlib.sha256).hexdigest() if key else hashlib.sha256(msg).hexdigest()


def _trail_lines():
    if not TRAIL.exists():
        return []
    return [l for l in TRAIL.read_text(encoding="utf-8").splitlines() if l.strip()]


def trail(card_id, actor, event, detail=""):
    """Append-only e encadeada por hash (HMAC se FACTORY_TRAIL_KEY): alterar o passado quebra verify_trail."""
    TRAIL.parent.mkdir(parents=True, exist_ok=True)
    lines = _trail_lines()
    try:
        prev = json.loads(lines[-1]).get("hash", "") if lines else ""
    except json.JSONDecodeError:
        raise FactoryError("trilha corrompida: recuse novas escrituras e investigue (verify-trail)")
    core = {"ts": now(), "card": card_id, "actor": actor, "event": event, "detail": detail}
    entry = dict(core, prev=prev, hash=_digest(prev, core))
    with TRAIL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def verify_trail(anchor=None, strict=False):
    """Integridade da cadeia. `anchor` = hash conhecido (guardado fora do alcance dos agentes):
    se sumiu, o historico foi truncado ou reescrito. `strict` proibe linhas sem hash."""
    lines = _trail_lines()
    if not lines:
        if all_cards():
            return {"ok": False, "broken_at": 0, "reason": "trilha ausente/vazia com cards existentes"}
        return {"ok": True, "chained": 0, "legacy_unchained": 0, "head": ""}
    prev, chained, legacy, seen = "", 0, 0, set()
    for i, line in enumerate(lines, 1):
        try:
            e = json.loads(line)
            if not isinstance(e, dict):
                raise ValueError
        except (json.JSONDecodeError, ValueError):
            return {"ok": False, "broken_at": i, "reason": "linha ilegivel (truncada ou com lixo)"}
        if "hash" not in e:
            if chained:
                return {"ok": False, "broken_at": i, "reason": "linha sem hash apos trecho encadeado"}
            legacy += 1
            continue
        core = {k: v for k, v in e.items() if k not in ("prev", "hash")}
        if e.get("prev") != prev or not hmac.compare_digest(str(e["hash"]), _digest(prev, core)):
            return {"ok": False, "broken_at": i, "reason": "hash nao confere (linha alterada, removida ou reordenada)"}
        prev, chained = e["hash"], chained + 1
        seen.add(prev)
    if strict and legacy:
        return {"ok": False, "broken_at": 0, "reason": f"{legacy} linha(s) sem hash (modo strict)"}
    if anchor and anchor not in seen:
        return {"ok": False, "broken_at": 0, "reason": "ancora nao encontrada: historico truncado ou reescrito"}
    return {"ok": True, "chained": chained, "legacy_unchained": legacy, "head": prev}


# ------------------------------------------------------------------- cards
def card_path(card_id):
    return CARDS / f"{card_id}.json"


def load(card_id):
    if not isinstance(card_id, str) or not CARD_ID_RE.fullmatch(card_id):
        raise FactoryError(f"id de card invalido: {card_id!r}")
    p = card_path(card_id)
    if not p.exists():
        raise FactoryError(f"card {card_id} nao existe")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise FactoryError(f"card {card_id} corrompido")


def save(card):
    CARDS.mkdir(parents=True, exist_ok=True)
    tmp = card_path(card["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, card_path(card["id"]))


def all_cards():
    out = []
    for p in sorted(CARDS.glob("*.json")):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            continue  # um card corrompido nao paralisa a Factory (ver corrupt_cards)
    return out


def corrupt_cards():
    bad = []
    for p in sorted(CARDS.glob("*.json")):
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            bad.append(p.stem)
    return bad


def next_id():
    nums = [int(c["id"].split("-")[1]) for c in all_cards()]
    nums += [int(m.group(1)) for l in _trail_lines() for m in [re.search(r'"card": "FF-(\d+)"', l)] if m]
    return f"FF-{(max(nums) + 1) if nums else 1:03d}"


def require_mutable(card):
    if card["column"] == "done":
        raise FactoryError(f"{card['id']} esta em 'done' e e imutavel")


def block(card, actor, reason):
    require_mutable(card)
    card["column"] = "blocked"
    card["blocked_reason"] = reason
    save(card)
    trail(card["id"], actor, "blocked", reason)
    return reason


# --------------------------------------------------------------- evidencia
def check_key(check):
    return slug(check)


def is_product_tests(check):
    k = check_key(check)
    return "product" in k and "test" in k


def effective(card):
    """Ultima evidencia de cada checagem. Um FAIL so e substituido por quem o registrou
    (ou pelo chief-of-staff): outro papel nao apaga a falha de um colega."""
    d = {}
    for e in card["evidence"]:
        k = check_key(e["check"])
        prev = d.get(k)
        if prev and prev["status"] == "FAIL" and e["by"] != prev["by"] and e["by"] != "chief-of-staff":
            continue
        d[k] = e
    return d.values()


def outcome(c):
    ev = list(effective(c))
    if any(e["status"] == "FAIL" for e in ev):
        return "reprovado"
    executed = any(e["status"] == "PASS" and e.get("kind") in EXECUTED_KINDS for e in ev)
    pending = any(e["status"] == "NOT_RUN" for e in ev)
    return "aceito" if executed and not pending else "aceito-com-ressalvas"


def make_evidence(check, status, note="", ref="", kind="read", actor="chief-of-staff"):
    """Valida e monta UMA evidencia (sem efeitos colaterais)."""
    for name, v in (("check", check), ("note", note), ("ref", ref), ("kind", kind), ("status", status)):
        if not isinstance(v, str):
            raise FactoryError(f"{name} deve ser texto")
    check, note, ref = check.strip(), note.strip(), ref.strip()
    if not check:
        raise FactoryError("check vazio")
    if status not in STATUSES:
        raise FactoryError("status deve ser PASS, FAIL ou NOT_RUN")
    if kind not in KINDS:
        raise FactoryError(f"kind invalido: {kind} (use {sorted(KINDS)})")
    if STRONG_SECRET_RE.search(f"{check} {note} {ref}"):
        raise FactoryError("segredo detectado na evidencia")
    if status == "PASS" and not ref:
        raise FactoryError("PASS exige --ref (evidencia observada, ex.: URL do CI ou commit)")
    if kind in EXECUTED_KINDS and status == "PASS" and not is_url(ref):
        raise FactoryError(f"kind={kind} exige ref em URL valida (CI/execucao observavel)")
    if actor != "chief-of-staff" and status == "PASS" and kind not in ROLE_PASS_KINDS.get(actor, set()):
        raise FactoryError(f"{actor} nao pode declarar PASS com kind={kind}")
    if is_product_tests(check) and status == "PASS" and kind not in EXECUTED_KINDS:
        status = "NOT_RUN"  # leitura ou operador nao transformam NOT_RUN em PASS
        note = (note + " [rebaixado: so ci/observed provam execucao]").strip()
    return {"check": check, "status": status, "kind": kind, "note": note, "ref": ref, "by": actor, "ts": now()}


def add_evidence(c, check, status, note="", ref="", kind="read", actor="chief-of-staff"):
    require_mutable(c)
    row = make_evidence(check, status, note, ref, kind, actor)
    c["evidence"].append(row)
    trail(c["id"], actor, "evidence", f"{row['check']}={row['status']}/{kind}")
    return row["status"]


# --------------------------------------------------------- relatorio de agente
def validate_report(card_id, report):
    def need(cond, msg):
        if not cond:
            raise FactoryError(f"relatorio invalido: {msg}")
    need(isinstance(report, dict), "deve ser um objeto JSON")
    role = report.get("role")
    need(isinstance(role, str) and role in ROLES, f"role invalido: {role!r}")
    need(role != "chief-of-staff", "o chief-of-staff nao e fonte de relatorio (ele e o redutor)")
    need(report.get("card") == card_id, f"campo 'card' deve ser {card_id!r}")
    checks = report.get("checks", [])
    need(isinstance(checks, list) and all(isinstance(c, dict) for c in checks), "checks deve ser lista de objetos")
    for c in checks:
        need(isinstance(c.get("check"), str) and isinstance(c.get("status"), str), "check/status devem ser texto")
        need(all(isinstance(c.get(k, ""), str) for k in ("kind", "ref", "note")), "kind/ref/note devem ser texto")
    findings = report.get("findings", [])
    need(isinstance(findings, list) and all(isinstance(f, dict) for f in findings), "findings deve ser lista de objetos")
    need(all(isinstance(f.get(k, ""), str) for f in findings for k in ("severity", "where", "text")),
         "campos de findings devem ser texto")
    reviewed = report.get("files_reviewed")
    need(reviewed is None or (role == "pr-review" and isinstance(reviewed, list)
                              and all(isinstance(x, str) for x in reviewed)),
         "files_reviewed so vale para pr-review (lista de texto)")
    files = report.get("files_changed")
    if role == "builder":
        need(isinstance(files, list) and files and all(isinstance(x, str) for x in files),
             "builder deve declarar files_changed (lista nao vazia de texto)")
    elif role == "docs":
        need(files is None or (isinstance(files, list) and all(isinstance(x, str) for x in files)),
             "files_changed do docs deve ser lista de texto")
    else:
        need(files is None, "files_changed so vale para builder e docs")


_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_WHERE_RE = re.compile(r"^(.+?):(\d+)(?:-(\d+))?$")


def _diff_path(part):
    """'b/x', '"b/x y"' ou 'b/x\t' -> 'x' / 'x y'. None se nao tiver o prefixo b/ (ex.: --no-prefix)."""
    part = part.rstrip("\t")
    if len(part) >= 2 and part[0] == part[-1] == '"':
        part = part[1:-1]
    return part[2:] if part.startswith("b/") else None


def diff_new_ranges(diff):
    """{arquivo: [(ini, fim), ...]} com as linhas do lado NOVO de cada hunk de um diff unificado.
    Arquivo sem hunk (binario, renomeado, removido) entra com lista vazia: conta como coberto.
    Dentro de um hunk as linhas sao consumidas pela CONTAGEM do cabecalho (@@ -a,b +c,d @@): uma linha
    adicionada com texto '++ b/x' (que o diff mostra como '+++ b/x') nao troca o arquivo corrente."""
    files, cur = {}, None
    old_left = new_left = 0
    # split("\n"), nao splitlines(): U+2028, \x0b, \x0c, \x1c-\x1e, \x85 e \r soltos dentro de uma linha do
    # arquivo nao podem virar quebra de linha do diff (dessincroniza a contagem dos hunks).
    for line in diff.split("\n"):
        if old_left > 0 or new_left > 0:
            tag = line[:1]
            if tag == "+":
                new_left -= 1
            elif tag == "-":
                old_left -= 1
            elif tag == "\\":
                pass  # '\ No newline at end of file'
            else:  # contexto (inclusive linha vazia que algum editor cortou)
                old_left -= 1
                new_left -= 1
            continue
        if line.startswith("diff --git "):
            k = max(line.rfind(' b/'), line.rfind(' "b/'))
            cur = _diff_path(line[k + 1:]) if k != -1 else None
            if cur is not None:
                files.setdefault(cur, [])
        elif line.startswith("+++ "):
            rest = line[4:]
            if rest.rstrip("\t") != "/dev/null":
                name = _diff_path(rest)
                if name is not None:
                    cur = name
                    files.setdefault(cur, [])
        elif cur is not None and (h := _HUNK_RE.match(line)):
            old_left = int(h.group(1)) if h.group(1) is not None else 1
            start_new = int(h.group(2))
            new_left = int(h.group(3)) if h.group(3) is not None else 1
            if new_left:
                files[cur].append((start_new, start_new + new_left - 1))
    return files


_REF_RE = re.compile(r"[A-Za-z0-9._/][A-Za-z0-9._/-]*")
MAX_DIFF_BYTES = 20_000_000
SENSITIVE_REVIEW_FILES = ("docs/specs/review-rules.json", "tools/review_rules.py")


def _git(*args, timeout=120):
    try:
        return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as e:
        raise FactoryError(f"review_diff_from_branch: git falhou ({type(e).__name__})")


def review_diff_for(card_id):
    """(diff, nomes) de base...factory/<id>, derivados do git (nunca de texto livre do chamador).
    base_branch e id sao validados e resolvidos para SHA antes de ir ao git (nada vira opcao)."""
    if not isinstance(card_id, str) or not CARD_ID_RE.fullmatch(card_id):
        raise FactoryError(f"id de card invalido: {card_id!r}")
    base = config()["base_branch"]
    if not isinstance(base, str) or not _REF_RE.fullmatch(base) or ".." in base:
        raise FactoryError(f"base_branch invalido (so letras, digitos, . _ / -, sem '-' inicial nem '..'): {base!r}")

    def sha(name):
        # refs explicitas: uma tag homonima ("factory/FF-001") nao pode ganhar da branch
        for ns in ("refs/heads/", "refs/remotes/"):
            r = _git("rev-parse", "--verify", "--quiet", ns + name + "^{commit}", timeout=30)
            if r.returncode == 0:
                return r.stdout.decode().strip()
        return None

    b = sha(base)
    h = sha(f"factory/{card_id}") or sha(f"origin/factory/{card_id}")
    if not b or not h:
        raise FactoryError(f"review_diff_from_branch: ref ausente ({base} / factory/{card_id})")
    span = f"{b}...{h}"
    d = _git("-c", "core.quotepath=false", "-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false",
             "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
             "--src-prefix=a/", "--dst-prefix=b/", "--submodule=short", span)
    n = _git("diff", "--name-only", "-z", "--no-ext-diff", "--no-renames", span)
    if d.returncode or n.returncode:
        raise FactoryError(f"review_diff_from_branch: git diff falhou em {base}...factory/{card_id}")
    if len(d.stdout) > MAX_DIFF_BYTES:
        raise FactoryError(f"review_diff_from_branch: diff maior que {MAX_DIFF_BYTES} bytes")
    names = {x.decode("utf-8", "surrogateescape") for x in n.stdout.split(b"\0") if x}
    return d.stdout.decode("utf-8", "surrogateescape"), names


def check_review_against_diff(report, diff, names=None):
    """Cobertura e posicao de um relatorio de pr-review contra o diff (FF-002). Levanta FactoryError.
    `names` (conjunto de `git diff --name-only -z`) confere o parser: se divergir, recusa."""
    ranges = diff_new_ranges(diff)
    if not ranges:
        raise FactoryError("relatorio invalido: diff vazio ou sem arquivos reconhecidos (cabecalhos a/ b/)")
    if names is not None and set(ranges) != set(names):
        dif = sorted(set(ranges) ^ set(names))[:5]
        raise FactoryError("relatorio invalido: os arquivos lidos do diff divergem de 'git diff --name-only' "
                           f"(parser dessincronizado ou nome nao suportado): {', '.join(dif)}")
    norm = lambda p: p[2:] if p.startswith("./") else p  # noqa: E731
    reviewed = report.get("files_reviewed")
    if reviewed is None:
        raise FactoryError("relatorio invalido: pr-review deve declarar files_reviewed quando ha diff")
    missing = sorted(set(ranges) - {norm(x) for x in reviewed})
    if missing:
        raise FactoryError(f"relatorio invalido: files_reviewed nao cobre o diff (faltam: {', '.join(missing)})")
    for sensitive in sorted(p for p in ranges if p in SENSITIVE_REVIEW_FILES or p.startswith("tools/")):
        # o PR altera o proprio arquivo/codigo das regras de revisao: achado medium (ou pior) obrigatorio
        if not any(f.get("severity") in ("medium", "high", "blocker", "critical")
                   and (_WHERE_RE.match(f.get("where", "")) or [None, ""])[1] == sensitive
                   for f in report.get("findings", [])):
            raise FactoryError(f"relatorio invalido: o diff altera {sensitive}; registre um achado medium (ou maior) "
                               f"com where '{sensitive}:<linha>' (o PR altera as proprias regras de revisao)")
    for f in report.get("findings", []):
        where = f.get("where", "")
        if not where:
            continue  # achado geral, sem localizacao
        m = _WHERE_RE.match(where)
        if not m:
            raise FactoryError(f"relatorio invalido: where deve ser 'arquivo:linha' (ou vazio): {where!r}")
        path, lo = norm(m.group(1)), int(m.group(2))
        hi = int(m.group(3) or lo)
        if path not in ranges:
            raise FactoryError(f"relatorio invalido: achado aponta para arquivo fora do diff: {where}")
        if not any(a <= lo and hi <= b for a, b in ranges[path]):
            raise FactoryError(f"relatorio invalido: achado aponta para linha fora dos hunks do diff: {where}")


def ingest(card_id, report, actor=None, diff=None):
    """Registra um relatorio estruturado (docs/specs/agent-report.schema.json). ATOMICO:
    valida tudo antes de gravar qualquer coisa. Com `diff` (texto unificado), pr-review tambem
    precisa cobrir todos os arquivos do diff e citar so linhas dentro dos hunks (FF-002)."""
    validate_report(card_id, report)
    if report["role"] == "pr-review":
        names = None
        if config()["review_diff_from_branch"]:
            diff, names = review_diff_for(card_id)  # o diff do chamador (texto livre) e ignorado
        elif ROOT.resolve() == (REPO / "factory").resolve():
            # fail-closed: config sumiu/invalido ou a chave foi desligada no repositorio de producao
            raise FactoryError("pr-review exige review_diff_from_branch=true em factory/config.json "
                               "(config ausente ou invalido volta ao diff de texto livre)")
        if diff is not None:
            check_review_against_diff(report, diff, names)
    c = load(card_id)
    require_mutable(c)
    role = report["role"]
    actor = actor or role
    if role == "docs" and config()["docs_after_qa"] and c["column"] != "qa":
        raise FactoryError("docs atua apos o QA: o card deve estar em 'qa' (docs_after_qa)")
    rows = [make_evidence(ch["check"], ch["status"], ch.get("note", ""), ch.get("ref", ""),
                          ch.get("kind", "read"), role) for ch in report.get("checks", [])]
    files = report.get("files_changed")
    violations = []
    if role == "builder":
        violations = scope_violations(c, files, not_owner="docs")
    elif role == "docs" and files:
        violations = scope_violations(c, files, owner="docs")
    if violations:
        rows.append(make_evidence(f"escopo-do-{role}", "FAIL", "; ".join(violations), "", "read", role))
    # fase 2: tudo valido -> grava
    c["evidence"].extend(rows)
    save(c)
    for r in rows:
        trail(card_id, actor, "evidence", f"{r['check']}={r['status']}/{r['kind']}")
    for f in report.get("findings", []):
        trail(card_id, actor, "finding", f'[{f.get("severity", "info")}] {f.get("where", "")} {f.get("text", "")}'.strip())
    if files and not violations:
        trail(card_id, actor, "scope_ok", f"{len(files)} arquivo(s) dentro das fatias de {role}")
    return {"recorded": [{"check": r["check"], "status": r["status"]} for r in rows], "scope_violations": violations}


# ---------------------------------------------------------------- comandos
def cmd_open(a):
    if a.actor != "chief-of-staff":
        raise FactoryError("somente o chief-of-staff abre card")
    card = {"id": next_id(), "title": a.title, "request": a.request,
            "criteria": a.criterion or [], "column": "backlog", "slices": [],
            "gates": {g: "pending" for g in GATES}, "evidence": [], "attempts": 0,
            "delivery": [], "outcome": None, "blocked_reason": None, "created": now(),
            "issues": sorted({n for n in (a.issue or []) if n > 0}), "followups": []}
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
    if c["column"] not in GATE_COLUMNS[a.name]:
        raise FactoryError(f"gate {a.name} so se aplica a card em {sorted(GATE_COLUMNS[a.name])}, nao '{c['column']}'")
    state = c["gates"][a.name]
    if a.action == "suspend":
        if state != "pending":
            raise FactoryError(f"gate {a.name} ja esta '{state}': so se suspende gate pendente")
        c["gates"][a.name] = "suspended"
    else:
        if state != "suspended":
            raise FactoryError(f"gate {a.name} nao esta suspenso")
        if not a.by or not is_human(a.by):
            raise FactoryError("gate so e decidido por humano identificado (--by); agente nao pode aprovar nem recusar")
        c["gates"][a.name] = "approved" if a.action == "approve" else "refused"
    save(c)
    trail(a.id, a.by or a.actor, f"gate_{a.name}_{a.action}")
    if c["gates"][a.name] == "refused":
        print(block(c, a.by, f"gate {a.name} recusado"))
    else:
        print(c["gates"][a.name])
        if a.name == "release" and c["gates"][a.name] == "approved":
            # merge fora da branch padrao (ex.: develop) nao fecha a issue pelo "Closes #N" do PR
            for n in c.get("issues", []):
                print(f"issue #{n} ligada: feche com comentario citando a entrega (o merge em branch nao padrao nao fecha sozinho)")
            for i, f in enumerate(c.get("followups", []), 1):
                if f["status"] == "open":
                    print(f"followup {i} aberto: {f['text']}")


def cmd_replan(a):
    """Fatia faltando depois do gate 1: o card volta para 'ready' e o gate implementation
    precisa de nova decisao humana. Nada do que ja foi feito no worktree e apagado."""
    c = load(a.id)
    require_mutable(c)
    if c["column"] not in ("build", "qa"):
        raise FactoryError("replan so vale para card em 'build' ou 'qa' (em 'ready' use plan)")
    if not a.reason or not a.reason.strip():
        raise FactoryError("replan exige --reason (o que faltou no plano)")
    src = c["column"]
    c["column"] = "ready"
    c["gates"]["implementation"] = "pending"
    c.setdefault("replans", []).append({"from": src, "reason": a.reason.strip(), "slices": c["slices"], "ts": now()})
    save(c)
    trail(a.id, a.actor, "replan", f"{src}->ready: {a.reason.strip()}")
    print("ready: suspenda e peca de novo o gate implementation, depois rode plan com as fatias completas")


def cmd_plan(a):
    c = load(a.id)
    if c["column"] != "ready":
        raise FactoryError("plano so se define com o card em 'ready' (fatia faltando depois do gate 1: use replan)")
    if c["gates"]["implementation"] != "approved":
        raise FactoryError("plano exige gate implementation aprovado")
    slices = []
    for s in a.slice:
        owner, _, paths = s.partition(":")
        plist = [p.strip() for p in paths.split(",") if p.strip()]
        if owner not in OWNERS or not plist:
            raise FactoryError(f"fatia invalida '{s}' (use dono:caminho[,caminho], ao menos um caminho)")
        for p in plist:
            cp = canon(p)
            if cp is None:
                raise FactoryError(f"caminho invalido na fatia: {p!r} (sem '..', absoluto, glob ou vazio)")
            if any(within(cp, f) for f in FORBIDDEN_WRITE):
                raise FactoryError(f"fatia aponta para area proibida: {p}")
        slices.append({"owner": owner, "paths": plist})
    cfg = config()
    if cfg["docs_after_qa"] and not any(sl["owner"] == "docs" and any(canon(p) == canon(cfg["wiki_dir"]) for p in sl["paths"])
                                         for sl in slices):
        raise FactoryError(f"docs_after_qa: o plano deve incluir a fatia docs:{cfg['wiki_dir']}/ (agente de docs apos o QA)")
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
    try:
        raw = a.json or (sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8"))
        report = json.loads(raw)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        raise FactoryError(f"relatorio ilegivel: {e}")
    try:
        diff = Path(a.diff).read_text(encoding="utf-8") if a.diff else None
    except (OSError, UnicodeDecodeError) as e:
        raise FactoryError(f"diff ilegivel: {e}")
    print(json.dumps(ingest(a.id, report, a.actor if a.actor != "chief-of-staff" else None, diff=diff),
                     ensure_ascii=False))


def cmd_scope_check(a):
    c = load(a.id)
    paths = [l.strip() for l in sys.stdin.read().splitlines() if l.strip()] if a.paths == ["-"] else a.paths
    bad = scope_violations(c, paths, owner=a.owner, not_owner=a.not_owner)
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
    if c["column"] != "review":
        raise FactoryError("entrega so com o card em 'review'")
    if c["gates"]["merge"] != "approved":
        raise FactoryError("entrega exige gate merge (acompanhamento) aprovado")
    kind = slug(a.kind)
    if "merge" in kind or kind not in DELIVERY_KINDS:
        raise FactoryError(f"kind de entrega invalido: {a.kind!r} (permitidos: {sorted(DELIVERY_KINDS)}; a Factory nao tem merge)")
    if not is_url(a.url):
        raise FactoryError("entrega exige URL valida (devolvida pela ferramenta, nunca inventada)")
    c["delivery"].append({"kind": kind, "url": a.url, "ts": now()})
    save(c)
    trail(a.id, a.actor, "delivery", f"{kind} {a.url}")
    print(kind)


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
    if dst == "review":
        docs_gate(c)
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


def cmd_followup(a):
    """Pendencia que o card nao conseguiu verificar (ex.: so no stg, com chave real). Fica no card e
    aparece em `followups`, mesmo depois do 'done', ate alguem marcar como feita."""
    c = load(a.id)
    items = c.setdefault("followups", [])
    if a.add:
        text = a.add.strip()
        if not text:
            raise FactoryError("followup vazio")
        if STRONG_SECRET_RE.search(text):
            raise FactoryError("segredo detectado no followup")
        items.append({"text": text, "status": "open", "ts": now()})
        save(c)
        trail(a.id, a.actor, "followup_add", text[:200])
        print(f"followup {len(items)} aberto")
    elif a.done is not None:
        if not (1 <= a.done <= len(items)) or items[a.done - 1]["status"] != "open":
            raise FactoryError(f"followup {a.done} inexistente ou ja fechado")
        if not a.by or not is_human(a.by):
            raise FactoryError("fechar followup exige humano identificado (--by): e verificacao fora da Factory")
        items[a.done - 1].update({"status": "done", "by": a.by, "closed": now(), "note": (a.note or "").strip()})
        save(c)
        trail(a.id, a.by, "followup_done", f"{a.done}: {items[a.done - 1]['text'][:160]}")
        print(f"followup {a.done} fechado")
    else:
        print(json.dumps(items, ensure_ascii=False, indent=1))


def cmd_followups(a):
    out = [{"card": c["id"], "n": i, "text": f["text"], "column": c["column"]}
           for c in all_cards() for i, f in enumerate(c.get("followups", []), 1) if f["status"] == "open"]
    print(json.dumps(out, ensure_ascii=False, indent=1) if a.json else
          "\n".join(f'{o["card"]} #{o["n"]} ({o["column"]}): {o["text"]}' for o in out) or "nenhum followup aberto")


def cmd_link_issue(a):
    c = load(a.id)
    require_mutable(c)
    issues = c.setdefault("issues", [])
    if a.issue <= 0:
        raise FactoryError("numero de issue invalido")
    if a.issue not in issues:
        issues.append(a.issue)
        save(c)
        trail(a.id, a.actor, "issue_linked", f"#{a.issue}")
    print(" ".join(f"#{n}" for n in issues))


def docs_gate(c):
    """docs_after_qa: o agente de docs (OpenWiki) atua DEPOIS do QA e antes da revisao."""
    if not config()["docs_after_qa"]:
        return
    mine = [e for e in c["evidence"] if e["by"] == "docs" and check_key(e["check"]) == check_key(DOCS_CHECK)]
    if not mine:
        raise FactoryError(f"review exige a atualizacao de docs apos o QA: o agente docs deve registrar o check '{DOCS_CHECK}'")
    qa_ts = max([e["ts"] for e in c["evidence"] if e["by"] in ("qa", "security")] or [""])
    if mine[-1]["ts"] < qa_ts:
        raise FactoryError("o QA/Security rodou depois do agente de docs: rode o docs de novo antes de ir para review")


def compute_wave():
    chosen, used = [], []
    for c in all_cards():
        if c["column"] != "ready" or c["gates"]["implementation"] != "approved":
            continue
        paths = [p for s in c["slices"] if s["owner"] != "docs" for p in s["paths"]]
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
    r = verify_trail(a.anchor, a.strict)
    print(json.dumps(r, ensure_ascii=False))
    if not r["ok"]:
        raise FactoryError("trilha adulterada")


def dispatch_stats():
    ev = []
    if DISPATCH.exists():
        for l in DISPATCH.read_text(encoding="utf-8").splitlines():
            try:
                ev.append(json.loads(l))
            except json.JSONDecodeError:
                continue
    live, peak, starts, durs, by = 0, 0, {}, [], {}
    for e in sorted(ev, key=lambda x: x.get("ts", "")):
        if e.get("event") == "start":
            live += 1
            peak = max(peak, live)
            starts[e.get("agent_id")] = e["ts"]
            by[e.get("agent_type", "?")] = by.get(e.get("agent_type", "?"), 0) + 1
        elif e.get("event") == "stop":
            live = max(0, live - 1)
            s = starts.pop(e.get("agent_id"), None)
            if s:
                durs.append((datetime.fromisoformat(e["ts"]) - datetime.fromisoformat(s)).total_seconds())
    return {"dispatches": sum(by.values()), "by_agent": by, "peak_parallel": peak,
            "avg_seconds": round(sum(durs) / len(durs), 1) if durs else None}


def cmd_stats(a):
    cards = all_cards()
    print(json.dumps({"cards": {col: sum(c["column"] == col for c in cards) for col in COLUMNS},
                      "corrupt_cards": corrupt_cards(), "dispatch": dispatch_stats(),
                      "trail": verify_trail()}, ensure_ascii=False, indent=2))


def cmd_report(a):
    c = load(a.id)
    log = []
    for l in _trail_lines():
        try:
            e = json.loads(l)
        except json.JSONDecodeError:
            continue
        if e.get("card") == a.id:
            log.append(e)
    L = [f'# Relatorio {c["id"]} - {c["title"]}', "", "## Contexto", c["request"], "",
         "## Criterios", *[f"- {x}" for x in c["criteria"]], "", "## Donos",
         *[f'- {s["owner"]}: {", ".join(s["paths"])}' for s in c["slices"]], "", "## Evidencia"]
    L += [f'- {e["check"]}: **{e["status"]}** ({e.get("kind", "read")}) {e["note"]} {e["ref"]}'.rstrip()
          for e in c["evidence"]] or ["- (nenhuma)"]
    deliveries = [f'- {d["kind"]}: {d["url"]}' for d in c["delivery"]] or ["- (nenhuma)"]
    L += ["", "## Gates", *[f"- {g}: {s}" for g, s in c["gates"].items()], "", "## Entrega",
          *deliveries, "", "## Issues", *([f"- #{n}" for n in c.get("issues", [])] or ["- (nenhuma)"]),
          "", "## Pendencias fora da Factory (followups)",
          *([f'- [{"x" if f["status"] == "done" else " "}] {f["text"]}' for f in c.get("followups", [])] or ["- (nenhuma)"]),
          "", f'## Desfecho\n{c["outcome"] or c["column"]}']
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
        (("--criterion",), {"action": "append"}), (("--issue",), {"action": "append", "type": int}))
    add("triage", cmd_triage, idarg)
    add("spec", cmd_spec, idarg, (("--text",), {"required": True}))
    add("gate", cmd_gate, idarg, (("name",), {}), (("action",), {"choices": ["suspend", "approve", "refuse"]}),
        (("--by",), {}))
    add("plan", cmd_plan, idarg, (("--slice",), {"action": "append", "required": True}))
    add("replan", cmd_replan, idarg, (("--reason",), {"required": True}))
    add("followup", cmd_followup, idarg, (("--add",), {}), (("--done",), {"type": int}), (("--by",), {}), (("--note",), {}))
    add("followups", cmd_followups, (("--json",), {"action": "store_true"}))
    add("link-issue", cmd_link_issue, idarg, (("--issue",), {"type": int, "required": True}))
    add("evidence", cmd_evidence, idarg, (("--check",), {"required": True}), (("--status",), {"required": True}),
        (("--note",), {}), (("--ref",), {}), (("--kind",), {"default": "read"}))
    add("ingest", cmd_ingest, idarg, (("--file",), {"default": "-"}), (("--json",), {}), (("--diff",), {}))
    add("scope-check", cmd_scope_check, idarg, (("--owner",), {}), (("--not-owner",), {}), (("paths",), {"nargs": "+"}))
    add("rework", cmd_rework, idarg, (("--reason",), {"required": True}))
    add("delivery", cmd_delivery, idarg, (("--kind",), {"required": True}), (("--url",), {"required": True}))
    add("move", cmd_move, idarg, (("column",), {}))
    add("wave", cmd_wave, (("--json",), {"action": "store_true"}))
    add("board", cmd_board, (("--json",), {"action": "store_true"}))
    add("show", cmd_show, idarg)
    add("verify-trail", cmd_verify_trail, (("--anchor",), {}), (("--strict",), {"action": "store_true"}))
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
