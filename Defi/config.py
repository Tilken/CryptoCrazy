"""
config.py - Parâmetros globais do Framework de Backtest DeFi.

Arquiteto de Software Quantitativo | Ponto único de configuração.
"""

from pathlib import Path

# --- Paths (saída centralizada: todos os artefatos do backtest em output/) ---
PROJECT_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = PROJECT_ROOT / "output"  # CSVs, PNGs e logs do Framework
CANDIDATES_CSV = PROJECT_ROOT / "top_candidates.csv"  # Entrada (gerado por market_scanner)

# --- Capital e Taxas ---
INITIAL_CAPITAL = 2000.0
FEE_TIER_DEFAULT = 0.0005  # 0.05% (fallback; por categoria em strategy.py)
GAS_COST_REBALANCE = 5.0
DAYS_PER_YEAR = 365

# --- Slippage (basis points: 30 bps = 0.3% por troca ao rebalancear) ---
SLIPPAGE_BPS = 30

# --- Ranges por Categoria (decimal: 0.001 = 0.1%) ---
RANGE_STABLE_PCT = 0.001      # 0.1%
RANGE_CORRELATED_PCT = 0.005  # 0.5%
RANGE_VOLATILE_PCT = 0.10     # 10% (base para Bluechip)

# --- Rebalanceamento ---
HURST_WINDOW = 200
HURST_THRESHOLD_VOLATILE = 0.60   # Só rebalanceia se Hurst > este valor (Bluechip)
HURST_THRESHOLD_STABLE_CORR = 0.30  # Baixo = permite rebal quando fora do range (raramente)
REBALANCE_BUFFER_VOLATILE = 0.02   # 2% (Bluechip)
REBALANCE_BUFFER_STABLE_CORR = 0.05 # 5% (Stable/Correlated: só rebal se romper muito)
COOLDOWN_HOURS = 24

# --- Parameter Sweep: ranges adicionais para pares voláteis (comparar 5%, 10%, 15%) ---
PARAMETER_SWEEP_RANGES_PCT = [0.05, 0.10, 0.15]  # 5%, 10%, 15%

# --- Data ---
BINANCE_KLINE_LIMIT = 1000
STABLE_SERIES_PERIODS = 1000
STABLE_SERIES_START = "2024-01-01"
