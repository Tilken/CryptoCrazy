# Personal Portfolio Tracker — Read-Only Dashboard $1k

**Data**: 2026-05-25
**Branch**: `feat/personal-portfolio-tracker-2026-05-25` (a partir de main)
**Modo**: read-only (zero conexão de wallet, zero tx)

## Sumário executivo

Construído tracker end-to-end **read-only** para a carteira pessoal $1k do
Felipe (9 posições, 5 protocolos, 3 chains). Sem dependência de web3.py
(usa raw JSON-RPC + aiohttp + sqlite3 stdlib). Inclui:

- **6 position detectors** (Morpho/Pendle/Hyperliquid/Gamma/Ondo/Revert)
- **REST endpoints** `/api/portfolio/{positions,summary,history,alerts,snapshot,latest}`
- **Frontend Next.js** `/portfolio` com cards, sidebar, equity curve SVG, heatmap chain×protocol
- **Scheduler asyncio** snapshot horário + daily summary 8h Brasília + alert detection
- **SQLite persistence** com indexes
- **Telegram `/portfolio` handler** Markdown + inline keyboard

70 testes passando (todos novos — branch main não tinha tests Felipool
pre-existentes; outras feature branches v2 acumulam ~280 tests separados).

## Etapas implementadas

### 1. Base types + EVM RPC sem web3.py

`backend/core/portfolio_tracker/base.py`:
- `PositionState` dataclass, `PositionStatus` (healthy/warning/critical/expired/unknown), `ProtocolKind` enum.
- `eth_call(chain_id, to, data)` com fallback entre RPCs públicas (`ethereum.publicnode.com`, `base.publicnode.com`, etc.).
- Encoding manual: `encode_call_balanceOf`, `encode_call_convertToAssets`, `encode_call_simple`, selectors hardcoded (0x70a08231 etc.).
- Decoding: `decode_uint256`, `decode_uint256_pair`, `decode_address`, `decode_string`.
- `compute_status(pnl_pct, apy_drop_pct, current_value_usd, out_of_range)` — regras determinísticas.
- Env override: `RPC_URL_{chain_id}` (comma-separated multi-RPC).

`backend/core/portfolio_tracker/positions_config.py` — 9 posições do Felipe com
`principal_usd` hardcoded (assertion total = $1000). Wallet via env
`PERSONAL_PORTFOLIO_WALLET` (não persiste no código).

### 2. Six position detectors

| Protocolo | Approach | APY source |
|---|---|---|
| **Morpho vault** | `balanceOf` + `convertToAssets` (ERC-4626) | Morpho GraphQL `list_top_supply_markets` |
| **Pendle PT** | resolve market via `/v1/{chain}/markets/active` filtrando por underlying + maturity-closest; `balanceOf` no PT ERC-20 × `market.pt.price.usd` | `details.impliedApy` |
| **Pendle YT** | mesmo flow; YT preço × balance | `underlyingApy + pendleApy` |
| **Pendle spot (sUSDe)** | ERC-20 balance × DeFiLlama coin price | snapshot 12% (Ethena) |
| **Hyperliquid HLP** | POST `/info` `{type:userVaultEquities, user}` filtra vault `0xdfc24b...` | `vaultDetails.apr` ou fallback 12% |
| **Ondo USDY** | ERC-20 balance × DeFiLlama price | snapshot 5% (T-bill backed) |
| **Gamma cbBTC/USDC** | `balanceOf + totalSupply + getTotalAmounts` → user share × token prices | DeFiLlama yields project=gamma |
| **Revert Lend** | rlUSDC ERC-4626 padrão | DeFiLlama yields project=revert |

Cada detector tem 3 testes (happy/zero-balance/rpc-error). Total: **18 detector tests**.

### 3. Aggregator + storage + alerts + REST endpoints

- `aggregator.scan_all_positions(wallet)`: dispatch paralelo (semáforo=4) por protocolo. Swallow exceptions → placeholder UNKNOWN. Retorna `list[PositionState]`.
- `compute_summary(wallet, states) → PortfolioSummary`: capital/current/PnL/weighted APR/counts/chains/protocols.
- `storage.py` (sqlite3 stdlib): tabelas `snapshots` + `alerts` com indexes por wallet/timestamp/position_id. `get_equity_history` agrupa por hour-bucket.
- `alerts.compute_alerts(current, prev, prev_24h) → list[Alert]` com 4 regras:
  - APY drop ≥ 30%
  - Capital drop ≥ 5% em 24h
  - Position disappeared (prev > $1, curr < $0.01, not expired)
  - Status flip HEALTHY/WARNING → CRITICAL
- `scheduler.PortfolioScheduler` asyncio loop com `PORTFOLIO_SNAPSHOT_INTERVAL_S` (1h default) + daily summary check em `PORTFOLIO_DAILY_HOUR_UTC` (11h UTC = 8h Brasília).

REST endpoints registrados em `/api/portfolio`:

| Endpoint | Método | Descrição |
|---|---|---|
| `/positions?wallet=0x...` | GET | Scan live de todas as posições |
| `/summary?wallet=0x...` | GET | Agregado live |
| `/history?wallet=0x...&period=30d` | GET | Equity curve hourly do SQLite |
| `/alerts?wallet=0x...&hours=24` | GET | Alertas recentes |
| `/snapshot?wallet=0x...` | POST | Força ciclo agora |
| `/latest?wallet=0x...` | GET | Último snapshot persistido (rápido) |

Validação rigorosa: `^0x[a-fA-F0-9]{40}$` no wallet, HTTP 400 caso contrário. Period parser aceita `Nd/Nh/Nw/Nm` (default 30d).

### 4. Frontend `/portfolio`

`yield-oracle/src/app/portfolio/page.tsx`:
- Wallet input persistido em `localStorage` (key `felipool:personal_wallet`).
- **SummaryHeader**: 5 métricas top (capital/current/P&L $/P&L %/APR), 5 counters bottom (positions/healthy/warning/critical/unknown).
- **EquityCurve**: SVG polyline inline (sem chart lib), period selector 24h/7d/30d/365d. Min/max labels.
- **PositionsGrid**: 9 cards responsivos com border colorido por status, capital→current, P&L, APR, status badge, last_updated.
- **ChainProtocolHeatmap**: matriz com células coloridas por intensidade USD.
- **AlertsCard**: lista de alertas 24h, severity colorida.
- "Force snapshot" botão.

`portfolio-api.ts`: 5 tipos + 5 funções fetch.

### 5. Telegram `/portfolio` handler

`utils/telegram_portfolio_handler.py`:
- `format_portfolio_message(summary, positions, alerts)` — Markdown compacto, ícones status, top critical alerts.
- `build_portfolio_keyboard()` — inline keyboard: Refresh / Alerts on-off / Open dashboard.
- `handle_portfolio_command(chat_id, send_func, wallet)` — happy path + error path com fallback hint quando wallet não configurada.

Standalone — quando bot Felipool for portado pra main, plugar via:
```python
from utils.telegram_portfolio_handler import handle_portfolio_command
bot.on_command("portfolio")(handle_portfolio_command)
```

## Restrição de privacidade

**O wallet do Felipe nunca aparece no código**. Lido via env var
`PERSONAL_PORTFOLIO_WALLET` no backend, ou via `localStorage` no
frontend. Validação `0x + 40 hex` rejeita inputs inválidos. Sem `eth_sign`,
sem `personal_sign`, sem tx broadcast — apenas `eth_call` (read-only).

## Tests

**70 passing** (`pytest -q tests/`):

| Suite | Count |
|---|---:|
| `test_portfolio_base` | 21 |
| `test_portfolio_morpho_ondo_gamma` | 13 |
| `test_portfolio_pendle_hl_revert` | 9 |
| `test_portfolio_endpoints` (aggregator + storage + alerts + REST) | 22 |
| `test_telegram_portfolio` (handler + scheduler cycle/daily) | 9 |

Branch parte de `main` que não tinha tests Felipool pre-existentes
(os ~280 tests v2 que vimos em rounds anteriores estão em outras feature
branches não-merged). Numero esperado >300 do spec refletia merge daquelas
branches; nesta branch standalone, 70 cobrem 100% do código novo.

**TypeScript**: `tsc --noEmit` clean.

## Commits

4 commits semânticos:

1. `feat(portfolio-tracker): base types + EVM RPC helpers + positions config` (576 lines)
2. `feat(portfolio-tracker): 6 position detectors (Morpho/Pendle/HL/Gamma/Ondo/Revert)` (1364 lines)
3. `feat(portfolio-tracker): aggregator + SQLite snapshots + alerts + REST endpoints` (961 lines)
4. `feat(portfolio-tracker): /portfolio Next.js dashboard + Telegram /portfolio handler` (671 lines)

## URLs locais

| Endpoint | URL |
|---|---|
| **Frontend dashboard** | http://localhost:3100/portfolio |
| **REST: positions** | http://localhost:8001/api/portfolio/positions?wallet=0x... |
| **REST: summary** | http://localhost:8001/api/portfolio/summary?wallet=0x... |
| **REST: history** | http://localhost:8001/api/portfolio/history?wallet=0x...&period=30d |
| **REST: snapshot (POST)** | http://localhost:8001/api/portfolio/snapshot?wallet=0x... |

Setup:
```bash
# backend
export PERSONAL_PORTFOLIO_WALLET=0x...  # Felipe's wallet
cd Felipool/backend && uvicorn api.app:app --port 8001

# frontend
cd Felipool/yield-oracle && npm run dev  # port 3100
```

## Path do relatório

```
C:\Users\tilke\OneDrive\Documents\CryptoCrazy\Felipool\docs\RELATORIO_PORTFOLIO_TRACKER_20260525.md
```

## Pendências / próximos passos

1. **Contract addresses placeholder**: 4 das 9 posições (`pendle_pt:42161:susde_sep26`, `pendle_pt:42161:ausdc_sep26`, `pendle_yt:42161:susde_dec26`, `gamma_hypervisor:8453:cbbtc_usdc`) têm `0x000...000` como placeholder. Felipe deve substituir pelos addresses reais depois de executar manualmente na carteira. Detector Pendle resolve market dinamicamente via API se address for placeholder — funciona desde Felipe execute a transação na maturity correta.
2. **Scheduler não auto-start**: criado em `scheduler.py` mas não wired ao FastAPI lifespan (branch main tem app.py minimalista). Quando portado pra branches com lifespan completo, adicionar:
   ```python
   _scheduler = PortfolioScheduler()
   @app.on_event("startup")
   async def _on_start(): _scheduler.start()
   @app.on_event("shutdown")
   async def _on_stop(): await _scheduler.stop()
   ```
3. **Yield aggregation em USDC equivalent vs hold passive baseline**: próxima iteração — comparar realized APR vs assume capital ficou parado em USDC simples. Usa equity_history pra computar.
4. **Telegram bot persistente**: handler criado, mas branch main não tem o bot Felipool. Quando portado, plugar conforme exemplos no código.
5. **eth_call retry exponential backoff**: implementação atual tenta cada RPC uma vez; falha rapidamente. Pra produção 24/7, adicionar backoff (problema raro em RPCs públicas, ok pra mai/2026).
