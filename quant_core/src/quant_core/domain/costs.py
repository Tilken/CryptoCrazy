"""Realistic transaction cost models (maker/taker, vol-scaled slippage, funding, stress)."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from enum import Enum


class ExecutionLiquidity(str, Enum):
    MAKER = "maker"
    TAKER = "taker"


@dataclass(frozen=True)
class CostBreakdown:
    """Per-event cost breakdown as fractions of notional."""

    fee_rate: float
    slippage_rate: float
    total_one_way: float


class CostModel(abc.ABC):
    """Abstract cost model so Crypto (Phase 1) and B3 (Phase 2) share one simulator interface."""

    @abc.abstractmethod
    def one_way_cost(
        self,
        *,
        liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
        bar_volatility: float = 0.0,
        stress_multiplier: float = 1.0,
    ) -> CostBreakdown:
        """Compute one-way execution cost fraction of traded notional."""

    @abc.abstractmethod
    def funding_cashflow_rate(self, position: float, funding_rate: float) -> float:
        """Signed funding cost fraction for holding ``position`` across a funding settlement.

        Convention: positive return value = COST paid by strategy; negative = INCOME received.
        For crypto perpetuals: long (+1) pays positive funding; short (-1) receives it.
        """


@dataclass(frozen=True)
class CryptoCostModel(CostModel):
    """Realistic crypto spot/perp cost model with stress-testing support."""

    maker_fee: float = 0.0002        # 2 bps
    taker_fee: float = 0.00055       # 5.5 bps (Bybit VIP0 / conservative vs Binance 5 bps)
    base_slippage: float = 0.0003    # 3 bps base slippage on market/taker orders
    maker_slippage: float = 0.0      # 0 bps for resting limit fills
    vol_slippage_mult: float = 0.10  # extra slippage = mult * bar_volatility (e.g., ATR/close)
    max_slippage: float = 0.0050     # cap extreme outlier bar slippage at 50 bps

    def one_way_cost(
        self,
        *,
        liquidity: ExecutionLiquidity = ExecutionLiquidity.TAKER,
        bar_volatility: float = 0.0,
        stress_multiplier: float = 1.0,
    ) -> CostBreakdown:
        if stress_multiplier <= 0:
            raise ValueError("stress_multiplier must be positive")
        vol = max(0.0, float(bar_volatility))
        if liquidity == ExecutionLiquidity.MAKER:
            fee = self.maker_fee * stress_multiplier
            slip = self.maker_slippage * stress_multiplier
        else:
            fee = self.taker_fee * stress_multiplier
            raw_slip = min(self.base_slippage + self.vol_slippage_mult * vol, self.max_slippage)
            slip = raw_slip * stress_multiplier
        return CostBreakdown(fee_rate=fee, slippage_rate=slip, total_one_way=fee + slip)

    def funding_cashflow_rate(self, position: float, funding_rate: float) -> float:
        return float(position) * float(funding_rate)


CRYPTO_PERP_DEFAULT_COSTS = CryptoCostModel(
    maker_fee=0.0002,
    taker_fee=0.00055,
    base_slippage=0.0003,
    vol_slippage_mult=0.10,
)

CRYPTO_SPOT_DEFAULT_COSTS = CryptoCostModel(
    maker_fee=0.0010,
    taker_fee=0.0010,
    base_slippage=0.0003,
    vol_slippage_mult=0.10,
)
