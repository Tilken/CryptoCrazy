# YieldOracle - Project Status Report

**Last Updated:** 2026-02-12
**Phase:** 3 - Live Data + Portfolio
**Status:** Phase 1-3 COMPLETE

---

## What Is YieldOracle?

A non-custodial DeFi interface that helps users build optimized Uniswap V3 liquidity positions using predictive risk models (Monte Carlo simulations, Hurst exponent analysis). We guide the decision and route the transaction — never custody funds.

**Target Network:** Arbitrum One

---

## What's Done

### Phase 1 - Scaffold & UX (COMPLETE)
- [x] Next.js 16 + TypeScript + Tailwind CSS v4 + shadcn/ui
- [x] wagmi + viem + RainbowKit for Arbitrum One
- [x] Dark theme, Inter font, institutional aesthetic
- [x] Home page with Hero section and feature cards
- [x] Dashboard with wallet guard, configurator, oracle panel
- [x] Build passing with zero errors

### Phase 2 - Backend + Enhanced Oracle (COMPLETE)

#### FastAPI Backend (`Felipool/backend/`)
- [x] **Monte Carlo Engine** (`core/monte_carlo.py`)
  - Geometric Brownian Motion (GBM) with 10,000 price path simulations
  - Per-path realized volatility for fee income estimation
  - In-range fraction tracking (fees only earned while price is in range)
  - Impermanent Loss calculation from price divergence
  - Net P&L = adjusted fee income + IL
  - Returns: profit probability, annualized APY, 5th/50th/95th percentile returns

- [x] **Hurst Exponent** (`core/hurst.py`)
  - Rescaled Range (R/S) analysis
  - Log-log linear regression for H estimation
  - H < 0.5 = mean-reverting (low IL risk, tight ranges work)
  - H > 0.5 = trending (high IL risk, wider ranges needed)

- [x] **Uniswap V3 Math** (`core/uniswap_math.py`)
  - Price ↔ tick conversions with decimal adjustment
  - Token amount calculation using sqrt-price math
  - Concentrated liquidity position ratio from range position

- [x] **Oracle Endpoint** (`POST /api/oracle/compute`)
  - Input: pair_index, capital_usd, risk_appetite (0-100)
  - Range calculation: risk + volatility + hurst adjustments
  - Evaluates all 4 fee tiers (0.01%, 0.05%, 0.3%, 1%)
  - Selects optimal fee tier by highest expected APY
  - Returns 15+ fields of actionable data

- [x] **Price Data** (`utils/price_fetcher.py`)
  - Mock prices for 7 tokens (WETH, USDC, USDT, LINK, ARB, WBTC, wstETH)
  - Mock volatilities per pair
  - Synthetic historical price generation for Hurst input

#### Enhanced Oracle Panel (Frontend)
- [x] **Network badge** — Shows "Arbitrum One" with chain ID
- [x] **Price Range bar** — Visual: lower ← current → upper with green indicator
- [x] **Token allocation** — "0.1676 WETH ($469) + 530.71 USDC ($530)"
- [x] **Fee tier recommendation** — "1%" with alternatives shown
- [x] **Confidence interval** — CI: [0.9%, 4.7%] from Monte Carlo
- [x] **Simulation metadata** — "10,000 simulations"
- [x] **Error state** — Shows error message + "make sure backend is running"
- [x] **Smart price formatting** — Adapts decimals based on magnitude

#### Frontend → Backend Integration
- [x] `services/api.ts` — HTTP client with typed request/response
- [x] `usePoolData.ts` — Async hook calling real backend (replaced mock)
- [x] Error handling and loading states

---

## Example Oracle Output (WETH/USDC, $1000, Risk 50%)

```json
{
  "profit_probability": 97.8,
  "estimated_apy": 44.3,
  "impermanent_loss_risk": "High",
  "hurst_exponent": 0.763,
  "price_range": {
    "lower_price": 2119.78,
    "upper_price": 3480.22,
    "current_price": 2800.00,
    "range_percent": 48.6
  },
  "recommended_fee_tier": "1%",
  "token_amounts": {
    "0.1676 WETH": "$469.29",
    "530.71 USDC": "$530.71"
  },
  "network": "Arbitrum One",
  "simulation_runs": 10000,
  "confidence_interval": [0.9, 4.7]
}
```

---

### Phase 3 - Live Data + Portfolio + Custom Ranges (COMPLETE)

#### Live Price Integration (Bybit API)
- [x] **Real-time prices** via Bybit `/v5/market/tickers` (no API key needed)
- [x] **Historical OHLCV** via Bybit `/v5/market/kline` (daily candles)
- [x] **Real volatility** calculated from 30-day historical log returns
- [x] **Price cache** with 5-min TTL (current) and 15-min TTL (history) to avoid rate limits
- [x] **Fallback system** — uses cached/hardcoded prices if Bybit is unreachable
- [x] **Tokens supported**: WETH, WBTC, LINK, ARB, wstETH (via ETH*1.16 ratio)

#### Custom Range Support
- [x] **"Oracle Auto" vs "Custom Range" toggle** in Configurator
- [x] **Manual lower/upper price inputs** with validation
- [x] **Pre-fill from Oracle** — click to adopt Oracle's suggestion as starting point
- [x] **Backend accepts** `custom_lower_price` / `custom_upper_price` optional params
- [x] **Monte Carlo re-runs** with user-defined range for custom simulation

#### Live Market Dashboard
- [x] **MarketOverview component** showing real-time prices (refreshes every 60s)
- [x] **`GET /api/prices/live`** endpoint returning all token prices
- [x] **Source badge** showing "via Bybit"

#### Portfolio Page (`/portfolio`)
- [x] **Wallet-gated** portfolio view
- [x] **Summary stats** — Total Value, Avg PnL, In-Range count
- [x] **Position cards** with range bar, token amounts, PnL, in/out-of-range status
- [x] **Mock positions** using live prices (on-chain reading in Phase 4)
- [x] **Navigation active** — Portfolio link in Navbar now works

---

## Known Issues / Current Limitations

1. **Simplified Fee Model** — Fee income uses volatility proxy. Need actual pool volume/TVL data
2. **No Pool Addresses** — Fee tier recommendation doesn't check if pool exists on-chain
3. **"Build Pool Transaction" disabled** — No smart contract interaction yet (Phase 4)
4. **Portfolio positions are mock** — Using simulated positions with live prices. On-chain NFT reading needed
5. **wstETH ratio hardcoded** — Using fixed 1.16x ratio vs ETH, should fetch dynamically

---

## How to Run

### Backend (Terminal 1)
```bash
cd Felipool/backend
pip install -r requirements.txt
cd api
python app.py
# Runs on http://localhost:8001
```
Or double-click `Felipool/backend/run_api.bat`

### Frontend (Terminal 2)
```bash
cd Felipool/yield-oracle
npm run dev
# Runs on http://localhost:3000
```
Or double-click `Felipool/yield-oracle/start.bat`

---

## Project Structure

```
Felipool/
├── yield-oracle/              # Next.js Frontend
│   ├── src/
│   │   ├── app/               # Pages (Home, Dashboard, Portfolio)
│   │   ├── components/
│   │   │   ├── ui/            # shadcn/ui
│   │   │   ├── web3/          # ConnectButton, WalletGuard
│   │   │   ├── oracle/        # Configurator, OraclePanel, MarketOverview
│   │   │   └── layout/        # Navbar
│   │   ├── config/            # wagmi, providers
│   │   ├── hooks/             # usePoolData
│   │   ├── services/          # api.ts (backend client)
│   │   └── utils/             # constants, formatters
│   └── start.bat
│
└── backend/                   # FastAPI Backend
    ├── api/
    │   ├── app.py             # FastAPI app (port 8001)
    │   └── routes/
    │       ├── oracle.py      # POST /api/oracle/compute
    │       └── prices.py      # GET /api/prices/live
    ├── core/
    │   ├── models.py          # Pydantic schemas
    │   ├── monte_carlo.py     # GBM simulation engine
    │   ├── hurst.py           # R/S analysis
    │   └── uniswap_math.py    # Tick/price/token math
    ├── utils/
    │   └── price_fetcher.py   # Bybit API (live + historical)
    ├── requirements.txt
    └── run_api.bat
```

---

## Tech Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Frontend | Next.js (App Router) | 16.1.6 |
| Language (FE) | TypeScript | 5.x |
| Styling | Tailwind CSS | 4.x |
| UI Components | shadcn/ui | latest |
| Web3 | wagmi + viem | 2.19 + 2.45 |
| Wallet | RainbowKit | 2.2.10 |
| Backend | FastAPI (Python) | 0.128 |
| Math | NumPy + SciPy | 1.26 + 1.12 |
| Simulation | Monte Carlo (GBM) | Custom |
| Analysis | Hurst Exponent (R/S) | Custom |
| Prices | Bybit Public API | v5 |
| HTTP Client | aiohttp | 3.9+ |

---

## Next Steps (Phase 4: On-Chain Integration)

### Priority 1 — Transaction Builder
- [ ] Build Uniswap V3 `mint()` transaction via viem
- [ ] Token approval flow (ERC20 approve)
- [ ] Transaction preview with gas estimation
- [ ] Enable "Build Pool Transaction" button

### Priority 2 — On-Chain Portfolio
- [ ] Read user's Uniswap V3 NFT positions via Position Manager contract
- [ ] Replace mock positions with real on-chain data
- [ ] Display unclaimed fees

### Priority 3 — Uniswap Subgraph
- [ ] Query Uniswap V3 subgraph for pool data (TVL, volume, existing ticks)
- [ ] Verify pool exists for recommended fee tier
- [ ] Use actual volume data for fee income estimation

### Priority 4 — Advanced Features
- [ ] Rebalance suggestions based on oracle
- [ ] Position alerts (out-of-range notifications)
- [ ] Multi-position strategy builder
