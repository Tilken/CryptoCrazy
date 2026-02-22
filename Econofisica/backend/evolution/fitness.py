"""
Avaliador de fitness para genomas de estratégia.

Fitness composto (pesos rebalanceados v2):
  0.35 × sharpe_norm
  0.15 × calibration_bonus
  0.15 × profit_factor_norm
  - 0.15 × max_drawdown/100
  - 0.20 × trade_penalty²         ← penalidade QUADRÁTICA, mais agressiva

Hard floor: n_trades < 10 → fitness = -1.0

Suporta LONG e SHORT trades (duplica oportunidades de trade).

Walk-forward validation: fitness calculado no out-of-sample (últimos 30%).
Suporta rolling walk-forward via evaluate_genome_walk_forward().

─── Otimizações de velocidade ────────────────────────────────────────────────
1. Imports no topo do módulo (não dentro do loop).
2. Kalman pré-computado UMA VEZ para o dataset completo (O(n) vs O(n²)).
3. Janela de lookback fixa para strategy.compute (evita df crescente + .copy()).
4. Cache de features físicas: recomputa apenas a cada PHYSICS_INTERVAL barras.
5. returns_full pré-computado antes do loop.
"""
import logging
import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Optional, List

from backend.core.strategies import get_strategy
from backend.core.strategies.base import BaseStrategy
from backend.core.physics.features import PhysicsFeatures
from backend.core.probability.scorer import TradeScorer, ScorerWeights
from backend.core.probability.calibration import brier_score
from backend.evolution.genome import StrategyGenome

logger = logging.getLogger(__name__)

# Intervalo de atualização das features físicas (em barras).
_PHYSICS_INTERVAL = 10

# Janela de lookback mínima para strategy.compute.
_MIN_LOOKBACK = 200

# Mínimo de trades para não cair no hard floor de fitness
_MIN_TRADES_FLOOR = 10

# Threshold de trade count para penalidade quadrática (trades < 50 = penalizado)
_TRADE_TARGET = 50


@dataclass
class FitnessResult:
    genome_id: str
    fitness: float
    sharpe: float
    brier_score: float
    max_drawdown: float
    n_trades: int
    profit_factor: float
    win_rate: float
    total_return_pct: float
    n_longs: int = 0
    n_shorts: int = 0
    error: Optional[str] = None


# Pesos do fitness (rebalanceados v2 — mais peso em trade count e drawdown)
W_SHARPE = 0.35
W_CALIBRATION = 0.15
W_PROFIT_FACTOR = 0.15
W_DRAWDOWN = 0.15
W_TRADE_COUNT = 0.20


def _compute_sharpe(returns: list, periods_per_year: int = 252) -> float:
    if len(returns) < 2:
        return 0.0
    r = np.array(returns, dtype=float)
    std = np.std(r, ddof=1)
    if std < 1e-10:
        return 0.0
    return float((np.mean(r) / std) * np.sqrt(periods_per_year))


def _compute_max_drawdown(equity_curve: list) -> float:
    if not equity_curve:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for val in equity_curve:
        peak = max(peak, val)
        dd = (peak - val) / peak * 100 if peak > 0 else 0
        max_dd = max(max_dd, dd)
    return max_dd


def _profit_factor(trades: list) -> float:
    gains = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    losses = sum(abs(t["pnl"]) for t in trades if t["pnl"] < 0)
    if losses < 1e-10:
        return gains if gains > 0 else 1.0
    return gains / losses


def _compute_physics_block(
    genome: StrategyGenome,
    prices: np.ndarray,
    returns_full: np.ndarray,
    i: int,
    highs: np.ndarray = None,
    lows: np.ndarray = None,
    opens: np.ndarray = None,
    volumes: np.ndarray = None,
) -> tuple:
    """Computa features físicas para uma barra. Retorna tupla de 12 valores."""
    h_win = min(int(genome.hurst_window), i + 1)
    close_win = prices[max(0, i + 1 - h_win):i + 1]
    ret_50 = returns_full[max(0, i - 50):i]

    hurst = BaseStrategy.hurst_exponent(close_win) if len(close_win) >= 8 else 0.5
    entropy = BaseStrategy.shannon_entropy(ret_50) if len(ret_50) > 1 else 0.5

    dfa_a = 0.5
    if genome.use_dfa >= 0.5:
        ret_dfa = returns_full[max(0, i - 200):i]
        if len(ret_dfa) >= 40:
            dfa_a = PhysicsFeatures.dfa(ret_dfa)

    vr = 1.0
    if i >= 64:
        close_vr = prices[max(0, i + 1 - 70):i + 1]
        vr = PhysicsFeatures.volatility_regime(close_vr).vol_ratio

    rs = 0.5
    if genome.multi_scale >= 0.5 and i >= 30:
        close_ms = prices[max(0, i + 1 - 350):i + 1]
        rs = PhysicsFeatures.multi_scale_hurst(close_ms).regime_stability

    lt = 3.0
    if i >= 20:
        lt = PhysicsFeatures.levy_tail_index(returns_full[max(0, i - 100):i])

    ts = 0.5
    ret_ts = returns_full[max(0, i - 100):i]
    if len(ret_ts) >= 10:
        ts = PhysicsFeatures.tsallis_entropy(ret_ts)

    ly = 0.0
    if genome.use_lyapunov >= 0.5:
        close_ly = prices[max(0, i + 1 - 150):i + 1]
        if len(close_ly) >= 20:
            ly = PhysicsFeatures.lyapunov_exponent(close_ly)

    pb = 1.0
    if genome.use_psd >= 0.5:
        ret_psd = returns_full[max(0, i - 200):i]
        if len(ret_psd) >= 32:
            pb = PhysicsFeatures.psd_beta(ret_psd)

    # Autocorrelacao dos retornos
    autocorr = 0.0
    ret_ac = returns_full[max(0, i - 60):i]
    if len(ret_ac) >= 12:
        autocorr = PhysicsFeatures.return_autocorrelation(ret_ac)

    # Realized skewness
    skewness = 0.0
    ret_sk = returns_full[max(0, i - 60):i]
    if len(ret_sk) >= 10:
        skewness = PhysicsFeatures.realized_skewness(ret_sk)

    # Amihud illiquidity
    illiquidity = 0.0
    if volumes is not None and i >= 10:
        ret_am = returns_full[max(0, i - 20):i]
        vol_am = volumes[max(0, i - 20):i]
        if len(ret_am) >= 5 and len(vol_am) >= 5:
            illiquidity = PhysicsFeatures.amihud_illiquidity(ret_am, vol_am)

    return (hurst, entropy, dfa_a, vr, rs, lt, ts, ly, pb, autocorr, skewness, illiquidity)


def _evaluate_single_window(
    genome: StrategyGenome,
    df,
    start_idx: int,
    end_idx: int,
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
) -> FitnessResult:
    """
    Avalia um genoma em uma janela específica do DataFrame.

    Args:
        genome: Genoma a avaliar
        df: DataFrame COMPLETO com OHLCV
        start_idx: Índice inicial da janela OOS (inclusive)
        end_idx: Índice final da janela OOS (exclusive)
        capital: Capital inicial
        position_size: Tamanho de posição em USDT
        periods_per_year: Para Sharpe anualizado
    """
    try:
        strategy_params = genome.get_strategy_params()
        strategy = get_strategy("combined", strategy_params)

        scorer = TradeScorer(ScorerWeights(
            w_hurst=genome.w_hurst,
            w_entropy=genome.w_entropy,
            w_kalman=genome.w_kalman,
            w_dfa=genome.w_dfa,
            w_vol=genome.w_vol,
            w_stability=genome.w_stability,
            w_tsallis=genome.w_tsallis,
            w_lyapunov=genome.w_lyapunov,
            w_psd=genome.w_psd,
            w_autocorr=genome.w_autocorr,
        ))

        n = len(df)
        warmup = max(strategy.params.get("warmup", 50) + 10, int(genome.hurst_window) + 10)

        actual_start = max(warmup, start_idx)
        if actual_start >= end_idx or (end_idx - actual_start) < 20:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=100.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
                error="Janela OOS insuficiente",
            )

        prices = df["close"].values
        highs = df["high"].values
        lows = df["low"].values
        opens = df["open"].values
        volumes = df["volume"].values if "volume" in df.columns else None
        timestamps = df.index.values # DatetimeIndex como numpy array

        # Sincronização Macro (Pré-calculada)
        macro_prices = None
        macro_indices = None
        if macro_df is not None:
            macro_prices = macro_df["close"].values
            macro_ts = macro_df.index.values
            # Para cada ponto em df, encontra o último índice disponível em macro_df
            macro_indices = np.searchsorted(macro_ts, timestamps, side='right') - 1

        # ── Pré-computação ──────────────────────────────────────────────────
        returns_full = np.diff(np.log(prices + 1e-10))

        # Kalman filter full-pass para pre-computar precos justos
        kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)

        # Lookback para slicing de sub-dataframes
        lookback = max(500, warmup + 50)

        # Cache de features fisicas (reset por janela)
        _phys_cache = {}

        # Estado do backtest
        cap = capital
        position = None
        trades = []
        equity = [cap]
        trade_returns = []
        n_longs = 0
        n_shorts = 0
        p_win_predictions = []
        outcomes = []

        for i in range(actual_start, min(end_idx, n)):
            # ── Sinal de estratégia com fatiamento NumPy ──
            lb_start = max(0, i + 1 - lookback)
            # sub_df_lite: passamos apenas o necessário ou criamos um view NumPy
            # Para manter compatibilidade com strategy.compute(df), usamos o slice do df, 
            # mas o loop pesado de features já usa NumPy.
            sub_df = df.iloc[lb_start:i + 1]
            
            sub_macro_df = None
            if macro_df is not None and macro_indices is not None:
                mi = macro_indices[i]
                if mi >= 0:
                    sub_macro_df = macro_df.iloc[:mi + 1]
            
            signal = strategy.compute(sub_df, macro_df=sub_macro_df)

            current_price = float(prices[i])
            high_price = float(highs[i])
            low_price = float(lows[i])

            # ── Verifica stops (LONG e SHORT) ────────────────────────────────
            if position:
                if position["direction"] == "long":
                    sl_hit = position["sl"] and low_price <= position["sl"]
                    tp_hit = position["tp"] and high_price >= position["tp"]
                else:  # short
                    sl_hit = position["sl"] and high_price >= position["sl"]
                    tp_hit = position["tp"] and low_price <= position["tp"]

                if sl_hit or tp_hit:
                    exit_price = position["sl"] if sl_hit else position["tp"]
                    if position["direction"] == "long":
                        pnl = (exit_price - position["entry_price"]) * position["quantity"]
                    else:  # short
                        pnl = (position["entry_price"] - exit_price) * position["quantity"]
                    cap += position["usdt_in"] + pnl
                    pnl_pct = pnl / position["usdt_in"]
                    trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": position["direction"]})
                    trade_returns.append(pnl_pct)
                    equity.append(cap)
                    if position.get("p_win") is not None:
                        p_win_predictions.append(position["p_win"])
                        outcomes.append(1 if pnl > 0 else 0)
                    position = None
                    continue

            # ── Features físicas com cache ────────────────────────────────────
            block = i // _PHYSICS_INTERVAL
            if block not in _phys_cache:
                _phys_cache[block] = _compute_physics_block(
                    genome, prices, returns_full, i,
                    highs=highs, lows=lows, opens=opens, volumes=volumes,
                )

            hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity = _phys_cache[block]

            # Kalman deviation pré-computado
            fair_price = float(kalman_xs_full[i])
            kalman_std = max(
                np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
            )
            kalman_deviation = (current_price - fair_price) / kalman_std

            features = {
                "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                "psd_beta": psd_b,
                "autocorrelation": autocorr,
            }

            p_win, _ = scorer.score(features, signal.action)

            # ── Leverage dinâmico baseado em confiança ──────────────────────
            effective_leverage = 1.0
            if genome.max_leverage > 1.01:
                # Cap duro no backend (TIER 2 roadmap)
                max_lev_allowed = min(float(genome.max_leverage), 10.0)
                
                p_excess = max(0.0, p_win - genome.leverage_confidence_floor)
                p_range = max(0.01, 1.0 - genome.leverage_confidence_floor)
                lev_ratio = min(1.0, p_excess / p_range)
                effective_leverage = 1.0 + (max_lev_allowed - 1.0) * lev_ratio

            # ── Risk modifiers: skewness e illiquidity ────────────────────────
            risk_mult = 1.0
            # Realized skewness < -1.0 → reduz posicao em 25% (crash risk)
            if skewness < -1.0:
                risk_mult *= 0.75
            # Amihud illiquidity > 0.7 → aplica 0.1% slippage extra por trade
            slippage_extra = 0.001 if illiquidity > 0.7 else 0.0

            # ── Executa trades: LONG e SHORT ─────────────────────────────────

            # ABRIR LONG: sinal buy, sem posição, P(win) >= threshold
            if signal.action == "buy" and position is None and p_win >= genome.p_min_threshold:
                usdt = min(position_size * effective_leverage * risk_mult, cap)
                if usdt > 1.0:
                    sl = current_price * (1 - genome.stop_loss_pct / 100)
                    tp = current_price * (1 + genome.take_profit_pct / 100)
                    qty = usdt / current_price
                    cap -= usdt
                    position = {
                        "direction": "long",
                        "entry_price": current_price,
                        "quantity": qty,
                        "usdt_in": usdt,
                        "sl": sl, "tp": tp,
                        "p_win": p_win,
                    }
                    n_longs += 1

            # FECHAR LONG: sinal sell com posição long aberta
            elif signal.action == "sell" and position and position["direction"] == "long":
                exit_p = current_price * (1 - slippage_extra)
                pnl = (exit_p - position["entry_price"]) * position["quantity"]
                cap += position["usdt_in"] + pnl
                pnl_pct = pnl / position["usdt_in"]
                trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": "long"})
                trade_returns.append(pnl_pct)
                equity.append(cap)
                if position.get("p_win") is not None:
                    p_win_predictions.append(position["p_win"])
                    outcomes.append(1 if pnl > 0 else 0)
                position = None

            # ABRIR SHORT: sinal sell, sem posição, P(win) >= threshold
            elif signal.action == "sell" and position is None and p_win >= genome.p_min_threshold:
                usdt = min(position_size * effective_leverage * risk_mult, cap)
                if usdt > 1.0:
                    # SHORT: SL acima da entrada, TP abaixo
                    sl = current_price * (1 + genome.stop_loss_pct / 100)
                    tp = current_price * (1 - genome.take_profit_pct / 100)
                    qty = usdt / current_price
                    cap -= usdt
                    position = {
                        "direction": "short",
                        "entry_price": current_price,
                        "quantity": qty,
                        "usdt_in": usdt,
                        "sl": sl, "tp": tp,
                        "p_win": p_win,
                    }
                    n_shorts += 1

            # FECHAR SHORT: sinal buy com posição short aberta
            elif signal.action == "buy" and position and position["direction"] == "short":
                exit_p = current_price * (1 + slippage_extra)
                pnl = (position["entry_price"] - exit_p) * position["quantity"]
                cap += position["usdt_in"] + pnl
                pnl_pct = pnl / position["usdt_in"]
                trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": "short"})
                trade_returns.append(pnl_pct)
                equity.append(cap)
                if position.get("p_win") is not None:
                    p_win_predictions.append(position["p_win"])
                    outcomes.append(1 if pnl > 0 else 0)
                position = None

        # Fecha posição final
        if position:
            last_price = float(prices[min(end_idx - 1, n - 1)])
            if position["direction"] == "long":
                pnl = (last_price - position["entry_price"]) * position["quantity"]
            else:
                pnl = (position["entry_price"] - last_price) * position["quantity"]
            cap += position["usdt_in"] + pnl
            pnl_pct = pnl / position["usdt_in"]
            trades.append({"pnl": pnl, "pnl_pct": pnl_pct, "dir": position["direction"]})
            trade_returns.append(pnl_pct)
            equity.append(cap)
            if position.get("p_win") is not None:
                p_win_predictions.append(position["p_win"])
                outcomes.append(1 if pnl > 0 else 0)

        if len(trades) == 0:
            return FitnessResult(
                genome_id=genome.genome_id, fitness=-5.0, sharpe=0.0,
                brier_score=0.25, max_drawdown=0.0, n_trades=0,
                profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            )

        # ── Métricas ────────────────────────────────────────────────────────
        sharpe = _compute_sharpe(trade_returns, periods_per_year)
        max_dd = _compute_max_drawdown(equity)
        pf = _profit_factor(trades)
        win_rate = len([t for t in trades if t["pnl"] > 0]) / len(trades)
        total_ret = (cap - capital) / capital * 100
        bs = brier_score(p_win_predictions, outcomes) if p_win_predictions else 0.25

        # ── Fitness composto ─────────────────────────────────────────────────
        sharpe_norm = max(min(sharpe / 3.0, 1.0), -1.0)
        pf_norm = max(min((pf - 1.0) / 2.0, 1.0), -1.0)
        dd_penalty = max_dd / 100.0
        calibration_bonus = (1.0 - bs) - 0.75

        # Penalidade quadrática por poucos trades (mais agressiva)
        trade_penalty = max(0.0, 1.0 - len(trades) / _TRADE_TARGET) ** 2

        fitness = (
            W_SHARPE * sharpe_norm
            + W_CALIBRATION * calibration_bonus
            + W_PROFIT_FACTOR * pf_norm
            - W_DRAWDOWN * dd_penalty
            - W_TRADE_COUNT * trade_penalty
        )

        # ── Hard floor: poucas trades demais ─────────────────────────────────
        if len(trades) < _MIN_TRADES_FLOOR:
            fitness = min(fitness, -1.0)

        return FitnessResult(
            genome_id=genome.genome_id,
            fitness=round(float(fitness), 4),
            sharpe=round(float(sharpe), 4),
            brier_score=round(float(bs), 4),
            max_drawdown=round(float(max_dd), 4),
            n_trades=len(trades),
            profit_factor=round(float(pf), 4),
            win_rate=round(float(win_rate), 4),
            total_return_pct=round(float(total_ret), 4),
            n_longs=n_longs,
            n_shorts=n_shorts,
        )

    except Exception as e:
        logger.error(f"Erro ao avaliar genoma {genome.genome_id}: {e}", exc_info=True)
        return FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=0.25, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            error=str(e),
        )


def evaluate_genome(
    genome: StrategyGenome,
    df,
    capital: float = 1000.0,
    position_size: float = 100.0,
    train_split: float = 0.70,
    periods_per_year: int = 252,
    macro_df: Optional[pd.DataFrame] = None,
) -> FitnessResult:
    """
    Avalia um genoma com split único (backward compatible).

    70% treino / 30% OOS.
    """
    n = len(df)
    split_idx = int(n * train_split)
    return _evaluate_single_window(
        genome, df,
        start_idx=split_idx,
        end_idx=n,
        capital=capital,
        position_size=position_size,
        periods_per_year=periods_per_year,
        macro_df=macro_df,
    )


def evaluate_genome_walk_forward(
    genome: StrategyGenome,
    df,
    windows: List[tuple],
    capital: float = 1000.0,
    position_size: float = 100.0,
    periods_per_year: int = 252,
    aggregation: str = "mean",
    macro_df: Optional[pd.DataFrame] = None,
) -> FitnessResult:
    """
    Avalia um genoma em múltiplas janelas de walk-forward.
    """
    if not windows:
        return evaluate_genome(genome, df, capital, position_size, macro_df=macro_df)

    results = []
    for _, _, test_start, test_end in windows:
        result = _evaluate_single_window(
            genome, df,
            start_idx=test_start,
            end_idx=test_end,
            capital=capital,
            position_size=position_size,
            periods_per_year=periods_per_year,
            macro_df=macro_df,
        )
        results.append(result)

    # Filtra resultados com erro
    valid = [r for r in results if r.error is None]
    if not valid:
        return results[0] if results else FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=0.25, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            error="Todas as janelas falharam",
        )

    fitnesses = [r.fitness for r in valid]

    if aggregation == "min":
        agg_fitness = min(fitnesses)
    elif aggregation == "median":
        agg_fitness = float(np.median(fitnesses))
    else:  # mean
        agg_fitness = float(np.mean(fitnesses))

    # Métricas agregadas
    total_trades = sum(r.n_trades for r in valid)
    avg_sharpe = float(np.mean([r.sharpe for r in valid]))
    worst_dd = max(r.max_drawdown for r in valid)
    avg_pf = float(np.mean([r.profit_factor for r in valid]))
    avg_wr = float(np.mean([r.win_rate for r in valid]))
    avg_ret = float(np.mean([r.total_return_pct for r in valid]))
    avg_bs = float(np.mean([r.brier_score for r in valid]))
    total_longs = sum(r.n_longs for r in valid)
    total_shorts = sum(r.n_shorts for r in valid)

    # Hard floor: se total de trades < threshold, penaliza
    if total_trades < _MIN_TRADES_FLOOR:
        agg_fitness = min(agg_fitness, -1.0)

    return FitnessResult(
        genome_id=genome.genome_id,
        fitness=round(float(agg_fitness), 4),
        sharpe=round(avg_sharpe, 4),
        brier_score=round(avg_bs, 4),
        max_drawdown=round(worst_dd, 4),
        n_trades=total_trades,
        profit_factor=round(avg_pf, 4),
        win_rate=round(avg_wr, 4),
        total_return_pct=round(avg_ret, 4),
        n_longs=total_longs,
        n_shorts=total_shorts,
    )
