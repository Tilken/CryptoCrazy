"""Matemática Meteora DLMM — bins discretos (não é a curva contínua da UniV3).

Modelo (validado contra pool real SOL-USDC 2026-07-04):
- preço do bin i: ui_price = (1 + bin_step/10000)^i × 10^(dec_x − dec_y)
  (round-trip com o current_price da API do pool 5rCf1DM8... deu 0.0000%
  de erro; preço vs Bybit SOL: 0.06%)
- bins ABAIXO do preço atual já foram cruzados p/ cima → só quote (Y);
  bins ACIMA seguram base (X); o bin ativo é uma mistura.
- distribuição "Spot" (uniforme): capital igual por bin. Um bin cruzado
  p/ cima vale exatamente c (vendeu X a p_i, recebeu c de Y).

Posição com bins p_i = p_min·r^i (r = 1+step), capital c por bin:
  V(P) = c·[ n_below + f + (1−f)·P/p_a + Σ_{i>a} P/p_i ]
  com f = fração convertida no bin ativo (linear no preço dentro do bin).
As somas são geométricas → forma fechada, O(1) por avaliação.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def bin_price(bin_id: int, bin_step_bps: int, dec_x: int = 0, dec_y: int = 0) -> float:
    """Preço UI do bin (quote por base)."""
    return (1 + bin_step_bps / 10_000) ** bin_id * 10 ** (dec_x - dec_y)


def bin_id_from_price(price: float, bin_step_bps: int, dec_x: int = 0, dec_y: int = 0) -> int:
    raw = price / 10 ** (dec_x - dec_y)
    return round(math.log(raw) / math.log(1 + bin_step_bps / 10_000))


def _geo_sum_inv(p_start: float, r: float, n: int) -> float:
    """Σ_{k=0..n-1} 1/(p_start·r^k) — soma geométrica fechada."""
    if n <= 0:
        return 0.0
    q = 1.0 / r
    if abs(1 - q) < 1e-15:
        return n / p_start
    return (1.0 / p_start) * (1 - q ** n) / (1 - q)


@dataclass
class DlmmPosition:
    """Posição DLMM com distribuição uniforme (Spot) em [min_price, max_price]."""
    p_min: float           # preço do primeiro bin
    r: float               # razão por bin (1 + step)
    n_bins: int
    c: float               # capital (em quote) por bin

    @classmethod
    def open(cls, entry_price: float, lower: float, upper: float,
             bin_step_bps: int, value_usd: float) -> "DlmmPosition":
        """Abre posição de value_usd no range [lower, upper] com preço atual."""
        if not (0 < lower < upper) or value_usd <= 0:
            raise ValueError("range/valor inválido")
        r = 1 + bin_step_bps / 10_000
        n = max(1, math.ceil(math.log(upper / lower) / math.log(r)))
        pos = cls(p_min=lower, r=r, n_bins=n, c=1.0)
        unit = pos.value(entry_price)
        if unit <= 0:
            raise ValueError("valor unitário nulo")
        pos.c = value_usd / unit
        return pos

    @property
    def p_max(self) -> float:
        return self.p_min * self.r ** self.n_bins

    def rescale(self, price: float, new_value: float) -> None:
        """Re-ancora o valor mantendo os bins (saque parcial p/ margem)."""
        old_c = self.c
        self.c = 1.0
        unit = self.value(price)
        self.c = new_value / unit if unit > 0 else old_c

    def in_range(self, price: float) -> bool:
        return self.p_min <= price <= self.p_max

    def _active(self, price: float) -> tuple[int, float]:
        """(índice do bin ativo, fração convertida f)."""
        a = int(math.floor(math.log(price / self.p_min) / math.log(self.r)))
        a = max(0, min(self.n_bins - 1, a))
        p_a = self.p_min * self.r ** a
        f = (price / p_a - 1) / (self.r - 1)
        return a, max(0.0, min(1.0, f))

    def value(self, price: float) -> float:
        """Valor da posição em quote (USD se Y = USDC)."""
        if price <= self.p_min:
            # tudo virou base (X): valor linear no preço
            return price * self.c * _geo_sum_inv(self.p_min, self.r, self.n_bins)
        if price >= self.p_max:
            return self.n_bins * self.c   # tudo em quote
        a, f = self._active(price)
        p_a = self.p_min * self.r ** a
        above = _geo_sum_inv(p_a * self.r, self.r, self.n_bins - 1 - a)
        return self.c * (a + f + (1 - f) * price / p_a + price * above)

    def amt_base(self, price: float) -> float:
        """Quantidade do token base (X) — o delta direcional da posição."""
        if price <= self.p_min:
            return self.c * _geo_sum_inv(self.p_min, self.r, self.n_bins)
        if price >= self.p_max:
            return 0.0
        a, f = self._active(price)
        p_a = self.p_min * self.r ** a
        above = _geo_sum_inv(p_a * self.r, self.r, self.n_bins - 1 - a)
        return self.c * ((1 - f) / p_a + above)
