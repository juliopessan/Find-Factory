# Find Factory - especificacao

Fabrica de software agentica do pedido ao PR em rascunho. **Autonomia total entre gates; tres gates humanos.**
Este documento e a fonte da verdade das regras; cada regra aponta onde e aplicada por MAQUINA, nao por prompt.

## Maquina de estados do card

```mermaid
stateDiagram-v2
    [*] --> backlog: open (so chief-of-staff)
    backlog --> ready: triage (criterio observavel)
    backlog --> blocked: vago / segredo / force-push
    ready --> build: gate implementation aprovado + plano disjunto
    ready --> blocked: gate recusado / fatias sobrepostas
    build --> qa: builder entregou (escopo conferido)
    qa --> review: evidencia + docs (OpenWiki) apos o QA
    qa --> build: rework (max 2)
    review --> build: rework (max 2)
    qa --> blocked: 3a retentativa
    review --> done: gates merge+release aprovados + entrega registrada + sem FAIL vigente
    review --> blocked: gate recusado
    done --> [*]
```

Gates (sempre humanos): `implementation` (antes de build), `merge` (libera acompanhamento e entrega; **nunca** um merge), `release` (fecha o card).

## Onde cada invariante e aplicada

| Invariante | CLI (`factory.py`) | Hook | Permissao | MCP |
|---|---|---|---|---|
| So o chief-of-staff abre card | `open` recusa outro ator | | | nao expoe `open` |
| Gate so por humano | `--by` obrigatorio e nao pode ser nome de agente | | `ask` em `gate approve/refuse` (o harness pede confirmacao a pessoa) | nao expoe gate |
| Estado so muda pelo CLI | escrita atomica + lock + trilha encadeada | `scope_guard` nega Write/Edit em cards/specs/reports/trilha; `bash_guard` nega `>`/`sed -i`/`rm`/`cp` neles | | somente leitura (+`ingest`) |
| Builder so escreve na propria fatia | `scope-check`, `ingest` (files_changed fora = FAIL) | `scope_guard`: em branch `factory/FF-NNN`, so dentro das fatias e so com card em `build` | | `factory_scope_check` |
| Nao existe merge / approve de PR / force-push | `delivery --kind merge` recusado | `bash_guard`: `git merge`, `gh pr merge/ready/review --approve`, endpoints `/merge`, `/reviews`, `auto_merge`, mutations GraphQL, `push --force/-f/+ref`, push em main/master | `deny` | |
| PR sempre em rascunho | | `bash_guard`: `gh pr create` sem `--draft`, `draft=false` | | |
| Teste do produto = NOT_RUN | `product-tests` nunca vira PASS por leitura/operador; `aceito` exige execucao observada (ci/observed) | | | |
| PASS exige evidencia observada | `PASS` sem `--ref` recusado; `ci`/`observed` exigem URL | | | |
| Fatias disjuntas; onda <= 5 | `plan` bloqueia sobreposicao; `wave` | | | `factory_wave` |
| Sem segredo | `triage` bloqueia | `prompt_guard` (pedido), `bash_guard` (comando) | | |
| Trilha confiavel | hash encadeado; `verify-trail` | `session_start` alerta se quebrada | | `factory_verify_trail` |
| Falha nao gira em loop | `rework` max 2, depois `blocked` | | | |
| Workflows nao furam os gates | | `scope_guard`: `.github/` e area proibida ao builder e pede `ask` fora de branch de card | | `workflow-lint` (CI, em todo PR): SHA fixado, `permissions`, sem `pull_request_target`, sem injecao, sem auto-merge, PR de workflow em rascunho |
| Execucao real de testes | `evidence --kind ci --ref <URL da execucao>` | | | CI: `product-tests`/`factory-tests` (ver `ci-cd.md`) |
| Docs (OpenWiki) atuam DEPOIS do QA | `docs_after_qa`: `plan` exige a fatia `docs:openwiki/`; `move review` exige `openwiki-update` do papel `docs`, mais novo que o ultimo QA/Security; `ingest` do docs so com o card em `qa` | `scope_guard`: com o card em `qa` so se escreve na fatia de dono `docs`; em `build` so nas fatias de codigo | | `openwiki_*` (MCP) so no agente `docs` |

## Evidencia

`kind` diz **como** foi observado: `read` (lido no codigo/diff), `ci` (resultado de CI, ref em URL), `observed` (execucao observada, ref em URL), `operator` (humano rodou fora da Factory).
Uma checagem nova com o mesmo nome **substitui** a anterior (FAIL corrigido deixa de pesar).

Desfecho (calculado, nunca digitado):
- `reprovado`: existe FAIL vigente (o card nao fecha; use `rework` ou bloqueie).
- `aceito`: ha PASS com `ci`/`observed` **e** nenhum NOT_RUN.
- `aceito-com-ressalvas`: todo o resto (inclui "so lido, nada executado").

## Onde esta a parede de verdade (e onde esta o cinto de seguranca)

| Camada | O que garante | O que NAO garante |
|---|---|---|
| **GitHub (branch protection / rulesets)** | Ninguem mescla na `main` sem PR e sem aprovacao humana; sem force-push; sem apagar a branch. **E a unica parede real contra merge indevido.** A Factory nao consegue consultar nem alterar isso. | Precisa ser ligada por voce (README, passo "Proteja a main"). |
| `ask` em `gate approve/refuse` (settings.json) | O harness pede confirmacao a uma pessoa antes de registrar a decisao de um gate. | Depende de a permissao `ask` nao ter sido removida. |
| CLI `factory.py` | Regras de estado, evidencia, escopo, trilha encadeada (HMAC se `FACTORY_TRAIL_KEY`). | `--actor` e declarativo; sem a `tools` do agente, qualquer processo local pode chamar o CLI. |
| `tools` de cada agente (frontmatter) | Builder nao tem Bash; reviewers nao tem Write. | So vale para os agentes `.claude/agents/*` carregados (se um agente generico for usado, nao vale). |
| `bash_guard` **estrito** (subagentes) | Lista de permissao: leitores so leem; `pr-review` so comenta; `integrations` so abre issue/work item/PR em rascunho. | Depende de o hook receber `agent_id` do subagente (ou `FACTORY_BASH_MODE=strict`). |
| `bash_guard` **principal** (sessao do orquestrador/humano) | Cinto de seguranca por tokens contra erro e prompt injection: aspas, escapes, variaveis atribuidas antes, `sh -c`, `eval`, `find -exec`, flags combinadas de push, endpoints `gh api`. | **Nao e sandbox**: `python3 -c`, scripts externos, `$(...)` no lugar do executavel sao bloqueados quando detectados, mas codigo arbitrario via interpretador continua possivel. |
| `scope_guard` | Em branch de card so se escreve nas fatias certas, na coluna certa; estado da Factory nunca por Write/Edit; falha fechada. | Escrita por shell nao passa por ele (por isso o builder nao tem Bash). |

## Riscos residuais (honestidade)

- Protecao de branch e scanning do GitHub nao sao consultados pela Factory (sem acesso); ficam `NOT_RUN`, nunca "limpo".
- `--by` do gate e declarativo; quem garante o humano e a regra `ask` (mais `FACTORY_HUMANS` como allowlist opcional).
- `verify-trail` so detecta truncamento/reescrita se voce guardar um **ancora** (hash de ponta) fora do alcance dos agentes (`verify-trail --anchor <hash>`); sem `FACTORY_TRAIL_KEY` um atacante local consegue refazer a cadeia.
- Os workflows de CI/CD sao novos e **nao foram executados antes do primeiro PR que os contem**; `kind: ci` prova URL valida, nao que o CI existe (ver `ci-cd.md`).
- Sem `fcntl` (Windows) nao ha lock de arquivo: use WSL/Linux/macOS.
- Cards paralelos que alteram `openwiki/` podem conflitar no merge: a wiki e gerada; resolva regenerando (ver `openwiki-integration.md`).
