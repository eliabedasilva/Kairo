# Fase 1 — UI: correções e refinamento visual

Objetivo da fase: corrigir os incômodos visuais do app e aplicar uma identidade mais branda e harmônica nos temas claro e escuro, sem mudar o comportamento.

## Task Group 1 — Estabilidade do menu lateral
**Objetivo:** abrir e fechar o menu lateral sem deslocar o conteúdo.

- [x] ajustar `.app-main` e `.app-shell[data-collapsed="true"]` em `frontend/src/app.css` para manter o `padding-top` estável e reservar espaço ao botão flutuante
- [x] revisar o layout no breakpoint móvel (`max-width: 720px`)
- [x] validar em teste de componente (`App.test.tsx`) e revisão visual que o conteúdo não pula ao alternar o menu

**Definição de concluída:** o menu lateral abre e fecha sem alterar a posição do conteúdo em desktop e mobile.

## Task Group 2 — Scroll nas tabelas do chat
**Objetivo:** conter tabelas grandes dentro do chat com scroll vertical e horizontal.

- [x] dar `max-height` e `overflow-y: auto` a `.table-scroll` em `frontend/src/app.css`, preservando `overflow-x: auto`
- [x] manter o wrapper `MarkdownTable` em `frontend/src/tabs/ChatTab.tsx` aplicado a toda tabela markdown
- [x] testar em `ChatTab.test.tsx` que toda tabela renderizada fica dentro de `.table-scroll`
- [x] validar que o scroll vertical não prende a rolagem do chat

**Definição de concluída:** toda tabela markdown enviada no chat rola vertical e horizontalmente dentro do próprio bloco sem esticar a conversa.

## Task Group 3 — Paletas dos dois temas
**Objetivo:** aplicar paletas mais brandas e harmônicas para claro e escuro.

- [x] revisar os tokens de `:root`/`[data-theme="dark"]` e `[data-theme="light"]` em `frontend/src/app.css` (superfícies, bordas, texto, acento, foco, sucesso e erro)
- [x] substituir cores fixas (`brand-text`, `unsaved-badge`, `field-error`, overlays e controles de preview) por tokens
- [x] garantir contraste legível dos textos e estados de foco/erro nos dois temas
- [x] cobrir a troca de tema em teste de componente

**Definição de concluída:** os dois temas usam apenas tokens da nova paleta, com contraste adequado para texto e estados.

## Task Group 4 — Layout, tipografia e validação
**Objetivo:** harmonizar espaçamento, hierarquia e tipografia entre as abas e fechar a fase com tudo verde.

- [x] revisar escala tipográfica e espaçamentos das abas Chat, Previews e Settings em `frontend/src/app.css`
- [x] alinhar botões, campos, banners, toasts e diálogos à nova hierarquia
- [x] ajustar os testes de componente afetados
- [x] rodar `npm --prefix frontend test` e `npm --prefix frontend run build` com tudo verde
- [x] validar visualmente os dois temas em desktop e mobile

**Definição de concluída:** as três abas compartilham a mesma escala tipográfica e espaçamento nos dois temas, com testes e build verdes.
