# Roadmap — Kairo

## Fase 1 — UI: correções e refinamento visual
**Objetivo:** corrigir os incômodos visuais do app e aplicar uma identidade mais branda e harmônica nos dois temas.

- [ ] corrigir o salto de layout do conteúdo ao abrir/fechar o menu lateral
- [ ] adicionar scroll vertical às tabelas markdown do chat, preservando o scroll horizontal
- [ ] aplicar paletas mais brandas e harmônicas para os temas claro e escuro
- [ ] revisar layout e tipografia (espaçamentos, hierarquia e consistência entre abas)
- [ ] validar contraste e cobrir as mudanças com testes de componente

**Definição de concluída:** o menu lateral abre e fecha sem deslocar o conteúdo, tabelas grandes rolam dentro do chat e os dois temas usam a nova paleta com contraste adequado.

## Fase 2 — Comportamento dos agentes
**Objetivo:** fazer os agentes entregarem o artefato atualizado após cada alteração e guiarem o usuário pelo workflow sem expor detalhes internos.

- [ ] todos os agentes devolvem o artefato atualizado em tabela markdown após salvar alterações (transcrição, cortes e painéis)
- [ ] remover menções a nomes e detalhes de tools das respostas dos agentes
- [ ] orientar o próximo passo do workflow ao concluir uma etapa (ex.: revisão concluída → iniciar cortes)
- [ ] cobrir os novos comportamentos com testes usando agentes/fakes

**Definição de concluída:** após cada alteração salva o agente exibe a tabela atualizada do artefato e, ao fechar a etapa, indica o próximo passo sem citar tools.

## Fase 3 — Artefatos flexíveis e coordenação autônoma
**Objetivo:** permitir que os agentes escrevam, editem e apaguem artefatos em qualquer status e que o Team coordene as etapas de forma autônoma quando solicitado.

- [ ] substituir o contrato rígido propose/decide/finalize por tools flexíveis de escrita, edição e exclusão por etapa, válidas em qualquer status (inclusive aprovados)
- [ ] invalidar automaticamente os artefatos downstream: mudanças em cortes invalidam painéis afetados; mudanças em painéis deixam previews outdated e removem imagens finais antigas
- [ ] mudar o Team de Router para Coordinator mantendo o fluxo padrão com aprovação do usuário
- [ ] implementar o modo "faça tudo sozinho" sob pedido explícito, limitado às etapas do chat; Clear e troca de vídeo continuam exigindo confirmação
- [ ] cobrir escrita flexível, invalidação downstream e coordenação com testes

**Definição de concluída:** um agente consegue editar ou apagar artefatos já aprovados com o downstream invalidado corretamente, e o coordenador conduz o chat sozinho quando solicitado sem alterar o fluxo padrão.

## Fase 4 — Servidor MCP
**Objetivo:** expor o pipeline como um servidor MCP local via stdio para que um agente externo orquestre os sub-agentes e as etapas determinísticas.

- [ ] criar o servidor MCP local via stdio (console script `kairo-mcp`)
- [ ] expor os 3 sub-agentes como tools one-shot (reply + estado) e as etapas determinísticas (estado, upload, transcrição, previews, seleção, render)
- [ ] manter o Agno Team fora do caminho MCP e a web app funcionando como interface alternativa
- [ ] adicionar lock entre processos no `RunWorkspace` para app web e MCP rodando juntos
- [ ] validar com testes usando sub-agentes fake e documentar a configuração em clientes MCP

**Definição de concluída:** um cliente MCP externo inicia o `kairo-mcp`, executa o pipeline completo (transcrição → revisão → cortes → painéis → previews/render) chamando as tools, e a web app continua funcionando normalmente.
