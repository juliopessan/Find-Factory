# pedidos-demo

API de pedidos (Python stdlib) + UI estatica. Produto de exemplo operado pela **Find Factory**.

- `src/api/` dono **backend** (`orders.py` logica, `server.py` HTTP). `src/ui/` dono **frontend**.
- Testes do produto: `python3 -m unittest tests.test_orders`. A Factory NAO os executa (NOT_RUN); quem opera o repo roda.
- Testes da Factory (regras, hooks, MCP): `python3 -m unittest tests.test_factory tests.test_hardening`.
- Pedido de demonstracao: `docs/pedido-joana.md`.
- SPEC padrao do marketplace: `docs/specs/prd-marketplace-b2b.md`; todo pedido de feature segue `docs/specs/templates/feature.md`.

## Find Factory
Leia o `README.md` (instalacao passo a passo) e `docs/specs/`. Docs (OpenWiki) atuam **depois do QA**: o card so vai a `review` com `openwiki-update` do papel `docs` mais novo que o QA (`factory/config.json`: `docs_after_qa`).

Rodar: `claude --agent chief-of-staff` (subagentes nao criam subagentes: o orquestrador precisa ser o agente principal) ou `/factory <pedido>`; `/factory-wave` roda uma onda paralela; `/factory-status` mostra quadro, gates e trilha.

Fonte da verdade: `docs/specs/factory-spec.md` (regras e onde cada uma e aplicada) e `docs/specs/harness-playbook.md` (raciocinio, paralelismo e resultado). Contrato dos agentes: `docs/specs/agent-report.schema.json`.

Invariantes (aplicadas por CLI, hooks, permissoes e MCP, nao so por prompt):
1. So o chief-of-staff abre card e so ele registra evidencia (`ingest`).
2. Estado so muda por `python3 factory/factory.py`; Write/Edit em `factory/{cards,specs,reports,trail}` e bloqueado.
3. Confirmacao humana so no gate `merge` (`ask` e `--by` de pessoa). `implementation` e `release` o orquestrador registra. Git merge, approve de PR e force-push continuam negados.
4. Sem merge, sem approve de PR, sem force-push, sem push em main; PR sempre em rascunho.
5. Em branch `factory/FF-NNN` so se escreve dentro das fatias do card e dentro do proprio worktree: com o card em `build`, as fatias de codigo (builder); com o card em `qa`, **somente a fatia `docs`** (agente de docs apos o QA, `docs_after_qa`). Nas demais colunas, nada.
6. PASS exige referencia; so CI/execucao observada conta como execucao; teste do produto sem isso e `NOT_RUN`.
7. Fatias disjuntas; onda <= 5; falha -> `rework` (max 2) -> `blocked`.
8. Subagentes rodam em modo estrito (lista de permissao no `bash_guard`). A protecao de branch do GitHub e a parede final; o job `branch-protection` le as regras ativas e falha se a parede nao estiver de pe.

Sessao do projeto = `chief-of-staff` (`"agent"` em `.claude/settings.json`). Time Mac/Windows, `python3 factory/doctor.py` e roteiro de aceitacao: `docs/specs/team-setup.md`.

CI/CD em `.github/workflows/` (`ci`, `post-merge`, `openwiki-update`; ver `docs/specs/ci-cd.md`); driver headless do OpenWiki em `factory/openwiki_driver.py`.

Hooks em `.claude/hooks/` (`bash_guard`, `scope_guard`, `prompt_guard`, `session_start`, `dispatch_log`); MCP `factory` em `factory/mcp_server.py` (leitura + `ingest`; sem gate, sem open, sem merge); MCP `openwiki` (docs). Testes: `python3 -m unittest discover -s tests`.
