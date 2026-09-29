"""
Portfolio analysis 2026-05-25:
- Carrega todos os genomas validados (BTC, ETH, SOL) com critérios
  WFM stability>1.5 (≥2/3 grids), MC degradation<30%, SPP robustness>60%.
- Roda backtest historico (cache, mesmo periodo) por genoma.
- Calcula retornos esperados, correlation matrix, métricas agregadas do portfólio.
- Salva JSON consolidado.

Roda SEQUENCIAL (single-process) para não brigar com a evolução em curso.
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Lazy imports — só depois de sys.path
from backend.evolution.core.genome import StrategyGenome  # noqa: E402
from backend.api.routes.backtest import _backtest_single_genome, _genome_from_dict  # noqa: E402
from backend.core.data.central import get_klines_central  # noqa: E402

# ── Config ─────────────────────────────────────────────────────────────────────

BACKTEST_DAYS = 30
TIMEFRAME = "5m"            # mesma TF que os robôs estão rodando (timeframe_idx=0/1)
CAPITAL = 10000.0
POSITION_SIZE = 100.0       # percent base
WFM_MIN_STABILITY = 1.5
MC_MAX_DEGRADATION_PCT = 30.0
SPP_MIN_ROBUSTNESS = 0.60

# JSONs validados (post_validation) — atualizar conforme novos arrivem.
JSON_FILES = [
    ROOT / "results" / "genomes_btc_a0eb350f_1779339816.json",
    ROOT / "results" / "genomes_eth_06378c01_1779647328.json",
    # SOL adicionado dinamicamente abaixo
]

OUTPUT_JSON = ROOT / "results" / "portfolio_analysis_20260525.json"
BT_CACHE_JSON = ROOT / "results" / "_portfolio_bt_cache_20260525.json"


# ── Helpers ────────────────────────────────────────────────────────────────────

def discover_sol_json() -> Path | None:
    """Procura o último JSON SOL post_validation."""
    cands = sorted(
        (ROOT / "results").glob("genomes_sol_*.json"),
        key=lambda p: p.stat().st_mtime, reverse=True,
    )
    for p in cands:
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if d.get("save_stage") == "post_validation" and d.get("validation", {}).get("status") == "done":
            return p
    return None


def passes_criteria(vr: dict) -> tuple[bool, list[str]]:
    """Verifica WFM/MC/SPP. Retorna (pass, lista_motivos_falha)."""
    reasons = []

    wf = vr.get("wf_matrix") or {}
    grid = wf.get("grid") or {}
    # ≥2/3 grids com stability_ratio individual > 1.5: não temos por grid, usa global
    if not wf.get("passes", False) or (wf.get("stability_ratio") or 0) < WFM_MIN_STABILITY:
        reasons.append(f"WFM fail (passes={wf.get('passes')}, sr={wf.get('stability_ratio')})")

    mc = vr.get("mc_execution") or {}
    degr = mc.get("degradation_pct")
    if degr is None or degr > MC_MAX_DEGRADATION_PCT or not mc.get("passes", False):
        reasons.append(f"MC fail (passes={mc.get('passes')}, degr={degr})")

    spp = vr.get("spp") or {}
    rob = spp.get("robustness_score")
    if rob is None or rob < SPP_MIN_ROBUSTNESS or not spp.get("passes", False):
        reasons.append(f"SPP fail (passes={spp.get('passes')}, rob={rob})")

    return (len(reasons) == 0, reasons)


def load_eligible_genomes(json_paths: list[Path]) -> list[dict]:
    """Devolve lista de {symbol, evo_task_id, genome_id, rank, genome_dict, metrics, val}."""
    out = []
    for jp in json_paths:
        if not jp or not jp.exists():
            print(f"  [skip] {jp} ausente")
            continue
        d = json.loads(jp.read_text())
        sym = d["symbol"]
        evo_short = d["evo_task_id"][:8]
        if d.get("save_stage") != "post_validation":
            print(f"  [skip] {jp.name}: save_stage={d.get('save_stage')}")
            continue
        v = d.get("validation") or {}
        if v.get("status") != "done":
            print(f"  [skip] {jp.name}: validation.status={v.get('status')}")
            continue
        # Indexar resultados por genome_id
        vr_by_id = {r["genome_id"]: r for r in (v.get("results") or [])}
        for rank, g in enumerate(d["top_genomes"], start=1):
            gid = g["genome_id"]
            vr = vr_by_id.get(gid)
            if not vr:
                print(f"  [skip] {sym} {gid[:8]}: sem entry em validation.results")
                continue
            ok, reasons = passes_criteria(vr)
            if not ok:
                print(f"  [reject] {sym} top{rank} {gid[:8]}: {'; '.join(reasons)}")
                continue
            out.append({
                "symbol": sym,
                "evo_task_id_short": evo_short,
                "genome_id": gid,
                "genome_short": gid[:8],
                "rank": rank,
                "genome_dict": g["genome"],
                "metrics_backtest": {
                    "fitness": g.get("fitness"),
                    "sharpe": g.get("sharpe"),
                    "sortino": g.get("sortino"),
                    "n_trades": g.get("n_trades"),
                    "max_drawdown": g.get("max_drawdown"),
                    "win_rate": g.get("win_rate"),
                    "profit_factor": g.get("profit_factor"),
                    "dsr": g.get("dsr"),
                },
                "validation_summary": {
                    "wfm_stability": vr["wf_matrix"].get("stability_ratio"),
                    "mc_degradation_pct": vr["mc_execution"].get("degradation_pct"),
                    "spp_robustness": vr["spp"].get("robustness_score"),
                },
            })
            print(f"  [accept] {sym} top{rank} {gid[:8]}: sortino={g.get('sortino'):.2f} dsr={g.get('dsr')}")
    return out


async def run_backtests(eligible: list[dict]) -> dict[str, dict]:
    """Para cada elegível, roda backtest e devolve dict genome_short -> resultado."""
    # 1. Carrega dados ONCE por symbol (cache).
    syms = sorted({g["symbol"] for g in eligible})
    print(f"\n== Carregando klines {TIMEFRAME} {BACKTEST_DAYS}d para {syms} ==")
    dfs = {}
    for s in syms:
        df = await get_klines_central(s, TIMEFRAME, BACKTEST_DAYS, ensure_download=False)
        if df is None or df.empty:
            print(f"  [warn] {s}: cache vazio, tentando download...")
            df = await get_klines_central(s, TIMEFRAME, BACKTEST_DAYS, ensure_download=True)
        if df is None or df.empty:
            print(f"  [skip] {s}: sem dados")
            continue
        dfs[s] = df
        print(f"  {s}: {len(df)} candles, {df.index[0]} → {df.index[-1]}")

    # 2. Rodar backtest sequencial (1 por vez — não brigar com evol em CPU).
    results = {}
    for g in eligible:
        sym = g["symbol"]
        if sym not in dfs:
            continue
        gid_short = g["genome_short"]
        print(f"\n-- Backtest {sym} {gid_short} --")
        try:
            genome = _genome_from_dict(g["genome_dict"])
            r = _backtest_single_genome(
                genome=genome, df=dfs[sym].copy(),
                capital=CAPITAL, position_size=POSITION_SIZE, timeframe=TIMEFRAME,
            )
            ec = r.get("equity_curve", [])
            tr = r.get("trades", [])
            print(f"   trades={len(tr)} final_cap=${r.get('capital_final', 0):.2f}  "
                  f"equity_pts={len(ec)}")
            results[g["genome_id"]] = {
                "symbol": sym,
                "equity_curve": ec,
                "trades_count": len(tr),
                "capital_final": r.get("capital_final"),
                "total_pnl": r.get("capital_final", 0) - CAPITAL,
                "total_pnl_pct": (r.get("capital_final", 0) - CAPITAL) / CAPITAL * 100,
            }
        except Exception as e:
            print(f"   [error] {e}")
            results[g["genome_id"]] = {"error": str(e), "symbol": sym}
    return results


def build_returns_matrix(bt_results: dict[str, dict], resample_freq: str = "1H") -> tuple[pd.DataFrame, list[str]]:
    """Equity curves só contêm pontos de trade. Re-amostra cada uma em grade
    comum (default 1h), forward-fill entre trades, e calcula log-returns para
    correlação entre bots."""
    eqs = {}
    for gid, r in bt_results.items():
        ec = r.get("equity_curve") or []
        if not ec or len(ec) < 2:
            continue
        df = pd.DataFrame(ec)
        df["ts"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df = df.set_index("ts").sort_index()
        eqs[gid] = df["equity"]
    if not eqs:
        return pd.DataFrame(), []

    # Janela comum: intersecção dos extremos
    start = max(s.index.min() for s in eqs.values())
    end = min(s.index.max() for s in eqs.values())
    if start >= end:
        return pd.DataFrame(), []
    grid = pd.date_range(start=start, end=end, freq=resample_freq, tz="UTC")

    aligned = {}
    for gid, eq in eqs.items():
        # Forward-fill: entre trades equity é constante = último valor conhecido
        reindexed = eq.reindex(eq.index.union(grid)).sort_index().ffill().reindex(grid).ffill().bfill()
        aligned[gid] = np.log(reindexed / reindexed.shift(1))
    out = pd.concat(aligned, axis=1).dropna(how="any")
    return out, list(aligned.keys())


def portfolio_metrics(returns: pd.DataFrame, weights: np.ndarray) -> dict:
    """Sharpe, vol, DD esperado e diversification ratio do portfólio."""
    # Frequência: 5m → 252*24*12 = 72576 períodos/ano (para anualização)
    if returns.empty:
        return {}
    # Limpa: usa só timestamps onde todo mundo tem dado
    R = returns.dropna(how="any")
    if R.empty or len(R) < 2:
        return {"note": "insuficientes pontos alinhados"}
    n_per_year = 252 * 24       # bars 1h (resample_freq da matriz)
    port_ret = R.values @ weights
    mean_p = float(np.mean(port_ret))
    std_p = float(np.std(port_ret, ddof=1))
    sharpe_p = (mean_p / std_p) * np.sqrt(n_per_year) if std_p > 1e-12 else 0.0
    annual_ret = mean_p * n_per_year
    # DD da equity portfolio
    eq = np.cumprod(1 + port_ret)
    peak = np.maximum.accumulate(eq)
    dd = (peak - eq) / peak
    max_dd_pct = float(dd.max() * 100) if len(dd) else 0.0
    # Per-bot sharpe
    bot_means = R.mean(axis=0).values
    bot_stds = R.std(axis=0, ddof=1).values
    bot_sharpes = np.where(bot_stds > 1e-12, (bot_means / bot_stds) * np.sqrt(n_per_year), 0.0)
    w_avg_sharpe = float(np.dot(weights, bot_sharpes))
    div_ratio = float(sharpe_p / w_avg_sharpe) if abs(w_avg_sharpe) > 1e-12 else None

    # Per-bot stats individuais (annualizados na grade 1h)
    bot_annual_ret = bot_means * n_per_year
    bot_annual_vol = bot_stds * np.sqrt(n_per_year)
    # Per-bot DD realizado
    bot_dd = {}
    for i, col in enumerate(R.columns):
        bot_eq = np.cumprod(1 + R.iloc[:, i].values)
        bot_peak = np.maximum.accumulate(bot_eq)
        bot_dd[col] = float(((bot_peak - bot_eq) / bot_peak).max() * 100)

    return {
        "n_points": int(len(R)),
        "annual_return_pct": round(annual_ret * 100, 4),
        "annual_vol_pct": round(std_p * np.sqrt(n_per_year) * 100, 4),
        "sharpe_portfolio": round(sharpe_p, 4),
        "weighted_avg_sharpe": round(w_avg_sharpe, 4),
        "diversification_ratio": round(div_ratio, 4) if div_ratio is not None else None,
        "max_dd_pct_realized": round(max_dd_pct, 4),
        "per_bot_annual_return_pct": {
            R.columns[i]: round(float(bot_annual_ret[i] * 100), 4) for i in range(len(R.columns))
        },
        "per_bot_annual_vol_pct": {
            R.columns[i]: round(float(bot_annual_vol[i] * 100), 4) for i in range(len(R.columns))
        },
        "per_bot_sharpe_1h_annualized": {
            R.columns[i]: round(float(bot_sharpes[i]), 4) for i in range(len(R.columns))
        },
        "per_bot_max_dd_pct_realized": {
            c: round(v, 4) for c, v in bot_dd.items()
        },
    }


def concentration_comparison(port_metrics: dict) -> dict:
    """Compara distribuir capital em N bots vs colocar tudo num só.

    Para cada single-bot scenario: ret anual, vol, Sharpe, DD vem dos per-bot
    stats do port_metrics. Distribuído usa as métricas agregadas do portfólio.
    """
    if not port_metrics or "per_bot_annual_return_pct" not in port_metrics:
        return {}
    rets = port_metrics.get("per_bot_annual_return_pct", {})
    sharpes = port_metrics.get("per_bot_sharpe_1h_annualized", {})
    dds = port_metrics.get("per_bot_max_dd_pct_realized", {})
    vol_pct = port_metrics.get("per_bot_annual_vol_pct", {})

    single_scenarios = [
        {
            "scenario": f"100% em {bot}",
            "annual_return_pct": rets.get(bot),
            "annual_vol_pct": vol_pct.get(bot),
            "sharpe": sharpes.get(bot),
            "max_dd_pct": dds.get(bot),
        }
        for bot in rets.keys()
    ]
    distributed = {
        "scenario": "distribuído (igual peso 5 bots)",
        "annual_return_pct": port_metrics["annual_return_pct"],
        "annual_vol_pct": port_metrics["annual_vol_pct"],
        "sharpe": port_metrics["sharpe_portfolio"],
        "max_dd_pct": port_metrics["max_dd_pct_realized"],
    }
    # Single-best por Sharpe
    if single_scenarios:
        single_best = max(single_scenarios, key=lambda x: x["sharpe"] if x["sharpe"] is not None else -1e18)
        # Sharpe lift = sharpe_distribuído / sharpe_single_best
        sb_sh = single_best["sharpe"] or 0
        sharpe_lift = (distributed["sharpe"] / sb_sh) if abs(sb_sh) > 1e-12 else None
        dd_reduction = (single_best["max_dd_pct"] - distributed["max_dd_pct"]) if single_best["max_dd_pct"] else None
    else:
        single_best = None; sharpe_lift = None; dd_reduction = None
    return {
        "single_bot_scenarios": single_scenarios,
        "distributed": distributed,
        "single_best": single_best,
        "lift_vs_single_best": {
            "sharpe_ratio": round(sharpe_lift, 4) if sharpe_lift is not None else None,
            "dd_reduction_pp": round(dd_reduction, 4) if dd_reduction is not None else None,
        },
    }


async def main():
    print("=== Portfolio Analysis 2026-05-25 ===\n")
    # 1. Filtrar genomas elegíveis
    # Felipe 2026-05-25: análise restrita aos 5 robôs existentes (BTC×3 + ETH×2).
    # SOL excluído mesmo com JSON pós-validation disponível.
    paths = list(JSON_FILES)
    print("== Restrito a BTC+ETH (SOL excluído por decisão Felipe) ==")

    print("\n== Aplicando criterios WFM/MC/SPP ==")
    eligible = load_eligible_genomes(paths)
    print(f"\nTotal elegiveis: {len(eligible)}")
    if not eligible:
        print("Nenhum genoma elegivel — abortando.")
        return

    # 2. Backtests (com cache de equity_curves para iterações rápidas)
    cache_keys = sorted(g["genome_id"] for g in eligible)
    if BT_CACHE_JSON.exists():
        try:
            cached = json.loads(BT_CACHE_JSON.read_text())
            if sorted(cached.keys()) == cache_keys:
                print(f"\n== Cache de backtests encontrado ({BT_CACHE_JSON.name}) — reusando ==")
                bt = cached
            else:
                print("\n== Cache stale (set de genomas mudou) — re-rodando backtests ==")
                bt = await run_backtests(eligible)
                BT_CACHE_JSON.write_text(json.dumps(bt, default=str))
        except Exception as e:
            print(f"  [warn] cache load fail: {e} — re-rodando")
            bt = await run_backtests(eligible)
            BT_CACHE_JSON.write_text(json.dumps(bt, default=str))
    else:
        bt = await run_backtests(eligible)
        BT_CACHE_JSON.write_text(json.dumps(bt, default=str))

    # 3. Returns matrix + correlation
    print("\n== Construindo matriz de retornos ==")
    returns, gids = build_returns_matrix(bt)
    if returns.empty:
        print("Nenhuma equity curve — sem correlação.")
        corr_dict = {}
        metrics = {}
    else:
        # Renomeia colunas para "SYM_short"
        col_label = {gid: next(
            f"{g['symbol'][:3]}_{g['genome_short']}_top{g['rank']}"
            for g in eligible if g["genome_id"] == gid
        ) for gid in gids}
        returns = returns.rename(columns=col_label)
        print(f"  pontos alinhados: {len(returns.dropna())}, bots: {len(returns.columns)}")
        corr = returns.dropna().corr()
        print("\n== Matriz de correlação ==")
        print(corr.round(3).to_string())
        corr_dict = {c: {r: float(corr.loc[c, r]) for r in corr.columns} for c in corr.columns}

        # 4. Métricas agregadas (igual peso)
        n = len(returns.columns)
        weights = np.ones(n) / n
        metrics = portfolio_metrics(returns, weights)
        print("\n== Métricas agregadas (capital igual em cada bot) ==")
        for k, v in metrics.items():
            if not isinstance(v, dict):
                print(f"  {k}: {v}")

    # 5. Comparação distribuído vs concentrado
    concentration = concentration_comparison(metrics) if metrics else {}
    if concentration:
        print("\n== Concentrado vs Distribuído ==")
        print(f"  distribuído  (5 bots): annual={concentration['distributed']['annual_return_pct']:.2f}% "
              f"sharpe={concentration['distributed']['sharpe']:.2f} maxDD={concentration['distributed']['max_dd_pct']:.2f}%")
        if concentration.get("single_best"):
            sb = concentration["single_best"]
            print(f"  single best ({sb['scenario']}): annual={sb['annual_return_pct']:.2f}% "
                  f"sharpe={sb['sharpe']:.2f} maxDD={sb['max_dd_pct']:.2f}%")
            print(f"  lift sharpe: {concentration['lift_vs_single_best']['sharpe_ratio']}, "
                  f"DD reduction: {concentration['lift_vs_single_best']['dd_reduction_pp']} pp")

    # 6. Salva JSON
    out = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {
            "backtest_days": BACKTEST_DAYS, "timeframe": TIMEFRAME,
            "capital_per_bot": CAPITAL, "position_size_pct": POSITION_SIZE,
            "criteria": {
                "wfm_min_stability": WFM_MIN_STABILITY,
                "mc_max_degradation_pct": MC_MAX_DEGRADATION_PCT,
                "spp_min_robustness": SPP_MIN_ROBUSTNESS,
            },
        },
        "eligible_count": len(eligible),
        "bots": [
            {
                "name": f"{g['symbol'][:3]}_{g['evo_task_id_short']}_top{g['rank']}",
                "symbol": g["symbol"],
                "genome_id": g["genome_id"],
                "rank": g["rank"],
                "metrics_backtest_original": g["metrics_backtest"],
                "validation": g["validation_summary"],
                "live_backtest": {
                    "trades": bt.get(g["genome_id"], {}).get("trades_count"),
                    "capital_final": bt.get(g["genome_id"], {}).get("capital_final"),
                    "total_pnl_pct": bt.get(g["genome_id"], {}).get("total_pnl_pct"),
                },
            }
            for g in eligible
        ],
        "correlation_matrix": corr_dict,
        "portfolio_metrics": metrics,
        "concentration_vs_distributed": concentration,
    }
    OUTPUT_JSON.write_text(json.dumps(out, indent=2, default=str))
    print(f"\n== Salvo: {OUTPUT_JSON} ==")


if __name__ == "__main__":
    asyncio.run(main())
