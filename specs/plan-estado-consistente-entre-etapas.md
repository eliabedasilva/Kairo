# Fase 4 — Estado consistente entre etapas e tools resilientes

Objetivo da fase: eliminar snapshots antigos entre especialistas em turnos multi-etapa e tornar previsíveis as respostas das tools a chamadas inválidas, reduzindo retries e ruído nos logs sem perder os guardrails.

## Task Group 1 — Estado fresco entre delegações
**Objetivo:** fazer cada especialista ler o estado persistido atual antes de agir no mesmo turno.

- [x] mapear os membros e closures de tools que carregam estado apenas na construção (transcrição, cortes e painéis)
- [x] reidratar estado e contexto do especialista a cada delegação ou reconstruir o membro antes da etapa seguinte
- [x] garantir que Find Agent → Panels Agent no mesmo turno enxergue `cuts.json`/`reviewed.json` recém-gravados
- [x] preservar sessão persistida, histórico do Team e contrato de retorno de `run_team_turn`

**Definição de concluída:** um turno fake que cria cortes e depois painéis vê o corte recém-criado sem responder “no finalized cuts exist”.

## Task Group 2 — Guardrails previsíveis e sem traceback
**Objetivo:** manter a proteção dos dados sem transformar erro previsível de uso em exceção barulhenta.

- [x] definir respostas amigáveis/idempotentes para sugestão idêntica, segmento já apagado, corte duplicado, `cut_id` ausente e painel fora do corte
- [x] evitar tracebacks de `ValueError`/Pydantic nos casos previsíveis mantendo validações de segurança
- [x] atualizar docstrings, prompts e testes dos três agentes para o novo comportamento
- [x] impedir chamadas duplicadas desnecessárias e retries em loop quando a operação já foi aplicada

**Definição de concluída:** operações previsíveis inválidas devolvem mensagem acionável sem traceback e o estado persistido permanece íntegro.

## Task Group 3 — Orquestração autônoma e validação
**Objetivo:** concluir revisão → cortes → painéis no mesmo turno sem criar artefatos extras nem estourar quota.

- [x] ajustar o Coordinator para orquestrar dependências em sequência e nunca criar cortes/candidatos extras para “corrigir” estado que já foi gravado
- [x] limitar iterações/retries e propagar falhas de provider (como 429) com mensagem clara sem repetir etapas concluídas
- [x] testar com fakes o turno autônomo completo e a regressão do fluxo padrão etapa por etapa
- [x] rodar `pytest -q`, `ruff check src tests` e validar testes/build do frontend quando houver mudança de UI

**Definição de concluída:** o fluxo autônomo fake fecha as três etapas no mesmo turno com estado consistente e o fluxo padrão continua pedindo aprovação do usuário.
