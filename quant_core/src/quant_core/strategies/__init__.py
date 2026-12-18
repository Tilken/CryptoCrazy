"""Deterministic Phase-1 Crypto strategy families."""

from .base_helpers import causal_vol_scale, shift_and_clip
from .cross_sectional import CrossSectionalMomentumStrategy, CrossSectionalReversalStrategy
from .crypto_microstructure import (
    AsymmetricCryptoTrendStrategy,
    CrossSectionalFundingSpreadStrategy,
    FundingExtremeContrarianStrategy,
    OIDivergenceTrendStrategy,
)
from .funding_carry import FundingCarryStrategy
from .liquidation_reversion import PostLiquidationReversionStrategy
from .trend_following import DonchianTrendStrategy, TSMomentumStrategy
from .volatility_breakout import VolatilitySqueezeBreakoutStrategy

DIRECTIONAL_STRATEGIES = (
    DonchianTrendStrategy(),
    TSMomentumStrategy(),
    AsymmetricCryptoTrendStrategy(),
    VolatilitySqueezeBreakoutStrategy(),
    PostLiquidationReversionStrategy(),
    FundingExtremeContrarianStrategy(),
    OIDivergenceTrendStrategy(),
)

CROSS_SECTIONAL_STRATEGIES = (
    CrossSectionalMomentumStrategy(),
    CrossSectionalReversalStrategy(),
    CrossSectionalFundingSpreadStrategy(),
)

CARRY_STRATEGIES = (
    FundingCarryStrategy(),
)

__all__ = [
    "shift_and_clip",
    "causal_vol_scale",
    "DonchianTrendStrategy",
    "TSMomentumStrategy",
    "AsymmetricCryptoTrendStrategy",
    "VolatilitySqueezeBreakoutStrategy",
    "PostLiquidationReversionStrategy",
    "FundingExtremeContrarianStrategy",
    "OIDivergenceTrendStrategy",
    "CrossSectionalMomentumStrategy",
    "CrossSectionalReversalStrategy",
    "CrossSectionalFundingSpreadStrategy",
    "FundingCarryStrategy",
    "DIRECTIONAL_STRATEGIES",
    "CROSS_SECTIONAL_STRATEGIES",
    "CARRY_STRATEGIES",
]
