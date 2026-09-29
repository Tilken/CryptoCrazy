# Análise de Migração Bybit → Hyperliquid

> Gerado em 2026-05-25 13:35 UTC
> Setup atual: 5 robôs (BTC×3 + ETH×2) em paper Bybit, $10k cada = $50k total.

## TL;DR

**NO-GO no curto prazo (≤30 dias).** Hyperliquid economiza 18-51% em fees, mas isso é
10.6 pp de fee drag mensal — ainda longe de tornar os
genomas atuais sustentáveis (turnover 378 trades/mês × leverage 5x → drag 10-21%/mês em qualquer exchange).
Problema é o **edge insuficiente para o turnover**, não a exchange.

## 1. Fees (pesquisa fresca)

### Hyperliquid (Tier 0, sem stake)
| | Taker | Maker |
|---|---:|---:|
| Base | 0.045% | 0.015% |
| + Referral (4% off) | 0.0432% | 0.0144% |
| + HYPE stake 40% | 0.027% | 0.009% |
| Tier máx ($5B+) | 0.024% | 0.000% |

- **Depósito**: gas Arbitrum ~$0.10. Sem fee.
- **Saque**: $1 USDC flat para Arbitrum (batch settled).
- **Min order**: $10 notional.
- **Funding**: 8h, paid hourly em 1/8. Historicamente positivo (~0.01-0.07%/8h).

### Bybit (default, sem VIP)
| | Taker | Maker |
|---|---:|---:|
| Perp linear | 0.055% | 0.020% |

- **Depósito**: free. **Saque USDC Arbitrum**: 0.30 USDC.

## 2. Fee drag REAL (notional 50% cap × 378 trades/mês)

| Schedule | Fee drag mensal | Δ vs Bybit |
|---|---:|---:|
| Bybit default | 20.79% | — |
| HL Tier 0 | 17.01% | -3.78 pp |
| HL + Ref 4% | 16.33% | -4.46 pp |
| HL + HYPE 40% stake | 10.21% | -10.58 pp |

🚨 **Problema estrutural**: WF recente mostra -0.4 a -1.2% por janela 7d (≈2-5%/mês).
Fee drag (10-21%) já consome o retorno bruto pré-fee em qualquer schedule.
**Migração não corrige isso** — é necessário cortar turnover ANTES.

## 3. Backtests recalculados (30d, 5m, 100% taker)

| Bot | Trades | Bybit | HL Tier0 | HL HYPE40 |
|---|---:|---:|---:|---:|
| 03377c0b (BTC) | 361 | -4.87% | -4.51% | -3.86% |
| 0436fafe (BTC) | 275 | -2.87% | -2.60% | -2.10% |
| eed744b2 (BTC) | 425 | -1.64% | -1.21% | -0.45% |
| fcc245db (ETH) | 446 | -0.32% | 0.12% | 0.93% |
| 78253679 (ETH) | 385 | -0.64% | -0.25% | 0.44% |

**Portfólio (5 bots × $10k, 100% taker, 30d):**
- Bybit: -2.07% (fees $1040.6)
- HL Tier0: -1.69% (fees $851.4)
- HL + Ref4: -1.62% (fees $817.34)
- HL + HYPE40: -1.01% (fees $510.84)

> ⚠️ Esses números usam premissa de notional $500/trade (igual ao backtest engine).
> Em paper trading real (notional ≈ 50% do cap), fees são proporcionais → drag ~16% mensal.

## 4. Capital mínimo viável

Custos fixos:
- **Bridge deposit**: $0.10 (one-time). Desprezível.
- **Saque**: $1/mês (recorrente, único saque/mês assumido).

Para que **saque** seja ≤ 5% do retorno mensal:
- Retorno -1.5%/mês (pessimista realista): cap mínimo ≈ **$1,333**.
- Retorno -5%/mês (pessimista): cap mínimo ≈ **$400**.
- Retorno +2%/mês (otimista): cap mínimo ≈ **$1,000**.

**Fees variáveis** dominam: independente do capital, drag mensal de fees é constante (~16-21%).

Capital sweet-spot (saque desprezível + diversificação 5 bots):
- **$10k+ por robô** ($50k total) — saque <0.02% do cap.

## 5. Esforço de engenharia

Estimativa **35h** (~1 semana focado) distribuídas:

| Componente | Horas |
|---|---:|
| `hyperliquid_client.py` (mapear 11 métodos) | 14h |
| Setup wallet + EIP-712 signing + encryption | 4.5h |
| Adaptações em `data/central.py` (OI fallback) | 3.5h |
| Testes unit + integration testnet | 6h |
| Factory pattern + config switch per robô | 5h |
| Ops docs + monitoring | 2h |

**Riscos do port:**
- `get_open_interest_historical` não tem equivalente direto — perda de feature ou workaround.
- SL/TP separados (3 chamadas vs 1 na Bybit) — latência maior.
- WebSocket schema diferente (ws fica em `wss://api.hyperliquid.xyz/ws`).
- EIP-712 signing requer secp256k1 + private key local (não chave API).

## 6. Pros e Contras (estritamente)

✅ **Pros Hyperliquid**
- Fees 18-51% menores.
- Self-custody (sem risco de freeze de exchange).
- Saques imediatos flat $1.
- SDK Python oficial maintido.
- Sem KYC.

❌ **Contras Hyperliquid**
- Liquidez 5-10x menor que Bybit ($3-5B vs $30B+ daily).
- Self-custody = responsabilidade total pela chave privada.
- 3 ordens (entry + SL + TP) por trade vs 1 na Bybit.
- OI histórico via API limitado.
- Funding mais volátil historicamente.
- Risco de bug em bridge/contract Arbitrum.

## 7. Veredito

**NO-GO no curto prazo.**

**Caminho recomendado (em ordem):**

1. **Imediato**: continuar paper Bybit por 30d, capturando dados reais de fee/turnover/edge.
2. **Próximas 2 semanas**: implementar filtros mais restritivos para baixar trades/mês de 378 para ~50-80 target.
3. **Re-analisar**: se NEW_turnover × HL_fee ainda > retorno → problema é o edge, NÃO migra.
4. **Se passou**: spike 1 semana para implementar `hyperliquid_client.py` + testar testnet.
5. **Migração piloto**: 1 robô (escolha: ETH_06378c01_top1 — melhor WF recente) com $500 real para validar end-to-end 7d.
6. **Roll-out**: se piloto OK, migrar restantes em ondas de 1-2.

**Quando migrar faz sentido:**
- Cap ≥ $5k/robô (≥$25k total)
- Turnover ≤ 50 trades/mês/bot
- Operador competente em self-custody (backup de seed, hot-wallet ops)
- Bot validado em paper Hyperliquid testnet 7d

---

## Sources
- [Hyperliquid Fees — Official Docs](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees)
- [Hyperliquid Bridge — Official Docs](https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/bridge)
- [Hyperliquid Tick & Lot Size](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size)
- [Hyperliquid Funding](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding)
- [Hyperliquid Python SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk)
- [Hyperliquid 2026 Fee Guide (KKinvesting)](https://kkinvesting.io/en/posts/hyperliquid-fee-tutorial-app/)
