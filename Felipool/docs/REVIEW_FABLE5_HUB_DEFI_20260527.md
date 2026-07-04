# Felipool — Review Fable 5 + Plano Hub DeFi Pessoal

**Data**: 2026-07-04 (task encomendada como "20260527") · **Revisor**: Claude Fable 5 · read-only, zero mudança de código
**Escopo**: main + feat/felipool-v2-2026-05-25 + feat/personal-portfolio-tracker-2026-05-25 + feat/morpho-pendle-2026-05-25 + feat/hyperliquid-client
**Método**: duas passadas — assessment estrutural + deep-dive com 4 agentes paralelos sobre worktrees dos branches (findings com file:line verificados nos checkouts)
**Contexto**: pivot decidido — Felipool deixa de ser produto público e vira **hub DeFi pessoal** (income/carry/delta-neutral), 1h/dia + fins de semana.

---

## Sumário executivo

1. **Urgência zero-custo antes de tudo: `git push origin --all`.** O remoto só tem `main` — as 4 feature branches (meses de trabalho, incluindo todo o v1.2.0) vivem só neste disco. E há `Econofisica/.env` no histórico (`5e734ae`): rotacionar `TELEGRAM_BOT_TOKEN`.
2. **O maior problema estrutural é topologia de git, não código.** As 4 branches partem do mesmo merge-base (`d26c66c`); o snapshot v1.2.0/Sprint 25 existe **só na branch v2** — `main` está fossilizado em fev/2026. Overlap real entre branches: apenas `app.py` + um redirect trivial. Consolidação custa uma noite. **Ordem obrigatória v2 → morpho-pendle → tracker**: `morpho_position.py:50` importa `core.morpho_scanner`, que só existe no branch morpho — o detector Morpho do tracker quebra em runtime sem ele.
3. **A camada de execução Bybit tem 3 riscos concretos de dinheiro**: `place_order` dentro de `retry_async(exceptions=(Exception,))` sem `orderLinkId` idempotente (timeout pós-aceite = hedge duplicado/triplicado), fluxo close→open que deixa o LP deshedgeado se o open falhar (erro só em audit log **em memória**), e `round(qty,4)` fixo ignorando qtyStep/minQty. `DRY_RUN_MODE=true` é hoje a única barreira.
4. **A validação estatística do backtest é parcialmente teatro**: look-ahead bias (range "ótimo" via `prices[:200]`/`prices[:500]` — candles futuros à entrada), PnL retroativo fictício quando o hedge dinâmico muda de ratio mid-position, e PBO computado sobre clones jitterizados da própria série. `statistical_validation.py` em si está correto — o problema é o que o alimenta. Os APR/DSR da matriz V4 são upper bound, não estimativa.
5. **O tracker não funciona end-to-end hoje**: selector ABI do Gamma errado (`0xf2faa8b4`; o keccak real de `getTotalAmounts()` é **`0xc4a7761e`** — e o teste mocka o selector errado, então passa verde), Gamma sem token0/token1 → perna cbBTC vale $0, scheduler nunca ligado, 4 addresses placeholder, e falha de RPC vira `current_value=0` → alerta CRITICAL falso + contamina o P&L do summary e a equity curve persistida.
6. **Segurança é fachada em dois pontos**: o Fernet (`config/secrets.py`) é **dead code** — `get_secret` não tem nenhum caller; `bybit_client.py:34-35` e `telegram_bot.py:65-66` leem `os.environ` direto. E a API sobe em `0.0.0.0:8100` com zero auth em todos os endpoints (incluindo force-state do hedge e aprovação de rebalance), com railway.toml pronto para expor isso.
7. **A branch morpho-pendle é metade do pilar 3 de graça**: scanners Morpho/Pendle com APIs oficiais e parsers robustos, allocator greedy correto, 49 testes bons; o relatório da própria branch já valida a tese do pivot (income 8.2% APR/DD≈0 vs LP 9.5%/DD 13.9%). Ressalva: `TRUSTED_CURATORS_BY_ADDR` "best-effort" não verificado — se errado, `trusted_only=True` (default) retorna **zero vaults**.
8. **SPOFs operacionais**: tudo no PC Windows via `.bat` sem log em arquivo; SQLite dentro do OneDrive (WAL + sync = corrupção anunciada) e **dois `safety.db`** em paths diferentes resolvidos por CWD; Telegram polling conflita (409) se PC + Railway rodarem juntos. Roadmap em 6 sprints de ~10-12h na §3.

---

## 1. Assessment

### 1.1 Topologia de branches

```
d26c66c (merge-base comum)
├── main ........................... 72 arquivos (YieldOracle fev/2026, port 8001, CORS :3000)
├── feat/felipool-v2-2026-05-25 .... snapshot Sprint 25 completo (207 arquivos, port 8100) ← trunk de facto
├── feat/morpho-pendle-2026-05-25 .. +15 arquivos (scanners + allocator + UI + /yields)
├── feat/personal-portfolio-tracker  +24 arquivos (tracker) ← branch atual
└── feat/hyperliquid-client ........ 1 arquivo em Econofisica/ (stub HL 214 linhas)
```

Overlaps medidos: v2×tracker = `app.py` + `portfolio/page.tsx` (v2 deletou → redirect 2 linhas; **fica a versão do tracker**); v2×morpho e morpho×tracker = só `app.py` (routers com prefixos disjuntos — conflito textual trivial). Consolidação 95% aditiva; o `app.py` da v2 (lifespan, sessão aiohttp compartilhada, HedgeMonitor, StrategyWorker, PositionMonitor, TelegramBot, slowapi, Sentry) é a base óbvia.

Inconsistências criadas pela divergência (resolvidas no merge): port 8100 vs 8001 (`portfolio-api.ts:4` e `yield-api.ts:4` apontam 8001); CORS de env na v2 vence o hardcode `:3000`; o bot Telegram persistente só existe na v2 e os handlers `/portfolio` e `/yields` foram escritos como funções puras esperando um `bot.on_command()` **que não existe** — o dispatch da v2 é if/elif hardcoded (`telegram_bot.py:~542`); implementar o registry é ~30min. Navbar da v2 não linka `/portfolio` nem `/yield-optimizer` (órfãos pós-merge). Lixo de git: 16 branches `claude/*` de fev — deletar.

### 1.2 Pilar 1 — Strategy/LP+Hedge (v2): qualidade por módulo

30 módulos core (~8k linhas), async-first, Pydantic, logging estruturado, zero `print`. Grade A- de arquitetura, com uma inversão de camada: `core/pool_scanner.py:61,156` importa de `routes.pools` (só funciona pelo hack de sys.path de `tests/test_backtester.py:8`).

**🔴 Backtester (`backtester.py`, 902L) — números inflados por 3 vias:**
- **Look-ahead**: `dynamic_range` calcula sigma com `prices[:200]` (L374) e asymmetric com `prices[:500]` (L398) — os *primeiros* candles da série, futuro relativo à entrada. Corrigir para janela retroativa.
- **PnL retroativo do hedge dinâmico**: L474 muda `hedge_size_ratio` mid-position, mas o mark-to-market (L515-523) e o fechamento (L137-143) computam PnL como se o ratio novo valesse desde `entry_price`.
- **PBO decorativo**: `_compute_backtest_validation` (L782-812) gera a "matriz de candidatos" clonando os retornos da própria estratégia + jitter 0.3σ (L801-805); `n_trials_optimized=10` chutado (L739). PBO sobre clones de si mesmo não mede overfitting de seleção. `statistical_validation.py` (DSR Bailey-LdP + CSCV) está **correto e bem testado** — trocar o insumo, não o módulo.
- Menores: saída de range só por `close` (L499, wicks ignorados); gas hardcoded Arbitrum (L24) com param `chain` ignorado; regime inline com threshold 0.50/cooldown 3 candles vs 0.70/12h no `hedge_monitor` — **o backtest não simula o sistema que roda em produção**; re-rodar a matriz com params live antes de alocar capital com base nela.

**🔴 Execução (`execution_engine.py` + `bybit_client.py`) — riscos de dinheiro:**
1. `place_order` via `retry_async(max_retries=2, exceptions=(Exception,))` (`bybit_client.py:268-274`) sem `orderLinkId` → timeout pós-aceite reenvia a market order até 2×.
2. Close→open (L196-199): falha no open (retry de margem L230-237 esgotado) = LP 100% deshedgeado, erro só no audit log em memória (L34).
3. `round(qty,4)` (L162) sem instrument-info; buffer 0.99 (L161) é gambiarra para isso.
4. Retry de margem decide por *substring matching* da mensagem de erro Bybit (L224-241) — trocar por retCode + backoff.
5. `check_margin_safety` decide auto-deleverage sobre saldo cacheado **5 min** (`bybit_client.py:30,140-154`); rate-limit read-modify-write sem lock (L38-60).

**🔴 `safety_store.py` (41L)** — guarda rate-limit de hedge e circuit breaker e é o módulo mais fraco do repo: conexão nova por get/set, sem WAL/busy_timeout, `except Exception: pass` nos dois métodos, e o read-modify-write de `_check_rate_limit()` não é transacional (duas avaliações simultâneas furam o `MAX_CHANGES_PER_DAY=3`).

**🔴 Módulos que protegem dinheiro sem testes**: `hedge_monitor.py` (578L), `position_monitor.py` (421L), `execution_engine.py` (325L) — zero testes diretos; 16/30 módulos core sem teste. A matemática (uniswap_math, monte_carlo, hurst, hedge_calculator, DSR/PBO) está bem coberta; o gap é exatamente a camada de execução/proteção.

**🟠 `hedge_monitor.py`**: estado 100% em memória (restart = stop-loss inativo; alertam via Telegram L388, mas persistir `_entry_price` no safety_store é o fix certo); **race** entre scheduler (L146) e watchdog (L213, `evaluate(force=True)`) sem lock; `force_state` (L622) não seta `_entry_price`; `evaluate(force=True)` ignora vol-lock e confidence (L327, L509); `symbol="ETHUSDT"` default hardcoded (L38); execução disparada via `asyncio.create_task` sem referência (L530).

**🟠 `hedge_calculator.py`**: matemática V3 correta no caso simples, mas empilhada de caps/floors arbitrários (L160, L168-169, L198, L212) que mascaram mistura conceitual no caso t0_stable (L125-138: L derivado de amount1, delta de token0 avaliado a preço de token1, floor esconde); `avg_rate_48` (L322) é média do histórico inteiro, não de 48 entradas.

**🟠 `uniswap_v4.py`**: `KNOWN_HOOKS` (L228-304) tem endereços **que não são hex válido** (`0xbun0...`, 41 chars) — nunca darão match; metadata Bunni/EulerSwap decorativa. `fetch_dynamic_fee_historical_avg` é stub→None (L159-171). **`v4_matrix.py`**: `run_backtest` CPU-bound chamado sync dentro de async (L127, L216) bloqueia o event loop; par volatile/volatile usa preço USD do token0 como preço do par (L31-34) — série errada.

**🟠 `config/secrets.py`**: bem escrito como camada, mas (a) `get_secret` engole exceção e cai para plaintext (L112-117), detecção de prod via `ENV` default "dev"; (b) **nenhum caller** — Fernet inteiro é dead code com 7 testes verdes; (c) `requirements.txt` nem inclui `cryptography` — se `FELIPOOL_FERNET_KEY` for setada em prod sem a lib, cai silencioso em plaintext (guard em secrets.py:41-46); (d) fallback cruzado `ECONO_FERNET_KEY` acopla os projetos sem necessidade. **Ligar de fato ou deletar — fachada é pior que ausência.**

**🟡 Menores**: 6 singletons módulo-level sem lock; fire-and-forget `create_task` sem done-callback; `strategy_cache.py:61` `except: pass`; paper_db N+1 em `get_all_active_sessions()`; `routes/backtest.py` com 1018 linhas (god-route); `telegram_bot.py` duplica `tick_to_price`/`get_token_amounts_v3` (L90, L441), mensagem `/posicao` pode estourar 4096 chars sem split (L834-848), aprovação de rebalance por botão único sem re-confirmação.

**Órfãos/mortos**: `core/fee_model.py` (zero importadores), Fernet desligado, `KNOWN_HOOKS` falso, `KNOWN_V4_SUBGRAPHS` não referenciado, `range_optimizer` closed_form/hybrid mortos. Deletar ou ligar.

**Pontos fortes**: paper_db com WAL+FK+migrations; circuit_breaker persistente com auto-reset por Hurst (fail-closed em `_is_volatility_safe`); volatility watchdog com auto-unlock; pool_scanner com fallback DeFiLlama; `_validate_address()` contra GraphQL injection; assinatura Bybit V5 correta.

### 1.3 Pilar 2 — Portfolio Tracker (branch atual)

Contrato `PositionState` bem definido, degradação por posição (falha → UNKNOWN sem derrubar o scan), JSON-RPC raw com fallback entre RPCs públicas, wallet só via env, zero superfície de escrita. Mas **não funciona end-to-end hoje**:

| # | Bug | Onde | Efeito |
|---|---|---|---|
| 1 | 🔴 Selector `getTotalAmounts()` = `0xf2faa8b4`; keccak real = **`0xc4a7761e`** (os outros 8 selectors estão corretos) | `base.py:96` | Gamma sempre UNKNOWN mesmo com address real; `test_portfolio_morpho_ondo_gamma.py:177` mocka o selector errado → teste valida o bug |
| 2 | 🔴 `detect_gamma_position` chamado sem `token0/token1` → `price0=0.0` | `aggregator.py:58-59`, `gamma_position.py:111-112` | Perna cbBTC vale $0; posição de $200 saudável reportaria CRITICAL |
| 3 | 🔴 Falha de RPC → `_empty_state` com `current_value=0` → regra "posição sumiu" dispara | `alerts.py:79-88` | Pânico falso a cada flake de RPC pública; excluir `status==UNKNOWN` |
| 4 | 🔴 UNKNOWN soma $0 no summary e é persistido sem filtro | `aggregator.py:112-115`, `storage.py` | P&L total despenca; equity curve contaminada |
| 5 | 🔴 `from core.morpho_scanner import ...` fora do try — módulo só existe no branch morpho | `morpho_position.py:50` | ImportError em runtime; **força ordem de merge morpho→tracker** |
| 6 | 🔴 Scheduler nunca iniciado (app.py da branch sem lifespan) | `scheduler.py:111` | Snapshots 1h + daily summary = letra morta (resolvido de graça no lifespan da v2) |
| 7 | 🔴 4 addresses `0x000...0` (PT-sUSDe Sep26, PT-aUSDC Sep26, Gamma cbBTC/USDC, YT-sUSDe Dec26) | `positions_config.py:39,50,106,127` | Pendle resolve via API; Gamma não — $200 no escuro |
| 8 | 🟠 CORS só `localhost:3000`, frontend em `:3100` | `app.py:24` | Dashboard bloqueado (CORS de env da v2 resolve no merge) |
| 9 | 🟠 Decimals de *shares* por heurística "6 se USDC/USDT" — o selector `asset()` existe em `base.py:94` e não é usado | `morpho_position.py:81`, `revert_position.py:55` | Funciona por sorte para USDC; quebra p/ vault de asset ≠6 dec |
| 10 | 🟠 APYs fallback hardcoded (sUSDe 12%, USDY 5%, HLP 12%, Gamma 8%, Revert 7%) sem flag `is_estimate` | vários | Alimentam o APR ponderado e tornam a regra `apy_drop≥30%` inerte |
| 11 | 🟠 HL: parse `apr<1 ? apr : apr/100` falha p/ APR 100-150% expresso como 1.5; shape de `vaultDetails` nunca validado | `hyperliquid_position.py:50` | APR errado silencioso |
| 12 | 🟠 Pendle ignora `cfg.contract_address` e resolve sempre por substring do nome; fallback preço PT=$1.0 fabrica P&L quando API cai | `pendle_position.py:62-66,85-86,125-151` | Deveria virar UNKNOWN |
| 13 | 🟠 SQLite sem WAL/busy_timeout + sqlite3 síncrono em handlers async; `init_schema()` em toda operação; ~30 requests concorrentes por scan sem throttle (429 DeFiLlama provável) | `storage.py:29,73,...` | `database is locked` + rate limit |
| 14 | 🟡 Zero dedupe/cooldown em alertas (~24 pings pela mesma queda de 24h); `ClientSession` nova por eth_call (~25 sessões TCP por scan, `base.py:187-189`); `assert` de import-time em `positions_config.py:137` derruba o processo; frontend sem polling, baseline `Math.min(...,0)` achata a curva; URL do dashboard hardcoded no keyboard Telegram | vários | qualidade de vida |

**Lição estrutural dos "70 testes, 100% cobertura"**: cobrem mocks cujos shapes nunca foram validados contra respostas reais — dois bugs de produção passam verdes. Faltam: teste `selector == keccak(sig)[:4]` (20 linhas, pegaria o bug #1) e golden fixtures de respostas reais (Pendle, Morpho GraphQL, HL Info, DeFiLlama).

### 1.4 Branch morpho-pendle — metade do pilar 3

`morpho_scanner.py` (GraphQL oficial + cross-check DeFiLlama), `pendle_scanner.py` (REST v2 oficial, parser dual-shape robusto, gather por chain), `yield_allocator.py` (greedy multi-constraint correto) + 49 testes acima da média. Resultados live de 2026-05-25: Morpho+Pendle $10K = 8.20% net APR / DD≈0 vs Felipool WBTC/USDC 9.5% / DD 13.9% — a própria branch valida a tese do pivot. Capital mínimo viável ~$5K (com $1K o gas drag come 6.75% do APR) → **allocator é radar, não executor, por enquanto**. Ressalvas:

- 🔴 `TRUSTED_CURATORS_BY_ADDR` (`morpho_scanner.py:44-54`) "best-effort mai/2026", endereços não verificados — se errados, `trusted_only=True` (default) retorna zero vaults e os testes (mockados) não pegam. Validar contra API live antes do merge.
- 🟠 `min_tvl_usd` é param mas o GraphQL hardcoda `supplyAssetsUsd_gte: 1000000` (L137, L165).
- 🟠 Cross-check DeFiLlama indexa por símbolo (L290-292) — colisões "USDC" tornam `defillama_gap_pct` ruído.
- 🟠 Allocator: capital pequeno (target_slot < min $50) → allocation vazia sem fallback de `n_slots` (L182-185); `sharpe_proxy` anualiza média sem anualizar σ — faltou √4, inflado ~2× (L307); drift `N(μ,σ)` prometido no docstring não implementado; `detect_pt_arbitrage` cobra gas de bridge mas só faz match same-chain (L293-309).

### 1.5 HL client (stub, em Econofisica/)

214 linhas, ~40% real: `_lazy_init` com SDK oficial (delega EIP-712 — caminho certo), `get_current_price`/`get_wallet_balance`/`get_positions`/`set_leverage` implementados com degradação; `get_klines`/orderbook/funding/OI/`place_order` = NotImplementedError. Interface espelha o BybitClient (bom p/ swap). Defeitos: chamadas do SDK **síncronas dentro de métodos async** (precisará `asyncio.to_thread`); privkey plaintext no construtor; sem WS. Não há diff em `settings.py` neste branch (premissa do briefing não confirmada).

### 1.6 Redundância entre branches — consolidado

| Recurso | Duplicações | Fix |
|---|---|---|
| Pendle `/v1/{chain}/markets/active` | `pendle_scanner.py:208-229` e `pendle_position.py:36-80` — mesmo endpoint, clients próprios | `protocol_clients/pendle_api.py` |
| HL Info API | `hyperliquid_position.py:17-53` (POST cru) + stub Econofisica (SDK) + pilar 3 futuro | `protocol_clients/hyperliquid_api.py` |
| DeFiLlama | `morpho_scanner.py:27` (yields) + `pendle_position.py:243` (coins) | `protocol_clients/defillama_api.py` |
| Constantes de chain | `morpho_scanner.py:35`, `pendle_scanner.py:27`, `yield_allocator.py:231`, `portfolio_tracker/base.py` (+ `core/chains.py` v2) | unificar |
| Stablecoin sets | `hedge_calculator.py:10`, `backtester.py:329`, `range_optimizer.py:335`, `v4_matrix.py:28` — **conjuntos diferentes** | constante única |
| Math Uniswap / regime deltas | `telegram_bot.py:90,441` duplica `uniswap_math`; `execution_engine.py:93` re-hardcoda `regime_detector.STATE_DELTA` | importar |

Scanners (visão de mercado) e detectors (visão de posição) têm papéis genuinamente diferentes e **devem permanecer separados** — só a camada HTTP/parsing é redundante. Esforço do `protocol_clients/`: ~1 dia.

### 1.7 Buracos operacionais

- **Branches só locais**: origin tem apenas `main`. `git push origin --all` antes de qualquer outra coisa.
- **Secret no histórico**: `Econofisica/.env` em `5e734ae` — rotacionar `TELEGRAM_BOT_TOKEN`; `filter-repo` antes de qualquer compartilhamento do repo.
- **`.bat` sem venv fixo, sem log em arquivo** — crash às 3h da manhã é invisível (mesmo padrão que já causou perda de handlers no Econofisica).
- **Dois `safety.db`**: `Felipool/data/safety.db` (mar/13) e `Felipool/backend/data/safety.db` (mai/25) — path relativo resolvido por CWD; circuit breaker pode ler estado velho. Centralizar em `paths.py` absoluto (padrão Econofisica).
- **OneDrive**: repo inteiro + SQLite ativos em pasta sincronizada. WAL + sync de nuvem = lock/corrupção conhecidos. Mover `.db` de runtime para `%LOCALAPPDATA%\Felipool\` (env `FELIPOOL_DATA_DIR`); OneDrive vira destino de backup, não filesystem quente.
- **Sem auth + bind 0.0.0.0:8100**: qualquer host da LAN chama endpoints de aprovação/execução. Bind `127.0.0.1` resolve 95%; token header estático (5 linhas de middleware) se quiser acessar do celular. **Bloqueante absoluto antes de qualquer deploy Railway** (config já existe e nunca foi exercitada).
- **Telegram polling single-instance**: PC + Railway simultâneos = 409 no getUpdates. Env flag para ligar polling em só um lugar.

---

## 2. Arquitetura proposta — hub DeFi pessoal

### 2.1 Princípio

Um backend (8100), um frontend (3100), um bot Telegram, três pilares de domínio no mesmo processo — o valor do hub é correlacionar os pilares (ex.: alerta "funding HL negativo há 18h" cita a posição HLP do tracker E o hedge ativo do strategy). Nada de microserviço.

### 2.2 Diagrama

```
┌─────────────────────────────────────────────────────────────────────┐
│ FELIPOOL HUB (FastAPI :8100, lifespan único)                        │
│                                                                     │
│  PILAR 1 · STRATEGY (existe — v2)                                   │
│  ├─ pool_scanner / v4_matrix / hook_registry (limpo)                │
│  ├─ backtester (fix look-ahead) + range optimizers (VP, S/R)        │
│  ├─ regime_detector → hedge_monitor → execution_engine              │
│  │                     → [PerpExecutor: Bybit | HL*]                │
│  └─ paper_trading + circuit_breaker + safety_store (WAL+tx)         │
│                                                                     │
│  PILAR 2 · TRACKER (existe — branch tracker, pós-fixes §1.3)        │
│  ├─ 6 detectors → aggregator (UNKNOWN excluído do summary)          │
│  └─ storage (WAL) → alerts (dedupe) → scheduler 1h (no lifespan!)   │
│                                                                     │
│  PILAR 3 · CARRY INTELLIGENCE (metade existe — branch morpho)       │
│  ├─ morpho_scanner + pendle_scanner + yield_allocator   (existe)    │
│  ├─ funding_collector: HL + Bybit → SQLite histórico    (novo)      │
│  ├─ susde_monitor: APY real Ethena + funding agregado   (novo)      │
│  ├─ yt_points_scanner: YT pre-TGE / points multipliers  (novo)      │
│  └─ carry_comparator: ranking único normalizado         (novo)      │
│                                                                     │
│  TRANSVERSAL                                                        │
│  ├─ protocol_clients/: morpho · pendle · hyperliquid · defillama    │
│  │   · chains (mata as duplicações da §1.6)                         │
│  ├─ TelegramBot (v2) + command registry ← /portfolio /yields /carry │
│  ├─ paths.py absoluto; DBs fora do OneDrive (WAL + busy_timeout)    │
│  ├─ secrets.py Fernet LIGADO (fatal-se-prod-sem-chave) ou deletado  │
│  └─ scheduler registry (todos os loops + idade do último tick)      │
└─────────────────────────────────────────────────────────────────────┘
   Frontend Next.js :3100 — home = COCKPIT: net worth (tracker) +
   LP/hedge state (strategy) + top oportunidades (carry) + alertas 24h.
   Páginas existentes viram drill-down. Navbar +2 links órfãos.
```

\* HLClient atrás de interface `PerpExecutor` — ver §2.4.

### 2.3 Novos módulos — o que vale construir

| Módulo | Justificativa | Esforço | Fonte |
|---|---|---|---|
| **funding_collector** | Base de tudo: sUSDe, HLP e qualquer carry dependem de funding. HL não expõe OI histórico mas expõe funding history (pública, sem auth); Bybit já tem `get_funding_rate_history` no hedge route. Coletar 1h/loop e persistir. | ~4h | HL `info.fundingHistory`, Bybit v5 |
| **susde_monitor** | ~$350-450 do portfólio exposto ao carry Ethena. APY real on-chain (delta de `convertToAssets` do sUSDe — o tracker já fala ERC-4626) + funding agregado. Alertas: APY<6%, funding 7d negativo, YT rendendo ~0. Substitui o 12% hardcoded do tracker. | ~6h | on-chain + funding_collector |
| **yt_points_scanner** | Pendle API já retorna YT por market (o scanner filtra PT). Estender: implied vs underlying, dias p/ maturity, flag "points play" quando implied ≫ underlying. Não prever TGE — só ranquear custo de pontos. | ~6h | mesma infra do pendle_scanner |
| **carry_comparator** | Evolução do `/api/yield/baselines`: tabela única Morpho/PTs/sUSDe real/HLP APR normalizada por risco/liquidez/chain. A página de decisão de realocação mensal. | ~4h | agrega os acima |

**Não construir**: executor automático de realocação ($1K não paga gas — 6.75% de drag provado); alpha direcional; indexer próprio; one-click rebalance on-chain (superfície de risco desproporcional a 1h/dia).

### 2.4 HL client — duas fases, só a 1 agora

- **Fase 1 (read-only, ~4h)**: `get_klines`, `get_funding_history` (adicionar — não existe no stub), OI snapshot, ticker; `asyncio.to_thread` nas chamadas do SDK. **Mover de `Econofisica/` para `Felipool/backend/core/execution/`** — o dono natural é o hub; import cruzado entre projetos é dívida. Sem chave privada, sem risco.
- **Fase 2 (signing + orders, adiar)**: só se migrar o hedge de Bybit para HL (motivos válidos: funding melhor, margem na mesma chain). Pré-requisito: extrair `PerpExecutor` do `execution_engine`. O `place_order` HL exige 3 ordens (entry+SL+TP) — não deve bloquear nada do hub.
- Tracker continua usando o POST cru via `protocol_clients/hyperliquid_api.py` — não precisa do SDK para 2 requests. **Trading standalone no HL: não** (alpha direcional pela porta dos fundos).

### 2.5 Dados

`paths.py` único absoluto; DBs separados por domínio (paper/safety/tracker/carry — elimina contenção de writer no SQLite), todos WAL + `busy_timeout=5000`, fora do OneDrive; backup diário `VACUUM INTO` → OneDrive (sync-safe — inverte o problema: OneDrive vira backup, não filesystem quente).

---

## 3. Roadmap (1h/dia + fds ≈ 10-12h por sprint de 2 semanas)

### Sprint 0 — hoje, 15 minutos
`git push origin --all` + rotacionar `TELEGRAM_BOT_TOKEN` (está em `5e734ae`).

### Sprint 1 — Consolidação + bugs bloqueantes do tracker 【P0】
1. Merge `v2 → main` (novo baseline); suite completa. ~1h
2. Merge `morpho-pendle → main` (**antes do tracker** — dependência `morpho_position.py:50`); +1 router. ~30min
3. Merge `tracker → main`; +1 router; page.tsx fica do tracker. ~1h
4. Wiring: PortfolioScheduler no lifespan; command registry no bot + `/portfolio` `/yields`; port 8100 nos 2 services TS; Navbar +2 links; `cryptography` no requirements. ~2h
5. Fix selector Gamma `0xc4a7761e` + teste `keccak(sig)[:4]` para os 9 selectors; Gamma lê `token0()/token1()` on-chain. ~2h
6. Excluir UNKNOWN de summary/alerts/snapshot; WAL + busy_timeout no storage. ~1.5h
7. Preencher 4 addresses placeholder (Gamma cbBTC/USDC urgente — $200 no escuro); validar `TRUSTED_CURATORS_BY_ADDR` contra API live. ~1.5h
8. `paths.py` + DBs fora do OneDrive + deletar `safety.db` órfão; deletar 16 branches `claude/*`; suite (~385 testes) como baseline. ~2h
   **Saída**: main único com tudo, bot único, tracker rodando de hora em hora com dados confiáveis.

### Sprint 2 — Hardening do que protege dinheiro 【P0/P1】
1. `safety_store.py`: WAL + busy_timeout + transação no rate-limit + remover `except: pass`. ~2h
2. Testes de `hedge_monitor` (transições, cooldown, vol-lock, entry_price pós-restart, race scheduler×watchdog) e `position_monitor`. Meta ~20 testes. ~5h
3. `execution_engine`: retry por retCode + backoff; **`orderLinkId` idempotente e retry removido de `place_order`**; instrument-info p/ qtyStep; alerta hard em falha pós-close; extrair `PerpExecutor`. ~4h
4. Bind `127.0.0.1` (ou token middleware); Fernet: ligar `get_secret` em bybit_client/telegram_bot com fatal-se-prod, ou deletar o módulo; remover fallback `ECONO_FERNET_KEY`; chave Bybit **read-only** enquanto DRY_RUN. ~2h

### Sprint 3 — Carry monitor, parte 1 【P1】
1. `protocol_clients/` (pendle, morpho, hyperliquid, defillama, chains); migrar scanners + detectors; sessão aiohttp compartilhada + Semaphore(4) + retry/jitter. ~5h
2. Mover HL client p/ Felipool; fase 1 read-only (klines, funding history, ticker). ~4h
3. `funding_collector` (HL + Bybit → SQLite, loop no scheduler registry). ~4h

### Sprint 4 — Carry monitor, parte 2 【P1】
1. `susde_monitor` + substituir APY 12% hardcoded do tracker. ~4h
2. `yt_points_scanner`. ~5h
3. `carry_comparator` + endpoint + `/carry` no bot; allocator: PT-loop como collateral + curator registry ampliado. ~4h

### Sprint 5 — Cockpit 【P1/P2】
1. Home nova: net worth + LP/hedge + top-5 carry + alertas 24h; EquityCurve SVG → recharts; polling 60s + skeleton no tracker. ~6h
2. Alertas com dedupe/cooldown por (position, kind) + resumo diário unificado (1 mensagem, 3 pilares). ~4h

### Sprint 6 — Ops + correção do backtester 【P2】
1. Aposentar `.bat`: venv fixo + Task Scheduler/NSSM + RotatingFileHandler. ~3h
2. Backup diário `VACUUM INTO`; healthcheck com idade do último tick de cada scheduler (alerta se stale >2h). ~3h
3. Backtester: fix look-ahead (janela retroativa) + fix PnL retroativo; re-rodar matriz V4 com thresholds de produção (0.70/12h) e aceitar números piores; PBO real (N configs de verdade via v4_matrix) ou remover o campo. ~6h
4. Limpeza: fee_model.py, KNOWN_HOOKS falso, closed_form morto, stablecoin-set único, quebrar routes/backtest.py. ~2h

*Deploy Railway (volume persistente, ENV=production, Telegram single-instance) só após S2.4 — nunca antes de auth.*

---

## 4. Melhorias imediatas — priorização

**P0 (antes de qualquer feature nova)**
- [ ] `git push origin --all` + rotacionar token Telegram (Sprint 0 — 15 min).
- [ ] Consolidar branches na ordem v2 → morpho → tracker (S1.1-4) — todo o resto depende.
- [ ] Selector Gamma + teste de selectors (S1.5). Bug confirmado matematicamente.
- [ ] UNKNOWN fora de summary/alerts; WAL no storage (S1.6).
- [ ] Addresses placeholder + curators validados live (S1.7).
- [ ] PortfolioScheduler no lifespan (S1.4).
- [ ] DBs fora do OneDrive + `paths.py` + safety.db único (S1.8).
- [ ] `safety_store` transacional (S2.1).
- [ ] Bind 127.0.0.1 / token; chave Bybit read-only; Fernet ligado-ou-deletado (S2.4).

**P1**
- [ ] `orderLinkId` idempotente + retry fora de `place_order` + instrument-info (S2.3) — obrigatório antes de sair de DRY_RUN.
- [ ] Testes hedge_monitor/position_monitor/execution_engine (S2.2).
- [ ] `protocol_clients/` + golden fixtures das APIs externas (S3.1).
- [ ] Pilar 3: funding_collector → susde_monitor → yt_scanner → comparator (S3-S4).
- [ ] Re-rodar matriz V4 com params de produção antes de alocar capital.
- [ ] APYs hardcoded → fontes reais; flag `is_estimate` no que sobrar.
- [ ] Decimals via `asset()`→`decimals()`; HL APR parse; Pendle fallback $1.0 → UNKNOWN.
- [ ] Generalizar `symbol="ETHUSDT"` hardcoded no hedge_monitor.

**P2**
- [ ] Fix look-ahead/PnL retroativo/PBO do backtester (S6.3).
- [ ] Locks nos singletons; done-callbacks nos create_task; dedupe de alertas; N+1 paper_db.
- [ ] Cockpit + recharts; positions_config → YAML sem assert de import; ROADMAP.md da raiz (fossilizado em fev) → substituir por este plano.
- [ ] Retenção de snapshots; `chains as any` no wagmi.ts; TTL do cache de pools 300s→60s.
- [ ] HL client fase 2 (PerpExecutor) — só se decidir migrar o hedge.

---

## 5. Riscos e mitigações

| Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|
| **Branches só neste disco** — origin tem só `main`; meses de trabalho sem backup remoto | Certa (hoje) | Crítico | `git push origin --all` AGORA (Sprint 0) |
| Secret no histórico do remoto (`Econofisica/.env` em `5e734ae`) | Já ocorreu | Médio (repo privado) | Rotacionar `TELEGRAM_BOT_TOKEN`; `filter-repo` antes de compartilhar |
| Ordem de hedge duplicada (retry sem idempotência) | Média (se sair de DRY_RUN) | Crítico | S2.3; até lá `DRY_RUN_MODE=true` é a única barreira — não desligar antes |
| Corrupção/lock SQLite por sync OneDrive | Média | Alto (histórico + estado de circuit breaker) | S1.8; backup `VACUUM INTO` (S6) |
| API sem auth em 0.0.0.0 + railway.toml pronto | Baixa (LAN) / Alta se deployado | Crítico | Bind localhost já; auth antes de qualquer deploy; Bybit read-only |
| Hedge state machine sem testes (whipsaw, cooldown furado, entry_price zerado pós-restart, race watchdog) | Média | Alto | S2.2; persistir entry_price no safety_store |
| Rate-limit de hedge furado por race no safety_store | Baixa | Médio-alto | Transação SQLite (S2.1) |
| Decisões de alocação sobre números inflados (look-ahead + PBO fake + thresholds divergentes) | Alta | Médio | Tratar APR/DSR atuais como upper bound; S6.3 antes de capital real |
| Tracker mente (selector, UNKNOWN no P&L, APYs fixos) | Certa (hoje) | Médio (decisão errada + alarm fatigue) | S1.5-7 |
| Processo morre à noite sem ninguém ver (.bat, sem log) | Alta | Médio | S6.1-2: serviço + log rotativo + stale-alert |
| Telegram 409 (PC + Railway) | Média (pós-deploy) | Baixo | Env flag single-instance |
| APIs externas mudam formato | Média | Baixo (degrada p/ UNKNOWN — design correto) | Golden fixtures + alerta se >N UNKNOWN por >6h |
| Funding flip negativo prolongado (sUSDe/HLP, ~$450 expostos) | Média | Alto no portfólio | Exatamente o que S3-S4 existem para pegar |
| PII financeiro commitado (principal_usd, estratégia) | — | Baixo (repo privado) | Consciente; purgar histórico se um dia for público |
| Escopo re-inflar para produto público | — | Alto (tempo) | Este documento como contrato: 3 pilares, zero multi-usuário, zero alpha direcional |

---

## Apêndice — números da revisão

- Arquivos Felipool por branch: main 72 · v2 207 · tracker 94 · morpho-pendle 87 (72+15).
- Backend v2: 30 módulos core (~8k linhas), 11 routers (~4.9k linhas), 25-26 arquivos de teste (~268 funções; 194 passing no Sprint 25, ~284 com v2-fixes).
- Tracker: ~1.9k linhas Python (core+testes) + 455 frontend, 70 testes (todos mock). Morpho-pendle: ~1.03k core + 677 frontend, 49 testes.
- HL stub: 214 linhas em `Econofisica/backend/core/execution/hyperliquid_client.py` (branch `feat/hyperliquid-client`; sem diff em settings.py).
- Frontend: 85 arquivos TS/TSX, 20 hooks, 10+2 páginas, Next 16 / React 19 / wagmi 2, TS strict (~7 `any`).
- Merge-base comum dos 4 branches: `d26c66c`. Interseção de arquivos entre branches: `backend/api/app.py` (3×) + `portfolio/page.tsx` (2×). Restante 100% aditivo.
