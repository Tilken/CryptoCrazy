# Re-evolução BTC→ETH→SOL→BNB→XRP→ADA — 2026-05-20

> **Lançada após Fase 1** (bugs B1+B2+B3 corrigidos, B4 documentado open).
> Wrapper: `scripts/pipelines/run_multi_coin_sequence.sh`
> Per-coin: 365d data, pop=40, gen=15, MTF (15m+1h+4h), 5 WF windows mean.
> Logs: `logs/multi_coin_{SYM}_20260520_*.log`
> ETA total: ~72h sequencial.

## Configuração

- **Population size**: 40
- **Generations**: 15
- **Window**: 365 days
- **Timeframe**: MTF (genoma evolui o TF; native=15m operacional)
- **Walk-forward**: 5 windows, mean aggregation, 2-phase explore (15%) + refine (85%)
- **Validação pós-evolução**: WFM 3×3 + MC 30 sims + SPP ±10% (timeouts B1)
- **Critério promoção (definido por Felipe May-14)**: WFM stability > 1.5 em ≥2/3 grids, MC degradation < 30%, SPP robustness > 60%, RC p-value < 0.05

## Status

| # | Moeda | task_id | Início | Fim | Best fit | Sharpe | Sortino | Max DD | Trades | WFM | MC | SPP | Decisão |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | BTCUSDT | `a0eb350f` | 20/05 11:02 | 21/05 03:49 | 0.5024 | 8.77 | 24.61 | n/a | 180 | 3/3 ✓ | 3/3 ✓ | **3/3 ✓** (2 órfãos log only: 03377c0b=0.98, 0436fafe=0.98) | **DONE+**: SPP timeout 3600s, mas TODOS 3 passaram em background (visível no log apenas). Bump 7200s p/ ETH+ |
| 2 | ETHUSDT | — | — | — | — | — | — | — | — | — | — | — | aguardando |
| 3 | SOLUSDT | — | — | — | — | — | — | — | — | — | — | — | aguardando |
| 4 | BNBUSDT | — | — | — | — | — | — | — | — | — | — | — | aguardando |
| 5 | XRPUSDT | — | — | — | — | — | — | — | — | — | — | — | aguardando |
| 6 | ADAUSDT | — | — | — | — | — | — | — | — | — | — | — | aguardando |

## Notas operacionais

- Monitor ativo capturando: gen completions, validation transitions, MC/WFM/SPP results, DONE markers, errors/tracebacks.
- **B2 fix em ação**: durante Gen 0 (~75 min), log mostra "Evaluating initial pop... (Gen 0 normalmente ~75min, não matar)" em vez de "Best: -999.0000". Critério: NÃO matar processo até Gen 1 completar.
- **B1 fix em ação**: timeout MC agora 5400s (era 1800s). Pipeline aguarda validação completar antes de DONE.
- **B3 fix em ação**: JSON salvo 2x — pré-validação (`save_stage=pre_validation` com top-3 genomes) e pós-validação (`save_stage=post_validation` com validation phase final).

## Checkpoints

(Atualizados conforme cada moeda completa.)

### BTCUSDT (em andamento, iniciado 11:02:05)

| Time | Gen | Best fitness | Sharpe | Trades (L/S) | Phase | Notas |
|---|---|---|---|---|---|---|
| 11:02:05 | start | — | — | — | init | LPPLS regime=normal conf=0.00; 1752 physics blocks; WF Hurst=0.49-0.51 (B4 warning fired conforme esperado) |
| 11:50:57 | **Gen 1/15** | **0.5335** | 5.747 | 117 (62L/55S) | Phase 1 explore | Equilíbrio L/S saudável; Gen 0→1 ~48 min |
| 12:15:18 | **Gen 2/15** | 0.5335 | 5.747 | 117 (62L/55S) | Phase 2 refine (WF) | Phase 1→2 transição. Best genoma do explore mantém posição no WF re-eval. +24min |
| 13:26:23 | **Gen 3/15** | 0.4215 | 5.724 | 102 (49L/53S) | Phase 2 refine (WF) | Primeira gen WF real após re-eval. Fitness deflacionou (esperado: WF penaliza instabilidade entre janelas). Sharpe estável, archive 50→43 (diversity penalty). +71min |
| 14:07:41 | **Gen 4/15** | **0.4488** | **8.211** | 112 (53L/59S) | Phase 2 refine (WF) | Fitness +6.5%, sharpe salto forte (+43%). Archive de volta a 50. DE encontrando offspring melhor. +41min |
| 14:46:19 | Gen 5/15 | 0.4488 | 8.211 | 112 (53L/59S) | Phase 2 | Sem melhoria — best mantém. Normal em DE. +39min |
| 15:29:30 | Gen 6/15 | 0.4488 | 8.211 | 112 (53L/59S) | Phase 2 | 2ª gen sem melhoria. +43min |
| 16:12:12 | **Gen 7/15** | **0.4568** | 6.812 | 123 (59L/64S) | Phase 2 | **NEW BEST** (+1.8%). Sharpe caiu mas fitness subiu — anti-overfit prêmio DSR/sortino sobre sharpe puro. +43min |
| 17:17:53 | Gen 8/15 | 0.4568 | 6.812 | 123 (59L/64S) | Phase 2 | Sem melhoria. +66min (gen mais lenta) |
| 18:33:27 | **Gen 9/15** | **0.4696** | 7.258 | 127 (54L/73S) | Phase 2 | **NEW BEST** (+2.8%). Bias mais short (57%) racional p/ downtrend. +76min |
| 19:40:02 | Gen 10/15 | 0.4696 | 7.258 | 127 (54L/73S) | Phase 2 | Sem melhoria. +67min |
| 20:50:00 | **Gen 11/15** | **0.4736** | 6.383 | 196 (96L/100S) | Phase 2 | **NEW BEST** (+0.85%). Trades +54%, L/S re-balanceou. Genoma mais ativo, fitness composito acima sharpe puro. +70min |
| 21:52:31 | Gen 12/15 | 0.4736 | 6.383 | 196 (96L/100S) | Phase 2 | Sem melhoria. +62min |
| 23:27:59 | Gen 13/15 | 0.4736 | 6.383 | 196 (96L/100S) | Phase 2 | Sem melhoria. +95min (pace mais lenta) |
| 00:51:36 | **Gen 14/15** | **0.5024** | **8.769** | 180 (90L/90S) | Phase 2 | **NEW BEST** maior salto (+6.1%). Sharpe +37%. Trades perfeitamente balanceados. Sinal forte. +84min |
| 02:03:23 | **Gen 15/15** | **0.5024** | 8.769 | 180 (90L/90S) | DONE | **EVOLUTION COMPLETE 15h00m.** +72min |
| 02:03:38 | validation | — | — | — | WFM start | Validate task `eb36c118`. 3 candidatos. WF windows [21025:25697), [25697:30369), [30369:35041). Hurst 0.49-0.51 (warning B4 conforme esperado) |
| 02:12:10 | WFM[eed744b2] | — | — | — | WFM PASS | stability=**7.93** (mean=11.84, std=1.49). Sortino realista (vs 44.8 inflado em 5bf70824). |
| 02:14:10 | WFM[03377c0b] | — | — | — | WFM PASS | stability=**21.76** (mean=11.95, std=0.55) — excelente consistência entre grids |
| 02:15:03 | WFM[0436fafe] | — | — | — | WFM PASS | stability=**11.90** (mean=9.80, std=0.82). **3/3 WFM PASS.** |
| 02:40:19 | MC[eed744b2] | — | — | — | MC PASS | 30/30 sims, original=9.74 mean=9.08 p5=6.87. **Degradation 6.8%** (<30% threshold). |
| 02:48:10 | MC[03377c0b] | — | — | — | MC PASS | 30/30 sims, original=12.29 mean=11.39 p5=9.46. **Degradation 7.3%**. |
| 02:49:32 | MC[0436fafe] | — | — | — | MC PASS | 30/30 sims, original=9.64 mean=8.48 p5=6.45. **Degradation 12.1%**. **3/3 MC PASS.** |
| 03:46:48 | SPP[eed744b2] | — | — | — | SPP PASS | robustness=**0.91** (1/37 sensitive). **PRIMEIRA SPP COMPLETA** — confirma B1 fix funcionando. |
| 03:49:32 | SPP timeout | — | — | — | ERROR | **SPP timeout 3600s**: 1/3 genomas completos. Observado 57min/genoma (3 paralelos ≈ 60min wall, bateu no limite). **Bumpei SPP default 3600→7200s** para ETH+; commit pendente. |
| 03:49:34 | JSON save | — | — | — | post_validation | **B3 fix funcionou**: JSON re-salvo com phase=spp status=error. BTC DONE 16h47m total. |
| 04:06:46 | SPP[03377c0b] | — | — | — | SPP PASS (órfão) | robustness=**0.98** (0/37 sensitive — perfeito). Completou **após** timeout; thread background terminou, mas NÃO foi salvo no JSON (wrapper já passou). Visível só no log. |
| 04:11:35 | SPP[0436fafe] | — | — | — | SPP PASS (órfão) | robustness=**0.98** (1/37 sensitive). Mesma situação — só log. **REAL: 3/3 SPP PASS, todos os 3 BTC genomas robustos.** |
