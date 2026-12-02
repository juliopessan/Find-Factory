---
type: concept
title: Evidência, desfecho e trilha de auditoria
description: Como a Factory registra evidência tipada, calcula o desfecho de um card, valida relatórios de agentes e mantém uma trilha encadeada por hash.
tags: [factory, evidencia, trilha, auditoria, ingest]
sources:
  - resource: repo://factory/factory.py
verified:
  - by: openwiki/0.9.0
    at: 2026-12-02T17:38:44.761Z
generated: { by: "claude-code", at: "2026-12-02T17:38:44.761Z" }
---

# Evidência, desfecho e trilha

## Evidência tipada

Cada evidência tem um `kind`: `read` (lido no código), `ci`, `observed` (execução observada) ou `operator`. Só `ci` e `observed` contam como execução (`EXECUTED_KINDS`). `make_evidence` valida uma evidência sem efeitos colaterais: `PASS` exige `ref`; `ci`/`observed` exigem uma URL válida; um papel só pode declarar `PASS` com os `kind` que lhe cabem (`ROLE_PASS_KINDS`); e um `PASS` de `product-tests` por leitura ou operador é rebaixado para `NOT_RUN`.

Uma checagem nova com o mesmo nome substitui a anterior, mas um `FAIL` só é substituído por quem o registrou (ou pelo chief-of-staff): `effective` impede que um papel apague a falha de outro.

## Desfecho calculado

`outcome` nunca é digitado: `reprovado` se houver `FAIL` vigente; `aceito` se houver `PASS` de `ci`/`observed` e nenhum `NOT_RUN`; `aceito-com-ressalvas` em todo o resto, inclusive "só lido, nada executado".

## Relatórios de agentes

`validate_report` e `ingest` registram o relatório estruturado de um agente de forma **atômica**: tudo é validado antes de gravar qualquer coisa. O builder deve declarar `files_changed`, conferido contra as fatias do card.

## Trilha

`trail` acrescenta uma linha por evento, encadeada por hash (HMAC se `FACTORY_TRAIL_KEY` existir). `verify_trail` detecta linha alterada, removida ou reordenada, trilha ausente com cards existentes e, com uma âncora externa, truncamento do histórico.
