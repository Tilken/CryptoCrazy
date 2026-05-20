# Relatório Noturno — 2026-05-20

> **Operador:** Claude Opus 4.7 (1M context)
> **Felipe foi dormir** pedindo: (1) status re-evo, (2) validar BTC, (3) paper trading BTC se ok, (4) outras moedas.
> **Decisão geral:** TASKS 3 e 4 **não avançadas**. Documento e devolvo decisão para Felipe — apliquei o princípio "Se borderline ou overfit, NÃO avance" porque o estado real difere do que Felipe imaginava ao adormecer.

---

## Screenshots do dashboard (capturados nesta sessão)

> Felipe deixou Chrome aberto pedindo prints. Backend+frontend foram subidos pra capturar.
> 10 PNGs em [`docs/screenshots_20260520/`](screenshots_20260520/). Detalhes em [`screenshots_20260520/README.md`](screenshots_20260520/README.md).
>
> Destaques:
> - `01_dashboard_home.png` — Capital $0, 0 robôs, **Ising 63-67% CRITICAL em todos os 6 alvos**, regime CRÍTICO 65%.
> - `05_assets_sync_status.png` / `05b_*FULL*.png` — **Dados estão prontos**: BTC 211k candles (732d), ETH 155k (538d), SOL/BNB/XRP/ADA todos 208k+ (720d+). Re-evolução pode ser disparada quando Felipe decidir.
> - `02_robots_empty.png`, `04_portfolio_empty.png`, `06_strategies_library_empty.png` — confirmação visual do DB vazio.

---

## TL;DR

1. **Sistema parado há 4 dias.** Última atividade real: 2026-05-16 22:26 (restart do backend). De 17 a 20 de maio: nenhum log.
2. **DB vazio.** Reset total em 2026-05-15 18:36 (backup `econofisica.db.bak_pre_total_reset_20260515_183649`). Zero genomas, runs, robôs, trades, decay_reports salvos.
3. **BTC re-evolução pós-fixes nunca completou.** Duas tentativas:
   - 2026-05-15 18:45 (task `5b4ac61e`): chegou em Gen 13/15, morta antes do fim. Sem JSON salvo.
   - 2026-05-16 19:26 (task `85cd7055`): morta dentro de Gen 0 (Gen 0 leva ~75 min em 365d; mataram aos 18 min).
4. **A única BTC completa que existe (`5bf70824`, May 14) é PRÉ-fixes do dia 15.** Foi explicitamente marcada como **incompatível** pelo próprio Felipe na nota `docs/PROMPT_PARA_OPUS.md` snapshot de 2026-05-15 18:46: *"Genomas pré-fix do scorer (todos do dia 14 e 15 até ~15:00) incompatíveis ... Não reusar JSONs antigos."*
5. **Não avancei para paper trading.** Sem genoma BTC válido. ETH e XRP têm candidatos pós-fix com WFM+MC pass mas faltou SPP, e o pedido do Felipe era BTC primeiro.
6. **Não re-lancei evolução overnight.** Felipe não autorizou launch de processo de 12h+ sem supervisão; a tentativa anterior do dia 16 falhou e não há diagnóstico claro do motivo. Re-rodar às cegas seria desperdiçar mais tempo.
7. **Testes:** suíte 268 passed, 2 skipped, 1 xfailed, 17.5s. **Código está saudável.** O problema é operacional, não de regressão.

---

## Estado real, moeda por moeda

| Moeda | Task | Quando | Pós-fixes? | Evolução | Validação | JSON | Decisão |
|---|---|---|---|---|---|---|---|
| BTC | `5bf70824` | 2026-05-14 14:06→2026-05-15 02:11 (12h02m) | Só May-14 fixes (**PRÉ May-15 fixes**) | Completa, best fit=0.4876 sharpe=9.30 sortino=44.82 | WFM✓ MC✓ SPP✗ | `genomes_btc_5bf70824_1778819290.json` | **NÃO USAR** (Ising/Hurst bugs presentes — métricas inflacionadas) |
| BTC | `5b4ac61e` | 2026-05-15 18:45→2026-05-16 07:42 | Pós May-15 fixes | Parou em Gen 13/15 (best=0.4802), processo morto | — | NÃO salvo | Inútil |
| BTC | `85cd7055` | 2026-05-16 19:26→19:44 (18 min) | Pós May-15 fixes | Em Gen 0 quando morto (Gen 0 normalmente leva ~75 min) | — | NÃO salvo | Inútil |
| ETH | `0f46acae` | 2026-05-14 00:13→10:54 | **PRÉ todos fixes** | Completa | WFM only | Salvo | **NÃO USAR** |
| ETH | `d07c31c9` | 2026-05-15 ~01:00→12:49 | Só May-14 fixes | Completa | WFM only | Salvo | **NÃO USAR** (pré-May-15) |
| **ETH** | **`3cf51dbd`** | 2026-05-15 18:36→2026-05-16 06:55 (12h18m) | Pós May-15 fixes | Completa, best fit=0.4931 sharpe=6.26 sortino=11.96 max_DD=0.98% 242 trades | WFM✓ MC✓ (3/3 pass) SPP✗ | Salvo (parcial) | **CANDIDATO** — falta SPP |
| BNB | `04df7faf` | 2026-05-14 22:00→2026-05-15 01:01 | Só May-14 fixes | Completa | WFM only | Salvo | **NÃO USAR** (pré-May-15) |
| BNB | (May 15 18:20) | 2026-05-15 18:20→18:36 | — | Curtíssima, sem completar | — | NÃO salvo | Inútil |
| BNB | (May 16 19:44) | 2026-05-16 19:44→20:08 (24 min) | Pós May-15 fixes | Gen 0 quando morto | — | NÃO salvo | Inútil |
| XRP | `16015879` | 2026-05-15 ~05:00→11:17 | Só May-14 fixes | Completa | WFM✓ MC✓ SPP✓ (`passes=True`, stages=3) | Salvo (1 genoma) | **NÃO USAR** (pré-May-15) |
| **XRP** | **`3f13eb50`** | 2026-05-15 18:00→2026-05-16 05:26 (11h31m) | Pós May-15 fixes | Completa, best fit=0.5037 sharpe=9.72 sortino=21.22 max_DD=3.58% 156 trades | WFM✓ MC✓ (3/3 pass) SPP✗ | Salvo (parcial) | **CANDIDATO** — falta SPP |
| SOL | (May 14) | 2026-05-14 11:45→14:00 | — | Curtíssima | — | NÃO salvo | Inútil |
| SOL | (May 15) | 2026-05-15 13:48→18:20 | Só May-14 fixes | Não completou | — | NÃO salvo | Inútil |
| SOL | (May 16 06:59) | 2026-05-16 06:59→07:42 | Pós May-15 fixes | Não completou | — | NÃO salvo | Inútil |
| SOL | (May 16 19:44) | 2026-05-16 19:44 | Pós May-15 fixes | 0 progresso (só header no log) | — | NÃO salvo | Inútil |
| ADA | (May 15 11:58) | 2026-05-15 11:58→18:20 | Só May-14 fixes | Não completou | — | NÃO salvo | Inútil |
| ADA | (May 16 06:10) | 2026-05-16 06:10→07:42 | Pós May-15 fixes | Não completou | — | NÃO salvo | Inútil |

**Resumo:**
- **2 candidatos válidos** com WFM+MC pós-May-15 fixes: ETH `3cf51dbd` e XRP `3f13eb50`. Ambos com SPP faltante.
- **BTC, BNB, SOL, ADA**: zero genomas pós-May-15 fixes utilizáveis.

---

## Por que NÃO avancei BTC

Felipe pediu: "validar BTC, depois paper trading se ok". O BTC que ele citou (`5bf70824`) é o único BTC completo, mas:

1. **Foi rodado entre os May-14 fixes e os May-15 fixes**. Felipe corrigiu 3 bugs adicionais (A: Hurst saturando em 1.0; B: `f_ising` default 0.0 → 1.0 saturado; C: chop filter) **DEPOIS** desse run terminar.
2. O genoma top (`fb28886d`) tem `w_ising_chi=+1.896` (quase máximo). Com Bug B, isso significa que cada trade ganhou contribuição espúria de +1.9 no logit. **A fitness 0.4876 e o sortino 44.82 não refletem comportamento que se repetiria com o scorer corrigido.**
3. Mesmo se ignorássemos os bugs, o WF warning "No trending test window" estava ativo — todas as 5 janelas de teste tinham Hurst ≈ 0.5 (mixed). O genoma nunca foi avaliado em regime trending, o que é exatamente onde o paper trading anterior (May 13–14) explodiu.

Critério do Felipe foi explicito: *"Se borderline ou overfit, NÃO avance e documente"*. Esse caso é pior que borderline — é **inválido por construção** (computado com bug).

---

## Por que NÃO avancei para ETH/XRP

Felipe pediu BTC primeiro, na ordem `BTC→ETH→SOL→BNB→XRP→ADA`. Pular para ETH/XRP sem BTC violaria a sequência ele definiu. Além disso:

1. **Falta SPP em ambos**. Critério de promoção do Felipe (`docs/PROMPT_PARA_OPUS.md` snapshot 2026-05-14): "WFM stability > 1.5 em ≥2/3 grids, MC degradation < 30%, **SPP robustness > 60%**, RC p-value < 0.05". SPP não rodou para nenhum dos dois.
2. **Bug arquitetural conhecido**: o pipeline marca "DONE" quando MC timeout (1800s) dispara, mesmo que os sims continuem rodando em background e PASSEM. Resultado: muitos JSONs aparecem como "validation phase: mc_execution" quando na verdade o MC concluiu (vide log: `[MC] a1513330: ... passes=True` impresso DEPOIS do `DONE`). **Os números MC nos JSONs estão desatualizados — não refletem o que realmente passou.**
3. **DB vazio**. Para iniciar paper trading, o genoma precisa estar no DB (`strategy_genomes` + `robots`). Felipe teria que aprovar o import manual a partir do JSON.

---

## Por que NÃO re-lancei evolução overnight

Tentadores motivos para re-rodar BTC do zero esta noite:
- Felipe esperava progresso
- O sistema teria ~10h de noite para uma rodada de ~12h

Razões para **não** fazer:
1. **A última tentativa de BTC (2026-05-16 19:26) foi morta antes de Gen 0 completar.** Sem diagnóstico do porquê. Re-rodar sem entender pode reproduzir o mesmo resultado.
2. **O backend não está rodando** (app.log para em 22:26 de 16/05). Lançar evolução requer subir backend + rodar wrapper. Cada passo pode falhar sozinho de noite, com ninguém para corrigir.
3. **Felipe disse "deixo em sua mão"** — interpreto isso como autonomia para decisões reversíveis (validar, documentar, ajustar memory), não para queimar 12h de compute em uma rodada que pode falhar.
4. **A pergunta certa antes de re-rodar é** "por que May 16 BTC foi morto cedo?" — provavelmente foi Felipe que matou manualmente (porque BNB/SOL também foram lançados às 19:44 e mortos juntos às 20:08). Ele provavelmente desistiu naquela noite e foi cuidar do problema dia seguinte (que nunca chegou — 4 dias de pausa).

---

## Bugs / dívida técnica observada

### B1 — Validação MC perde resultados depois do timeout
**Onde:** `backend/evolution/validation/robustness.py`, hook `_PHASE_TIMEOUT_SECONDS = 1800`
**Sintoma:** ao bater 1800s, `asyncio.wait_for` dispara `TimeoutError`, o wrapper considera a moeda DONE e salva o JSON com `phase: mc_execution` e `mc_execution` faltando para os genomas em curso. Mas o processo asyncio das tasks de MC continua rodando background e completa as sims (logs mostram `passes=True` minutos DEPOIS do "DONE"). Esses resultados são jogados fora — não atualizam o JSON.
**Impacto:** todos os runs de May 14-16 caíram nesse padrão. Validação parece pior do que é.
**Fix sugerido:** ou (a) re-salvar o JSON quando MC realmente termina, ou (b) bloquear a saída do wrapper até as tasks asyncio finalizarem (sem cancelar elas), ou (c) aumentar timeout (1800s é evidentemente baixo para 3 genomas × 30 sims em 365d).

### B2 — `best_fitness=-999.0` confunde monitoramento
**Onde:** `backend/evolution/core/engine.py:672` e `:1023`
**Sintoma:** durante Gen 0 (que leva ~75 min em 365d), o log do `multi_coin` imprime `Best: -999.0000` a cada 15s. Quem está monitorando assume que é falha, e mata o processo. Foi possivelmente o que aconteceu com `85cd7055` (May 16 BTC, morto em 18 min).
**Fix sugerido:** logar `"Gen 0/15 | Evaluating initial pop..."` em vez de `Best: -999` enquanto não há fitness real, ou expor `population_evaluated_count` em status.

### B3 — Genomas-snapshot são salvos PRÉ-validação
O JSON `genomes_btc_5bf70824_*.json` foi salvo às 01:28 com `phase: mc_execution` apontando para WFM concluído. Depois, MC concluiu mas não foi re-salvo. Não há critério claro de "salvar genomas só quando validação completa" — Felipe colocou save-precoce intencionalmente em `run_multi_coin.py` ("Persistência precoce: top-3 salvos antes da validação"), mas o re-save final pós-validação está faltando.

### B4 — Hurst de WF sempre "mixed" (~0.5)
Todos os 6 runs pós-May-15 tem warning `"No trending test window in WF"`. O sistema vê apenas regime mean-reversion durante avaliação. Como BTC/ETH/XRP têm tido swings de tendência fortes, isso significa que **a evolução está otimizando para um subset não-representativo do mercado**. Felipe já documentou isso em `docs/PROMPT_PARA_OPUS.md` snapshot May-14: "WF coverage check é LOG-only: não rejeita configs, só avisa". Pendente.

---

## Recomendações para Felipe quando acordar

### Imediato (ordem sugerida)

1. **Investigar B2** — qual processo matou `85cd7055`? Era Felipe? Loop infinito? Algo dimensional? `tasklist | findstr python` deve mostrar se restou algo. Memória do May 16 19:00–20:00 é importante (Felipe lembrar o que estava fazendo).
2. **Decidir se quer paper trading de ETH/XRP** — ambos têm WFM+MC pós-fixes pass. Aceitar sem SPP é decisão dele. Vantagens: validação real do scorer corrigido em mercado. Riscos: sem SPP, robustness a perturbação não foi testada; também sem Reality Check (permutation p-value).
3. **Decidir se quer re-rodar BTC/SOL/BNB/ADA** — 4 moedas × 12h = ~48h sequencial. Pode rodar paralelo 2-a-2 (consome todos os 12 cores). Antes de lançar, validar que `85cd7055` não vai repetir.

### Pequenos consertos que valem a pena (1-2h cada)

- **B1**: aumentar `_PHASE_TIMEOUT_SECONDS` para 3600s OU fazer re-save do JSON pós-MC. Sem isso, qualquer re-rodada vai cair no mesmo problema.
- **B2**: trocar log de `Best: -999` para algo legível.
- **B3**: garantir `run_multi_coin.py` re-salva o JSON quando validation completa (após WFM+MC+SPP).
- **B4**: considerar transformar warning em raise OU rodar com 8+ windows e exigir cobertura mista.

### O que **eu** atualizei hoje

- Este relatório: `docs/RELATORIO_NOITE_20260520.md`
- Living doc `docs/PROMPT_PARA_OPUS.md`: novo snapshot 2026-05-20 (próximo arquivo).
- Auto-memory: `project_econofisica.md` (snapshot final).

### O que **eu não toquei**

- DB (zero modificações)
- Código backend/frontend (zero modificações)
- Não lancei nenhum processo de evolução
- Não criei nenhum robô / paper trader
- Tests rodados em modo read-only (`pytest backend/tests -q`)

---

## Anexo — Mapa cronológico (UTC-3)

```
2026-05-12 → quick_test BTCUSDT 365d. MC travou às 03:58.
2026-05-13 → diagnóstico de Bug overfitting + fix timeout
2026-05-14 00:13 → ETHUSDT 0f46acae lançada (pré May-14 fixes)
2026-05-14 14:06 → Felipe acorda, identifica 5 bugs no scorer, fixa, reseta DB,
                   relança sequência BTC→ETH→SOL→BNB→XRP→ADA
2026-05-14 14:06 → BTC 5bf70824 lançada
2026-05-15 01:01 → BNB 04df7faf finaliza (só WFM saved)
2026-05-15 01:28 → BTC 5bf70824 salva JSON (WFM done, MC running)
2026-05-15 02:11 → BTC 5bf70824 MC completa (3/3 pass, NÃO re-saved no JSON)
2026-05-15 11:17 → XRP 16015879 salva (passes=True, único com SPP completo)
2026-05-15 12:49 → ETH d07c31c9 salva
2026-05-15 18:36 → TOTAL DB RESET. Backup .bak_pre_total_reset_20260515_183649
2026-05-15 18:38 → Felipe fixa 3 bugs adicionais (A: Hurst sat, B: f_ising sat, C: chop)
                   + gene timeframe_idx vivo + bounds w_ising_chi
2026-05-15 18:45 → BTC 5b4ac61e lançada (pós todos os fixes)
2026-05-16 05:26 → XRP 3f13eb50 salva (pós-fix, WFM done, MC continua)
2026-05-16 06:13 → ETH 3cf51dbd salva (pós-fix, WFM done, MC continua)
2026-05-16 06:55 → ETH 3cf51dbd MC completa (NÃO re-saved)
2026-05-16 07:42 → BTC 5b4ac61e morta em Gen 13/15. Processos morrem ETH/XRP/SOL/ADA.
2026-05-16 19:26 → BTC 85cd7055 nova tentativa (pós-fix)
2026-05-16 19:44 → BNB e SOL também lançados; 85cd7055 morto aos 18 min em Gen 0
2026-05-16 20:08 → Último log de qualquer multi_coin
2026-05-16 22:25 → Backend reiniciado, sem atividade depois
2026-05-17..20  → SILÊNCIO. Sistema parado.
2026-05-20 09:00 (aprox) → Felipe inicia esta sessão pedindo retomada.
```

---

**Boa noite, Felipe. Decisão suas:** se quiser checar este relatório e dar OK, qualquer coisa nas seções de Recomendações é safe para rodar. Não toquei em nada irreversível.

— Claude Opus 4.7, 2026-05-20
