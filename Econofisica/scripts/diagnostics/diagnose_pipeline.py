"""
Pipeline Diagnostic Tool
========================
Analisa os resultados de evolucao guardados em `econofisica.db` e diagnostica:

  1. Trajetoria de fitness por geracao (todas as runs recentes)
  2. Matriz de similaridade dos top-N genomas (detector de overfitting por convergencia)
  3. Quais parametros convergiram (std pequena) vs ficaram diversos (std grande)
  4. Comparacao cross-run (esta rodada vs runs anteriores)

Pode ser executado a QUALQUER MOMENTO — durante o pipeline (mostra o estado parcial)
ou depois (analise completa).

Uso:
    .venv/Scripts/python.exe diagnose_pipeline.py                 # ultimas 5 runs
    .venv/Scripts/python.exe diagnose_pipeline.py --run-id <id>   # run especifica
    .venv/Scripts/python.exe diagnose_pipeline.py --limit 10      # N runs
    .venv/Scripts/python.exe diagnose_pipeline.py --top-n 5       # top-N genomas
"""
import argparse
import json
import os
import sqlite3
import sys
from collections import defaultdict
from typing import List, Dict, Optional

import numpy as np

# Force UTF-8 stdout on Windows (cp1252 default chokes on em-dashes and accents)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# Genome parameter list (mirror of backend/evolution/genome.py GENOME_KEYS)
EVOLVED_PARAMS = [
    "hurst_window", "hurst_trend_threshold", "hurst_meanrev_threshold", "entropy_threshold",
    "kalman_q", "kalman_r", "kalman_k",
    "trend_fast_ma", "trend_slow_ma", "meanrev_z_threshold",
    "w_hurst", "w_entropy", "w_kalman", "w_dfa", "w_vol", "w_stability",
    "p_min_threshold", "stop_loss_pct", "take_profit_pct", "position_size_pct",
    "w_tsallis", "w_lyapunov", "w_psd",
    "use_dfa", "multi_scale", "use_lyapunov", "use_psd",
    "max_leverage", "leverage_confidence_floor",
    "hull_period", "use_hull",
    "w_autocorr",
    "w_obi", "w_tfi", "w_vpin", "w_oi",
    "use_mtf", "mtf_hurst_min", "mtf_kalman_confirm",
    "w_ising_chi", "use_ising",
]

FLAG_PARAMS = {"use_dfa", "multi_scale", "use_lyapunov", "use_psd",
               "use_hull", "use_mtf", "use_ising", "mtf_kalman_confirm"}

DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "econofisica.db"))


# ── helpers ──────────────────────────────────────────────────────────────────

def _fmt(val, prec: int = 4, none: str = "—") -> str:
    if val is None:
        return none
    try:
        if isinstance(val, float) and not np.isfinite(val):
            return "NaN"
        return f"{float(val):.{prec}f}"
    except Exception:
        return str(val)


def _bar(val: float, lo: float, hi: float, width: int = 20) -> str:
    """Render a unicode bar to visualize a value in [lo, hi]."""
    if hi == lo or not np.isfinite(val):
        return " " * width
    pos = int(round(((val - lo) / (hi - lo)) * (width - 1)))
    pos = max(0, min(width - 1, pos))
    return "".join("#" if i == pos else "-" for i in range(width))


def _hr(ch: str = "-", w: int = 80) -> str:
    return ch * w


# Windows cp1252 console has trouble with unicode — keep output ASCII-only.
ARROW = "->"
TIMES = "x"


# ── data loaders ─────────────────────────────────────────────────────────────

def load_recent_runs(conn: sqlite3.Connection, limit: int) -> List[dict]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, task_id, symbol, timeframe, status, best_fitness, best_sharpe,
               generations_done, config_json, created_at, finished_at
        FROM evolution_runs
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    )
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        if isinstance(r.get("config_json"), str):
            try:
                r["config_json"] = json.loads(r["config_json"])
            except Exception:
                r["config_json"] = {}
    return rows


def load_run_by_task(conn: sqlite3.Connection, task_id: str) -> Optional[dict]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, task_id, symbol, timeframe, status, best_fitness, best_sharpe,
               generations_done, config_json, created_at, finished_at
        FROM evolution_runs WHERE task_id = ?
        """,
        (task_id,),
    )
    row = cur.fetchone()
    if not row:
        return None
    cols = [c[0] for c in cur.description]
    r = dict(zip(cols, row))
    if isinstance(r.get("config_json"), str):
        try:
            r["config_json"] = json.loads(r["config_json"])
        except Exception:
            r["config_json"] = {}
    return r


def load_genomes(conn: sqlite3.Connection, run_id: str) -> List[dict]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT genome_id, generation, parent_id, genome_json, fitness, sharpe,
               brier_score, max_drawdown, n_trades, profit_factor, created_at
        FROM strategy_genomes
        WHERE evolution_run_id = ?
        ORDER BY generation, created_at
        """,
        (run_id,),
    )
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        if isinstance(r.get("genome_json"), str):
            try:
                r["genome_json"] = json.loads(r["genome_json"])
            except Exception:
                r["genome_json"] = {}
    return rows


# ── analyzers ────────────────────────────────────────────────────────────────

def best_per_generation(genomes: List[dict]) -> Dict[int, dict]:
    """For each generation, return the genome with highest fitness."""
    best: Dict[int, dict] = {}
    for g in genomes:
        gen = g.get("generation", 0) or 0
        f = g.get("fitness")
        if f is None or not np.isfinite(float(f)):
            continue
        cur = best.get(gen)
        if cur is None or float(f) > float(cur["fitness"]):
            best[gen] = g
    return best


def fitness_trajectory_plot(best: Dict[int, dict], width: int = 60) -> str:
    """ASCII plot of best_fitness over generations."""
    if not best:
        return "  (sem genomas com fitness válido)"
    gens = sorted(best.keys())
    values = [float(best[g]["fitness"]) for g in gens]
    lo, hi = min(values), max(values)
    if hi == lo:
        hi = lo + 1e-9

    rows = 12
    out_lines: list = []
    for r in range(rows, -1, -1):
        level = lo + (hi - lo) * (r / rows)
        line = f"  {level:+7.4f} |"
        for v in values:
            line += "#" if v >= level else " "
        out_lines.append(line)
    out_lines.append(f"           +{'-' * len(values)}")
    label_row = "            "
    for i, g in enumerate(gens):
        label_row += str(g)[-1] if g < 100 else "."
    out_lines.append(label_row)
    out_lines.append(f"           ({gens[0]}...{gens[-1]})")
    return "\n".join(out_lines)


def top_n_genomes(genomes: List[dict], n: int) -> List[dict]:
    valid = [g for g in genomes if g.get("fitness") is not None and np.isfinite(float(g["fitness"]))]
    return sorted(valid, key=lambda g: float(g["fitness"]), reverse=True)[:n]


def param_similarity_matrix(top: List[dict]) -> Dict[str, List[float]]:
    """For each evolved param, return the list of values across top genomes."""
    out: Dict[str, List[float]] = {}
    for p in EVOLVED_PARAMS:
        row = []
        for g in top:
            gj = g.get("genome_json") or {}
            v = gj.get(p)
            if v is None:
                row.append(float("nan"))
            else:
                try:
                    row.append(float(v))
                except Exception:
                    row.append(float("nan"))
        out[p] = row
    return out


def convergence_diagnosis(matrix: Dict[str, List[float]]) -> Dict[str, dict]:
    """Per-param: compute std across top genomes, flag 'converged' if std < eps."""
    result = {}
    for param, values in matrix.items():
        arr = np.array([v for v in values if np.isfinite(v)], dtype=float)
        if len(arr) == 0:
            result[param] = {"values": values, "std": None, "mean": None, "converged": None}
            continue
        std = float(np.std(arr, ddof=0))
        mean = float(np.mean(arr))
        eps = 1e-4 if param in FLAG_PARAMS else abs(mean) * 0.01 + 1e-6
        result[param] = {
            "values": values,
            "std": std,
            "mean": mean,
            "converged": std < eps,
        }
    return result


def overfitting_score(conv: Dict[str, dict]) -> dict:
    """Summarize convergence: higher score = more overfitting risk."""
    flags = [p for p in conv if conv[p]["converged"] is True]
    non_flags = [p for p in conv if conv[p]["converged"] is False]
    total = len(flags) + len(non_flags)
    if total == 0:
        return {"converged_frac": None, "verdict": "insuficiente"}
    frac = len(flags) / total
    if frac > 0.90:
        verdict = "OVERFITTING SEVERO (top-N praticamente idênticos)"
    elif frac > 0.70:
        verdict = "OVERFITTING MODERADO (convergência prematura)"
    elif frac > 0.40:
        verdict = "CONVERGÊNCIA PARCIAL (normal nos últimos gens)"
    else:
        verdict = "DIVERSIDADE SAUDÁVEL"
    return {
        "converged_count": len(flags),
        "divergent_count": len(non_flags),
        "total_params": total,
        "converged_frac": frac,
        "verdict": verdict,
    }


# ── printers ─────────────────────────────────────────────────────────────────

def print_run_summary(run: dict, genomes: List[dict]) -> None:
    cfg = run.get("config_json") or {}
    pop = cfg.get("population_size", "?")
    gen_cfg = cfg.get("generations", "?")
    days = cfg.get("days", "?")
    print(_hr("="))
    print(f"  RUN: {run['task_id'][:12]}...  |  {run['symbol']}  |  {run['timeframe']}")
    print(f"       status={run['status']}  generations={run['generations_done']}/{gen_cfg}  "
          f"best_fitness={_fmt(run['best_fitness'])}  best_sharpe={_fmt(run['best_sharpe'])}")
    print(f"       days={days}  pop_cfg={pop}  created={run['created_at']}")
    print(f"       genomas no DB: {len(genomes)}")


def print_fitness_trajectory(genomes: List[dict]) -> None:
    best = best_per_generation(genomes)
    print("\n  FITNESS TRAJECTORY (best per generation):")
    print(fitness_trajectory_plot(best))
    if best:
        gens = sorted(best.keys())
        print(f"\n  Gen {gens[0]:>3} {ARROW} fitness={_fmt(best[gens[0]]['fitness'])}  "
              f"trades={best[gens[0]].get('n_trades', '?')}")
        print(f"  Gen {gens[-1]:>3} {ARROW} fitness={_fmt(best[gens[-1]]['fitness'])}  "
              f"trades={best[gens[-1]].get('n_trades', '?')}")
        if len(gens) >= 3:
            deltas = []
            sorted_v = [float(best[g]["fitness"]) for g in gens]
            for i in range(1, len(sorted_v)):
                deltas.append(sorted_v[i] - sorted_v[i - 1])
            stagnant = sum(1 for d in deltas[-10:] if abs(d) < 1e-4)
            print(f"  Ultimos {min(10, len(deltas))} deltas {ARROW} {stagnant} sem melhoria (stagnation)")


def print_top_genomes(top: List[dict]) -> None:
    print("\n  TOP GENOMAS:")
    print(f"  {'#':>3} {'genome_id':16} {'gen':>4} {'fitness':>9} {'sharpe':>7} "
          f"{'trades':>6} {'max_dd':>7} {'pf':>6}")
    for i, g in enumerate(top):
        print(f"  {i+1:>3} {g['genome_id'][:14]:16} {g.get('generation', 0):>4} "
              f"{_fmt(g.get('fitness'), 4):>9} {_fmt(g.get('sharpe'), 2):>7} "
              f"{g.get('n_trades') or 0:>6} {_fmt(g.get('max_drawdown'), 2):>7} "
              f"{_fmt(g.get('profit_factor'), 2):>6}")


def print_convergence_table(top: List[dict], conv: Dict[str, dict]) -> None:
    print("\n  PARÂMETROS DOS TOP GENOMAS:")
    header = "  " + f"{'param':26}"
    for i in range(len(top)):
        header += f"{'#'+str(i+1):>10}"
    header += f"  {'std':>8}  status"
    print(header)
    print("  " + _hr("-", len(header) - 2))

    groups = [
        ("Regime", ["hurst_window", "hurst_trend_threshold", "hurst_meanrev_threshold",
                    "entropy_threshold", "trend_fast_ma", "trend_slow_ma", "meanrev_z_threshold"]),
        ("Kalman", ["kalman_q", "kalman_r", "kalman_k"]),
        ("Scorer weights (physics)", ["w_hurst", "w_entropy", "w_kalman", "w_dfa", "w_vol",
                                      "w_stability", "w_tsallis", "w_lyapunov", "w_psd", "w_autocorr"]),
        ("Scorer weights (micro)", ["w_obi", "w_tfi", "w_vpin", "w_oi"]),
        ("Risk / Execution", ["p_min_threshold", "stop_loss_pct", "take_profit_pct",
                              "position_size_pct", "max_leverage", "leverage_confidence_floor"]),
        ("Feature flags", ["use_dfa", "multi_scale", "use_lyapunov", "use_psd",
                           "use_hull", "use_mtf", "use_ising"]),
        ("Ising / MTF / HMA", ["w_ising_chi", "mtf_hurst_min", "mtf_kalman_confirm", "hull_period"]),
    ]

    for label, params in groups:
        print(f"  \033[1m{label}\033[0m")
        for p in params:
            row = conv.get(p)
            if row is None:
                continue
            values = row["values"]
            std = row["std"]
            line = f"  {p:26}"
            for v in values:
                line += f"{_fmt(v, 3):>10}"
            line += f"  {_fmt(std, 4) if std is not None else '—':>8}  "
            if row.get("converged") is True:
                line += "CONV"
            elif row.get("converged") is False:
                line += "diverse"
            else:
                line += "—"
            print(line)


def print_overfit_summary(score: dict) -> None:
    print("\n  DIAGNÓSTICO DE CONVERGÊNCIA:")
    if score.get("converged_frac") is None:
        print("  (dados insuficientes)")
        return
    print(f"  Parâmetros convergidos: {score['converged_count']}/{score['total_params']} "
          f"({score['converged_frac']*100:.1f}%)")
    print(f"  Parâmetros diversos:    {score['divergent_count']}/{score['total_params']} "
          f"({(1-score['converged_frac'])*100:.1f}%)")
    print(f"\n  >>> VERDICT: {score['verdict']}")


def print_cross_run_comparison(runs: List[dict]) -> None:
    print(_hr("="))
    print("  COMPARAÇÃO CROSS-RUN (runs recentes)")
    print(_hr("="))
    print(f"  {'task':14} {'symbol':10} {'status':10} {'gens':>6} "
          f"{'fitness':>9} {'sharpe':>7} {'created':20}")
    print("  " + _hr("-", 78))
    for r in runs:
        print(f"  {(r.get('task_id') or '')[:12]:14} {(r.get('symbol') or '')[:10]:10} "
              f"{(r.get('status') or '')[:10]:10} {r.get('generations_done') or 0:>6} "
              f"{_fmt(r.get('best_fitness')):>9} {_fmt(r.get('best_sharpe'), 2):>7} "
              f"{(r.get('created_at') or '')[:19]}")


# ── main ─────────────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-id", type=str, default=None,
                    help="Analisar run especifica (task_id)")
    ap.add_argument("--limit", type=int, default=5,
                    help="Numero de runs recentes a analisar (default 5)")
    ap.add_argument("--top-n", type=int, default=3, help="Top-N genomas (default 3)")
    ap.add_argument("--no-params", action="store_true",
                    help="Nao mostrar tabela de parametros (relatorio curto)")
    args = ap.parse_args()

    if not os.path.exists(DB_PATH):
        print(f"[erro] DB nao encontrado: {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    try:
        if args.run_id:
            run = load_run_by_task(conn, args.run_id)
            if not run:
                print(f"[erro] Run {args.run_id} nao encontrada")
                sys.exit(2)
            runs = [run]
        else:
            runs = load_recent_runs(conn, args.limit)
            if not runs:
                print("[aviso] Nenhuma evolution_run no banco.")
                sys.exit(0)

        print_cross_run_comparison(runs)

        for run in runs:
            genomes = load_genomes(conn, run["id"])
            print()
            print_run_summary(run, genomes)
            print_fitness_trajectory(genomes)

            top = top_n_genomes(genomes, args.top_n)
            if not top:
                print("\n  (sem genomas com fitness valido ainda)")
                continue

            print_top_genomes(top)

            if not args.no_params and len(top) >= 2:
                matrix = param_similarity_matrix(top)
                conv = convergence_diagnosis(matrix)
                print_convergence_table(top, conv)
                print_overfit_summary(overfitting_score(conv))

        print()
        print(_hr("="))
        print("  Diagnostico concluido. Use --help para opcoes.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
