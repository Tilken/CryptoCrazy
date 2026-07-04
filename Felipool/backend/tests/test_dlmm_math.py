"""Tests da matemática Meteora DLMM (bins discretos) + integração na engine."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.simulator.dlmm_math import DlmmPosition, bin_price, bin_id_from_price
from core.simulator.engine import open_position, run_lp_hedge, CostParams
from core.uniswap_math import lp_value


# ───── fórmula de bin validada contra pool REAL (SOL-USDC 5rCf1DM8...) ─────

def test_bin_price_roundtrip_real_pool_values():
    """Valores do pool real (2026-07-04): step=4bps, SOL dec 9, USDC dec 6,
    current_price 81.7983 → bin -6260 → round-trip 0.0000% (validado live)."""
    price = 81.79825783130468
    bid = bin_id_from_price(price, 4, dec_x=9, dec_y=6)
    assert bid == -6260
    back = bin_price(bid, 4, dec_x=9, dec_y=6)
    assert back == pytest.approx(price, rel=1e-4)  # < meio bin (0.02%)


def test_bin_price_monotonic_in_id():
    ps = [bin_price(i, 20) for i in range(-5, 6)]
    assert ps == sorted(ps)
    assert ps[6] / ps[5] == pytest.approx(1.002)  # razão = 1 + step


# ───── DlmmPosition ─────

def _pos(entry=100.0, w=0.10, step=20, value=1000.0):
    return DlmmPosition.open(entry, entry * (1 - w), entry * (1 + w), step, value)


def test_dlmm_anchored_at_entry():
    p = _pos()
    assert p.value(100.0) == pytest.approx(1000.0, rel=1e-12)


def test_dlmm_above_range_all_quote_constant():
    p = _pos()
    v1, v2 = p.value(115.0), p.value(200.0)
    assert v1 == pytest.approx(v2, rel=1e-12)   # tudo USDC, valor congela
    assert p.amt_base(115.0) == 0.0


def test_dlmm_below_range_all_base_linear():
    p = _pos()
    v80, v40 = p.value(80.0), p.value(40.0)
    assert v40 == pytest.approx(v80 / 2, rel=1e-9)  # 100% SOL → linear no preço
    assert p.amt_base(80.0) == pytest.approx(p.amt_base(40.0), rel=1e-12)


def test_dlmm_value_continuous_across_bins():
    """Sem saltos nas bordas dos bins (a falha clássica de bins discretos)."""
    p = _pos(step=50)  # bins largos pra estressar as bordas
    prev = None
    px = 90.0
    while px <= 110.0:
        v = p.value(px)
        if prev is not None:
            assert abs(v - prev) < 1000.0 * 0.004  # passo 0.1 → variação < 0.4%
        prev = v
        px += 0.1


def test_dlmm_il_never_positive():
    """LP (sem fees) nunca ganha vs hold — vale pra bins também."""
    p = _pos()
    a0 = p.amt_base(100.0)
    quote0 = p.value(100.0) - a0 * 100.0
    for px in (70.0, 85.0, 95.0, 105.0, 115.0, 150.0):
        hold = a0 * px + quote0
        assert p.value(px) <= hold + 1e-6, f"IL positivo em {px}"


def test_dlmm_close_to_univ3_same_range():
    """Distribuição uniforme DLMM ≈ curva V3 no mesmo range (formas próximas,
    não idênticas — parametrizações diferentes de densidade)."""
    entry, w, cap = 100.0, 0.10, 1000.0
    dlmm = _pos(entry, w, 4, cap)  # bins finos
    lower, upper = entry * (1 - w), entry * (1 + w)
    L = cap / lp_value(entry, lower, upper, 1.0)
    for px in (92.0, 96.0, 100.0, 104.0, 108.0):
        v3 = lp_value(px, lower, upper, L)
        assert dlmm.value(px) == pytest.approx(v3, rel=0.03), f"divergência em {px}"


def test_dlmm_rescale_keeps_bins():
    p = _pos()
    pmin, pmax = p.p_min, p.p_max
    p.rescale(100.0, 500.0)
    assert p.value(100.0) == pytest.approx(500.0, rel=1e-9)
    assert p.p_min == pmin and p.p_max == pmax


# ───── engine com model="dlmm" ─────

def _flat(days=120, price=80.0, fee=36.5, funding=0.0001):
    return [{"date": f"2026-{(i//30)+1:02d}-{(i%30)+1:02d}", "close": price,
             "fee_apr": fee, "funding": funding} for i in range(days)]


def test_engine_dlmm_flat_market():
    r = run_lp_hedge(1000, 0.10, _flat(), CostParams(), 1.0,
                     model="dlmm", model_params={"bin_step_bps": 4})
    assert r.net_return_pct > 5      # fees + funding, sem IL
    assert r.il_gamma_usd == pytest.approx(0.0, abs=0.5)
    assert r.n_rebalances == 0


def test_engine_dlmm_vs_univ3_similar_gamma_cost():
    """Ida-e-volta ±10%: custo de gamma dos dois modelos na mesma ordem."""
    ws = ([{"date": f"2026-01-{i+1:02d}", "close": 80 * (1 + 0.10 * i / 9),
            "fee_apr": 0.0, "funding": 0.0} for i in range(10)]
          + [{"date": f"2026-02-{i+1:02d}", "close": 80 * (1.10 - 0.10 * i / 9),
              "fee_apr": 0.0, "funding": 0.0} for i in range(10)])
    r_v3 = run_lp_hedge(1000, 0.10, ws, CostParams(), 1.0)
    r_dlmm = run_lp_hedge(1000, 0.10, ws, CostParams(), 1.0,
                          model="dlmm", model_params={"bin_step_bps": 4})
    assert r_v3.net_pnl_usd < 0 and r_dlmm.net_pnl_usd < 0
    assert r_dlmm.net_pnl_usd == pytest.approx(r_v3.net_pnl_usd, abs=abs(r_v3.net_pnl_usd) * 0.5)


def test_open_position_factory_rejects_unknown_model():
    with pytest.raises(ValueError):
        open_position("curve_v2", None, 100.0, 0.1, 1000.0)
