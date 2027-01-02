# Fase 5 — UI: contraste, previews e agent header dinâmico

Objetivo da fase: corrigir o contraste do tema escuro e evoluir a experiência visual do chat e dos Previews com opções de layout, header por agente com animação de onda em tempo real e tempo decorrido nas respostas. Layout de Previews escolhido: Opção A — Studio Grid (original). Avatar dos agentes escolhido: Drift Bot.

## Task Group 1 — Contraste no tema escuro
**Objetivo:** eliminar textos apagados em superfícies de destaque no tema escuro sem prejudicar o tema claro.

- [x] mapear os tokens de cor usados em bolhas do usuário, botões primários e superfícies com `accent` nos dois temas
- [x] ajustar os tokens do tema escuro (texto branco/claro e `accent` com contraste AA) e revisar o tema claro
- [x] cobrir a mudança com testes de tema/estilo e validar visualmente nos dois temas

**Definição de concluída:** bolha do usuário e botões primários não parecem apagados no dark e os textos sobre destaque mantêm contraste adequado nos dois temas.

## Task Group 2 — Opções de layout dos Previews
**Objetivo:** apresentar alternativas visuais para os Previews e implementar a escolhida pelo dono.

- [x] gerar pelo menos três opções visuais para os Previews (ex.: grid atual refinado, foco com filmstrip, contact sheet/loupe) em mockups estáticos ou código, ou usando ferramenta de design fornecida pelo dono
- [x] apresentar as opções com trade-offs e registrar a escolha do dono antes de implementar
- [x] implementar o layout escolhido preservando seleção de frames, geração, download e estados existentes
- [x] atualizar os testes da aba Previews para o novo layout e validar nos dois temas

**Definição de concluída:** três opções foram apresentadas, a escolha do dono está registrada e o layout escolhido funciona com a suíte de Previews verde.

## Task Group 3 — Agent header com identidade, onda e reflexo de luz
**Objetivo:** dar identidade visual e animações ao agente que está respondendo no chat.

- [x] definir paleta acessível e avatar Drift Bot (SVG) para Kairo Team, Transcription Review Agent, Find Agent e Panels Agent nos dois temas
- [x] aplicar cor, avatar e nome do agente ao header das mensagens persistidas e em andamento
- [x] implementar animação de onda e um reflexo/feixe de luz de período longo passando no avatar enquanto o agente trabalha, respeitando `prefers-reduced-motion` e acessibilidade

**Definição de concluída:** cada agente tem header com cor/avatar próprios, exibe animação de onda e reflexo de luz de período longo durante o trabalho nos dois temas.

## Task Group 4 — Streaming da atividade do chat
**Objetivo:** mostrar em tempo real qual agente está ativo durante a execução, sem quebrar o fluxo síncrono.

- [x] adicionar endpoint de streaming (SSE ou `fetch` stream) emitindo eventos de início/fim de agente a partir dos eventos do Agno Team
- [x] manter `/api/chat` síncrono como fallback preservando a persistência da conversa e o contrato atual
- [x] integrar o frontend ao stream para atualizar header/onda do agente ativo e tratar erro ou queda no meio do turno
- [x] cobrir com testes fake eventos de streaming, fallback síncrono e regressão do chat

**Definição de concluída:** durante um turno o chat destaca o agente ativo em tempo real e, se o stream falhar, o fluxo síncrono assume sem perder estado.

## Task Group 5 — Tempo decorrido e validação final
**Objetivo:** exibir a duração de cada resposta do agente e fechar a fase com a suíte completa verde.

- [x] medir a duração de cada turno do agente e persistir o tempo junto à mensagem do assistente no histórico
- [x] expor o tempo decorrido na API/histórico do chat e exibi-lo no rodapé de cada resposta do agente, inclusive após recarregar a conversa
- [x] atualizar schemas e testes de persistência/API do chat para o novo campo de duração
- [x] rodar `pytest -q`, `ruff check src tests`, `npm test` e `npm run build`

**Definição de concluída:** cada resposta do agente exibe seu tempo decorrido no rodapé, persistido entre recargas, com todos os testes e builds verdes.
