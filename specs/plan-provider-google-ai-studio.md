# Provider Google AI Studio (Gemini)

Objetivo da fase: adicionar o Google AI Studio (Gemini) como provider de LLM no Kairo, com chave mascarada, teste de conexão e modelo Flash/Flash-Lite configurável, sem regredir OpenRouter/Groq/Ollama.

## Task Group 1 — Configuração e provider
**Objetivo:** permitir selecionar e construir modelos Gemini via Google AI Studio.

- [x] adicionar a dependência `google-genai` ao projeto e instalar no ambiente Poetry
- [x] adicionar `google` em `LLM_PROVIDERS`, `google_model` (`DEFAULT_GOOGLE_MODEL = "gemini-3.5-flash-lite"`, ajustável), `google_api_key` e `SECRET_FIELDS`/env `GOOGLE_API_KEY` em `config/settings.py`
- [x] implementar `build_model("google")` em `config/providers.py` com `agno.models.google.Gemini`, validando a chave e usando `max_output_tokens=DEFAULT_MAX_TOKENS`/temperatura
- [x] atualizar `config/checks.py` (`_MODEL_FIELDS["google"]`) para o teste de conexão e mensagem de chave ausente

**Definição de concluída:** `build_model("google")` cria o modelo Gemini, falha com erro claro sem chave e os demais providers continuam intactos.

## Task Group 2 — API e UI de Settings
**Objetivo:** configurar e testar o provider Google pela aba Settings.

- [x] incluir `google_model`/`google_api_key` em schemas e rota `/api/settings`, mantendo o segredo mascarado
- [x] adicionar "Google AI Studio" e campos de modelo/chave no `SettingsTab` e `api.ts`
- [x] cobrir salvar, limpar chave, `.env`, teste de conexão com draft e validação no backend/frontend

**Definição de concluída:** o usuário seleciona Google AI Studio, salva/testa o modelo e a chave sem ela aparecer na API ou na UI.

## Task Group 3 — Testes, documentação e validação
**Objetivo:** garantir regressão zero e documentar o uso do free tier.

- [x] adicionar testes de `settings`/`providers`/`checks` e API para Google usando fakes (sem chamar rede)
- [x] adicionar testes de componente do `SettingsTab` e atualizar fixtures
- [x] documentar `GOOGLE_API_KEY`, `KAIRO_GOOGLE_MODEL` e o fluxo de teste no `.env.example`/README
- [x] rodar `pytest -q`, `ruff check src tests`, `npm --prefix frontend test` e `npm --prefix frontend run build`

**Definição de concluída:** suítes Python/frontend verdes e configuração Google documentada para teste manual com Flash-Lite.
