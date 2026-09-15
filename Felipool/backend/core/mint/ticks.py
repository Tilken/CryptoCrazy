"""Tick math da Uniswap v3 para montar posição — unidades RAW vs HUMANAS.

A armadilha que já custou caro neste projeto (ver VALIDACAO_BACKTEST_20260704,
o bug do lado volátil na Gamma): **token0 é o de MENOR endereço**, não o que o
usuário tem na cabeça. Em cbBTC/USDC na Base, USDC (0x8335…) < cbBTC (0xcbB7…),
então token0 = USDC e o preço da pool é cbBTC-por-USDC — o inverso do preço que
qualquer pessoa diz em voz alta.

Convenções deste módulo, explícitas para não repetir o erro:

- `price01` = quanto de **token1** vale 1 **token0**, em unidades HUMANAS.
- Preço cru da pool (o que vira tick) = `price01 · 10^(dec1 − dec0)`.
- `tick = log(price_raw) / log(1.0001)`.
- O usuário pensa em "preço do ativo volátil em USD". A conversão para
  `price01` depende de qual lado é o volátil, e é feita por `usd_range_to_price01`
  — com teste dos dois casos.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

TICK_BASE = 1.0001
MIN_TICK = -887272
MAX_TICK = 887272


def price01_to_raw(price01: float, dec0: int, dec1: int) -> float:
    """Preço humano (token1 por token0) → preço cru da pool."""
    return price01 * (10 ** (dec1 - dec0))


def raw_to_price01(raw: float, dec0: int, dec1: int) -> float:
    return raw * (10 ** (dec0 - dec1))


def price01_to_tick(price01: float, dec0: int, dec1: int) -> int:
    """Tick (não alinhado) do preço humano token1/token0."""
    if price01 <= 0:
        raise ValueError("price01 precisa ser > 0")
    raw = price01_to_raw(price01, dec0, dec1)
    tick = math.log(raw) / math.log(TICK_BASE)
    return int(math.floor(tick))


def tick_to_price01(tick: int, dec0: int, dec1: int) -> float:
    """Inverso de price01_to_tick."""
    return raw_to_price01(TICK_BASE ** tick, dec0, dec1)


def align_tick(tick: int, spacing: int, mode: str = "nearest") -> int:
    """Alinha ao tickSpacing da pool. mode: down | up | nearest."""
    if spacing <= 0:
        raise ValueError("tickSpacing precisa ser > 0")
    if mode == "down":
        aligned = math.floor(tick / spacing) * spacing
    elif mode == "up":
        aligned = math.ceil(tick / spacing) * spacing
    else:
        aligned = round(tick / spacing) * spacing
    return int(max(MIN_TICK, min(MAX_TICK, aligned)))


@dataclass
class TickRange:
    tick_lower: int
    tick_upper: int
    price_lower01: float
    price_upper01: float
    spacing: int

    def to_dict(self) -> dict:
        return {
            "tick_lower": self.tick_lower,
            "tick_upper": self.tick_upper,
            "price_lower01": self.price_lower01,
            "price_upper01": self.price_upper01,
            "tick_spacing": self.spacing,
        }


def usd_range_to_price01(
    usd_price: float,
    down: float,
    up: float,
    volatile_is_token0: bool,
) -> tuple[float, float, float]:
    """Range em torno do preço USD do volátil → range em `price01`.

    Devolve (price01_atual, price01_lower, price01_upper).

    - Volátil é token0 (ex.: WETH/USDC na Base): price01 = USD por volátil,
      então o range acompanha o preço na mesma direção.
    - Volátil é token1 (ex.: USDC/cbBTC): price01 = volátil por USD = 1/USD,
      então o range **inverte e troca de lado** — o topo do preço em USD é o
      piso em price01.
    """
    if usd_price <= 0:
        raise ValueError("preço precisa ser > 0")
    if not (0 < down < 1) or up <= 0:
        raise ValueError(f"bounds inválidos: down={down}, up={up}")

    usd_lower = usd_price * (1.0 - down)
    usd_upper = usd_price * (1.0 + up)

    if volatile_is_token0:
        return usd_price, usd_lower, usd_upper
    return 1.0 / usd_price, 1.0 / usd_upper, 1.0 / usd_lower


def build_tick_range(
    usd_price: float,
    down: float,
    up: float,
    volatile_is_token0: bool,
    dec0: int,
    dec1: int,
    spacing: int,
) -> TickRange:
    """Range alinhado ao tickSpacing, sempre com lower < upper.

    Alinha para FORA (lower para baixo, upper para cima): o range entregue
    nunca é mais estreito que o pedido, então a posição não sai de range
    antes do que o usuário viu na tela.
    """
    _, p_lower, p_upper = usd_range_to_price01(usd_price, down, up, volatile_is_token0)
    t_lower = align_tick(price01_to_tick(p_lower, dec0, dec1), spacing, "down")
    t_upper = align_tick(price01_to_tick(p_upper, dec0, dec1), spacing, "up")
    if t_upper <= t_lower:
        t_upper = t_lower + spacing
    return TickRange(
        tick_lower=t_lower,
        tick_upper=t_upper,
        price_lower01=tick_to_price01(t_lower, dec0, dec1),
        price_upper01=tick_to_price01(t_upper, dec0, dec1),
        spacing=spacing,
    )


def amounts_for_value(
    value_token1: float,
    price01: float,
    price_lower01: float,
    price_upper01: float,
) -> tuple[float, float]:
    """(amount0, amount1) humanos de uma posição que vale `value_token1`.

    Reusa a matemática de `core.uniswap_math` já validada contra
    LiquidityAmounts.sol (0.000% de erro na validação de 2026-07-04).
    """
    from core.uniswap_math import lp_amounts, lp_value

    unit = lp_value(price01, price_lower01, price_upper01, 1.0)
    if unit <= 0:
        raise ValueError("range inválido para o preço atual")
    liquidity = value_token1 / unit
    return lp_amounts(price01, price_lower01, price_upper01, liquidity)


def to_raw_amount(human: float, decimals: int) -> int:
    """Humano → inteiro on-chain, truncando (nunca arredonda para cima:
    pedir mais do que o usuário tem faz a transação reverter)."""
    return int(human * (10 ** decimals))
