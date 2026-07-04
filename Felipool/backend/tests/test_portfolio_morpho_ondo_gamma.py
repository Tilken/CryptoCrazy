"""Tests para Morpho/Ondo/Gamma position detectors."""
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.portfolio_tracker.base import PositionStatus, ProtocolKind
from core.portfolio_tracker.morpho_position import detect_morpho_vault_position
from core.portfolio_tracker.ondo_position import detect_ondo_usdy_position, USDY_APR_SNAPSHOT
from core.portfolio_tracker.gamma_position import detect_gamma_position, GAMMA_APY_FALLBACK
from core.portfolio_tracker.positions_config import PositionConfig


def _hex_uint(v: int) -> str:
    return "0x" + hex(v)[2:].rjust(64, "0")


def _hex_uint_pair(a: int, b: int) -> str:
    return "0x" + hex(a)[2:].rjust(64, "0") + hex(b)[2:].rjust(64, "0")


# ──────────────────────────────────────────────────────────────────────
# MORPHO
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_morpho_detects_position_with_pnl():
    cfg = PositionConfig(
        position_id="morpho_vault:8453:test",
        protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0xabc", asset_symbol="USDC",
        principal_usd=100.0, label="Test Morpho",
    )
    shares = 100_000_000  # arbitrary
    assets_raw = 104_500_000  # 104.5 USDC × 10^6
    decimals = 18

    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):  # balanceOf
            return _hex_uint(shares)
        if data == "0x313ce567":  # decimals
            return _hex_uint(decimals)
        if data.startswith("0x07a2d13a"):  # convertToAssets
            return _hex_uint(assets_raw)
        return _hex_uint(0)

    async def mock_apy(chain_ids, trusted_only, top_n):
        class _V:
            address = "0xabc"
            net_apy = 0.058
        return {"markets": [], "vaults": [_V()]}

    with patch("core.portfolio_tracker.morpho_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_morpho_vault_position(cfg, wallet="0xWalletXXX", api_fn=mock_apy)

    assert pos.protocol == "morpho_vault"
    assert pos.current_value_usd == pytest.approx(104.5)
    assert pos.unrealized_pnl_usd == pytest.approx(4.5)
    assert pos.unrealized_pnl_pct == pytest.approx(4.5)
    assert pos.apy_current == 0.058
    assert pos.status == PositionStatus.HEALTHY.value


@pytest.mark.asyncio
async def test_morpho_zero_shares_returns_unknown():
    cfg = PositionConfig(
        position_id="morpho_vault:8453:test",
        protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0xabc", asset_symbol="USDC",
        principal_usd=100.0, label="Test",
    )
    async def mock_eth_call(chain_id, to, data, **kw):
        return _hex_uint(0)

    async def mock_apy(*args, **kw):
        return {"markets": [], "vaults": []}

    with patch("core.portfolio_tracker.morpho_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_morpho_vault_position(cfg, wallet="0xW", api_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value
    assert pos.current_value_usd == 0.0


@pytest.mark.asyncio
async def test_morpho_rpc_failure_returns_unknown():
    cfg = PositionConfig(
        position_id="morpho_vault:8453:test",
        protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0xabc", asset_symbol="USDC",
        principal_usd=100.0, label="Test",
    )
    async def mock_eth_call(*args, **kwargs):
        raise RuntimeError("rpc down")
    async def mock_apy(*args, **kw):
        return {"markets": [], "vaults": []}

    with patch("core.portfolio_tracker.morpho_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_morpho_vault_position(cfg, wallet="0xW", api_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value
    assert "rpc_err" in pos.raw_data["reason"]


# ──────────────────────────────────────────────────────────────────────
# ONDO USDY
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ondo_detects_appreciation():
    cfg = PositionConfig(
        position_id="ondo_usdy:8453:base",
        protocol_kind="ondo_usdy", chain_id=8453,
        contract_address="0xUsdy", asset_symbol="USDY",
        principal_usd=50.0, label="USDY Base",
    )
    # 47 USDY × $1.10 = $51.7
    bal_raw = int(47.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)
    async def mock_price():
        return 1.10
    async def mock_apy():
        return None  # yields indisponível → fallback marcado

    with patch("core.portfolio_tracker.ondo_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_ondo_usdy_position(cfg, wallet="0xW", price_fn=mock_price,
                                              apy_fn=mock_apy)
    assert pos.protocol == "ondo_usdy"
    assert pos.current_value_usd == pytest.approx(51.7, abs=0.01)
    assert pos.apy_current == USDY_APR_SNAPSHOT
    assert pos.raw_data["apy_source"] == "fallback"


@pytest.mark.asyncio
async def test_ondo_zero_balance_unknown():
    cfg = PositionConfig(
        position_id="ondo_usdy:8453:base",
        protocol_kind="ondo_usdy", chain_id=8453,
        contract_address="0xUsdy", asset_symbol="USDY",
        principal_usd=50.0, label="USDY Base",
    )
    async def mock_eth_call(*args, **kw):
        return _hex_uint(0)
    async def mock_price():
        return 1.10

    with patch("core.portfolio_tracker.ondo_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_ondo_usdy_position(cfg, wallet="0xW", price_fn=mock_price)
    assert pos.status == PositionStatus.UNKNOWN.value


# ──────────────────────────────────────────────────────────────────────
# GAMMA HYPERVISOR
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_gamma_computes_lp_value():
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma cbBTC/USDC",
    )
    shares = 1_000
    total_supply = 10_000
    # vault holds 0.001 cbBTC (decimals=8) + 50 USDC (decimals=6) total
    amt0_raw = int(0.001 * 1e8)
    amt1_raw = int(50.0 * 1e6)

    def _hex_int(v: int) -> str:
        return "0x" + hex(v & (2 ** 256 - 1))[2:].rjust(64, "0")

    # range base: tick 60000..70000, tick atual 64780 (dentro do range)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):  # balanceOf
            return _hex_uint(shares)
        if data == "0x18160ddd":  # totalSupply
            return _hex_uint(total_supply)
        if data == "0xc4a7761e":  # getTotalAmounts (selector CORRETO)
            return _hex_uint_pair(amt0_raw, amt1_raw)
        if data == "0xfa082743":  # baseLower
            return _hex_int(60000)
        if data == "0x888a9134":  # baseUpper
            return _hex_int(70000)
        if data == "0x065e5360":  # currentTick
            return _hex_int(64780)
        return _hex_uint(0)

    async def mock_price(chain_id, addr):
        # cbBTC = $100k, USDC = $1
        return 100_000.0 if "btc" in (addr or "").lower() else 1.0

    async def mock_apy(addr):
        return 0.124

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(
            cfg, wallet="0xW",
            price_fn=mock_price, apy_fn=mock_apy,
            token0_addr="0xcbtc", token1_addr="0xusdc",
            token0_decimals=8, token1_decimals=6,
        )
    # user holds 10% of vault → 0.0001 cbBTC ($10) + 5 USDC ($5) = $15
    assert pos.current_value_usd == pytest.approx(15.0, abs=0.01)
    assert pos.apy_current == 0.124
    assert pos.raw_data["apy_source"] == "live"
    assert pos.raw_data["in_range"] is True
    assert pos.raw_data["base_lower_tick"] == 60000
    # principal $200, current $15 → pnl_pct ≈ -92 % → CRITICAL
    assert pos.status == PositionStatus.CRITICAL.value


@pytest.mark.asyncio
async def test_gamma_out_of_range_flagged():
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma cbBTC/USDC",
    )

    def _hex_int(v: int) -> str:
        return "0x" + hex(v & (2 ** 256 - 1))[2:].rjust(64, "0")

    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(1_000)
        if data == "0x18160ddd":
            return _hex_uint(10_000)
        if data == "0xc4a7761e":
            return _hex_uint_pair(int(0.02 * 1e8), int(500 * 1e6))
        if data == "0xfa082743":  # baseLower
            return _hex_int(60000)
        if data == "0x888a9134":  # baseUpper
            return _hex_int(65000)
        if data == "0x065e5360":  # currentTick FORA do range
            return _hex_int(72000)
        return _hex_uint(0)

    async def mock_price(chain_id, addr):
        return 100_000.0 if "btc" in (addr or "").lower() else 1.0

    async def mock_apy(addr):
        return 0.10

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(
            cfg, wallet="0xW", price_fn=mock_price, apy_fn=mock_apy,
            token0_addr="0xcbtc", token1_addr="0xusdc",
            token0_decimals=8, token1_decimals=6,
        )
    assert pos.raw_data["in_range"] is False
    # fora do range → no mínimo WARNING (pode ser CRITICAL se pnl for pior)
    assert pos.status in (PositionStatus.WARNING.value, PositionStatus.CRITICAL.value)


@pytest.mark.asyncio
async def test_gamma_reversed_token_order_volatile_is_token1():
    """Caso REAL da Base: USDC=token0, cbBTC=token1 (ordenação por address).
    O lado volátil e os preços de range exibidos devem seguir o cbBTC."""
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="USDC-cbBTC",
        principal_usd=200.0, label="LP USDC/cbBTC",
    )

    def _hex_int(v: int) -> str:
        return "0x" + hex(v & (2 ** 256 - 1))[2:].rjust(64, "0")

    # price humano do tick = token1 por token0 = cbBTC por USDC = 1/100000
    # → tick = log(1e-5 * 10^(dec1-dec0))/log(1.0001)... aqui só validamos a
    # ORIENTAÇÃO: lower_tick < upper_tick sempre; preços exibidos invertidos.
    # tick p/ raw price r: r = 1.0001^t; humano = r*10^(dec0-dec1), dec0=6 dec1=8
    # humano alvo 1/100000 = 1e-5 → r = 1e-5*10^2 = 1e-3 → t = ln(1e-3)/ln(1.0001) ≈ -69081
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(1_000)
        if data == "0x18160ddd":
            return _hex_uint(10_000)
        if data == "0xc4a7761e":  # (amt0=USDC 6 dec, amt1=cbBTC 8 dec)
            return _hex_uint_pair(int(500 * 1e6), int(0.02 * 1e8))
        if data == "0xfa082743":  # baseLower (raw price menor = cbBTC mais caro)
            return _hex_int(-71000)
        if data == "0x888a9134":  # baseUpper
            return _hex_int(-67000)
        if data == "0x065e5360":  # currentTick dentro
            return _hex_int(-69081)
        return _hex_uint(0)

    async def mock_price(chain_id, addr):
        return 1.0 if "usdc" in (addr or "").lower() else 100_000.0

    async def mock_apy(addr):
        return 0.10

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(
            cfg, wallet="0xW", price_fn=mock_price, apy_fn=mock_apy,
            token0_addr="0xusdc", token1_addr="0xcbtc",
            token0_decimals=6, token1_decimals=8,
        )
    rd = pos.raw_data
    assert rd["volatile_token"] == "token1"
    assert rd["volatile_qty"] == pytest.approx(0.002)      # 10% de 0.02 cbBTC
    assert rd["volatile_price_usd"] == 100_000.0
    assert rd["stable_qty"] == pytest.approx(50.0)         # 10% de 500 USDC
    # preços de range exibidos em USD-por-cbBTC (invertidos e reordenados)
    assert rd["base_lower_price"] < rd["current_price"] < rd["base_upper_price"]
    assert rd["current_price"] == pytest.approx(100_000.0, rel=0.01)
    assert rd["in_range"] is True


@pytest.mark.asyncio
async def test_gamma_placeholder_address_untracked():
    from core.portfolio_tracker.base import ZERO_ADDRESS
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address=ZERO_ADDRESS, asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma",
    )
    pos = await detect_gamma_position(cfg, wallet="0xW")
    assert pos.status == PositionStatus.UNKNOWN.value
    assert pos.unrealized_pnl_pct == 0.0  # placeholder ≠ -100%
    assert "placeholder" in pos.raw_data["reason"]


@pytest.mark.asyncio
async def test_gamma_price_failure_untracked_not_zero_valued():
    """DeFiLlama fora → untracked, NUNCA valorar cbBTC a $0."""
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma",
    )
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(1_000)
        if data == "0x18160ddd":
            return _hex_uint(10_000)
        if data == "0xc4a7761e":
            return _hex_uint_pair(int(0.001 * 1e8), int(50 * 1e6))
        return _hex_uint(0)

    async def mock_price(chain_id, addr):
        return None  # DeFiLlama caiu

    async def mock_apy(addr):
        return None

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(
            cfg, wallet="0xW", price_fn=mock_price, apy_fn=mock_apy,
            token0_addr="0xcbtc", token1_addr="0xusdc",
            token0_decimals=8, token1_decimals=6,
        )
    assert pos.status == PositionStatus.UNKNOWN.value
    assert pos.unrealized_pnl_pct == 0.0
    assert "price unavailable" in pos.raw_data["reason"]


@pytest.mark.asyncio
async def test_gamma_zero_shares_unknown():
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma",
    )
    async def mock_eth_call(*args, **kw):
        return _hex_uint(0)
    async def mock_price(*args, **kw): return 0
    async def mock_apy(*args, **kw): return 0

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(cfg, wallet="0xW",
                                          price_fn=mock_price, apy_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value


@pytest.mark.asyncio
async def test_gamma_handles_rpc_error():
    cfg = PositionConfig(
        position_id="gamma_hypervisor:8453:cbbtc_usdc",
        protocol_kind="gamma_hypervisor", chain_id=8453,
        contract_address="0xHyp", asset_symbol="cbBTC-USDC",
        principal_usd=200.0, label="Gamma",
    )
    async def mock_eth_call(*args, **kw):
        raise RuntimeError("rpc down")
    async def mock_price(*args, **kw): return 0
    async def mock_apy(*args, **kw): return 0

    with patch("core.portfolio_tracker.gamma_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_gamma_position(cfg, wallet="0xW",
                                          price_fn=mock_price, apy_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value
    assert "rpc_err" in pos.raw_data["reason"]


# ──────────────────────────────────────────────────────────────────────
# Positions config sanity
# ──────────────────────────────────────────────────────────────────────

def test_positions_config_total_principal_is_1000():
    from core.portfolio_tracker.positions_config import POSITIONS, TOTAL_PRINCIPAL_USD
    assert TOTAL_PRINCIPAL_USD == 1000.0
    assert len(POSITIONS) == 9


def test_positions_config_unique_ids():
    from core.portfolio_tracker.positions_config import POSITIONS
    ids = [p.position_id for p in POSITIONS]
    assert len(ids) == len(set(ids))
