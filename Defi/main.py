"""
main.py - Ponto de entrada do Framework de Backtest DeFi.

Centraliza TODA a saída em output/: final_report.csv, dashboard_overview.png e opcionalmente
gráficos individuais. Dashboard unificado: Top 10 ROI + Curvas Equity Top 3 + Tabela Top 5.
"""

import sys
from pathlib import Path
from datetime import datetime

_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec

from config import (
    CANDIDATES_CSV,
    FEE_TIER_DEFAULT,
    INITIAL_CAPITAL,
    OUTPUT_DIR,
    PARAMETER_SWEEP_RANGES_PCT,
)
from src.data_engine import fetch_pair_data
from src.strategy import get_strategy_config
from src.backtester import run_backtest


def _ensure_output_dir() -> Path:
    """Garante que output/ existe; todos os artefatos (CSV, PNG, log) vão estritamente para output/."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR


def _log_message(out: Path, msg: str) -> None:
    """Escreve mensagem no log em output/run_log.txt (opcional)."""
    log_path = out / "run_log.txt"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat()} | {msg}\n")


def _load_candidates() -> pd.DataFrame:
    """Carrega top_candidates.csv ou gera dummy se não existir."""
    try:
        if CANDIDATES_CSV.exists():
            return pd.read_csv(CANDIDATES_CSV)
    except Exception:
        pass
    # Dummy para rodar sem market_scanner
    return pd.DataFrame({
        "PoolID": ["dummy-1", "dummy-2", "dummy-3", "dummy-4", "dummy-5"],
        "Symbol": ["USDC-USDT", "WBTC-WETH", "WSTETH-WETH", "WETH-LINK", "WETH-ARB"],
        "Category": ["STABLE", "CORRELATED", "CORRELATED", "BLUECHIP", "BLUECHIP"],
        "TVL": [3_141_558, 64_165_507, 1_041_508, 5_267_819, 2_214_742],
        "APY": [8.69, 20.94, 3.15, 37.32, 62.48],
        "Yahoo_Ticker_A": ["USDC-USD", "BTC-USD", "WSTETH-USD", "ETH-USD", "ETH-USD"],
        "Yahoo_Ticker_B": ["USDT-USD", "ETH-USD", "ETH-USD", "LINK-USD", "ARB-USD"],
    })


def _run_single(
    symbol: str,
    category: str,
    ticker_a: str,
    ticker_b: str,
    tvl: float,
    apy: float,
    range_pct_override: float | None = None,
) -> dict | None:
    """Executa um único backtest. Retorna dict de resultado ou None em falha."""
    try:
        df = fetch_pair_data(ticker_a, ticker_b)
        if df is None or len(df) < 50:
            return None
        cfg = get_strategy_config(category, range_pct_override=range_pct_override)
        res = run_backtest(
            df,
            cfg,
            initial_capital=INITIAL_CAPITAL,
            tvl_usd=tvl,
            apy_pct=apy,
            pool_fee=cfg.fee_tier,
        )
        if res["status"] != "Sucesso":
            return None
        res["symbol"] = symbol
        res["category"] = category
        res["range_pct_override"] = range_pct_override
        return res
    except Exception:
        return None


def main() -> None:
    print("=== Framework de Backtest DeFi | Executor em Massa ===\n")
    out = _ensure_output_dir()

    df_cand = _load_candidates()
    if df_cand.empty:
        print("Nenhum candidato carregado. Abortando.")
        sys.exit(1)
    print(f"Candidatos carregados: {len(df_cand)}")

    all_results: list[dict] = []
    # Chave: "Symbol_Range" (ex: "WETH-LINK_default", "WETH-LINK_range_10pct") -> pd.Series (equity)
    equity_curves: dict[str, pd.Series] = {}

    def _curve_key(sym: str, range_label: str) -> str:
        return f"{sym}_{range_label}"

    for idx, row in df_cand.iterrows():
        symbol = str(row.get("Symbol", ""))
        category = str(row.get("Category", ""))
        ticker_a = str(row.get("Yahoo_Ticker_A", "")).strip()
        ticker_b = str(row.get("Yahoo_Ticker_B", "")).strip()
        tvl = float(row.get("TVL", 0))
        apy = float(row.get("APY", 0))

        # 1) Backtest com range padrão da categoria
        print(f"  [{idx+1}/{len(df_cand)}] {symbol} ({category}) ... ", end="", flush=True)
        res = _run_single(symbol, category, ticker_a, ticker_b, tvl, apy, range_pct_override=None)
        if res:
            res["range_label"] = "default"
            all_results.append(res)
            if res.get("equity_curve") is not None and len(res["equity_curve"]) > 0:
                equity_curves[_curve_key(symbol, "default")] = res["equity_curve"].copy()
            print(f"ROI {res['roi_pct']:.2f}% | DD {res['max_dd_pct']:.2f}% | Sharpe {res['sharpe_simplified']:.2f}")
        else:
            print("Falha (dados ou erro).")

        # 2) Parameter Sweep: pares voláteis (BLUECHIP/VOLATILE) com múltiplos ranges
        if category.upper() in ("BLUECHIP", "VOLATILE"):
            for rpct in PARAMETER_SWEEP_RANGES_PCT:
                res_sweep = _run_single(symbol, category, ticker_a, ticker_b, tvl, apy, range_pct_override=rpct)
                if res_sweep:
                    rl = f"range_{rpct*100:.0f}pct"
                    res_sweep["range_label"] = rl
                    all_results.append(res_sweep)
                    if res_sweep.get("equity_curve") is not None and len(res_sweep["equity_curve"]) > 0:
                        equity_curves[_curve_key(symbol, rl)] = res_sweep["equity_curve"].copy()
                    print(f"       sweep range {rpct*100:.0f}% -> ROI {res_sweep['roi_pct']:.2f}%")

    if not all_results:
        print("\nNenhum backtest com sucesso. Abortando relatório.")
        sys.exit(1)

    # --- Relatório consolidado: ordenado por ROI decrescente, salvo em output/ ---
    report_rows = []
    for r in all_results:
        report_rows.append({
            "Symbol": r["symbol"],
            "Category": r["category"],
            "Range": r.get("range_label", "default"),
            "ROI_Pct": round(r["roi_pct"], 2),
            "Max_DD_Pct": round(r["max_dd_pct"], 2),
            "Num_Rebalances": r["num_rebalances"],
            "Sharpe_Simplified": round(r["sharpe_simplified"], 4) if not np.isnan(r["sharpe_simplified"]) else None,
            "Status": r["status"],
        })
    report_df = pd.DataFrame(report_rows)
    report_df = report_df.sort_values("ROI_Pct", ascending=False).reset_index(drop=True)
    report_path = out / "final_report.csv"
    report_df.to_csv(report_path, index=False)
    _log_message(out, f"Relatório salvo: {report_path} ({len(report_df)} linhas)")
    print(f"\nRelatório salvo: {report_path} (ordenado por ROI decrescente)")

    success = report_df[report_df["Status"] == "Sucesso"].copy()
    success["ROI_Pct"] = pd.to_numeric(success["ROI_Pct"], errors="coerce").fillna(0)
    top10 = success.nlargest(10, "ROI_Pct").copy()
    best_three = success.nlargest(3, "ROI_Pct").copy()
    top5_table = success.nlargest(5, "ROI_Pct").copy()

    def _range_display(r: str) -> str:
        if r == "default":
            return "default"
        if isinstance(r, str) and r.startswith("range_") and r.endswith("pct"):
            return r.replace("range_", "").replace("pct", "%")
        return str(r)

    for _df in [top10, best_three, top5_table]:
        if not _df.empty:
            _df["Label"] = _df.apply(lambda r: f"{r['Symbol']} ({_range_display(r['Range'])})", axis=1)

    # --- Dashboard unificado (prioridade): uma única imagem com gridspec ---
    fig = plt.figure(figsize=(14, 10))
    gs = fig.add_gridspec(2, 2, width_ratios=[1, 1], height_ratios=[1.2, 0.7], hspace=0.35, wspace=0.3)

    # Painel esquerdo: Top 10 ROI (barras horizontais com Label e % na barra)
    ax_bar = fig.add_subplot(gs[:, 0])
    if not top10.empty:
        n_bars = len(top10)
        y_pos = np.arange(n_bars)
        rois = top10["ROI_Pct"].values
        colors = ["#2ecc71" if x >= 0 else "#e74c3c" for x in rois]
        bars = ax_bar.barh(y_pos, rois, color=colors, edgecolor="gray", linewidth=0.5, height=0.7)
        ax_bar.set_yticks(y_pos)
        ax_bar.set_yticklabels(top10["Label"].tolist(), fontsize=9)
        ax_bar.set_xlabel("ROI (%)", fontsize=10)
        ax_bar.set_ylabel("Par (Range)", fontsize=10)
        ax_bar.set_title("Top 10 ROI", fontsize=11, fontweight="bold")
        ax_bar.axvline(0, color="black", linewidth=1, linestyle="-")
        ax_bar.grid(axis="x", alpha=0.4, linestyle="--")
        for bar, val in zip(bars, rois):
            x_pos = val + (1.2 if val >= 0 else -1.2)
            ha = "left" if val >= 0 else "right"
            ax_bar.text(x_pos, bar.get_y() + bar.get_height() / 2, f"{val:.2f}%", ha=ha, va="center", fontsize=8)
    ax_bar.spines["top"].set_visible(False)
    ax_bar.spines["right"].set_visible(False)

    # Painel direito superior: Curvas de equity Top 3 (normalizadas em %, mesmo eixo)
    ax_equity = fig.add_subplot(gs[0, 1])
    colors_equity = ["#3498db", "#e67e22", "#9b59b6"]
    for i, (_, r) in enumerate(best_three.iterrows()):
        key = _curve_key(r["Symbol"], r["Range"])
        curve = equity_curves.get(key)
        if curve is not None and len(curve) > 0:
            base = float(curve.iloc[0])
            if base <= 0:
                base = 1.0
            curve_norm_pct = (curve / base * 100.0).values
            x_axis = np.arange(len(curve_norm_pct))
            ax_equity.plot(x_axis, curve_norm_pct, color=colors_equity[i % 3], linewidth=1.2, alpha=0.9, label=r["Label"])
    ax_equity.axhline(100, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
    ax_equity.set_xlabel("Tempo (horas)", fontsize=10)
    ax_equity.set_ylabel("Equity (%)", fontsize=10)
    ax_equity.set_title("Curvas de Equity — Top 3 (normalizadas base 100)", fontsize=11, fontweight="bold")
    ax_equity.legend(loc="upper right", fontsize=8)
    ax_equity.grid(True, alpha=0.3, linestyle="--")
    ax_equity.spines["top"].set_visible(False)
    ax_equity.spines["right"].set_visible(False)

    # Painel direito inferior: Tabela Top 5 (Symbol, Range, ROI, MaxDD, Sharpe)
    ax_table = fig.add_subplot(gs[1, 1])
    ax_table.axis("off")
    ax_table.set_title("Top 5 — Métricas", fontsize=11, fontweight="bold")
    if not top5_table.empty:
        sharpe_vals = []
        for _, r in top5_table.iterrows():
            s = r.get("Sharpe_Simplified")
            sharpe_vals.append(f"{float(s):.2f}" if pd.notna(s) and s is not None else "—")
        header = "Symbol          | Range   | ROI (%) | MaxDD (%) | Sharpe\n"
        header += "-" * 55 + "\n"
        rows = []
        for i, (_, r) in enumerate(top5_table.iterrows()):
            rows.append(f"{r['Symbol']:<15} | {_range_display(r['Range']):<7} | {r['ROI_Pct']:>7.2f} | {r['Max_DD_Pct']:>9.2f} | {sharpe_vals[i]:>6}")
        table_text = header + "\n".join(rows)
        ax_table.text(0.05, 0.95, table_text, transform=ax_table.transAxes, fontsize=9, verticalalignment="top", fontfamily="monospace")

    fig.suptitle("Framework Backtest DeFi — Resumo Visual", fontsize=13, fontweight="bold", y=1.02)
    dashboard_path = out / "dashboard_overview.png"
    fig.savefig(dashboard_path, dpi=150, bbox_inches="tight")
    plt.close()
    _log_message(out, f"Dashboard salvo: {dashboard_path}")
    print(f"Dashboard unificado: {dashboard_path}")

    # --- Gráficos individuais (opcional, para detalhe) ---
    if not top10.empty:
        fig2, ax2 = plt.subplots(figsize=(10, max(5, len(top10) * 0.5)))
        y_pos = np.arange(len(top10))
        rois = top10["ROI_Pct"].values
        colors = ["#2ecc71" if x >= 0 else "#e74c3c" for x in rois]
        bars = ax2.barh(y_pos, rois, color=colors, edgecolor="gray", linewidth=0.5, height=0.7)
        ax2.set_yticks(y_pos)
        ax2.set_yticklabels(top10["Label"].tolist(), fontsize=10)
        ax2.set_xlabel("ROI (%)", fontsize=11)
        ax2.set_ylabel("Par (Range)", fontsize=11)
        ax2.set_title("Top 10 ROIs — Framework Backtest DeFi", fontsize=12, fontweight="bold")
        ax2.axvline(0, color="black", linewidth=1, linestyle="-")
        ax2.grid(axis="x", alpha=0.4, linestyle="--")
        for bar, val in zip(bars, rois):
            x_pos = val + (1.5 if val >= 0 else -1.5)
            ha = "left" if val >= 0 else "right"
            ax2.text(x_pos, bar.get_y() + bar.get_height() / 2, f"{val:.2f}%", ha=ha, va="center", fontsize=9)
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)
        fig2.tight_layout()
        fig2.savefig(out / "top10_roi.png", dpi=150, bbox_inches="tight")
        plt.close()

    if not best_three.empty:
        fig3, axes = plt.subplots(min(3, len(best_three)), 1, figsize=(12, 4 * min(3, len(best_three))), sharex=True)
        if len(best_three) == 1:
            axes = [axes]
        for i, (_, r) in enumerate(best_three.iterrows()):
            key = _curve_key(r["Symbol"], r["Range"])
            curve = equity_curves.get(key)
            if curve is not None and len(curve) > 0:
                base = float(curve.iloc[0]) or 1.0
                curve_norm = (curve / base * 100.0).values
                x_axis = np.arange(len(curve_norm))
                axes[i].plot(x_axis, curve_norm, color="#3498db", linewidth=1.2, alpha=0.9)
                axes[i].axhline(100, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
                axes[i].set_ylabel("Equity (%)", fontsize=10)
                axes[i].set_xlabel("Tempo (horas)", fontsize=10)
                axes[i].set_title(f"{r['Label']} | ROI {r['ROI_Pct']:.2f}% | DD {r['Max_DD_Pct']:.2f}%", fontsize=10)
                axes[i].grid(True, alpha=0.3, linestyle="--")
                y_min = max(0, np.nanmin(curve_norm) - 2) if len(curve_norm) else 0
                axes[i].set_ylim(bottom=y_min)
            axes[i].spines["top"].set_visible(False)
            axes[i].spines["right"].set_visible(False)
        fig3.suptitle("Curvas de Equity — Top 3 (base 100)", fontsize=12, fontweight="bold")
        fig3.tight_layout()
        fig3.savefig(out / "equity_top3.png", dpi=150, bbox_inches="tight")
        plt.close()

    _log_message(out, "Execução concluída.")
    print("\nTodos os artefatos em: output/")
    print("  - final_report.csv (ordenado por ROI)")
    print("  - dashboard_overview.png (resumo visual completo)")
    print("  - top10_roi.png, equity_top3.png (opcional)")
    print("  - run_log.txt (log da execução)")
    print("\nConcluído.")


if __name__ == "__main__":
    main()
