# CI/CD: o que roda depois da aprovacao e do merge

Tres workflows em `.github/workflows/`. Nenhum deles mescla, aprova ou tira PR do rascunho: o merge e humano (a protecao da `main` no GitHub e a parede; ver `factory-spec.md`).

| Workflow | Quando roda | O que faz | Permissoes |
|---|---|---|---|
| `ci.yml` | PR aberto/atualizado, **aprovacao do PR**, push em `main`, manual | identifica o que mudou e roda `factory-tests`, `product-tests`, `workflow-lint`, `wiki-check`, `branch-protection` | `contents: read`; **sem segredos** |
| `post-merge.yml` | PR **mesclado** (`closed` + `merged == true`) | identifica card e tipo de mudanca pela API do PR, reexecuta as verificacoes no commit de merge e **comenta no PR com a URL da execucao** (PR de fork: so no resumo da execucao, pois o token e somente leitura) | `contents: read`, `pull-requests: write` |
| `openwiki-update.yml` | push em `main` que muda algo **fora** de `openwiki/` | se a wiki ficou desatualizada **e** ha chave de provedor, roda `openwiki code --update --print` e abre um PR **em rascunho** so com `openwiki/` | `contents: write`, `pull-requests: write` (so este job) |

## Como o workflow "identifica" (`factory/ci_identify.py`)

- **Card**: a branch exata `factory/FF-NNN` tem prioridade; senao o primeiro `FF-NNN` do titulo (fallback so indicativo).
- **Tipo de mudanca** (por caminho): `wiki` (`openwiki/`), `workflows` (`.github/`), `agents` (`.claude/`, `.mcp.json`, `CLAUDE.md`, `AGENTS.md`), `factory` (`factory/`, testes da fabrica), `product` (`src/`, `tests/test_orders*`), `docs` (`docs/`, `README.md`), `other`.
- **O que roda**: `factory-tests` sempre (barato e protege as travas); `product-tests` so se algo alem de docs/wiki mudou (**pulado conta como aprovado** em check obrigatorio); `wiki-check` valida JSON, frontmatter e manifesto da wiki.
- **Deriva da wiki**: se codigo/agentes/fabrica mudaram desde o `gitHead` de `openwiki/.last-update.json`, o `openwiki-update` entra em acao.
- **Seguranca das saidas**: titulo e branch do PR sao entrada nao confiavel. Chegam por `env:` (nunca interpolados em `run:`) e so saem como valores de dominio fechado (card validado por regex, categorias fixas, booleanos). O `workflow-lint` impede regressao dessa regra.

O job `cross-platform` (macOS e Windows) e **informativo**: `continue-on-error`, fora dos checks obrigatorios.

## Checks para a protecao de branch (nomes exatos)

O job `branch-protection` le `GET /repos/{o}/{r}/rules/branches/main` e falha se a `main` nao exigir PR, um numero de aprovacoes inteiro (0 vale para um operador so), os checks abaixo, e o bloqueio de force-push e de exclusao. Checks obrigatorios: `identify`, `factory-tests`, `product-tests`, `workflow-lint`, `wiki-check`, `branch-protection`.

## Do CI para a Factory: evidencia `ci`

A Factory nao executa nada; o CI executa. O comentario do `post-merge` (e o resumo da aprovacao) traz a URL da execucao e, quando `product-tests` passou e o card foi identificado, o comando pronto:

```bash
python3 factory/factory.py evidence FF-004 --check product-tests --status PASS --kind ci --ref https://github.com/<o>/<r>/actions/runs/<id>
```

So `kind` `ci`/`observed` com URL valida contam como execucao: com isso o desfecho de um card pode deixar de ser `aceito-com-ressalvas`. O QA pode obter a mesma URL por `gh api repos/<o>/<r>/commits/<sha>/check-runs` (somente leitura). **Atencao:** `kind: ci` prova que a referencia e uma URL valida, nao que o CI existe: confira o link.

## Configuracao (uma vez)

| Onde | Nome | Para que |
|---|---|---|
| Variavel | `OPENWIKI_PROVIDER` (padrao `anthropic`) e, opcional, `OPENWIKI_MODEL_ID` | provedor do `openwiki-update` |
| Segredo | `ANTHROPIC_API_KEY` \| `OPENAI_API_KEY` \| `OPENROUTER_API_KEY` \| `GEMINI_API_KEY` (o do provedor escolhido) | sem ele o job so avisa e termina verde |
| Segredo (opcional) | `OPENWIKI_PR_TOKEN` | PRs criados com o token padrao **nao disparam o CI**; use um PAT/GitHub App restrito se quiser o CI no PR da wiki |
| Settings > Actions > General | *Allow GitHub Actions to create and approve pull requests* | necessario para o `openwiki-update` abrir o PR; **mantenha a aprovacao de PR por Actions desligada** |

## Garantias dos workflows (verificadas por `ci_lint_workflows.py` em todo PR)

W1 toda `uses:` fixada em SHA de 40 hex; W2 `permissions:` no topo; W3 nunca `pull_request_target`; W4 nenhuma expressao nao confiavel em `run:`; W5 sem auto-merge nem aprovacao automatica; W6 PR de workflow sempre rascunho e `add-paths` restrito (sem `.github`).

## Limites

- Os workflows **nao foram executados antes do primeiro PR que os contem**: a validacao local e lint, parse YAML e testes da logica (`ci_identify`, `ci_lint_workflows`). O primeiro run real e o proprio PR.
- O `openwiki-update` depende de segredo e de rede e **nao** foi exercitado de ponta a ponta (so a logica de deriva e o driver, contra o OpenWiki real em repositorio descartavel).
- O OpenWiki tambem reescreve `CLAUDE.md`/`AGENTS.md` e instala um workflow proprio: o PR da wiki leva **so** `openwiki/` (`add-paths`), e o workflow gerado pelo OpenWiki **nao deve ser adotado** (sem rascunho, com `add-paths` amplo).
- Editar `.github/` exige confirmacao (`ask`) no `scope_guard` fora de branch de card, e e area proibida para o builder.
