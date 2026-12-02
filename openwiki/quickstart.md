---
type: orientation-guide
title: Quickstart
description: Orientação de entrada do repositório pedidos-demo (produto de exemplo operado pela Find Factory) e mapa para as páginas da wiki.
tags: [quickstart, orientacao, pedidos-demo, find-factory]
sources:
  - resource: repo://README.md
  - resource: repo://CLAUDE.md
verified:
  - by: openwiki/0.9.0
    at: 2026-12-02T17:38:44.761Z
generated: { by: "claude-code", at: "2026-12-02T17:38:44.761Z" }
---

# Quickstart

O repositório junta duas coisas: um **produto de exemplo** (API de pedidos em Python e uma UI estática) e a **Find Factory**, a fábrica de agentes que o opera do pedido até o pull request em rascunho, com três decisões humanas.

## Para onde ir

| Quero entender… | Página |
|---|---|
| como o filtro de datas funciona e o que a UI faz | [API de pedidos e UI do filtro](product/orders-api.md) |
| colunas, gates, retentativas e a regra de docs depois do QA | [Estados, gates e retentativas](factory/gates-and-state.md) |
| evidência, desfecho e trilha de auditoria | [Evidência, desfecho e trilha](factory/evidence-and-trail.md) |
| o que cada hook impede | [Hooks e travas de segurança](factory/hooks-and-guards.md) |

## Comandos essenciais

- Rodar a fábrica: `claude --agent chief-of-staff` (o orquestrador precisa ser o agente principal).
- Testes do produto: `python3 -m unittest tests.test_orders`. A Factory não os executa; ficam `NOT_RUN` até alguém rodar.
- Testes da fábrica: `python3 -m unittest discover -s tests`.

## Mapa rápido

`src/api/` é do backend e `src/ui/` do frontend; `factory/` é o núcleo da fábrica; `.claude/` guarda agentes, hooks e comandos; `docs/specs/` guarda as regras (a fonte da verdade).
