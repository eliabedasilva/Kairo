# Kairo — Mission

## Nome
**Kairo**, de *Kairós* (καιρός): o momento certo, oportuno. Diferente de *chronos* (tempo corrido).
O projeto captura o momento decisivo de um vídeo e o congela em imagem.

## Problema
Criadores de cortes (podcasts, lives, TikTok, Reels, Shorts) gastam horas para achar 30-60s com história completa e transformar em conteúdo postável.
Ferramentas atuais (Opus Clip, Vizard, Captions, Cortfy) focam em **vídeo-corte vertical 9:16**.

Existe um formato viral paralelo negligenciado: **imagem-recorte** — 1 imagem com N frames colados + legenda queimada, que conta uma micro-história sozinha. Comum em TikTok photo-mode, carrossel Instagram, Facebook e posts do YouTube.

Não há ferramenta open-source simples que automatize esse formato.

## Visão
> Jogar 1 vídeo curto (30-90s) e receber 1 imagem pronta para postar, que conta uma história com começo-meio-fim parcial.

Exemplo real de referência: `docs/mockups/` + print do feed do autor (grade 2 colunas x 3 linhas, frames colados, legenda estilo meme com stroke preto, leitura 1-2 / 3-4 / 5-6).

## Output travado (MVP)
- 1 imagem vertical **1080x1620**, grade **2x3 colada, sem gaps**
- 6 quadros: frame limpo do vídeo + legenda queimada estilo meme (branco/amarelo, contorno preto, embaixo, centralizada)
- Sem header, sem título, sem watermark. Único texto = legendas.
- Ordem de leitura em Z: 1-2 em cima, 3-4 meio, 5-6 embaixo.
- Cada quadro = 1 fala curta (5-20 palavras) com timestamp real do vídeo.

Mockups de alinhamento:
- `docs/mockups/mockup_C_grade2x2_limpa.png` (descartado: pouco conteúdo)
- `docs/mockups/mockup_D_grade2x3_padrao.png` (padrão adotado)

## Para quem
1. **Clientes freela:** social medias, agências de cortes, podcasters — querem volume sem editar.
2. **Recrutadores / tech leads:** avaliam Python + IA aplicada em 30s de README.
3. **Autor:** portfólio para GitHub, sites freela (Workana/Upwork) e futuro site próprio. Objetivo final: freelas e/ou emprego.

## Escopo MVP (rápido, 1-2 semanas)
Entregas:
1. **Core CLI:** `kairo video.mp4 -o saida.png` (sem login, sem banco)
2. **Prova visual:** pasta `docs/` + `examples/` com antes/depois reais
3. **Demo web mínima:** `app.py` Streamlit (upload -> preview -> download)
4. **README matador:** problema, demo, 3 comandos para rodar, arquitetura, limitações honestas, roadmap

Fora do escopo MVP:
- Download de YouTube/TikTok, vídeos de 2h, auth, banco, fila, multi-usuário, editor visual, deploy multi-tenant, app mobile.

## Critérios de sucesso
- [ ] 3 vídeos de teste geram 3 imagens 2x3 legíveis no celular
- [ ] Legenda corresponde ao segundo do frame (±0.5s)
- [ ] História tem gancho no quadro 1 e punch no quadro 6 (avaliação humana)
- [ ] `pip install + kairo video.mp4` funciona em máquina Windows limpa
- [ ] README explica em 30s o que entra, o que sai e por quê

## Princípios
1. Core puro e testável, UI é casca fina.
2. Local-first, grátis por padrão. Cloud/LLM pago é opt-in.
3. Automático com override manual. IA sugere, humano ajusta.
4. Explicitar trade-offs no README. Honestidade > hype.
5. Spec-Driven: nada é codado sem spec em `specs/`.
