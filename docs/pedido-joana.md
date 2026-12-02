# Pedido da Joana (para colar em /factory)

Filtro de datas com hora. O filtro da API de pedidos quebra quando a data vem so com o dia. Precisa aceitar intervalo com hora e recusar fim anterior ao inicio.

Criterio: o endpoint devolve 400 quando o fim do intervalo e anterior ao inicio.

## Comportamento atual (bug plantado)
- `GET /pedidos?inicio=2026-12-01` -> `ValueError` sem tratamento: o servidor imprime o traceback e fecha a conexao **sem resposta HTTP** (nao e um 500; verificado com `curl`). So aceita `YYYY-MM-DDTHH:MM:SS`.
- `inicio` > `fim` -> 200 com lista vazia (deveria ser 400).
