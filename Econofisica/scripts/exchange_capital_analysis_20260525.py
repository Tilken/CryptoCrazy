"""
Cálculo de capital mínimo viável em Hyperliquid e comparativo final.
Inclui custos one-time (bridge), recorrentes (saque) e fees por trade.
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEE_JSON = ROOT / "results" / "exchange_fee_comparison_20260525.json"
OUT_JSON = ROOT / "results" / "exchange_capital_analysis_20260525.json"

fee_data = json.loads(FEE_JSON.read_text())

# Custos one-time / recorrentes
BRIDGE_COST_ONE_TIME = 0.10        # gas Arbitrum para depositar
WITHDRAW_FEE = 1.00                # flat USDC por saque
SAQUES_POR_MES = 1                 # premissa: 1 saque/mês

# Fees por trade (HL Tier 0 + ref4 — cenário realista)
HL_TIER_TAKER = 0.00045
HL_REF4_TAKER = 0.0004320          # 4% discount
HL_HYPE40_TAKER = 0.00027          # 40% discount

# Trades/mês estimados (média dos 5 bots × 30d):
trades_per_month_avg = sum(b["n_trades"] for b in fee_data["per_bot"].values()) / len(fee_data["per_bot"])
print(f"trades/mês médio por bot: {trades_per_month_avg:.0f}")

# Premissa: notional médio por trade derivado do backtest (lev efetiva ~5x cap)
NOTIONAL_PER_TRADE_FRAC = 0.05     # leverage 5x e position_size pequeno = 5% do cap

# Cenários de capital
CAPITAL_SCENARIOS = [100, 1000, 10000, 50000]
RETURN_MONTHLY_PCT = {              # estimativa otimista/realista/pessimista
    "otimista": 2.0,
    "realista": -1.5,                # WF recente médio: -0.5 a -1.5%/janela
    "pessimista": -5.0,
}

scenarios = []
for cap in CAPITAL_SCENARIOS:
    notional_per_trade = cap * NOTIONAL_PER_TRADE_FRAC * 5   # leverage ~5x
    # fees por mês com HL ref4 (cenário base recomendado)
    fee_per_trade = 2 * HL_REF4_TAKER * notional_per_trade   # entrada + saída
    fees_mensais = fee_per_trade * trades_per_month_avg
    withdraw_mensal = WITHDRAW_FEE * SAQUES_POR_MES
    custo_mensal_fixo = withdraw_mensal
    custo_mensal_var = fees_mensais

    for label, ret_pct in RETURN_MONTHLY_PCT.items():
        gross = cap * (ret_pct / 100)
        net = gross - custo_mensal_var - custo_mensal_fixo
        net_pct = net / cap * 100 if cap > 0 else 0
        scenarios.append({
            "capital_usd": cap,
            "scenario": label,
            "gross_return_pct": ret_pct,
            "fees_mensais_hl_ref4_usd": round(fees_mensais, 2),
            "withdraw_fee_usd": withdraw_mensal,
            "net_pnl_usd": round(net, 2),
            "net_return_pct": round(net_pct, 4),
            "fee_drag_pct": round(custo_mensal_var / cap * 100, 4),
            "withdraw_drag_pct": round(withdraw_mensal / cap * 100, 4),
        })

# Capital onde fees representam ≤ 5/10/20% do retorno esperado
def min_cap_for_fee_ratio(target_ratio, return_pct, lev=5, frac=0.05, fee=HL_REF4_TAKER):
    """Resolve cap onde fees_mensais / |retorno_mensal| <= target_ratio."""
    fee_per_trade_per_unit = 2 * fee * frac * lev   # cada $1 cap gera essa fee/trade
    fees_per_month_per_unit = fee_per_trade_per_unit * trades_per_month_avg
    ret_per_unit = abs(return_pct) / 100
    if ret_per_unit < 1e-9:
        return float("inf")
    # fees/cap = fees_per_month_per_unit. ratio = fees_per_month_per_unit / ret_per_unit.
    # Não depende do cap! Sempre o mesmo % do retorno.
    ratio = fees_per_month_per_unit / ret_per_unit
    # Cap mínimo é o saque: $1/cap <= target_ratio * |ret_pct|/100
    # cap >= 1 / (target_ratio * |ret_pct|/100)
    needed_cap = WITHDRAW_FEE / (target_ratio * ret_per_unit) if ret_per_unit > 0 else float("inf")
    return {"variable_fee_ratio_constant": round(ratio * 100, 2),  # %
            "min_cap_for_withdraw_drag_ok": round(needed_cap, 2)}


ratios_analysis = {}
for label, ret in RETURN_MONTHLY_PCT.items():
    if ret == 0: continue
    for target in [0.05, 0.10, 0.20]:
        ratios_analysis[f"{label}_{int(target*100)}%"] = min_cap_for_fee_ratio(target, ret)

# Comparativo Bybit vs HL (custo total $/mês para os 5 bots = $50k cap)
TOTAL_CAP = 50000.0
fee_50k_bybit = fee_data["portfolio_summary"]["100% taker"]["bybit_default"]["portfolio_fee_total_30d_usd"]
fee_50k_hl_t0 = fee_data["portfolio_summary"]["100% taker"]["hl_tier0"]["portfolio_fee_total_30d_usd"]
fee_50k_hl_ref4 = fee_data["portfolio_summary"]["100% taker"]["hl_tier0_ref4"]["portfolio_fee_total_30d_usd"]
fee_50k_hl_hype40 = fee_data["portfolio_summary"]["100% taker"]["hl_tier0_hype40"]["portfolio_fee_total_30d_usd"]

savings = {
    "bybit_fees_monthly_50k_usd": fee_50k_bybit,
    "hl_t0_fees_monthly_50k_usd": fee_50k_hl_t0,
    "hl_t0_savings_pct": round((fee_50k_bybit - fee_50k_hl_t0) / fee_50k_bybit * 100, 2),
    "hl_ref4_fees_monthly_50k_usd": fee_50k_hl_ref4,
    "hl_ref4_savings_pct": round((fee_50k_bybit - fee_50k_hl_ref4) / fee_50k_bybit * 100, 2),
    "hl_hype40_fees_monthly_50k_usd": fee_50k_hl_hype40,
    "hl_hype40_savings_pct": round((fee_50k_bybit - fee_50k_hl_hype40) / fee_50k_bybit * 100, 2),
    "monthly_savings_usd_hl_ref4": round(fee_50k_bybit - fee_50k_hl_ref4, 2),
    "monthly_savings_usd_hl_hype40": round(fee_50k_bybit - fee_50k_hl_hype40, 2),
}

out = {
    "config": {
        "bridge_cost_one_time_usd": BRIDGE_COST_ONE_TIME,
        "withdraw_fee_usd": WITHDRAW_FEE,
        "saques_por_mes": SAQUES_POR_MES,
        "trades_por_mes_avg_por_bot": round(trades_per_month_avg, 0),
        "notional_per_trade_frac_of_cap": NOTIONAL_PER_TRADE_FRAC,
        "leverage_assumida": 5,
        "fee_schedule_base": "HL Tier0 + 4% referral (taker 0.0432%, maker 0.0144%)",
        "fee_ate_hype40": "HL + HYPE staking 40% (taker 0.027%, maker 0.009%)",
    },
    "scenarios_by_capital": scenarios,
    "fee_drag_analysis_constant": ratios_analysis,
    "comparativo_bybit_vs_hl_50k_5bots": savings,
}
OUT_JSON.write_text(json.dumps(out, indent=2))
print(f"\nSalvo: {OUT_JSON}\n")

print("=== Custos por cenário de capital (HL Tier0 + ref4, retorno -1.5%/mês) ===")
print(f"{'Cap':>8}  {'Gross':>10}  {'Fee/mes':>8}  {'Withdraw':>8}  {'Net $':>10}  {'Net %':>8}")
for s in scenarios:
    if s["scenario"] != "realista": continue
    print(f"${s['capital_usd']:>7}  {s['gross_return_pct']:>8.2f}%  "
          f"${s['fees_mensais_hl_ref4_usd']:>6.2f}  ${s['withdraw_fee_usd']:>6.2f}  "
          f"${s['net_pnl_usd']:>8.2f}  {s['net_return_pct']:>7.2f}%")

print(f"\n=== Economia HL vs Bybit (5 bots $50k cap, 30d, 100% taker) ===")
print(f"  Bybit          : ${savings['bybit_fees_monthly_50k_usd']:>8.2f}/mês")
print(f"  HL Tier0       : ${savings['hl_t0_fees_monthly_50k_usd']:>8.2f}/mês ({savings['hl_t0_savings_pct']}% menos)")
print(f"  HL Tier0 + Ref4: ${savings['hl_ref4_fees_monthly_50k_usd']:>8.2f}/mês ({savings['hl_ref4_savings_pct']}% menos)  → economia ${savings['monthly_savings_usd_hl_ref4']}/mês")
print(f"  HL + HYPE40    : ${savings['hl_hype40_fees_monthly_50k_usd']:>8.2f}/mês ({savings['hl_hype40_savings_pct']}% menos)  → economia ${savings['monthly_savings_usd_hl_hype40']}/mês")
