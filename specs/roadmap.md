# Kairo — Roadmap

Ordem: visualizar primeiro (render fake) → dado real (transcribe) → agente (find + rank via create_agent/Ollama) → ligação (pipeline/CLI) → demo (app/README).

Cada fase termina com um artefato demonstrável. Nada de fase gigante.

## Fase 0 — Setup base
**Objetivo:** repo clonável roda teste em 3 comandos.
- [x] `pyproject.toml` com deps: `faster-whisper`, `numpy`, `opencv-python`, `Pillow`, `typer`, `streamlit`, `langchain-core`, `pytest`, `ruff`
- [x] `pytest` verde com smoke test em `src/kairo/`
- [x] pastas `data/videos/`, `data/transcripts/`, `data/outputs/` (ignoradas) + `docs/` para saídas
- **Done:** `poetry install && pytest` passa em Windows limpo.

## Fase 1 — Render fake 2x3 (visual travado)
**Objetivo:** definir o layout igual à referência real.
- [x] `src/kairo/render.py`: `render_grid(frames, subtitles, width=1080, height=1620, subtitle_color="yellow") -> Image`, 2x3 colada, legenda com `stroke_width` preto, contrato rígido 6+6
- [x] script fake com 6 cores + 6 frases da referência → `docs/mockups/v1_render_fake.png`
- [x] validação visual: legível, fiel à referência (aprovada pelo dono)
- **Done:** imagem fake aprovada. Sem vídeo, sem modelo.

## Fase 2 — Transcribe real
**Objetivo:** áudio → segmentos com tempo.
- [x] `src/kairo/transcribe.py`: `transcribe(path, model="small", language="pt") -> list[{start, end, text}]` via `faster-whisper`, decode por `ffmpeg` (workaround `av>=15`)
- [x] roda no vídeo real `data/videos/Breaking Bad - This Is Not Meth.mp4` (~2:30, `language="en"`), salva `data/transcripts/breaking-bad.json` (32 segmentos)
- [x] teste com mock do modelo, sem baixar peso no CI
- **Done:** transcript real cobre o vídeo inteiro com start/end/text.

## Fase 3 — Agente find (cortes candidatos)
**Objetivo:** transcript → 1-3 cortes completos via `create_agent` (LangChain).
- [x] `src/kairo/agent_find.py`: input transcript `[{start,end,text}]`, output 1-3 candidatos `[{id,start,end,text,reason}]` via `create_agent` + tool `save_cuts_tool(cuts)` que persiste JSON em `data/outputs/cuts.json`
- [x] provider `OLLAMA` (`gpt-oss:120b-cloud`) default ↔ `OPENROUTER` (`nvidia/nemotron-3-ultra-550b-a55b:free`) opt-in via env, sem fallback heurística — heurística descartada
- [x] roda nos transcripts reais `breaking-bad.json` (EN, 32 segs) → `docs/review/fase3_cuts.json` (3 cortes) e `mr-robot.json` (PT, 70 segs, 4min c/ trecho sem fala) → `docs/review/fase3_mrrobot_cuts.json` (3 cortes, pula gaps 40-151s/195-257s)
- [x] teste com agente fake (sem LLM no CI), `pytest -q` verde
- **Done:** agente curador (qualidade>quantidade, 1-3 max, proibido filler/1-fala) entrega blocos ~20-50s com setup+payoff juntos, persistidos em JSON.

## Fase 4 — Agente rank (top-N + 6 legendas)
**Objetivo:** candidatos → rankeado + sugestão inicial pronta pro render, com escolha pelo usuário.
- [x] `src/kairo/agent_rank.py`: input `cuts.json` + transcript full como contexto, output `{ranked_ids, winner_id, subtitles[6], reason}` via `create_agent`
- [x] `winner` é sugestão inicial; `ranked_ids` + reasons alimentam escolha no CLI/App (não gera winner direto sem mostrar lista)
- [x] regra legenda “5-12 palavras, sem cortar ideia”, 6 legendas com timestamp real para `render_grid` Fase 1
- **Done:** rank com 3 cortes BB + 3 MR, `fase4_winner.json` válido com Q1 gancho + Q6 fechamento (winner 3 aceito como sugestão, twist em último expõe fragmentação Fase 3).

## Fase 5 — Pipeline + CLI
**Objetivo:** ligar tudo em 1 comando, com escolha de corte.
- [ ] `src/kairo/pipeline.py`: `run(video, grid=2x3, provider=ollama|openrouter, cut=winner|id|all) -> png(s)` (transcribe → agent_find → agent_rank → [escolha] → frames via OpenCV no meio da frase → render)
- [ ] `src/kairo/frames.py`: extrai frame no `mid=(start+end)/2`, crop quadrado com face-detect (Haar/OpenCV, sem dep nova) e fallback para crop central quando nenhum rosto for encontrado
- [ ] `cli.py` com `typer`: default mostra lista rankeada e gera `winner`; `--cut <id>` gera um específico, `--all` gera todos; `--language` (default `pt`) e `--transcript` (reusa JSON salvo, sempre salvo em `data/outputs/`)
- **Done:** `kairo video.mp4 -o saida.png` gera winner; `--all` gera 1 png por corte (requer Ollama local ou chave OpenRouter).

## Fase 6 — App + documentação
**Objetivo:** demo utilizável com escolha entre rankeados e documentação completa.
- [ ] `app.py` Streamlit casca fina: upload → lista rankeada (radio id + reason + tempos + texto) → preview 6 quadros do selecionado (default winner) → ajustes (tamanho fonte) → download + modo manual (ajustar início/fim)
- [ ] `examples/` com 3 pares entrada/saída + `README.md` (problema, demo, 3 comandos, arquitetura, limitações, roadmap v2)
- [ ] teste de clone limpo
- **Done:** demo funcional permite escolher qualquer corte rankeado + README documenta entrada, saída e arquitetura. Critérios de `mission.md` marcados.

## Pós-MVP (v2, fora deste roadmap)
- Download YouTube/TikTok, vídeos 2h com chunking, batch pasta inteira, estilos de legenda, deploy Cloud com fila, métricas de viralidade.
