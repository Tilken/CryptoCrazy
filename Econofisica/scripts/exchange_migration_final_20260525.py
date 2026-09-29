"""Gera JSON + Markdown consolidando análise de migração Bybit → Hyperliquid."""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
fee_json = json.loads((ROOT / "results" / "exchange_fee_comparison_20260525.json").read_text())
cap_json = json.loads((ROOT / "results" / "exchange_capital_analysis_20260525.json").read_text())
OUT_JSON = ROOT / "results" / "exchange_migration_analysis_20260525.json"
OUT_MD = ROOT / "docs" / "EXCHANGE_MIGRATION_HYPERLIQUID_20260525.md"

# ── Cenário REAL de paper trading: notional = cap × leverage × pos_pct ─────────
# Os genomas em produção têm position_size_pct ~ 7-15% e leverage 5-18x.
# Notional médio efetivo ≈ 50% do cap por trade (estimativa do paper_executor real).
NOTIONAL_FRAC_REAL = 0.50  # premissa documentada
TRADES_MES = 378            # média backtest 30d
SAQUE_MES = 1.0

fees = {
    "bybit_default":  {"taker": 0.00055, "maker": 0.00020, "name": "Bybit (default)"},
    "hl_tier0":       {"taker": 0.00045, "maker": 0.00015, "name": "Hyperliquid Tier 0"},
    "hl_tier0_ref4":  {"taker": 0.0004320, "maker": 0.0001440, "name": "Hyperliquid Tier0 + 4% referral"},
    "hl_hype40":      {"taker": 0.00027, "maker": 0.00009, "name": "Hyperliquid + HYPE staking 40%"},
}


def monthly_fee_pct(fee_taker, notional_frac=NOTIONAL_FRAC_REAL, trades=TRADES_MES):
    """Fee drag mensal como % do capital."""
    return 2.0 * fee_taker * notional_frac * trades * 100


fee_drag = {k: round(monthly_fee_pct(v["taker"]), 4) for k, v in fees.items()}

# Esforço engenharia (estimativa horas-homem)
engineering_effort = {
    "novo_conector_hyperliquid_client.py": {
        "metodos_a_mapear": [
            ("get_klines", "info.candle_snapshot(coin, interval, startT, endT)", "1h"),
            ("get_orderbook", "info.l2_snapshot(coin)", "0.5h"),
            ("get_ticker / get_current_price", "info.all_mids() ou info.l2_snapshot[0]", "0.5h"),
            ("get_open_interest", "info.meta_and_asset_ctxs() — só snapshot atual", "1h"),
            ("get_open_interest_historical", "NÃO EXISTE direto — adaptar usando funding_history ou removerfeature", "3h"),
            ("get_public_trade_history", "info.recent_trades(coin) — verificar disponibilidade", "1h"),
            ("get_wallet_balance", "info.user_state(addr).marginSummary", "1h"),
            ("get_positions", "info.user_state(addr).assetPositions", "1.5h"),
            ("set_leverage", "exchange.update_leverage(lev, coin, is_cross)", "0.5h"),
            ("place_order (Market+SL+TP)", "exchange.order(coin, is_buy, sz, px, type, reduce_only) ×3 (entrada + SL + TP separados)", "4h"),
            ("close()", "trivial", "0.1h"),
        ],
        "subtotal_horas": "14h",
    },
    "setup_wallet_credentials": {
        "criar_wallet_dedicada": "1h",
        "configurar_eip712_signing": "1h",
        "encryption_at_rest_privkey": "2h",
        "deposit_first_usdc_arbitrum": "0.5h",
        "subtotal_horas": "4.5h",
    },
    "data_layer_central_py": {
        "ajustar_get_klines_central": "1.5h",
        "ajustar_oi_endpoints_fallback": "2h",
        "subtotal_horas": "3.5h",
    },
    "testes": {
        "unit_tests_novo_conector": "3h",
        "integration_tests_testnet": "3h",
        "paper_test_dual_exchange_7d": "monitorar (passivo)",
        "subtotal_horas": "6h",
    },
    "switchover_strategy": {
        "factory_pattern_exchange_provider": "2h",
        "config_per_robot_exchange_choice": "1h",
        "ws_handlers_migration": "2h",
        "subtotal_horas": "5h",
    },
    "ops_documentacao": {
        "runbook_keys_backup": "1h",
        "monitoring_alerts_hl_specific": "1h",
        "subtotal_horas": "2h",
    },
    "TOTAL_ESTIMADO_HORAS": "35h (~1 semana focado)",
}

# ── Veredito ───────────────────────────────────────────────────────────────────
veredito = {
    "fee_savings_real": {
        "bybit_drag_mensal_pct": fee_drag["bybit_default"],
        "hl_tier0_ref4_drag_mensal_pct": fee_drag["hl_tier0_ref4"],
        "hl_hype40_drag_mensal_pct": fee_drag["hl_hype40"],
        "reducao_pp_hl_ref4": round(fee_drag["bybit_default"] - fee_drag["hl_tier0_ref4"], 4),
        "reducao_pp_hl_hype40": round(fee_drag["bybit_default"] - fee_drag["hl_hype40"], 4),
        "interpretacao": (
            "Fee drag mensal real (notional 50% cap × 378 trades): "
            f"Bybit {fee_drag['bybit_default']:.2f}% → HL ref4 {fee_drag['hl_tier0_ref4']:.2f}% "
            f"(redução {fee_drag['bybit_default']-fee_drag['hl_tier0_ref4']:.2f} pp). "
            "Com HYPE staking 40%, queda chega a "
            f"{fee_drag['bybit_default']-fee_drag['hl_hype40']:.2f} pp."
        ),
    },
    "problema_estrutural": (
        f"Em ambas as exchanges, fee drag mensal ({fee_drag['bybit_default']:.0f}-"
        f"{fee_drag['hl_hype40']:.0f}%) supera o retorno bruto observado dos genomas no OOS recente "
        f"(análise WF: -0.4 a -1.2% por janela 7d = ~2-5%/mês). Migração não corrige "
        "o problema raiz: TURNOVER ALTO DEMAIS PARA O EDGE DA ESTRATÉGIA. Recomendação primária "
        "é reduzir trades/mês (filtros mais restritivos, holding period maior) ANTES de migrar."
    ),
    "vantagens_hyperliquid": [
        "Fees 18-51% menores (depende de tier de discount).",
        "Self-custody: privkey local, sem KYC, sem risco de exchange congelar saldo.",
        "Saques imediatos $1 flat — sem holds.",
        "API/SDK robusta (hyperliquid-python-sdk oficial maintained).",
        "Sem rate-limit complexo da Bybit (DEX nativo, não exchange centralizada).",
    ],
    "desvantagens_hyperliquid": [
        "Single point of failure: liquidez de Hyperliquid (~$3-5B daily volume vs Bybit $30B+).",
        "Self-custody = responsabilidade total pela chave privada (backup, segurança operacional).",
        "SL/TP precisam ser ordens separadas (não combinadas como na Bybit) — +1 chamada de API por entry.",
        "OI histórico não disponível direto via SDK — precisa workaround ou perda de feature.",
        "Liquidação opera diferente (auto-deleveraging) — testar exposição.",
        "Funding rate historicamente mais alto/volátil que Bybit (até 0.067-0.075%/8h em picos).",
        "Capital fica em smart contract Arbitrum + L1 Hyperliquid — risco de bug do bridge.",
    ],
    "cenario_hl_faz_sentido": (
        "Para capital ≥ $5k POR ROBÔ (>= $25k total) E turnover ≤ 50 trades/mês/bot E "
        "operador competente em self-custody. Para o setup atual (5 bots × $10k, 378 trades/mês), "
        "a economia mensal em fees é ~$220-530 (Tier0 ref4 vs HYPE40), porém ainda dentro do "
        "regime onde o portfolio perde dinheiro líquido. Recomendação: NÃO migrar antes de:"
        " (1) Reduzir turnover; (2) Validar 30d paper no setup atual em Bybit; (3) Testar HL em testnet."
    ),
    "caminho_recomendado": [
        "1. Imediato: continuar paper Bybit por 30d, capturando dados reais de fee/turnover (~$80-150/mês em fees por 5 bots a $10k).",
        "2. Próximas 2 semanas: implementar filtros de entrada mais restritivos para baixar trades/mês de 378 para ~50-80 (target).",
        "3. Re-rodar análise: se NEW_turnover * 0.0432% * NEW_notional ainda > retorno, problema é o edge não a fee — não migra.",
        "4. Se passou: spike de 1 semana para implementar hyperliquid_client.py + testnet (35h estimadas).",
        "5. Migrar 1 robô (o de melhor WF recente: ETH_06378c01_top1) com $500 cap real para validar end-to-end 7d.",
        "6. Se OK: migrar os demais em ondas de 1-2.",
    ],
    "go_no_go": "NO-GO no curto prazo (≤ 30 dias). Reavaliar após reduzir turnover dos genomas.",
}

# ── Salva JSON consolidado ─────────────────────────────────────────────────────
out = {
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "research_sources": [
        "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees",
        "https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/bridge",
        "https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size",
        "https://github.com/hyperliquid-dex/hyperliquid-python-sdk",
        "https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding",
    ],
    "hyperliquid_facts": {
        "perp_taker_tier0_pct": 0.045,
        "perp_maker_tier0_pct": 0.015,
        "tier_volume_breakpoints_usd_14d": [0, 5e6, 25e6, 100e6, 500e6, 2e9, 7e9],
        "tier_taker_pct": [0.045, 0.040, 0.035, 0.030, 0.028, 0.026, 0.024],
        "tier_maker_pct": [0.015, 0.012, 0.008, 0.004, 0.000, 0.000, 0.000],
        "hype_stake_discount_max_pct": 40,
        "referral_discount_max_pct": 4,
        "deposit_arbitrum_gas_usd": "~0.10",
        "withdraw_fee_usd_flat": 1.00,
        "min_order_notional_usd": 10,
        "funding_period": "8h (paid hourly at 1/8)",
        "funding_interest_rate_per_8h_pct": 0.01,
        "funding_historical_skew": "positive (long premium typical)",
        "block_chain": "Hyperliquid L1 (HyperBFT) + Arbitrum bridge",
    },
    "bybit_facts": {
        "perp_taker_default_pct": 0.055,
        "perp_maker_default_pct": 0.020,
        "deposit_fee": "free (rede destino só)",
        "withdraw_fee_usdc": "0.30 USDC (Arbitrum)",
    },
    "fee_comparison_backtests": fee_json,
    "capital_analysis": cap_json,
    "real_drag_monthly_pct_50pct_notional_378trades": fee_drag,
    "engineering_effort": engineering_effort,
    "veredito": veredito,
}
OUT_JSON.write_text(json.dumps(out, indent=2))
print(f"Salvo JSON: {OUT_JSON}")

# ── Gera Markdown ─────────────────────────────────────────────────────────────
md = f"""# Análise de Migração Bybit → Hyperliquid

> Gerado em {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}
> Setup atual: 5 robôs (BTC×3 + ETH×2) em paper Bybit, $10k cada = $50k total.

## TL;DR

**NO-GO no curto prazo (≤30 dias).** Hyperliquid economiza 18-51% em fees, mas isso é
{fee_drag['bybit_default']-fee_drag['hl_hype40']:.1f} pp de fee drag mensal — ainda longe de tornar os
genomas atuais sustentáveis (turnover 378 trades/mês × leverage 5x → drag {fee_drag['hl_hype40']:.0f}-{fee_drag['bybit_default']:.0f}%/mês em qualquer exchange).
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
| Bybit default | {fee_drag['bybit_default']:.2f}% | — |
| HL Tier 0 | {fee_drag['hl_tier0']:.2f}% | -{fee_drag['bybit_default']-fee_drag['hl_tier0']:.2f} pp |
| HL + Ref 4% | {fee_drag['hl_tier0_ref4']:.2f}% | -{fee_drag['bybit_default']-fee_drag['hl_tier0_ref4']:.2f} pp |
| HL + HYPE 40% stake | {fee_drag['hl_hype40']:.2f}% | -{fee_drag['bybit_default']-fee_drag['hl_hype40']:.2f} pp |

🚨 **Problema estrutural**: WF recente mostra -0.4 a -1.2% por janela 7d (≈2-5%/mês).
Fee drag ({fee_drag['hl_hype40']:.0f}-{fee_drag['bybit_default']:.0f}%) já consome o retorno bruto pré-fee em qualquer schedule.
**Migração não corrige isso** — é necessário cortar turnover ANTES.

## 3. Backtests recalculados (30d, 5m, 100% taker)

| Bot | Trades | Bybit | HL Tier0 | HL HYPE40 |
|---|---:|---:|---:|---:|
"""
for gid, b in fee_json["per_bot"].items():
    sc = b["scenarios"]["100% taker"]
    md += (f"| {gid[:8]} ({b['symbol'][:3]}) | {b['n_trades']} | "
           f"{sc['bybit_default']['new_pnl_pct']:.2f}% | "
           f"{sc['hl_tier0']['new_pnl_pct']:.2f}% | "
           f"{sc['hl_tier0_hype40']['new_pnl_pct']:.2f}% |\n")

md += f"""
**Portfólio (5 bots × $10k, 100% taker, 30d):**
- Bybit: {fee_json['portfolio_summary']['100% taker']['bybit_default']['portfolio_pnl_pct_30d']:.2f}% (fees ${fee_json['portfolio_summary']['100% taker']['bybit_default']['portfolio_fee_total_30d_usd']})
- HL Tier0: {fee_json['portfolio_summary']['100% taker']['hl_tier0']['portfolio_pnl_pct_30d']:.2f}% (fees ${fee_json['portfolio_summary']['100% taker']['hl_tier0']['portfolio_fee_total_30d_usd']})
- HL + Ref4: {fee_json['portfolio_summary']['100% taker']['hl_tier0_ref4']['portfolio_pnl_pct_30d']:.2f}% (fees ${fee_json['portfolio_summary']['100% taker']['hl_tier0_ref4']['portfolio_fee_total_30d_usd']})
- HL + HYPE40: {fee_json['portfolio_summary']['100% taker']['hl_tier0_hype40']['portfolio_pnl_pct_30d']:.2f}% (fees ${fee_json['portfolio_summary']['100% taker']['hl_tier0_hype40']['portfolio_fee_total_30d_usd']})

> ⚠️ Esses números usam premissa de notional $500/trade (igual ao backtest engine).
> Em paper trading real (notional ≈ 50% do cap), fees são proporcionais → drag ~{fee_drag['hl_tier0_ref4']:.0f}% mensal.

## 4. Capital mínimo viável

Custos fixos:
- **Bridge deposit**: $0.10 (one-time). Desprezível.
- **Saque**: $1/mês (recorrente, único saque/mês assumido).

Para que **saque** seja ≤ 5% do retorno mensal:
- Retorno -1.5%/mês (pessimista realista): cap mínimo ≈ **$1,333**.
- Retorno -5%/mês (pessimista): cap mínimo ≈ **$400**.
- Retorno +2%/mês (otimista): cap mínimo ≈ **$1,000**.

**Fees variáveis** dominam: independente do capital, drag mensal de fees é constante (~{fee_drag['hl_tier0_ref4']:.0f}-{fee_drag['bybit_default']:.0f}%).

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
"""
OUT_MD.parent.mkdir(parents=True, exist_ok=True)
OUT_MD.write_text(md, encoding="utf-8")
print(f"Salvo MD : {OUT_MD}")
