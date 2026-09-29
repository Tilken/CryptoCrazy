"""
Detector de Bolhas via LPPLS (Log-Periodic Power Law Singularity).

Modela oscilações log-periódicas que precedem crashes/pumps parabólicos.
Usa biblioteca lppls com CMA-ES para fit do modelo não-linear.

Referência: Sornette, D. "Why Stock Markets Crash" (2003).
"""
import logging
import time as _time
from dataclasses import dataclass, asdict, field
from typing import Optional, List, Dict

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class BubblePoint:
    """Single point in the bubble confidence timeline."""
    timestamp: int          # Unix ms
    price: float
    positive_conf: float    # Confidence of positive bubble [0, 1]
    negative_conf: float    # Confidence of negative bubble [0, 1]


@dataclass
class BubbleAnalysis:
    """Full LPPLS analysis result."""
    symbol: str
    timeframe: str
    points: List[BubblePoint] = field(default_factory=list)
    current_regime: str = "normal"     # normal | positive_bubble | negative_bubble | critical
    max_confidence: float = 0.0
    analysis_time_sec: float = 0.0
    error: Optional[str] = None


# In-memory cache of completed analyses
_bubble_cache: Dict[str, BubbleAnalysis] = {}
_running_analyses: Dict[str, dict] = {}  # task_id -> {"status": ..., "error": ...}


def run_lppls_analysis(
    symbol: str,
    prices: np.ndarray,
    timestamps: np.ndarray,
    task_id: str,
    window_size: int = 120,
    smallest_window: int = 20,
) -> BubbleAnalysis:
    """
    Run LPPLS nested fits on daily/4h data.

    CPU-intensive (1-5 min). Must run in background thread.

    Args:
        symbol: Asset symbol
        prices: Close prices array
        timestamps: Corresponding timestamps (unix ms)
        task_id: For status tracking
        window_size: Max lookback window in data points
        smallest_window: Smallest sub-window
    """
    start = _time.time()
    _running_analyses[task_id] = {"status": "running"}

    try:
        from lppls import lppls as lppls_module

        # Cap data to last 500 points for speed (~83 days of 4h data)
        MAX_POINTS = 500
        if len(prices) > MAX_POINTS:
            prices = prices[-MAX_POINTS:]
            timestamps = timestamps[-MAX_POINTS:]

        n = len(prices)
        if n < smallest_window + 10:
            _running_analyses[task_id] = {"status": "error", "error": f"Dados insuficientes: {n} pontos (minimo {smallest_window + 10})"}
            return BubbleAnalysis(
                symbol=symbol, timeframe="4h",
                error=f"Insufficient data: {n} points (need {smallest_window + 10}+)"
            )

        # lppls expects 2D array: [[time, log_price], ...]
        # F9 fix: use real timestamps (days since start) instead of linear 0,1,2,...
        # This ensures tc (critical time) corresponds to actual dates
        ts_sec = timestamps.astype(np.float64) / 1000.0  # unix ms -> seconds
        t0 = ts_sec[0]
        time_ordinals = (ts_sec - t0) / 86400.0 + 1.0  # days since start, offset by 1.0 (LPPLS requires t > 0)
        log_prices = np.log(prices.astype(float))
        data = np.array([time_ordinals, log_prices])

        model = lppls_module.LPPLS(observations=data)

        # Run nested fits for sliding window bubble detection
        # workers=1 on Windows to avoid multiprocessing issues
        # outer_increment=10 for speed (vs 5 default)
        actual_window = min(window_size, n - smallest_window)
        _running_analyses[task_id] = {"status": "running", "detail": f"Fitting LPPLS ({n} pontos, janela {actual_window})..."}

        res = model.mp_compute_nested_fits(
            workers=1,
            window_size=actual_window,
            smallest_window_size=smallest_window,
            outer_increment=10,
            inner_increment=5,
        )

        # compute_indicators returns positive/negative bubble confidence
        indicators = model.compute_indicators(res)

        # Build timeline
        points = []
        n_ind = len(indicators)
        for i in range(n_ind):
            # Map indicator index back to data index
            idx = min(n - n_ind + i, n - 1)
            idx = max(0, idx)

            row = indicators.iloc[i]
            pos_conf = float(row.get("pos_conf", row.get("positive_confidence", 0.0)))
            neg_conf = float(row.get("neg_conf", row.get("negative_confidence", 0.0)))

            points.append(BubblePoint(
                timestamp=int(timestamps[idx]),
                price=float(prices[idx]),
                positive_conf=np.clip(pos_conf, 0.0, 1.0),
                negative_conf=np.clip(neg_conf, 0.0, 1.0),
            ))

        # Determine current regime from last N points
        if points:
            # Average confidence over last 5 points for stability
            recent = points[-min(5, len(points)):]
            avg_pos = np.mean([p.positive_conf for p in recent])
            avg_neg = np.mean([p.negative_conf for p in recent])

            if avg_pos > 0.8 or avg_neg > 0.8:
                regime = "critical"
            elif avg_pos > 0.5:
                regime = "positive_bubble"
            elif avg_neg > 0.5:
                regime = "negative_bubble"
            else:
                regime = "normal"
            max_conf = float(max(avg_pos, avg_neg))
        else:
            regime = "normal"
            max_conf = 0.0

        elapsed = _time.time() - start
        analysis = BubbleAnalysis(
            symbol=symbol,
            timeframe="4h",
            points=points,
            current_regime=regime,
            max_confidence=round(max_conf, 4),
            analysis_time_sec=round(elapsed, 2),
        )

        _bubble_cache[symbol] = analysis
        _running_analyses[task_id] = {"status": "done"}
        logger.info(f"LPPLS analysis done for {symbol}: regime={regime}, "
                     f"confidence={max_conf:.2f}, elapsed={elapsed:.1f}s")
        return analysis

    except ImportError:
        logger.error("lppls library not installed. Run: pip install lppls")
        _running_analyses[task_id] = {"status": "error", "error": "lppls nao instalado. Rode: pip install lppls"}
        return BubbleAnalysis(
            symbol=symbol, timeframe="4h",
            error="lppls library not installed. Run: pip install lppls"
        )
    except Exception as e:
        logger.error(f"LPPLS analysis failed for {symbol}: {e}", exc_info=True)
        _running_analyses[task_id] = {"status": "error", "error": str(e)}
        return BubbleAnalysis(
            symbol=symbol, timeframe="4h", error=str(e)
        )


def get_bubble_status(symbol: str) -> Optional[BubbleAnalysis]:
    """Get cached bubble analysis for a symbol."""
    return _bubble_cache.get(symbol.upper())


def get_analysis_task_status(task_id: str) -> dict:
    """Get status of a running analysis."""
    info = _running_analyses.get(task_id)
    if info is None:
        return {"status": "not_found"}
    return info
