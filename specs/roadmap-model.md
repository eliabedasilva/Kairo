# Modelo de Roadmap — Kairo (nova etapa)

## Estrutura

```markdown
# Roadmap — <Projeto>

## Fase 1 — <Nome da fase>
**Objetivo:** <o que a fase entrega, em 1 linha>

- [ ] <marco 1>
- [ ] <marco 2>
- [ ] <marco 3>

**Definição de concluída:** <critério objetivo que fecha a fase>
```

## Exemplo fictício — Pomar (app local de controle de gastos)

```markdown
# Roadmap — Pomar

## Fase 1 — Fundação
**Objetivo:** um clone novo roda os testes com um comando.

- [ ] estrutura do pacote Python + comando de teste
- [ ] teste de fumaça com fixture falsa
- [ ] `.gitignore` para dados locais

**Definição de concluída:** em ambiente limpo, `pytest` passa sem baixar dados externos.

## Fase 2 — Registro de gastos
**Objetivo:** anotar gastos por texto e guardá-los localmente.

- [ ] comando `pomar add 25.90 mercado`
- [ ] persistência local em SQLite
- [ ] testes de entrada válida, inválida e listagem

**Definição de concluída:** adicionar, listar e remover gastos a partir de um arquivo local.

## Fase 3 — Relatório mensal
**Objetivo:** resumir os gastos do mês por categoria.

- [ ] agregação por mês e categoria
- [ ] saída em tabela no terminal + export CSV
- [ ] testes com dados falsos de três meses

**Definição de concluída:** `pomar report --month 2026-12` mostra totais por categoria corretos e exporta o CSV.

## Fase 4 — Interface web local
**Objetivo:** lançar e visualizar gastos pelo navegador.

- [ ] rotas de listagem e criação
- [ ] tela com formulário e lista do mês
- [ ] testes de componente com dados falsos

**Definição de concluída:** pelo navegador, o usuário lança um gasto e o vê no relatório do mês.

## Fase 5 — Entrega local
**Objetivo:** instalar, rodar e usar com documentação clara.

- [ ] estados de carregando, vazio e erro
- [ ] validação do caminho principal em execução limpa
- [ ] README com instalação, uso e limitações

**Definição de concluída:** uma pessoa instala, configura e usa o app localmente seguindo só o README.
```

## Regras

- 1 objetivo por fase, em 1 linha.
- 3 a 5 marcos em checkbox, verificáveis de forma objetiva.
- 1 definição de concluída por fase, descrevendo o artefato demonstrável.
- Detalhes de implementação ficam no `plan.md` da fase, não no roadmap.
- Checkboxes do roadmap marcados em tempo real (`- [ ]` → `- [x]`).
- Sem seções longas de "Direction", "Status" de fases removidas ou "Outside This Roadmap" por padrão; se necessário, uma linha curta.
