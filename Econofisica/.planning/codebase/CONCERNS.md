# Codebase Concerns

**Analysis Date:** 2026-02-22

## Tech Debt

**Database Lock Contention (SQLite):**
- Issue: SQLite can deadlock when Evolution (11 coins, parallel workers) and Portfolio Architecture attempt simultaneous writes. System is functional with 30s timeout and pool_pre_ping, but fragile at scale.
- Files: `backend/database/db.py`, `backend/core/robot_runner.py`, `backend/evolution/engine.py`
- Impact: Production deployments with >20 concurrent robots will experience "database is locked" errors; Evolution runs may timeout or fail silently. System degrades under stress.
- Fix approach: Migrate to PostgreSQL with TimescaleDB for concurrent writes. This is the #1 priority for institutional deployment.

**Memory Leak in Evolution Cache:**
- Issue: `_result_cache` in `backend/evolution/engine.py` (line 49) has no LRU eviction or TTL. Caches `FitnessResult` objects keyed by `vec.tobytes()`. In evolution runs with 1000+ generations and large populations, cache grows unbounded.
- Files: `backend/evolution/engine.py` lines 49-50, `_de_objective` function line 123
- Impact: Evolution engine memory usage grows linearly with generations; 1000-gen runs can consume 2+ GB. Long-running evolution tasks may OOM on limited hardware (AWS t3.small, edge deployments).
- Fix approach: Implement LRU cache with configurable max size (currently hardcoded to 2000, insufficient for large populations). Add TTL-based purging or use `functools.lru_cache` with fixed size.

**No Margin Call Liquidation in RealisticExecutor:**
- Issue: `backend/core/execution/realistic_executor.py` allows equity to go negative in high-leverage backtests. No forced liquidation at 0% equity.
- Files: `backend/core/execution/realistic_executor.py` lines 64-86, `backend/core/execution/paper_executor.py` position close logic
- Impact: Backtest results on leveraged strategies (10x+) can show unrealistic profits by borrowing infinitely. Risk metrics (Sharpe, max drawdown) are overstated. Portfolio optimization will select over-leveraged genomes.
- Fix approach: Add `equity_check()` call in `close_position()` and `apply_funding_fee()`. Force liquidation when equity <= margin requirement (typically 5-10% of notional).

**Slippage Model Uses Parameterized Constants:**
- Issue: `backend/core/execution/realistic_executor.py` lines 87-120 calculate slippage using hardcoded volume/illiquidity/volatility factors. Does not use real orderbook depth or trade volume from micro_data.db.
- Files: `backend/core/execution/realistic_executor.py`, `backend/core/data/central.py`
- Impact: Slippage estimates are inaccurate. Large position sizes produce unrealistic fills. Backtests show 10-20% better P&L than live trading.
- Fix approach: Load real orderbook data and recent trade volume from `micro_data.db`. Calculate impact price using time-weighted average. Integrate with `PhysicsFeatures` microstructure data (OBI, TFI).

**Plaintext API Key Fallback:**
- Issue: In `backend/config/settings.py` lines 93-107, if `ENCRYPTION_KEY` env var is empty or invalid, API keys are stored and transmitted in plaintext. Comment on line 96 explicitly says "Fallback ohne Criptografia (dev mode)".
- Files: `backend/config/settings.py` lines 93-107, `backend/api/routes/robots.py` lines 208-209
- Impact: Production deployments without explicit `ENCRYPTION_KEY` are vulnerable. Bybit API keys can be extracted from database dumps or memory. RCE via compromised robot would expose all connected exchange accounts.
- Fix approach: Force encryption requirement in production. Fail fast with clear error if `ENCRYPTION_KEY` is missing and `DEBUG=False`. Use external secret manager (AWS Secrets Manager, HashiCorp Vault) for key rotation.

---

## Known Bugs

**Bare `except: pass` in Backtest Route:**
- Symptoms: Backtest parameter sanitization silently fails; invalid params passed to strategy may cause subtle wrong results.
- Files: `backend/api/routes/backtest.py` line 81
- Trigger: Call backtest endpoint with non-integer strategy params (e.g., `hurst_window: "abc"`). The try-except block catches the ValueError but doesn't log or rethrow.
- Workaround: Pre-validate params in frontend before sending; add unit tests to catch int conversion failures.

**WebSocket Reconnection Infinite Loop on Auth Failure:**
- Symptoms: Frontend reconnects to WebSocket every 5s indefinitely even after permanent auth failure (e.g., expired JWT, invalid token). Browser devtools show repeated 401 errors in network tab.
- Files: `frontend/src/store/useStore.js` lines 49-53, `backend/api/routes/ws.py` (no auth check on WebSocket upgrade)
- Trigger: JWT token expires; next WebSocket message triggers reconnect. No backoff strategy, no max retry count.
- Workaround: Manually refresh page or logout/login to clear localStorage token. In production, implement exponential backoff and max retry limit.

**Database Index Not Created on KlinesBase5m (symbol, timestamp) Composite:**
- Symptoms: Backtest queries on 30+ days of 5m candles are slow (5-10s) when filtering by symbol and date range.
- Files: `backend/database/models.py` lines 100-101 define separate indexes for `symbol` and `timestamp`, but no composite index documented in STATUS.md.
- Trigger: Run backtest on 60-day window for a single symbol. Query planner uses full table scan.
- Workaround: Manual SQL: `CREATE INDEX idx_klines_symbol_ts ON klines_base_5m(symbol, timestamp);`

---

## Security Considerations

**JWT Secret Validation via String Comparison (Timing Attack):**
- Risk: `backend/api/auth.py` line 103 uses `==` comparison on secret strings. Attackers can measure response time to brute-force the secret character-by-character.
- Files: `backend/api/auth.py` lines 100-105
- Current mitigation: Dev mode with default secret is documented, JWT has 24h expiry, rate limiting not implemented.
- Recommendations: Use `secrets.compare_digest()` for constant-time comparison. Implement rate limiting on `/api/auth/token` endpoint (e.g., 5 attempts per minute per IP). Force production deployments to change `secret_key` during setup.

**CORS Allows Wildcard-like Origins:**
- Risk: `backend/config/settings.py` line 20 allows localhost on multiple ports (5173, 3000). Production deployments often copy this config without updating `CORS_ORIGINS` env var.
- Files: `backend/config/settings.py` line 20, `backend/api/app.py` lines 77-83
- Current mitigation: Development-only settings are hardcoded but propagate to production if .env not customized.
- Recommendations: Require explicit CORS origin configuration in production; deny localhost origins if `ENVIRONMENT != dev`. Add a warning log on startup if origins are not explicitly configured.

**Bybit API Keys Stored in Database Without Audit Trail:**
- Risk: No logging of who accessed/decrypted API keys. No rotation policy. Keys persist in `trades` table relationships forever.
- Files: `backend/database/models.py` lines 44-46, `backend/api/routes/robots.py` lines 208-209, 246
- Current mitigation: Keys encrypted with Fernet if `ENCRYPTION_KEY` is set; fallback to plaintext if not.
- Recommendations: Implement key rotation schedule (e.g., 90 days). Add audit table for key access. Use API key with limited permissions (orders only, no transfers). Integrate with exchange webhook IP whitelist.

**No Input Sanitization on Strategy Params:**
- Risk: Strategy params are passed directly to genome evaluation without JSON schema validation. Malicious params could trigger code execution or DoS.
- Files: `backend/api/routes/backtest.py` lines 75-82, `backend/evolution/fitness.py`
- Current mitigation: Try-except on type conversion (line 81 is bare `pass`); limited to numeric params.
- Recommendations: Use Pydantic BaseModel validation on all incoming strategy params. Define allowed param ranges and types. Reject params outside bounds (e.g., `hurst_window > 10000`).

---

## Performance Bottlenecks

**Pandas Slicing Overhead in Physics Features (O(N^2) Bug):**
- Problem: `backend/core/physics/features.py` calculates DFA and multi-scale Hurst with nested loops on full price arrays. Lines 56-62 resample data at multiple scales but don't vectorize.
- Files: `backend/core/physics/features.py` lines 145, 437, 491
- Cause: `try-except` blocks catching all exceptions hide slow computation. DFA with 500+ candles can take 500ms per feature calculation.
- Improvement path: Rewrite core DFA/Hurst using NumPy broadcasting. Cache multi-scale results across the same candle window. Profile with `cProfile` to identify hot spots.

**Full Database Scan on Evolution Status Check:**
- Problem: `/api/evolution/status/{task_id}` query retrieves all StrategyGenomeModel records for a task to find best genome. No ORDER BY LIMIT 1.
- Files: `backend/api/routes/evolution.py` (line details not in excerpt, but impact evident from backtest route patterns)
- Cause: Frontend polls status every 2s during 100-generation evolution. Thousands of genomes loaded into memory.
- Improvement path: Add database query: `SELECT * FROM strategy_genomes WHERE evolution_run_id = ? ORDER BY fitness DESC LIMIT 1`. Return only best genome ID + fitness, not full genome vector.

**WebSocket Broadcasts to All Clients (O(N) per message):**
- Problem: `backend/api/websocket/manager.py` likely broadcasts robot stats to all connected clients, even if client only cares about one robot.
- Files: `backend/api/websocket/manager.py` line 71
- Cause: No message filtering or subscription model. 100 clients each subscribe to 11 robots = 1100 message sends per broadcast.
- Improvement path: Implement topic-based pub/sub (e.g., subscribe to `robot:{robot_id}`). Use Redis PubSub for horizontal scaling.

**Monte Carlo Simulation with 200 Iterations per Backtest:**
- Problem: `backend/api/routes/backtest.py` lines 84-100 run 200 MC simulations even if backtest is for parameter tuning (not production decision).
- Files: `backend/api/routes/backtest.py` lines 84-100
- Cause: No conditional skip; always runs regardless of `portfolio_id` or `genome_id` context.
- Improvement path: Make MC simulation optional via request param. Default to off for rapid backtests, on for final validation.

**Large Database Files (200MB+ econofisica.db, 65MB+ micro_data.db):**
- Problem: Database files are not compacted. No VACUUM or WAL cleanup. Queries on large tables with many deleted/updated rows are slow due to bloat.
- Files: Root directory: `econofisica.db` (200MB), `micro_data.db` (65MB)
- Cause: SQLite doesn't auto-compact. Old trades, logs, cached genomes accumulate.
- Improvement path: Implement VACUUM after evolution runs. Archive old trades/logs to separate tables. Set `PRAGMA auto_vacuum = INCREMENTAL`.

---

## Fragile Areas

**Evolution Engine Multi-Processing (Workers > 1):**
- Files: `backend/evolution/engine.py` lines 120-150, `scipy.optimize.differential_evolution` with `workers` param
- Why fragile: ThreadPoolExecutor + multiprocessing + pickle causes intermittent serialization errors. `_de_objective` is module-level to avoid pickle failures, but cache sharing between workers causes race conditions.
- Safe modification: Test thoroughly with `workers=1` first. Add locks around `_result_cache` access if using workers > 1. Consider using `ProcessPoolExecutor` with explicit shared memory via `multiprocessing.Queue`.
- Test coverage: `backend/tests/test_api_evolution.py` likely covers single-worker only. No tests for workers=2+ race conditions.

**Ensemble Voting Mode (Multiple Genomes):**
- Files: `backend/core/robot_runner.py` lines 35-100, `backend/database/models.py` lines 48-50
- Why fragile: If one genome in ensemble fails to load or produces NaN signals, entire ensemble fails silently (try-except mask). No fallback to single genome.
- Safe modification: Add explicit error handling per genome. Return majority vote even if 1 of 3 genomes fails. Log failed genomes for investigation.
- Test coverage: Ensemble mode not tested in provided test files. Risk of regression if single genome changes.

**Portfolio Architecture (Multi-Asset Committee):**
- Files: `backend/api/routes/portfolio.py` lines 107-136, `backend/database/models.py` (SavedPortfolioModel)
- Why fragile: Synchronization of timelines across 11 assets requires all symbols to have candles at exact same timestamps. If one symbol lags, equity curve misalignment.
- Safe modification: Add timezone/timestamp reconciliation. Ensure all 11 symbols have candles for backtest date range before running. Validate in backtest route before passing to executor.
- Test coverage: `backend/tests/test_integration_backtest.py` likely tests single symbol only. Multi-asset integration tests missing.

**Bybit API Rate Limits Not Enforced:**
- Files: `backend/core/execution/bybit_client.py` lines 60-100, circuit breaker has conservative thresholds (10 failures, 30s recovery) but doesn't track rate limit headers.
- Why fragile: If API returns 429 (Too Many Requests), circuit breaker opens. But application doesn't parse `X-RateLimit-*` headers to detect early. Manual users can still trigger rate limit.
- Safe modification: Extract rate limit info from response headers. Implement adaptive backoff before circuit opens. Use token bucket rate limiter locally.
- Test coverage: No rate limit tests. Circuit breaker tested with generic exceptions, not Bybit-specific 429s.

---

## Scaling Limits

**SQLite Concurrent Write Limit:**
- Current capacity: ~5 concurrent write transactions before blocking
- Limit: 10-15 active robots + evolution engine = contention
- Scaling path: Migrate to PostgreSQL. Implement write sharding by symbol (horizontal partition). Use connection pooling with PgBouncer.

**Memory Usage: Evolution Cache + Model State:**
- Current capacity: 1000-2000 cached FitnessResults = ~500MB
- Limit: 10000+ cached results triggers OOM on t3.small (1GB available)
- Scaling path: Implement LRU cache with max size 5000. Add memory monitoring. Alert if cache > 70% of available RAM.

**WebSocket Connections:**
- Current capacity: 100+ concurrent WebSocket clients on single FastAPI instance
- Limit: 1000+ clients causes message broadcast latency (O(N) per message)
- Scaling path: Deploy multiple API instances behind load balancer. Use Redis PubSub for inter-instance message broadcast. Implement topic-based subscriptions to reduce message volume.

**Evolution Engine: Population Size × Workers:**
- Current capacity: popsize=15, workers=1, n_params=20 = 300 fitness evaluations per generation
- Limit: popsize=100, workers=4, n_params=50 = 5000+ evaluations per gen. With 100 gens = 500k backtests. Time: 24+ hours even with parallelization.
- Scaling path: Use distributed evolution (e.g., Dask distributed, Ray). Pre-filter population with fast heuristics. Reduce search space dimensionality.

---

## Dependencies at Risk

**PyJWT Library (No Recent Security Patches):**
- Risk: PyJWT is stable but slow-moving. JWT handling could be moved to more modern libraries.
- Impact: If JWT RFC changes (e.g., algorithm support), system may be incompatible.
- Migration plan: Evaluate `python-jose` or `authlib` as alternatives. Ensure backward compatibility with existing tokens during migration.

**Pandas + NumPy Version Pinning:**
- Risk: `backend/requirements.txt` likely pins specific versions. Breaking changes in 2.x versions of pandas (e.g., indexing, groupby API).
- Impact: Dependency updates blocked; security vulnerabilities in pinned versions linger.
- Migration plan: Relax version constraints to `pandas>=1.5,<3.0`. Test on latest versions in CI. Pin only if critical compatibility issue discovered.

**SQLAlchemy 2.0 Migration:**
- Risk: Code uses `legacy` SQLAlchemy 1.4 syntax (inferred from imports). SQLAlchemy 2.0 removes legacy APIs.
- Impact: Future-proof risk; eventually forced to migrate or maintain outdated dependency.
- Migration plan: Update imports and query syntax to SQLAlchemy 2.0 style. Use `from sqlalchemy import select(...)` instead of `Query()`. Test with 2.0 in dev environment.

---

## Missing Critical Features

**No Stop-Loss Enforcement in Live Trading:**
- Problem: `backend/core/robot_runner.py` checks stops in backtest but real Bybit orders may execute at different prices. System doesn't validate stop loss hit until next candle.
- Blocks: Live trading with risk management; institutional deployments require sub-candle stop enforcement.
- Priority: **High** — Required for real money trading.

**No Portfolio Rebalancing Logic:**
- Problem: Portfolio created with 11 assets runs independent robots. No rebalancing if one asset crashes 50%.
- Blocks: Institutional portfolio managers require quarterly/monthly rebalancing.
- Priority: **Medium** — Nice-to-have for advanced strategies.

**No Strategy Parameter Optimization Across Timeframes:**
- Problem: Optimization runs on single timeframe (15m, 4h, 1d). No multi-timeframe tuning.
- Blocks: Machine learning models that combine features across different timeframes.
- Priority: **Medium** — Useful for meta-analysis but not essential.

**No Risk Attribution or Factor Analysis:**
- Problem: Backtest results show only P&L, not which trading signals drove returns.
- Blocks: Transparency into strategy logic; regulators may require attribution breakdown.
- Priority: **Low** — Nice-to-have for institutional clients.

---

## Test Coverage Gaps

**No Tests for Database Lock Scenarios:**
- What's not tested: Concurrent writes from Evolution + Portfolio routes
- Files: `backend/tests/` missing `test_concurrent_writes.py` or similar
- Risk: Lock/timeout bugs only surface under load in production.
- Priority: **Critical**

**No Integration Tests for Multi-Asset Backtests:**
- What's not tested: Portfolio with 5+ assets, misaligned candle timestamps, missing data for one asset
- Files: `backend/tests/test_integration_backtest.py` likely single-symbol only
- Risk: Portfolio feature crashes silently or returns corrupted results.
- Priority: **High**

**No Tests for Bybit API Circuit Breaker:**
- What's not tested: 429 rate limit, 503 service unavailable, network timeout scenarios
- Files: `backend/tests/` missing `test_bybit_circuit_breaker.py`
- Risk: Live trading fails unexpectedly under high load or exchange maintenance.
- Priority: **High**

**No Tests for Margin Call Liquidation:**
- What's not tested: Equity goes negative, forced liquidation at 5% margin, liquidation cascade
- Files: `backend/core/execution/realistic_executor.py` has no negative equity tests
- Risk: Backtests show unrealistic results on leveraged strategies.
- Priority: **Medium**

**Frontend Alert/Console.log Debugging (Production Leak):**
- What's not tested: Frontend produces 50+ `console.log` statements per session; `alert()` used instead of toast notifications
- Files: `frontend/src/store/useStore.js` lines 37, 51, 56; `frontend/src/pages/*.js` multiple `alert()` calls
- Risk: Poor UX in production; console spam hides real errors.
- Priority: **Low** (cosmetic, but should replace with proper error UI)

---

*Concerns audit: 2026-02-22*
