# Find Factory

Pedir uma mudança a um assistente parece ganho de tempo até a hora de confiar nela. Ele escreve, diz que testou e abre o PR. O que você poupou na digitação volta na conferência: ninguém registra o que rodou, o que ficou de fora, nem se a edição saiu do lugar combinado.

**A Find Factory tira você do meio da esteira.** O pedido vira card, as fatias andam em paralelo, o PR nasce em rascunho e o CI executa o produto e o ciclo da fábrica. Você entra no fim: autoriza o gate merge e mescla o PR com os checks verdes. Acelerar aqui é encurtar a espera. A qualidade é o que impede esse ganho de voltar como retrabalho.

```
Pedido → Triagem → Plano → Construção ∥ → PR em rascunho → CI → QA · Security → Docs → Gate merge → Você mescla
```

---

## O custo de parar no "funcionou"

```mermaid
flowchart LR
    A[Pedido] --> B[Conversa com o assistente] --> C[Código] --> D["Funcionou"] --> E[PR / merge]
```

Sem escopo, sem execução e sem registro, cada pedido pede uma segunda rodada humana. A esteira acelera a escrita e atrasa a entrega.

## O que a esteira faz

O pedido continua seu. A construção segue sem pausa. A prova chega antes da sua decisão.

```mermaid
flowchart LR
    A[Pedido] --> B[Triagem e plano] --> C[Build em paralelo] --> P[PR em rascunho] --> D[CI executa] --> E[Você mescla]
    classDef hl fill:#FF5800,stroke:#C43E00,color:#12100E;
    class B,C,P,D,E hl;
```

O ciclo, por papel (10 agentes em `.claude/agents/`):

| Etapa | Quem | O que a máquina garante |
|---|---|---|
| Triagem | **Chief of Staff** (único que abre card) | Pedido vago, com segredo ou com force-push vai para `blocked` |
| Plano | **Architect** | Fatias com dono e caminho; fatias sobrepostas travam o card |
| Gate implementation | **Chief of Staff** | Registra a aprovação e segue |
| Construção | **Builder** + donos **Frontend** / **Backend** | Só escreve na própria fatia, com o card em `build`; sem Bash |
| Entrega (abertura) | **Integrations** | Logo após o build: issue / work item e PR **em rascunho**, para o CI rodar antes do QA; nunca merge, nunca approve |
| Verificação | **QA** · **Security** · **PR Review** | Só leem; leem os check-runs do PR (`kind=ci` com a URL do job); `PASS` exige referência; teste do produto sem CI é `NOT_RUN` |
| Docs | **Docs** + [OpenWiki](https://github.com/juliopessan/openwiki) | Entra **depois do QA**; só escreve em `openwiki/`; sem ele, o card não vai a `review` |
| Entrega (registro) | **Chief of Staff** | Com o card em `review` e o gate merge aprovado, registra a entrega (URLs reais); a Factory não tem merge |
| Gate merge | **Você** | A pausa da esteira: autoriza o registro da entrega e a promoção do PR a pronto para revisão |
| Merge no GitHub | **Você** | O clique que atualiza a `main`, no PR cujo CI já passou |
| Gate release | **Chief of Staff** | Depois do merge real, registra e segue |

As mesmas travas rodam no Claude Code e no Cursor (`.cursor/hooks/adapt.py`). O host em que o agente escreve obedece à mesma regra.

Vários pedidos andam juntos, até 5 por onda, cada um no seu `git worktree`. Se o QA reprova, o card volta ao builder no máximo duas vezes. Na terceira, vai para `blocked`.

## O que você ganha na entrega

- **Menos espera no meio.** Implementation e release seguem. A pergunta fica no gate merge, e o merge no GitHub é o gesto seguinte.
- **Mais pedidos ao mesmo tempo**, cada um na própria fatia, sem um pisar no arquivo do outro.
- **Qualidade visível no PR.** "Lido no código" e "executado em CI" aparecem diferentes. O que não rodou chega como `NOT_RUN`.
- **O CI executa de verdade.** O mapa do produto manda bater no servidor e abrir a tela. O mapa da fábrica manda percorrer o ciclo, do `open` ao `done`. Rota, campo ou comando fora do mapa falha o teste.
- **A `main` só recebe pull request.** A fábrica não tem comando de merge. Com um operador só, o ruleset pede 0 aprovações: a parede é o PR mais os checks. O clique continua seu.
- **A wiki sai com o card**, depois do QA, e cada passo fica numa trilha encadeada por hash.

### Provas na `main`

Tudo abaixo é a [run 48676313754](https://github.com/juliopessan/Find-Factory/actions/runs/48676313754), o CI do merge do PR 46:

| Prova | Resultado |
|---|---|
| `factory-tests` | **288** testes, verde. Inclui o ciclo da fábrica e a parede da `main` |
| `product-tests` | Pedidos, mapa ao vivo e a tela. `test_filtro_na_tela` passou |
| `branch-protection` | Verde contra o ruleset ativo da `main` |
| Ciclo no produto de exemplo | 3 cards fechados, com issues e PRs em rascunho ([#2](https://github.com/juliopessan/Find-Factory/pull/2), [#4](https://github.com/juliopessan/Find-Factory/pull/4), [#6](https://github.com/juliopessan/Find-Factory/pull/6)) |

## Onde a esteira ganha tempo

Cada linha abaixo é um gargalo que hoje devolve o trabalho para uma pessoa. A fábrica tira a pessoa do meio e deixa a prova no lugar.

| Gargalo da esteira hoje | Como a fábrica resolve | Ferramenta |
|---|---|---|
| Credencial compartilhada ou com poder demais | Token pessoal, mínimo e fora do repositório; só o Integrations fala com GitHub e Azure DevOps | `gh` · `az boards` · `bash_guard` |
| Pedido chega vago; ninguém sabe quando está "pronto" | Todo pedido nasce de uma **SPEC padrão** e de um template com critério observável; pedido vago vai para `blocked` | [PRD padrão](docs/specs/prd-marketplace-b2b.md) · [template de feature](docs/specs/templates/feature.md) · Chief of Staff |
| Uma mudança por vez, conflitos de merge | Fatias disjuntas, até 5 cards por onda, cada um no seu `git worktree` | Architect · `wt.sh` · `scope_guard` |
| "Testei aqui" sem prova | Evidência tipada: só CI observado vira `PASS`; o resto é `NOT_RUN`. Suíte da fábrica verde não conta como tela aberta | GitHub Actions (`ci`, `post-merge`) · `factory.py` |
| Teste de interface que o agente descreve | O mapa [`docs/specs/feature-map.json`](docs/specs/feature-map.json) manda o CI bater no servidor e abrir a tela. Sem Playwright o job falha, não pula. O pin é 1.65.2, que instala no ubuntu 26.04 | `tests.test_product_live` · `tests.test_product_screen` · `FACTORY_SCREEN=required` |
| Documentação sempre atrasada | Wiki atualizada por card, **depois** do QA; sem ela o card não vai a `review` | Docs + OpenWiki |
| Integrações com chave real na mão de quem codifica | MCP por papel, chave só por credencial do ambiente, sempre sandbox | MCP Mercur · Stripe (teste) · Focus NFe (sandbox) · Postgres só leitura |
| Custo de uso da assinatura cresce com o contexto | Context engineering determinístico: pacote por papel, teto de tokens, checkpoint reproduzível ao cruzar o limiar (400k na janela de 1M) | `brief(card, papel)` · `checkpoint(card)` · modelo e MCP por papel |
| Time misto Mac/Windows, cada máquina de um jeito | Diagnóstico único, LF forçado, lock portável, CI em macOS e Windows | `factory/doctor.py` · `.gitattributes` · job `cross-platform` |
| Espera opaca ("está travado?") | Progresso com verbos honestos na fábrica; no produto, estado "pensando" com a etapa real e acessível | `spinnerVerbs` · E10 do PRD |
| Merge apressado | A fábrica não tem merge; o PR nasce em rascunho; você autoriza o gate merge e mescla o PR com o CI verde | `settings.json` (deny) · proteção da `main` |

**O efeito:** você deixa de escrever o código e de refazer o teste que o assistente descreveu. A esteira entrega um PR em rascunho com o CI já executado. Você autoriza o gate merge e mescla. Velocidade e qualidade andam juntas porque o que não foi executado não se disfarça de pronto.

**O próximo pedido:** o marketplace B2B da FIND sobre Mercur. O [PRD padrão](docs/specs/prd-marketplace-b2b.md) já traz os épicos (onboarding, pagamento e repasse, fiscal brasileiro, RFP, demandas, E2E). Cada feature tem critério observável e pode entrar como `/factory <pedido>`.

---

## Instalação, passo a passo

### Antes de começar

| Precisa de | Versão | Para quê |
|---|---|---|
| [Claude Code](https://code.claude.com/docs) | atual | rodar os agentes (`claude`) |
| Python | 3.13 (testado); 3.9+ esperado, não verificado | CLI, hooks e MCP da fábrica (só biblioteca padrão) |
| Git | 2.31+ | worktrees por card |
| [GitHub CLI](https://cli.github.com) (`gh`) | atual | issues e PRs em rascunho |
| [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) (`az`) + extensão `azure-devops` | atual | *opcional:* work items no Azure Boards |
| Node.js + npm | **22.22+** | *opcional:* OpenWiki (sem ele, o docs registra `NOT_RUN`) |
| macOS, Linux, WSL ou Windows (experimental) | — | lock por `fcntl` ou `msvcrt`; Windows nativo exige Git Bash e `python3` no PATH. Time Mac + Windows: [`docs/specs/team-setup.md`](docs/specs/team-setup.md) (inclui o roteiro de aceitação) |

### 1. Baixe o repositório

```bash
git clone https://github.com/juliopessan/Find-Factory.git
cd Find-Factory
```

### 2. Confira que a fábrica está íntegra

```bash
python3 -m unittest discover -s tests
```
Esperado: `OK` ao final. Na [run 48676313754](https://github.com/juliopessan/Find-Factory/actions/runs/48676313754), `factory-tests` rodou 288 testes e passou. Na mesma run, `product-tests` executou pedidos, mapa e tela. Se a suíte local falhar, **pare aqui**: as travas dependem dela.

### 3. Tokens do GitHub e do Azure DevOps (cada dev, na própria máquina)

Só o papel **Integrations** fala com fora: abre issue / work item e PR **em rascunho**. Por isso cada dev precisa de **duas credenciais pessoais, com o mínimo de permissão** — e nenhuma delas entra no repositório.

**GitHub** (obrigatório para PR e para ler o CI)

Prefira o login interativo: o `gh` guarda o token no cofre do sistema (Keychain no Mac, Gerenciador de Credenciais no Windows).

```bash
gh auth login
```

```bash
gh auth status
```

Se a empresa exigir token, use um **fine-grained PAT** só para este repositório, com validade de até 90 dias:

| Permissão | Nível | Para quê |
|---|---|---|
| Contents | Read and write | push das branches `factory/*` (a `main` é barrada pelo hook e pela proteção de branch) |
| Pull requests | Read and write | abrir PR em rascunho e comentar |
| Issues | Read and write | issue do card |
| Actions · Commit statuses | Read | ler o CI e registrar a evidência `ci` |
| Metadata | Read | obrigatório |
| **Administration · Workflows · Secrets** | **não dar** | a fábrica não muda proteção, workflow nem segredo |

```bash
gh auth login --with-token < caminho/do/arquivo-com-o-token
```

**Azure DevOps** (só se o time usa Boards)

```bash
az extension add --name azure-devops
```

```bash
az login
```

```bash
az devops configure --defaults organization=https://dev.azure.com/SUA_ORG project=SEU_PROJETO
```

`az login` (conta Entra ID) é o caminho preferido. Se precisar de PAT, crie com **um único escopo: Work Items (Read & write)** — nada de Code, Build ou Release; a fábrica só usa `az boards work-item create|show` e o hook bloqueia o resto. Informe o PAT pela variável `AZURE_DEVOPS_EXT_PAT` no perfil do seu shell (ou rode `az devops login` e cole quando ele pedir), nunca em arquivo do projeto.

**Regras para o time**
- Token é **pessoal e intransferível**: cada dev usa o seu; a trilha mostra quem fez.
- **Nunca** em `.env` versionado, `settings.json`, `.mcp.json`, card ou chat com o agente. Pedido com segredo vai para `blocked` (invariante 7).
- A proteção da `main` é configurada por um admin com a conta dele, não com o token do time.
- Vazou? Revogue na hora (GitHub → Settings → Developer settings; Azure DevOps → User settings → Personal access tokens) e gere outro.
- Sessão do Claude Code na nuvem: a credencial fica no ambiente da sessão, não no repositório.

### 4. Instale o OpenWiki (agente de docs após o QA)

```bash
npm install -g openwiki
openwiki integrations install claude --project
openwiki integrations list
```
Confira com `python3 factory/openwiki_driver.py doctor` (binário, handshake e as 10 ferramentas). O segundo comando **mescla** o servidor `openwiki` no `.mcp.json` (o servidor `factory` permanece) e instala o skill em `.claude/skills/openwiki`. Detalhes e o que fazer sem ele: [`docs/specs/openwiki-integration.md`](docs/specs/openwiki-integration.md).

> `openwiki --help` e o chat do OpenWiki exigem um terminal interativo. Não use em scripts; para CI veja o doc acima.

### 5. Proteja a `main` no GitHub (a parede de verdade)

O job `branch-protection` lê as regras ativas da `main` e falha se faltar alguma. A fábrica não cria nem edita o ruleset. No GitHub, o ruleset da `main` precisa:

- exigir **pull request** antes de mesclar. Com um operador só, deixe as aprovações em **0**: o ato humano é mesclar o PR depois que os checks passam. Com um segundo revisor, suba esse número;
- exigir os **checks** `identify`, `factory-tests`, `product-tests`, `workflow-lint`, `wiki-check` e `branch-protection` ([o que cada um faz](docs/specs/ci-cd.md));
- **bloquear force-push** e **bloquear a exclusão** da branch;
- não permitir *bypass* para quem roda a fábrica.

Sem isso o job fica vermelho. Os hooks continuam sendo cinto, não parede ([por quê](docs/specs/factory-spec.md#onde-esta-a-parede-de-verdade-e-onde-esta-o-cinto-de-seguranca)).

### 6. Abra o Claude Code como orquestrador

```bash
claude --agent chief-of-staff
```
Aprove os servidores MCP do projeto quando o Claude Code perguntar (`factory` e `openwiki`). Ao iniciar, o hook de sessão mostra o quadro, os gates pendentes e avisa se o OpenWiki não estiver no PATH. Dentro do Claude Code, `/mcp` deve listar os dois servidores como conectados e `/factory-status` resume o estado.

> O orquestrador precisa ser o **agente principal**: subagentes do Claude Code não criam outros subagentes.

### 7. Faça o primeiro pedido

Cole o conteúdo de [`docs/pedido-joana.md`](docs/pedido-joana.md) (ou use `/factory <seu pedido com critério observável>`). Você verá, nesta ordem:

1. **Triagem** — o card entra em `ready` (ou vai para `blocked` se o pedido for vago).
2. **Especificação** gravada; nada no repositório muda.
3. **Gate implementation** — o orquestrador registra e segue. Não pergunta.
4. **Plano e construção** — fatias `backend:src/api/`, `frontend:src/ui/` e `docs:openwiki/`; builders em paralelo.
5. **Abertura do PR** — logo após o build, issue e **PR em rascunho** no GitHub (PR empilhado: base = branch do pai); o CI roda.
6. **QA + Security** (+ PR Review) em paralelo, lendo os check-runs do PR (`kind=ci` com a URL do job), e **só depois o Docs/OpenWiki** (as páginas entram no mesmo PR). Um FAIL gera push extra e novo CI na mesma branch; um `rework` volta a `build` com o mesmo PR aberto.
7. **Gate merge** — a única pergunta. Autoriza o registro da entrega e a promoção do PR a pronto para revisão. Não é o merge do Git, e o PR continua em rascunho até você mesclar.
8. **Entrega registrada** — com o card em `review` e o gate merge aprovado, as URLs da issue e do PR entram no card.
9. **Release** — depois que você mescla o PR no GitHub, o orquestrador registra. Sem nova pergunta.
10. **Relatório** em `factory/reports/FF-001.md`, com contexto, critérios, donos, evidência, gates e o próximo passo.

O merge do PR no GitHub é **seu**. Quem abre a tela é o job `product-tests`, com Playwright 1.65.2. Na [run 48676313754](https://github.com/juliopessan/Find-Factory/actions/runs/48676313754) esse job passou, inclusive `test_filtro_na_tela`.

### 8. Ajustes opcionais de segurança

```bash
export FACTORY_HUMANS="julio,joana"        # só estes nomes aprovam ou recusam o gate merge
export FACTORY_TRAIL_KEY="<segredo longo>" # trilha com HMAC; guarde fora do alcance dos agentes
python3 factory/factory.py verify-trail    # confere a cadeia; use --anchor <hash> para detectar truncamento
```

### Comandos do dia a dia

| Comando | O que faz |
|---|---|
| `/factory <pedido>` | abre e conduz um pedido |
| `/factory-wave` | roda uma onda paralela (até 5 cards) |
| `/factory-status` | quadro, gates pendentes, trilha e paralelismo |
| `python3 factory/factory.py board` / `stats` | quadro e telemetria |
| `python3 -m unittest discover -s tests` | valida as travas |
| `python3 factory/factory.py followups` | pendências que só se verificam fora da Factory (stg, chave real) |
| `python3 factory/factory.py replan <id> --reason "..."` | fatia faltando depois do gate implementation: volta a `ready`; o orquestrador aprova de novo, sem pergunta |
| `gh pr list --state merged --json number,title,headRefName,headRefOid,baseRefName,mergeCommit,mergedAt \| python3 factory/audit_merged.py --target origin/<branch>` | acha PR mesclado que nunca chegou à branch de integração |

### Usar no seu próprio produto

Copie para a raiz do seu repositório: `.claude/`, `.mcp.json`, `factory/`, `docs/specs/` e `CLAUDE.md`. Ajuste os donos/caminhos no plano (frontend, backend, integrations, docs) e rode os passos 2 a 6.

### Se algo não funcionar

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `BLOQUEADO: ...` ao rodar um comando | um hook de segurança recusou | leia a mensagem: ela diz a regra e o caminho permitido; não contorne |
| `openwiki-update = NOT_RUN` | OpenWiki ausente ou MCP desconectado | `npm install -g openwiki` + passo 4; reinicie o Claude Code |
| `gh pr create` falha com GraphQL | GraphQL indisponível em sessões cloud | a fábrica usa a API REST (`gh api`); já é o caminho padrão |
| `review exige a atualização de docs` | o QA rodou depois do docs (ou o docs não rodou) | rode o agente `docs` de novo |
| `ERRO: trilha adulterada` | alguém alterou `factory/trail.jsonl` | investigue; a fábrica se recusa a escrever sobre trilha corrompida |
| `sem mecanismo de lock (fcntl/msvcrt)` | Python sem `msvcrt` (não oficial) no Windows | instale o Python oficial (python.org ou Microsoft Store) e rode `python3 factory/doctor.py --text`; ou use WSL |
| Hook ou MCP não inicia no Windows | `python3` ou `bash` fora do PATH | `python3 factory/doctor.py --text` mostra o que falta e como corrigir ([`team-setup.md`](docs/specs/team-setup.md)) |

## CI/CD: o que roda depois da aprovação e do merge

Três workflows em `.github/workflows/` — nenhum deles mescla, aprova ou tira PR do rascunho.

| Momento | O que acontece |
|---|---|
| PR aberto ou atualizado | `ci`: identifica o que mudou e roda `factory-tests`, `product-tests` (mapa, pedidos e tela), `workflow-lint`, `wiki-check` e `branch-protection` (regras ativas da `main`) |
| **PR aprovado** | `ci` roda de novo **no commit aprovado** e resume o estado: aprovado + CI verde → *o merge continua sendo seu* |
| **PR mesclado (por você)** | `post-merge`: identifica o card e o tipo de mudança, reexecuta as verificações no commit de merge e **comenta no PR com a URL da execução** e o comando pronto para registrar a evidência `ci` no card |
| Merge em `main` que mudou código | `openwiki-update`: se a wiki ficou desatualizada **e** há chave de provedor, abre um PR **em rascunho** só com `openwiki/` |

**Configurar uma vez** (só para o `openwiki-update`; o resto roda sem segredos): variável `OPENWIKI_PROVIDER` (padrão `anthropic`) e o segredo do provedor escolhido (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `OPENROUTER_API_KEY` ou `GEMINI_API_KEY`). Sem chave, o job só avisa e termina verde. Detalhes, segurança e limites: [`docs/specs/ci-cd.md`](docs/specs/ci-cd.md).

**Do CI para a fábrica:** o QA lê os check-runs (só leitura) e registra `product-tests` como evidência `ci` **com a URL da execução**; é isso que, finalmente, permite um card terminar como `aceito` em vez de `aceito-com-ressalvas`.

## Mapa do repositório

```
.claude/agents/      10 papéis (chief-of-staff, architect, frontend, backend, builder, qa, security, pr-review, integrations, docs)
.claude/hooks/       bash_guard (+ strict_allowlist.json, modo estrito dos subagentes) · scope_guard · prompt_guard · session_start · dispatch_log
.claude/commands/    /factory · /factory-wave · /factory-status
.github/workflows/   ci · post-merge · openwiki-update
factory/             factory.py (CLI), branch_wall.py (parede da main), mcp_server.py (MCP), openwiki_driver.py (OpenWiki headless), ci_identify.py e ci_lint_workflows.py (CI), config.json, wt.sh
docs/specs/          factory-spec · harness-playbook · openwiki-integration · ci-cd · agent-report.schema.json
                     strict-allowlist · ocr-delegate · review-rules.json · licoes-endurecimento-guard · patches/ (alterações protegidas, aplicadas por humano)
tools/               review_rules.py (regras de revisão por caminho)
                     prd-marketplace-b2b (SPEC padrão) · templates/feature.md
src/ · tests/        produto de exemplo (pedidos-demo). feature-map.json e o que o CI executa no produto; factory-map.json e o ciclo do open ao done no CLI
```

## Onde a aceleração para

A esteira é rápida no que o CI executa. O que está abaixo continua de fora, dito aqui para a prova não parecer maior do que é.

- Os hooks são **defesa em profundidade**, não uma sandbox: código arbitrário via interpretador (`python3 -c`) segue possível na sessão principal. A proteção de branch do GitHub é a garantia final.
- O modo estrito dos subagentes (lista fechada de opções por comando, sintaxe de shell negada fora de aspas) já fechou 6 rodadas de contornos, mas **não há prova de completude**: o histórico e as [lições](docs/specs/licoes-endurecimento-guard.md) estão registrados.
- Hook, workflow e `factory/` o agente altera no caminho; a revisão dessa mudança é o merge do PR. O time deve reiniciar o Claude Code depois de puxar a `main`.
- Suíte da fábrica verde não abre a tela. Quem abre é `product-tests`. Passagem local não vira `PASS`: falta a URL do job.
- Rota nova em `src/api/server.py` ou campo novo no formulário, sem entrada em `docs/specs/feature-map.json`, falha o teste. O mapa é o que o CI executa.
- O job `branch-protection` lê a parede e falha se faltar PR, o número de aprovações, um check, o bloqueio de force-push ou o de exclusão. Com um operador só, 0 aprovações é a parede: o ato humano é mesclar o PR verde. A fábrica não altera o ruleset. Scanning de código continua sem consulta.
- Não há avaliação cega do orquestrador. Nada mede, com um pedido novo, se ele para só no merge.
- `kind: ci` prova que a referência é uma URL válida — não que o CI existe. Confira o link.
- Cards em paralelo que mexem em `openwiki/` podem conflitar no merge; regenere a wiki em vez de resolver à mão.

Regras completas e onde cada uma é aplicada: [`docs/specs/factory-spec.md`](docs/specs/factory-spec.md). Como a fábrica raciocina, paraleliza e fecha o resultado: [`docs/specs/harness-playbook.md`](docs/specs/harness-playbook.md).
