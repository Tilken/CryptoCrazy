"""
Módulo de CARRY / funding arb — cidadão de primeira classe (Semana 2, req. 7).

Por que separado das famílias direcionais: **o backtest é outro**. As
direcionais tentam prever preço e ganham ou perdem no movimento. O carry é um
FLUXO DE CAIXA: você monta uma posição delta-neutra (short perp / long spot) e
recebe o funding a cada 8 horas, independentemente de para onde o preço vai.
Métricas de previsão direcional não se aplicam.

Os dados chegaram nesta sessão — o projeto não tinha nenhum histórico de
funding. Médias medidas em 2023-08 → 2026-09, 3.400 pontos por símbolo:

    DOGE  +9,1%/ano      XRP   +8,3%/ano      LINK  +8,4%/ano
    ADA   +8,2%/ano      BTC   +7,4%/ano      ETH   +7,4%/ano
    AVAX  +6,4%/ano      SOL   +6,2%/ano      DOT   +4,2%/ano
    BNB   +1,9%/ano

Todas POSITIVAS: em perpétuos de cripto o lado long paga o short de forma
persistente. Quem está short perp e long spot recebe.

O QUE ESTE MODELO NÃO CAPTURA — e importa para não superestimar:

  1. **Basis risk.** Assume-se perp ≈ spot, então a perna delta-neutra tem P&L
     de preço zero. Na prática o basis oscila e a marcação a mercado balança. Em
     majors é pequeno; em alts é maior.
  2. **Custo da perna spot.** Long spot exige capital ou empréstimo. Aqui o
     retorno é sobre o notional da perna, sem custo de carrego do spot. Num
     setup com margem cruzada isso muda a conta.
  3. **Liquidação da perna short.** Uma alta forte exige margem; sem gestão a
     posição pode ser liquidada antes de o funding pagar.
  4. **Funding é conhecido só no fim do período.** O sinal usa a série
     DEFASADA (ver `_shift`), então a decisão de hoje usa o funding de ontem.

Com essas ressalvas, o que este módulo mede honestamente é: **quanto do funding
observado sobreviveria aos custos de transação de entrar e sair da posição.**
"""
from __future__ import annotations

import itertools
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "econofisica.db"

FUNDING_INTERVAL_MIN = 480  # 8h nos perpétuos lineares da Bybit
PERIODS_PER_YEAR = 365 * 24 * 60 / FUNDING_INTERVAL_MIN  # 1095

# Custo de montar/desmontar a estrutura: 2 pernas (perp + spot), taker nas duas.
DEFAULT_LEG_COST = 0.00055 + 0.0005  # fee + slippage por lado, por perna
DEFAULT_ROUND_TRIP_COST = 2 * 2 * DEFAULT_LEG_COST  # 2 pernas x entrada e saida


@dataclass
class CarryResult:
    symbol: str = ""
    n_periods: int = 0
    n_changes: int = 0
    exposure: float = 0.0
    gross_funding_pct: float = 0.0
    cost_pct: float = 0.0
    net_return_pct: float = 0.0
    net_apr_pct: float = 0.0
    sharpe: float = 0.0
    sharpe_per_obs: float = 0.0
    sortino: float = 0.0
    max_drawdown_pct: float = 0.0
    win_rate: float = 0.0
    equity: Optional[np.ndarray] = field(default=None, repr=False)
    bar_returns: Optional[np.ndarray] = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {
            k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else v)
            for k, v in self.__dict__.items()
            if k not in ("equity", "bar_returns")
        }


def load_funding(symbol: str, db_path: Optional[Path] = None) -> pd.DataFrame:
    """Série de funding de um símbolo, ordenada por tempo."""
    con = sqlite3.connect(str(db_path or DB_PATH))
    try:
        df = pd.read_sql_query(
            "SELECT ts_ms, rate FROM funding_history WHERE symbol=? ORDER BY ts_ms",
            con,
            params=(symbol.upper(),),
        )
    finally:
        con.close()
    return df


def funding_symbols(db_path: Optional[Path] = None) -> List[str]:
    con = sqlite3.connect(str(db_path or DB_PATH))
    try:
        return [
            r[0]
            for r in con.execute(
                "SELECT symbol FROM funding_history GROUP BY symbol "
                "HAVING COUNT(*) > 500 ORDER BY symbol"
            )
        ]
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def _shift(a: np.ndarray) -> np.ndarray:
    """Defasa em um período: a decisão de agora usa o funding já liquidado."""
    out = np.zeros_like(a)
    out[1:] = a[:-1]
    return out


def carry_positions(rate: np.ndarray, p: dict) -> np.ndarray:
    """
    Posição da estrutura de carry por período de funding.

    +1 = short perp / long spot (RECEBE funding positivo)
    -1 = long perp / short spot (recebe funding negativo)
     0 = fora

    O sinal usa apenas a média móvel DEFASADA do funding — nunca o funding do
    próprio período, que só é conhecido no fim dele.
    """
    n = rate.size
    lb = int(p["lookback"])
    thr = float(p["threshold"])

    r_lag = _shift(rate)
    s = pd.Series(r_lag)
    avg = s.rolling(lb, min_periods=lb).mean().to_numpy()

    pos = np.zeros(n, dtype=np.float64)
    pos[avg > thr] = 1.0
    if p["allow_reverse"]:
        pos[avg < -thr] = -1.0

    if p["persist"]:
        # mantém a estrutura montada até o sinal inverter — reduz custo de churn
        cur = 0.0
        for i in range(n):
            if pos[i] != 0.0:
                cur = pos[i]
            elif abs(avg[i]) < thr * 0.5 if np.isfinite(avg[i]) else False:
                cur = 0.0
            pos[i] = cur
    return pos


def run_carry_backtest(
    rate: np.ndarray,
    pos: np.ndarray,
    round_trip_cost: float = DEFAULT_ROUND_TRIP_COST,
    keep_curves: bool = False,
    symbol: str = "",
) -> CarryResult:
    """
    Retorno por período = pos × funding_recebido − custo em mudanças de posição.

    Sem componente de preço: a estrutura é delta-neutra por construção (ver as
    ressalvas no docstring do módulo).
    """
    rate = np.nan_to_num(np.asarray(rate, dtype=np.float64), nan=0.0)
    pos = np.nan_to_num(np.asarray(pos, dtype=np.float64), nan=0.0)
    n = min(rate.size, pos.size)
    if n < 30:
        return CarryResult(symbol=symbol, n_periods=n)
    rate, pos = rate[:n], np.clip(pos[:n], -1.0, 1.0)

    gross = pos * rate           # short (pos=+1) recebe funding positivo
    dpos = np.abs(np.diff(np.concatenate(([0.0], pos))))
    cost = dpos * (round_trip_cost / 2.0)  # metade do round-trip por mudança
    net = gross - cost

    equity = np.cumprod(1.0 + net)
    sd = float(np.std(net, ddof=1)) if n > 1 else 0.0
    mean = float(np.mean(net))
    sh_obs = (mean / sd) if sd > 1e-15 else 0.0
    down = net[net < 0.0]
    dstd = float(np.sqrt(np.mean(down**2))) if down.size >= 3 else sd

    peak = np.maximum.accumulate(equity)
    dd = float(np.max((peak - equity) / np.maximum(peak, 1e-12)) * 100.0)
    years = n / PERIODS_PER_YEAR
    total = float((equity[-1] - 1.0) * 100.0)

    return CarryResult(
        symbol=symbol,
        n_periods=n,
        n_changes=int((dpos > 1e-12).sum()),
        exposure=float(np.mean(np.abs(pos) > 1e-12)),
        gross_funding_pct=float(np.sum(gross) * 100.0),
        cost_pct=float(np.sum(cost) * 100.0),
        net_return_pct=total,
        net_apr_pct=float(total / years) if years > 1e-9 else 0.0,
        sharpe=float(sh_obs * np.sqrt(PERIODS_PER_YEAR)),
        sharpe_per_obs=float(sh_obs),
        sortino=float(mean / dstd * np.sqrt(PERIODS_PER_YEAR)) if dstd > 1e-15 else 0.0,
        max_drawdown_pct=dd,
        win_rate=float((net > 0).mean()),
        equity=equity if keep_curves else None,
        bar_returns=net if keep_curves else None,
    )


CARRY_PARAM_SPACE: Dict[str, Sequence] = {
    "lookback": (1, 3, 9, 21, 63),        # períodos de 8h: ~8h, 1d, 3d, 7d, 21d
    "threshold": (0.0, 0.00002, 0.00005, 0.0001),
    "allow_reverse": (True, False),
    "persist": (True, False),
}


def carry_configs() -> List[dict]:
    keys = sorted(CARRY_PARAM_SPACE)
    vals = [list(CARRY_PARAM_SPACE[k]) for k in keys]
    return [dict(zip(keys, c)) for c in itertools.product(*vals)]


def evaluate_carry(
    symbol: str,
    params: dict,
    start_ms: Optional[int] = None,
    end_ms: Optional[int] = None,
    round_trip_cost: float = DEFAULT_ROUND_TRIP_COST,
    db_path: Optional[Path] = None,
    keep_curves: bool = False,
) -> CarryResult:
    df = load_funding(symbol, db_path)
    if df.empty:
        return CarryResult(symbol=symbol)
    if start_ms:
        df = df[df["ts_ms"] >= int(start_ms)]
    if end_ms:
        df = df[df["ts_ms"] <= int(end_ms)]
    if len(df) < 30:
        return CarryResult(symbol=symbol, n_periods=len(df))
    rate = df["rate"].to_numpy(dtype=np.float64)
    pos = carry_positions(rate, params)
    return run_carry_backtest(
        rate, pos, round_trip_cost=round_trip_cost,
        keep_curves=keep_curves, symbol=symbol.upper(),
    )


def funding_stats(symbol: str, start_ms=None, end_ms=None, db_path=None) -> dict:
    """Estatística descritiva da série — a matéria-prima da tese do carry."""
    df = load_funding(symbol, db_path)
    if start_ms:
        df = df[df["ts_ms"] >= int(start_ms)]
    if end_ms:
        df = df[df["ts_ms"] <= int(end_ms)]
    if df.empty:
        return {"symbol": symbol, "n": 0}
    r = df["rate"].to_numpy(dtype=np.float64)
    return {
        "symbol": symbol.upper(),
        "n": int(r.size),
        "mean_per_8h_pct": round(float(r.mean()) * 100, 6),
        "mean_apr_pct": round(float(r.mean()) * PERIODS_PER_YEAR * 100, 3),
        "median_per_8h_pct": round(float(np.median(r)) * 100, 6),
        "std_per_8h_pct": round(float(r.std(ddof=1)) * 100, 6),
        "frac_positive": round(float((r > 0).mean()), 4),
        "min_pct": round(float(r.min()) * 100, 6),
        "max_pct": round(float(r.max()) * 100, 6),
    }
