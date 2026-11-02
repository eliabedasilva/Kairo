# Phase 1 — Render fake 2x3

## Goal
Gerar imagem 2x3 com legenda estilo referência (texto com stroke direto no frame). Done do roadmap Fase 1.

## Contexto
- Ver `specs/mission.md` (output 2x3) e `specs/tech-stack.md` (Pillow).
- Decisões travadas com dono: 1) dimensões parametrizáveis, padrão 1080x1620. 2) legenda igual referência (stroke direto, sem barra). 3) cor parametrizável, padrão amarelo. 4) Arial Bold + wrap centralizado. 5) contrato rígido 6+6.

## Tasks
- [x] 1. **Contrato render** — `src/kairo/render.py` com `render_grid(frames, subtitles, width=1080, height=1620, subtitle_color="yellow") -> Image`. Valida 6+6, ValueError se diferente. Toca: `src/kairo/render.py`.
- [x] 2. **Texto meme** — wrap centralizado, fonte Arial Bold com fallback, `stroke_width` preto, 2 linhas max por quadro. Toca: `src/kairo/render.py`.
- [x] 3. **Teste unitário** — `tests/test_render.py` com 6 imagens sólidas + 6 frases, checa tamanho saída, modo RGB, ValueError com 5 frames. Sem vídeo real. Toca: `tests/test_render.py`.
- [x] 4. **Fake visual** — script gera `docs/mockups/v1_render_fake.png` com 6 cores + 6 frases da referência para validação no celular. Toca: `docs/mockups/v1_render_fake.png`.

## Validar
- `poetry run pytest tests/test_render.py -q` → verde
- `poetry run ruff check src tests`
- Abrir `docs/mockups/v1_render_fake.png` no celular: legível? igual referência?

## Fora de escopo
- Extrair frames de vídeo real, transcrição, LLM, CLI, Streamlit.

## Dúvidas
- Nenhuma. Amarelo único para os 6 no MVP; variação por quadro (gancho amarelo/resto branco) fica para v2 se preciso.
