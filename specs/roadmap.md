# Roadmap — Kairo

## Fase 1 — UI: correções e refinamento visual
**Objetivo:** corrigir os incômodos visuais do app e aplicar uma identidade mais branda e harmônica nos dois temas.

- [x] corrigir o salto de layout do conteúdo ao abrir/fechar o menu lateral
- [x] adicionar scroll vertical às tabelas markdown do chat, preservando o scroll horizontal
- [x] aplicar paletas mais brandas e harmônicas para os temas claro e escuro
- [x] revisar layout e tipografia (espaçamentos, hierarquia e consistência entre abas)
- [x] validar contraste e cobrir as mudanças com testes de componente

**Definição de concluída:** o menu lateral abre e fecha sem deslocar o conteúdo, tabelas grandes rolam dentro do chat e os dois temas usam a nova paleta com contraste adequado.

## Fase 2 — Comportamento dos agentes
**Objetivo:** fazer os agentes entregarem o artefato atualizado após cada alteração e guiarem o usuário pelo workflow sem expor detalhes internos.

- [x] todos os agentes devolvem o artefato atualizado em tabela markdown após salvar alterações (transcrição, cortes e painéis)
- [x] remover menções a nomes e detalhes de tools das respostas dos agentes
- [x] orientar o próximo passo do workflow ao concluir uma etapa (ex.: revisão concluída → iniciar cortes)
- [x] cobrir os novos comportamentos com testes usando agentes/fakes

**Definição de concluída:** após cada alteração salva o agente exibe a tabela atualizada do artefato e, ao fechar a etapa, indica o próximo passo sem citar tools.

## Fase 3 — Artefatos flexíveis e coordenação autônoma
**Objetivo:** permitir que os agentes escrevam, editem e apaguem artefatos em qualquer status e que o Team coordene as etapas de forma autônoma quando solicitado.

- [x] substituir o contrato rígido propose/decide/finalize por tools flexíveis de escrita, edição e exclusão por etapa, válidas em qualquer status (inclusive aprovados)
- [x] invalidar automaticamente os artefatos downstream: mudanças em cortes invalidam painéis afetados; mudanças em painéis deixam previews outdated e removem imagens finais antigas
- [x] mudar o Team de Router para Coordinator mantendo o fluxo padrão com aprovação do usuário
- [x] implementar o modo "faça tudo sozinho" sob pedido explícito, limitado às etapas do chat; Clear e troca de vídeo continuam exigindo confirmação
- [x] cobrir escrita flexível, invalidação downstream e coordenação com testes

**Definição de concluída:** um agente consegue editar ou apagar artefatos já aprovados com o downstream invalidado corretamente, e o coordenador conduz o chat sozinho quando solicitado sem alterar o fluxo padrão.

## Fase 4 — Estado consistente entre etapas e tools resilientes
**Objetivo:** garantir que cada etapa delegada enxergue os artefatos persistidos atualizados e que chamadas inválidas previsíveis retornem erros claros sem poluir os logs.

- [x] recarregar estado e contexto dos especialistas antes de cada delegação em turnos multi-etapa, sem snapshots antigos entre Find e Panels
- [x] transformar validações previsíveis das tools (sugestão idêntica, segmento já apagado, corte duplicado, argumento ausente, painel fora do corte) em respostas claras ou no-ops seguros, sem traceback
- [x] evitar retries/cortes extras quando o downstream reportar estado desatualizado e limitar iterações em turnos autônomos
- [x] cobrir com testes fake o fluxo autônomo completo revisão → cortes → painéis e a regressão do fluxo padrão etapa por etapa

**Definição de concluída:** um pedido autônomo executa revisão, cortes e painéis no mesmo turno com estado fresco, sem erros de snapshot antigo nem tracebacks de validação previsível, e o fluxo padrão continua exigindo aprovação do usuário.

## Fase 5 — UI: contraste, previews e agent header dinâmico
**Objetivo:** corrigir o contraste do tema escuro e elevar a experiência visual do chat e dos Previews com opções de layout, header por agente e tempo decorrido nas respostas.

- [x] corrigir o contraste dos textos sobre superfícies de destaque no tema escuro (bolha do usuário e botões primários), mantendo legibilidade nos dois temas
- [x] apresentar pelo menos três opções visuais para a aba Previews, registrar a escolha do dono e implementar o layout escolhido
- [x] dar identidade visual a cada agente no chat (Kairo Team, Transcription Review Agent, Find Agent e Panels Agent) com cor própria, animação de onda e reflexo de luz enquanto trabalha
- [x] mostrar em tempo real qual agente está ativo durante a execução do chat, mantendo o fluxo síncrono atual como fallback
- [x] exibir o tempo decorrido ao final de cada resposta do agente e cobrir a fase com testes

**Definição de concluída:** os dois temas têm contraste adequado, os Previews usam o layout escolhido, o chat identifica o agente ativo em tempo real com cor, onda e reflexo de luz sem quebrar o fluxo síncrono e cada resposta do agente exibe seu tempo decorrido.

## Fase 6 — Servidor MCP
**Objetivo:** expor o pipeline como um servidor MCP local via stdio para que um agente externo orquestre os sub-agentes e as etapas determinísticas.

- [ ] criar o servidor MCP local via stdio (console script `kairo-mcp`)
- [ ] expor os 3 sub-agentes como tools one-shot (reply + estado) e as etapas determinísticas (estado, upload, transcrição, previews, seleção, render)
- [ ] manter o Agno Team fora do caminho MCP e a web app funcionando como interface alternativa
- [ ] adicionar lock entre processos no `RunWorkspace` para app web e MCP rodando juntos
- [ ] validar com testes usando sub-agentes fake e documentar a configuração em clientes MCP

**Definição de concluída:** um cliente MCP externo inicia o `kairo-mcp`, executa o pipeline completo (transcrição → revisão → cortes → painéis → previews/render) chamando as tools, e a web app continua funcionando normalmente.
