"""
Reality Check (White 2000) sobre os 5 genomas v1 validados.

Modo smoke: --smoke roda 10 permutações em 1 genoma para estimar tempo.
Modo full: configurado por --perms.

Carrega genomas dos JSONs em results/backups/pre_cleanslate_20260525/.
Resampleia klines 5m → 15m operacional (TF nativo da v1).
Período: 365d (mesmo do eval original).

Output: results/reality_check_v1_genomes_20260525.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("rc_v1")

from backend.evolution.core.genome import StrategyGenome  # noqa
from backend.evolution.validation.reality_check import permutation_test  # noqa
from backend.core.data.central import get_klines_central  # noqa


JSON_DIR = ROOT / "results" / "backups" / "pre_cleanslate_20260525"
OUT_JSON = ROOT / "results" / "reality_check_v1_genomes_20260525.json"
LOG_FILE = ROOT / "logs" / "reality_check_v1_genomes_20260525.log"

SPEC = [
    ("BTC_top1", "BTCUSDT", "genomes_btc_a0eb350f_1779339816.json", "03377c0b"),
    ("BTC_top2", "BTCUSDT", "genomes_btc_a0eb350f_1779339816.json", "0436fafe"),
    ("BTC_top3", "BTCUSDT", "genomes_btc_a0eb350f_1779339816.json", "eed744b2"),
    ("ETH_top1", "ETHUSDT", "genomes_eth_06378c01_1779647328.json", "fcc245db"),
    ("ETH_top2", "ETHUSDT", "genomes_eth_06378c01_1779647328.json", "78253679"),
]

DAYS = 365
CAPITAL = 1000.0
POSITION_SIZE = 100.0
TF_OPERATIONAL_MIN = "15min"   # Resample para 15m


def load_genome(json_name: str, short_hash: str) -> StrategyGenome:
    full = json.loads((JSON_DIR / json_name).read_text())
    for g in full["top_genomes"]:
        if g["genome_id"].startswith(short_hash):
            sg = StrategyGenome.from_dict(g["genome"])
            return sg
    raise ValueError(f"genome {short_hash} ausente em {json_name}")


async def get_df_15m(symbol: str) -> pd.DataFrame:
    df5 = await get_klines_central(symbol, "5m", DAYS, ensure_download=False)
    if df5 is None or df5.empty:
        df5 = await get_klines_central(symbol, "5m", DAYS, ensure_download=True)
    # Resample para 15m
    df15 = df5.resample(TF_OPERATIONAL_MIN).agg({
        "timestamp": "first", "open": "first", "high": "max",
        "low": "min", "close": "last", "volume": "sum",
    }).dropna()
    return df15


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--smoke", action="store_true", help="Rodar smoke test (1 genoma × N=10)")
    p.add_argument("--perms", type=int, default=500, help="N permutações (full mode)")
    p.add_argument("--genome", default="BTC_top1", help="Smoke: qual genoma")
    args = p.parse_args()

    # File handler para log dedicado
    fh = logging.FileHandler(str(LOG_FILE), encoding="utf-8")
    fh.setLevel(logging.INFO)
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s"))
    logging.getLogger().addHandler(fh)
    logging.getLogger("backend").addHandler(fh)

    # ── Carrega dados por símbolo (cache) ──
    syms = sorted({s[1] for s in SPEC})
    logger.info(f"Carregando klines 15m {DAYS}d para {syms}")
    dfs = {}
    for s in syms:
        df = await get_df_15m(s)
        if df is None or df.empty:
            logger.error(f"{s}: sem dados, abortando")
            return
        dfs[s] = df
        logger.info(f"  {s}: {len(df)} candles 15m, {df.index[0]} -> {df.index[-1]}")

    if args.smoke:
        # Smoke: 1 genoma, 10 perms
        n_perms = 10
        target = next(s for s in SPEC if s[0] == args.genome)
        name, sym, jf, h = target
        logger.info(f"SMOKE: {name} ({sym} {h}) × {n_perms} perms")
        genome = load_genome(jf, h)
        t0 = time.time()
        res = permutation_test(
            genome=genome, df=dfs[sym].copy(),
            n_permutations=n_perms, capital=CAPITAL,
            position_size=POSITION_SIZE,
            macro_df=None,  # Sem MTF para simplificar smoke
        )
        elapsed = time.time() - t0
        per_perm = elapsed / n_perms
        logger.info(
            f"SMOKE done in {elapsed:.1f}s = {per_perm:.2f}s/perm | "
            f"obs={res['observed_sortino']:.3f} null_mean={res['null_mean']:.3f} "
            f"p={res['p_value']:.3f}"
        )
        print(f"\n=== SMOKE RESULT ===")
        print(f"  time_total: {elapsed:.1f}s ({per_perm:.2f}s/perm)")
        print(f"  observed_sortino: {res['observed_sortino']}")
        print(f"  null_mean: {res['null_mean']}, null_std: {res['null_std']}")
        print(f"  p_value (n=10): {res['p_value']}")
        # Extrapola
        print(f"\n=== EXTRAPOLAÇÃO ===")
        for n_target in [100, 500, 1000]:
            for n_genomes in [5]:
                eta_min = per_perm * n_target * n_genomes / 60
                print(f"  {n_target} perms × {n_genomes} genomas: ~{eta_min:.1f} min")
        # Salva smoke result
        smoke_out = ROOT / "results" / "reality_check_smoke_20260525.json"
        smoke_out.write_text(json.dumps({
            "smoke": True, "genome": name, "n_perms": n_perms,
            "elapsed_seconds": elapsed, "seconds_per_perm": per_perm,
            "result": res,
        }, indent=2, default=str))
        print(f"\nSmoke salvo: {smoke_out}")
        return

    # ── Full run: todos os 5 genomas × args.perms ──
    n_perms = args.perms
    logger.info(f"FULL: {len(SPEC)} genomas × {n_perms} permutações")
    out = {
        "timestamp_start": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {
            "n_permutations": n_perms,
            "capital": CAPITAL, "position_size": POSITION_SIZE,
            "days": DAYS, "tf_operational": "15m",
            "method": "White 2000 permutation test (returns shuffle)",
            "significance": 0.05,
        },
        "genomes": {},
    }
    t_all = time.time()
    for idx, (name, sym, jf, h) in enumerate(SPEC, start=1):
        logger.info(f"--- [{idx}/{len(SPEC)}] {name} ({sym} {h}) ---")
        try:
            genome = load_genome(jf, h)
        except Exception as e:
            logger.error(f"falha carregar {name}: {e}")
            continue
        t0 = time.time()
        try:
            res = permutation_test(
                genome=genome, df=dfs[sym].copy(),
                n_permutations=n_perms, capital=CAPITAL,
                position_size=POSITION_SIZE, macro_df=None,
            )
            elapsed = time.time() - t0
            res["elapsed_seconds"] = round(elapsed, 1)
            res["genome_short"] = h
            res["symbol"] = sym
            res["name"] = name
            # Não persistir distribuição inteira (muito grande); só estatísticas
            res.pop("null_distribution", None)
            out["genomes"][name] = res
            logger.info(
                f"{name}: obs={res['observed_sortino']:.3f} null_mean={res['null_mean']:.3f} "
                f"p={res['p_value']:.4f} passes={res['passes']} ({elapsed:.0f}s)"
            )
            # Save incremental
            OUT_JSON.write_text(json.dumps(out, indent=2, default=str))
        except Exception as e:
            logger.exception(f"{name}: falha permutation_test")
            out["genomes"][name] = {"error": str(e)}

    out["timestamp_end"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out["elapsed_total_seconds"] = round(time.time() - t_all, 0)
    OUT_JSON.write_text(json.dumps(out, indent=2, default=str))
    logger.info(f"=== DONE. salvo: {OUT_JSON} ===")


if __name__ == "__main__":
    asyncio.run(main())
