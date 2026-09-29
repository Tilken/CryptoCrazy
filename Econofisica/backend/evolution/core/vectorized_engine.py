"""
Turbo Evolution Engine — Sprint 18.

Vectorized backtest + surrogate model + multiprocessing.

Architecture:
  TurboEvolutionEngine.run()
    1. Download & cache data
    2. Pre-compute ALL physics features for ALL bars (once)
    3. Initialize surrogate model (optional)
    4. Run scipy DE with turbo_objective:
         (a) Surrogate pre-screen -> skip if predicted fitness < threshold
         (b) TensorScorer.score_batch() -> p_wins array  (or fallback per-bar scorer)
         (c) Signal generation (vectorized)
         (d) _numba_trade_loop() -> trades & equity
         (e) Metrics calculation -> fitness
    5. Return best genome + stats

Performance targets:
  - Pre-compute features: ~2-5s for 180d 1h data (~4320 bars)
  - Per-evaluation: 50-200ms (vs 3500-4500ms classic = 20-70x speedup)
  - 100 gens x 100 pop = 10,000 evals
  - Total: < 15 min (900s) -> ~90ms/eval average
"""
import asyncio
import logging
import math
import os
import threading
import time
import uuid
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from backend.evolution.core.genome import StrategyGenome, GENOME_BOUNDS, GENOME_KEYS
from backend.evolution.fitness import (
    _numba_trade_loop,
    _compute_sharpe,
    _compute_sortino,
    _compute_max_drawdown,
    _compute_deflated_sharpe,
    _compute_physics_base,
    _compute_physics_block,
    _DEFAULT_FEE_RATE,
    _PHYSICS_INTERVAL,
    _MICRO_INTERVAL,
    _MIN_TRADES_HARD_REJECT,
    _MIN_TRADES_FLOOR,
    FitnessResult,
    W_SHARPE,
    W_CALIBRATION,
    W_PROFIT_FACTOR,
    W_DRAWDOWN,
    W_TRADE_COUNT,
)
from backend.core.probability.calibration import brier_score

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class TurboResult:
    """Result of a turbo evolution run."""
    genome: StrategyGenome
    fitness: float
    sharpe: float
    sortino: float
    n_trades: int
    max_drawdown: float
    total_evaluations: int
    surrogate_skips: int
    wall_time_seconds: float
    eval_time_avg_ms: float      # average time per evaluation
    speedup_vs_classic: float    # estimated speedup factor


@dataclass
class TurboEvoStatus:
    """Real-time status of a turbo evolution task."""
    task_id: str
    status: str = "pending"          # pending | running | done | error
    symbol: str = ""
    generation: int = 0
    max_generations: int = 0
    best_fitness: float = -999.0
    best_sharpe: float = 0.0
    evaluations_total: int = 0
    surrogate_skips: int = 0
    wall_time_seconds: float = 0.0
    phase: str = "init"              # precompute | evolving | done
    error: Optional[str] = None


# Global task registry
_turbo_tasks: Dict[str, TurboEvoStatus] = {}


# ---------------------------------------------------------------------------
# Surrogate Model
# ---------------------------------------------------------------------------

class SurrogateModel:
    """
    LightGBM-based fitness predictor for early pruning.

    Falls back to sklearn GradientBoostingRegressor if LightGBM not available.
    Conservative: only skip if prediction is confidently below threshold.
    """

    def __init__(self, threshold: float = -0.5):
        self._model = None
        self._X: List[np.ndarray] = []
        self._y: List[float] = []
        self._min_samples: int = 50
        self._retrain_interval: int = 20
        self._samples_since_train: int = 0
        self._threshold: float = threshold
        self._std_estimate: float = 0.3   # conservative initial std
        self._use_lgbm: bool = False
        self._lock = threading.Lock()

    def _build_model(self):
        """Create the underlying regressor."""
        try:
            import lightgbm as lgb
            self._use_lgbm = True
            return lgb.LGBMRegressor(
                n_estimators=100,
                max_depth=6,
                learning_rate=0.1,
                n_jobs=1,
                verbose=-1,
            )
        except ImportError:
            pass

        try:
            from sklearn.ensemble import GradientBoostingRegressor
            return GradientBoostingRegressor(
                n_estimators=80,
                max_depth=5,
                learning_rate=0.1,
            )
        except ImportError:
            return None

    def predict(self, genome_vector: np.ndarray) -> Optional[float]:
        """Predict fitness. Returns None if model not ready."""
        with self._lock:
            if self._model is None:
                return None
            try:
                X = genome_vector.reshape(1, -1)
                return float(self._model.predict(X)[0])
            except Exception:
                return None

    def add_sample(self, genome_vector: np.ndarray, fitness: float):
        """Add training sample and retrain periodically."""
        with self._lock:
            self._X.append(genome_vector.copy())
            self._y.append(fitness)
            self._samples_since_train += 1

            # Train initial model or retrain
            should_train = (
                (self._model is None and len(self._X) >= self._min_samples) or
                (self._model is not None and self._samples_since_train >= self._retrain_interval)
            )

            if should_train:
                self._train()

    def _train(self):
        """Train the surrogate model (must hold lock)."""
        model = self._build_model()
        if model is None:
            return

        X = np.array(self._X)
        y = np.array(self._y)

        try:
            model.fit(X, y)
            self._model = model
            self._samples_since_train = 0
            # Update std estimate from residuals
            preds = model.predict(X)
            residuals = y - preds
            self._std_estimate = max(float(np.std(residuals)), 0.05)
        except Exception as e:
            logger.warning(f"Surrogate training failed: {e}")

    def should_skip(self, genome_vector: np.ndarray) -> bool:
        """
        Returns True if predicted fitness is confidently below threshold.

        Conservative: only skip if predicted < threshold - 1*std
        (i.e., even accounting for prediction error, still bad).
        """
        pred = self.predict(genome_vector)
        if pred is None:
            return False
        return pred < (self._threshold - self._std_estimate)


# ---------------------------------------------------------------------------
# Pre-computed features cache
# ---------------------------------------------------------------------------

@dataclass
class PrecomputedFeatures:
    """All genome-independent features, pre-computed for every physics block."""
    # Raw arrays (full dataset)
    prices: np.ndarray           # close prices
    highs: np.ndarray
    lows: np.ndarray
    opens: np.ndarray
    volumes: np.ndarray
    returns: np.ndarray          # log returns
    n_bars: int

    # Physics base blocks: Dict[block_idx -> 10-tuple]
    physics_blocks: Dict[int, tuple] = field(default_factory=dict)

    # Micro-structure proxies (pre-computed per micro-block)
    micro_blocks: Dict[int, tuple] = field(default_factory=dict)

    # OI aligned (optional)
    oi_aligned: Optional[np.ndarray] = None

    # MED-09: timeframe for correct Yang-Zhang annualization.
    # Default "1h" preserves pre-fix behavior for external callers that don't set it.
    timeframe: str = "1h"

    # Kalman can NOT be precomputed (depends on genome kalman_q, kalman_r)


# ---------------------------------------------------------------------------
# Helper: vectorized signal generation
# ---------------------------------------------------------------------------

def _generate_signals_vectorized(
    hurst_arr: np.ndarray,
    entropy_arr: np.ndarray,
    prices: np.ndarray,
    p_wins: np.ndarray,
    genome: StrategyGenome,
    kalman_deviations: np.ndarray,
) -> np.ndarray:
    """
    Vectorized signal generation matching CombinedStrategy.compute().

    Logic (mirrors classic engine):
      1. Classify regime per bar: trending (H>threshold AND entropy<threshold),
         mean_rev (H<threshold AND entropy<threshold), random (otherwise)
      2. Trending: MA crossover detection (not level) or HMA direction + price position
      3. Mean-reverting: Kalman deviation > k_threshold (KalmanFairStrategy logic)
      4. Random: hold
      5. Filter by p_win >= p_min_threshold

    Returns: signals array (N,) with 1=buy, -1=sell, 0=hold
    """
    n = len(prices)
    signals = np.zeros(n, dtype=np.int64)

    h_trend = genome.hurst_trend_threshold
    h_mean = genome.hurst_meanrev_threshold
    ent_thresh = genome.entropy_threshold
    fast_ma = max(2, int(genome.trend_fast_ma))
    slow_ma = max(3, int(genome.trend_slow_ma))
    use_hull = genome.use_hull >= 0.5
    hull_period = max(2, int(genome.hull_period))
    k_threshold = genome.kalman_k  # Kalman deviation threshold for mean-reversion
    p_min = genome.p_min_threshold

    # ---- Vectorized helpers ----
    def _rolling_mean(arr, window):
        """Simple rolling mean using cumsum."""
        w = min(window, len(arr))
        if w < 1:
            return np.full_like(arr, np.nan)
        cs = np.cumsum(arr)
        cs = np.insert(cs, 0, 0.0)
        out = np.full(len(arr), np.nan, dtype=np.float64)
        out[w - 1:] = (cs[w:] - cs[:-w]) / w
        return out

    def _rolling_wma(arr, period):
        """Rolling Weighted Moving Average (linear weights, matching BaseStrategy._wma)."""
        w = min(period, len(arr))
        if w < 1:
            return np.full_like(arr, np.nan)
        weights = np.arange(1, w + 1, dtype=np.float64)
        w_sum = weights.sum()
        out = np.full(len(arr), np.nan, dtype=np.float64)
        for i in range(w - 1, len(arr)):
            out[i] = np.dot(arr[i - w + 1:i + 1], weights) / w_sum
        return out

    def _hull_ma_series(arr, period):
        """Hull Moving Average series = WMA(2*WMA(n/2) - WMA(n), sqrt(n))."""
        half = max(2, period // 2)
        sqrt_p = max(2, int(np.sqrt(period)))
        wma_half = _rolling_wma(arr, half)
        wma_full = _rolling_wma(arr, period)
        raw = 2.0 * wma_half - wma_full
        return _rolling_wma(raw, sqrt_p)

    if use_hull:
        hma_series = _hull_ma_series(prices, hull_period)
        # HMA direction + price position check (matches RegimeFilterStrategy)
        hma_dir = np.zeros(n, dtype=np.float64)
        for i in range(1, n):
            if np.isfinite(hma_series[i]) and np.isfinite(hma_series[i - 1]):
                if hma_series[i] > hma_series[i - 1] and prices[i] > hma_series[i]:
                    hma_dir[i] = 1.0   # buy: HMA rising AND price > HMA
                elif hma_series[i] < hma_series[i - 1] and prices[i] < hma_series[i]:
                    hma_dir[i] = -1.0  # sell: HMA falling AND price < HMA
    else:
        # MA crossover detection (not level-based)
        ma_fast_arr = _rolling_mean(prices, fast_ma)
        ma_slow_arr = _rolling_mean(prices, slow_ma)
        crossover_signal = np.zeros(n, dtype=np.float64)
        for i in range(1, n):
            if np.isfinite(ma_fast_arr[i]) and np.isfinite(ma_slow_arr[i]) and \
               np.isfinite(ma_fast_arr[i - 1]) and np.isfinite(ma_slow_arr[i - 1]):
                # Bullish crossover: fast crosses above slow
                if ma_fast_arr[i] > ma_slow_arr[i] and ma_fast_arr[i - 1] <= ma_slow_arr[i - 1]:
                    crossover_signal[i] = 1.0
                # Bearish crossover: fast crosses below slow
                elif ma_fast_arr[i] < ma_slow_arr[i] and ma_fast_arr[i - 1] >= ma_slow_arr[i - 1]:
                    crossover_signal[i] = -1.0

    # ---- Regime classification and signal assignment ----
    min_start = max(slow_ma, hull_period if use_hull else 0)
    for i in range(min_start, n):
        # Fix 1: Entropy filter — high entropy forces random regime
        ent = entropy_arr[i]
        if ent > ent_thresh:
            continue  # random regime -> hold (0)

        h = hurst_arr[i]
        if h > h_trend:
            # Trending regime
            if use_hull:
                sig = hma_dir[i]
            else:
                sig = crossover_signal[i]
            if sig > 0:
                signals[i] = 1   # buy
            elif sig < 0:
                signals[i] = -1  # sell
        elif h < h_mean:
            # Mean-reverting: use Kalman deviation (matches KalmanFairStrategy)
            kd = kalman_deviations[i]
            if np.isfinite(kd):
                if kd < -k_threshold:
                    signals[i] = 1   # price below fair -> buy
                elif kd > k_threshold:
                    signals[i] = -1  # price above fair -> sell
        # else: random regime -> hold (0)

    # Fix 6: p_min_threshold filter — zero out signals where p_win < threshold
    for i in range(n):
        if signals[i] != 0 and p_wins[i] < p_min:
            signals[i] = 0

    return signals


# ---------------------------------------------------------------------------
# TurboEvolutionEngine
# ---------------------------------------------------------------------------

class TurboEvolutionEngine:
    """
    Turbo evolution engine with:
      1. Pre-computed physics features (shared across all genomes)
      2. Vectorized signal generation
      3. Surrogate model for early pruning
      4. _numba_trade_loop for fast trade execution
    """

    def __init__(
        self,
        symbol: str,
        timeframe: str = "1h",
        days: int = 180,
        popsize: int = 100,
        max_generations: int = 100,
        capital: float = 1000.0,
        use_surrogate: bool = True,
        use_gpu: bool = False,
        task_id: Optional[str] = None,
    ):
        self.symbol = symbol
        self.timeframe = timeframe
        self.days = days
        self.popsize = popsize
        self.max_generations = max_generations
        self.capital = capital
        self.use_surrogate = use_surrogate
        self.use_gpu = use_gpu

        # Internal state (populated during run)
        self._features_cache: Optional[PrecomputedFeatures] = None
        self._surrogate: Optional[SurrogateModel] = None
        self._df: Optional[pd.DataFrame] = None
        self._macro_df: Optional[pd.DataFrame] = None
        self._bubble_context: dict = {"active": False, "confidence": 0.0, "regime": "normal"}
        self._task_id: str = task_id or str(uuid.uuid4())

        # Counters
        self._n_evals: int = 0
        self._n_surrogate_skips: int = 0
        self._eval_times: List[float] = []
        self._best_fitness: float = -999.0
        self._best_vector: Optional[np.ndarray] = None
        self._best_result: Optional[FitnessResult] = None
        self._gen_counter: List[int] = [0]  # mutable for callback
        self._best_per_gen: List[dict] = []

        # Fitness sharing archive (per-task)
        self._archive: List[tuple] = []
        self._archive_counter: int = 0
        _ARCHIVE_MAX = 50
        self._ARCHIVE_MAX = _ARCHIVE_MAX
        self._SHARING_RADIUS = 0.20
        self._SHARING_PENALTY = 0.08

        # Bounds
        self._bounds = StrategyGenome.bounds()
        self._n_params = len(self._bounds)
        mins = np.array([b[0] for b in self._bounds])
        maxs = np.array([b[1] for b in self._bounds])
        ranges = maxs - mins
        self._bounds_mins = mins
        self._bounds_ranges = np.where(ranges < 1e-10, 1.0, ranges)

        # GPU (CuPy) — optional
        self._xp = np  # numpy by default
        if use_gpu:
            try:
                import cupy as cp
                self._xp = cp
                logger.info("TurboEngine: CuPy GPU acceleration enabled")
            except ImportError:
                logger.info("TurboEngine: CuPy not available, using NumPy")

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def run(self) -> TurboResult:
        """
        Main entry point — runs the full turbo evolution.

        Downloads data, pre-computes features, runs DE, returns TurboResult.
        """
        t_start = time.time()
        status = TurboEvoStatus(
            task_id=self._task_id,
            status="running",
            symbol=self.symbol,
            max_generations=self.max_generations,
            phase="precompute",
        )
        _turbo_tasks[self._task_id] = status

        try:
            # ── 1. Download & cache data ──
            from backend.core.data.central import get_klines_central
            df_5m = await get_klines_central(
                symbol=self.symbol,
                timeframe="5m",
                days=self.days,
                ensure_download=True,
            )
            if df_5m is None or df_5m.empty:
                raise ValueError(f"No data for {self.symbol}")

            # Resample to operational timeframe
            from backend.core.data.central import TIMEFRAME_MINUTES
            tf_min = TIMEFRAME_MINUTES.get(self.timeframe, 60)
            self._df = df_5m.resample(f"{tf_min}min").agg({
                "timestamp": "first", "open": "first", "high": "max",
                "low": "min", "close": "last", "volume": "sum",
            }).dropna()

            # Macro (4h) for LPPLS and MTF
            self._macro_df = df_5m.resample("240min").agg({
                "timestamp": "first", "open": "first", "high": "max",
                "low": "min", "close": "last", "volume": "sum",
            }).dropna()

            logger.info(
                f"[Turbo {self._task_id[:8]}] Data loaded: "
                f"{len(self._df)} bars ({self.timeframe}), "
                f"{len(self._macro_df)} bars (4h)"
            )

            # ── LPPLS pre-filter ──
            try:
                from backend.core.physics.crash_detector import run_lppls_analysis
                prices_4h = self._macro_df["close"].values.astype(float)
                ts_4h = (self._macro_df.index.astype("int64") // 10**6).values
                if len(prices_4h) >= 60:
                    lppls_result = run_lppls_analysis(
                        symbol=self.symbol, prices=prices_4h, timestamps=ts_4h,
                        task_id=f"turbo-{self._task_id[:8]}",
                        window_size=80, smallest_window=15,
                    )
                    if lppls_result and not lppls_result.error:
                        self._bubble_context = {
                            "active": lppls_result.max_confidence > 0.5,
                            "confidence": lppls_result.max_confidence,
                            "regime": lppls_result.current_regime,
                        }
            except Exception as e:
                logger.warning(f"[Turbo] LPPLS pre-filter failed (non-critical): {e}")

            # ── OI aligned ──
            oi_aligned = None
            try:
                from backend.core.data.central import get_oi_aligned
                oi_aligned = await get_oi_aligned(self.symbol, self._df)
            except Exception as e:
                logger.warning(f"[Turbo] OI load failed (non-critical): {e}")

            # ── 2. Pre-compute ALL physics features ──
            self._features_cache = self._precompute_features(self._df, oi_aligned)
            status.phase = "evolving"
            logger.info(
                f"[Turbo {self._task_id[:8]}] Pre-computed "
                f"{len(self._features_cache.physics_blocks)} physics blocks, "
                f"{len(self._features_cache.micro_blocks)} micro blocks"
            )

            # ── 3. Initialize surrogate model ──
            if self.use_surrogate:
                self._surrogate = SurrogateModel(threshold=-0.5)

            # ── 4. Run scipy DE ──
            loop = asyncio.get_event_loop()
            executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="turbo-evo")
            # Timeout scales with data size: base 2h + 1h per 90 days of data
            timeout_s = max(7200, 7200 + (self.days - 180) * 40)
            timeout_s = min(timeout_s, 28800)  # cap at 8h
            try:
                result = await asyncio.wait_for(
                    loop.run_in_executor(executor, self._run_de),
                    timeout=timeout_s,
                )
            except asyncio.TimeoutError:
                logger.error(f"[Turbo {self._task_id[:8]}] Evolution timed out after {timeout_s}s")
                status = _turbo_tasks.get(self._task_id)
                if status:
                    status.status = "error"
                    status.error = f"Timeout after {timeout_s}s"
                executor.shutdown(wait=False)
                raise
            finally:
                executor.shutdown(wait=False)

            # ── 5. Build TurboResult ──
            wall_time = time.time() - t_start
            avg_eval_ms = (
                (np.mean(self._eval_times) * 1000) if self._eval_times else 0.0
            )
            # Classic estimate: ~3500ms/eval
            classic_estimate_ms = 3500.0
            speedup = classic_estimate_ms / max(avg_eval_ms, 1.0)

            best_genome = StrategyGenome.from_vector(self._best_vector) if self._best_vector is not None else StrategyGenome()
            best_r = self._best_result

            turbo_result = TurboResult(
                genome=best_genome,
                fitness=self._best_fitness,
                sharpe=best_r.sharpe if best_r else 0.0,
                sortino=best_r.sortino if best_r else 0.0,
                n_trades=best_r.n_trades if best_r else 0,
                max_drawdown=best_r.max_drawdown if best_r else 0.0,
                total_evaluations=self._n_evals,
                surrogate_skips=self._n_surrogate_skips,
                wall_time_seconds=round(wall_time, 2),
                eval_time_avg_ms=round(avg_eval_ms, 2),
                speedup_vs_classic=round(speedup, 1),
            )

            status.status = "done"
            status.phase = "done"
            status.best_fitness = self._best_fitness
            status.best_sharpe = best_r.sharpe if best_r else 0.0
            status.evaluations_total = self._n_evals
            status.surrogate_skips = self._n_surrogate_skips
            status.wall_time_seconds = round(wall_time, 2)

            logger.info(
                f"[Turbo {self._task_id[:8]}] Done! "
                f"fitness={self._best_fitness:.4f} "
                f"evals={self._n_evals} skips={self._n_surrogate_skips} "
                f"wall={wall_time:.1f}s avg_eval={avg_eval_ms:.1f}ms "
                f"speedup={speedup:.1f}x"
            )
            return turbo_result

        except Exception as e:
            logger.error(f"[Turbo {self._task_id[:8]}] Fatal error: {e}", exc_info=True)
            status.status = "error"
            status.error = str(e)
            raise

    # ------------------------------------------------------------------
    # Pre-compute features
    # ------------------------------------------------------------------

    def _precompute_features(
        self,
        df: pd.DataFrame,
        oi_aligned: Optional[np.ndarray] = None,
    ) -> PrecomputedFeatures:
        """
        Pre-compute ALL genome-independent features for every bar.

        This is the key optimization: physics features are expensive but
        genome-independent. Computing them once and sharing across all
        genome evaluations saves 80%+ of per-eval cost.
        """
        prices = df["close"].values.astype(np.float64)
        highs = df["high"].values.astype(np.float64)
        lows = df["low"].values.astype(np.float64)
        opens = df["open"].values.astype(np.float64)
        volumes = (
            df["volume"].values.astype(np.float64)
            if "volume" in df.columns
            else np.ones(len(prices), dtype=np.float64)
        )
        returns = np.diff(np.log(prices + 1e-10))
        n_bars = len(prices)

        # ── Physics base blocks ──
        # Vide nota em engine.py sobre `vol_ratio`: feature deve ser RATIO
        # (volatility_regime.vol_ratio), não YZ magnitude. OHLC intencionalmente
        # NÃO passado para forçar fallback consistente com robot_runner live.
        tf_for_yz = getattr(self, "timeframe", "1h")
        physics_blocks: Dict[int, tuple] = {}
        for i in range(_PHYSICS_INTERVAL, n_bars, _PHYSICS_INTERVAL):
            block = i // _PHYSICS_INTERVAL
            actual_i = min(i + _PHYSICS_INTERVAL - 1, n_bars - 1)
            physics_blocks[block] = _compute_physics_base(
                prices, returns, actual_i, volumes, timeframe=tf_for_yz
            )

        # ── Microstructure proxy blocks ──
        from backend.core.physics.features import PhysicsFeatures
        micro_blocks: Dict[int, tuple] = {}
        for i in range(_MICRO_INTERVAL, n_bars, _MICRO_INTERVAL):
            micro_block = i // _MICRO_INTERVAL
            actual_i = min(i + _MICRO_INTERVAL - 1, n_bars - 1)
            try:
                obi = PhysicsFeatures.obi_proxy(
                    opens[:actual_i + 1], highs[:actual_i + 1],
                    lows[:actual_i + 1], prices[:actual_i + 1],
                )
                tfi = PhysicsFeatures.tfi_proxy(
                    opens[:actual_i + 1], highs[:actual_i + 1],
                    lows[:actual_i + 1], prices[:actual_i + 1],
                    volumes[:actual_i + 1],
                )
                vpin = PhysicsFeatures.vpin_proxy_ohlcv(
                    opens[:actual_i + 1], highs[:actual_i + 1],
                    lows[:actual_i + 1], prices[:actual_i + 1],
                    volumes[:actual_i + 1],
                )
                oi_change = PhysicsFeatures.oi_change_from_series(oi_aligned, actual_i)
                micro_blocks[micro_block] = (obi, tfi, vpin, oi_change)
            except Exception:
                micro_blocks[micro_block] = (0.0, 0.0, 0.0, 0.0)

        return PrecomputedFeatures(
            prices=prices,
            highs=highs,
            lows=lows,
            opens=opens,
            volumes=volumes,
            returns=returns,
            n_bars=n_bars,
            physics_blocks=physics_blocks,
            micro_blocks=micro_blocks,
            oi_aligned=oi_aligned,
            timeframe=getattr(self, "timeframe", "1h"),
        )

    # ------------------------------------------------------------------
    # Turbo objective (called by scipy DE for each genome)
    # ------------------------------------------------------------------

    def _turbo_objective(self, vector: np.ndarray, oos_start: int = None, oos_end: int = None) -> float:
        """
        Turbo fitness evaluation for a single genome vector.

        Args:
            vector: genome parameter vector
            oos_start: optional OOS window start (for WF). If None, uses 70/30 split.
            oos_end: optional OOS window end (for WF). If None, uses end of data.

        Flow:
          a. Convert vector -> StrategyGenome
          b. If surrogate enabled: predict fitness, skip if confidently bad
          c. Use pre-computed features
          d. Compute Kalman (genome-dependent), scorer, signals
          e. _numba_trade_loop() for trade execution
          f. Compute fitness metrics (MUST match classic engine formula)
          g. Train surrogate with (vector, fitness) pair
          h. Return -fitness (scipy minimizes)
        """
        t0 = time.time()

        # (a) Convert vector to genome
        genome = StrategyGenome.from_vector(vector)
        fc = self._features_cache
        assert fc is not None

        # (b) Surrogate pre-screen (only in single-window mode, not WF)
        if oos_start is None and self._surrogate is not None and self._surrogate.should_skip(vector):
            self._n_surrogate_skips += 1
            return 1.0  # Return bad fitness (scipy minimizes, so +1.0 means fitness=-1.0)

        # (c) Use pre-computed features
        prices = fc.prices
        highs = fc.highs
        lows = fc.lows
        opens = fc.opens
        volumes = fc.volumes
        returns_full = fc.returns
        n = fc.n_bars

        # OOS window: custom or default 70/30 split
        if oos_start is not None:
            split_idx = oos_start
            end_idx_local = oos_end if oos_end is not None else n
        else:
            split_idx = int(n * 0.70)
            end_idx_local = n
        strategy_warmup = 50  # CombinedStrategy default
        warmup = max(strategy_warmup + 10, int(genome.hurst_window) + 10)
        actual_start = max(warmup, split_idx)
        end_idx = end_idx_local

        if actual_start >= end_idx or (end_idx - actual_start) < 20:
            self._n_evals += 1
            if self._surrogate is not None:
                self._surrogate.add_sample(vector, -10.0)
            return 10.0  # fitness = -10.0

        # (d) Genome-dependent computations
        # Kalman filter (depends on kalman_q, kalman_r)
        from backend.core.strategies.base import BaseStrategy
        kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)

        # Build scorer with genome weights
        from backend.core.probability.scorer import TradeScorer, ScorerWeights
        scorer = TradeScorer(ScorerWeights(
            w_hurst=genome.w_hurst, w_entropy=genome.w_entropy,
            w_kalman=genome.w_kalman, w_dfa=genome.w_dfa,
            w_vol=genome.w_vol, w_stability=genome.w_stability,
            w_tsallis=genome.w_tsallis, w_lyapunov=genome.w_lyapunov,
            w_psd=genome.w_psd, w_autocorr=genome.w_autocorr,
            w_ising_chi=genome.w_ising_chi,
            w_obi=genome.w_obi, w_tfi=genome.w_tfi,
            w_vpin=genome.w_vpin, w_oi=genome.w_oi,
        ))

        # Build full-bar feature arrays for scoring
        signals_arr = np.zeros(n, dtype=np.int64)
        p_wins_arr = np.full(n, 0.5, dtype=np.float64)
        vpin_full = np.zeros(n, dtype=np.float64)
        skewness_full = np.zeros(n, dtype=np.float64)
        illiq_full = np.zeros(n, dtype=np.float64)

        # Hurst array for vectorized signal generation
        hurst_arr = np.full(n, 0.5, dtype=np.float64)
        entropy_arr = np.full(n, 0.5, dtype=np.float64)
        kalman_deviations = np.zeros(n, dtype=np.float64)

        # Per-bar feature computation using pre-computed physics blocks
        _phys_cache_local = {}
        for i in range(actual_start, end_idx):
            block = i // _PHYSICS_INTERVAL
            if block not in _phys_cache_local:
                _phys_cache_local[block] = _compute_physics_block(
                    genome, prices, returns_full, i,
                    highs=highs, lows=lows, opens=opens, volumes=volumes,
                    global_cache=fc.physics_blocks,
                    timeframe=fc.timeframe,
                )
            phys = _phys_cache_local[block]
            hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = phys

            hurst_arr[i] = hurst
            entropy_arr[i] = entropy
            skewness_full[i] = skewness
            illiq_full[i] = illiquidity

            # Kalman deviation
            fair_price = float(kalman_xs_full[i])
            if not np.isfinite(fair_price):
                fair_price = float(prices[i])
            kalman_std = max(
                np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
            )
            kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
            if not np.isfinite(kalman_deviation):
                kalman_deviation = 0.0
            kalman_deviations[i] = kalman_deviation

            # Micro features from pre-computed cache
            micro_block = i // _MICRO_INTERVAL
            micro = fc.micro_blocks.get(micro_block, (0.0, 0.0, 0.0, 0.0))
            obi, tfi, vpin, oi_change = micro
            vpin_full[i] = vpin

            # OI-price divergence
            oi_price_div = 0.0
            if i >= 1:
                delta_price = prices[i] - prices[i - 1]
                oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))

            features = {
                "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                "psd_beta": psd_b, "autocorrelation": autocorr,
                "ising_susceptibility": ising_chi,
                "obi": obi, "tfi": tfi, "vpin": vpin,
                "oi_change": oi_change,
                "oi_price_divergence": oi_price_div,
            }

            p_win, _ = scorer.score(features, "hold")
            p_wins_arr[i] = p_win

        # (e) Vectorized signal generation
        signals_arr = _generate_signals_vectorized(
            hurst_arr, entropy_arr, prices, p_wins_arr, genome, kalman_deviations,
        )

        # Re-score p_wins with correct signal action
        for i in range(actual_start, end_idx):
            sig = signals_arr[i]
            if sig != 0:
                action = "buy" if sig == 1 else "sell"
                block = i // _PHYSICS_INTERVAL
                phys = _phys_cache_local.get(block)
                if phys is None:
                    continue
                hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                    tsallis_s, lyap, psd_b, autocorr, skewness_v, illiquidity_v, ising_chi = phys

                fair_price = float(kalman_xs_full[i])
                if not np.isfinite(fair_price):
                    fair_price = float(prices[i])
                kalman_std = max(
                    np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
                )
                kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
                if not np.isfinite(kalman_deviation):
                    kalman_deviation = 0.0

                micro_block = i // _MICRO_INTERVAL
                micro = fc.micro_blocks.get(micro_block, (0.0, 0.0, 0.0, 0.0))
                obi, tfi, vpin, oi_change = micro

                oi_price_div = 0.0
                if i >= 1:
                    delta_price = prices[i] - prices[i - 1]
                    oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))

                features = {
                    "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                    "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                    "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                    "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                    "psd_beta": psd_b, "autocorrelation": autocorr,
                    "ising_susceptibility": ising_chi,
                    "obi": obi, "tfi": tfi, "vpin": vpin,
                    "oi_change": oi_change,
                    "oi_price_divergence": oi_price_div,
                }
                p_win, _ = scorer.score(features, action)
                p_wins_arr[i] = p_win

        # (f) _numba_trade_loop for trade execution
        fee_rate = _DEFAULT_FEE_RATE
        position_size = self.capital * (genome.position_size_pct / 100.0)
        result_tuple = _numba_trade_loop(
            signals_arr, p_wins_arr, prices, highs, lows,
            vpin_full, skewness_full, illiq_full,
            genome.p_min_threshold,
            genome.stop_loss_pct,
            genome.take_profit_pct,
            genome.max_leverage,
            genome.leverage_confidence_floor,
            fee_rate,
            position_size,
            self.capital,
            actual_start,
            end_idx,
        )

        trade_pnls, trade_pcts, trade_dirs, trade_p_wins_out, \
            n_trades, n_longs, n_shorts, equity_arr, eq_len, final_cap, \
            _bar_eq_arr, _bar_eq_len = result_tuple

        # (g) Compute fitness metrics — MUST match classic engine formula exactly
        fitness = self._compute_fitness(
            genome, vector, trade_pnls, trade_pcts, trade_p_wins_out,
            n_trades, n_longs, n_shorts, _bar_eq_arr, _bar_eq_len, final_cap,
            actual_start, end_idx,
        )

        # (h) Train surrogate
        if self._surrogate is not None:
            self._surrogate.add_sample(vector, fitness)

        # Update best
        if fitness > self._best_fitness:
            self._best_fitness = fitness
            self._best_vector = vector.copy()
            self._best_result = FitnessResult(
                genome_id=genome.genome_id,
                fitness=round(float(fitness), 4),
                sharpe=round(float(self._last_sharpe), 4),
                brier_score=round(float(self._last_brier), 4),
                max_drawdown=round(float(self._last_max_dd), 4),
                n_trades=int(n_trades),
                profit_factor=round(float(self._last_pf), 4),
                win_rate=round(float(self._last_win_rate), 4),
                total_return_pct=round(float(self._last_total_ret), 4),
                n_longs=int(n_longs),
                n_shorts=int(n_shorts),
                sortino=round(float(self._last_sortino), 4),
                dsr=round(float(self._last_dsr), 4),
            )

        self._n_evals += 1
        elapsed = time.time() - t0
        self._eval_times.append(elapsed)

        return -fitness  # scipy minimizes

    # ------------------------------------------------------------------
    # Fitness composition (MUST match classic engine)
    # ------------------------------------------------------------------

    def _compute_fitness(
        self,
        genome: StrategyGenome,
        vector: np.ndarray,
        trade_pnls: np.ndarray,
        trade_pcts: np.ndarray,
        trade_p_wins: np.ndarray,
        n_trades: int,
        n_longs: int,
        n_shorts: int,
        equity_arr: np.ndarray,
        eq_len: int,
        final_cap: float,
        start_idx: int,
        end_idx: int,
        periods_per_year: int = 252,
    ) -> float:
        """
        Compute composite fitness. Formula EXACTLY matches fitness.py.

        Stores intermediate metrics in self._last_* for result building.
        """
        if n_trades == 0:
            self._last_sharpe = 0.0
            self._last_sortino = 0.0
            self._last_brier = 0.25
            self._last_max_dd = 0.0
            self._last_pf = 0.0
            self._last_win_rate = 0.0
            self._last_total_ret = 0.0
            self._last_dsr = 0.0
            return -5.0

        trade_returns = trade_pcts.tolist()
        sharpe = _compute_sharpe(trade_returns, periods_per_year)
        sortino = _compute_sortino(trade_returns, periods_per_year)
        max_dd = _compute_max_drawdown(equity_arr[:eq_len].tolist())

        # Profit factor
        gains = float(np.sum(trade_pnls[trade_pnls > 0]))
        losses = float(np.sum(np.abs(trade_pnls[trade_pnls < 0])))
        pf = gains / losses if losses > 1e-10 else (gains if gains > 0 else 1.0)

        win_rate = float(np.sum(trade_pnls > 0)) / n_trades
        total_ret = (final_cap - self.capital) / self.capital * 100

        # Brier score
        p_preds = trade_p_wins.tolist()
        outcomes = [1 if p > 0 else 0 for p in trade_pnls.tolist()]
        bs = brier_score(p_preds, outcomes) if p_preds else 0.25

        # DSR
        r_arr = np.array(trade_returns, dtype=float)
        r_std = max(float(r_arr.std()), 1e-10)
        r_centered = (r_arr - r_arr.mean()) / r_std
        skew_r = float(np.mean(r_centered ** 3)) if len(r_arr) > 2 else 0.0
        kurt_r = float(np.mean(r_centered ** 4) - 3.0) if len(r_arr) > 3 else 0.0
        n_trials = max(self._n_evals, 1)
        dsr = _compute_deflated_sharpe(sharpe, len(r_arr), skew_r, kurt_r, n_trials)

        # ── Fitness composition (identical to fitness.py) ──
        sharpe_norm = max(min(sortino / 6.0, 1.0), -1.0)
        pf_norm = max(min((pf - 1.0) / 2.0, 1.0), -1.0)
        dd_penalty = max_dd / 100.0
        calibration_bonus = max(0.0, (1.0 - bs) - 0.60)

        # Trade target adaptativo (synced with fitness.py anti-overfitting)
        n_oos_bars = max(1, end_idx - start_idx)
        trade_target = max(50, n_oos_bars // 200)
        trade_penalty = max(0.0, 1.0 - n_trades / trade_target) ** 2

        # Thresholds (full dataset mode, not WF window)
        hard_reject = _MIN_TRADES_HARD_REJECT   # 10
        soft_floor = _MIN_TRADES_FLOOR           # 30

        # Progressive trade penalty
        if n_trades < soft_floor:
            progressive_trade_penalty = 0.30 * (1.0 - n_trades / soft_floor)
        else:
            progressive_trade_penalty = 0.0

        # Log trade bonus
        trade_bonus = min(0.05, 0.05 * math.log1p(n_trades) / math.log1p(100))

        # Complexity penalty L1/sparsity (reforçada: 0.03→0.08)
        n_active_features = sum(1 for f in [
            genome.use_dfa, genome.multi_scale, genome.use_lyapunov,
            genome.use_psd, genome.use_hull, genome.use_mtf, genome.use_ising,
        ] if f >= 0.5)
        complexity_penalty = 0.08 * (n_active_features / 7.0)

        # Skewness penalty
        skewness_penalty = max(0.0, -skew_r) * 0.05

        # Degrees-of-freedom penalty (synced with fitness.py)
        from backend.evolution.fitness import _DOF_BASE_PARAMS, _DOF_TRADES_PER_PARAM, _DOF_PENALTY_MAX
        n_effective_params = _DOF_BASE_PARAMS + n_active_features
        min_trades_dof = _DOF_TRADES_PER_PARAM * n_effective_params
        if n_trades < min_trades_dof:
            dof_penalty = _DOF_PENALTY_MAX * (1.0 - n_trades / max(1, min_trades_dof)) ** 2
        else:
            dof_penalty = 0.0

        fitness = (
            W_SHARPE * sharpe_norm
            + W_CALIBRATION * calibration_bonus
            + W_PROFIT_FACTOR * pf_norm
            - W_DRAWDOWN * dd_penalty
            - W_TRADE_COUNT * trade_penalty
            - progressive_trade_penalty
            + trade_bonus
            - complexity_penalty
            - skewness_penalty
            - dof_penalty
        )

        # Hard rejection
        if n_trades < hard_reject:
            fitness = -1.0
        elif n_trades < soft_floor:
            fitness = min(fitness, -1.0)

        # LPPLS Bubble Filter
        if self._bubble_context and self._bubble_context.get("active"):
            bubble_conf = self._bubble_context.get("confidence", 0.0)
            bubble_dd_penalty = dd_penalty * 0.15 * bubble_conf
            fitness -= bubble_dd_penalty
            if genome.stop_loss_pct < 2.0:
                fitness += 0.03 * bubble_conf

        # ── Fitness sharing ──
        vec_norm = (vector - self._bounds_mins) / self._bounds_ranges
        sharing_pen = self._sharing_penalty(vec_norm)
        fitness_shared = fitness - sharing_pen
        self._update_archive(vec_norm, fitness)

        # Store intermediates for result building
        self._last_sharpe = sharpe
        self._last_sortino = sortino
        self._last_brier = bs
        self._last_max_dd = max_dd
        self._last_pf = pf
        self._last_win_rate = win_rate
        self._last_total_ret = total_ret
        self._last_dsr = dsr
        self._last_n_trades = n_trades

        return round(float(fitness_shared), 4)

    # ------------------------------------------------------------------
    # Fitness sharing (per-task archive)
    # ------------------------------------------------------------------

    def _sharing_penalty(self, vec_norm: np.ndarray) -> float:
        """Compute sharing penalty from archive."""
        if not self._archive:
            return 0.0
        max_penalty = 0.0
        n = len(vec_norm)
        for arch_fitness, _cnt, arch_vec in self._archive:
            dist = float(np.linalg.norm(vec_norm - arch_vec))
            dist_norm = dist / np.sqrt(n)
            if dist_norm < self._SHARING_RADIUS:
                proximity = 1.0 - (dist_norm / self._SHARING_RADIUS)
                penalty = self._SHARING_PENALTY * proximity * max(0.0, arch_fitness + 1.0)
                max_penalty = max(max_penalty, penalty)
        return max_penalty

    def _update_archive(self, vec_norm: np.ndarray, fitness: float):
        """Add to population archive using min-heap."""
        import heapq
        if fitness < 0.0:
            return
        self._archive_counter += 1
        entry = (fitness, self._archive_counter, vec_norm.copy())
        if len(self._archive) < self._ARCHIVE_MAX:
            heapq.heappush(self._archive, entry)
        elif fitness > self._archive[0][0]:
            heapq.heapreplace(self._archive, entry)

    # ------------------------------------------------------------------
    # Walk-forward variant
    # ------------------------------------------------------------------

    def _turbo_objective_wf(self, vector: np.ndarray) -> float:
        """
        Walk-forward variant: evaluate on multiple windows, aggregate.

        2-phase: phase 1 (explore, 15%) = single 70/30 split (fast)
                 phase 2 (refine, 85%) = full walk-forward (anti-overfit)
        """
        gen = self._gen_counter[0]
        gen_switch = max(2, self.max_generations // 7)  # 15% explore (was 25%)

        if gen < gen_switch:
            # Phase 1: explore with simple split
            return self._turbo_objective(vector)

        # Phase 2: walk-forward (anchored — train=all before test)
        fc = self._features_cache
        assert fc is not None
        n = fc.n_bars

        # Anchored walk-forward: 5 sequential non-overlapping test windows
        n_windows = 5
        test_total = int(n * 0.30)
        test_per_window = max(20, test_total // n_windows)
        fitnesses = []

        for i in range(n_windows):
            test_end = n - (n_windows - 1 - i) * test_per_window
            test_start = test_end - test_per_window

            if test_start < 200:
                continue

            # Reuse the fast turbo_objective path with custom OOS window
            neg_fitness = self._turbo_objective(vector, oos_start=test_start, oos_end=test_end)
            fitnesses.append(-neg_fitness)  # turbo_objective returns -fitness

        if not fitnesses:
            return 10.0  # fitness = -10.0

        # Aggregate: min (conservative — ALL windows must be decent)
        agg = float(min(fitnesses))

        # Consistency penalty: high variance across windows = regime-dependent
        if len(fitnesses) >= 3:
            fitness_std = float(np.std(fitnesses))
            consistency_penalty = min(0.10, fitness_std * 0.5)
            agg -= consistency_penalty

        return -agg

    def _evaluate_window(
        self,
        vector: np.ndarray,
        genome: StrategyGenome,
        start_idx: int,
        end_idx: int,
    ) -> float:
        """Evaluate a single walk-forward window. Returns raw fitness (not negated)."""
        fc = self._features_cache
        assert fc is not None
        prices = fc.prices
        highs = fc.highs
        lows = fc.lows
        opens = fc.opens
        volumes = fc.volumes
        returns_full = fc.returns
        n = fc.n_bars

        strategy_warmup = 50  # CombinedStrategy default
        warmup = max(strategy_warmup + 10, int(genome.hurst_window) + 10)
        actual_start = max(warmup, start_idx)
        if actual_start >= end_idx or (end_idx - actual_start) < 20:
            return -10.0

        from backend.core.strategies.base import BaseStrategy
        from backend.core.probability.scorer import TradeScorer, ScorerWeights

        kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)
        scorer = TradeScorer(ScorerWeights(
            w_hurst=genome.w_hurst, w_entropy=genome.w_entropy,
            w_kalman=genome.w_kalman, w_dfa=genome.w_dfa,
            w_vol=genome.w_vol, w_stability=genome.w_stability,
            w_tsallis=genome.w_tsallis, w_lyapunov=genome.w_lyapunov,
            w_psd=genome.w_psd, w_autocorr=genome.w_autocorr,
            w_ising_chi=genome.w_ising_chi,
            w_obi=genome.w_obi, w_tfi=genome.w_tfi,
            w_vpin=genome.w_vpin, w_oi=genome.w_oi,
        ))

        signals_arr = np.zeros(n, dtype=np.int64)
        p_wins_arr = np.full(n, 0.5, dtype=np.float64)
        vpin_full = np.zeros(n, dtype=np.float64)
        skewness_full = np.zeros(n, dtype=np.float64)
        illiq_full = np.zeros(n, dtype=np.float64)
        hurst_arr = np.full(n, 0.5, dtype=np.float64)
        entropy_arr = np.full(n, 0.5, dtype=np.float64)
        kalman_deviations = np.zeros(n, dtype=np.float64)

        _phys_cache_local = {}
        for i in range(actual_start, end_idx):
            block = i // _PHYSICS_INTERVAL
            if block not in _phys_cache_local:
                _phys_cache_local[block] = _compute_physics_block(
                    genome, prices, returns_full, i,
                    highs=highs, lows=lows, opens=opens, volumes=volumes,
                    global_cache=fc.physics_blocks,
                    timeframe=fc.timeframe,
                )
            phys = _phys_cache_local[block]
            hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = phys

            hurst_arr[i] = hurst
            entropy_arr[i] = entropy
            skewness_full[i] = skewness
            illiq_full[i] = illiquidity

            fair_price = float(kalman_xs_full[i])
            if not np.isfinite(fair_price):
                fair_price = float(prices[i])
            kalman_std = max(
                np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
            )
            kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
            if not np.isfinite(kalman_deviation):
                kalman_deviation = 0.0
            kalman_deviations[i] = kalman_deviation

            micro_block = i // _MICRO_INTERVAL
            micro = fc.micro_blocks.get(micro_block, (0.0, 0.0, 0.0, 0.0))
            obi, tfi, vpin, oi_change = micro
            vpin_full[i] = vpin

            oi_price_div = 0.0
            if i >= 1:
                delta_price = prices[i] - prices[i - 1]
                oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))

            features = {
                "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                "psd_beta": psd_b, "autocorrelation": autocorr,
                "ising_susceptibility": ising_chi,
                "obi": obi, "tfi": tfi, "vpin": vpin,
                "oi_change": oi_change,
                "oi_price_divergence": oi_price_div,
            }
            p_win, _ = scorer.score(features, "hold")
            p_wins_arr[i] = p_win

        signals_arr = _generate_signals_vectorized(
            hurst_arr, entropy_arr, prices, p_wins_arr, genome, kalman_deviations,
        )

        # Re-score active signals
        for i in range(actual_start, end_idx):
            sig = signals_arr[i]
            if sig != 0:
                action = "buy" if sig == 1 else "sell"
                block = i // _PHYSICS_INTERVAL
                phys = _phys_cache_local.get(block)
                if phys is None:
                    continue
                hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
                    tsallis_s, lyap, psd_b, autocorr, _, _, ising_chi = phys

                fair_price = float(kalman_xs_full[i])
                if not np.isfinite(fair_price):
                    fair_price = float(prices[i])
                kalman_std = max(
                    np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
                )
                kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
                if not np.isfinite(kalman_deviation):
                    kalman_deviation = 0.0

                micro_block = i // _MICRO_INTERVAL
                micro = fc.micro_blocks.get(micro_block, (0.0, 0.0, 0.0, 0.0))
                obi, tfi, vpin, oi_change = micro

                oi_price_div = 0.0
                if i >= 1:
                    delta_price = prices[i] - prices[i - 1]
                    oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))

                features = {
                    "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
                    "vol_ratio": vol_ratio, "regime_stability": regime_stability,
                    "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
                    "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
                    "psd_beta": psd_b, "autocorrelation": autocorr,
                    "ising_susceptibility": ising_chi,
                    "obi": obi, "tfi": tfi, "vpin": vpin,
                    "oi_change": oi_change,
                    "oi_price_divergence": oi_price_div,
                }
                p_win, _ = scorer.score(features, action)
                p_wins_arr[i] = p_win

        position_size = self.capital * (genome.position_size_pct / 100.0)
        result_tuple = _numba_trade_loop(
            signals_arr, p_wins_arr, prices, highs, lows,
            vpin_full, skewness_full, illiq_full,
            genome.p_min_threshold,
            genome.stop_loss_pct,
            genome.take_profit_pct,
            genome.max_leverage,
            genome.leverage_confidence_floor,
            _DEFAULT_FEE_RATE,
            position_size,
            self.capital,
            actual_start,
            end_idx,
        )

        trade_pnls, trade_pcts, trade_dirs, trade_p_wins_out, \
            n_trades, n_longs, n_shorts, equity_arr, eq_len, final_cap, \
            _bar_eq_arr, _bar_eq_len = result_tuple

        return self._compute_fitness(
            genome, vector, trade_pnls, trade_pcts, trade_p_wins_out,
            n_trades, n_longs, n_shorts, _bar_eq_arr, _bar_eq_len, final_cap,
            actual_start, end_idx,
        )

    # ------------------------------------------------------------------
    # DE runner
    # ------------------------------------------------------------------

    def _run_de(self):
        """Run Differential Evolution in a worker thread."""
        from scipy.optimize import differential_evolution

        bounds = self._bounds
        n_params = self._n_params

        # scipy DE: actual_pop = popsize * n_params
        popsize_factor = max(5, round(self.popsize / n_params))
        actual_pop = popsize_factor * n_params
        min_pop = 100
        if actual_pop < min_pop:
            popsize_factor = max(popsize_factor, math.ceil(min_pop / n_params))

        logger.info(
            f"[Turbo {self._task_id[:8]}] DE config: "
            f"popsize_factor={popsize_factor} "
            f"(actual_pop={popsize_factor * n_params}), "
            f"maxiter={self.max_generations}"
        )

        seed = int(time.time() * 1000) % (2**31)

        def callback(xk, convergence=None):
            gen = self._gen_counter[0]
            self._gen_counter[0] += 1

            status = _turbo_tasks.get(self._task_id)
            if status:
                status.generation = gen + 1
                status.best_fitness = self._best_fitness
                status.evaluations_total = self._n_evals
                status.surrogate_skips = self._n_surrogate_skips
                status.wall_time_seconds = round(time.time() - self._run_start, 2)

            # Track best genome per generation for portfolio diversity
            if self._best_vector is not None:
                self._best_per_gen.append({
                    "vector": self._best_vector.copy(),
                    "fitness": self._best_fitness,
                    "sharpe": getattr(self, '_last_sharpe', 0.0),
                    "n_trades": getattr(self, '_last_n_trades', 0),
                    "max_drawdown": getattr(self, '_last_max_dd', 0.0),
                    "generation": gen + 1,
                })

            logger.info(
                f"[Turbo {self._task_id[:8]}] Gen {gen + 1}/{self.max_generations} "
                f"fitness={self._best_fitness:.4f} "
                f"evals={self._n_evals} skips={self._n_surrogate_skips}"
            )

            # Stagnation detection
            if hasattr(self, '_stagnation_best') and abs(self._best_fitness - self._stagnation_best) < 1e-4:
                self._stagnation_count += 1
            else:
                self._stagnation_count = 0
                self._stagnation_best = self._best_fitness

            if self._stagnation_count >= 8:
                import heapq
                old_size = len(self._archive)
                self._archive.sort(reverse=True)
                del self._archive[10:]
                heapq.heapify(self._archive)
                self._stagnation_count = 0
                logger.info(
                    f"[Turbo {self._task_id[:8]}] Stagnation restart: "
                    f"archive {old_size}->{len(self._archive)}"
                )

            # Early stopping by DSR (after gen 20)
            if gen >= 20 and self._best_result is not None:
                if self._best_result.dsr < 0.5:
                    logger.warning(
                        f"[Turbo {self._task_id[:8]}] Early stop: "
                        f"DSR={self._best_result.dsr:.3f} < 0.5"
                    )
                    status = _turbo_tasks.get(self._task_id)
                    if status:
                        status.error = f"Early stop: DSR < 0.5 after gen {gen + 1}"
                    return True

            return False

        self._stagnation_count = 0
        self._stagnation_best = -999.0
        self._run_start = time.time()

        # Thread pool for parallel genome evaluation
        # Limit workers to avoid thread exhaustion when multiple engines run concurrently
        cpu = os.cpu_count() or 4
        n_workers = max(2, min(cpu // 2, 4))
        eval_pool = ThreadPoolExecutor(
            max_workers=n_workers,
            thread_name_prefix="turbo-eval",
        )

        try:
            result = differential_evolution(
                func=self._turbo_objective_wf,
                bounds=bounds,
                popsize=popsize_factor,
                maxiter=self.max_generations,
                callback=callback,
                workers=eval_pool.map,
                polish=False,
                tol=1e-15,
                mutation=(0.7, 1.5),
                recombination=0.9,
                strategy="randtobest1bin",
                updating="deferred",
                seed=seed,
            )
            return result
        finally:
            eval_pool.shutdown(wait=False)

    # ------------------------------------------------------------------
    # Task management
    # ------------------------------------------------------------------

    @property
    def task_id(self) -> str:
        return self._task_id


def get_turbo_status(task_id: str) -> Optional[TurboEvoStatus]:
    """Get real-time status of a turbo evolution task."""
    return _turbo_tasks.get(task_id)


def list_turbo_tasks() -> List[TurboEvoStatus]:
    """List all turbo tasks with status 'running'."""
    return [
        st for st in _turbo_tasks.values()
        if st.status == "running"
    ]


def cancel_turbo_task(task_id: str) -> bool:
    """Cancel a running turbo task (sets error status)."""
    status = _turbo_tasks.get(task_id)
    if status and status.status == "running":
        status.status = "error"
        status.error = "Cancelled by user"
        return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
# Turbo Portfolio Evolution (multi-symbol orchestrator)
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class TurboPortfolioStatus:
    """Real-time status of a turbo portfolio evolution task."""
    task_id: str = ""
    status: str = "pending"              # pending | downloading | evolving | optimizing | done | error
    symbols: List[str] = field(default_factory=list)
    symbol_status: Dict[str, str] = field(default_factory=dict)
    symbol_task_ids: Dict[str, str] = field(default_factory=dict)
    symbol_best_fitness: Dict[str, float] = field(default_factory=dict)
    symbol_generation: Dict[str, int] = field(default_factory=dict)
    total_generations: int = 0
    portfolio_result: Optional[dict] = None
    comparison: Dict[str, dict] = field(default_factory=dict)
    best_genomes_per_symbol: Dict[str, list] = field(default_factory=dict)
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None

    def to_dict(self) -> dict:
        from dataclasses import asdict
        return asdict(self)


_turbo_portfolio_tasks: Dict[str, TurboPortfolioStatus] = {}


async def run_turbo_portfolio(
    task_id: str,
    symbols: List[str],
    days: int = 180,
    generations: int = 100,
    population_size: int = 100,
    capital: float = 1000.0,
    timeframe: str = "1h",
    use_surrogate: bool = True,
    db_save_fn=None,
    db_save_portfolio_fn=None,
) -> None:
    """
    Turbo portfolio evolution — runs TurboEvolutionEngine per symbol concurrently.

    Similar to run_portfolio_evolution() in portfolio_engine.py but uses the
    vectorized turbo engine for 20-70x faster per-evaluation.

    Flow:
      1. Download data for all symbols (parallel, batches of 4)
      2. Run TurboEvolutionEngine per symbol (max 2 concurrent)
      3. Collect top-5 genomes per symbol
      4. Build portfolio (4 methods comparison)
      5. Save results to DB
    """
    from datetime import datetime, timezone
    from backend.core.data.central import get_klines_central, TIMEFRAME_MINUTES
    from backend.evolution.core.genome import StrategyGenome
    from backend.evolution.fitness import _evaluate_single_window
    from backend.evolution.portfolio.optimizer import build_portfolio

    status = TurboPortfolioStatus(
        task_id=task_id,
        status="downloading",
        symbols=symbols,
        total_generations=generations,
        started_at=datetime.now(timezone.utc).isoformat(),
    )
    for s in symbols:
        status.symbol_status[s] = "pending"
        status.symbol_best_fitness[s] = -999.0
    _turbo_portfolio_tasks[task_id] = status

    try:
        # ── 1. Download data ──────────────────────────────────────────────
        logger.info(f"[TurboPortfolio {task_id[:8]}] Downloading {len(symbols)} symbols: {symbols}")
        symbols_data_5m = {}

        async def _download_one(symbol: str):
            status.symbol_status[symbol] = "downloading"
            logger.info(f"[TurboPortfolio {task_id[:8]}] Downloading {symbol} ({days}d, 5m)...")
            df = await get_klines_central(symbol, "5m", days, ensure_download=True)
            if df is not None and len(df) >= 1000:
                symbols_data_5m[symbol] = df
                status.symbol_status[symbol] = "pending"
                logger.info(f"[TurboPortfolio {task_id[:8]}] {symbol}: {len(df)} candles loaded")
            else:
                status.symbol_status[symbol] = "error"
                logger.warning(
                    f"[TurboPortfolio {task_id[:8]}] {symbol}: insufficient data "
                    f"(df={'None' if df is None else len(df)})"
                )

        # Download in batches of 4
        for batch_start in range(0, len(symbols), 4):
            batch = symbols[batch_start:batch_start + 4]
            await asyncio.gather(*[_download_one(s) for s in batch])

        # ── 2. Evolve per symbol ──────────────────────────────────────────
        status.status = "evolving"
        valid_symbols = [s for s in symbols if status.symbol_status[s] != "error"]
        logger.info(
            f"[TurboPortfolio {task_id[:8]}] Download complete. "
            f"Valid: {valid_symbols} ({len(valid_symbols)}/{len(symbols)})"
        )

        async def _evolve_one(symbol: str):
            """Run turbo evolution for one symbol and collect results."""
            status.symbol_status[symbol] = "running"
            evo_task_id = str(uuid.uuid4())
            status.symbol_task_ids[symbol] = evo_task_id

            try:
                engine = TurboEvolutionEngine(
                    symbol=symbol,
                    timeframe=timeframe,
                    days=days,
                    popsize=population_size,
                    max_generations=generations,
                    capital=capital,
                    use_surrogate=use_surrogate,
                    use_gpu=False,
                    task_id=evo_task_id,
                )
                result = await engine.run()

                status.symbol_status[symbol] = "done"
                status.symbol_best_fitness[symbol] = result.fitness

                # Build genome dicts for top genomes (turbo only returns best 1,
                # but we store it in the same format as portfolio_engine)
                genome_dict = result.genome.to_dict()
                genome_dict["_evolved_symbol"] = symbol
                genome_dict["genome_id"] = str(uuid.uuid4())

                result_dict = {
                    "fitness": result.fitness,
                    "sharpe": result.sharpe,
                    "sortino": result.sortino,
                    "n_trades": result.n_trades,
                    "max_drawdown": result.max_drawdown,
                }

                # Build top genomes list (best from turbo + any per-gen bests)
                top_genomes = [{
                    "genome": genome_dict,
                    "genome_id": genome_dict["genome_id"],
                    "fitness": result.fitness,
                    "sharpe": result.sharpe,
                    "n_trades": result.n_trades,
                    "max_drawdown": result.max_drawdown,
                }]

                # Add per-generation bests if available
                for entry in engine._best_per_gen[-4:]:  # up to 4 more
                    if entry.get("vector") is not None:
                        g = StrategyGenome.from_vector(np.array(entry["vector"]))
                        gd = g.to_dict()
                        gd["_evolved_symbol"] = symbol
                        gd["genome_id"] = str(uuid.uuid4())
                        top_genomes.append({
                            "genome": gd,
                            "genome_id": gd["genome_id"],
                            "fitness": entry.get("fitness", -999),
                            "sharpe": entry.get("sharpe", 0),
                            "n_trades": entry.get("n_trades", 0),
                            "max_drawdown": entry.get("max_drawdown", 0),
                        })

                status.best_genomes_per_symbol[symbol] = top_genomes

                # Save all top genomes to DB
                if db_save_fn:
                    for tg in top_genomes:
                        try:
                            tg_result = {
                                "fitness": tg.get("fitness", -999),
                                "sharpe": tg.get("sharpe", 0),
                                "n_trades": tg.get("n_trades", 0),
                                "max_drawdown": tg.get("max_drawdown", 0),
                            }
                            await db_save_fn(task_id, tg["genome"], tg_result)
                        except Exception as e:
                            logger.warning(f"[TurboPortfolio] DB save failed for {symbol}: {e}")

                logger.info(
                    f"[TurboPortfolio {task_id[:8]}] {symbol} done: "
                    f"fitness={result.fitness:.4f} trades={result.n_trades} "
                    f"wall={result.wall_time_seconds:.1f}s "
                    f"speedup={result.speedup_vs_classic:.1f}x"
                )

            except Exception as e:
                logger.error(f"[TurboPortfolio {task_id[:8]}] Error evolving {symbol}: {e}", exc_info=True)
                status.symbol_status[symbol] = "error"

        # Run in batches of max 2 concurrent (each turbo engine uses many threads)
        max_concurrent = min(2, max(1, (os.cpu_count() or 2)))
        for batch_start in range(0, len(valid_symbols), max_concurrent):
            batch = valid_symbols[batch_start:batch_start + max_concurrent]
            await asyncio.gather(*[_evolve_one(s) for s in batch])

            # Update generation progress from turbo task status
            for s in batch:
                evo_tid = status.symbol_task_ids.get(s)
                if evo_tid:
                    turbo_st = get_turbo_status(evo_tid)
                    if turbo_st:
                        status.symbol_generation[s] = turbo_st.generation

        # ── 3. Check we have enough successful symbols ────────────────────
        successful = [s for s in symbols if status.symbol_status[s] == "done"]
        if len(successful) < 2:
            status.status = "error"
            status.error = f"Insufficient symbols ({len(successful)} < 2)"
            return

        # ── 4. Portfolio optimization ─────────────────────────────────────
        status.status = "optimizing"

        # Extract returns for portfolio construction
        tf_min = TIMEFRAME_MINUTES.get(timeframe, 60)
        rets_dict = {}
        for s in successful:
            df_base = symbols_data_5m[s]
            df_test = df_base.resample(f"{tf_min}min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna()
            test_start = int(len(df_test) * 0.7)
            test_end = len(df_test)

            top_genomes = status.best_genomes_per_symbol.get(s, [])
            if not top_genomes:
                continue

            # Use best genome's equity curve for portfolio construction
            best_gd = top_genomes[0]["genome"]
            g = StrategyGenome.from_dict(best_gd)
            result = _evaluate_single_window(g, df_test, test_start, test_end, capital, 100.0, return_equity=True)
            n_bars = max(test_end - test_start, 1)
            if result.n_trades == 0 or not result.equity_curve or len(result.equity_curve) < 2:
                rets_dict[s] = np.zeros(n_bars)
            else:
                eq = np.array(result.equity_curve, dtype=float)
                eq = np.maximum(eq, 1e-10)
                rets_dict[s] = np.diff(np.log(eq))

        # Build portfolio with 4 methods
        methods = ["equal", "inverse_variance", "risk_parity", "min_variance"]
        best_sharpe = -999
        for m in methods:
            try:
                p = build_portfolio(rets_dict, method=m, capital=capital)
                res = {
                    "weights": {k: float(v) for k, v in p.weights.items()},
                    "portfolio_sharpe": float(p.portfolio_sharpe),
                    "portfolio_return": float(p.portfolio_return),
                    "portfolio_volatility": float(p.portfolio_volatility),
                    "max_drawdown": float(p.max_drawdown),
                    "diversification": float(p.diversification_ratio),
                    "correlation_matrix": p.correlation_matrix,
                    "method_label": m.replace("_", " ").title(),
                    "method": m,
                }
                status.comparison[m] = res
                if p.portfolio_sharpe > best_sharpe:
                    best_sharpe = p.portfolio_sharpe
                    status.portfolio_result = res
            except Exception as e:
                logger.warning(f"[TurboPortfolio {task_id[:8]}] Portfolio method {m} failed: {e}")

        # ── 5. Done ───────────────────────────────────────────────────────
        status.status = "done"
        status.finished_at = datetime.now(timezone.utc).isoformat()

        if db_save_portfolio_fn:
            try:
                # Enrich portfolio result with per-symbol data for DB callback
                portfolio_with_meta = dict(status.portfolio_result) if status.portfolio_result else {}
                portfolio_with_meta["per_symbol_fitness"] = {
                    s: status.symbol_best_fitness.get(s, -999.0) for s in successful
                }
                portfolio_with_meta["per_symbol_generations"] = {
                    s: status.symbol_generation.get(s, 0) for s in successful
                }
                await db_save_portfolio_fn(task_id, portfolio_with_meta, successful)
            except Exception as e:
                logger.warning(f"[TurboPortfolio {task_id[:8]}] Portfolio DB save failed: {e}")

        logger.info(
            f"[TurboPortfolio {task_id[:8]}] Done! "
            f"{len(successful)}/{len(symbols)} symbols, "
            f"best_method={status.portfolio_result.get('method', '?') if status.portfolio_result else 'N/A'}"
        )

    except Exception as e:
        logger.error(f"[TurboPortfolio {task_id[:8]}] Fatal error: {e}", exc_info=True)
        status.status = "error"
        status.error = str(e)


def get_turbo_portfolio_status(task_id: str) -> Optional[TurboPortfolioStatus]:
    """Get real-time status of a turbo portfolio task."""
    status = _turbo_portfolio_tasks.get(task_id)
    if not status:
        return None

    # Update per-symbol generation progress from sub-tasks
    for symbol, evo_tid in status.symbol_task_ids.items():
        if status.symbol_status.get(symbol) == "running":
            turbo_st = get_turbo_status(evo_tid)
            if turbo_st:
                status.symbol_generation[symbol] = turbo_st.generation
                status.symbol_best_fitness[symbol] = turbo_st.best_fitness

    return status


def cancel_turbo_portfolio(task_id: str) -> bool:
    """Cancel a running turbo portfolio evolution."""
    status = _turbo_portfolio_tasks.get(task_id)
    if not status:
        return False

    for symbol, evo_tid in status.symbol_task_ids.items():
        if status.symbol_status.get(symbol) == "running":
            cancel_turbo_task(evo_tid)

    status.status = "error"
    status.error = "Cancelled by user"
    return True


# ══════════════════════════════════════════════════════════════════════════════
# Standalone turbo evaluation (for validation pipeline acceleration)
# ══════════════════════════════════════════════════════════════════════════════

_validation_feature_cache: Dict[str, PrecomputedFeatures] = {}


def precompute_for_validation(
    df: pd.DataFrame,
    symbol: str,
    oi_aligned: Optional[np.ndarray] = None,
) -> PrecomputedFeatures:
    """
    Pre-compute features for a DataFrame (cached by symbol+length).

    Call this ONCE per symbol before running multiple genome evaluations.
    The returned PrecomputedFeatures is shared across all genomes.
    """
    cache_key = f"{symbol}_{len(df)}"
    if cache_key in _validation_feature_cache:
        return _validation_feature_cache[cache_key]

    engine = TurboEvolutionEngine.__new__(TurboEvolutionEngine)
    engine.capital = 1000.0
    fc = engine._precompute_features(df, oi_aligned)
    _validation_feature_cache[cache_key] = fc
    return fc


def turbo_evaluate_genome(
    genome: StrategyGenome,
    df: pd.DataFrame,
    start_idx: int,
    end_idx: int,
    capital: float = 1000.0,
    position_size: float = 100.0,
    fee_rate: Optional[float] = None,
    precomputed: Optional[PrecomputedFeatures] = None,
    symbol: str = "",
    return_equity: bool = False,
) -> "FitnessResult":
    """
    Turbo drop-in replacement for _evaluate_single_window.

    Uses pre-computed features if available, otherwise computes them.
    ~5-10x faster than classic _evaluate_single_window for repeated evaluations
    on the same DataFrame.

    Args:
        genome: StrategyGenome to evaluate
        df: OHLCV DataFrame
        start_idx, end_idx: bar range
        capital: initial capital
        position_size: trade size
        fee_rate: override fee rate (for MC jitter)
        precomputed: PrecomputedFeatures (pass to reuse across genomes)
        symbol: for cache key
        return_equity: if True, include equity_curve in result

    Returns:
        FitnessResult (same as classic engine)
    """
    from backend.core.strategies.base import BaseStrategy
    from backend.core.probability.scorer import TradeScorer, ScorerWeights

    if fee_rate is None:
        fee_rate = _DEFAULT_FEE_RATE

    # Get or compute features
    if precomputed is not None:
        fc = precomputed
    else:
        fc = precompute_for_validation(df, symbol or "unknown")

    prices = fc.prices
    highs = fc.highs
    lows = fc.lows
    opens = fc.opens
    volumes = fc.volumes
    returns_full = fc.returns
    n = fc.n_bars

    # Fix 9: warmup matches classic engine — max(strategy_warmup + 10, hurst_window + 10)
    strategy_warmup = 50  # CombinedStrategy default
    warmup = max(strategy_warmup + 10, int(genome.hurst_window) + 10)
    actual_start = max(warmup, start_idx)
    if actual_start >= end_idx or (end_idx - actual_start) < 20:
        return FitnessResult(
            genome_id=genome.genome_id, fitness=-10.0, sharpe=0.0,
            brier_score=1.0, max_drawdown=100.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            n_longs=0, n_shorts=0, sortino=0.0, dsr=0.0,
        )

    # Genome-dependent: Kalman
    kalman_xs_full, _ = BaseStrategy.kalman_filter(prices, genome.kalman_q, genome.kalman_r)

    # Scorer
    scorer = TradeScorer(ScorerWeights(
        w_hurst=genome.w_hurst, w_entropy=genome.w_entropy,
        w_kalman=genome.w_kalman, w_dfa=genome.w_dfa,
        w_vol=genome.w_vol, w_stability=genome.w_stability,
        w_tsallis=genome.w_tsallis, w_lyapunov=genome.w_lyapunov,
        w_psd=genome.w_psd, w_autocorr=genome.w_autocorr,
        w_ising_chi=genome.w_ising_chi,
        w_obi=genome.w_obi, w_tfi=genome.w_tfi,
        w_vpin=genome.w_vpin, w_oi=genome.w_oi,
    ))

    signals_arr = np.zeros(n, dtype=np.int64)
    p_wins_arr = np.full(n, 0.5, dtype=np.float64)
    vpin_full = np.zeros(n, dtype=np.float64)
    skewness_full = np.zeros(n, dtype=np.float64)
    illiq_full = np.zeros(n, dtype=np.float64)
    hurst_arr = np.full(n, 0.5, dtype=np.float64)
    entropy_arr = np.full(n, 0.5, dtype=np.float64)
    kalman_deviations = np.zeros(n, dtype=np.float64)

    _phys_cache_local = {}
    for i in range(actual_start, end_idx):
        block = i // _PHYSICS_INTERVAL
        if block not in _phys_cache_local:
            _phys_cache_local[block] = _compute_physics_block(
                genome, prices, returns_full, i,
                highs=highs, lows=lows, opens=opens, volumes=volumes,
                global_cache=fc.physics_blocks,
                timeframe=fc.timeframe,
            )
        phys = _phys_cache_local[block]
        hurst, entropy, dfa_alpha, vol_ratio, regime_stability, levy_tail, \
            tsallis_s, lyap, psd_b, autocorr, skewness, illiquidity, ising_chi = phys

        hurst_arr[i] = hurst
        entropy_arr[i] = entropy
        skewness_full[i] = skewness
        illiq_full[i] = illiquidity

        fair_price = float(kalman_xs_full[i])
        if not np.isfinite(fair_price):
            fair_price = float(prices[i])
        kalman_std = max(
            np.std(prices[max(0, i - 20):i + 1]) * genome.kalman_k, 1e-10
        )
        kalman_deviation = (float(prices[i]) - fair_price) / kalman_std
        if not np.isfinite(kalman_deviation):
            kalman_deviation = 0.0
        kalman_deviations[i] = kalman_deviation

        micro_block = i // _MICRO_INTERVAL
        micro = fc.micro_blocks.get(micro_block, (0.0, 0.0, 0.0, 0.0))
        obi, tfi, vpin_v, oi_change = micro
        vpin_full[i] = vpin_v

        oi_price_div = 0.0
        if i >= 1:
            delta_price = prices[i] - prices[i - 1]
            oi_price_div = float(np.sign(oi_change) * np.sign(delta_price))

        features = {
            "hurst": hurst, "entropy": entropy, "dfa_alpha": dfa_alpha,
            "vol_ratio": vol_ratio, "regime_stability": regime_stability,
            "levy_tail": levy_tail, "kalman_deviation": kalman_deviation,
            "tsallis_entropy": tsallis_s, "lyapunov_exponent": lyap,
            "psd_beta": psd_b, "autocorrelation": autocorr,
            "ising_susceptibility": ising_chi,
            "obi": obi, "tfi": tfi, "vpin": vpin_v,
            "oi_change": oi_change, "oi_price_divergence": oi_price_div,
        }
        p_win, _ = scorer.score(features, "hold")
        p_wins_arr[i] = p_win

    signals_arr = _generate_signals_vectorized(
        hurst_arr, entropy_arr, prices, p_wins_arr, genome, kalman_deviations,
    )

    # Trade execution
    pos_size = position_size or (capital * genome.position_size_pct / 100.0)
    result_tuple = _numba_trade_loop(
        signals_arr, p_wins_arr, prices, highs, lows,
        vpin_full, skewness_full, illiq_full,
        genome.p_min_threshold, genome.stop_loss_pct, genome.take_profit_pct,
        genome.max_leverage, genome.leverage_confidence_floor,
        fee_rate, pos_size, capital,
        actual_start, end_idx,
    )

    trade_pnls, trade_pcts, trade_dirs, trade_p_wins_out, \
        n_trades, n_longs, n_shorts, equity_arr, eq_len, final_cap, \
        _bar_eq_arr, _bar_eq_len = result_tuple

    # Metrics
    # Fix 8: zero-trade fitness matches classic (-5.0, not -1.0)
    n_trades = int(n_trades)
    if n_trades == 0:
        return FitnessResult(
            genome_id=genome.genome_id, fitness=-5.0, sharpe=0.0,
            brier_score=1.0, max_drawdown=0.0, n_trades=0,
            profit_factor=0.0, win_rate=0.0, total_return_pct=0.0,
            n_longs=0, n_shorts=0, sortino=0.0, dsr=0.0,
        )

    pnls = list(trade_pnls[:n_trades])
    pcts = list(trade_pcts[:n_trades])
    eq = _bar_eq_arr[:_bar_eq_len]

    sharpe = _compute_sharpe(pcts) if len(pcts) > 1 else 0.0
    sortino = _compute_sortino(pcts) if len(pcts) > 1 else 0.0
    max_dd = _compute_max_drawdown(list(eq)) if _bar_eq_len > 1 else 0.0
    total_ret = (float(final_cap) - capital) / capital * 100.0

    wins = sum(1 for p in pnls if p > 0)
    losses = sum(1 for p in pnls if p <= 0)
    win_rate = wins / max(n_trades, 1)
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    pf = gross_profit / max(gross_loss, 1e-10)

    equity_curve = list(eq) if return_equity else None

    # Fix 7: Full composite fitness matching _compute_fitness in fitness.py
    r_arr = np.array(pcts, dtype=np.float64)
    r_std = max(r_arr.std(), 1e-10)
    r_centered = (r_arr - r_arr.mean()) / r_std
    skew_r = float(np.mean(r_centered ** 3)) if len(r_arr) > 2 else 0.0
    kurt_r = float(np.mean(r_centered ** 4) - 3.0) if len(r_arr) > 3 else 0.0
    dsr = _compute_deflated_sharpe(sharpe, len(r_arr), skew_r, kurt_r, max(1, 1))

    # Brier score (use p_wins from trades)
    trade_p_wins_list = list(trade_p_wins_out[:n_trades])
    outcomes = [1 if p > 0 else 0 for p in pnls]
    try:
        bs = brier_score(trade_p_wins_list, outcomes)
    except Exception:
        bs = 0.5

    sharpe_norm = max(min(sortino / 6.0, 1.0), -1.0)
    pf_norm = max(min((pf - 1.0) / 2.0, 1.0), -1.0)
    dd_penalty = max_dd / 100.0
    calibration_bonus = max(0.0, (1.0 - bs) - 0.60)

    n_oos_bars = max(1, end_idx - start_idx)
    trade_target = max(50, n_oos_bars // 200)
    trade_penalty = max(0.0, 1.0 - n_trades / trade_target) ** 2

    hard_reject = _MIN_TRADES_HARD_REJECT   # 10
    soft_floor = _MIN_TRADES_FLOOR           # 30

    if n_trades < soft_floor:
        progressive_trade_penalty = 0.30 * (1.0 - n_trades / soft_floor)
    else:
        progressive_trade_penalty = 0.0

    trade_bonus = min(0.05, 0.05 * math.log1p(n_trades) / math.log1p(100))

    n_active_features = sum(1 for f in [
        genome.use_dfa, genome.multi_scale, genome.use_lyapunov,
        genome.use_psd, genome.use_hull, genome.use_mtf, genome.use_ising,
    ] if f >= 0.5)
    complexity_penalty = 0.08 * (n_active_features / 7.0)

    skewness_penalty = max(0.0, -skew_r) * 0.05

    # Degrees-of-freedom penalty (synced with fitness.py)
    from backend.evolution.fitness import _DOF_BASE_PARAMS, _DOF_TRADES_PER_PARAM, _DOF_PENALTY_MAX
    n_effective_params = _DOF_BASE_PARAMS + n_active_features
    min_trades_dof = _DOF_TRADES_PER_PARAM * n_effective_params
    if n_trades < min_trades_dof:
        dof_penalty = _DOF_PENALTY_MAX * (1.0 - n_trades / max(1, min_trades_dof)) ** 2
    else:
        dof_penalty = 0.0

    fitness = (
        W_SHARPE * sharpe_norm
        + W_CALIBRATION * calibration_bonus
        + W_PROFIT_FACTOR * pf_norm
        - W_DRAWDOWN * dd_penalty
        - W_TRADE_COUNT * trade_penalty
        - progressive_trade_penalty
        + trade_bonus
        - complexity_penalty
        - skewness_penalty
        - dof_penalty
    )

    if n_trades < hard_reject:
        fitness = -1.0
    elif n_trades < soft_floor:
        fitness = min(fitness, -1.0)

    return FitnessResult(
        genome_id=genome.genome_id,
        fitness=round(float(fitness), 4),
        sharpe=round(float(sharpe), 4),
        sortino=round(float(sortino), 4),
        brier_score=round(float(bs), 4),
        max_drawdown=round(float(max_dd), 4),
        n_trades=n_trades,
        profit_factor=round(float(pf), 4),
        win_rate=round(float(win_rate), 4),
        total_return_pct=round(float(total_ret), 4),
        n_longs=int(n_longs),
        n_shorts=int(n_shorts),
        dsr=round(float(dsr), 4),
        skewness=round(float(skew_r), 4),
        equity_curve=equity_curve,
    )
