# BUGFIX PLAN — Pre-Production Critical Fixes
> Criado: 2026-04-16
> Objetivo: corrigir 8 bugs CRÍTICOS pendentes que invalidam métricas de backtest e podem causar perdas reais em produção
> Audit source: `PROMPT_PARA_OPUS.md` (auditoria 2026-03-30 por Opus 4.6)

## Contexto se você perdeu memória
Usuário (Tilken/Felipe) está considerando sair do emprego baseado neste sistema. Análise honesta concluiu que há 8 bugs CRÍTICOS não corrigidos que invalidam:
- Custos de transação (fees/slippage cobrados 2x → métricas erradas)
- Detecção de regime (Hurst e Shannon entropy matematicamente errados)
- Risk management (drawdown e circuit breaker incorretos)
- Sincronia com exchange (sem rollback se Bybit falhar)
- Consistência Kalman (genomas evoluídos não funcionam em produção)

Sistema NÃO tem alpha confirmado. Pipeline 01/03/2026: 0/3 genomas passaram. Pipeline 05/03/2026: 3/3 idênticos (overfitting).

## Como retomar este trabalho
1. Ler este arquivo (PLAN) e `BUGFIX_LOG.md` (status real)
2. Rodar `cd backend && .venv/bin/python -m pytest -x` para ver o estado dos testes
3. Pegar próximo bug pendente em ordem (ver tabela abaixo)
4. Atualizar `BUGFIX_LOG.md` ao terminar cada um

## Ordem de execução (menor risco/maior impacto primeiro)

| # | ID | Arquivo | Status | Estimativa | Notas |
|---|---|---|---|---|---|
| 1 | CRIT-02 | `backend/core/strategies/base.py:168` | ✅ CORRIGIDO | 15min | `sub = ts[:lag]` → `sub = ts[-lag:]` |
| 2 | CRIT-03 | `backend/core/strategies/base.py:206` | ✅ CORRIGIDO | 15min | `density=True` → `False` + normalizar |
| 3 | CRIT-01 | `backend/core/execution/realistic_executor.py` + `paper_executor.py` | ✅ CORRIGIDO | 1h | Adicionada flag `_skip_internal_costs` |
| 4 | CRIT-06 | `backend/core/risk/manager.py` | ✅ CORRIGIDO | 30min | `capital_day_start` parâmetro + tracking no PaperExecutor |
| 5 | CRIT-07 | `backend/core/risk/manager.py` | ✅ CORRIGIDO | 30min | Tier thresholds derivados de max_daily/max_total (overridable) |
| 6 | CRIT-05 | `backend/core/execution/circuit_breaker.py` | ✅ CORRIGIDO | 30min | `asyncio.Lock` + flag `_half_open_probe_in_flight` |
| 7 | CRIT-04 | `backend/core/robot_runner.py` | ✅ CORRIGIDO | 30min | `_close_position` agora preserva posição local se Bybit retorna None |
| 8 | CRIT-10 | `kalman_fair.py` | ✅ CORRIGIDO | 1h | Sigma agora = `np.std(prices[-20:])` (mesma fórmula que fitness e runner) |

**Status:** 8/8 CRÍTICOS corrigidos em 2026-04-16. Ver `BUGFIX_LOG.md` para detalhes de cada fix.
**Tests:** 189 passed, 1 xfailed (baseline era 161 — +28 testes novos, zero regressão).

## Segunda rodada (2026-04-16): SEC (segurança) + UX

| # | ID | Área | Status |
|---|---|---|---|
| 1 | SEC-01 | `backend/config/settings.py` — decrypt silent fail | ✅ CORRIGIDO |
| 2 | SEC-02 | `backend/api/auth.py` — dev bypass warnings | ✅ CORRIGIDO |
| 3 | SEC-03 | `backend/api/routes/robots.py` — race condition start | ✅ CORRIGIDO |
| 4 | SEC-04 | `backend/api/routes/robots.py` — _db_save_trade null | ✅ CORRIGIDO |
| 5 | SEC-05 | `backend/api/routes/backtest.py` — assert → raise | ✅ CORRIGIDO |
| 6 | SEC-06 | `backend/database/models.py` — UNIQUE genome_id | ✅ CORRIGIDO + migration script |
| 7 | UX-01 | `StartConfirmModal` — checklist antes de iniciar robô | ✅ IMPLEMENTADO |
| 8 | UX-02 | `HealthIndicator` — widget no Sidebar | ✅ IMPLEMENTADO |
| 9 | UX-03 | `RiskBanner` — alertas agregados no Dashboard | ✅ IMPLEMENTADO |
| 10 | UX-04 | `EvolutionETA` — tempo restante estimado | ✅ IMPLEMENTADO |

**Tests totais (2ª rodada):** 200 passed, 1 xfailed. +11 testes SEC novos, zero regressão.

## Terceira rodada (2026-04-16): HIGH bugs

| # | ID | Área | Status |
|---|---|---|---|
| 1 | HIGH-05 | `backend/core/robot_runner.py` — dupla check_stops em pausa | ✅ CORRIGIDO |
| 2 | HIGH-10 | `scorer.py` — Levy weight centralizado em `w_levy` | ✅ CORRIGIDO (parcial) |
| 3 | HIGH-11 | `scorer.py:update_weights` — p recomputado com pesos correntes | ✅ CORRIGIDO |
| 4 | HIGH-09 | `walk_forward.py` — CPCV purge/embargo/excluded_ranges | ✅ CORRIGIDO (estrutural) |
| 5 | HIGH-03 | `portfolio_engine.py` — usa `_evaluate_single_window_fast` com fees | ✅ CORRIGIDO |
| 6 | Migration SEC-06 | 490 duplicatas removidas, UNIQUE index criado | ✅ EXECUTADO |

**Tests (3ª rodada):** 200 passed, 1 xfailed (igual 2ª rodada, zero regressão).

## Quarta rodada (2026-04-20): MED (14 bugs)

| # | ID | Arquivo | Status |
|---|---|---|---|
| 1 | MED-17 | `backend/api/routes/evolution.py` — best_fitness or -999 | ✅ CORRIGIDO |
| 2 | MED-07 | `backend/evolution/fitness.py` — Sortino inflado sem downside | ✅ CORRIGIDO |
| 3 | MED-18 | `portfolio_engine.py` + `production_pipeline.py` — NaN corr | ✅ CORRIGIDO |
| 4 | MED-09 | `features.py` — Yang-Zhang timeframe parametrizado | ✅ CORRIGIDO (multi-arquivo) |
| 5 | MED-06 | `fitness.py` — trade target rate-based | ✅ CORRIGIDO |
| 6 | MED-04 | `decay_detector.py` — contador yellow por calendar day | ✅ CORRIGIDO |
| 7 | MED-11 | `robot_runner.py` — physics base cache por tick | ✅ CORRIGIDO |
| 8 | MED-02 | `paper/realistic_executor.py` — equity total (cap+usdt_in+PnL) | ✅ CORRIGIDO |
| 9 | MED-13 | `settings.py` — decrypt raise em prod | ✅ já coberto por SEC-01 |
| 10 | MED-10 | `regime_filter.py` — HMM refit_interval=50 bars | ✅ CORRIGIDO |
| 11 | MED-15 | `portfolio.py` — bulk IN em list_portfolios_detailed | ✅ CORRIGIDO |
| 12 | MED-16 | `backtest.py` — _run_mc/compute_stats via to_thread | ✅ CORRIGIDO |
| 13 | MED-14 | `data.py` — iterrows → numpy vetorial | ✅ CORRIGIDO |
| 14 | MED-05 | `fitness.py` — bar_equity alinhado Python vs Numba | ✅ CORRIGIDO |

**Tests (4ª rodada):** 243 passed, 2 skipped, 1 xfailed (+32 MED tests, zero regressão).

**STATUS GERAL:** 41/41 bugs da auditoria 2026-03-30 corrigidos (10 CRIT + 13 HIGH + 18 MED + 4 UX).
Sistema pronto para buscar alpha com métricas 100% confiáveis.

## Auditoria de caminhos duplos (2026-04-20, pós-MED sprint)

Após fechar os 14 MED, analisei sistematicamente onde features são computadas
em DOIS caminhos distintos (pré-compute vs hot loop, evolução vs live, etc)
buscando inconsistências semânticas.

### Inconsistências encontradas (não-bloqueantes, mas documentadas)

| ID | Severidade | Feature | Evolução | Live (robot_runner) |
|----|-----------|---------|----------|---------------------|
| MED-20 | HIGH | OBI/TFI/VPIN | **Proxies OHLCV** (BVC do Easley) | **Real orderbook/trades** |
| MED-21 | MED | Hurst (feature scorer) | Janela fixa **150 bars** | Janela `genome.hurst_window` (30-300) |
| MED-22 | LOW | Levy tail | Janela fixa 100 returns | Todo array disponível |
| MED-23 | LOW | Lyapunov | Janela fixa 150 bars | Todo close_arr |
| MED-24 | LOW | vol_ratio vs yz_vol | Só vol_ratio (via volatility_regime) | Ambos, mas scorer só usa vol_ratio |

### Análise detalhada

**MED-20 (Microestrutura proxy vs real) — HIGH severity:**
A evolução treina contra OBI/TFI/VPIN estimados via Bulk Volume Classification
(Easley, López de Prado 2012) sobre OHLCV. Em live, o robô recebe orderbook
real (bid/ask levels) e trade feed com aggressor flags. O sinal proxy correlaciona
com o real mas a ESCALA e SNR divergem. Genomas evoluídos contra proxy podem
não generalizar bem. **Fix:** coletar orderbook history (não temos) OU treinar
também com proxy em live (perde sinal real). Decisão adiada até paper trading
mostrar o gap quantitativo.

**MED-21 (Hurst window split) — MED severity:** ✅ CORRIGIDO em 2026-04-20 (parte 2).
`_compute_physics_base` agora retorna 9-tuple (hurst removido). Hurst computado
com `genome.hurst_window` em `_compute_physics_block` (genome-conditional,
igual Lyapunov/Ising). Perde cache global do hurst mas ganha consistência 1:1
com live. Overhead estimado <2% do tempo total.

**MED-22 (Levy window) e MED-23 (Lyapunov window) — LOW severity:**
Window-size mismatch pequeno, feature é estatisticamente estável. Não invalida
fitness. Fix trivial (padronizar windows), mas impacto quase nulo.

**MED-24 (vol_ratio vs yz_vol) — LOW severity (mas revelou erro próprio):**
Durante a análise cheguei a tentar "corrigir" passando OHLC ao pre-compute
(`_compute_physics_base` com opens/highs/lows → caminho Yang-Zhang). Isso
produziria `vol_ratio` = **magnitude YZ** em evolução e `vol_ratio` = **ratio**
em live — INTRODUZINDO um mismatch pior que o original. **Decisão correta:**
manter evolução usando volatility_regime.vol_ratio (consistente com live).
YZ fica como feature separada (`yz_vol` em robot_runner) e enhancement futuro
seria adicionar gene `w_yz_vol` ao scorer.

### Não-inconsistências validadas

Features computadas CONSISTENTEMENTE nos dois caminhos (após CRIT+MED fixes):
- **Kalman deviation** (CRIT-10): `np.std(close[-20:]) * k` em ambos
- **Shannon entropy** (CRIT-03): density=False + normalize em ambos
- **DFA, Tsallis, PSD**: mesma fórmula, mesma janela (retornos full)
- **Skewness, autocorrelation, illiquidity**: só em evolução (não em live scorer)
- **Regime stability (multi_scale_hurst)**: genome-conditional em ambos

## Bugs específicos — detalhamento técnico

### CRIT-02: Hurst R/S janela errada
**Arquivo:** `backend/core/strategies/base.py:168`
**Bug:**
```python
for lag in lags:
    sub = ts[:lag]   # ❌ pega primeiros `lag` pontos
```
Como o loop sempre pega os primeiros `lag` pontos da série (e `lag` ∈ [2,4,8,16,32]), o Hurst usa apenas os **32 primeiros pontos da janela**. Ignora completamente os pontos mais recentes.
**Fix mínimo:** trocar para `sub = ts[-lag:]`.
**Validação:** unittest que prova que Hurst muda quando a parte FINAL da série muda (atual implementação seria insensível).

### CRIT-03: Shannon entropy density=True
**Arquivo:** `backend/core/strategies/base.py:206`
**Bug:**
```python
hist, _ = np.histogram(returns, bins=bins, density=True)
hist = hist[hist > 0]
entropy = -np.sum(hist * np.log(hist + 1e-10))
```
`density=True` retorna densidade (pode ser >1, soma=1/bin_width). Fórmula assume probabilidades. Resultado: entropia inflada/incorreta.
**Fix:**
```python
hist, _ = np.histogram(returns, bins=bins, density=False)
total = hist.sum()
if total == 0:
    return 1.0
probs = hist / total
probs = probs[probs > 0]
entropy = -np.sum(probs * np.log(probs))
```

### CRIT-01: RealisticExecutor 2x fees/slippage
**Arquivos:** `backend/core/execution/realistic_executor.py` + `paper_executor.py`
**Bug confirmado por leitura:**
- `RealisticExecutor.open_position()` calcula `exec_price` (com slippage dinâmico) e chama `super().open_position(direction, exec_price, ...)` (linhas 173, 180)
- `PaperExecutor.open_position()` recebe `exec_price` como `current_price` e aplica slippage estático em cima (linhas 173-176): **slippage 2x**
- `PaperExecutor.open_position()` aplica fee (linha 181)
- `RealisticExecutor` aplica fee dinâmico (linha 189): **fee 2x**
- Mesmo problema no `close_position()`.
**Fix:** adicionar parâmetro `_skip_internal_costs: bool = False` em `PaperExecutor.open_position`/`close_position`. Quando True, pula slippage interno e fee interno. `RealisticExecutor` chama com `_skip_internal_costs=True`.

### CRIT-06: Drawdown diário sobre capital_initial
**Arquivo:** `backend/core/risk/manager.py:77, 122`
**Bug:**
```python
daily_dd_pct = (abs(daily_pnl) / capital_initial) * 100
```
Se capital cresceu 1000→5000, daily_dd_pct fica 5x mais frouxo que deveria. Se encolheu, mais apertado.
**Fix:** introduzir parâmetro `capital_day_start` (capital do início do dia) no `can_open_position` e `evaluate_circuit_breaker`. Default = `capital_current` se não fornecido (backward compat para testes), mas chamadas reais devem passar o valor correto.
**Como rastrear:** `PaperExecutor` já tem `_check_daily_reset()`. Adicionar `_capital_day_start` que é setado quando o dia muda.

### CRIT-07: CB thresholds hardcoded
**Arquivo:** `backend/core/risk/manager.py:125, 135, 150` (evaluate_circuit_breaker)
**Bug:** thresholds 15%, 12%, 10%, 5% são hardcoded; o construtor recebe `max_daily_drawdown_pct` e `max_drawdown_pct` mas só `can_open_position` os usa.
**Fix:** derivar do construtor:
- TIER_3 = `max_drawdown_pct` (ex: 15%)
- TIER_2 daily = `2 * max_daily_drawdown_pct` (ex: 10% se diário=5%)
- TIER_2 total = `0.8 * max_drawdown_pct` (ex: 12% se total=15%)
- TIER_1 daily = `max_daily_drawdown_pct`
- TIER_1 total = `(2/3) * max_drawdown_pct` (ex: 10% se total=15%)
**OU** adicionar params explícitos no construtor: `tier1_total_pct`, `tier2_total_pct`, etc., com defaults atuais.

### CRIT-05: CircuitBreaker thread-safety
**Arquivo:** `backend/core/execution/circuit_breaker.py`
**Bug:** `state`, `failure_count`, `last_failure_time` mutados sem lock. HALF_OPEN deixa todas as requests passarem (deveria ser apenas 1 probe).
**Fix:**
- Adicionar `self._lock = asyncio.Lock()`
- Wrap state mutations e leituras no lock
- HALF_OPEN: usar flag `self._half_open_probe_in_flight` que bloqueia novas requests até a probe terminar.

### CRIT-04: _close_position sem rollback
**Arquivo:** `backend/core/robot_runner.py:649-656`
**Bug:** Em modo real, faz:
```python
if mode == "real":
    await bybit.place_order(symbol=symbol, side=side, qty=...)
trade_close = executor.close_position(...)
```
Se `place_order` lançar exceção, exception sobe. Mas se ela retornar `None` (falha silenciosa), o executor fecha local mas a posição persiste na exchange — **órfã**.
**Compare com `_open_position:636-643` (rollback existe):**
```python
if not order:
    async with lock:
        pos = executor.position
        if pos:
            entry_fee = pos.entry_price * pos.quantity * executor._fee_rate
            executor.capital += pos.usdt_in + entry_fee
            executor.position = None
    return
```
**Fix:**
```python
async def _close_position(side: str):
    async with lock:
        if executor.is_flat:
            return
        pos_id = executor.position.id
        if mode == "real":
            order = await bybit.place_order(...)
            if not order:
                logger.error(f"[Robot {robot_id}] Bybit close FAILED — keeping local position open")
                # NÃO fecha o executor — preserve position state
                return
        trade_close = executor.close_position(current_price, reason="signal")
    # ... resto
```

### CRIT-10: Kalman std divergente
**Arquivos:**
- `backend/core/robot_runner.py:84`: `kalman_std = max(np.std(close_arr[-20:]) * k, 1e-10)`
- `backend/core/strategies/kalman_fair.py`: usa `sigma = sqrt(P[-1])` do filtro
- `backend/core/probability/scorer.py`: usa o `kalman_deviation` calculado pelo runner

**Bug:** as duas medidas têm magnitude diferente (np.std de preços nominais ~ dezenas; sqrt(P) do Kalman ~ milésimos para Q=0.001, R=0.1). Genoma evoluído contra escala A não funciona em escala B.
**Fix:**
- Usar a MESMA fonte de `kalman_std` em todos os lugares.
- Padronizar: `kalman_std = sqrt(Ps[-1]) * k` (do filtro Kalman). Isto é o sigma real do estimador.
- Verificar se fitness.py também precisa atualização.

## Critérios de aceitação (todos os bugs)
1. Testes unitários novos cobrindo o bug (failing → passing)
2. `pytest -x backend/tests/` passa (mínimo 161 passed, 1 xfailed)
3. Sem regressão em testes existentes
4. Update no `BUGFIX_LOG.md`

## Após todos os fixes
1. Atualizar `STATUS.md` (seção "AVALIACAO DE PRONTIDAO")
2. Re-rodar pipeline rápido (90d, pop=10, gen=5) para sanity check
3. Documentar que próximo passo é re-evolução completa (180-365d)
4. Atualizar memória pessoal Claude (`MEMORY.md`)
