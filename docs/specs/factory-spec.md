# Find Factory - especificacao

Fabrica de software agentica do pedido ao PR em rascunho (aberto logo apos o build, para o CI rodar antes do QA). **Autonomia ate o merge; o unico gate humano e o merge.**
Este documento e a fonte da verdade das regras; cada regra aponta onde e aplicada por MAQUINA, nao por prompt.

## Maquina de estados do card

```mermaid
stateDiagram-v2
    [*] --> backlog: open (so chief-of-staff)
    backlog --> ready: triage (criterio observavel)
    backlog --> blocked: vago / segredo / force-push
    ready --> build: gate implementation aprovado + plano disjunto
    build --> ready: replan (fatia faltando; gate implementation volta a pendente)
    qa --> ready: replan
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

Gates: `implementation` (antes de build; o orquestrador registra), `merge` (autoriza o REGISTRO DA ENTREGA e a promocao do PR de rascunho a pronto para revisao; **unico gate humano**; **nunca** um merge e **nao** a abertura do PR), `release` (fecha o card; o orquestrador registra depois do merge real).

O ciclo executavel esta em `docs/specs/factory-map.json`. `tests.test_factory_map` roda cada passo no CLI, do `open` ao `done`, mais os bloqueios (vago, segredo, force-push, fatia sobreposta, recusa, replan, rework na terceira, review sem docs). Todo comando publicado em `factory.py` tem um passo. Comando novo sem passo falha o teste.

### Ordem do fluxo: PR em rascunho logo apos o build (FF-007)

Nenhuma coluna, gate ou comando de card muda; muda so o momento em que issue e PR sao abertos. Antes, a entrega saia depois do gate 2 e QA/Security liam codigo sem CI. Agora:

1. `build`: o builder entrega dentro das fatias.
2. `integrations` abre a issue e o PR **em rascunho** (head = branch do card, base = branch padrao; PR empilhado: base = branch do pai).
3. O CI roda sobre o PR.
4. `qa` e `security` leem os check-runs do PR (somente leitura) e registram `kind=ci` com a URL do job. `PASS` so com `conclusion=success` da execucao valida; execucao `cancelled` nao conta; o log diz se o teste rodou ou foi pulado (pulado = `NOT_RUN`).
5. `docs` (OpenWiki) roda **depois do QA**; as paginas entram no mesmo PR (push na branch do card).
6. `review` e **gate 2** (`merge`): autoriza o registro da entrega (`delivery`, que continua exigindo o card em `review` e o gate aprovado) e a promocao do PR a pronto para revisao. Aprovar o gate 2 **nao e merge**; o PR segue sempre em rascunho ate a acao humana e a Factory nao tem merge.
7. `delivery` registrado e **gate 3** (`release`), que continua exigindo confirmar o merge real no GitHub antes de aprovar.

Riscos desta ordem:

- Um FAIL gera push extra na mesma branch e um novo CI; o QA le o check-run da nova execucao.
- As paginas do `docs` entram no PR depois do QA; se o QA rodar de novo depois de um push, o `docs` roda de novo (`docs_after_qa`).
- Um `rework` volta o card a `build` com o PR aberto; o PR segue o mesmo.
- Issue e PR existem antes de o card chegar a `review` (o `delivery` so entra em `review` com o gate 2); ate la o PR e rascunho sem entrega registrada.

### Ajustes da retrospectiva de 07/12/2026 (68 cards num projeto real)

| Problema observado | Ajuste |
|---|---|
| Fatia esquecida depois do gate 1 virava card de remendo | `architect` mapeia as fatias **antes** do gate 1 (chief-of-staff). Se ainda faltar: `replan <id> --reason`, que devolve o card a `ready` e pede nova aprovacao do gate `implementation` (o orquestrador registra, sem pergunta). O historico das fatias fica em `replans`. |
| Rotas dinamicas do Next.js (`[locale]`, `[...slug]`) recusadas nas fatias (#17) | `canon` aceita colchete so como segmento inteiro de rota dinamica; glob (`[abc]x`, `*`, `{a,b}`) continua invalido. |
| Verificacao so possivel no stg (chave real, tela sem dados) ficava so no texto do PR | `followup <id> --add` antes do `done`; `followups` lista as abertas de todos os cards; so humano fecha (`--done N --by`). Vale mesmo com o card em `done`. |
| `Closes #N` nao fecha issue quando o merge vai para branch que nao e a padrao | `open --issue N` / `link-issue`; o gate `release` aprovado lista as issues ligadas e os followups abertos. |
| PR mesclado dentro de uma branch que ja tinha ido para o alvo ficou perdido sem ninguem ver | `factory/audit_merged.py --target <branch>` (le o JSON do `gh pr list --state merged`, so leitura do git): lista PR cuja cabeca e commit de merge nao estao no alvo. |
| Builder sem shell: cada erro de tipo ou teste voltava uma rodada | Papel `builder` no `bash_guard` estrito: so `tsc --noEmit`, `vitest run`, `jest`, `pytest`/`unittest`, via `npx`/`pnpm exec`/`python3 -m`, sem watch, sem instalar pacote, sem script do `package.json`, sem gravar arquivo. O que ele roda **nao** e evidencia: `product-tests` segue `NOT_RUN` ate CI ou execucao observada. |
| Driver do OpenWiki: evidencia como objeto, numero da linha no lugar da ocorrencia, paginas afetadas descobertas uma por rodada | `resolve_evidence` aceita `{"resource": ...}` e, quando N nao e ocorrencia mas e a linha que contem o trecho, usa a linha. No `update`, as `claimIssuePages` do begin sao conferidas antes de gerar qualquer pagina e a falha lista **todas** as que faltam no spec (run retomavel). |

## Onde cada invariante e aplicada

| Invariante | CLI (`factory.py`) | Hook | Permissao | MCP |
|---|---|---|---|---|
| So o chief-of-staff abre card | `open` recusa outro ator | | | nao expoe `open` |
| Humano so no merge | gate `merge`: `--by` obrigatorio e nao pode ser nome de agente. `implementation` e `release` o orquestrador registra | | `ask` so em `gate merge approve/refuse` | nao expoe gate |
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
| Workflows nao furam os gates | | `scope_guard`: em branch de card, `.github/` continua fora da fatia. Fora de card a escrita segue; a pessoa ve no merge | | `workflow-lint` (CI, em todo PR): SHA fixado, `permissions`, sem `pull_request_target`, sem injecao, sem auto-merge, PR de workflow em rascunho |
| Execucao real de testes | `evidence --kind ci --ref <URL da execucao>` | | | CI: `product-tests`/`factory-tests` (ver `ci-cd.md`) |
| Docs (OpenWiki) atuam DEPOIS do QA | `docs_after_qa`: `plan` exige a fatia `docs:openwiki/`; `move review` exige `openwiki-update` do papel `docs`, mais novo que o ultimo QA/Security; `ingest` do docs so com o card em `qa` | `scope_guard`: com o card em `qa` so se escreve na fatia de dono `docs`; em `build` so nas fatias de codigo | | `openwiki_*` (MCP) so no agente `docs` |

### Cobertura e posicao da revisao (FF-002)

Regras deterministicas no `ingest` de `pr-review` quando ha diff (codigo mesclado em `factory/factory.py`: `review_diff_for`, `check_review_against_diff`, `diff_new_ranges`):

- **Origem do diff**: a derivacao pelo git e OPCIONAL, controlada por `review_diff_from_branch` (padrao `false` em `factory/config.json`). Desligada, vale o diff informado pelo chamador (`ingest --diff <arquivo>` / argumento de diff do MCP). Ligada, `--diff`/`diff` do chamador sao IGNORADOS e o diff vem de `base...factory/<id>` (`base_branch`), com refs explicitas resolvidas para SHA (`refs/heads/`, `refs/remotes/`; uma tag homonima nao ganha) e limite de tamanho.
1. **Diff valido**: diff vazio ou sem arquivos reconhecidos (cabecalhos a/ b/) = recusado. Os arquivos lidos pelo parser sao cruzados com `git diff --name-only -z`; divergencia = recusado.
2. **Cobertura**: `files_reviewed` (campo do schema) e obrigatorio quando ha diff e deve conter todo arquivo do diff; faltou algum = relatorio recusado, nada gravado (ingest atomico).
3. **Posicao**: `findings[].where` deve ser vazio (achado geral) ou `arquivo:linha` (ou `arquivo:ini-fim`) apontando para arquivo do diff e linha dentro de um hunk (lado novo); outro formato, arquivo fora do diff ou linha fora dos hunks = recusado (reduz position drift). So `where` vazio dispensa a checagem.
4. **Arquivos sensiveis**: se o diff toca `docs/specs/review-rules.json` ou `tools/review_rules.py` (o PR altera as proprias regras de revisao), e obrigatorio um achado `medium` (ou maior) com `where` nesse arquivo (`arquivo:linha`). Se o arquivo sensivel nao tem hunk (apagado, binario, so modo), o `where` e o caminho sem linha.

Onde: `validate_report`/`ingest` em `factory/factory.py` e o mesmo caminho em `factory/mcp_server.py` (`factory_ingest_report`). Testes: `tests/test_ingest_review.py`.

## Evidencia

`kind` diz **como** foi observado: `read` (lido no codigo/diff), `ci` (resultado de CI, ref em URL), `observed` (execucao observada, ref em URL), `operator` (humano rodou fora da Factory).
Uma checagem nova com o mesmo nome **substitui** a anterior (FAIL corrigido deixa de pesar).

Desfecho (calculado, nunca digitado):
- `reprovado`: existe FAIL vigente (o card nao fecha; use `rework` ou bloqueie).
- `aceito`: ha PASS com `ci`/`observed` **e** nenhum NOT_RUN.
- `aceito-com-ressalvas`: todo o resto (inclui "so lido, nada executado").

Verificacao ao vivo do produto de exemplo: `tests.test_product_live` sobe o servidor real e confronta as entradas `via: http` de `docs/specs/feature-map.json`. `tests.test_product_screen` abre a tela no Chromium quando o pacote `playwright` esta instalado; sem ele o discover pula, e com `FACTORY_SCREEN=required` a ausencia falha em vez de pular. O job `product-tests` instala o Playwright 1.65.2 (o 1.55.0 nao tem Chromium para o ubuntu 26.04 do `ubuntu-latest`), sobe o Chromium e roda o mapa e a tela com `FACTORY_SCREEN=required`. Rota publicada em `server.py` ou campo `<input>` da tela sem entrada no mapa falha o teste. Nao viram PASS so por existirem: falta `--ref` com URL (`kind=observed` ou `ci`).

## Onde esta a parede de verdade (e onde esta o cinto de seguranca)

| Camada | O que garante | O que NAO garante |
|---|---|---|
| **GitHub (branch protection / rulesets)** | Ninguem atualiza a `main` sem pull request, sem os checks, com force-push ou apagando a branch. **E a unica parede real contra merge indevido.** Com um operador so, 0 aprovacoes e parede valida: o ato humano e mesclar o PR com o CI verde. Com um segundo revisor, o numero sobe. O job `branch-protection` le as regras ativas e falha se faltar PR, o numero de aprovacoes, um check, o bloqueio de force-push ou o de exclusao. A Factory nao altera o ruleset. | Sem a regra ligada no GitHub, o job fica vermelho. |
| `ask` so no gate `merge` (settings.json) | O harness pede confirmacao a uma pessoa antes de registrar approve/refuse do merge. Os outros gates seguem. | Depende de a permissao `ask` nao ter sido removida. O merge do GitHub continua sendo a parede. |
| CLI `factory.py` | Regras de estado, evidencia, escopo, trilha encadeada (HMAC se `FACTORY_TRAIL_KEY`). | `--actor` e declarativo; sem a `tools` do agente, qualquer processo local pode chamar o CLI. |
| `tools` de cada agente (frontmatter) | Builder tem Bash so para verificacao local (lista do `bash_guard` estrito, papel `builder`); reviewers nao tem Write. | So vale para os agentes `.claude/agents/*` carregados (se um agente generico for usado, nao vale). |
| `bash_guard` **estrito** (subagentes) | Lista de permissao: leitores so leem; `pr-review` so comenta; `integrations` so abre issue/work item/PR em rascunho; `builder` so roda verificacao local (sem watch, sem instalar pacote, sem script do `package.json`). | Rodar teste e executar codigo do proprio worktree: o builder pode escrever um teste que faz qualquer coisa que o processo do teste puder. O limite e o worktree isolado e a revisao humana, nao o hook. | Depende de o hook receber `agent_id` do subagente (ou `FACTORY_BASH_MODE=strict`). |
| `bash_guard` **principal** (sessao do orquestrador/humano) | Cinto de seguranca por tokens contra erro e prompt injection: aspas, escapes, variaveis atribuidas antes, `sh -c`, `eval`, `find -exec`, flags combinadas de push, endpoints `gh api`. | **Nao e sandbox**: `python3 -c`, scripts externos, `$(...)` no lugar do executavel sao bloqueados quando detectados, mas codigo arbitrario via interpretador continua possivel. |
| `scope_guard` | Em branch de card so se escreve nas fatias certas, na coluna certa; estado da Factory nunca por Write/Edit; falha fechada. | Escrita por shell nao passa por ele (por isso o builder nao tem Bash). |
| Host Cursor | `.cursor/hooks/adapt.py` executa os mesmos quatro guards. Nao ha segunda politica. | Escrita segue sem pausa. Merge, force-push, push em branch protegida e estado da Factory continuam `deny`. |

## Riscos residuais (honestidade)

- A parede da `main` o job `branch-protection` consulta. Lista vazia ou regra faltando falha o CI. Com um operador so, 0 aprovacoes vale: o ato humano e o merge do PR verde, e uma segunda conta nao seria revisao. A Factory nao cria nem edita o ruleset. Scanning de codigo continua sem consulta (`NOT_RUN`).
- `--by` do gate e declarativo; quem garante o humano e a regra `ask` (mais `FACTORY_HUMANS` como allowlist opcional).
- `verify-trail` so detecta truncamento/reescrita se voce guardar um **ancora** (hash de ponta) fora do alcance dos agentes (`verify-trail --anchor <hash>`); sem `FACTORY_TRAIL_KEY` um atacante local consegue refazer a cadeia.
- Os workflows de CI/CD sao novos e **nao foram executados antes do primeiro PR que os contem**; `kind: ci` prova URL valida, nao que o CI existe (ver `ci-cd.md`).
- Sem `fcntl` (Windows) nao ha lock de arquivo: use WSL/Linux/macOS.
- Cards paralelos que alteram `openwiki/` podem conflitar no merge: a wiki e gerada; resolva regenerando (ver `openwiki-integration.md`).
