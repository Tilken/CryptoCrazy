"""
Le o relatorio do run_v3_holdout e imprime a tabela honesta.

Uso:
    python scripts/analyze_v3_holdout.py results/v3_holdout_report_<stamp>.json
    python scripts/analyze_v3_holdout.py            # pega o mais recente
"""
import glob
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PBO_MAX = 0.30
DSR_MIN = 0.95


def latest_report():
    files = sorted(glob.glob(str(ROOT / "results" / "v3_holdout_report_*.json")))
    if not files:
        sys.exit("nenhum relatorio v3 encontrado em results/")
    return files[-1]


def main(path):
    rep = json.load(open(path, encoding="utf-8"))
    print(f"relatorio: {path}")
    print(f"gerado em: {rep.get('generated_at')}")
    print()

    all_rows = []
    for sym, blk in rep.get("symbols", {}).items():
        tr = blk.get("train", {})
        if tr.get("error"):
            print(f"### {sym}: ERRO no treino — {tr['error']}")
            continue

        print("=" * 100)
        print(f"### {sym}")
        print(
            f"treino {tr.get('train_days')}d | pop={tr.get('population')} "
            f"gen={tr.get('generations')} | genes evoluiveis={tr.get('n_evolvable')} "
            f"| {tr.get('elapsed_s')}s"
        )

        val = tr.get("validation", {})
        pbo = val.get("pbo") or {}
        if pbo.get("pbo") is not None:
            print(
                f"PBO = {pbo['pbo']:.4f}  (gate <{PBO_MAX}: "
                f"{'PASSA' if pbo.get('passes') else 'FALHA'})  "
                f"N={pbo.get('n_configs')} T={pbo.get('n_observations')}"
            )
        else:
            print(f"PBO = n/d  ({pbo.get('error')})")
        if val.get("error"):
            print(f"validacao: {val['error']}")

        # ── gates de treino ──
        vres = {r.get("genome_id", "")[:8]: r for r in val.get("results", [])}
        print()
        print("-- TREINO (gates) --")
        hdr = "%-9s %-4s %-4s %-4s %-6s %-9s %-7s %-6s"
        print(hdr % ("genoma", "WFM", "MC", "SPP", "CPCV", "survival", "stages", "geral"))
        for gid, r in vres.items():
            wf = (r.get("wf_matrix") or {}).get("passes")
            mc = (r.get("mc_execution") or {}).get("passes")
            spp = (r.get("spp") or {}).get("passes")
            cp = r.get("cpcv") or {}
            print(
                hdr % (
                    gid,
                    "ok" if wf else "-",
                    "ok" if mc else "-",
                    "ok" if spp else "-",
                    "ok" if cp.get("pass_gate") else "-",
                    f"{cp.get('survival_rate')}" if cp else "n/d",
                    str(r.get("stages_passed")),
                    "PASSA" if r.get("overall_passes") else "falha",
                )
            )

        # ── holdout ──
        print()
        print("-- HOLDOUT (leitura unica, 181 dias, liquido de fees + funding) --")
        h = "%-9s %6s %8s %9s %8s %8s %8s %8s %7s %-6s %-6s"
        print(h % ("genoma", "trades", "ret%", "ret_a.a.%", "sharpe", "sortino",
                   "maxDD%", "PF", "DSR", "RC", "VEREDITO"))
        for row in blk.get("holdout", []):
            if row.get("error"):
                print(f"{row.get('genome_id','?'):<9} ERRO: {row['error']}")
                continue
            gid = row["genome_id"]
            rc = row.get("rc", {})
            train_ok = bool(vres.get(gid, {}).get("overall_passes"))
            pbo_ok = bool(pbo.get("passes")) if pbo.get("pbo") is not None else False
            dsr_ok = row.get("dsr", 0) >= DSR_MIN
            verdict = (
                "PASSA" if (train_ok and pbo_ok and dsr_ok and rc.get("passes")) else "falha"
            )
            print(
                h % (
                    gid, row["n_trades"], f"{row['total_return_pct']:+.2f}",
                    f"{row['return_annualized_pct']:+.2f}",
                    f"{row['sharpe']:.3f}", f"{row['sortino']:.3f}",
                    f"{row['max_drawdown_pct']:.2f}", f"{row['profit_factor']:.2f}",
                    f"{row['dsr']:.3f}",
                    "ok" if rc.get("passes") else "-",
                    verdict,
                )
            )
            all_rows.append({
                "symbol": sym, "gid": gid, **row,
                "train_ok": train_ok, "pbo_ok": pbo_ok, "dsr_ok": dsr_ok,
                "rc_ok": bool(rc.get("passes")), "verdict": verdict,
                "rc_reason": rc.get("reject_reason"),
            })
        print()
        for row in blk.get("holdout", []):
            rc = row.get("rc") or {}
            if rc.get("reject_reason"):
                print(f"  RC {row.get('genome_id')}: {rc['reject_reason']}")

    # ── veredito agregado ──
    print("=" * 100)
    print("### VEREDITO")
    n = len(all_rows)
    if not n:
        print("nenhum genoma avaliado no holdout")
        return
    passed = [r for r in all_rows if r["verdict"] == "PASSA"]
    pos_ret = [r for r in all_rows if r["total_return_pct"] > 0]
    pos_sh = [r for r in all_rows if r["sharpe"] > 0]
    print(f"genomas avaliados no holdout      : {n}")
    print(f"com retorno positivo no holdout   : {len(pos_ret)}/{n}")
    print(f"com Sharpe positivo no holdout    : {len(pos_sh)}/{n}")
    print(f"passando TODOS os gates corrigidos: {len(passed)}/{n}")
    print()
    rets = [r["total_return_pct"] for r in all_rows]
    shs = [r["sharpe"] for r in all_rows]
    rets.sort(); shs.sort()
    med = lambda v: v[len(v) // 2] if v else float("nan")
    print(f"retorno no holdout   mediana={med(rets):+.2f}%  min={min(rets):+.2f}%  max={max(rets):+.2f}%")
    print(f"Sharpe no holdout    mediana={med(shs):.3f}  min={min(shs):.3f}  max={max(shs):.3f}")
    print()
    # teste de sinal
    try:
        from scipy import stats

        p = stats.binomtest(len(pos_ret), n, 0.5, alternative="less").pvalue
        print(f"teste de sinal: P(<={len(pos_ret)} de {n} positivos | p=0.5) = {p:.4f}")
    except Exception:
        pass
    print()
    print("PREVISAO DA REVIEW: 'zero passam'")
    print(f"RESULTADO         : {len(passed)} de {n} passam")
    print("=> " + ("CONFIRMADA" if not passed else "REFUTADA"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else latest_report())
