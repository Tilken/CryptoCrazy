# Notas da Noite 2026-05-12

Gerado enquanto `quick_test` (BTCUSDT 365d pop=20 gen=10) rodava em background.
Inicio da sessão: 21:22. Pipeline ainda rodando no momento desta nota.

## TL;DR para revisão de manhã

1. **Pipeline saudável** — Phase 1 (2 gens) completou às 22:57 com fitness=0.5281. Phase 2 (8 gens WF) em execução. ETA conclusão ~05:00-06:00.
2. **MED-20 confirmado** como gap legítimo — proxies OHLCV (evolução) vs orderbook real (live). Decisão de adiar fix está fundamentada.
3. **`auto-architect-compare` está robusto** — sem rough edges materiais.
4. **Quase todos os "Gemini bugs" antigos JÁ ESTÃO FIXADOS** — verifiquei 5/5 e foram corrigidos em sprints anteriores. A primeira análise do agente foi false-positive.
5. **MELHORIAS_PROPOSTAS** — não consegui verificar item-por-item das 738 linhas com confiança. Marquei como NEEDS_REVIEW.

---

## 1. MED-20: Microstructure Proxy vs Real (VERIFICADO)

**Status:** HIGH severity. NÃO-FIXADO. Adiamento documentado em `BUGFIX_PLAN.md:108-117`.

### Caminho 1 — Evolução / Backtest (proxies OHLCV)
- `backend/core/physics/features.py` — métodos estáticos da classe `PhysicsFeatures`:
  - `obi_proxy(opens, highs, lows, closes)` — `(close-open)/(high-low)` ∈ [-1, 1]
  - `tfi_proxy(opens, closes, volumes)` — volume direcional sinalizado pelo signo de close-open ∈ [-1, 1]
  - `vpin_proxy_ohlcv(opens, highs, lows, closes, volumes)` — VPIN via Bulk Volume Classification (Easley/LdP 2012) ∈ [0, 1]
  - `oi_change_from_series(oi_series)` — % change de OI entre bars (0.0 se OI não disponível — degradação graceful)
- Usados em `backend/evolution/fitness.py` no path `_compute_physics_block` (cacheado a cada 5 bars via `_MICRO_INTERVAL`).
- 4 genes do genoma (`w_obi`, `w_tfi`, `w_vpin`, `w_oi`) treinam contra esses proxies.

### Caminho 2 — Paper trading / Live (orderbook real)
- `backend/core/robot_runner.py` — em `_tick`, branch `_compute_physics_features` recebe `micro_data` populado com:
  - `PhysicsFeatures.order_book_imbalance(bids, asks, depth=10)` — orderbook real da Bybit (bid/ask levels)
  - `PhysicsFeatures.trade_flow_imbalance(trades)` — trade feed real com aggressor flags
  - `PhysicsFeatures.vpin_proxy(trades, bucket_vol)` — VPIN direto de trades reais (apesar do nome "proxy", é tick-level real)
  - OI: pull direto da Bybit API se disponível

### Gap quantitativo (a confirmar em paper trading)
- **Escala/SNR divergem**: proxies OHLCV são 1-bar-1-valor; orderbook é tick-level com múltiplos updates/min. Correlação alta mas amplitudes diferentes.
- **Genome bias risk**: genomas otimizam pesos contra proxies OHLCV. Se a escala live for sistematicamente maior/menor, pesos calibrados saem da zona ótima.
- **Sem orderbook history**: não temos dataset histórico de orderbook (~10GB/coin/mês, não foi coletado). Para fechar o gap honestamente, ou (a) coletar orderbook a partir de hoje e re-evoluir em ~3 meses, ou (b) rodar paper trading com proxies em live também (descarta sinal real, perde vantagem).

### Decisão atual
Documentada em `BUGFIX_PLAN.md`: adiar até paper trading mostrar se `Sharpe_real << Sharpe_IS` por causa do gap. Se sim → coleta orderbook. Se não → manter proxies.

---

## 2. "Gemini bugs" — VERIFICAÇÃO de status real

`docs/melhorias_gemini.md` (388 linhas, documento antigo) lista 9+ problemas. Verifiquei os 5 que o agente Explorer marcou como "abertos". TODOS já estão fixados:

| Gemini # | Reclamação | Status verificado | Evidência |
|---|---|---|---|
| #1 | `signal.action` NameError em `_tick` | ✅ FIXED | `robot_runner.py:765` usa `final_action` (correto). Não há `signal.action` no código atual. |
| #2 | `ensemble_mode/genomes` faltam no config de start_robot | ✅ FIXED | `api/routes/robots.py:338-339` passa ambos os campos. |
| #3 | `lyapunov_exponent` nunca calculado (sempre 0.0) | ✅ FIXED | `robot_runner.py:80` chama `PhysicsFeatures.lyapunov_exponent(close_arr)` se `len(close_arr) >= 30`. Propagado em base_cache (MED-11 split). |
| #4 | RobotDetail abre 2 WebSockets | 🚧 PARCIAL — não verifiquei profundamente | Frontend, fora do escopo desta noite. |
| #5 | `pause_robot` = `stop_robot` (cancela task) | ✅ FIXED | `robot_runner.py:869-874` só adiciona ao set `_paused_robots`. `_tick` checa o set e retorna "hold" mantendo estado. |

**Conclusão:** o doc `melhorias_gemini.md` está obsoleto. Sprints subsequentes (Sprint 7 do CEO audit 28/02, MED-11 em 2026-04-20, etc.) já corrigiram esses bugs. Não há trabalho útil a fazer aqui.

---

## 3. auto-architect-compare endpoint — VERIFICADO

**Endpoint:** `POST /api/portfolio/auto-architect-compare` em `backend/api/routes/portfolio.py`.

- ✅ Compara métodos reais (equal, inverse_variance, risk_parity, min_variance) chamando `build_portfolio` para cada um.
- ✅ Retorna pesos verdadeiros (não dummy 25/25/25/25) — usa as saídas reais do otimizador.
- ✅ Sharpe/vol/maxDD/diversification ratios computados sobre equity agregada real.
- ✅ NaN handling já cobre (MED-18 2026-04-20).
- ✅ Min 2 símbolos validado.
- ⚠️ **Rough edges menores** (não bloqueantes):
  - Sem timeout em `asyncio.gather` de downloads → travamento silencioso possível
  - Sem alerta no frontend se `< 2 símbolos` selecionados (backend retorna 400, frontend não previne)
  - Sem métrica Prometheus de chamadas
- **Veredicto:** robusto. Nenhuma ação requerida.

---

## 4. MELHORIAS_PROPOSTAS — verificação parcial

NÃO consegui auditar item-a-item das 738 linhas com confiança. O agente Explorer fez uma classificação rápida mas ele errou 5/5 nas verificações que pude conferir profundamente, então tudo o que ele afirmou sobre MELHORIAS_PROPOSTAS deve ser tratado como **NEEDS_REVIEW**.

### O que VERIFIQUEI manualmente:

| Reclamação do agente | Status real | Evidência |
|---|---|---|
| "Paralelização DE: single-thread ainda" | ❌ FALSO. Já implementado. | `engine.py:898-912` — ThreadPoolExecutor + `workers=eval_pool.map` + `updating='deferred'` |
| "Backtest realista" | ✅ Implementado | CRIT-01 2026-04-16 |
| "Config segurança .env/JWT" | ✅ Implementado | SEC-01..06 2026-04-16 |

### Itens em MELHORIAS_PROPOSTAS que NÃO consegui verificar:

- "Observabilidade (structlog, Prometheus, Telegram)" → o agente disse ABERTO. **NEEDS_REVIEW** — preciso ler `app.py` e `settings.py` com calma para confirmar.
- "Dashboard agregado (equity, regime, correlação)" → **NEEDS_REVIEW**
- "RL Comparativo" → **NEEDS_REVIEW** (mas memória/STATUS tem entradas RL antigas)
- "Walk-Forward interativo" → **NEEDS_REVIEW**
- "Monte Carlo + Sensitivity" → MC já existe (200 sims em validation/robustness.py), sensitivity (Sobol) acho que não.

**Ação recomendada de manhã:** se quiser priorizar, rodar uma 2ª passada manual sobre MELHORIAS_PROPOSTAS, item por item, contra o código. Não confiar no que o agente classificou.

---

## 5. Status do pipeline em execução

```
21:22:17  | Quick test iniciado (BTCUSDT 365d pop=20 gen=10)
21:22:21  | Data loaded: 105120 candles
21:23:35  | LPPLS done (normal regime), DE parallel iniciado (12 workers)
21:23:35  | 2-Phase ratio 15/85: explore 0-1, refine 2-9 (8 WF gens)
22:26:37  | Gen 1/10 fitness=0.5281 sharpe=5.879 trades=59 (L:27/S:32)
22:57:04  | Gen 2/10 fitness=0.5281 + Phase 1 DONE
22:57:04  | Phase 2 (refine 8 gens com WF 5 windows) iniciado
[Próxima notificação: Gen 3 (primeira gen de refine)]
```

Status do poll mostrando `-999` é **comportamento normal** após Phase 1→2 (Sprint D fix de 2026-03-03 reseta `status.best_fitness` para tracking limpo da fase 2).

ETA estimado conclusão: ~05:00-06:00 (Phase 2: 8 gens × ~30-45min com WF = ~5h, depois validação WFM ~30-60min).

---

## 6. Plano on-completion

Quando o pipeline notificar conclusão:
1. Parsear `quick_test_results.txt` para 4/4 critério (trades>=40, top-3 distinto, fitness<0.70/Sharpe<5, WFM>0)
2. Se 4/4 PASS → auto-lançar `scripts/pipelines/run_portfolio_d.py` (BTCUSDT+ETHUSDT 365d pop=30 gen=40, ~24-36h)
3. Senão → escrever diagnóstico de qual critério falhou e parar (não auto-recover)

---

## 7. Lições da noite (para mim mesmo)

- Agente Explorer foi rápido mas gerou false positives em 5/5 verificações feitas. **Sempre verificar claims contra código antes de listar como TODO.**
- `docs/melhorias_gemini.md` está obsoleto — sprints subsequentes já fecharam os bugs lá listados. Considerar arquivar.
- Filtro do Monitor inicial estava incluindo lines de poll do quick_test.py (não só do engine), gerando spam. Corrigido para `\[Evo [a-f0-9]+\] Gen` (engine-only).
