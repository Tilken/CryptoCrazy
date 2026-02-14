"""
uniswap_math.py - Núcleo matemático para simulação de posição Uniswap V3 (liquidez concentrada).

Quant Developer | Delta Neutra / LP Concentrado
Fórmulas baseadas na documentação oficial Uniswap V3 (sqrt price, holdings in/out of range).
Dependências: math, numpy apenas.
"""

import math
from typing import Tuple


# TVL estimado da pool ETH/USDC para normalizar fee income (USD)
DEFAULT_TVL_ESTIMATED_USD = 500_000_000


def _sqrt_price(p: float) -> float:
    """Raiz quadrada do preço (P = USDC por ETH)."""
    return math.sqrt(p)


def _token_amounts_from_liquidity(
    L: float,
    sqrt_p: float,
    sqrt_pa: float,
    sqrt_pb: float,
) -> Tuple[float, float]:
    """
    Retorna (amount_token0, amount_token1) dado L e preço atual sqrt_p.
    token0 = ETH, token1 = USDC. Preço P = USDC/ETH.

    Fórmulas Uniswap V3:
    - Abaixo do range (p <= pa): token0 = L * (1/sqrt_pa - 1/sqrt_pb), token1 = 0
    - Acima do range (p >= pb): token0 = 0, token1 = L * (sqrt_pb - sqrt_pa)
    - No range (pa < p < pb): token0 = L * (1/sqrt_p - 1/sqrt_pb), token1 = L * (sqrt_p - sqrt_pa)
    """
    if sqrt_p <= sqrt_pa:
        # Abaixo do range: 100% em token0 (ETH)
        token0 = L * (1.0 / sqrt_pa - 1.0 / sqrt_pb)
        token1 = 0.0
    elif sqrt_p >= sqrt_pb:
        # Acima do range: 100% em token1 (USDC)
        token0 = 0.0
        token1 = L * (sqrt_pb - sqrt_pa)
    else:
        # No range: mix ETH e USDC
        token0 = L * (1.0 / sqrt_p - 1.0 / sqrt_pb)
        token1 = L * (sqrt_p - sqrt_pa)
    return token0, token1


def _liquidity_from_capital_usd(
    capital_usd: float,
    current_price: float,
    lower_price: float,
    upper_price: float,
) -> float:
    """
    Calcula a liquidez L que o capital_usd compra no preço current_price,
    dado o range [lower_price, upper_price]. Preço = USDC por ETH.
    """
    sqrt_p = _sqrt_price(current_price)
    sqrt_pa = _sqrt_price(lower_price)
    sqrt_pb = _sqrt_price(upper_price)

    if current_price <= lower_price:
        # Abaixo do range: valor = token0 * P = L * (1/sqrt_pa - 1/sqrt_pb) * P
        denom = current_price * (1.0 / sqrt_pa - 1.0 / sqrt_pb)
        if denom <= 0:
            raise ValueError("lower_price must be < upper_price")
        return capital_usd / denom
    if current_price >= upper_price:
        # Acima do range: valor = token1 = L * (sqrt_pb - sqrt_pa)
        denom = sqrt_pb - sqrt_pa
        if denom <= 0:
            raise ValueError("lower_price must be < upper_price")
        return capital_usd / denom
    # No range: valor = L * (2*sqrt_p - P/sqrt_pb - sqrt_pa)
    denom = 2.0 * sqrt_p - current_price / sqrt_pb - sqrt_pa
    if denom <= 0:
        raise ValueError("Invalid range or price for in-range liquidity")
    return capital_usd / denom


class UniswapPosition:
    """
    Simula uma posição de liquidez concentrada (V3) a partir de um investimento
    inicial em USD. Usa o L calculado no init para derivar balanços em qualquer
    preço (inclui perda impermanente).
    """

    def __init__(
        self,
        current_price: float,
        lower_price: float,
        upper_price: float,
        initial_capital_usd: float,
    ) -> None:
        """
        current_price: preço do ETH no momento da entrada (USD).
        lower_price, upper_price: range da pool (USD).
        initial_capital_usd: capital investido (ex: 1000).
        """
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
        """
        Valor total da posição em USD no preço new_price.
        Usa o L fixo para obter token0 (ETH) e token1 (USDC) e retorna
        ETH * new_price + USDC (simula IL).
        """
        sqrt_p = _sqrt_price(new_price)
        token0_eth, token1_usdc = _token_amounts_from_liquidity(
            self._L, sqrt_p, self._sqrt_pa, self._sqrt_pb
        )
        return token0_eth * new_price + token1_usdc

    def get_token_amounts(self, price: float) -> Tuple[float, float]:
        """
        Retorna (amount_ETH, amount_USDC) da posição no preço dado.
        Útil para delta neutra: o short deve cobrir amount_ETH.
        """
        sqrt_p = _sqrt_price(price)
        return _token_amounts_from_liquidity(
            self._L, sqrt_p, self._sqrt_pa, self._sqrt_pb
        )

    def estimate_fee_income(
        self,
        volume_24h: float,
        pool_fee_tier: float = 0.003,
        tvl_estimado_usd: float = DEFAULT_TVL_ESTIMATED_USD,
    ) -> float:
        """
        Estima receita em taxas (USD) em 24h.
        Heurística: nossa fatia do volume proporcional ao tamanho do range
        vs. TVL da pool. Fórmula: (volume_24h * pool_fee_tier) * (meu_investimento / tvl_estimado).
        """
        if tvl_estimado_usd <= 0:
            return 0.0
        pool_fees_from_volume = volume_24h * pool_fee_tier
        my_share = self._initial_capital_usd / tvl_estimado_usd
        return pool_fees_from_volume * my_share

    @property
    def liquidity(self) -> float:
        """Liquidez L da posição (para inspeção)."""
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


if __name__ == "__main__":
    # Teste unitário interno
    current = 2000.0
    lower = 1800.0
    upper = 2200.0
    capital = 1000.0

    pos = UniswapPosition(current, lower, upper, capital)

    print("=== UniswapPosition - Teste unitário ===\n")
    print(f"Entrada: ETH @ ${current:.0f}, Range ${lower:.0f}-${upper:.0f}, Capital ${capital:.0f}")
    print(f"Liquidez L = {pos.liquidity:.6f}\n")

    # ETH cai para 1800 (deve ser < 1000 por IL)
    price_low = 1800.0
    value_low = pos.calculate_current_value(price_low)
    print(f"Se ETH cair para ${price_low:.0f}: valor da posição = ${value_low:.2f}")
    print(f"  (esperado < $1000 por perda impermanente)\n")

    # ETH sobe para 2200
    price_high = 2200.0
    value_high = pos.calculate_current_value(price_high)
    print(f"Se ETH subir para ${price_high:.0f}: valor da posição = ${value_high:.2f}")

    # Bônus: valor no meio do range (deve ser próximo do inicial)
    value_mid = pos.calculate_current_value(current)
    print(f"\nValor no preço de entrada (${current:.0f}): ${value_mid:.2f}")
