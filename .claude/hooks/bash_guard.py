#!/usr/bin/env python3
"""PreToolUse(Bash): barra merge, approve, force-push, push em main, PR fora de rascunho,
adulteracao do estado da Factory e segredo em comando. Defesa em profundidade: o gate humano
continua sendo a regra `ask` do settings.json."""
import re
import subprocess
import sys

from _common import STRONG_SECRET_RE, deny, read_input

HEREDOC_RE = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n).*?\n\s*\2\b", re.S)
NEEDS_RAW_SCAN_RE = re.compile(r"(\b(bash|sh|zsh|dash|ksh)\s+-\w*c\b|\beval\b|\bpython3?\s+-c\b|\bxargs\b)")
STATE = r"factory/(?:cards|specs|reports|trail\.jsonl|dispatch\.jsonl)"
STATE_WRITE_RE = re.compile(
    r"(?:>>?|\btee\b(?:\s+-a)?|\brm\b(?:\s+-\S+)*|\bmv\b\s+\S+|\bcp\b\s+\S+|\btruncate\b(?:\s+-\S+)*"
    r"|\bsed\b\s+-\w*i\S*(?:\s+\S+)?)\s*\S*" + STATE)
GIT = r"\bgit\s+(?:-[A-Za-z-]+(?:[= ]\S+)?\s+)*"  # git [opcoes] <subcomando>
PUSH_RE = re.compile(GIT + r"push\b([^;&|\n]*)")
PROTECTED = ("main", "master")

RULES = [
    (GIT + r"merge\b", "git merge: a Factory nao faz merge"),
    (GIT + r"(filter-branch|filter-repo)\b", "reescrita de historico"),
    (GIT + r"branch\b[^;&|\n]*\s-D\b[^;&|\n]*\b(main|master)\b", "apagar branch protegida"),
    (r"\bgh\s+pr\s+merge\b", "gh pr merge: a Factory nao faz merge"),
    (r"\bgh\s+pr\s+ready\b", "gh pr ready: PRs ficam em rascunho"),
    (r"\bgh\s+pr\s+review\b[^;&|\n]*(--approve|\s-a\b)", "a Factory nunca aprova PR"),
    (r"pulls/\d+/(merge|reviews)\b[^;&|\n]*|pulls/\d+/merge", "endpoint de merge/review de PR"),
    (r"/merges?(\s|$|\?)", "endpoint de merge"),
    (r"ccr/(auto_merge|ready_for_review)", "auto-merge / ready_for_review"),
    (r"(-X|--method)\s*(DELETE|PUT|PATCH)\b[^;&|\n]*(git/refs|branches/[^/\s]+/protection)",
     "apagar ref ou mexer em protecao de branch"),
]

# Regras de PAYLOAD: valem tambem DENTRO de aspas, mas so quando o comando e um cliente HTTP
# (gh api / curl / wget). Assim `gh api graphql -f query='mutation { mergePullRequest ... }'`
# nao escapa, e um commit message que apenas cita "mergePullRequest" nao dispara falso positivo.
HTTP_CLIENT_RE = re.compile(r"\b(gh\s+api|curl|wget|http)\b")
PAYLOAD_RULES = [
    (r"event\W{0,3}=?\W{0,3}APPROVE|\"event\"\s*:\s*\"APPROVE\"", "aprovacao de PR"),
    (r"draft\W{0,3}=?\W{0,3}false|\"draft\"\s*:\s*false", "PR fora de rascunho"),
    (r"\b(mergePullRequest|enablePullRequestAutoMerge|markPullRequestReadyForReview|addPullRequestReview|"
     r"submitPullRequestReview)\b", "mutation GraphQL de merge/ready/review"),
    (r"pulls/\d+/(merge|reviews)\b|/merges?(\s|$|\?|\")|ccr/(auto_merge|ready_for_review)", "endpoint de merge/review/auto-merge"),
]


def strip(cmd):
    cmd = HEREDOC_RE.sub(r"\1", cmd)
    cmd = re.sub(r"'[^']*'", "''", cmd)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', cmd)


def current_branch(cwd):
    for cmd in (["symbolic-ref", "--short", "HEAD"], ["rev-parse", "--abbrev-ref", "HEAD"]):
        try:
            out = subprocess.run(["git", "-C", cwd or ".", *cmd], capture_output=True, text=True, timeout=5)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except Exception:
            pass
    return ""


def check_push(args, cwd):
    toks = args.split()
    flags = [t for t in toks if t.startswith("-")]
    pos = [t for t in toks if not t.startswith("-")]
    for f in flags:
        if f in ("-f", "--force", "--mirror", "--delete", "-d") or f.startswith("--force-with-lease"):
            deny(f"git push {f}: force-push/delecao de ref e proibido")
    if any(t.startswith("+") for t in pos):
        deny("git push com refspec '+': force-push proibido")
    for t in pos:
        ref = t.split(":")[-1].replace("refs/heads/", "")
        if ref in PROTECTED:
            deny(f"push para {ref}: branch protegida (use branch de trabalho e PR em rascunho)")
    if len(pos) <= 1 and current_branch(cwd) in PROTECTED:
        deny("push sem refspec estando em branch protegida")


def main():
    inp = read_input()
    cmd = (inp.get("tool_input") or {}).get("command", "")
    if not cmd:
        return
    if STRONG_SECRET_RE.search(cmd):
        deny("segredo detectado no comando")
    views = [strip(cmd)] + ([cmd] if NEEDS_RAW_SCAN_RE.search(cmd) else [])
    for view in views:
        view = " ".join(view.split())
        for m in PUSH_RE.finditer(view):
            check_push(m.group(1), inp.get("cwd"))
        for rx, why in RULES:
            if re.search(rx, view):
                deny(why)
        if re.search(r"\bgh\s+pr\s+create\b", view) and not re.search(r"(--draft|\s-d\b)", view):
            deny("gh pr create sem --draft: a Factory so abre PR em rascunho")
        if re.search(r"\brm\b[^;&|\n]*\s\S*\.git(/|\s|$)", view):
            deny("remover .git")
    unheredoc = " ".join(HEREDOC_RE.sub(r"\1", cmd).split())
    if HTTP_CLIENT_RE.search(" ".join(strip(cmd).split())):
        for rx, why in PAYLOAD_RULES:
            if re.search(rx, unheredoc, re.I):
                deny(why)
    raw = " ".join(cmd.split())
    if STATE_WRITE_RE.search(raw):
        deny("estado da Factory (cards, specs, reports, trilha) so muda via `python3 factory/factory.py`")


if __name__ == "__main__":
    main()
    sys.exit(0)
