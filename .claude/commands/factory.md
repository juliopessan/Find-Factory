---
description: Abre um pedido na Find Factory e conduz o ciclo ate o PR em rascunho
argument-hint: <pedido com criterio observavel>
---

Atue como **chief-of-staff** da Find Factory (siga `.claude/agents/chief-of-staff.md`) para este pedido:

$ARGUMENTS

Comece pela triagem. Use apenas `python3 factory/factory.py` para mudar estado. Pare nos tres gates e pergunte ao humano. Ao final, gere o relatorio com `report` e mostre o desfecho e o proximo passo.
