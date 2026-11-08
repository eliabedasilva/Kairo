# Kairo — Roadmap

## Direção

Kairo será um web app local, com front-end e back-end próprios, pensado para uma pessoa usar localmente. A interface terá dois fluxos para gerar imagens-cortes:

1. **Guiado por chat:** o usuário conversa com um time de agents Agno sobre a transcrição, os cortes e o ranking, e orienta quais cortes quer gerar.
2. **Geração direta:** o usuário escolhe o vídeo e o idioma, inicia o processamento, acompanha as etapas e acessa as imagens geradas para baixar.

O time Agno está confirmado inicialmente para o fluxo de chat. A estratégia de agents no fluxo direto será definida depois que os agents estiverem especificados e validados. As implementações atuais de `agent_find` e `agent_rank` são uma base experimental, não uma solução de qualidade aceita: seu retrabalho está previsto antes da implementação do time. A abordagem técnica e os novos critérios de qualidade serão definidos no plano dessa fase.

As fases 0–5 registram a fundação já construída. As fases seguintes substituem o antigo plano de demo Streamlit. Cada fase deve terminar com um artefato demonstrável, sem antecipar detalhes que pertencem ao plano da fase.

## Fase 0 — Setup base
**Objetivo:** repo clonável roda teste em 3 comandos.
- [x] `pyproject.toml` com deps: `faster-whisper`, `numpy`, `opencv-python`, `Pillow`, `typer`, `streamlit`, `langchain-core`, `pytest`, `ruff`
- [x] `pytest` verde com smoke test em `src/kairo/`
- [x] pastas `data/videos/`, `data/transcripts/`, `data/outputs/` (ignoradas) + `docs/` para saídas
- **Done:** `poetry install && pytest` passa em Windows limpo.

## Fase 1 — Render fake 2x3
**Objetivo:** definir o layout da imagem-recorte.
- [x] `src/kairo/render.py`: `render_grid(frames, subtitles, width=1080, height=1620, subtitle_color="yellow") -> Image`, grade 2x3 colada e legenda com contorno preto
- [x] script fake com 6 cores + 6 frases da referência → `docs/mockups/v1_render_fake.png`
- [x] validação visual aprovada
- **Done:** imagem fake aprovada, sem vídeo ou modelo.

## Fase 2 — Transcrição
**Objetivo:** áudio → segmentos com tempo.
- [x] `src/kairo/transcribe.py` via `faster-whisper`
- [x] teste com mock do modelo, sem baixar pesos no CI
- [x] transcrição de vídeos reais salva em JSON
- **Done:** transcrição retorna segmentos com `start`, `end` e `text`.

## Fase 3 — Agent find
**Objetivo:** transcrição → cortes candidatos.
- [x] `src/kairo/agent_find.py`: produz candidatos com `id`, tempos, texto e razão
- [x] integração com os providers então selecionados e persistência dos cortes
- [x] validação com transcrições reais e teste com agent fake
- **Done:** primeira versão executada em vídeos reais. Isso não valida a qualidade da implementação atual, que será retrabalhada na Fase 7.

## Fase 4 — Agent rank
**Objetivo:** candidatos → ranking e sugestão de legendas.
- [x] `src/kairo/agent_rank.py`: ordena os cortes e fornece winner, razão e seis legendas
- [x] teste com agent fake e validação com dados reais
- **Done:** primeira versão executada com dados reais e saída compatível com o render. A qualidade da implementação atual será reavaliada e retrabalhada na Fase 7.

## Fase 5 — Pipeline + CLI
**Objetivo:** ligar transcrição, seleção, extração de frames e render.
- [x] `src/kairo/pipeline.py`: executa o fluxo e permite escolher um ou mais cortes
- [x] `src/kairo/frames.py`: seleção de frame por janela/score e crop para a grade
- [x] `cli.py` com `typer` e opções para idioma, corte e transcript
- [x] testes do pipeline e frames com dados fakes
- [x] validação do resultado em vídeo real
- **Done:** pipeline e CLI funcionais, servindo como base para os fluxos do app.

## Fase 6 — Especificação e fundação do app local
**Objetivo:** alinhar as specs ao novo produto e estabelecer a base técnica local.
- [ ] atualizar `mission.md` e `tech-stack.md` para refletir o web app local e seus dois fluxos
- [ ] definir arquitetura e tecnologias de front-end e back-end, sem assumir a stack atual
- [ ] definir armazenamento local seguro para API keys e configuração dos providers
- [ ] definir contratos compartilhados para execução, etapas/progresso, resultados e interação com o back-end
- [ ] decidir o papel do CLI existente no produto replanejado
- **Done:** specs alinhadas e esqueleto local front-end/back-end inicia em ambiente limpo.

## Fase 7 — Retrabalho dos agents existentes
**Objetivo:** substituir as implementações insatisfatórias de find e rank por agents adequados à nova versão.
- [ ] diagnosticar os problemas de `agent_find` e `agent_rank` atuais e definir critérios de qualidade no plano desta fase
- [ ] definir no plano a abordagem de implementação, incluindo o framework dos agents e seus contratos
- [ ] retrabalhar ou substituir find e rank de acordo com o diagnóstico, sem considerar o comportamento legado como requisito
- [ ] cobrir os comportamentos com testes usando doubles/fakes e validar a qualidade com providers reais
- **Done:** as capacidades de find e rank foram refeitas e validadas segundo os critérios definidos nesta fase, prontas para serem avaliadas na composição do time.

## Fase 8 — Time de agents para o fluxo de chat
**Objetivo:** compor e validar a equipe Agno sobre as capacidades de agents retrabalhadas.
- [ ] definir os papéis, responsabilidades, ferramentas e contexto dos agents no plano desta fase
- [ ] implementar o time Agno independentemente da interface
- [ ] validar os comportamentos com doubles/fakes, sem chamadas a modelos nos testes automatizados
- [ ] validar o fluxo com provider real antes de integrá-lo à interface
- **Done:** o back-end consegue conduzir uma interação guiada e devolver estado/resultados que a interface poderá apresentar.

## Fase 9 — Fluxo guiado por chat
**Objetivo:** permitir que o usuário converse com o time de agents e oriente a geração.
- [ ] interface de chat acessível pela navegação principal
- [ ] permitir discutir transcrição, cortes e ranking e orientar quais cortes serão gerados
- [ ] apresentar respostas e resultados do fluxo ao usuário
- **Done:** usuário consegue orientar uma execução pelo chat e acessar as imagens-cortes resultantes.

## Fase 10 — Fluxo de geração direta
**Objetivo:** gerar imagens-cortes sem orientar o processo por chat.
- [ ] selecionar vídeo e idioma e iniciar a geração
- [ ] apresentar feedback do andamento e da etapa atual durante o processamento
- [ ] decidir nesta fase como os agents validados serão usados neste fluxo; não assumir que ele precisa de um time
- [ ] apresentar imagens geradas e permitir baixá-las
- **Done:** usuário consegue iniciar a geração direta, acompanhar o fluxo e baixar os resultados.

## Fase 11 — Qualidade geral e entrega local
**Objetivo:** tornar a experiência completa, clara e fácil de executar localmente.
- [ ] completar estados de carregamento, progresso, sucesso, vazio e erro dos dois fluxos
- [ ] validar os caminhos principais com testes automatizados e execução local limpa
- [ ] atualizar README com instalação, configuração local, uso dos fluxos, armazenamento de API keys, arquitetura e limitações
- [ ] incluir exemplos demonstráveis sem vídeo pesado ou segredo no repositório
- **Done:** uma pessoa consegue instalar, configurar e usar ambos os fluxos localmente com documentação clara.

## Fora deste roadmap
- Deploy cloud multiusuário, autenticação, filas distribuídas e requisitos de escala
- Download direto de YouTube/TikTok, processamento de vídeos de horas e batch de pastas
- Editor visual avançado e estilos adicionais de imagem além do escopo definido nas fases
