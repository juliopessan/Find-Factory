#!/usr/bin/env bash
# Worktree isolado por card (paralelismo sem pisar nos arquivos de ninguem).
#   factory/wt.sh add FF-002 [base]   -> ../wt/FF-002 na branch factory/FF-002 (base padrao: main)
#   factory/wt.sh rm  FF-002          -> remove o worktree (a branch permanece)
# Cards empilhados: passe a branch do card pai como base (ex.: factory/FF-001).
set -euo pipefail
cmd="${1:?uso: wt.sh add|rm <FF-NNN> [base]}"; card="${2:?card}"; base="${3:-main}"
[[ "$card" =~ ^FF-[0-9]{3}$ ]] || { echo "card invalido: $card" >&2; exit 2; }
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest="$(dirname "$here")/wt/$card"
case "$cmd" in
  add)
    python3 "$here/factory/factory.py" show "$card" >/dev/null   # o card precisa existir
    mkdir -p "$(dirname "$dest")"
    git -C "$here" worktree add -b "factory/$card" "$dest" "$base"
    echo "$dest" ;;
  rm)
    git -C "$here" worktree remove "$dest" && echo "removido: $dest" ;;
  *) echo "uso: wt.sh add|rm <FF-NNN> [base]" >&2; exit 2 ;;
esac
