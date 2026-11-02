# Phase 0 — Setup base

## Goal
Repo clonável roda `pytest` em 3 comandos. Done do roadmap Fase 0.

## Contexto
- Ver `specs/mission.md` (escopo MVP) e `specs/tech-stack.md` (deps travadas).
- Base atual: `pyproject.toml` vazio, `src/kairo/__init__.py` vazio, `specs/` com constituição.

## Tasks
- [ ] 1. **Deps no pyproject** — adicionar `faster-whisper`, `opencv-python`, `Pillow`, `typer`, `streamlit`, `langchain-core`, `pytest`. Toca: `pyproject.toml`.
- [ ] 2. **Smoke test** — criar `src/kairo/__init__.py` com `__version__` + `tests/test_smoke.py` que importa pacote. Toca: `src/kairo/__init__.py`, `tests/test_smoke.py`.
- [ ] 3. **Pastas de trabalho** — criar `examples/videos/.gitkeep`, `examples/transcripts/.gitkeep`, `docs/review/.gitkeep`. Toca: `examples/`, `docs/`.
- [ ] 4. **Sanidade Windows** — `poetry install && pytest` passa local.

## Validar
- `poetry install`
- `pytest -q` → verde
- `python -c "import kairo; print(kairo.__version__)"`

## Fora de escopo
- Baixar modelo Whisper, código de render/transcribe, Streamlit, CI.

## Dúvidas
- Nenhuma. Linter: `ruff` (decidido).
