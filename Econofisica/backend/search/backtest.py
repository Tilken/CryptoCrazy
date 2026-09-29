"""
Backtester vetorizado baseado em POSIÇÃO — núcleo da busca larga (Semana 2).

Contrato: uma família de estratégia produz um vetor `pos` com a posição
desejada por barra em [-1, +1]. Este módulo converte isso em retornos de
equity líquidos de custos, e daí em métricas.

Por que não reusar `evolution/fitness.py`: aquele caminho é acoplado ao genoma
de 44 genes, ao `scorer` probabilístico e ao loop event-driven com SL/TP
intrabar. Para varrer MUITAS hipóteses de MUITAS famílias o que se precisa é um
avaliador pequeno, puro e rápido, que qualquer família alimente com um vetor de
posição. Os dois coexistem: o antigo continua servindo a tese do Kalman.

LIMITAÇÃO ASSUMIDA: é um backtest baseado em retornos, sem SL/TP intrabar. Uma
barra de 4h com um movimento adverso de 10% seguido de recuperação aparece aqui
como o retorno de fechamento, sem o stop ter sido tocado. Isso torna o
resultado OTIMISTA para estratégias que dependem de stops apertados e
essencialmente neutro para as que operam no fechamento. A leitura do holdout
usa o mesmo modelo nos dois lados, então a comparação IS vs OOS é justa.

Custos modelados:
  * fee + slippage por mudança de posição, proporcionais ao |Δpos| (uma
    inversão de +1 para -1 paga 2x, o que é correto);
  * funding por barra em que há posição, com sinal: long paga, short recebe.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

try:
    from numba import njit

    _HAS_NUMBA = True
except Exception:  # pragma: no cover
    _HAS_NUMBA = False

    def njit(*a, **k):  # type: ignore
        def deco(f):
            return f

        return deco if not a else a[0]


# Custos default: Bybit VIP0 taker 0,055%/lado + 0,05% slippage.
DEFAULT_FEE_PER_SIDE = 0.00055
DEFAULT_SLIPPAGE_PER_SIDE = 0.0005
# Funding de perp: 0,01%/8h é o piso da faixa observada (0,01-0,07%).
DEFAULT_FUNDING_8H = 0.0001

_MINUTES_PER_YEAR = 365.0 * 24.0 * 60.0


@dataclass
class BacktestResult:
    n_bars: int = 0
    n_trades: int = 0
    trades_per_year: float = 0.0
    total_return_pct: float = 0.0
    sharpe: float = 0.0            # anualizado pela taxa REAL de barras
    sortino: float = 0.0
    sharpe_per_obs: float = 0.0    # por barra — escala correta para o DSR
    max_drawdown_pct: float = 0.0
    profit_factor: float = 0.0
    win_rate: float = 0.0
    exposure: float = 0.0          # fração de barras com posição
    gross_return_pct: float = 0.0  # antes de custos
    cost_drag_pct: float = 0.0     # custo total em pontos de retorno
    funding_pct: float = 0.0
    equity: Optional[np.ndarray] = field(default=None, repr=False)
    bar_returns: Optional[np.ndarray] = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {
            k: (round(float(v), 6) if isinstance(v, (int, float, np.floating)) else None)
            for k, v in self.__dict__.items()
            if k not in ("equity", "bar_returns")
        }


@njit(cache=True, fastmath=True)
def _apply_positions(pos, pct, cost_per_unit, funding_per_bar):
    """
    Converte posições em retornos de equity líquidos.

    pos[i]  : posição mantida DURANTE a barra i (decidida no fechamento de i-1)
    pct[i]  : retorno percentual do preço na barra i
    Retorna (net, gross, cost, fund) como arrays por barra.
    """
    n = pos.shape[0]
    net = np.zeros(n, dtype=np.float64)
    gross = np.zeros(n, dtype=np.float64)
    cost = np.zeros(n, dtype=np.float64)
    fund = np.zeros(n, dtype=np.float64)
    prev = 0.0
    for i in range(n):
        p = pos[i]
        g = p * pct[i]
        # custo de transacao proporcional ao tamanho da mudanca de posicao
        c = abs(p - prev) * cost_per_unit
        # funding: long paga (custo positivo), short recebe (negativo)
        f = p * funding_per_bar
        net[i] = g - c - f
        gross[i] = g
        cost[i] = c
        fund[i] = f
        prev = p
    return net, gross, cost, fund


def _max_drawdown(equity: np.ndarray) -> float:
    if equity.size < 2:
        return 0.0
    peak = np.maximum.accumulate(equity)
    dd = (peak - equity) / np.maximum(peak, 1e-12)
    return float(np.max(dd) * 100.0)


def _trade_stats(pos: np.ndarray, net: np.ndarray):
    """
    Agrupa barras em TRADES por SINAL da posição, não por valor exato.

    Bug corrigido na primeira execução da Semana 2: agrupar por valor exato
    contava um "trade" a cada barra, porque o sizing por volatilidade-alvo muda
    o TAMANHO da posição continuamente. `ma_cross` aparecia com 4.418 trades em
    5.705 barras — um por barra. Um trade é um período contíguo do MESMO LADO
    (long ou short); redimensionar dentro dele não abre trade novo.
    """
    n = pos.size
    sign = np.sign(pos)
    pnls = []
    i = 0
    while i < n:
        if sign[i] == 0.0:
            i += 1
            continue
        j = i
        acc = 0.0
        cur = sign[i]
        while j < n and sign[j] == cur:
            acc += net[j]
            j += 1
        pnls.append(acc)
        i = j
    return len(pnls), np.asarray(pnls, dtype=float)


def apply_rebalance_band(pos: np.ndarray, band: float = 0.10, grid: float = 0.05) -> np.ndarray:
    """
    Só muda a posição quando o alvo se afasta mais que `band` do que está em
    carteira, e arredonda para um grid.

    Sem isto, o sizing contínuo por volatilidade-alvo gera micro-rebalanceamento
    a cada barra e o modelo de custo cobra por cada um — um churn que um
    executor real não faria. É prática padrão em portfolio de sinal contínuo, e
    evita que o custo medido seja um artefato da implementação.
    """
    p = np.asarray(pos, dtype=np.float64)
    out = np.zeros_like(p)
    cur = 0.0
    for i in range(p.size):
        tgt = p[i]
        # troca de lado (inclui ir para zero) sempre executa
        if np.sign(tgt) != np.sign(cur) or abs(tgt - cur) > band:
            cur = float(np.round(tgt / grid) * grid) if grid > 0 else float(tgt)
        out[i] = cur
    return out


def run_backtest(
    pct: np.ndarray,
    pos: np.ndarray,
    bar_minutes: float,
    fee_per_side: float = DEFAULT_FEE_PER_SIDE,
    slippage_per_side: float = DEFAULT_SLIPPAGE_PER_SIDE,
    funding_8h: float = DEFAULT_FUNDING_8H,
    keep_curves: bool = False,
    rebalance_band: float = 0.10,
    position_grid: float = 0.05,
) -> BacktestResult:
    """
    `pct`: retornos percentuais do preço por barra (pct[0] deve ser 0).
    `pos`: posição desejada POR BARRA, já defasada pela família (sem look-ahead).
    """
    pct = np.ascontiguousarray(np.nan_to_num(pct, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float64)
    pos = np.ascontiguousarray(np.nan_to_num(pos, nan=0.0, posinf=0.0, neginf=0.0), dtype=np.float64)
    n = min(pct.size, pos.size)
    if n < 10:
        return BacktestResult(n_bars=n)
    pct, pos = pct[:n], np.clip(pos[:n], -1.0, 1.0)
    if rebalance_band > 0.0:
        pos = apply_rebalance_band(pos, rebalance_band, position_grid)

    cost_per_unit = float(fee_per_side + slippage_per_side)
    funding_per_bar = float(funding_8h) * (float(bar_minutes) / 480.0)

    net, gross, cost, fund = _apply_positions(pos, pct, cost_per_unit, funding_per_bar)

    equity = np.cumprod(1.0 + net)
    total_ret = float((equity[-1] - 1.0) * 100.0)

    bars_per_year = _MINUTES_PER_YEAR / max(bar_minutes, 1e-9)
    sd = float(np.std(net, ddof=1)) if n > 1 else 0.0
    mean = float(np.mean(net))
    sharpe_obs = (mean / sd) if sd > 1e-15 else 0.0
    sharpe = sharpe_obs * np.sqrt(bars_per_year)

    downside = net[net < 0.0]
    if downside.size >= 3:
        dstd = float(np.sqrt(np.mean(downside**2)))
    else:
        dstd = sd
    sortino = (mean / dstd * np.sqrt(bars_per_year)) if dstd > 1e-15 else 0.0

    n_trades, trade_pnls = _trade_stats(pos, net)
    if trade_pnls.size:
        wins = trade_pnls[trade_pnls > 0].sum()
        losses = -trade_pnls[trade_pnls < 0].sum()
        pf = float(wins / losses) if losses > 1e-15 else (float(wins) if wins > 0 else 0.0)
        wr = float((trade_pnls > 0).mean())
    else:
        pf, wr = 0.0, 0.0

    years = n * bar_minutes / _MINUTES_PER_YEAR
    return BacktestResult(
        n_bars=n,
        n_trades=n_trades,
        trades_per_year=float(n_trades / years) if years > 1e-9 else 0.0,
        total_return_pct=total_ret,
        sharpe=float(sharpe),
        sortino=float(sortino),
        sharpe_per_obs=float(sharpe_obs),
        max_drawdown_pct=_max_drawdown(equity),
        profit_factor=pf,
        win_rate=wr,
        exposure=float(np.mean(np.abs(pos) > 1e-12)),
        gross_return_pct=float(np.sum(gross) * 100.0),
        cost_drag_pct=float(np.sum(cost) * 100.0),
        funding_pct=float(np.sum(fund) * 100.0),
        equity=equity if keep_curves else None,
        bar_returns=net if keep_curves else None,
    )


def pct_change(close: np.ndarray) -> np.ndarray:
    """Retornos percentuais com pct[0] = 0."""
    c = np.asarray(close, dtype=np.float64)
    out = np.zeros_like(c)
    out[1:] = np.diff(c) / np.maximum(c[:-1], 1e-12)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
