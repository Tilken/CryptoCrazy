from pydantic import BaseModel
from typing import Literal


class OracleRequest(BaseModel):
    pair_index: int
    capital_usd: float
    risk_appetite: int  # 0-100
    custom_lower_price: float | None = None  # Optional: user-defined lower bound
    custom_upper_price: float | None = None  # Optional: user-defined upper bound
    fee_tier_override: int | None = None  # Optional: force specific fee tier (1, 5, 30, 100 bps)


class FeeTier(BaseModel):
    fee_bps: int  # 1, 5, 30, 100
    fee_percent: str  # "0.01%", "0.05%", "0.3%", "1%"
    pool_address: str | None = None


class PriceRange(BaseModel):
    lower_price: float
    upper_price: float
    current_price: float
    range_percent: float
    lower_tick: int
    upper_tick: int


class TokenAmounts(BaseModel):
    token0_symbol: str
    token0_amount: float
    token0_usd_value: float
    token1_symbol: str
    token1_amount: float
    token1_usd_value: float


class OracleResult(BaseModel):
    profit_probability: float
    estimated_apy: float
    impermanent_loss_risk: Literal["Low", "Medium", "High"]
    hurst_exponent: float
    price_range: PriceRange
    recommended_fee_tier: FeeTier
    alternative_fee_tiers: list[FeeTier]
    token_amounts: TokenAmounts
    network: str
    network_chain_id: int
    simulation_runs: int
    time_horizon_days: int
    confidence_interval: tuple[float, float]
