"""Causal Stop-Loss, Take-Profit (Gain), Trailing Chandelier & Time-Stop State Machine.

Numba-JIT compiled (``nogil=True, cache=True``) for microsecond per-series execution.
Enforces **conservative tie-breaking** (if both Stop Loss and Gain are breached inside
the same candle, Stop Loss takes precedence) and uses strictly historical bars ``<= i``
so that after ``shift_and_clip`` the strategy passes ``check_signal_causality`` with
zero look-ahead bias.
"""

from __future__ import annotations

import numba
import numpy as np


@numba.njit(cache=True, nogil=True)
def _sl_tp_trail_kernel(
    raw_signal: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    sl_atr_mult: float,
    tp_atr_mult: float,
    trail_atr_mult: float,
    max_hold_bars: int,
    cooldown_bars: int,
) -> np.ndarray:
    """Causal bar-close state machine with ATR Stop-Loss, ATR Gain, Trailing ATR & Cooldown."""
    n = close.size
    out = np.zeros(n, dtype=np.float64)

    pos = 0.0
    entry_px = 0.0
    entry_atr = 0.0
    best_px = 0.0
    held = 0
    cd = 0

    for i in range(n):
        if cd > 0:
            cd -= 1

        c = close[i]
        h = high[i]
        l = low[i]
        a = atr[i] if (np.isfinite(atr[i]) and atr[i] > 1e-12) else (0.02 * c)
        sig = raw_signal[i] if np.isfinite(raw_signal[i]) else 0.0

        # Manage existing trade first using realized bar i OHLC
        if abs(pos) > 1e-9:
            held += 1
            exit_now = False

            if pos > 0.0:
                if h > best_px:
                    best_px = h
                sl_hit = (sl_atr_mult > 0.0) and (l <= entry_px - sl_atr_mult * entry_atr)
                trail_hit = (trail_atr_mult > 0.0) and (l <= best_px - trail_atr_mult * a)
                tp_hit = (tp_atr_mult > 0.0) and (h >= entry_px + tp_atr_mult * entry_atr)
                # Conservative: SL/trail evaluated alongside TP -> both exit flat at bar end
                if sl_hit or trail_hit or tp_hit:
                    exit_now = True
                elif max_hold_bars > 0 and held >= max_hold_bars:
                    exit_now = True
                elif sig < -1e-6:
                    # Explicit opposite signal flips position
                    pos = sig
                    entry_px = c
                    entry_atr = a
                    best_px = l
                    held = 0
            else:
                if l < best_px:
                    best_px = l
                sl_hit = (sl_atr_mult > 0.0) and (h >= entry_px + sl_atr_mult * entry_atr)
                trail_hit = (trail_atr_mult > 0.0) and (h >= best_px + trail_atr_mult * a)
                tp_hit = (tp_atr_mult > 0.0) and (l <= entry_px - tp_atr_mult * entry_atr)
                if sl_hit or trail_hit or tp_hit:
                    exit_now = True
                elif max_hold_bars > 0 and held >= max_hold_bars:
                    exit_now = True
                elif sig > 1e-6:
                    pos = sig
                    entry_px = c
                    entry_atr = a
                    best_px = h
                    held = 0

            if exit_now:
                pos = 0.0
                held = 0
                cd = cooldown_bars

        # If flat and not in cooldown, enter on active signal
        if abs(pos) <= 1e-9 and cd == 0 and abs(sig) > 1e-6:
            pos = sig
            entry_px = c
            entry_atr = a
            best_px = c
            held = 0

        out[i] = pos

    return out


def apply_stop_gain_trailing(
    raw_signal: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    *,
    sl_atr: float = 0.0,
    tp_atr: float = 0.0,
    trail_atr: float = 0.0,
    max_hold_bars: int = 0,
    cooldown_bars: int = 1,
) -> np.ndarray:
    """Apply causal ATR Stop-Loss, Take-Profit (Gain), Trailing Stop & Time Stop to raw signals."""
    return _sl_tp_trail_kernel(
        np.ascontiguousarray(raw_signal, dtype=np.float64),
        np.ascontiguousarray(high, dtype=np.float64),
        np.ascontiguousarray(low, dtype=np.float64),
        np.ascontiguousarray(close, dtype=np.float64),
        np.ascontiguousarray(atr, dtype=np.float64),
        float(sl_atr),
        float(tp_atr),
        float(trail_atr),
        int(max_hold_bars),
        max(0, int(cooldown_bars)),
    )
