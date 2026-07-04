# Felipool — Ferramenta Pessoal de Portfolio DeFi

**Decisão (jul/2026)**: Felipool é ferramenta PESSOAL read-only, não produto.
O roadmap antigo do "YieldOracle" (mint Uniswap, wallet-connect, deploy público)
foi aposentado e o código legado removido em 2026-07-04.

## O que é hoje

- **Backend** (`backend/`, FastAPI, porta 8001): tracker das 9 posições
  (Pendle PT/YT/spot, Morpho, Hyperliquid HLP, Ondo USDY, Gamma LP, Revert),
  snapshots SQLite, alertas com push Telegram, calculadora IL/hedge da LP
  concentrada.
- **Frontend** (`yield-oracle/`, Next.js, porta 3100): dashboard `/portfolio` —
  summary, equity curve, cards por posição, painel Hedge & IL, alertas.

## Setup (uma vez)

```bash
# backend/.env  (ou variáveis de ambiente)
PERSONAL_PORTFOLIO_WALLET=0x...      # obrigatória
TELEGRAM_BOT_TOKEN=...               # @BotFather
TELEGRAM_CHAT_ID=...                 # seu chat
# PORTFOLIO_TRACKER_DB=...           # default: %LOCALAPPDATA%\Felipool\ (fora do OneDrive!)

# rodar
cd backend && .venv/Scripts/uvicorn api.app:app --port 8001   # scheduler embutido
cd yield-oracle && npm run dev                                 # dashboard :3100
```

**Sem uvicorn 24/7** (recomendado): agendar `backend/scripts/run_snapshot_once.py`
no Windows Task Scheduler (horário) + `--daily` às 08:00 — instruções no
docstring do script. Nesse caso rode o uvicorn com `PORTFOLIO_SCHEDULER=0`
quando quiser abrir o dashboard.

## Pendências que só o Felipe pode resolver

1. **Endereços placeholder** em `backend/core/portfolio_tracker/positions_config.py`:
   - Gamma cbBTC/USDC hypervisor (Base) — posição fica "sem leitura" até preencher.
   - Confirmar Morpho Gauntlet Prime e Revert Lend no explorer.
   (Pendle PT/YT resolvem via API — placeholder ok.)
2. **Criar o bot no @BotFather** e preencher TELEGRAM_* no `.env`.
3. **Ajustar `principal_usd`** quando aportar/sacar (é a base do P&L).

## Backlog curto (se/quando der vontade)

- APY Morpho via GraphQL oficial (hoje: DeFiLlama yields, fallback 5%).
- Funding rate Hyperliquid no card HLP (`predictedFundings`).
- Alerta de depeg sUSDe/USDY.
- Ler decimals do asset via `asset()` em vez de heurística USDC=6.

## Histórico

- `docs/RELATORIO_PORTFOLIO_TRACKER_20260525.md` — construção do tracker.
- `docs/REVIEW_FELIPOOL_20260704.md` — review que originou a reforma atual.
- `docs/REVIEW_FABLE5_HUB_DEFI_20260527.md` — review de topologia de branches/hub.
