"""GPU (CuPy CUDA) & Multi-Core Numba Acceleration Layer for quant_core."""

from .gpu_engine import (
    HardwareBackendInfo,
    detect_hardware_backend,
    gpu_monte_carlo_paths,
    gpu_stationary_bootstrap_sharpe,
    parallel_map_configs,
)

__all__ = [
    "HardwareBackendInfo",
    "detect_hardware_backend",
    "gpu_monte_carlo_paths",
    "gpu_stationary_bootstrap_sharpe",
    "parallel_map_configs",
]
