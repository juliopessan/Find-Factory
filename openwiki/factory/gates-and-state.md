---
type: concept
title: Estados, gates e retentativas da Factory
description: As colunas do quadro, as transições permitidas, os três gates humanos e onde cada um se aplica, como se decide quem é humano, o limite de retentativas e a regra de docs depois do QA.
tags: [factory, gates, estado, transicoes, rework, docs]
sources:
  - resource: repo://factory/factory.py
verified:
  - by: openwiki/0.9.0
    at: 2026-12-02T17:44:37.419Z
generated: { by: "claude-code", at: "2026-12-02T17:44:37.419Z" }
---

# Estados, gates e retentativas

Todo o estado vive em `factory/factory.py` e só muda por ele. Um card percorre as colunas `backlog, ready, build, qa, review, blocked, done`.

## Transições

`cmd_move` só aceita `ready→build`, `build→qa`, `qa→review` e `review→done`; qualquer outra (inclusive pular colunas) é recusada. Ir para `build` exige o gate de implementação aprovado e um plano com fatias; ir para `review` exige evidência registrada; `done` exige os gates `merge` e `release` aprovados, uma entrega registrada e nenhuma evidência `FAIL` vigente.

## Gates humanos

Há três gates: `implementation`, `merge` (libera o acompanhamento e a entrega, não um merge) e `release`. Cada um só se aplica a colunas específicas (`GATE_COLUMNS`): `implementation` em `ready`, `merge` em `qa` ou `review`, `release` em `review`. Só se suspende um gate pendente, e só se aprova ou recusa um gate suspenso.

**Quem decide.** `--by` precisa ser um humano identificado: `is_human` normaliza o nome (unicode, caixa, invisíveis) e recusa o que se parece com um papel de agente; se `FACTORY_HUMANS` estiver definida, ela vira allowlist.

## Retentativas

`cmd_rework` devolve um card de `qa` ou `review` para `build` com o motivo, no máximo `MAX_ATTEMPTS` (2) vezes; a terceira bloqueia o card.

## Docs depois do QA

Com `docs_after_qa` ligado, `docs_gate` exige que exista a evidência `openwiki-update` registrada pelo papel `docs` e que ela **não seja mais antiga** que a última evidência de QA ou Security (carimbos em segundos: valores iguais passam). Se o QA rodar de novo depois do docs, o docs precisa rodar de novo. O gate confere a *existência* do check, não o status: um `FAIL` deixa o desfecho `reprovado` e um `NOT_RUN` vira ressalva, pelo cálculo de `outcome`.
