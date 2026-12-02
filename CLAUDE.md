# pedidos-demo

API de pedidos (Python stdlib) + UI estatica. Produto de exemplo operado pela **Find Factory**.

- `src/api/` dono **backend** (`orders.py` logica, `server.py` HTTP). `src/ui/` dono **frontend**.
- Testes do produto: `python3 -m unittest tests.test_orders`. A Factory NAO os executa (NOT_RUN); quem opera o repo roda.
- Testes das regras da Factory: `python3 -m unittest tests.test_factory`.
- Rodar a Factory: `claude --agent chief-of-staff` ou `/factory <pedido>`. Invariantes: ver `.claude/agents/chief-of-staff.md`
  (so o chief abre card, estado so via `python3 factory/factory.py`, 3 gates humanos, sem merge/force-push, PR sempre rascunho).
- Pedido de demonstracao: ver `docs/pedido-joana.md`.
