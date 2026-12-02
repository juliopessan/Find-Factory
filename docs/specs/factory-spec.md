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
    qa --> review: evidencia registrada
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

## Evidencia

`kind` diz **como** foi observado: `read` (lido no codigo/diff), `ci` (resultado de CI, ref em URL), `observed` (execucao observada, ref em URL), `operator` (humano rodou fora da Factory).
Uma checagem nova com o mesmo nome **substitui** a anterior (FAIL corrigido deixa de pesar).

Desfecho (calculado, nunca digitado):
- `reprovado`: existe FAIL vigente (o card nao fecha; use `rework` ou bloqueie).
- `aceito`: ha PASS com `ci`/`observed` **e** nenhum NOT_RUN.
- `aceito-com-ressalvas`: todo o resto (inclui "so lido, nada executado").

## Riscos residuais (honestidade)

- Hooks sao defesa em profundidade, nao sandbox: `python3 -c "..."` ou comandos montados dinamicamente podem escapar do `bash_guard`. A barreira real contra aprovacao indevida e o `ask` em gate + `deny` de merge no `settings.json`.
- `scope_guard` e `Write/Edit`: um builder com Bash poderia escrever por shell. Por isso o builder **nao tem Bash**.
- Protecao de branch e scanning do GitHub nao sao consultados (sem acesso); a Factory registra `NOT_RUN`, nao "limpo".
- `--by` e declarativo; quem garante que e humano e a regra `ask` (decisao dentro do harness).
