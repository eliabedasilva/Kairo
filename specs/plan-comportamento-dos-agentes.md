# Fase 2 — Comportamento dos agentes

Objetivo da fase: fazer os agentes entregarem o artefato atualizado em tabela após cada alteração salva e guiarem o usuário pelo workflow com linguagem de produto, sem expor detalhes internos das tools.

## Task Group 1 — Tabela do artefato atualizado
**Objetivo:** padronizar a entrega do artefato atualizado em tabela markdown.

- [x] criar formatadores markdown em `src/kairo/agents/` para transcrição revisada (`segment_id`, início, fim, texto), cortes (id, segmentos, tempos, título, status) e painéis (`cut_id`, P1–P6, tempos, texto)
- [x] incluir a tabela atualizada nos retornos das tools que salvam alterações (aplicar, editar, decidir, finalizar e excluir)
- [x] instruir os três agentes a responder com a tabela após salvar e a omiti-la quando só houver consulta
- [x] gerar a tabela a partir do artefato persistido (JSON reidratado), nunca da memória do modelo

**Definição de concluída:** toda alteração salva devolve ao chat a tabela markdown do artefato atualizado, fiel ao JSON persistido.

## Task Group 2 — Entrega em tabela por especialista
**Objetivo:** aplicar a entrega do artefato atualizado aos três especialistas.

- [x] Transcript Review: após `apply_change`, devolver a transcrição revisada em tabela
- [x] Find: após ajustes, decisões ou finalização de cortes, devolver os cortes atualizados em tabela
- [x] Panels: após ajustes, decisões ou finalização de painéis, devolver os painéis atualizados em tabela
- [x] manter a confirmação em texto curto junto da tabela, na língua do usuário e com citações no idioma do vídeo

**Definição de concluída:** cada especialista entrega a tabela correta do seu artefato depois de salvar alterações, sem perder a confirmação em texto.

## Task Group 3 — Workflow e discrição sobre tools
**Objetivo:** guiar o usuário pelo próximo passo sem expor nomes ou detalhes das tools.

- [x] reescrever as instruções dos três especialistas e do Team para não citar nomes de tools, arquivos JSON ou parâmetros nas respostas
- [x] adicionar orientação do próximo passo ao concluir uma etapa: revisão concluída → iniciar cortes; cortes finalizados → painéis; painéis finalizados → aba Previews
- [x] revisar os retornos das tools que expõem nomes internos ou caminhos para que não vazem na resposta
- [x] manter os detalhes técnicos apenas no que o agente precisa para operar as tools

**Definição de concluída:** ao fim de cada etapa o usuário é conduzido à próxima sem menção a tools, arquivos ou parâmetros internos.

## Task Group 4 — Testes com agentes/fakes e validação
**Objetivo:** cobrir tabela atualizada, discrição e orientação de workflow com testes.

- [x] testar os formatadores de tabela para transcrição, cortes e painéis
- [x] testar com agentes/fakes os retornos das tools que salvam alterações contendo a tabela atualizada
- [x] verificar que as respostas finais não citam nomes de tools/arquivos e incluem o próximo passo ao concluir etapa
- [x] rodar `pytest -q` com a suíte verde

**Definição de concluída:** `pytest -q` cobre a tabela atualizada nos três agentes, a ausência de detalhes de tools e a orientação do próximo passo.
