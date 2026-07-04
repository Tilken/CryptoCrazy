"""Tests para Pendle/Hyperliquid/Revert detectors."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.portfolio_tracker.base import PositionStatus, ProtocolKind
from core.portfolio_tracker.pendle_position import (
    detect_pendle_pt_position, detect_pendle_yt_position, detect_pendle_spot_position,
)
from core.portfolio_tracker.hyperliquid_position import detect_hyperliquid_hlp_position, HLP_VAULT
from core.portfolio_tracker.revert_position import detect_revert_lend_position
from core.portfolio_tracker.positions_config import PositionConfig


def _hex_uint(v: int) -> str:
    return "0x" + hex(v)[2:].rjust(64, "0")


def _fake_market(pt_addr="0xPT", yt_addr="0xYT", market_addr="0xMKT", impliedApy=0.18, underlyingApy=0.10):
    return {
        "name": "sUSDe",
        "address": market_addr,
        "pt": f"42161-{pt_addr}",
        "yt": f"42161-{yt_addr}",
        "expiry": "2026-09-25T00:00:00Z",
        "details": {"impliedApy": impliedApy, "underlyingApy": underlyingApy, "pendleApy": 0.02},
    }


# ──────────────────────────────────────────────────────────────────────
# PENDLE PT
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pendle_pt_detects_and_prices():
    cfg = PositionConfig(
        position_id="pendle_pt:42161:test", protocol_kind="pendle_pt",
        chain_id=42161, contract_address="0x0", asset_symbol="sUSDe",
        principal_usd=150.0, label="PT-sUSDe", extra={"maturity_iso": "2026-09-25T00:00:00Z"},
    )
    async def mock_market(chain_id, sym, target):
        return _fake_market()
    async def mock_price(chain_id, mkt, want="pt"):
        return 0.95  # PT trading at $0.95
    bal_raw = int(160.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)

    with patch("core.portfolio_tracker.pendle_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_pendle_pt_position(cfg, "0xW", market_fn=mock_market, price_fn=mock_price)
    # 160 PTs × $0.95 = $152 ; principal $150 → +1.33 %
    assert pos.protocol == "pendle_pt"
    assert pos.current_value_usd == pytest.approx(152.0, abs=0.01)
    assert pos.unrealized_pnl_pct == pytest.approx(1.33, abs=0.01)
    assert pos.apy_current == pytest.approx(0.18)


@pytest.mark.asyncio
async def test_pendle_pt_no_market_returns_unknown():
    cfg = PositionConfig(
        position_id="pendle_pt:42161:test", protocol_kind="pendle_pt",
        chain_id=42161, contract_address="0x0", asset_symbol="sUSDe",
        principal_usd=150.0, label="PT-sUSDe",
    )
    async def mock_market(*a, **kw): return None
    pos = await detect_pendle_pt_position(cfg, "0xW", market_fn=mock_market, price_fn=lambda *a, **kw: 1.0)
    assert pos.status == PositionStatus.UNKNOWN.value
    assert "no matching" in pos.raw_data["reason"]


# ──────────────────────────────────────────────────────────────────────
# PENDLE YT
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pendle_yt_aggressive_apy_uses_underlying_plus_pendle():
    cfg = PositionConfig(
        position_id="pendle_yt:42161:test", protocol_kind="pendle_yt",
        chain_id=42161, contract_address="0x0", asset_symbol="sUSDe",
        principal_usd=100.0, label="YT-sUSDe", extra={"maturity_iso": "2026-12-25T00:00:00Z"},
    )
    async def mock_market(*a, **kw):
        return _fake_market(impliedApy=0.18, underlyingApy=0.12)
    async def mock_price(chain_id, mkt, want="pt"):
        return 0.08  # YT $0.08
    bal_raw = int(1000.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)

    with patch("core.portfolio_tracker.pendle_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_pendle_yt_position(cfg, "0xW", market_fn=mock_market, price_fn=mock_price)
    # 1000 YTs × $0.08 = $80 ; principal $100 → -20 % → CRITICAL
    assert pos.protocol == "pendle_yt"
    assert pos.current_value_usd == pytest.approx(80.0, abs=0.01)
    assert pos.status == PositionStatus.CRITICAL.value
    # YT APY = underlying + pendle = 0.12 + 0.02 = 0.14
    assert pos.apy_current == pytest.approx(0.14)


# ──────────────────────────────────────────────────────────────────────
# PENDLE SPOT
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pendle_spot_susde():
    cfg = PositionConfig(
        position_id="pendle_spot:42161:susde", protocol_kind="pendle_spot",
        chain_id=42161, contract_address="0xSUSDE", asset_symbol="sUSDe",
        principal_usd=100.0, label="sUSDe spot",
    )
    bal_raw = int(95.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)
    async def mock_price():
        return 1.08  # sUSDe acumulou rendimento
    async def mock_apy():
        return None  # yields indisponível → fallback marcado

    with patch("core.portfolio_tracker.pendle_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_pendle_spot_position(cfg, "0xW", price_fn=mock_price, apy_fn=mock_apy)
    assert pos.protocol == "pendle_spot"
    assert pos.current_value_usd == pytest.approx(95 * 1.08, abs=0.01)
    assert pos.apy_current == 0.12
    assert pos.raw_data["apy_source"] == "fallback"


@pytest.mark.asyncio
async def test_pendle_spot_price_failure_untracked():
    """DeFiLlama caiu → untracked, nunca precificar sUSDe (~$1.18) a $1.00."""
    cfg = PositionConfig(
        position_id="pendle_spot:42161:susde", protocol_kind="pendle_spot",
        chain_id=42161, contract_address="0xSUSDE", asset_symbol="sUSDe",
        principal_usd=100.0, label="sUSDe spot",
    )
    bal_raw = int(95.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)
    async def mock_price():
        return None
    async def mock_apy():
        return None

    with patch("core.portfolio_tracker.pendle_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_pendle_spot_position(cfg, "0xW", price_fn=mock_price, apy_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value
    assert pos.unrealized_pnl_pct == 0.0
    assert "price unavailable" in pos.raw_data["reason"]


@pytest.mark.asyncio
async def test_pendle_pt_maturity_passed_expired():
    """Maturity vencida → EXPIRED com instrução de resgate, não 'posição sumiu'."""
    cfg = PositionConfig(
        position_id="pendle_pt:42161:old", protocol_kind="pendle_pt",
        chain_id=42161, contract_address="0x0", asset_symbol="sUSDe",
        principal_usd=150.0, label="PT-sUSDe vencido",
        extra={"maturity_iso": "2026-01-01T00:00:00Z"},  # passado
    )
    async def mock_market(*a, **kw):
        raise AssertionError("não deve consultar market pra maturity vencida")
    pos = await detect_pendle_pt_position(cfg, "0xW", market_fn=mock_market)
    assert pos.status == PositionStatus.EXPIRED.value
    assert pos.unrealized_pnl_pct == 0.0
    assert "resgatar" in pos.raw_data["reason"]


@pytest.mark.asyncio
async def test_pendle_pt_includes_maturity_metadata():
    """days_to_maturity no raw_data alimenta o alerta maturity_near."""
    from datetime import datetime, timezone, timedelta
    future = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
    cfg = PositionConfig(
        position_id="pendle_pt:42161:test", protocol_kind="pendle_pt",
        chain_id=42161, contract_address="0x0", asset_symbol="sUSDe",
        principal_usd=150.0, label="PT-sUSDe",
        extra={"maturity_iso": future},
    )
    async def mock_market(*a, **kw):
        return {"address": "0xMKT", "pt": "42161-0xPT",
                "details": {"impliedApy": 0.18}, "expiry": future}
    async def mock_price(chain_id, market_addr, want="pt"):
        return 0.95
    bal_raw = int(160.0 * 1e18)
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(bal_raw)
        if data == "0x313ce567":
            return _hex_uint(18)
        return _hex_uint(0)

    with patch("core.portfolio_tracker.pendle_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_pendle_pt_position(cfg, "0xW", market_fn=mock_market, price_fn=mock_price)
    assert pos.raw_data["days_to_maturity"] == pytest.approx(10, abs=0.1)
    assert pos.status == PositionStatus.HEALTHY.value


# ──────────────────────────────────────────────────────────────────────
# HYPERLIQUID
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_hyperliquid_hlp_detection():
    cfg = PositionConfig(
        position_id="hyperliquid_vault:998:hlp",
        protocol_kind="hyperliquid_vault", chain_id=998,
        contract_address=HLP_VAULT, asset_symbol="USDC",
        principal_usd=100.0, label="HLP vault",
    )
    async def mock_equities(wallet):
        return [
            {"vaultAddress": "0xother", "equity": "5000.0"},
            {"vaultAddress": HLP_VAULT, "equity": "112.45", "lockedUntilTimestamp": 1779999999000},
        ]
    async def mock_apr(addr):
        return 0.155

    pos = await detect_hyperliquid_hlp_position(cfg, "0xW", equities_fn=mock_equities, apr_fn=mock_apr)
    assert pos.current_value_usd == pytest.approx(112.45)
    assert pos.unrealized_pnl_pct == pytest.approx(12.45, abs=0.01)
    assert pos.apy_current == 0.155
    assert pos.status == PositionStatus.HEALTHY.value
    assert pos.raw_data["locked_until_ts"] == 1779999999000


@pytest.mark.asyncio
async def test_hyperliquid_no_vault_match():
    cfg = PositionConfig(
        position_id="hyperliquid_vault:998:hlp",
        protocol_kind="hyperliquid_vault", chain_id=998,
        contract_address=HLP_VAULT, asset_symbol="USDC",
        principal_usd=100.0, label="HLP",
    )
    async def mock_equities(wallet):
        return [{"vaultAddress": "0xother", "equity": "999"}]
    async def mock_apr(addr): return 0.12

    pos = await detect_hyperliquid_hlp_position(cfg, "0xW", equities_fn=mock_equities, apr_fn=mock_apr)
    assert pos.status == PositionStatus.UNKNOWN.value


# ──────────────────────────────────────────────────────────────────────
# REVERT LEND
# ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_revert_lend_detects_pnl():
    cfg = PositionConfig(
        position_id="revert_lend:8453:usdc", protocol_kind="revert_lend",
        chain_id=8453, contract_address="0xRL", asset_symbol="USDC",
        principal_usd=100.0, label="Revert USDC",
    )
    shares = 100_000_000
    assets_raw = 103_400_000  # 103.4 USDC × 10^6
    async def mock_eth_call(chain_id, to, data, **kw):
        if data.startswith("0x70a08231"):
            return _hex_uint(shares)
        if data.startswith("0x07a2d13a"):
            return _hex_uint(assets_raw)
        return _hex_uint(0)
    async def mock_apy(addr): return 0.072

    with patch("core.portfolio_tracker.revert_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_revert_lend_position(cfg, "0xW", apy_fn=mock_apy)
    assert pos.current_value_usd == pytest.approx(103.4, abs=0.01)
    assert pos.unrealized_pnl_usd == pytest.approx(3.4, abs=0.01)
    assert pos.apy_current == 0.072
    assert pos.status == PositionStatus.HEALTHY.value


@pytest.mark.asyncio
async def test_revert_zero_balance_unknown():
    cfg = PositionConfig(
        position_id="revert_lend:8453:usdc", protocol_kind="revert_lend",
        chain_id=8453, contract_address="0xRL", asset_symbol="USDC",
        principal_usd=100.0, label="Revert USDC",
    )
    async def mock_eth_call(*a, **kw): return _hex_uint(0)
    async def mock_apy(addr): return 0

    with patch("core.portfolio_tracker.revert_position.eth_call", side_effect=mock_eth_call):
        pos = await detect_revert_lend_position(cfg, "0xW", apy_fn=mock_apy)
    assert pos.status == PositionStatus.UNKNOWN.value
