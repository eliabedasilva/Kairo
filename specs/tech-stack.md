# Kairo — Tech Stack

Python >=3.12, Poetry, layout `src/` (`tool.poetry.packages = [{include="kairo", from="src"}]`).

## Core

### `faster-whisper` — transcrição com timestamps
**Por quê:** reimplementação do Whisper com CTranslate2, 3-4x mais rápida que `openai-whisper`, roda em CPU com `int8`.
- 100% local, sem API key, sem custo por minuto, sem vazar dado do cliente.
- Retorna `segments: {start, end, text}` direto, base para quebrar em 6 falas e extrair frames.
- `pip install`, reproduzível no Windows e no Streamlit Cloud.

**Rejeitados:** `openai-whisper` original (lento em CPU), `whisper.cpp` (rápido, mas build C++ complica setup), Whisper API / AssemblyAI (custo recorrente + chave + internet).

**Trade-off:** modelo `small/base` rápido mas erra gíria/nomes. `medium` acerta mais, pesa ~1GB. MVP trava `small` com flag para trocar.

### `opencv-python` — extração de frames (olhos)
**Por quê:**
- `VideoCapture.set(timestamp)` → frame exato do meio da frase.
- Traz ffmpeg embutido, sem pedir para instalar `ffmpeg.exe` no Windows.
- Abre roadmap de visão (face-detect para centralizar crop).

**Rejeitados:** `moviepy` (pesado/lento, feito para editar), chamar `ffmpeg` binário na mão (quebra em Windows/Cloud).

### `Pillow` — montagem + legenda (mão)
**Por quê:**
- Grade 2x3 1080x1620 pixel-perfect, colada sem gaps.
- Legenda meme exige `draw.text(..., stroke_width, stroke_fill)` + wrap centralizado. OpenCV usa fonte Hershey, fica amador.
- Leve, mesma API no Windows e Cloud.

Divisão: `OpenCV = pega frame / Pillow = cola + legenda`.

### Seleção de história — heurística + LLM (rerank)
**Heurística (peneira, determinística):**
- Junta segmentos em frases (5-20 palavras), janela deslizante de 6 frases.
- Score barato: cabe? (25-70s, 60-130 palavras) + gancho? (lista ~40 palavras: pergunta, número, contraste) + fecha? (frase final curta/conclusiva) − penalidades (buraco >3s, frase cortada, frames colados <2s).
- Top 5 janelas. ~30 linhas, testável com `pytest`, offline.

**LLM (juiz, 1 call com output estruturado JSON):**
- Recebe só as 5 janelas (~500 palavras), escolhe a melhor e ajusta as 6 legendas para caber no meme.
- Provedores via LangChain `BaseChatModel`: `Ollama` default local (grátis/privado) ↔ `OpenRouter` opt-in (qualidade). Troca por env var.
- Sem agente no MVP. `create_agent`/LangGraph seria loop com tools sem tool para chamar: mais custo, latência e flakiness. `with_structured_output` resolve com 1 call.
- Fallback automático para heurística pura se sem modelo/chave. Demo nunca quebra.
- Roadmap v2: agente com tools para vídeos longos (2h), análise de energia de áudio.

**Rejeitado v1:** 100% LLM sem filtro (estoura contexto/custo em vídeo longo), 100% heurística sem LLM (não entende ironia/história real).

### `langchain` (apenas `langchain-core` + providers)
Uso restrito a abstração de chat model + structured output. Sem graph, sem memória, sem chain complexa no MVP.

## Interfaces (casca fina, sem lógica)

### `typer` — CLI
- `kairo video.mp4 -o saida.png --grid 2x3 --provider ollama|openrouter|off`
- Type hints geram `--help` sozinho. Moderno vs `argparse` verboso.
- Rejeitados: `argparse` (datado), `click` (bom, mas Typer é sucessor com menos boilerplate).

### `streamlit` — demo `app.py`
- Escolhido sobre `gradio` porque parece produto: sidebar (upload, grid, estilo legenda), preview dos 6 frames, download, galeria. Vende melhor para freela e mostra app usável para recrutador.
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
