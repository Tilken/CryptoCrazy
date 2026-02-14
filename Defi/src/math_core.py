"""
src/math_core.py - A Verdade Matemática: Uniswap V3, Fees e Perda Impermanente.

Consolida UniswapPosition, estimate_fee_income (volume, pool_fee, tvl) e calculate_impermanent_loss.
"""

import math
from typing import Tuple


DEFAULT_TVL_USD = 500_000_000


def _sqrt_price(p: float) -> float:
    return math.sqrt(p)


def _token_amounts_from_liquidity(
    L: float, sqrt_p: float, sqrt_pa: float, sqrt_pb: float
) -> Tuple[float, float]:
    if sqrt_p <= sqrt_pa:
        token0 = L * (1.0 / sqrt_pa - 1.0 / sqrt_pb)
        token1 = 0.0
    elif sqrt_p >= sqrt_pb:
        token0 = 0.0
        token1 = L * (sqrt_pb - sqrt_pa)
    else:
        token0 = L * (1.0 / sqrt_p - 1.0 / sqrt_pb)
        token1 = L * (sqrt_p - sqrt_pa)
    return token0, token1


def _liquidity_from_capital_usd(
    capital_usd: float,
    current_price: float,
    lower_price: float,
    upper_price: float,
) -> float:
    sqrt_p = _sqrt_price(current_price)
    sqrt_pa = _sqrt_price(lower_price)
    sqrt_pb = _sqrt_price(upper_price)
    if current_price <= lower_price:
        denom = current_price * (1.0 / sqrt_pa - 1.0 / sqrt_pb)
        if denom <= 0:
            raise ValueError("lower_price must be < upper_price")
        return capital_usd / denom
    if current_price >= upper_price:
        denom = sqrt_pb - sqrt_pa
        if denom <= 0:
            raise ValueError("lower_price must be < upper_price")
        return capital_usd / denom
    denom = 2.0 * sqrt_p - current_price / sqrt_pb - sqrt_pa
    if denom <= 0:
        raise ValueError("Invalid range or price for in-range liquidity")
    return capital_usd / denom


def calculate_impermanent_loss(entry_price: float, current_price: float) -> float:
    """
    Perda impermanente (decimal) para um par 50/50.
    IL = 1 - 2*sqrt(r)/(1+r), onde r = current_price / entry_price.
    Retorno: 0.05 = 5% de perda.
    """
    if entry_price <= 0:
        return 0.0
    r = current_price / entry_price
    if r <= 0:
        return 1.0
    value_lp_vs_hodl = 2.0 * math.sqrt(r) / (1.0 + r)
    return 1.0 - value_lp_vs_hodl


class UniswapPosition:
    """
    Posição de liquidez concentrada Uniswap V3.
    Preço = ratio (token_A / token_B); capital em USD.
    """

    def __init__(
        self,
        current_price: float,
        lower_price: float,
        upper_price: float,
        initial_capital_usd: float,
    ) -> None:
        if lower_price >= upper_price:
            raise ValueError("lower_price must be < upper_price")
        if initial_capital_usd <= 0:
            raise ValueError("initial_capital_usd must be positive")
        self._lower_price = lower_price
        self._upper_price = upper_price
        self._initial_capital_usd = initial_capital_usd
        self._sqrt_pa = _sqrt_price(lower_price)
        self._sqrt_pb = _sqrt_price(upper_price)
        self._L = _liquidity_from_capital_usd(
            initial_capital_usd, current_price, lower_price, upper_price
        )

    def calculate_current_value(self, new_price: float) -> float:
        sqrt_p = _sqrt_price(new_price)
        token0, token1 = _token_amounts_from_liquidity(
            self._L, sqrt_p, self._sqrt_pa, self._sqrt_pb
        )
        return token0 * new_price + token1

    def get_token_amounts(self, price: float) -> Tuple[float, float]:
        sqrt_p = _sqrt_price(price)
        return _token_amounts_from_liquidity(
            self._L, sqrt_p, self._sqrt_pa, self._sqrt_pb
        )

    def estimate_fee_income(
        self,
        volume: float,
        pool_fee: float = 0.0005,
        tvl: float = DEFAULT_TVL_USD,
    ) -> float:
        """
        Receita em taxas (USD) no período. volume = volume no período (ex: horário).
        Aceita tvl, volume e pool_fee corretamente.
        """
        if tvl <= 0:
            return 0.0
        pool_fees_from_volume = volume * pool_fee
        my_share = min(1.0, self._initial_capital_usd / tvl)
        return pool_fees_from_volume * my_share

    @property
    def liquidity(self) -> float:
        return self._L

    @property
    def initial_capital_usd(self) -> float:
        return self._initial_capital_usd

    @property
    def lower_price(self) -> float:
        return self._lower_price

    @property
    def upper_price(self) -> float:
        return self._upper_price
