# Phase 5 — Pipeline + CLI (com escolha de corte)

## Goal
Ligar tudo em 1 comando: vídeo → png 2x3, com escolha de corte e crop com rosto. Done do roadmap Fase 5.

## Contexto
- Ver `specs/mission.md` (output 2x3), `specs/roadmap.md` Fase 5 e `specs/phase-3-agent-find/plan.md` + `specs/phase-4-agent-rank/plan.md`.
- Decisões travadas com dono: 1) `run(video, grid=2x3, provider, cut=winner|id|all)`. 2) CLI default lista + gera winner, `--cut <id>`, `--all`. 3) `frames.py` com face-detect Haar embutido + fallback central, sem dep nova. 4) `.env.example` com `KAIRO_OLLAMA_MODEL` / `OPENROUTER_API_KEY` / `KAIRO_OPENROUTER_MODEL`.

## Tasks
- [x] 1. **Frames com rosto** — `src/kairo/frames.py` com `extract_frame(video, timestamp)` + `square_crop(img)` via Haar (`cv2.data.haarcascades`) e fallback central. Toca: `src/kairo/frames.py`.
- [x] 2. **Teste frames** — `tests/test_frames.py` com frames sintéticos (sem vídeo real, sem LLM). Checa tamanho quadrado + fallback sem rosto. Toca: `tests/test_frames.py`.
- [x] 3. **Pipeline** — `src/kairo/pipeline.py` com `run(video, provider, cut)` (transcribe → find → rank → escolha → frames → render). Aceita `find/rank` injetados p/ teste. Toca: `src/kairo/pipeline.py`.
- [x] 4. **Teste pipeline** — `tests/test_pipeline.py` com transcribe/find/rank fakes. Checa png 1080x1620 + `cut=id/all`. Toca: `tests/test_pipeline.py`.
- [x] 5. **CLI** — `cli.py` com `typer`: `kairo video.mp4 -o out.png [--provider] [--cut] [--all] [--language] [--transcript]`. Toca: `cli.py`.
- [x] 6. **Rodar no real** — `breaking-bad.mp4 --language en` → `docs/review/fase5_bb.png` (winner) + `--all` → `fase5_all.png`. Toca: `docs/review/` (local).
- [x] 7. **Best-frame janela+score** — `list_candidates(start,end,n=5,margin=0.15)` + `score_frame (Laplacian + bônus rosto 300 - penalidade exposição)` + `extract_best_frame(video,start,end)`; `pipeline.py` usa `start/end` em vez de `mid`. Toca: `src/kairo/frames.py`, `src/kairo/pipeline.py`.
- [x] 8. **Crop headroom sem dep nova** — olhos a ~35% do topo, fallback terço-superior p/ retrato, 1 crop final p/ célula quadrada. Toca: `src/kairo/frames.py: square_crop`.
- [x] 9. **Testes novos** — candidatos, score nítido+rosto, best-frame, headroom; `test_pipeline` mocka `extract_best_frame`. Toca: `tests/test_frames.py`, `tests/test_pipeline.py`.

## Validar
- `poetry run pytest -q` → verde (sem LLM/modelo no CI)
- `poetry run ruff check src tests`
- `docs/review/fase5_bb.png` legível no celular, legenda corresponde ao frame

## Fora de escopo
- App Streamlit, examples/README (Fase 6). Download YouTube, batch pasta, estilos (v2).

## Dúvidas
- Nenhuma. Haar primeiro; se rosto falhar em vídeo escuro, DNN fica p/ v2.
