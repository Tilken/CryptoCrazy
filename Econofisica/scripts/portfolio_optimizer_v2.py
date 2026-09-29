"""Portfolio optimizer v2 (Felipe 2026-05-26).

Combina genomas v1 que passaram Reality Check + v2 que passaram CPCV-alt
(overall_passes=True). Computa Markowitz max-Sharpe + risk parity.

Sem dependência de scipy.optimize: usa coordinate-descent simples bounded.
Sem equity curves históricos (não persistidos nos JSONs); correlação é
proxy por symbol pair — documentar limitação no relatório.

Output: results/portfolio_optimizer_20260526.json
"""
from __future__ import annotations

import glob
import json
import logging
import sys
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
BACKUPS = RESULTS / "backups" / "pre_cleanslate_20260525"
OUT_PATH = RESULTS / "portfolio_optimizer_20260526.json"

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("optimizer")

CAPITAL_TOTAL = 50_000.0
MIN_ALLOC_USD = 1_000.0
MAX_ALLOC_PCT = 0.25
MAX_PER_SYMBOL_PCT = 0.40

# v1 RC-pass list (do relatório anterior)
V1_RC_PASS = {
    "03377c0b": {"label": "BTC_top1_v1", "p_value": 0.012, "symbol": "BTCUSDT"},
    "0436fafe": {"label": "BTC_top2_v1", "p_value": 0.002, "symbol": "BTCUSDT"},
    "fcc245db": {"label": "ETH_top1_v1", "p_value": 0.048, "symbol": "ETHUSDT"},
}

# Correlação proxy 2026 — crypto majors. Documentada como assumption.
# Valores aproximados de janela 365d 4h returns (BTC anchor).
PROXY_CORR_SAME = 0.92      # mesmo symbol, genomas diferentes (lógica similar)
PROXY_CORR_BTC_ETH = 0.78
PROXY_CORR_BTC_SOL = 0.70
PROXY_CORR_BTC_BNB = 0.74
PROXY_CORR_BTC_XRP = 0.55
PROXY_CORR_BTC_ADA = 0.62
PROXY_CORR_ETH_SOL = 0.72
PROXY_CORR_ETH_BNB = 0.71
PROXY_CORR_ETH_XRP = 0.50
PROXY_CORR_ETH_ADA = 0.60
PROXY_CORR_SOL_BNB = 0.68
PROXY_CORR_SOL_XRP = 0.52
PROXY_CORR_SOL_ADA = 0.62
PROXY_CORR_BNB_XRP = 0.55
PROXY_CORR_BNB_ADA = 0.58
PROXY_CORR_XRP_ADA = 0.65


def _pair_corr(s1: str, s2: str) -> float:
    if s1 == s2:
        return PROXY_CORR_SAME
    pair = tuple(sorted([s1.replace("USDT", ""), s2.replace("USDT", "")]))
    pair_str = "-".join(pair)
    table = {
        "BTC-ETH": PROXY_CORR_BTC_ETH, "BTC-SOL": PROXY_CORR_BTC_SOL,
        "BNB-BTC": PROXY_CORR_BTC_BNB, "BTC-XRP": PROXY_CORR_BTC_XRP,
        "ADA-BTC": PROXY_CORR_BTC_ADA, "ETH-SOL": PROXY_CORR_ETH_SOL,
        "BNB-ETH": PROXY_CORR_ETH_BNB, "ETH-XRP": PROXY_CORR_ETH_XRP,
        "ADA-ETH": PROXY_CORR_ETH_ADA, "BNB-SOL": PROXY_CORR_SOL_BNB,
        "SOL-XRP": PROXY_CORR_SOL_XRP, "ADA-SOL": PROXY_CORR_SOL_ADA,
        "BNB-XRP": PROXY_CORR_BNB_XRP, "ADA-BNB": PROXY_CORR_BNB_ADA,
        "ADA-XRP": PROXY_CORR_XRP_ADA,
    }
    return table.get(pair_str, 0.60)


@dataclass
class Candidate:
    id: str                  # short hash
    label: str
    symbol: str
    source: str              # "v1_rc" | "v2_cpcv"
    sortino: float
    sharpe: float
    n_trades: int
    max_dd_pct: float
    dsr: float
    p_value: Optional[float] = None
    cpcv_pass: Optional[bool] = None
    fitness: Optional[float] = None
    genome_dict: Optional[dict] = None

    def expected_apr(self, period_days: int = 365) -> float:
        """APR estimado: vol_annual × Sharpe (assume risk-free 0)."""
        # Aproximação grosseira: vol from sortino + max_dd
        # Sortino = ER / downside_dev_ann → ER = Sortino × downside_dev
        # downside_dev ≈ max_dd / 2 (heurística)
        # Para usar dado disponível: vol_ann = max_dd / 2.5 (rule of thumb)
        vol_ann = max(self.max_dd_pct / 100.0 / 2.5, 0.05)
        return self.sharpe * vol_ann

    def vol_annual(self) -> float:
        return max(self.max_dd_pct / 100.0 / 2.5, 0.05)


def load_v2_eligible() -> list[Candidate]:
    out = []
    for fn in sorted(glob.glob(str(RESULTS / "genomes_*.json"))):
        name = Path(fn).name
        if "_v1_" in name or "rc_v1" in name or "smoke" in name:
            continue
        if "portfolio_optimizer" in name:
            continue
        try:
            d = json.load(open(fn))
        except Exception as e:
            log.warning(f"skip {name}: {e}")
            continue
        sym = d.get("symbol", "")
        if sym not in ("BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT","ADAUSDT"):
            continue
        val_results = (d.get("validation") or {}).get("results") or []
        top = d.get("top_genomes") or []
        for r in val_results:
            if not r.get("overall_passes"):
                continue
            gid = r.get("genome_id", "")
            tg = next((t for t in top if t.get("genome_id") == gid), None)
            if not tg:
                continue
            out.append(Candidate(
                id=gid[:8] or "unknown",
                label=f"{sym.replace('USDT','')}_v2_{gid[:8]}",
                symbol=sym, source="v2_cpcv",
                sortino=float(tg.get("sortino") or 0),
                sharpe=float(tg.get("sharpe") or 0),
                n_trades=int(tg.get("n_trades") or 0),
                max_dd_pct=float(tg.get("max_drawdown") or 0),
                dsr=float(tg.get("dsr") or 0),
                cpcv_pass=True,
                fitness=float(tg.get("fitness") or 0),
                genome_dict=r.get("genome_dict"),
            ))
    return out


def load_v1_rc_pass() -> list[Candidate]:
    out = []
    for fn in sorted(glob.glob(str(BACKUPS / "genomes_*.json"))):
        try:
            d = json.load(open(fn))
        except Exception:
            continue
        sym = d.get("symbol", "")
        items = d.get("top_genomes") or d.get("genomes") or []
        if not isinstance(items, list):
            continue
        for g in items:
            if not isinstance(g, dict):
                continue
            gid = g.get("genome_id") or g.get("id") or ""
            short = gid[:8]
            if short in V1_RC_PASS:
                meta = V1_RC_PASS[short]
                out.append(Candidate(
                    id=short,
                    label=meta["label"],
                    symbol=meta["symbol"],
                    source="v1_rc",
                    sortino=float(g.get("sortino") or 0),
                    sharpe=float(g.get("sharpe") or 0),
                    n_trades=int(g.get("n_trades") or 0),
                    max_dd_pct=float(g.get("max_drawdown") or 0),
                    dsr=float(g.get("dsr") or 0),
                    p_value=meta["p_value"],
                    fitness=float(g.get("fitness") or 0),
                    genome_dict=g.get("genome"),
                ))
    # dedup by id (keep first)
    seen = set()
    dedup = []
    for c in out:
        if c.id in seen: continue
        seen.add(c.id); dedup.append(c)
    return dedup


def build_corr_matrix(cands: list[Candidate]) -> np.ndarray:
    n = len(cands)
    C = np.ones((n, n))
    for i in range(n):
        for j in range(n):
            if i == j: continue
            # Mesmo symbol mesma "família": corr alta
            C[i, j] = _pair_corr(cands[i].symbol, cands[j].symbol)
            # Mesmo symbol e mesma source (v1 v1 ou v2 v2) é ainda maior
            if cands[i].symbol == cands[j].symbol and cands[i].source == cands[j].source:
                C[i, j] = min(C[i, j] + 0.05, 0.98)
    return C


def covariance_from_corr(corr: np.ndarray, vols: np.ndarray) -> np.ndarray:
    D = np.diag(vols)
    return D @ corr @ D


def portfolio_metrics(w: np.ndarray, mu: np.ndarray, cov: np.ndarray) -> tuple[float, float, float]:
    port_ret = float(w @ mu)
    port_var = float(w @ cov @ w)
    port_vol = float(np.sqrt(max(port_var, 0)))
    sharpe = port_ret / port_vol if port_vol > 1e-12 else 0.0
    return port_ret, port_vol, sharpe


def constraint_project(w: np.ndarray, symbols: list[str],
                       max_w: float, max_per_sym: float) -> np.ndarray:
    """Projeta vetor de pesos sob constraints. Itera clip → renormaliza ate
    convergir, para garantir que o cap por genoma E por symbol sejam ambos
    respeitados pós-normalização."""
    w = np.clip(w, 0.0, max_w)
    by_sym: dict[str, list[int]] = {}
    for i, s in enumerate(symbols):
        by_sym.setdefault(s, []).append(i)
    for _ in range(20):  # convergência tipicamente em <5 iterações
        # 1. Cap por symbol
        for s, idxs in by_sym.items():
            total = sum(w[idx] for idx in idxs)
            if total > max_per_sym:
                scale = max_per_sym / total
                for idx in idxs:
                    w[idx] *= scale
        # 2. Renormaliza pra somar 1 (se possível sem violar caps)
        s = w.sum()
        if s > 0:
            w = w / s
        # 3. Re-clipa caso renormalização tenha excedido o cap individual
        over = w > max_w
        if not over.any():
            break
        w = np.clip(w, 0.0, max_w)
    return w


def optimize_max_sharpe(mu: np.ndarray, cov: np.ndarray, symbols: list[str],
                       max_w: float, max_per_sym: float, n_iter: int = 4000,
                       seed: int = 42) -> tuple[np.ndarray, float]:
    """Random search seeded + coordinate descent local. Sem scipy."""
    rng = np.random.default_rng(seed)
    n = len(mu)
    best_w = np.ones(n) / n
    best_sharpe = portfolio_metrics(best_w, mu, cov)[2]
    for _ in range(n_iter):
        w = rng.dirichlet(np.ones(n) * 0.5)
        w = constraint_project(w, symbols, max_w, max_per_sym)
        _, _, sh = portfolio_metrics(w, mu, cov)
        if sh > best_sharpe:
            best_sharpe = sh; best_w = w
    # Local refinement: pertubação suave
    for _ in range(2000):
        delta = rng.normal(0, 0.02, n)
        w = best_w + delta
        w = np.clip(w, 0, max_w)
        w = constraint_project(w, symbols, max_w, max_per_sym)
        _, _, sh = portfolio_metrics(w, mu, cov)
        if sh > best_sharpe:
            best_sharpe = sh; best_w = w
    return best_w, best_sharpe


def risk_parity_weights(cov: np.ndarray, symbols: list[str],
                       max_w: float, max_per_sym: float, n_iter: int = 1000) -> np.ndarray:
    """Iterative scheme: w_i ∝ 1 / sigma_i (inverse-vol)."""
    vols = np.sqrt(np.diag(cov))
    w = (1.0 / vols)
    w = w / w.sum()
    w = constraint_project(w, symbols, max_w, max_per_sym)
    # Não fazemos full ERC; inverse-vol é uma aproximação rápida + suficiente para baseline
    return w


def diversification_ratio(w: np.ndarray, cov: np.ndarray) -> float:
    """Choueifaty-Coignard: sum(w_i × sigma_i) / sigma_portfolio."""
    vols = np.sqrt(np.diag(cov))
    num = float(w @ vols)
    den = float(np.sqrt(max(w @ cov @ w, 1e-12)))
    return num / den if den > 0 else 1.0


def main():
    cands = load_v1_rc_pass() + load_v2_eligible()
    log.info(f"Candidates: {len(cands)}")
    for c in cands:
        log.info(f"  {c.label} symbol={c.symbol} source={c.source} sortino={c.sortino:.2f} sharpe={c.sharpe:.2f} dd={c.max_dd_pct:.2f}% trades={c.n_trades}")

    if len(cands) < 2:
        log.error("precisamos de >= 2 candidatos para otimizar")
        return

    mu = np.array([c.expected_apr() for c in cands])
    vols = np.array([c.vol_annual() for c in cands])
    symbols = [c.symbol for c in cands]
    corr = build_corr_matrix(cands)
    cov = covariance_from_corr(corr, vols)

    # Markowitz max-Sharpe
    w_maxs, sharpe_maxs = optimize_max_sharpe(
        mu, cov, symbols,
        max_w=MAX_ALLOC_PCT, max_per_sym=MAX_PER_SYMBOL_PCT,
    )
    port_ret_maxs, port_vol_maxs, _ = portfolio_metrics(w_maxs, mu, cov)

    # Risk parity
    w_rp = risk_parity_weights(cov, symbols, MAX_ALLOC_PCT, MAX_PER_SYMBOL_PCT)
    port_ret_rp, port_vol_rp, sharpe_rp = portfolio_metrics(w_rp, mu, cov)

    # Allocations em USD com min_alloc check
    def to_alloc_usd(w, max_per_sym_usd: float, max_per_gen_usd: float):
        amounts = w * CAPITAL_TOTAL
        # Zera quem ficou abaixo do mínimo
        below = amounts < MIN_ALLOC_USD
        if below.all():
            return amounts
        amounts[below] = 0
        # Iterativo: redistribui sobra dentro dos caps por_symbol/por_gen
        for _ in range(10):
            s = amounts.sum()
            if s <= 0: break
            if abs(s - CAPITAL_TOTAL) < 1.0: break
            amounts = amounts * (CAPITAL_TOTAL / s)
            # Re-cap por gen e por symbol
            amounts = np.minimum(amounts, max_per_gen_usd)
            by_sym: dict[str, list[int]] = {}
            for i, sy in enumerate(symbols):
                by_sym.setdefault(sy, []).append(i)
            for sy, idxs in by_sym.items():
                tot = sum(amounts[idx] for idx in idxs)
                if tot > max_per_sym_usd:
                    sc = max_per_sym_usd / tot
                    for idx in idxs:
                        amounts[idx] *= sc
        return amounts

    max_per_sym_usd = CAPITAL_TOTAL * MAX_PER_SYMBOL_PCT
    max_per_gen_usd = CAPITAL_TOTAL * MAX_ALLOC_PCT
    alloc_maxs_usd = to_alloc_usd(w_maxs, max_per_sym_usd, max_per_gen_usd)
    alloc_rp_usd = to_alloc_usd(w_rp, max_per_sym_usd, max_per_gen_usd)

    # Recompute metrics on the post-min-filter weights
    w_maxs_final = alloc_maxs_usd / alloc_maxs_usd.sum() if alloc_maxs_usd.sum() > 0 else w_maxs
    w_rp_final = alloc_rp_usd / alloc_rp_usd.sum() if alloc_rp_usd.sum() > 0 else w_rp

    pr_m, pv_m, ps_m = portfolio_metrics(w_maxs_final, mu, cov)
    pr_r, pv_r, ps_r = portfolio_metrics(w_rp_final, mu, cov)

    out = {
        "timestamp": "2026-05-26T11:30:00+00:00",
        "capital_total_usd": CAPITAL_TOTAL,
        "constraints": {
            "min_alloc_usd": MIN_ALLOC_USD,
            "max_alloc_pct_per_genome": MAX_ALLOC_PCT,
            "max_per_symbol_pct": MAX_PER_SYMBOL_PCT,
        },
        "assumptions": {
            "correlation_source": "proxy_by_symbol_pair (no equity curves persisted in JSONs)",
            "expected_apr_formula": "sharpe × (max_drawdown / 2.5)",
            "vol_annual_formula": "max_drawdown / 2.5",
        },
        "candidates": [
            {**asdict(c), "expected_apr": c.expected_apr(),
             "vol_annual": c.vol_annual(),
             "genome_dict": None,  # poupa espaço
            } for c in cands
        ],
        "n_candidates": len(cands),
        "correlation_matrix": [
            {"label": cands[i].label, "row": [round(float(corr[i, j]), 3) for j in range(len(cands))]}
            for i in range(len(cands))
        ],
        "covariance_matrix_diag_vols": [round(float(v), 4) for v in vols],
        "allocations": {
            "markowitz_max_sharpe": {
                "weights": [round(float(w), 4) for w in w_maxs_final],
                "amounts_usd": [round(float(a), 2) for a in alloc_maxs_usd],
                "expected_apr_pct": round(pr_m * 100, 2),
                "expected_vol_ann_pct": round(pv_m * 100, 2),
                "expected_sharpe": round(ps_m, 3),
                "diversification_ratio": round(diversification_ratio(w_maxs_final, cov), 3),
            },
            "risk_parity_inverse_vol": {
                "weights": [round(float(w), 4) for w in w_rp_final],
                "amounts_usd": [round(float(a), 2) for a in alloc_rp_usd],
                "expected_apr_pct": round(pr_r * 100, 2),
                "expected_vol_ann_pct": round(pv_r * 100, 2),
                "expected_sharpe": round(ps_r, 3),
                "diversification_ratio": round(diversification_ratio(w_rp_final, cov), 3),
            },
        },
        "selected_for_paper_trading": "markowitz_max_sharpe",
        "slots": [
            {
                "candidate_id": cands[i].id,
                "label": cands[i].label,
                "symbol": cands[i].symbol,
                "source": cands[i].source,
                "amount_usd": round(float(alloc_maxs_usd[i]), 2),
                "weight": round(float(w_maxs_final[i]), 4),
                "genome_dict": cands[i].genome_dict,
            }
            for i in range(len(cands)) if alloc_maxs_usd[i] > 0
        ],
    }

    OUT_PATH.write_text(json.dumps(out, indent=2, default=str))
    log.info(f"Salvo: {OUT_PATH}")

    print(f"\n=== PORTFOLIO OPTIMIZER ===")
    print(f"Capital total: ${CAPITAL_TOTAL:,.2f}  |  candidates: {len(cands)}")
    print()
    print(f"{'Label':<22} {'Symbol':<8} {'Sort':>6} {'Shr':>5} {'DD%':>5} | {'MaxS$':>8} {'RP$':>8}")
    print("-" * 80)
    for i, c in enumerate(cands):
        print(f"{c.label[:22]:<22} {c.symbol:<8} {c.sortino:>6.2f} {c.sharpe:>5.2f} {c.max_dd_pct:>5.2f} | "
              f"{alloc_maxs_usd[i]:>8.0f} {alloc_rp_usd[i]:>8.0f}")
    print()
    print(f"Markowitz max-Sharpe: APR={pr_m*100:.2f}%  vol={pv_m*100:.2f}%  Sharpe={ps_m:.2f}  div_ratio={diversification_ratio(w_maxs_final, cov):.2f}")
    print(f"Risk parity:          APR={pr_r*100:.2f}%  vol={pv_r*100:.2f}%  Sharpe={ps_r:.2f}  div_ratio={diversification_ratio(w_rp_final, cov):.2f}")


if __name__ == "__main__":
    main()
