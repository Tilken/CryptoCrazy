"""
Comparativo de fees Bybit vs Hyperliquid sobre os mesmos backtests
30d 5m dos 5 robôs (BTC×3 + ETH×2).

Premissa: estratégia atual fecha posição por SL/TP/sinal — todos via market order
(taker). Robôs NÃO usam limit orders maker. Mix realista = 100% taker.
Cenário sensível "70/30" também é reportado para hipotético de adicionar limit
order layer (otimização futura).

Fees:
- Bybit perp linear: taker 0.055%, maker 0.020% (default sem VIP)
- Hyperliquid perp Tier 0: taker 0.045%, maker 0.015% (sem HYPE staking)
- Hyperliquid + HYPE staking max (40%): taker 0.027%, maker 0.009%
"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BT_CACHE = ROOT / "results" / "_portfolio_bt_cache_20260525.json"
OUT_JSON = ROOT / "results" / "exchange_fee_comparison_20260525.json"

# Fee schedules (decimal)
FEES = {
    "bybit_default":    {"taker": 0.00055, "maker": 0.00020, "name": "Bybit (default)"},
    "hl_tier0":         {"taker": 0.00045, "maker": 0.00015, "name": "Hyperliquid Tier 0"},
    "hl_tier0_hype40":  {"taker": 0.00027, "maker": 0.00009, "name": "Hyperliquid Tier 0 + HYPE 40% stake"},
    "hl_tier0_ref4":    {"taker": 0.0004320, "maker": 0.0001440, "name": "Hyperliquid Tier 0 + 4% referral"},
}
MIX_SCENARIOS = [
    ("100% taker", 1.00),
    ("70/30 (taker/maker)", 0.70),
    ("50/50 (taker/maker)", 0.50),
]

bt = json.loads(BT_CACHE.read_text())

CAPITAL_INIT = 10000.0


def fee_for_trade(notional: float, sched: dict, taker_frac: float) -> float:
    """Fee total entrada+saída por trade. Cada lado = notional * (taker_frac*taker + (1-tf)*maker)."""
    side_fee = sched["taker"] * taker_frac + sched["maker"] * (1.0 - taker_frac)
    return 2.0 * notional * side_fee  # entrada + saída


def reprice(equity_curve: list, trades_count: int, original_total_pnl: float,
            original_fee_schedule: dict, new_schedule: dict, taker_frac: float,
            avg_notional_per_trade: float) -> dict:
    """Recalcula P&L original removendo fee antigo e aplicando novo.

    Assumimos: total_pnl_observed = gross_pnl - 2*notional*N*fee_old.
    Para passar pra new_schedule: gross = total_pnl + fee_old_total;
    new_total = gross - fee_new_total.
    """
    fee_old_per_trade = fee_for_trade(avg_notional_per_trade, original_fee_schedule, taker_frac)
    fee_new_per_trade = fee_for_trade(avg_notional_per_trade, new_schedule, taker_frac)
    fee_old_total = fee_old_per_trade * trades_count
    fee_new_total = fee_new_per_trade * trades_count
    gross = original_total_pnl + fee_old_total
    new_total = gross - fee_new_total
    return {
        "gross_pnl": round(gross, 4),
        "fee_old_total": round(fee_old_total, 4),
        "fee_new_total": round(fee_new_total, 4),
        "fee_diff": round(fee_old_total - fee_new_total, 4),
        "new_total_pnl": round(new_total, 4),
        "new_pnl_pct": round(new_total / CAPITAL_INIT * 100, 4),
    }


# ── Análise por robô ───────────────────────────────────────────────────────────
# O backtest no fitness usa _DEFAULT_FEE_RATE = 0.001 (0.1% por lado). Vou então
# reverter dessa fee para gross e re-aplicar cada schedule.
ORIGINAL_FEE = {"taker": 0.001, "maker": 0.001}   # já era "uniform 0.1%/side"
results = {"per_bot": {}, "config": {
    "capital_init": CAPITAL_INIT,
    "original_fee_used_in_backtest": ORIGINAL_FEE,
    "fee_schedules": FEES,
    "mix_scenarios": MIX_SCENARIOS,
}}

for gid, r in bt.items():
    if "error" in r:
        continue
    sym = r["symbol"]
    ec = r.get("equity_curve") or []
    n_trades = r.get("trades_count", 0)
    cap_final = float(r.get("capital_final", CAPITAL_INIT))
    total_pnl = cap_final - CAPITAL_INIT
    # avg_notional: no backtest engine, `usdt = min(position_size * effective_leverage,
    # max_usdt)` com position_size=100 fixo no script (não % do cap). Com leverage
    # efetiva ~5x (dos genomas BTC/ETH), notional médio ~$500/trade. Validado lendo
    # backend/api/routes/backtest.py:276.
    AVG_NOTIONAL = 500.0  # premissa documentada

    bot_out = {
        "symbol": sym,
        "n_trades": n_trades,
        "original_total_pnl": round(total_pnl, 4),
        "original_pnl_pct": round(total_pnl / CAPITAL_INIT * 100, 4),
        "avg_notional_assumption": AVG_NOTIONAL,
        "scenarios": {},
    }
    for mix_name, tf in MIX_SCENARIOS:
        bot_out["scenarios"][mix_name] = {}
        for sched_key, sched in FEES.items():
            re_p = reprice(ec, n_trades, total_pnl, ORIGINAL_FEE, sched, tf, AVG_NOTIONAL)
            bot_out["scenarios"][mix_name][sched_key] = re_p
    results["per_bot"][gid] = bot_out

# ── Sumário portfolio (equal-weight 5 bots) ────────────────────────────────────
summary = {}
for mix_name, _tf in MIX_SCENARIOS:
    summary[mix_name] = {}
    for sched_key in FEES.keys():
        total_pnl_pct = sum(
            r["scenarios"][mix_name][sched_key]["new_total_pnl"]
            for r in results["per_bot"].values()
        ) / (CAPITAL_INIT * len(results["per_bot"])) * 100
        fee_total = sum(
            r["scenarios"][mix_name][sched_key]["fee_new_total"]
            for r in results["per_bot"].values()
        )
        summary[mix_name][sched_key] = {
            "portfolio_pnl_pct_30d": round(total_pnl_pct, 4),
            "portfolio_fee_total_30d_usd": round(fee_total, 2),
        }
results["portfolio_summary"] = summary

OUT_JSON.write_text(json.dumps(results, indent=2))
print(f"Salvo: {OUT_JSON}\n")

# Imprime tabela curta
print(f"{'Bot':<22} {'sym':<6} {'trades':>6}  ORIG  | Bybit | HL    | HL-HYPE40 | HL-Ref4")
print("-" * 100)
for gid, b in results["per_bot"].items():
    name_short = gid[:8]
    sc = b["scenarios"]["100% taker"]
    print(f"{name_short:<22} {b['symbol'][:3]:<6} {b['n_trades']:>6}  "
          f"{b['original_pnl_pct']:>6.2f}% | "
          f"{sc['bybit_default']['new_pnl_pct']:>6.2f}% | "
          f"{sc['hl_tier0']['new_pnl_pct']:>6.2f}% | "
          f"{sc['hl_tier0_hype40']['new_pnl_pct']:>7.2f}% | "
          f"{sc['hl_tier0_ref4']['new_pnl_pct']:>6.2f}%")

print("\nPortfolio (equal-weight 5 bots, 30d, 100% taker):")
sc = summary["100% taker"]
print(f"  Bybit  : {sc['bybit_default']['portfolio_pnl_pct_30d']:>6.2f}%  fee=${sc['bybit_default']['portfolio_fee_total_30d_usd']}")
print(f"  HL T0  : {sc['hl_tier0']['portfolio_pnl_pct_30d']:>6.2f}%  fee=${sc['hl_tier0']['portfolio_fee_total_30d_usd']}")
print(f"  HL+ref4: {sc['hl_tier0_ref4']['portfolio_pnl_pct_30d']:>6.2f}%  fee=${sc['hl_tier0_ref4']['portfolio_fee_total_30d_usd']}")
print(f"  HL+HYPE40: {sc['hl_tier0_hype40']['portfolio_pnl_pct_30d']:>6.2f}%  fee=${sc['hl_tier0_hype40']['portfolio_fee_total_30d_usd']}")
