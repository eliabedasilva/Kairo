# Fase 3 — Artefatos flexíveis e coordenação autônoma

Objetivo da fase: permitir que os agentes escrevam, editem e apaguem artefatos em qualquer status, invalidem automaticamente o downstream e sejam coordenados pelo Team com fluxo padrão de aprovação ou modo autônomo explícito.

## Task Group 1 — Tools flexíveis por etapa
**Objetivo:** substituir propose/decide/finalize por escrita, edição e exclusão válidas em qualquer status.

- [x] trocar as tools de transcrição por escrita/edição/exclusão de sugestões e segmentos, mantendo `suggestions.json`/`reviewed.json` e IDs estáveis
- [x] trocar as tools de cortes por `write_cut`/`edit_cut`/`delete_cut` com status explícito e regeneração automática de `cuts.json`
- [x] trocar as tools de painéis por `write_panels`/`edit_panel`/`delete_panels` com status explícito e regeneração automática de `panels.json`
- [x] manter tabelas markdown canônicas, orientação de próximo passo e discrição sobre detalhes internos

**Definição de concluída:** os três agentes editam e apagam artefatos em qualquer status (inclusive aprovados) devolvendo a tabela atualizada e o próximo passo.

## Task Group 2 — Invalidação automática do downstream
**Objetivo:** manter painéis, previews e imagens finais coerentes após mudanças em cortes e painéis.

- [x] criar helper de invalidação cirúrgica por `cut_id` usando `RunPaths`
- [x] ao mudar ou apagar corte, remover painéis do corte, `render.json`, previews e PNG final afetados
- [x] ao mudar ou apagar painéis finalizados, remover PNG final afetado e marcar previews como `outdated`
- [x] preservar artefatos e previews de cortes não afetados

**Definição de concluída:** editar/apagar artefato aprovado invalida somente o downstream afetado e o estado de previews reflete a mudança.

## Task Group 3 — Team Coordinator
**Objetivo:** conduzir o chat em modo Coordinator mantendo o fluxo padrão de aprovação.

- [x] trocar o Team de `TeamMode.route` para `TeamMode.coordinate`
- [x] atualizar prompts e papel do Team para coordenar os três especialistas e preservar tabelas e próximos passos
- [x] manter aprovação explícita do usuário no fluxo padrão e descarte/finalização automáticos de subconjunto aprovado
- [x] preservar sessão persistida, reidratação dinâmica e contrato de retorno do turno

**Definição de concluída:** o Team coordena os especialistas em modo Coordinator sem alterar o fluxo padrão de aprovação.

## Task Group 4 — Modo autônomo explícito
**Objetivo:** conduzir sozinho as etapas do chat somente quando o usuário pedir explicitamente.

- [x] detectar pedidos explícitos de autonomia (PT/EN) por turno
- [x] injetar diretiva autônoma no contexto do Coordinator apenas nesse turno
- [x] limitar a autonomia às etapas do chat, mantendo Clear e troca de vídeo com confirmação
- [x] garantir retorno ao fluxo padrão no turno seguinte

**Definição de concluída:** um pedido explícito faz o coordenador concluir as etapas do chat sozinho naquele turno e o turno seguinte exige aprovação normal.

## Task Group 5 — Testes e validação
**Objetivo:** cobrir escrita flexível, invalidação, Coordinator e modo autônomo com fakes.

- [x] adaptar testes dos três agentes ao novo contrato de tools
- [x] testar invalidação cirúrgica de cortes e painéis (JSON, previews, `render.json` e PNGs)
- [x] testar Coordinator, detecção de autonomia e isolamento por turno com fakes
- [x] rodar `pytest -q`, `ruff check src tests` e validar regressão de API/frontend se houver mudança de UI

**Definição de concluída:** `pytest -q` e `ruff check src tests` verdes cobrindo escrita flexível, invalidação downstream, Coordinator e modo autônomo.
