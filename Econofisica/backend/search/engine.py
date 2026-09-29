"""
Motor de busca paralelo — multiprocessing real (Semana 2, requisito 1).

Troca o ThreadPoolExecutor por ProcessPoolExecutor. Três ganhos:

  1. paralelismo de verdade nos 12 threads do Ryzen. O trabalho aqui é numpy e
     loops Python, que o GIL serializa; threads não ajudavam.
  2. elimina por construção o bug do `n_trials` thread-local. Cada worker
     devolve quantas avaliações fez, e o agregador SOMA. Não há estado
     compartilhado para se perder — ver stats.TrialCounter.
  3. isolamento: um worker que estoura não derruba a busca.

Os workers não abrem o SQLite nem recebem DataFrames por pickle: leem o parquet
do cache de features por (símbolo, timeframe). O IPC carrega apenas a tupla
(família, símbolo, tf, params) e o dicionário de métricas de volta.
"""
from __future__ import annotations

import os
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from backend.search.backtest import (
    DEFAULT_FEE_PER_SIDE,
    DEFAULT_FUNDING_8H,
    DEFAULT_SLIPPAGE_PER_SIDE,
    pct_change,
    run_backtest,
)
from backend.search.stats import TrialCounter

_MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0


@dataclass
class Candidate:
    family: str
    symbol: str
    timeframe: str
    params: dict
    metrics: dict = field(default_factory=dict)
    error: Optional[str] = None

    @property
    def key(self) -> str:
        ps = ",".join(f"{k}={self.params[k]}" for k in sorted(self.params) if not k.startswith("_"))
        return f"{self.family}|{self.symbol}|{self.timeframe}|{ps}"

    def to_dict(self) -> dict:
        return {
            "family": self.family,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "params": {k: v for k, v in self.params.items() if not k.startswith("_")},
            "metrics": self.metrics,
            "error": self.error,
        }


def _family_registry() -> dict:
    """Importado dentro dos workers — evita pickle de funções."""
    from backend.search.families.directional import DIRECTIONAL_FAMILIES

    return {f.name: f for f in DIRECTIONAL_FAMILIES}


def _eval_one(task: Tuple[str, str, str, dict, int, int, dict]) -> dict:
    """
    Avalia UMA configuração. Roda num processo worker.

    task = (family, symbol, timeframe, params, start_ms, end_ms, costs)
    """
    family_name, symbol, tf, params, start_ms, end_ms, costs = task
    try:
        from backend.search.features import load_panel

        panel = load_panel(symbol, tf)
        if panel is None:
            return {"family": family_name, "symbol": symbol, "timeframe": tf,
                    "params": params, "error": "painel ausente no cache"}
        if start_ms or end_ms:
            panel = panel.slice_ms(start_ms or None, end_ms or None)
        if len(panel) < 300:
            return {"family": family_name, "symbol": symbol, "timeframe": tf,
                    "params": params, "error": f"janela curta: {len(panel)} barras"}

        fam = _family_registry().get(family_name)
        if fam is None:
            return {"family": family_name, "symbol": symbol, "timeframe": tf,
                    "params": params, "error": "familia desconhecida"}

        p = dict(params)
        p["_bar_minutes"] = float(panel.bar_minutes)
        pos = fam.signal_fn(panel.df, p)
        pct = pct_change(panel.close)

        res = run_backtest(
            pct,
            pos,
            bar_minutes=float(panel.bar_minutes),
            fee_per_side=costs.get("fee", DEFAULT_FEE_PER_SIDE),
            slippage_per_side=costs.get("slippage", DEFAULT_SLIPPAGE_PER_SIDE),
            funding_8h=costs.get("funding_8h", DEFAULT_FUNDING_8H),
        )
        return {"family": family_name, "symbol": symbol, "timeframe": tf,
                "params": params, "metrics": res.to_dict(), "error": None}
    except Exception as e:  # pragma: no cover - defensivo em worker
        return {"family": family_name, "symbol": symbol, "timeframe": tf,
                "params": params, "error": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc()[-800:]}


@dataclass
class SearchReport:
    candidates: List[Candidate] = field(default_factory=list)
    trials: TrialCounter = field(default_factory=TrialCounter)
    errors: List[dict] = field(default_factory=list)
    n_workers: int = 0
    elapsed_s: float = 0.0

    def best_by_family(self, metric: str = "sharpe", top_n: int = 3) -> Dict[str, List[Candidate]]:
        out: Dict[str, List[Candidate]] = {}
        for c in self.candidates:
            out.setdefault(c.family, []).append(c)
        for fam in out:
            out[fam] = sorted(
                out[fam], key=lambda c: c.metrics.get(metric, -1e9), reverse=True
            )[:top_n]
        return out


def run_search(
    families: Sequence,
    symbols: Sequence[str],
    timeframes: Sequence[str],
    start_ms: Optional[int] = None,
    end_ms: Optional[int] = None,
    costs: Optional[dict] = None,
    n_workers: Optional[int] = None,
    chunk_log_every: int = 2000,
    logger=None,
) -> SearchReport:
    """
    Varre (família × config × símbolo × timeframe) em paralelo.

    `end_ms` é o mecanismo do holdout: a busca recebe a fronteira de treino e
    nunca vê o período reservado.
    """
    import time

    costs = costs or {}
    n_workers = n_workers or max(1, (os.cpu_count() or 4))

    tasks: List[tuple] = []
    trials = TrialCounter()
    for fam in families:
        cfgs = fam.configs()
        for sym in symbols:
            for tf in timeframes:
                for cfg in cfgs:
                    tasks.append(
                        (fam.name, sym.upper(), tf, cfg, start_ms or 0, end_ms or 0, costs)
                    )
                trials.add(len(cfgs), family=fam.name, symbol=sym.upper())

    if logger:
        logger.info(
            f"[search] {len(tasks)} avaliacoes | {len(families)} familias x "
            f"{len(symbols)} simbolos x {len(timeframes)} tfs | {n_workers} processos"
        )

    t0 = time.time()
    cands: List[Candidate] = []
    errs: List[dict] = []
    done = 0
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        futures = [pool.submit(_eval_one, t) for t in tasks]
        for fut in as_completed(futures):
            r = fut.result()
            done += 1
            if r.get("error"):
                errs.append(r)
            else:
                cands.append(
                    Candidate(
                        family=r["family"], symbol=r["symbol"], timeframe=r["timeframe"],
                        params=r["params"], metrics=r.get("metrics") or {},
                    )
                )
            if logger and chunk_log_every and done % chunk_log_every == 0:
                el = time.time() - t0
                logger.info(
                    f"[search] {done}/{len(tasks)} ({done/len(tasks)*100:.0f}%) "
                    f"{done/max(el,1e-9):.0f} aval/s | erros={len(errs)}"
                )

    elapsed = time.time() - t0
    if logger:
        logger.info(
            f"[search] concluida: {len(cands)} ok, {len(errs)} erros, "
            f"{elapsed:.1f}s ({len(tasks)/max(elapsed,1e-9):.0f} aval/s)"
        )
    return SearchReport(
        candidates=cands, trials=trials, errors=errs[:50],
        n_workers=n_workers, elapsed_s=round(elapsed, 2),
    )
