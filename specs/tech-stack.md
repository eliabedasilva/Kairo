# Kairo — Tech Stack

Python >=3.12, Poetry, layout `src/` (`tool.poetry.packages = [{include="kairo", from="src"}]`).

## Core

### `faster-whisper` — transcrição com timestamps
**Por quê:** reimplementação do Whisper com CTranslate2, 3-4x mais rápida que `openai-whisper`, roda em CPU com `int8`.
- 100% local, sem API key, sem custo por minuto, sem envio de dados para terceiros.
- Retorna `segments: {start, end, text}` direto, base para quebrar em 6 falas e extrair frames.
- `pip install`, reproduzível no Windows e no Streamlit Cloud.

**Rejeitados:** `openai-whisper` original (lento em CPU), `whisper.cpp` (rápido, mas build C++ complica setup), Whisper API / AssemblyAI (custo recorrente + chave + internet).

**Trade-off:** modelo `small/base` rápido mas erra gíria/nomes. `medium` acerta mais, pesa ~1GB. MVP trava `small` com flag para trocar.

### `opencv-python` — extração de frames (olhos)
**Por quê:**
- `VideoCapture.set(timestamp)` → frame exato do meio da frase.
- Traz ffmpeg embutido, sem pedir para instalar `ffmpeg.exe` no Windows.
- Face-detect no MVP (Fase 5): Haar cascade embutido (`cv2.data.haarcascades`), sem dep nova; fallback para crop central quando nenhum rosto for encontrado.

**Rejeitados:** `moviepy` (pesado/lento, feito para editar), chamar `ffmpeg` binário na mão (quebra em Windows/Cloud).

### `Pillow` — montagem + legenda (mão)
**Por quê:**
- Grade 2x3 1080x1620 pixel-perfect, colada sem gaps.
- Legenda meme exige `draw.text(..., stroke_width, stroke_fill)` + wrap centralizado. OpenCV usa fonte Hershey, fica amador.
- Leve, mesma API no Windows e Cloud.

Divisão: `OpenCV = pega frame / Pillow = cola + legenda`.

### Seleção de história — agente `create_agent` (find + rank)
**Agente find (Fase 3):**
- Input transcript `[{start,end,text}]` completo como contexto, junta/quebra segmentos em momentos com assunto completo/início-fim.
- Tool `save_cuts` persiste candidatos em JSON (`data/outputs/cuts.json`).
- `create_agent` LangChain + `Ollama` local default ↔ `OpenRouter` opt-in via env (decisão dono). Heurística descartada, sem fallback.

**Agente rank (Fase 4):**
- Input `cuts.json` + transcript full, output `{ranked_ids, winner_id, subtitles[6], reason}`.
- MVP renderiza só `winner`, `ranked_ids` permite gerar qualquer/todos depois na UI.
- Regra legenda “5-12 palavras, sem cortar ideia”.

**Rejeitado:** heurística pura (não entende ironia/história, qualidade abaixo do aceitável na validação Fase 3).

### `langchain` (`langchain-core` + `langchain` + `langchain-ollama` + `langchain-openai` p/ OpenRouter)
Uso: `create_agent` + tools JSON + chat Ollama local / OpenRouter via env. Sem LangGraph full no MVP.

## Interfaces (casca fina, sem lógica)

### `typer` — CLI
- `kairo video.mp4 -o saida.png --grid 2x3 --provider ollama|openrouter|off`
- Type hints geram `--help` sozinho. Moderno vs `argparse` verboso.
- Rejeitados: `argparse` (datado), `click` (bom, mas Typer é sucessor com menos boilerplate).

### `streamlit` — demo `app.py`
- Escolhido sobre `gradio` por suportar layout de produto: sidebar (upload, estilo legenda), preview dos 6 quadros, download, galeria de exemplos.
- Regra: `app.py` e `cli.py` só chamam `kairo.pipeline.run()`. Zero regra de negócio na UI.

## Qualidade
- `pytest` no core (transcribe/select/frames/render com fixtures fakes, sem baixar modelo no teste).
- Formatação/lint padrão (ruff/black a definir).
- Estrutura alvo:
  ```
  src/kairo/transcribe.py
  src/kairo/select.py      # heuristica + rerank LLM
  src/kairo/frames.py
  src/kairo/render.py
  src/kairo/pipeline.py    # orquestra
  cli.py / app.py          # cascas
  ```

## Deploy / runtime
- Dev: Windows + CPU. Sem GPU obrigatória.
- Demo: Streamlit Cloud / HF Spaces (com secrets para OpenRouter, Ollama desabilitado no Cloud → fallback heurística).
- Sem Docker no MVP, sem banco, sem fila.
