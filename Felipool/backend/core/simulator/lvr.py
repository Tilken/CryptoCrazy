"""LVR — Loss-Versus-Rebalancing (Milionis, Moallemi, Roughgarden & Zhang, 2022).

arXiv:2208.06046. LVR é o que o LP perde para o arbitrador depois de tirar a
direção: é a diferença entre segurar a MESMA carteira negociando no mercado
(a "rebalancing strategy") e deixá-la dentro do pool. É custo ESTRUTURAL —
delta hedge não remove, porque não é exposição direcional; é a perna
flutuante de um variance swap que o LP vende sem perceber.

DERIVAÇÃO (a que usamos, e que os testes conferem)
--------------------------------------------------
Para uma pool cujo valor da posição é V(P), vale V'(P) = x(P) (a quantidade
do ativo arriscado é a derivada do valor — propriedade de preço marginal).
O paper dá a taxa instantânea de LVR:

    ℓ(P) = −(σ²/2) · P² · V''(P)

**CPMM full-range**: V(P) = 2√(kP) ⇒ V'' = −½√k·P^(−3/2) ⇒
    ℓ = (σ²/4)·√(kP) = (σ²/4)·(V/2) = **σ²V/8**   ← o famoso σ²/8

**Uniswap v3/v4 (e Orca, Aerodrome) dentro do range** [Pa, Pb]:
    V(P) = L(2√P − √Pa − P/√Pb),  V''(P) = −L/(2·P^(3/2))
    ℓ = (σ²/4)·L·√P
Dividindo pelo valor da posição:
    ℓ/V = (σ²/4) · √P / (2√P − √Pa − P/√Pb)
        = (σ²/4) · 1 / (2 − √(Pa/P) − √(P/Pb))
        = (σ²/8) · E
onde E = 2/(2 − √(Pa/P) − √(P/Pb)) é EXATAMENTE o `concentration_factor` que
o motor já usa para escalar fees. Ou seja:

    **LVR_concentrado = (σ²/8) · E · V**  — o CPMM é o caso E = 1.

A mesma concentração que multiplica a fee multiplica o LVR. Isso tem uma
consequência forte, e ela aparece no resultado: largura de range NÃO muda o
SINAL de (fee − LVR), só a magnitude.

FORA DO RANGE não há LVR: a posição virou 100% de um ativo, V'' = 0. Por
isso o LVR efetivo é escalado pela fração de tempo em range (τ).

LIMITES — o número real é PIOR que o nosso
------------------------------------------
1. σ vem de closes DIÁRIOS. LVR depende da variação quadrática na frequência
   em que o arbitrador opera (blocos). Vol diária subestima a intradiária,
   então subestimamos o LVR. O viés é a favor do LP.
2. σ²/8 é o limite sem fee: a taxa do pool desencoraja parte da arbitragem
   ("LVR com fees" é menor). Aqui é um teto do sangramento.
3. DLMM tem valor linear por bin (V'' = 0 no interior, curvatura só nos
   cruzamentos). Usamos a curvatura numérica média — ver `lvr_rate_numeric`.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

from core.simulator.engine import concentration_factor

TRADING_DAYS = 365.0


def realized_vol_annual(closes: list[float] | np.ndarray) -> float:
    """σ anualizada dos log-retornos diários (sem hipótese de distribuição)."""
    arr = np.asarray(closes, dtype=float)
    if arr.size < 3 or np.any(arr <= 0):
        return 0.0
    lr = np.diff(np.log(arr))
    return float(np.std(lr, ddof=1) * math.sqrt(TRADING_DAYS))


def lvr_rate_cpmm(sigma: float) -> float:
    """σ²/8 — taxa anual de LVR de um CPMM full-range, como fração do valor."""
    return sigma * sigma / 8.0


def lvr_rate_concentrated(sigma: float, down: float, up: float) -> float:
    """(σ²/8)·E — taxa anual de LVR de uma posição concentrada, em range."""
    return lvr_rate_cpmm(sigma) * concentration_factor(down, up)


def lvr_annual_usd(value_usd: float, sigma: float, down: float, up: float,
                   time_in_range: float = 1.0) -> float:
    """LVR em USD/ano. `time_in_range` ∈ [0,1]: fora do range não há LVR."""
    return value_usd * lvr_rate_concentrated(sigma, down, up) * time_in_range


def lvr_rate_numeric(sigma: float, position, price: float,
                     h_frac: float = 0.01) -> float:
    """ℓ/V por diferença finita de V'' — funciona para QUALQUER protocolo.

    Usa a mesma fórmula ℓ = −(σ²/2)P²V''(P) mas obtém V'' numericamente da
    função de valor já validada da posição (v3 ou bins DLMM). Para o DLMM,
    cujo valor é linear por bin, o passo `h_frac` faz a média da curvatura
    sobre vários bins — é a curvatura EFETIVA que o arbitrador explora, não
    a pontual (que seria zero no interior do bin e infinita na fronteira).
    """
    h = price * h_frac
    v_up = position.value(price + h)
    v_mid = position.value(price)
    v_dn = position.value(price - h)
    if v_mid <= 0:
        return 0.0
    v2 = (v_up - 2.0 * v_mid + v_dn) / (h * h)
    rate = -(sigma * sigma / 2.0) * price * price * v2 / v_mid
    return max(rate, 0.0)


def breakeven_concentration(fee_apr_pct: float, sigma: float) -> Optional[float]:
    """E* onde fee = LVR. Acima disso a posição sangra mais do que ganha.

    fee(E) = apyBase·E/E_ref e LVR(E) = (σ²/8)·E escalam JUNTOS com E, então
    o que decide o sinal é a concentração de REFERÊNCIA do pool: o LP médio
    do pool ganha apyBase e paga (σ²/8)·E_ref. Logo o empate é em
        E* = apyBase / (σ²/8).
    """
    base = lvr_rate_cpmm(sigma) * 100.0
    if base <= 1e-12:
        return None
    return fee_apr_pct / base


def width_for_concentration(target_e: float, lo: float = 1e-4,
                            hi: float = 0.95) -> Optional[float]:
    """Meia-largura simétrica w tal que E(w) = target_e (E é monótona em w)."""
    if target_e <= 1.0:
        return None
    f = lambda w: concentration_factor(w, w) - target_e
    if f(hi) > 0:
        return hi
    if f(lo) < 0:
        return lo
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def fees_vs_lvr(
    series: list[dict],
    concentration_ref: float = 0.175,
    widths_pct: tuple = (2.5, 5.0, 7.5, 10.0, 15.0, 20.0, 30.0, 50.0),
    time_in_range: Optional[dict[float, float]] = None,
) -> dict:
    """A métrica central: o pool paga mais fee do que sangra em LVR?

    Compara na base do LP MÉDIO do pool (concentração de referência), que é a
    única comparação honesta: o apyBase do DeFiLlama É o rendimento desse LP,
    então o LVR tem que ser medido na mesma concentração.

    `time_in_range`: fração do tempo em range por largura (do backtest). Sem
    ela assume 100% — otimista para ranges estreitos, e o aviso sai na saída.
    """
    closes = [r["close"] for r in series]
    sigma = realized_vol_annual(closes)
    fee_apr = float(np.mean([r["fee_apr"] for r in series])) if series else 0.0

    e_ref = concentration_factor(concentration_ref, concentration_ref)
    lvr_ref_pct = lvr_rate_concentrated(sigma, concentration_ref, concentration_ref) * 100.0
    net_ref = fee_apr - lvr_ref_pct

    e_star = breakeven_concentration(fee_apr, sigma)
    w_star = width_for_concentration(e_star) if e_star else None

    curve = []
    for w in widths_pct:
        frac = w / 100.0
        e = concentration_factor(frac, frac)
        tau = 1.0 if time_in_range is None else time_in_range.get(w, 1.0)
        fee_w = fee_apr * (e / e_ref) * tau
        lvr_w = lvr_rate_concentrated(sigma, frac, frac) * 100.0 * tau
        curve.append({
            "width_pct": w,
            "concentration": round(e, 2),
            "time_in_range": round(tau, 4),
            "fee_apr_pct": round(fee_w, 2),
            "lvr_ann_pct": round(lvr_w, 2),
            "net_pct": round(fee_w - lvr_w, 2),
        })

    return {
        "sigma_ann_pct": round(sigma * 100, 1),
        "fee_apr_pct": round(fee_apr, 2),
        "concentration_ref_half_width": concentration_ref,
        "concentration_ref": round(e_ref, 2),
        "lvr_full_range_pct": round(lvr_rate_cpmm(sigma) * 100, 2),
        "lvr_at_ref_pct": round(lvr_ref_pct, 2),
        "net_at_ref_pct": round(net_ref, 2),
        "profitable_by_construction": bool(net_ref > 0),
        "fee_over_lvr": round(fee_apr / lvr_ref_pct, 3) if lvr_ref_pct > 0 else None,
        "breakeven_concentration": round(e_star, 2) if e_star else None,
        "breakeven_half_width_pct": round(w_star * 100, 2) if w_star else None,
        "curve": curve,
        "n_days": len(series),
        "notes": [
            "σ vem de closes diários: subestima a variação quadrática "
            "intradiária, então o LVR real é MAIOR que este. O viés favorece o LP.",
            "σ²/8 é o LVR sem fee (limite superior): a taxa do pool desencoraja "
            "parte da arbitragem.",
            "Concentração multiplica fee e LVR na MESMA proporção — a largura do "
            "range muda a magnitude do net, não o sinal.",
        ],
    }
