"""Backtest LP concentrado cbBTC/USDC + short perp (delta-neutro) com dados reais.

Dados: BTC diário (Bybit), funding horário BTC (Hyperliquid), fee APR diário
do pool Uniswap v3 USDC-cbBTC na Base (DeFiLlama apyBase).

Parte A: simulação estática de hedge (-30%..+30%).
Parte B: backtest 365d com custos, escalado $100..$5k.
Gera PNGs + JSON de resultados.
"""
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
IMG.mkdir(exist_ok=True)

from core.uniswap_math import lp_amounts, lp_value, liquidity_from_amounts

plt.rcParams.update({"figure.facecolor": "white", "axes.grid": True, "grid.alpha": 0.3,
                     "font.size": 9})

# ─────────────────────────────────────────────────────────────────────
# Carrega dados
# ─────────────────────────────────────────────────────────────────────
btc = json.loads((SCRATCH / "btc_daily.json").read_text())["rows"]
funding_hourly = json.loads((SCRATCH / "hl_funding.json").read_text())
feeapr = json.loads((SCRATCH / "feeapr_univ3_cbbtc_usdc_base.json").read_text())

def day_key(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")

funding_by_day = {}
for f in funding_hourly:
    funding_by_day.setdefault(day_key(f["ts"]), 0.0)
    funding_by_day[day_key(f["ts"])] += f["rate"]

feeapr_by_day = {}
for row in feeapr:
    if row.get("apyBase") is not None and row.get("ts"):
        feeapr_by_day[row["ts"][:10]] = row["apyBase"]

series = []
for c in btc:
    d = day_key(c["ts"])
    if d in feeapr_by_day:
        series.append({"date": d, "close": c["close"],
                       "fee_apr": feeapr_by_day[d],
                       "funding": funding_by_day.get(d, 0.0)})
series = series[-365:]
print(f"backtest window: {series[0]['date']} .. {series[-1]['date']} ({len(series)} dias)")
print(f"BTC: {series[0]['close']:,.0f} -> {series[-1]['close']:,.0f} "
      f"({(series[-1]['close']/series[0]['close']-1)*100:+.1f}%)")
fee_mean = sum(s["fee_apr"] for s in series) / len(series)
fund_ann = sum(s["funding"] for s in series) / len(series) * 365
print(f"fee APR médio (apyBase): {fee_mean:.1f}% | funding anualizado: {fund_ann*100:+.2f}%")

# ─────────────────────────────────────────────────────────────────────
# Parte A — hedge estático -30..+30%
# ─────────────────────────────────────────────────────────────────────
P0 = series[-1]["close"]
W = 0.10
LP_USD = 200.0
lower, upper = P0 * (1 - W), P0 * (1 + W)
unit = lp_value(P0, lower, upper, 1.0)
L = LP_USD / unit
amt0_e, amt1_e = lp_amounts(P0, lower, upper, L)
qty_short = amt0_e  # delta no entry

rows_a = []
for mv in range(-30, 31, 5):
    P1 = P0 * (1 + mv / 100)
    lp1 = lp_value(P1, lower, upper, L)
    lp_pnl = lp1 - LP_USD
    short_pnl = qty_short * (P0 - P1)
    combined = lp_pnl + short_pnl
    # delta residual: exposição implícita no novo preço − short estático
    a0_now, _ = lp_amounts(P1, lower, upper, L)
    resid_delta_usd = (a0_now - qty_short) * P1
    rows_a.append({"move": mv, "price": P1, "lp_pnl": lp_pnl, "short_pnl": short_pnl,
                   "combined": combined, "resid_delta_usd": resid_delta_usd})

print("\n=== Parte A: hedge estático (LP $200, range ±10%, short = delta do entry) ===")
print(f"{'move':>5} {'LP pnl':>9} {'short':>9} {'LP+hedge':>9} {'resid Δ$':>9}")
for r in rows_a:
    print(f"{r['move']:>+4}% {r['lp_pnl']:>9.2f} {r['short_pnl']:>9.2f} "
          f"{r['combined']:>9.2f} {r['resid_delta_usd']:>9.2f}")

fig, ax = plt.subplots(figsize=(7, 4))
mvs = [r["move"] for r in rows_a]
ax.plot(mvs, [r["lp_pnl"] for r in rows_a], "o-", label="LP sem hedge", color="tab:red")
ax.plot(mvs, [r["combined"] for r in rows_a], "s-", label="LP + short estático", color="tab:green")
ax.plot(mvs, [r["short_pnl"] for r in rows_a], "--", label="short isolado", color="tab:gray", alpha=0.6)
ax.axhline(0, color="k", lw=0.8)
ax.axvline(-10, color="orange", ls=":", lw=1); ax.axvline(10, color="orange", ls=":", lw=1,
                                                          label="borda do range ±10%")
ax.set_xlabel("movimento do BTC (%)"); ax.set_ylabel("P&L (USD) — LP de USD 200")
ax.set_title(f"Hedge estático: LP USD200 range10pct @ {P0:,.0f} + short {qty_short:.5f} BTC")
ax.legend()
fig.tight_layout(); fig.savefig(IMG / "hedge_sim.png", dpi=130); plt.close(fig)

# ─────────────────────────────────────────────────────────────────────
# Parte B — backtest diário com custos
# ─────────────────────────────────────────────────────────────────────
POOL_FEE = 0.0005        # 5 bps (pool 0.05%)
SLIPPAGE = 0.0005
LP_REBAL_COST = 0.0015   # 0.15% do valor da LP por re-range (swap ~metade + slippage)
PERP_FEE = 0.00045       # HL taker
GAS_BASE_TX = 0.03       # $ por tx na Base (pós-4844)
HL_MIN_ORDER = 10.0      # notional mínimo
LP_FRAC = 0.8            # 80% LP / 20% margem do short
DELTA_DRIFT_MAX = 0.25   # rebalanceia hedge quando |drift| > 25% do notional


def run_backtest(capital: float, half_width: float, series: list,
                 fee_haircut: float = 1.0) -> dict:
    lp_cash = capital * LP_FRAC
    margin = capital * (1 - LP_FRAC)
    P = series[0]["close"]

    gas_paid = 3 * GAS_BASE_TX  # approve+swap+deposit
    entry_swap = lp_cash * 0.5 * (POOL_FEE + SLIPPAGE)
    lp_cash -= entry_swap + gas_paid

    lower, upper = P * (1 - half_width), P * (1 + half_width)
    L = lp_cash / lp_value(P, lower, upper, 1.0)
    a0, _ = lp_amounts(P, lower, upper, L)
    qty_s = a0
    perp_fees = qty_s * P * PERP_FEE
    margin -= perp_fees

    fees_earned = funding_net = lp_costs = 0.0
    gas_total, n_rebal, n_adj, n_skipped = gas_paid, 0, 0, 0
    equity_curve = []

    for i, day in enumerate(series):
        P_prev, P = P, day["close"]
        lp_val = lp_value(P, lower, upper, L)
        in_range = lower <= P <= upper

        # fees da LP (apyBase do pool; haircut p/ sensibilidade)
        if in_range:
            f = lp_val * (day["fee_apr"] / 100.0) / 365.0 * fee_haircut
            fees_earned += f
            lp_val += 0  # fees vão pra "cash" contábil (fees_earned)

        # short: pnl diário + funding (rate>0 → short RECEBE)
        margin += qty_s * (P_prev - P)
        fnd = qty_s * P * day["funding"]
        funding_net += fnd
        margin += fnd

        # re-range quando sai do range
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
                fee = dn * PERP_FEE
                perp_fees += fee
                margin -= fee
                qty_s = a0
            else:
                n_skipped += 1
            n_rebal += 1
        else:
            # drift do delta dentro do range
            a0_now, _ = lp_amounts(P, lower, upper, L)
            drift_usd = abs(a0_now - qty_s) * P
            if qty_s > 0 and drift_usd / (qty_s * P) > DELTA_DRIFT_MAX:
                if drift_usd >= HL_MIN_ORDER:
                    fee = drift_usd * PERP_FEE
                    perp_fees += fee
                    margin -= fee
                    qty_s = a0_now
                    n_adj += 1
                else:
                    n_skipped += 1

        equity_curve.append({"date": day["date"],
                             "equity": lp_val + margin + fees_earned,
                             "btc": P})

    final = equity_curve[-1]["equity"]
    lp_final = lp_value(P, lower, upper, L)
    # IL residual = (valor LP final + custos LP) − caminho sem IL não é direto;
    # aproximamos IL+residual como o que não é explicado pelos outros termos
    pnl = final - capital
    explained = fees_earned + funding_net - perp_fees - lp_costs - gas_total - entry_swap
    hedge_residual = pnl - explained  # IL não hedgeado + pnl combinado LP/short
    return {
        "capital": capital, "half_width": half_width,
        "final": final, "pnl": pnl, "net_apr_pct": pnl / capital * 100,
        "fees_earned": fees_earned, "funding_net": funding_net,
        "perp_fees": perp_fees, "lp_costs": lp_costs, "gas": gas_total,
        "entry_swap": entry_swap, "hedge_residual": hedge_residual,
        "n_rebal": n_rebal, "n_adj": n_adj, "n_skipped": n_skipped,
        "equity_curve": equity_curve,
    }


print("\n=== Parte B: backtest 365d (dados reais) ===")
results = {}
for W_ in (0.05, 0.10, 0.20):
    for C in (100, 500, 1000, 5000):
        r = run_backtest(C, W_, series)
        results[(C, W_)] = r
        print(f"C=${C:>5} W=±{W_*100:>2.0f}%: final ${r['final']:>8.2f} "
              f"({r['net_apr_pct']:>+6.2f}%) | fees +{r['fees_earned']:.2f} "
              f"funding {r['funding_net']:+.2f} perp -{r['perp_fees']:.2f} "
              f"lp_rebal -{r['lp_costs']:.2f} gas -{r['gas']:.2f} "
              f"IL/resid {r['hedge_residual']:+.2f} | rebal {r['n_rebal']} "
              f"adj {r['n_adj']} skip {r['n_skipped']}")

# sensibilidade: fees com haircut 50% (metade do apyBase do pool)
print("\n--- sensibilidade: fee haircut 50% (C=$1000) ---")
for W_ in (0.05, 0.10, 0.20):
    r = run_backtest(1000, W_, series, fee_haircut=0.5)
    print(f"W=±{W_*100:>2.0f}%: net {r['net_apr_pct']:+.2f}%")

# LP sem hedge (comparação)
print("\n--- LP SEM hedge (C=$1000, exposição BTC aberta) ---")
def run_unhedged(capital, half_width):
    lp_cash = capital - 3 * GAS_BASE_TX - capital * 0.5 * (POOL_FEE + SLIPPAGE)
    P = series[0]["close"]
    lower, upper = P * (1 - half_width), P * (1 + half_width)
    L = lp_cash / lp_value(P, lower, upper, 1.0)
    fees = costs = gas = 0.0
    for day in series:
        P = day["close"]
        lp_val = lp_value(P, lower, upper, L)
        if lower <= P <= upper:
            fees += lp_val * day["fee_apr"] / 100 / 365
        else:
            c = lp_val * LP_REBAL_COST
            costs += c; gas += 3 * GAS_BASE_TX
            lp_val -= c + 3 * GAS_BASE_TX
            lower, upper = P * (1 - half_width), P * (1 + half_width)
            L = lp_val / lp_value(P, lower, upper, 1.0)
    final = lp_value(P, lower, upper, L) + fees
    return final, (final / capital - 1) * 100
for W_ in (0.05, 0.10, 0.20):
    f, apr = run_unhedged(1000, W_)
    print(f"W=±{W_*100:>2.0f}%: final ${f:,.2f} ({apr:+.2f}%)  [BTC {series[-1]['close']/series[0]['close']-1:+.1%} no período]")

# ─────────────────────────────────────────────────────────────────────
# Gráficos
# ─────────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(8, 4.2))
dates = [datetime.strptime(e["date"], "%Y-%m-%d") for e in results[(1000, 0.10)]["equity_curve"]]
for W_, color in ((0.05, "tab:red"), (0.10, "tab:green"), (0.20, "tab:blue")):
    ec = results[(1000, W_)]["equity_curve"]
    ax.plot(dates, [e["equity"] for e in ec], label=f"LP+hedge ±{W_*100:.0f}%", color=color)
btcn = [e["btc"] / series[0]["close"] * 1000 for e in results[(1000, 0.10)]["equity_curve"]]
ax.plot(dates, btcn, "--", color="gray", alpha=0.7, label="HODL BTC (norm.)")
ax.axhline(1000, color="k", lw=0.8)
ax.set_title("Backtest 365d — USD 1.000, LP cbBTC/USDC + short HL (dados reais)")
ax.set_ylabel("equity (USD)"); ax.legend(fontsize=8)
fig.autofmt_xdate(); fig.tight_layout()
fig.savefig(IMG / "backtest_equity.png", dpi=130); plt.close(fig)

fig, ax = plt.subplots(figsize=(7, 4))
caps = [100, 500, 1000, 5000]
xs = range(len(caps))
for W_, off, color in ((0.05, -0.25, "tab:red"), (0.10, 0.0, "tab:green"), (0.20, 0.25, "tab:blue")):
    ys = [results[(c, W_)]["net_apr_pct"] for c in caps]
    ax.bar([x + off for x in xs], ys, width=0.25, label=f"±{W_*100:.0f}%", color=color)
ax.set_xticks(list(xs)); ax.set_xticklabels([f"USD{c}" for c in caps])
ax.axhline(0, color="k", lw=0.8)
ax.set_ylabel("retorno líquido 365d (%)"); ax.set_title("Retorno líquido × capital × largura do range")
ax.legend(title="range")
fig.tight_layout(); fig.savefig(IMG / "apr_vs_capital.png", dpi=130); plt.close(fig)

fig, ax = plt.subplots(figsize=(8, 4))
labels = ["fees LP", "funding", "IL+resid", "perp fees", "re-range", "gas+entry"]
for i, C in enumerate(caps):
    r = results[(C, 0.10)]
    vals = [r["fees_earned"], r["funding_net"], r["hedge_residual"],
            -r["perp_fees"], -r["lp_costs"], -(r["gas"] + r["entry_swap"])]
    vals_pct = [v / C * 100 for v in vals]
    bottom_pos = bottom_neg = 0.0
    for v, lbl, color in zip(vals_pct, labels,
                             ["#2a9d8f", "#8ab17d", "#e9c46a", "#f4a261", "#e76f51", "#9c6644"]):
        b = bottom_pos if v >= 0 else bottom_neg
        ax.bar(i, v, bottom=b, color=color, label=lbl if i == 0 else None, width=0.6)
        if v >= 0: bottom_pos += v
        else: bottom_neg += v
    ax.plot(i, r["net_apr_pct"], "k_", markersize=25, markeredgewidth=2)
ax.set_xticks(range(len(caps))); ax.set_xticklabels([f"USD{c}" for c in caps])
ax.axhline(0, color="k", lw=0.8)
ax.set_ylabel("% do capital (365d)")
ax.set_title("Decomposição do retorno (range ±10%) — traço preto = líquido")
ax.legend(fontsize=8, ncol=3)
fig.tight_layout(); fig.savefig(IMG / "cost_breakdown.png", dpi=130); plt.close(fig)

json.dump({f"{c}_{int(w*100)}": {k: v for k, v in r.items() if k != "equity_curve"}
           for (c, w), r in results.items()},
          open(SCRATCH / "backtest_results.json", "w"), indent=1)
json.dump({"rows_a": rows_a, "P0": P0, "qty_short": qty_short,
           "window": [series[0]["date"], series[-1]["date"]],
           "btc_move_pct": (series[-1]["close"]/series[0]["close"]-1)*100,
           "fee_mean": fee_mean, "fund_ann_pct": fund_ann*100},
          open(SCRATCH / "hedge_sim.json", "w"), indent=1)
print(f"\nPNGs salvos em {IMG}")
