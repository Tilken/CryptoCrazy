# YieldOracle - Project Status Report

**Last Updated:** 2026-02-15
**Phase:** 8 - Quick Wins & Robustness (COMPLETE)
**Status:** Phases 1-8 COMPLETE | Phase 9 Next

See [ROADMAP.md](../ROADMAP.md) for phased plan.

---

## What Is YieldOracle?

A non-custodial DeFi interface that helps users build optimized Uniswap V3 liquidity positions using predictive risk models (Monte Carlo simulations, Hurst exponent analysis). We guide the decision and route the transaction — never custody funds.

**Target Network:** Arbitrum One

---

## Completed Phases

### Phase 1 - Scaffold & UX ✅
- Next.js 16 + TypeScript + Tailwind CSS v4 + shadcn/ui
- wagmi v2 + viem v2 + RainbowKit for Arbitrum One
- Dark theme, Inter font, institutional aesthetic
- Home page with Hero section and feature cards
- Dashboard with wallet guard

### Phase 2 - Backend + Enhanced Oracle ✅
- **Monte Carlo Engine** — 10,000 GBM price path simulations with per-path realized volatility, in-range fraction tracking, and IL calculation
- **Hurst Exponent** — Rescaled Range (R/S) analysis for trend/mean-reversion detection
- **Uniswap V3 Math** — Price ↔ tick conversions, concentrated liquidity token amount calculations
- **Oracle Endpoint** (`POST /api/oracle/compute`) — evaluates all 4 fee tiers, returns 15+ fields of actionable data
- Frontend Oracle Panel with range bar, token allocation, fee recommendation, confidence intervals

### Phase 3 - Live Data + Portfolio + Custom Ranges ✅
- **Live prices** via Bybit API (no API key needed) with 5-min cache
- **Real volatility** from 30-day historical log returns
- **Custom Range** — "Oracle Auto" vs "Custom Range" toggle with manual lower/upper inputs
- **Market Overview** component with real-time token prices
- **Portfolio page** (initially with mock positions)

### Phase 4 - On-Chain Integration ✅
- **ERC20 Approval Dance** — 3-step flow: Approve Token A → Approve Token B → Mint Position
- **TransactionButton** component with step indicator, spinners, toast notifications via sonner
- **Real transaction signing** through Rabby/MetaMask wallet on Arbitrum mainnet

### Phase 5 - Pool Validation ✅
- **On-chain pool verification** via Factory.getPool → Pool.slot0 → Pool.liquidity
- Pool existence check blocks minting if pool doesn't exist
- Displays: pool address (Arbiscan link), liquidity, pool price, current tick
- Green/yellow status indicators (verified vs not found)

### Phase 6 - On-Chain Portfolio + Multi-Pool + Position Management + UX ✅
- **On-chain portfolio** — reads real positions via NonfungiblePositionManager (balanceOf → tokenOfOwnerByIndex → positions → getPool → slot0)
- **Multi-pool comparison** — queries all 4 fee tiers with liquidity bars, "RECOMMENDED" badge, Arbiscan links
- **Subgraph integration** — backend routes for TVL, volume, fee APR from Uniswap V3 Arbitrum subgraph
- **Position management** — Collect Fees and Close Position actions with toast feedback
- **Skeleton loading** states in OraclePanel
- **Responsive mobile** layout (dashboard + portfolio)
- **Error boundaries** with retry buttons on Dashboard and Portfolio

### Phase 7 - Smart Fee Tier + Asymmetric Ranges + Fee Override ✅
- **Liquidity-weighted fee ranking** — queries subgraph TVL for each tier, scores by `APY × (0.3 + 0.7 × normalized_liquidity)`. No more recommending 1% tier when 0.3% has 12x more liquidity
- **Asymmetric price ranges** — uses Hurst exponent + recent price trend to skew ranges:
  - H < 0.45 (mean-reverting): symmetric 50/50
  - H > 0.55 + trending UP: -35% / +65% (tighter below, wider above)
  - H > 0.55 + trending DOWN: -65% / +35% (wider below, tighter above)
  - Random walk: slight 40/60 or 60/40 skew
- **Fee tier manual override** — "Oracle Auto" (liquidity-weighted) vs "Choose Tier" with 4 clickable options (0.01%, 0.05%, 0.3%, 1%)

---

## Architecture

```
Felipool/
├── yield-oracle/                  # Next.js 16 Frontend
│   ├── src/
│   │   ├── app/                   # 3 Pages: Home, Dashboard, Portfolio
│   │   ├── components/            # 17 components
│   │   │   ├── ui/                # 8 shadcn/ui components
│   │   │   ├── oracle/            # Configurator, OraclePanel, MarketOverview, PoolComparison
│   │   │   ├── web3/              # TransactionButton, WalletGuard, ConnectButton
│   │   │   ├── layout/            # Navbar
│   │   │   └── ErrorBoundary.tsx
│   │   ├── hooks/                 # 7 hooks (usePoolData, usePoolInfo, useMultiPool,
│   │   │                          #   usePositions, useMintPosition, useManagePosition,
│   │   │                          #   useCollectFees/useRemoveLiquidity)
│   │   ├── services/api.ts        # Typed HTTP client
│   │   ├── lib/abis.ts            # Factory, Pool, PositionManager, ERC20 ABIs
│   │   └── utils/constants.ts     # 7 tokens, 6 pairs, Uniswap addresses
│   └── package.json
│
└── backend/                       # FastAPI Backend (Python)
    ├── api/
    │   ├── app.py                 # Server (port 8001) + 3 routers
    │   └── routes/
    │       ├── oracle.py          # POST /api/oracle/compute
    │       ├── prices.py          # GET /api/prices/live
    │       └── pools.py           # GET /api/pools/info, /api/pools/day-data + get_pool_tvl()
    ├── core/
    │   ├── monte_carlo.py         # GBM engine
    │   ├── hurst.py               # R/S analysis
    │   ├── uniswap_math.py        # Tick/price math
    │   └── models.py              # Pydantic schemas
    ├── utils/price_fetcher.py     # Bybit API + caching
    └── requirements.txt
```

### Data Flow
```
User → Configurator → usePoolData → POST /api/oracle/compute → Monte Carlo + Hurst + Subgraph TVL
                                                               ↓
User ← OraclePanel ← OracleResult (profit %, APY, range, fee tier, token amounts)
                                                               ↓
User → TransactionButton → ERC20 approve × 2 → NonfungiblePositionManager.mint()
                                                               ↓
User → Portfolio → usePositions → NonfungiblePositionManager (on-chain reads)
                → useCollectFees → collect()
                → useRemoveLiquidity → decreaseLiquidity()
```

---

## API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/health` | GET | Health check |
| `/api/oracle/compute` | POST | Monte Carlo + Hurst + fee tier ranking |
| `/api/prices/live` | GET | Real-time token prices (Bybit) |
| `/api/pools/info` | GET | Pool TVL, volume, fee APR (Subgraph) |
| `/api/pools/day-data` | GET | Daily pool metrics (Subgraph) |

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
| Pool Data | Uniswap V3 Subgraph | The Graph |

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

### Frontend (Terminal 2)
```bash
cd Felipool/yield-oracle
npm install
npm run dev
# Runs on http://localhost:3000
```

---

## Critical Improvements Needed

### 1. Fee Model Accuracy (HIGH)
**Problem:** Fee income estimation uses a simplified volatility proxy (`daily_turnover = 0.08 + realized_vol * 2`). This doesn't account for actual pool volume or LP concentration.
**Impact:** APY estimates could be 2-5x off from reality.
**Solution:** Integrate actual 24h volume from subgraph `poolDayDatas` into fee income calculation. We already have the `/api/pools/day-data` endpoint — just need to pipe it into the Monte Carlo engine.

### 2. Slippage & Price Impact (HIGH)
**Problem:** Token amounts are calculated at the exact current price. No slippage tolerance, no price impact estimation for large positions.
**Impact:** Real transactions could fail or execute at worse prices.
**Solution:** Add slippage parameter to TransactionButton (0.5% default), calculate minimum output amounts for `amount0Min`/`amount1Min` in mint params.

### 3. wstETH Ratio Hardcoded (MEDIUM)
**Problem:** wstETH price is calculated as `ETH × 1.16` hardcoded ratio.
**Impact:** Incorrect pricing for wstETH/WETH pair as the ratio changes over time.
**Solution:** Fetch real wstETH/ETH ratio from Lido or on-chain `stETH.getPooledEthByShares()`.

### 4. No Tests (MEDIUM)
**Problem:** Zero test coverage across frontend and backend.
**Impact:** Regressions can't be caught automatically; risky for financial calculations.
**Solution:** Priority tests — (1) Monte Carlo edge cases, (2) Uniswap math tick/price conversions, (3) fee tier ranking logic, (4) API integration tests.

### 5. Subgraph Rate Limits (MEDIUM)
**Problem:** Every Oracle compute makes 4 parallel subgraph queries (one per fee tier). No API key configured for The Graph.
**Impact:** Will get rate-limited under heavy usage. Primary subgraph URL may require an API key.
**Solution:** Add The Graph API key, implement caching for TVL data (5-min TTL like prices).

### 6. No Gas Estimation (LOW)
**Problem:** TransactionButton doesn't show expected gas cost before signing.
**Impact:** Users don't know the cost before confirming in wallet.
**Solution:** Use `estimateGas` from viem before initiating approval/mint steps.

---

## Next Steps

### Phase 8 — Quick Wins & Robustness (DONE)
- [x] Slippage configurable in Configurator UI (0.5% default)
- [x] Gas estimation in TransactionButton before signing
- [x] TVL cache (5-min TTL) in backend to reduce subgraph load
- [ ] The Graph API key for rate limit avoidance (optional)

### Phase 9 — Accurate Fee Model + Backtesting
- [ ] Pipe real 24h pool volume into Monte Carlo fee income model
- [ ] Replace volatility-proxy turnover with actual `feesUSD / tvlUSD` from subgraph
- [ ] Add historical backtesting: "if you deployed this range X days ago, your P&L would be..."
- [ ] Show historical fee yield chart per pool

### Phase 9 — Rebalance Engine
- [ ] Detect when positions are out of range
- [ ] Calculate optimal new range based on current market regime
- [ ] Estimate cost of rebalance (gas + IL from removing/re-adding)
- [ ] One-click rebalance: close old position → open new one

### Phase 10 — Alerts & Monitoring
- [ ] Email/Telegram alerts when position goes out of range
- [ ] Daily P&L summary notifications
- [ ] Price movement alerts relative to position range

### Phase 11 — Multi-Position Strategy
- [ ] Allocate capital across multiple ranges (barbell, ladder strategies)
- [ ] Portfolio-level risk metrics (total IL exposure, diversification score)
- [ ] Automated rebalancing rules

### Phase 12 — Production Readiness
- [ ] Testnet mode (Arbitrum Sepolia) for safe testing
- [ ] Comprehensive test suite (backend + frontend)
- [ ] Error tracking (Sentry)
- [ ] Analytics dashboard for usage metrics
- [ ] Deploy to Vercel (frontend) + Railway/Fly.io (backend)
