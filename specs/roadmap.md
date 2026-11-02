# Kairo — Roadmap

Ordem: visualizar primeiro (render fake) → dado real (transcribe) → risco maior (heurística) → refinamento (LLM) → ligação (pipeline/CLI) → demo (app/README).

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

## Fase 3 — Heurística top-5 (risco principal)
**Objetivo:** responder “a peneira acha história?”.
- [ ] `src/kairo/select_heuristic.py`: frases (5-20 palavras) → janelas de 6 → score (cabe 25-70s/60-130 palavras + gancho + fecha − buraco>3s/frames<2s) → top 5
- [ ] roda nos 3 transcripts reais → renderiza cada janela com Fase 1 → `docs/review/fase3_*.png` (15 imagens)
- [ ] avaliação: quantas têm gancho no Q1 e fechamento no Q6?
- **Done:** decisão Go/No-Go. Se <2/3 prestarem, ajustar pesos ou usar LLM full. Sem LLM ainda.

## Fase 4 — LLM rerank (juiz)
**Objetivo:** 5 janelas → 1 final + 6 legendas lapidadas.
- [ ] `src/kairo/select_llm.py`: input top-5, output JSON `{window_id, subtitles[6], reason}` via `with_structured_output`
- [ ] provider abstraído: `OLLAMA` default local ↔ `OPENROUTER` opt-in via env, fallback para heurística pura se sem modelo/chave
- [ ] prompt PT-BR + regra “5-12 palavras por legenda, sem cortar ideia”
- **Done:** nos mesmos 3 vídeos, LLM escolhe melhor que heurística pura (avaliação comparativa) e demo funciona offline.

## Fase 5 — Pipeline + CLI
**Objetivo:** ligar tudo em 1 comando.
- [ ] `src/kairo/pipeline.py`: `run(video, grid=2x3, provider=off/ollama/openrouter) -> png` (transcribe → heurística → [llm] → frames via OpenCV no meio da frase → render)
- [ ] `src/kairo/frames.py`: extrai frame no `mid=(start+end)/2`, crop quadrado central
- [ ] `cli.py` com `typer`
- **Done:** `kairo video.mp4 -o saida.png` gera 3 saídas end-to-end (modo `--provider off` funciona sem internet).

## Fase 6 — App + documentação
**Objetivo:** demo utilizável e documentação completa.
- [ ] `app.py` Streamlit casca fina: upload → preview 6 quadros → ajustes (tamanho fonte) → download + modo manual (ajustar início/fim)
- [ ] `examples/` com 3 pares entrada/saída + `README.md` (problema, demo, 3 comandos, arquitetura, limitações, roadmap v2)
- [ ] teste de clone limpo
- **Done:** demo funcional + README documenta entrada, saída e arquitetura. Critérios de `mission.md` marcados.

## Pós-MVP (v2, fora deste roadmap)
- Download YouTube/TikTok, vídeos 2h com agente + tools, face-detect crop, batch pasta inteira, estilos de legenda, deploy Cloud com fila, métricas de viralidade.
