#!/usr/bin/env python3
"""Lint de seguranca dos workflows (somente biblioteca padrao; sem dependencia de PyYAML).

Regras (cada uma nasceu de um risco real de workflow como porta para furar os gates):
  W1  toda `uses:` externa fixada em SHA de 40 hex (versao so como comentario);
  W2  `permissions:` declarado no topo (minimo por padrao) - nada de herdar o padrao do repositorio;
  W3  nunca `pull_request_target` (roda codigo do PR com segredos);
  W4  nenhuma expressao `${{ ... }}` NAO CONFIAVEL dentro de `run:` (injecao de script): titulo, corpo, branch
      e nome do PR/commit devem entrar por `env:` e ser lidos como "$VAR";
  W5  sem auto-merge nem aprovacao automatica de PR (`gh pr merge`, `--auto`, `enable-auto-merge`, `--approve`);
  W6  PR aberto por workflow sempre como rascunho (`draft: true`) e `add-paths` restrito (sem `.github`).
Saida: JSON com os problemas; exit 1 se houver algum.
"""
import json
import re
import sys
from pathlib import Path

USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
SHA_RE = re.compile(r"@[0-9a-f]{40}$")
UNTRUSTED_RE = re.compile(
    r"\$\{\{\s*[^}]*\b(github\.event\.(pull_request|issue|comment|review|head_commit|commits|pages|discussion)[^}]*"
    r"(title|body|label|ref|name|message|email|description)|github\.head_ref|github\.event\.workflow_run\.[^}]*(head_branch|message))[^}]*\}\}",
    re.I)
FORBIDDEN_RUN_RE = re.compile(r"gh\s+pr\s+(merge|review[^\n]*--approve)|--auto\b|enable-auto-merge|enablePullRequestAutoMerge|--approve\b")


def strip_comments(text):
    """Comentarios YAML nao sao codigo: `# ...` no inicio da linha ou depois de espaco."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", l) for l in text.splitlines())


def lint(text, name="workflow"):
    problems = []
    text = strip_comments(text)
    lines = text.splitlines()
    if re.search(r"^\s*pull_request_target\s*:", text, re.M) or re.search(r"\bpull_request_target\b", text):
        problems.append(f"{name}: W3 usa pull_request_target")
    if not re.search(r"^permissions\s*:", text, re.M):
        problems.append(f"{name}: W2 sem `permissions:` no topo")
    in_run, run_indent = False, 0
    for i, line in enumerate(lines, 1):
        m = USES_RE.match(line)
        if m:
            ref = m.group(1)
            if not ref.startswith("./") and not SHA_RE.search(ref):
                problems.append(f"{name}:{i}: W1 `uses: {ref}` nao esta fixada em SHA de 40 hex")
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if re.match(r"^\s*-?\s*run:\s*(\||>|[^|>\s])", line) or re.match(r"^\s*-?\s*run:\s*[|>][-+]?\s*$", line):
            in_run, run_indent = True, indent
            body = line.split("run:", 1)[1]
            if UNTRUSTED_RE.search(body):
                problems.append(f"{name}:{i}: W4 expressao nao confiavel em `run:` (use env:)")
            if FORBIDDEN_RUN_RE.search(body):
                problems.append(f"{name}:{i}: W5 merge/aprovacao automatica em `run:`")
            if re.search(r"run:\s*[^|>\s]", line):
                in_run = False  # run de uma linha
            continue
        if in_run:
            if stripped and indent <= run_indent:
                in_run = False
            else:
                if UNTRUSTED_RE.search(line):
                    problems.append(f"{name}:{i}: W4 expressao nao confiavel em `run:` (use env:)")
                if FORBIDDEN_RUN_RE.search(line):
                    problems.append(f"{name}:{i}: W5 merge/aprovacao automatica em `run:`")
    if "create-pull-request" in text:
        if not re.search(r"^\s*draft:\s*true\s*$", text, re.M):
            problems.append(f"{name}: W6 create-pull-request sem `draft: true`")
        m = re.search(r"^\s*add-paths:\s*(.+)$", text, re.M)
        if not m:
            problems.append(f"{name}: W6 create-pull-request sem `add-paths` restrito")
        elif ".github" in m.group(1) or m.group(1).strip() in ("*", "."):
            problems.append(f"{name}: W6 add-paths inclui .github ou tudo")
    return problems


def lint_dir(root="."):
    problems, files = [], sorted(Path(root, ".github", "workflows").glob("*.y*ml"))
    for f in files:
        problems += lint(f.read_text(encoding="utf-8"), str(f.relative_to(root)))
    return {"ok": not problems, "files": [str(f.relative_to(root)) for f in files], "problems": problems}


def main(argv=None):
    root = (argv or sys.argv[1:] or ["."])[0]
    r = lint_dir(root)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
