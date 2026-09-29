import numpy as np
import time
from numba import njit, cuda
import math

N = 35000
np.random.seed(42)
prices = 80000 + np.cumsum(np.random.randn(N) * 50)
closes = prices.astype(np.float64)


@njit
def backtest_cpu(closes, threshold=0.01):
    capital = 1000.0
    position = 0.0
    trades = 0
    for i in range(100, len(closes)):
        mean = 0.0
        for j in range(i-100, i):
            mean += closes[j]
        mean /= 100.0
        dev = (closes[i] - mean) / mean
        if position == 0 and dev < -threshold:
            position = capital / closes[i]
            trades += 1
        elif position > 0 and dev > threshold:
            capital = position * closes[i]
            position = 0
            trades += 1
    return capital, trades


backtest_cpu(closes)

t0 = time.perf_counter()
for _ in range(100):
    backtest_cpu(closes)
cpu_backtest = (time.perf_counter() - t0) / 100
print(f"Backtest CPU (1 eval): {cpu_backtest*1000:.2f}ms")


@njit
def hurst_cpu(ts, lags_count=20):
    n = len(ts)
    lags = np.array([max(2, int(n * (i+1) / (lags_count+1))) for i in range(lags_count)])
    rs_values = np.empty(lags_count)
    for k in range(lags_count):
        lag = lags[k]
        sub = ts[-lag:]
        m = np.mean(sub)
        y = np.empty(lag)
        for j in range(lag):
            y[j] = sub[j] - m
        cumdev = np.cumsum(y)
        R = np.max(cumdev) - np.min(cumdev)
        S = np.std(sub)
        rs_values[k] = R / S if S > 0 else 0
    return rs_values[-1]


hurst_cpu(closes)
t0 = time.perf_counter()
for _ in range(1000):
    hurst_cpu(closes)
cpu_hurst = (time.perf_counter() - t0) / 1000
print(f"Hurst CPU: {cpu_hurst*1000:.3f}ms")

t0 = time.perf_counter()
for _ in range(30):
    backtest_cpu(closes + np.random.randn(N) * 10)
cpu_mc = time.perf_counter() - t0
print(f"MC 30 sims CPU: {cpu_mc*1000:.1f}ms")

t0 = time.perf_counter()
for _ in range(40):
    backtest_cpu(closes)
cpu_pop = time.perf_counter() - t0
print(f"Pop 40 CPU sequential: {cpu_pop*1000:.1f}ms")

try:
    if cuda.is_available():
        @cuda.jit
        def gpu_kernel(closes, results, n):
            idx = cuda.grid(1)
            if idx < n:
                capital = 1000.0
                position = 0.0
                trades = 0
                for i in range(100, len(closes)):
                    mean_val = 0.0
                    for j in range(i-100, i):
                        mean_val += closes[j]
                    mean_val /= 100.0
                    dev = (closes[i] - mean_val) / mean_val
                    if position == 0 and dev < -0.01:
                        position = capital / closes[i]
                        trades += 1
                    elif position > 0 and dev > 0.01:
                        capital = position * closes[i]
                        position = 0
                        trades += 1
                results[idx] = capital

        d_closes = cuda.to_device(closes)
        n_pop = 40
        results = cuda.device_array(n_pop, dtype=np.float64)

        gpu_kernel[1, 32](d_closes, results, n_pop)
        cuda.synchronize()

        t0 = time.perf_counter()
        gpu_kernel[1, n_pop](d_closes, results, n_pop)
        cuda.synchronize()
        gpu_pop = time.perf_counter() - t0
        print(f"Pop 40 GPU parallel: {gpu_pop*1000:.1f}ms")
        print(f"GPU speedup (pop): {cpu_pop/gpu_pop:.1f}x")

        t0 = time.perf_counter()
        gpu_kernel[1, 30](d_closes, results[:30], 30)
        cuda.synchronize()
        gpu_mc = time.perf_counter() - t0
        print(f"MC 30 GPU: {gpu_mc*1000:.1f}ms")
        print(f"GPU speedup (MC): {cpu_mc/gpu_mc:.1f}x")
    else:
        print("CUDA not available")
except Exception as e:
    print(f"GPU error: {e}")

print("\n=== SUMMARY ===")
print(f"Single backtest eval: {cpu_backtest*1000:.2f}ms")
print(f"Pop 40 (CPU seq): {cpu_pop*1000:.1f}ms = {cpu_pop/40*1000:.2f}ms/eval")
print(f"Current pipeline (pop40 x gen15 x 5WF): ~{40*15*5*cpu_backtest:.0f}s = {40*15*5*cpu_backtest/60:.1f}min (backtest only)")
