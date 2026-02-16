# YieldOracle - Phased Roadmap

**Based on:** Next Steps & Risks Analysis (2026-02-15)

**Progress:** Phase 8 completed 2026-02-15. To continue: Phase 9 (Fee Model), Phase 10 (Tests), Phase 11 (Production).

---

## Phase 8 — Quick Wins & Robustness (DONE)

| # | Task | Status | Impact |
|---|------|--------|--------|
| 8a | Slippage configurable in Configurator UI | Done | High |
| 8b | Gas estimation in TransactionButton | Done | Medium |
| 8c | TVL cache (5-min TTL) in backend pools.py | Done | Medium |
| 8d | The Graph API key (optional, needs user key) | Deferred | Medium |

## Phase 9 — Fee Model & Accuracy (Next)

| # | Task | Status | Impact |
|---|------|--------|--------|
| 9a | Pipe real 24h volume into Monte Carlo | Pending | High |
| 9b | Replace volatility proxy with feesUSD/tvlUSD | Pending | High |
| 9c | wstETH dynamic ratio (Lido/on-chain) | Pending | Medium |

## Phase 10 — Testing & Testnet

| # | Task | Status | Impact |
|---|------|--------|--------|
| 10a | Backend tests (Monte Carlo, Uniswap math) | Pending | High |
| 10b | Arbitrum Sepolia testnet mode | Pending | High |
| 10c | Frontend hook tests (usePoolData, useMintPosition) | Pending | Medium |

## Phase 11 — Production Readiness

| # | Task | Status | Impact |
|---|------|--------|--------|
| 11a | Error tracking (Sentry) | Pending | Medium |
| 11b | Analytics / usage metrics | Pending | Low |
| 11c | Deploy (Vercel + Railway/Fly.io) | Pending | High |

## Phase 12 — Advanced Features

| # | Task | Status | Impact |
|---|------|--------|--------|
| 12a | Rebalance engine (out-of-range detection) | Pending | Medium |
| 12b | Alerts (out-of-range, P&L) | Pending | Low |
| 12c | Multi-position strategy (barbell, ladder) | Pending | Low |
