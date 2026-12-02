---
type: concept
title: Hooks e travas de segurança
description: O que cada hook do harness impede, como o bash_guard analisa comandos (modo principal e estrito), o que o scope_guard permite por coluna e dono, e onde está a parede real.
tags: [factory, hooks, seguranca, bash_guard, scope_guard]
sources:
  - resource: repo://.claude/hooks/bash_guard.py
  - resource: repo://.claude/hooks/scope_guard.py
  - resource: repo://.claude/settings.json
verified:
  - by: openwiki/0.9.0
    at: 2026-12-02T17:38:44.761Z
generated: { by: "claude-code", at: "2026-12-02T17:38:44.761Z" }
---

# Hooks e travas de segurança

Os hooks aplicam por máquina o que antes era só promessa de prompt. São **defesa em profundidade**, não uma sandbox: a proteção de branch do GitHub é a garantia final contra merge indevido.

## bash_guard (PreToolUse em Bash)

Analisa o comando por **tokens** (`shlex`), não por regex sobre texto: aspas, escapes e concatenação são resolvidos antes das regras, e texto de mensagem nunca é confundido com comando. Tem dois modos: o **principal** (sessão do orquestrador ou humano) é uma lista negra; o **estrito** (subagentes) é uma lista de permissão em que revisores só leem. O modo estrito é ativado quando o payload traz `agent_id` ou quando `FACTORY_BASH_MODE=strict`. Qualquer erro interno bloqueia (falha fechada).

`check_push` recusa `--force`, `--delete`, `--mirror`, flags curtas combinadas com `f`/`d`, refspecs com `+`, glob ou deleção, e push para `main`/`master`.

## scope_guard (PreToolUse em Write/Edit)

O estado da Factory nunca é escrito por Write/Edit. Em branch de card (`factory/FF-NNN`) só se escreve dentro das fatias: com o card em `build`, nas fatias de código; com o card em `qa`, somente nas fatias de dono `docs`. Qualquer outra coluna é bloqueada; HEAD solto e nomes de branch parecidos também. Falha fechada.

## A decisão do gate

`.claude/settings.json` marca como `ask` os comandos `gate ... approve` e `gate ... refuse`: o harness pede confirmação a uma pessoa antes de registrar a decisão.
