---
description: Roda uma onda: ate 5 cards prontos e disjuntos, construidos em paralelo
---

Atue como **chief-of-staff** (`.claude/agents/chief-of-staff.md`). Rode a onda:

1. `python3 factory/factory.py wave --json` -> cards elegiveis (gate 1 aprovado, caminhos disjuntos, no maximo 5).
2. Para cada card: `factory/wt.sh add <id> [base]` e `move build`.
3. Despache TODOS os builders **numa unica mensagem** (um Agent por card, cada um com prompt autocontido: card, criterios, worktree, caminhos permitidos, contrato de saida de `docs/specs/agent-report.schema.json`).
4. Ao voltar: `ingest` de cada relatorio, `scope-check` dos arquivos, commit e push de cada branch, depois QA/Security/PR Review em paralelo por card.
5. Pergunte os gates 2 e 3 juntos (um AskUserQuestion com uma pergunta por card). Falha de QA = `rework` (max 2).
6. Feche com `report` por card e `stats` (paralelismo de pico).
