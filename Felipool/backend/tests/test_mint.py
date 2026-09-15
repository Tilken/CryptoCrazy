"""Tests do fluxo de montar posição.

Este código monta transação que move dinheiro real, então a prioridade é a
classe de erro que já mordeu o projeto: **ordenação de token0/token1** e
inversão de preço. Cada caso tem os dois lados testados.
"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.mint.config import (
    MAX_FEE_BPS, MINTABLE_POOLS, TOKENS, compute_fee, get_pool, get_token,
)
from core.mint.keccak import function_selector, keccak256
from core.mint.ticks import (
    align_tick, amounts_for_value, build_tick_range, price01_to_tick,
    tick_to_price01, to_raw_amount, usd_range_to_price01,
)
from core.uniswap_math import lp_value


# ───────── keccak / selectors ─────────

def test_keccak_known_vectors():
    assert keccak256(b"").hex() == (
        "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
    assert keccak256(b"abc").hex() == (
        "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")


def test_selectors_match_independently_verified_ones():
    """Confere contra selectors que já estavam no tracker (verificados na época)."""
    from core.portfolio_tracker.base import SELECTORS
    for sig in ("balanceOf(address)", "decimals()", "totalAssets()",
                "convertToAssets(uint256)"):
        assert function_selector(sig) == SELECTORS[sig], sig


def test_selectors_for_uniswap_calls():
    assert function_selector("transfer(address,uint256)") == "0xa9059cbb"
    assert function_selector("approve(address,uint256)") == "0x095ea7b3"
    # os da v3 precisam existir e ter 10 chars ("0x" + 8)
    for sig in ("getPool(address,address,uint24)", "slot0()", "tickSpacing()"):
        assert len(function_selector(sig)) == 10


# ───────── tick math ─────────

def test_tick_price_roundtrip():
    """tick → preço → tick volta ao mesmo lugar (dentro de 1 tick)."""
    for dec0, dec1 in ((18, 6), (6, 8), (18, 18)):
        for tick in (-200000, -65000, 0, 12345, 200000):
            p = tick_to_price01(tick, dec0, dec1)
            assert abs(price01_to_tick(p, dec0, dec1) - tick) <= 1


def test_known_weth_usdc_tick():
    """Tick real da pool WETH/USDC na Base (dec 18/6): −198500 ≈ 2397 USDC/WETH."""
    price = tick_to_price01(-198500, 18, 6)
    assert price == pytest.approx(2397, rel=0.01)


def test_align_tick_modes():
    assert align_tick(1234, 10, "down") == 1230
    assert align_tick(1234, 10, "up") == 1240
    assert align_tick(1234, 10, "nearest") == 1230
    assert align_tick(-1234, 10, "down") == -1240
    assert align_tick(-1234, 10, "up") == -1230
    assert align_tick(1230, 10, "down") == 1230


def test_align_tick_rejects_bad_spacing():
    with pytest.raises(ValueError):
        align_tick(100, 0)


# ───────── a inversão que já custou caro ─────────

def test_usd_range_when_volatile_is_token0():
    """WETH/USDC: price01 = USD por WETH, range acompanha na mesma direção."""
    now, lo, hi = usd_range_to_price01(2000.0, 0.10, 0.10, volatile_is_token0=True)
    assert now == pytest.approx(2000.0)
    assert lo == pytest.approx(1800.0)
    assert hi == pytest.approx(2200.0)


def test_usd_range_when_volatile_is_token1_inverts_and_swaps():
    """USDC/cbBTC: price01 = cbBTC por USDC = 1/USD. O TOPO em USD vira o
    PISO em price01 — inverte e troca de lado."""
    now, lo, hi = usd_range_to_price01(50_000.0, 0.10, 0.10, volatile_is_token0=False)
    assert now == pytest.approx(1 / 50_000.0)
    assert lo == pytest.approx(1 / 55_000.0)      # topo em USD → piso em price01
    assert hi == pytest.approx(1 / 45_000.0)
    assert lo < now < hi                           # ordem preservada


def test_usd_range_rejects_bad_inputs():
    with pytest.raises(ValueError):
        usd_range_to_price01(0.0, 0.1, 0.1, True)
    with pytest.raises(ValueError):
        usd_range_to_price01(100.0, 0.0, 0.1, True)
    with pytest.raises(ValueError):
        usd_range_to_price01(100.0, 0.1, 0.0, True)


def test_build_tick_range_always_ordered_and_aligned():
    for volatile_is_token0 in (True, False):
        for dec0, dec1 in ((18, 6), (6, 8)):
            r = build_tick_range(2500.0, 0.15, 0.25, volatile_is_token0,
                                 dec0, dec1, spacing=10)
            assert r.tick_lower < r.tick_upper
            assert r.tick_lower % 10 == 0 and r.tick_upper % 10 == 0
            assert r.price_lower01 < r.price_upper01


def test_range_alignment_never_narrows_the_request():
    """Alinhar para fora: a faixa entregue contém a pedida, nunca o contrário."""
    usd, down, up = 2397.0, 0.10, 0.10
    r = build_tick_range(usd, down, up, True, 18, 6, spacing=60)
    assert r.price_lower01 <= usd * (1 - down) + 1e-9
    assert r.price_upper01 >= usd * (1 + up) - 1e-9


def test_degenerate_range_gets_at_least_one_spacing():
    r = build_tick_range(2000.0, 1e-9, 1e-9, True, 18, 6, spacing=200)
    assert r.tick_upper - r.tick_lower >= 200


# ───────── amounts ─────────

def test_amounts_reproduce_target_value():
    """A posição montada vale exatamente o capital pedido (em token1)."""
    price, lo, hi = 2400.0, 2160.0, 2640.0
    a0, a1 = amounts_for_value(1000.0, price, lo, hi)
    assert a0 * price + a1 == pytest.approx(1000.0, rel=1e-9)


def test_amounts_all_in_token0_when_price_below_range():
    a0, a1 = amounts_for_value(1000.0, 1000.0, 2000.0, 3000.0)
    assert a1 == pytest.approx(0.0, abs=1e-12)
    assert a0 > 0


def test_amounts_all_in_token1_when_price_above_range():
    a0, a1 = amounts_for_value(1000.0, 4000.0, 2000.0, 3000.0)
    assert a0 == pytest.approx(0.0, abs=1e-12)
    assert a1 == pytest.approx(1000.0, rel=1e-9)


def test_amounts_consistent_with_validated_lp_value():
    price, lo, hi = 2400.0, 2160.0, 2640.0
    a0, a1 = amounts_for_value(500.0, price, lo, hi)
    unit = lp_value(price, lo, hi, 1.0)
    liquidity = 500.0 / unit
    assert lp_value(price, lo, hi, liquidity) == pytest.approx(a0 * price + a1, rel=1e-9)


def test_to_raw_amount_truncates_never_rounds_up():
    """Arredondar para cima faria a transação pedir mais do que o usuário tem."""
    assert to_raw_amount(1.999999999999, 6) == 1_999_999
    assert to_raw_amount(0.1, 18) == 100_000_000_000_000_000
    assert to_raw_amount(0.0, 18) == 0


# ───────── fee ─────────

def _fee(**kw):
    base = dict(amount0_human=1.0, amount1_human=2000.0, dec0=18, dec1=6,
                notional_usd=4000.0, chain_id=8453)
    base.update(kw)
    return compute_fee(**base)


def test_fee_is_pro_rata_on_both_legs(monkeypatch):
    monkeypatch.setenv("FEE_RECIPIENT_8453", "0x" + "ab" * 20)
    f = _fee(bps=15)
    assert not f.waived
    assert f.amount0_human == pytest.approx(1.0 * 0.0015)
    assert f.amount1_human == pytest.approx(2000.0 * 0.0015)
    assert f.usd_estimate == pytest.approx(4000.0 * 0.0015)
    assert f.amount0_raw == to_raw_amount(f.amount0_human, 18)


def test_fee_waived_without_recipient(monkeypatch):
    monkeypatch.delenv("FEE_RECIPIENT_8453", raising=False)
    f = _fee(bps=15)
    assert f.waived and f.amount0_raw == 0 and f.amount1_raw == 0
    assert "não configurado" in f.waived_reason


def test_fee_waived_below_economic_floor(monkeypatch):
    monkeypatch.setenv("FEE_RECIPIENT_8453", "0x" + "ab" * 20)
    f = _fee(bps=15, notional_usd=10.0)     # 0,15% de 10 = 1,5 centavo
    assert f.waived and f.amount0_raw == 0
    assert "piso" in f.waived_reason


def test_fee_respects_hard_cap(monkeypatch):
    monkeypatch.setenv("FEE_RECIPIENT_8453", "0x" + "ab" * 20)
    with pytest.raises(ValueError):
        _fee(bps=MAX_FEE_BPS + 1)
    with pytest.raises(ValueError):
        _fee(bps=-1)


def test_fee_rejects_malformed_recipient(monkeypatch):
    monkeypatch.setenv("FEE_RECIPIENT_8453", "nao-e-endereco")
    assert _fee(bps=15).waived


# ───────── config ─────────

def test_every_mintable_pool_has_known_tokens():
    for key, pool in MINTABLE_POOLS.items():
        assert pool.chain_id in TOKENS, key
        get_token(pool.chain_id, pool.token_a)
        get_token(pool.chain_id, pool.token_b)
        assert pool.fee_tier in (100, 500, 3000, 10000), key


def test_token_ordering_matches_uniswap_rule():
    """token0 é o de MENOR endereço. Confere os dois casos que temos:
    WETH < USDC (volátil é token0) e USDC < cbBTC (volátil é token1)."""
    weth = get_token(8453, "WETH").address.lower()
    usdc = get_token(8453, "USDC").address.lower()
    cbbtc = get_token(8453, "cbBTC").address.lower()
    assert weth < usdc, "WETH deveria ser token0 no par com USDC"
    assert usdc < cbbtc, "USDC deveria ser token0 no par com cbBTC"


def test_unknown_pool_and_token_raise():
    with pytest.raises(ValueError):
        get_pool("nao_existe")
    with pytest.raises(ValueError):
        get_token(8453, "DOGE")
