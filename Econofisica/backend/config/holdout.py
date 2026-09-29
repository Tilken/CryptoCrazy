"""
Holdout trancado — Fase 0, 2026-09-28.

O pipeline v2 (2026-05) não tinha holdout: `run_multi_coin.py` passava o mesmo
`days=730` para a evolução E para a validação, então WFM/MC/SPP eram
reamostragens dos dados em que o genoma foi selecionado. Consequência: 13 dos
15 genomas produzidos tinham Sortino walk-forward negativo, e o fitness
in-sample tinha poder preditivo NEGATIVO out-of-sample.

Este módulo define uma fronteira temporal fixa. Regra operacional:

  * Evolução, fitness, WFM, MC, SPP, CPCV, tuning de qualquer natureza
    → leem SOMENTE `timestamp <= TRAIN_END_MS`.
  * O holdout (`timestamp > TRAIN_END_MS`) é lido UMA vez, na avaliação final,
    e o resultado é final. Re-otimizar depois de olhar queima o holdout.

A fronteira é uma CONSTANTE, não `now() - 180d`. Se fosse relativa, cada
execução deslocaria a janela e o "holdout" iria vazando para o treino.

Ver HOLDOUT_LOCK.md na raiz do projeto para as datas exatas e o hash.
"""
from __future__ import annotations

import datetime as dt
import os
from typing import Optional

import pandas as pd

# ─── A fronteira ────────────────────────────────────────────────────────────
# Último instante que a evolução pode ver. Tudo DEPOIS disto é holdout.
# 2026-03-31 23:59:59.999 UTC
TRAIN_END_MS: int = 1775001599999

# Início do holdout = 2026-04-01 00:00:00 UTC
HOLDOUT_START_MS: int = TRAIN_END_MS + 1

# Fim nominal do holdout (para registro; a leitura usa o que existir na base).
# 2026-09-29 00:00:00 UTC
HOLDOUT_END_MS: int = 1790640000000

HOLDOUT_DAYS: int = round((HOLDOUT_END_MS - HOLDOUT_START_MS) / 86_400_000)


class HoldoutViolation(RuntimeError):
    """Levantada quando dados do holdout aparecem num caminho de treino/tuning."""


def _fmt(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )


def train_end_ms() -> int:
    """Timestamp máximo legível por qualquer caminho de treino/otimização."""
    return TRAIN_END_MS


def holdout_start_ms() -> int:
    return HOLDOUT_START_MS


def describe() -> str:
    return (
        f"treino  <= {_fmt(TRAIN_END_MS)}\n"
        f"holdout >= {_fmt(HOLDOUT_START_MS)}  ({HOLDOUT_DAYS} dias nominais)"
    )


def holdout_unlocked() -> bool:
    """
    True somente quando o operador destrancou o holdout explicitamente via
    `ECONO_UNLOCK_HOLDOUT=1`. Nenhum código de evolução deve setar isto.
    """
    return os.environ.get("ECONO_UNLOCK_HOLDOUT", "").strip() in ("1", "true", "True")


def assert_train_only(df: Optional[pd.DataFrame], context: str = "") -> None:
    """
    Falha se `df` contiver qualquer barra do holdout.

    Chamado nos pontos de entrada de fitness/validação. É a rede de segurança
    para o caso de alguém passar um DataFrame montado por fora do
    `get_klines_central`.
    """
    if df is None or len(df) == 0 or holdout_unlocked():
        return
    ts = None
    if "timestamp" in getattr(df, "columns", []):
        ts = pd.to_numeric(df["timestamp"], errors="coerce").max()
    elif isinstance(getattr(df, "index", None), pd.DatetimeIndex):
        ts = df.index.max().value // 1_000_000
    if ts is None or pd.isna(ts):
        return
    if int(ts) > TRAIN_END_MS:
        raise HoldoutViolation(
            f"{context or 'caminho de treino'} recebeu dados do holdout: "
            f"ultima barra {_fmt(int(ts))} > fronteira {_fmt(TRAIN_END_MS)}. "
            f"Use include_holdout=True apenas na avaliacao final."
        )
