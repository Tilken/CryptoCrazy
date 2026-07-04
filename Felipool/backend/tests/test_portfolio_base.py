"""Tests para core/portfolio_tracker/base."""
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.portfolio_tracker.base import (
    PositionState, PositionStatus, ProtocolKind,
    encode_call_balanceOf, encode_call_convertToAssets, encode_call_simple,
    decode_uint256, decode_uint256_pair, decode_address, decode_string,
    compute_status, eth_call, RPCError, CHAIN_NAME_BY_ID,
    _get_rpc_urls,
)


# ───── encoding ─────

def test_encode_balanceOf_pads_address():
    data = encode_call_balanceOf("0xAbC0000000000000000000000000000000000001")
    assert data.startswith("0x70a08231")
    assert len(data) == 10 + 64  # selector + 32-byte arg
    assert data.endswith("abc0000000000000000000000000000000000001")


def test_encode_convertToAssets_pads_shares():
    data = encode_call_convertToAssets(1_000_000)
    assert data.startswith("0x07a2d13a")
    assert data.endswith(hex(1_000_000)[2:].rjust(64, "0"))


def test_encode_simple_no_args():
    assert encode_call_simple("decimals()") == "0x313ce567"
    # keccak256("getTotalAmounts()")[:4] — o selector antigo 0xf2faa8b4 estava ERRADO
    assert encode_call_simple("getTotalAmounts()") == "0xc4a7761e"
    assert encode_call_simple("token0()") == "0x0dfe1681"
    assert encode_call_simple("token1()") == "0xd21220a7"
    assert encode_call_simple("currentTick()") == "0x065e5360"


# ───── decoding ─────

def test_decode_uint256_basic():
    assert decode_uint256("0x" + "0" * 63 + "5") == 5


def test_decode_uint256_empty():
    assert decode_uint256("0x") == 0
    assert decode_uint256("") == 0


def test_decode_uint256_pair():
    hex_in = "0x" + hex(100)[2:].rjust(64, "0") + hex(200)[2:].rjust(64, "0")
    a, b = decode_uint256_pair(hex_in)
    assert a == 100 and b == 200


def test_decode_address():
    hex_in = "0x" + "0" * 24 + "abc0000000000000000000000000000000000001"
    assert decode_address(hex_in) == "0xabc0000000000000000000000000000000000001"


def test_decode_string_usdc():
    # ABI-encoded "USDC": offset(0x20) + length(4) + ascii padded
    payload = ("0" * 62 + "20"           # offset = 32
              + "0" * 62 + "04"           # length = 4
              + "55534443" + "0" * 56)    # "USDC" hex + padding
    assert decode_string("0x" + payload) == "USDC"


# ───── compute_status ─────

def test_status_healthy_when_pnl_small():
    assert compute_status(pnl_pct=0.5) == PositionStatus.HEALTHY.value


def test_status_warning_when_pnl_under_minus_2():
    assert compute_status(pnl_pct=-2.0) == PositionStatus.WARNING.value


def test_status_critical_when_pnl_under_minus_5():
    assert compute_status(pnl_pct=-7.0) == PositionStatus.CRITICAL.value


def test_status_warning_when_apy_dropped():
    assert compute_status(pnl_pct=0.0, apy_drop_pct=35) == PositionStatus.WARNING.value


def test_status_warning_when_out_of_range():
    assert compute_status(pnl_pct=0.0, out_of_range=True) == PositionStatus.WARNING.value


def test_status_critical_when_value_near_zero():
    # Valor ~zero com principal real = perda catastrófica, não "expirado"
    assert compute_status(pnl_pct=-99.5, current_value_usd=0.0) == PositionStatus.CRITICAL.value


def test_status_expired_only_when_flagged():
    assert compute_status(pnl_pct=0.0, expired=True) == PositionStatus.EXPIRED.value


def test_decode_int256_negative_tick():
    from core.portfolio_tracker.base import decode_int256
    # int24 -887272 sign-extended para 32 bytes
    v = (-887272) & (2 ** 256 - 1)
    assert decode_int256("0x" + hex(v)[2:].rjust(64, "0")) == -887272
    assert decode_int256("0x" + hex(64780)[2:].rjust(64, "0")) == 64780


def test_make_empty_state_never_reports_loss():
    from core.portfolio_tracker.base import make_empty_state, is_untracked
    from core.portfolio_tracker.positions_config import PositionConfig
    cfg = PositionConfig(
        position_id="x:1:y", protocol_kind="morpho_vault", chain_id=8453,
        contract_address="0xabc", asset_symbol="USDC",
        principal_usd=100.0, label="Test",
    )
    s = make_empty_state(cfg, "morpho_vault", "rpc_err:Timeout")
    assert s.current_value_usd == 0.0
    assert s.unrealized_pnl_usd == 0.0       # falha ≠ prejuízo
    assert s.unrealized_pnl_pct == 0.0       # nunca -100%
    assert s.status == PositionStatus.UNKNOWN.value
    assert s.raw_data["untracked"] is True
    assert is_untracked(s)


# ───── dataclass ─────

def test_position_state_to_dict_roundtrip():
    ps = PositionState(
        position_id="morpho_vault:8453:0xabc",
        protocol=ProtocolKind.MORPHO_VAULT.value, chain="Base", chain_id=8453,
        asset_symbol="USDC", contract_address="0xabc",
        principal_usd=100.0, current_value_usd=104.5,
        unrealized_pnl_usd=4.5, unrealized_pnl_pct=4.5,
        apy_current=0.058, status=PositionStatus.HEALTHY.value,
        last_updated="2026-05-25T22:00:00+00:00",
        label="Morpho Gauntlet Prime USDC Base",
    )
    d = ps.to_dict()
    assert d["protocol"] == "morpho_vault"
    assert d["principal_usd"] == 100.0
    assert d["status"] == "healthy"


def test_protocol_kind_values():
    assert ProtocolKind.MORPHO_VAULT.value == "morpho_vault"
    assert ProtocolKind.HYPERLIQUID_VAULT.value == "hyperliquid_vault"
    assert ProtocolKind.PENDLE_PT.value == "pendle_pt"


# ───── RPC routing ─────

def test_default_rpc_urls_populated():
    assert len(_get_rpc_urls(1)) >= 1  # Ethereum
    assert len(_get_rpc_urls(8453)) >= 1  # Base
    assert len(_get_rpc_urls(42161)) >= 1  # Arbitrum


def test_env_override_rpc_url(monkeypatch):
    monkeypatch.setenv("RPC_URL_8453", "https://custom1.example,https://custom2.example")
    urls = _get_rpc_urls(8453)
    assert urls == ["https://custom1.example", "https://custom2.example"]


@pytest.mark.asyncio
async def test_eth_call_no_rpc_for_chain_raises():
    with pytest.raises(RPCError):
        await eth_call(chain_id=99999, to="0x0", data="0x")


@pytest.mark.asyncio
async def test_eth_call_returns_result_on_success(monkeypatch):
    """Mock aiohttp ClientSession.post."""
    class _MockResp:
        status = 200
        async def json(self):
            return {"jsonrpc": "2.0", "id": 1, "result": "0x" + hex(42)[2:].rjust(64, "0")}
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False

    class _MockSession:
        def post(self, *args, **kwargs): return _MockResp()
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def close(self): pass

    monkeypatch.setattr("core.portfolio_tracker.base.aiohttp.ClientSession",
                        lambda *args, **kwargs: _MockSession())
    result = await eth_call(chain_id=1, to="0xdead", data=encode_call_simple("decimals()"))
    assert decode_uint256(result) == 42


def test_chain_name_by_id_covers_targets():
    for cid in (1, 8453, 42161):
        assert cid in CHAIN_NAME_BY_ID
