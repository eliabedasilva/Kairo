# Modelo de Plan — Kairo (nova etapa)

**Arquivo:** `specs/plan-<fase-name>.md` (direto em `specs/`, sem subpasta por fase; `<fase-name>` em kebab-case).

## Estrutura

```markdown
# Fase N — <Nome da fase>

<Texto curto (1–3 linhas) explicando o objetivo da fase.>

## Task Group 1 — <Nome do grupo>
**Objetivo:** <o que o grupo entrega, em 1 linha>

- [ ] <task 1>
- [ ] <task 2>
- [ ] <task 3>

**Definição de concluída:** <critério objetivo que fecha o grupo>

## Task Group 2 — <Nome do grupo>
...
```

## Exemplo fictício — Pomar, Fase 2 (Registro de gastos)

```markdown
# Fase 2 — Registro de gastos

Objetivo da fase: permitir anotar um gasto por texto e guardá-lo localmente, para que os relatórios sejam gerados nas fases seguintes.

## Task Group 1 — Comando de entrada
**Objetivo:** aceitar um gasto pela linha de comando.

- [ ] criar `pomar/cli.py` com o comando `add <valor> <descrição>`
- [ ] validar valor numérico positivo e descrição obrigatória
- [ ] exibir confirmação com o gasto registrado

**Definição de concluída:** `pomar add 25.90 mercado` registra o gasto e confirma a operação no terminal.

## Task Group 2 — Persistência local
**Objetivo:** guardar os gastos em SQLite.

- [ ] criar `pomar/db.py` com a tabela `expenses (id, amount, description, created_at)`
- [ ] implementar `add_expense` e `list_expenses`
- [ ] criar o banco em `data/pomar.db` na primeira execução

**Definição de concluída:** um gasto adicionado continua disponível após reiniciar o processo.

## Task Group 3 — Testes e listagem
**Objetivo:** cobrir o fluxo com testes e permitir listar os gastos.

- [ ] comando `pomar list` exibindo os gastos em ordem de data
- [ ] testes de entrada válida e inválida
- [ ] teste de persistência com banco temporário (fixture fake)

**Definição de concluída:** `pytest` passa cobrindo adição, validação e listagem de gastos.
```

## Regras

- 1 task group por marco do roadmap (ou grupos combinados quando o marco for pequeno); o grupo nasce do marco + do código já existente.
- Cada task group tem a mesma estrutura da fase no roadmap: título, objetivo em 1 linha, 3–5 tasks em checkbox e definição de concluída em 1 linha.
- As tasks são concretas e verificáveis (arquivo/função/comando/teste), sem detalhar implementação.
- Arquivo curto: alvo de até ~60 linhas. O restante vem do código e das instruções do dono durante a execução.
- Checkboxes marcados em tempo real (`- [ ]` → `- [x]`).
- Sem antecipar fases seguintes nem seções extras.
