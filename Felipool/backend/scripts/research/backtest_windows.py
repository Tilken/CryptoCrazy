"""Backtest multi-janela (regimes distintos) + stress de margem do short."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SCRATCH = Path(__file__).parent
BACKEND = Path(r"C:\Users\tilke\OneDrive\Documents\CryptoCrazy\Felipool\backend")
sys.path.insert(0, str(BACKEND))
IMG = Path(r"C:\Users\tilke\OneDrive\Documents\CryptoCrazy\Felipool\docs\img")

from core.uniswap_math import lp_amounts, lp_value

plt.rcParams.update({"figure.facecolor": "white", "axes.grid": True, "grid.alpha": 0.3,
                     "font.size": 9})

btc = json.loads((SCRATCH / "btc_daily.json").read_text())["rows"]
funding_hourly = json.loads((SCRATCH / "hl_funding.json").read_text())
feeapr = json.loads((SCRATCH / "feeapr_univ3_cbbtc_usdc_base.json").read_text())

def day_key(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")

funding_by_day = {}
for f in funding_hourly:
    funding_by_day.setdefault(day_key(f["ts"]), 0.0)
    funding_by_day[day_key(f["ts"])] += f["rate"]

feeapr_by_day = {r["ts"][:10]: r["apyBase"] for r in feeapr
                 if r.get("apyBase") is not None and r.get("ts")}

full = []
for c in btc:
    d = day_key(c["ts"])
    if d in feeapr_by_day:
        full.append({"date": d, "close": c["close"], "fee_apr": feeapr_by_day[d],
                     "funding": funding_by_day.get(d, 0.0)})
print(f"overlap total: {full[0]['date']} .. {full[-1]['date']} ({len(full)} dias)")

POOL_FEE, SLIPPAGE = 0.0005, 0.0005
LP_REBAL_COST = 0.0015
PERP_FEE = 0.00045
GAS_BASE_TX = 0.03
HL_MIN_ORDER = 10.0
LP_FRAC = 0.8
DELTA_DRIFT_MAX = 0.25


def run(capital, half_width, series, fee_haircut=1.0, fee_override=None):
    lp_cash = capital * LP_FRAC
    margin = capital * (1 - LP_FRAC)
    P = series[0]["close"]
    gas_total = 3 * GAS_BASE_TX
    entry_swap = lp_cash * 0.5 * (POOL_FEE + SLIPPAGE)
    lp_cash -= entry_swap + gas_total
    lower, upper = P * (1 - half_width), P * (1 + half_width)
    L = lp_cash / lp_value(P, lower, upper, 1.0)
    a0, _ = lp_amounts(P, lower, upper, L)
    qty_s = a0
    perp_fees = qty_s * P * PERP_FEE
    margin -= perp_fees
    fees_earned = funding_net = lp_costs = 0.0
    n_rebal = n_adj = n_skipped = n_margin_low = 0
    min_margin_ratio = 999.0
    ec = []
    for day in series:
        P_prev, P = P, day["close"]
        lp_val = lp_value(P, lower, upper, L)
        in_range = lower <= P <= upper
        if in_range:
            apr_day = fee_override if fee_override is not None else day["fee_apr"]
            fees_earned += lp_val * (apr_day / 100) / 365 * fee_haircut
        margin += qty_s * (P_prev - P)
        fnd = qty_s * P * day["funding"]
        funding_net += fnd
        margin += fnd
        notion = qty_s * P
        if notion > 0:
            mr = margin / notion
            min_margin_ratio = min(min_margin_ratio, mr)
            if mr < 0.15:
                # operador puxa da LP p/ restaurar margem em 30% do notional
                # (saque parcial: 0.05% + 2 tx de gas). Sem crédito infinito.
                need = 0.30 * notion - margin
                avail = max(0.0, lp_val - 1.0)
                take = min(need, avail)
                cost = take * 0.0005 + 2 * GAS_BASE_TX
                lp_val -= take + cost
                lp_costs += cost
                margin += take
                L = lp_val / lp_value(P, lower, upper, 1.0) if lp_val > 0 else 0.0
                n_margin_low += 1
                if margin < 0.05 * notion:
                    # liquidação do short: perde margem restante, hedge zera
                    margin = 0.0
                    qty_s = 0.0
        if not in_range:
            cost = lp_val * LP_REBAL_COST
            lp_costs += cost
            gas_total += 3 * GAS_BASE_TX
            lp_val -= cost + 3 * GAS_BASE_TX
            lower, upper = P * (1 - half_width), P * (1 + half_width)
            L = lp_val / lp_value(P, lower, upper, 1.0)
            a0, _ = lp_amounts(P, lower, upper, L)
            dn = abs(a0 - qty_s) * P
            if dn >= HL_MIN_ORDER:
                perp_fees += dn * PERP_FEE
                margin -= dn * PERP_FEE
                qty_s = a0
            else:
                n_skipped += 1
            n_rebal += 1
        else:
            a0_now, _ = lp_amounts(P, lower, upper, L)
            drift = abs(a0_now - qty_s) * P
            if qty_s > 0 and drift / (qty_s * P) > DELTA_DRIFT_MAX:
                if drift >= HL_MIN_ORDER:
                    perp_fees += drift * PERP_FEE
                    margin -= drift * PERP_FEE
                    qty_s = a0_now
                    n_adj += 1
                else:
                    n_skipped += 1
        ec.append({"date": day["date"], "equity": lp_val + margin + fees_earned, "btc": P})
    final = ec[-1]["equity"]
    days = len(series)
    pnl = final - capital
    apr = pnl / capital * (365 / days) * 100
    explained = fees_earned + funding_net - perp_fees - lp_costs - gas_total - entry_swap
    return {"final": final, "pnl": pnl, "apr_ann": apr, "days": days,
            "fees": fees_earned, "funding": funding_net, "perp": perp_fees,
            "lp_costs": lp_costs, "gas": gas_total + entry_swap,
            "il_resid": pnl - explained, "n_rebal": n_rebal, "n_adj": n_adj,
            "n_skipped": n_skipped, "min_margin_ratio": min_margin_ratio,
            "n_margin_low": n_margin_low, "ec": ec}


# janelas de regime
mid = len(full) - 352
windows = {
    "ALTA (2025-01..2025-07)": full[:mid],
    "QUEDA (2025-07..2026-07)": full[mid:],
    "FULL (18 meses)": full,
}
out = {}
for wname, s in windows.items():
    move = (s[-1]["close"] / s[0]["close"] - 1) * 100
    # pool sem volume no rally de 2025 → fee contrafactual (média madura 33%)
    override = 33.1 if "ALTA" in wname else None
    print(f"\n=== {wname}: {s[0]['date']}..{s[-1]['date']} | BTC {move:+.1f}% | "
          f"fee médio {sum(x['fee_apr'] for x in s)/len(s):.1f}%"
          f"{' (override contrafactual 33.1%)' if override else ''} | "
          f"funding ann {sum(x['funding'] for x in s)/len(s)*365*100:+.1f}% ===")
    for W_ in (0.05, 0.10, 0.20):
        for C in (100, 1000):
            r = run(C, W_, s, fee_override=override)
            key = f"{wname}|W{int(W_*100)}|C{C}"
            out[key] = {k: v for k, v in r.items() if k != "ec"}
            print(f"  C=${C:>4} ±{W_*100:>2.0f}%: ann {r['apr_ann']:>+7.2f}% | fees {r['fees']:>7.2f} "
                  f"fund {r['funding']:>+6.2f} IL {r['il_resid']:>+8.2f} custos -{r['perp']+r['lp_costs']+r['gas']:>5.2f} "
                  f"| rebal {r['n_rebal']:>2} minMargin {r['min_margin_ratio']*100:>5.1f}% topups {r['n_margin_low']}")

json.dump(out, open(SCRATCH / "backtest_windows.json", "w"), indent=1)

# gráfico: equity nas 3 janelas, C=1000 W=10 e W=20
fig, axes = plt.subplots(1, 2, figsize=(11, 4))
for ax, (wname, s) in zip(axes, [("ALTA (2025-01..2025-07)", windows["ALTA (2025-01..2025-07)"]),
                                 ("QUEDA (2025-07..2026-07)", windows["QUEDA (2025-07..2026-07)"])]):
    dates = [datetime.strptime(x["date"], "%Y-%m-%d") for x in s]
    override = 33.1 if "ALTA" in wname else None
    for W_, color in ((0.05, "tab:red"), (0.10, "tab:green"), (0.20, "tab:blue")):
        r = run(1000, W_, s, fee_override=override)
        ax.plot(dates, [e["equity"] for e in r["ec"]], color=color,
                label=f"±{W_*100:.0f}% (ann {r['apr_ann']:+.1f}%)")
    btcn = [x["close"] / s[0]["close"] * 1000 for x in s]
    ax.plot(dates, btcn, "--", color="gray", alpha=0.6, label="HODL BTC")
    ax.axhline(1000, color="k", lw=0.8)
    ax.set_title(f"{wname} — USD 1.000")
    ax.legend(fontsize=7)
    ax.tick_params(axis="x", rotation=30)
fig.suptitle("LP cbBTC/USDC + short HL — equity por regime (dados reais)")
fig.tight_layout()
fig.savefig(IMG / "backtest_regimes.png", dpi=130)
print(f"\nPNG salvo: {IMG / 'backtest_regimes.png'}")
