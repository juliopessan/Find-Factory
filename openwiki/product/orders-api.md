---
type: reference
title: API de pedidos e UI do filtro
description: Como GET /pedidos filtra pedidos por intervalo de datas, qual formato de data aceita, o que acontece com entradas inválidas e como a UI consome a API (estado da base deste card).
tags: [produto, api, pedidos, filtro, datas, ui]
sources:
  - resource: repo://src/api/orders.py
  - resource: repo://src/api/server.py
  - resource: repo://src/ui/filters.js
verified:
  - by: openwiki/0.9.0
    at: 2026-12-02T17:44:37.419Z
generated: { by: "claude-code", at: "2026-12-02T17:44:37.419Z" }
---

# API de pedidos e UI do filtro

`GET /pedidos?inicio=...&fim=...` devolve os pedidos cujo `criado_em` está no intervalo. A lógica fica em `src/api/orders.py` (pura, testável sem servidor), o transporte HTTP em `src/api/server.py` e a tela em `src/ui/`.

> Esta página descreve o código **desta base**. Correções em andamento (aceitar data só com o dia, rejeitar fim anterior ao início, montar a lista sem `innerHTML`) vivem em PRs separados; quando forem mescladas, o OpenWiki marcará os Claims abaixo como desatualizados e a página deve ser regenerada.

## Formato de data aceito

`_parse` usa `datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")`: só data-hora completa, com segundos. Uma data apenas com o dia (`2026-12-01`) levanta `ValueError` dentro de `list_orders`. Nada no caminho trata essa exceção (`Handler.do_GET` não tem `try/except`), então **não há resposta de erro HTTP**: o `http.server` da biblioteca padrão apenas imprime o traceback no servidor e fecha a conexão. Observado com `curl` em 2026-12-02: nenhuma resposta; uma requisição com data-hora completa devolve `200`.

## Filtro

`list_orders(query)` lê `inicio` e `fim` do dicionário; `inicio` filtra com `>=` e `fim` com `<=`, e devolve sempre `(200, {"pedidos": [...]})`. Não há validação da ordem entre os dois: com `fim` anterior a `inicio` nenhum pedido satisfaz as duas condições e a lista volta vazia, com status 200.

## Transporte

`Handler.do_GET` responde 404 para qualquer caminho diferente de `/pedidos`; para `/pedidos` converte a query string em dicionário, chama `list_orders` e repassa o status e o corpo JSON recebidos.

## UI

`src/ui/filters.js` envia o formulário para `/pedidos`. Quando a resposta não é `ok`, mostra apenas "Filtro invalido", sem o motivo, e limpa a lista. Esse ramo só roda quando o servidor responde: o `fetch` não está dentro de `try/catch`, então no caso da data só com o dia (conexão fechada sem resposta) a promessa rejeita e a tela não mostra mensagem alguma. No caminho de sucesso monta a lista atribuindo `innerHTML`, interpolando o nome do cliente vindo da API.
