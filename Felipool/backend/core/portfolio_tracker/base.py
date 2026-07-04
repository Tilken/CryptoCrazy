"""Base types + EVM helpers + RPC routing.

Sem dependência de web3.py: ABI encoding manual para chamadas simples
(balanceOf, convertToAssets, getTotalAmounts, decimals). aiohttp + JSON-RPC.

Read-only — nunca assina, nunca conecta wallet do user.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

import aiohttp

logger = logging.getLogger(__name__)

# RPC públicas; podem ser sobrescritas por env var
DEFAULT_RPC_URLS = {
    1: ["https://ethereum.publicnode.com", "https://eth.llamarpc.com"],
    8453: ["https://base.publicnode.com", "https://mainnet.base.org"],
    42161: ["https://arbitrum.publicnode.com", "https://arb1.arbitrum.io/rpc"],
    10: ["https://optimism.publicnode.com", "https://mainnet.optimism.io"],
    130: ["https://mainnet.unichain.org"],
}

CHAIN_NAME_BY_ID = {
    1: "Ethereum", 8453: "Base", 42161: "Arbitrum",
    10: "Optimism", 130: "Unichain",
}


class ProtocolKind(str, Enum):
    MORPHO_VAULT = "morpho_vault"
    MORPHO_MARKET = "morpho_market"
    PENDLE_PT = "pendle_pt"
    PENDLE_YT = "pendle_yt"
    PENDLE_SPOT = "pendle_spot"  # sUSDe spot via Pendle Zap
    HYPERLIQUID_VAULT = "hyperliquid_vault"
    GAMMA_HYPERVISOR = "gamma_hypervisor"
    ONDO_USDY = "ondo_usdy"
    REVERT_LEND = "revert_lend"
    UNKNOWN = "unknown"


class PositionStatus(str, Enum):
    HEALTHY = "healthy"
    WARNING = "warning"        # APY dropped, range out, etc.
    CRITICAL = "critical"      # capital -5 % em 24h, etc.
    EXPIRED = "expired"        # PT após maturity, conta zero
    UNKNOWN = "unknown"        # detector falhou


@dataclass
class PositionState:
    """Snapshot de uma posição num momento específico."""
    position_id: str           # estável: f"{protocol}:{chain}:{contract}"
    protocol: str              # ProtocolKind value
    chain: str                 # chain_name
    chain_id: int
    asset_symbol: str          # underlying asset (USDC, sUSDe, etc.)
    contract_address: str
    principal_usd: float       # estimativa do depósito original (best-effort)
    current_value_usd: float   # valor mark-to-market agora
    unrealized_pnl_usd: float
    unrealized_pnl_pct: float
    apy_current: float         # APY nominal anualizado em fração
    status: str                # PositionStatus value
    last_updated: str          # ISO timestamp
    label: str = ""            # human-readable, e.g. "Morpho Gauntlet Prime USDC"
    raw_data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# EVM helpers
# ---------------------------------------------------------------------------

# Function selectors (first 4 bytes of keccak256("functionName(types)"))
SELECTORS = {
    "balanceOf(address)": "0x70a08231",
    "decimals()": "0x313ce567",
    "symbol()": "0x95d89b41",
    "totalSupply()": "0x18160ddd",
    # ERC-4626
    "convertToAssets(uint256)": "0x07a2d13a",
    "asset()": "0x38d52e0f",
    # Gamma Hypervisor
    "getTotalAmounts()": "0xc4a7761e",
    "token0()": "0x0dfe1681",
    "token1()": "0xd21220a7",
    "baseLower()": "0xfa082743",
    "baseUpper()": "0x888a9134",
    "limitLower()": "0x51e87af7",
    "limitUpper()": "0x0f35bcac",
    "currentTick()": "0x065e5360",
    "pool()": "0x16f0115b",
    # Generic price oracle
    "latestAnswer()": "0x50d25bcd",
    # ERC-20 totals / Morpho vault state
    "totalAssets()": "0x01e1d114",
}

ZERO_ADDRESS = "0x" + "0" * 40


def _pad32(hex_str: str) -> str:
    """Right-align hex (no 0x) to 64 chars (32 bytes)."""
    return hex_str.rjust(64, "0")


def encode_call_balanceOf(address: str) -> str:
    """Data field para eth_call balanceOf(address)."""
    addr = address.lower().replace("0x", "")
    return SELECTORS["balanceOf(address)"] + _pad32(addr)


def encode_call_convertToAssets(shares: int) -> str:
    """ERC-4626 convertToAssets(shares)."""
    hex_shares = hex(shares)[2:]  # remove 0x
    return SELECTORS["convertToAssets(uint256)"] + _pad32(hex_shares)


def encode_call_simple(selector_key: str) -> str:
    """No-arg view function."""
    return SELECTORS[selector_key]


def decode_uint256(hex_result: str) -> int:
    """Decodifica uint256 retornado por eth_call."""
    if not hex_result or hex_result in ("0x", "0x0"):
        return 0
    return int(hex_result, 16)


def decode_int256(hex_result: str) -> int:
    """Decodifica int256 (two's complement) — usado para ticks (int24)."""
    v = decode_uint256(hex_result)
    if v >= 2 ** 255:
        v -= 2 ** 256
    return v


def decode_uint256_pair(hex_result: str) -> tuple[int, int]:
    """Decodifica (uint256, uint256) — usado por getTotalAmounts()."""
    s = hex_result.removeprefix("0x")
    if len(s) < 128:
        return 0, 0
    return int(s[:64], 16), int(s[64:128], 16)


def decode_address(hex_result: str) -> str:
    s = hex_result.removeprefix("0x")
    if len(s) < 64:
        return "0x" + ("0" * 40)
    return "0x" + s[-40:]


def decode_string(hex_result: str) -> str:
    """ABI-encoded dynamic string: offset(32) | length(32) | data."""
    s = hex_result.removeprefix("0x")
    if len(s) < 128:
        return ""
    try:
        length = int(s[64:128], 16)
        data = s[128:128 + length * 2]
        return bytes.fromhex(data).decode("utf-8", errors="replace")
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# JSON-RPC eth_call
# ---------------------------------------------------------------------------

class RPCError(Exception):
    pass


async def eth_call(
    chain_id: int,
    to: str,
    data: str,
    session: Optional[aiohttp.ClientSession] = None,
    timeout_s: int = 12,
) -> str:
    """Faz eth_call com fallback entre RPCs.

    Retorna result hex string. Raises RPCError em falha total.
    """
    rpcs = _get_rpc_urls(chain_id)
    if not rpcs:
        raise RPCError(f"sem RPC para chain {chain_id}")
    payload = {
        "jsonrpc": "2.0", "id": 1, "method": "eth_call",
        "params": [{"to": to, "data": data}, "latest"],
    }
    own_session = session is None
    if own_session:
        session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_s))
    try:
        last_err = None
        for rpc in rpcs:
            try:
                async with session.post(rpc, json=payload, timeout=aiohttp.ClientTimeout(total=timeout_s)) as resp:
                    if resp.status != 200:
                        last_err = f"HTTP {resp.status}"
                        continue
                    body = await resp.json()
                    if "error" in body:
                        last_err = body["error"]
                        continue
                    return body["result"]
            except Exception as e:
                last_err = f"{type(e).__name__}: {e}"
                continue
        raise RPCError(f"chain={chain_id} todas as RPCs falharam: {last_err}")
    finally:
        if own_session:
            await session.close()


def _get_rpc_urls(chain_id: int) -> list[str]:
    env_key = f"RPC_URL_{chain_id}"
    custom = os.getenv(env_key, "").strip()
    if custom:
        return [u.strip() for u in custom.split(",") if u.strip()]
    return DEFAULT_RPC_URLS.get(chain_id, [])


# ---------------------------------------------------------------------------
# Status helper
# ---------------------------------------------------------------------------

def compute_status(
    pnl_pct: float,
    apy_drop_pct: Optional[float] = None,
    current_value_usd: Optional[float] = None,
    out_of_range: bool = False,
    expired: bool = False,
) -> str:
    """Regra simples — converte sinais em PositionStatus.

    EXPIRED só quando explicitamente sinalizado (ex.: PT após maturity).
    Valor quase-zero com principal real é perda catastrófica → CRITICAL.
    """
    if expired:
        return PositionStatus.EXPIRED.value
    if current_value_usd is not None and current_value_usd < 1.0:
        return PositionStatus.CRITICAL.value
    if pnl_pct <= -5.0:
        return PositionStatus.CRITICAL.value
    if apy_drop_pct is not None and apy_drop_pct >= 30.0:
        return PositionStatus.WARNING.value
    if out_of_range:
        return PositionStatus.WARNING.value
    if pnl_pct <= -1.5:
        return PositionStatus.WARNING.value
    return PositionStatus.HEALTHY.value


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_empty_state(
    cfg,
    protocol: str,
    reason: str,
    apy: float = 0.0,
    status: str = PositionStatus.UNKNOWN.value,
) -> PositionState:
    """Estado 'sem leitura' — NUNCA reporta como prejuízo.

    P&L fica em 0 e `raw_data['untracked']=True` exclui a posição dos
    totais do summary e das regras de alerta. Falha de API/RPC não pode
    ser indistinguível de perda real de capital.
    """
    return PositionState(
        position_id=cfg.position_id,
        protocol=protocol,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id,
        asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd,
        current_value_usd=0.0,
        unrealized_pnl_usd=0.0,
        unrealized_pnl_pct=0.0,
        apy_current=apy,
        status=status,
        last_updated=now_iso(),
        label=cfg.label,
        raw_data={"reason": reason, "untracked": True, "apy_source": "fallback"},
    )


def is_untracked(state: PositionState) -> bool:
    """Posição sem leitura confiável — fora dos totais e das regras de alerta."""
    return bool(state.raw_data.get("untracked")) or state.status == PositionStatus.UNKNOWN.value


# ---------------------------------------------------------------------------
# Fetchers externos compartilhados (DeFiLlama)
# ---------------------------------------------------------------------------

DEFILLAMA_CHAIN_KEY = {1: "ethereum", 8453: "base", 42161: "arbitrum", 10: "optimism"}


async def fetch_price_defillama(chain_id: int, address: str) -> Optional[float]:
    """Preço USD via DeFiLlama coins. Retorna None em falha — NUNCA inventa $1.

    O caller decide o que fazer sem preço (em geral: estado untracked).
    """
    chain_key = DEFILLAMA_CHAIN_KEY.get(chain_id, "ethereum")
    url = f"https://coins.llama.fi/prices/current/{chain_key}:{address.lower()}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(url) as r:
                if r.status != 200:
                    return None
                body = await r.json()
                for v in body.get("coins", {}).values():
                    price = v.get("price")
                    if price is not None and float(price) > 0:
                        return float(price)
    except Exception as e:
        logger.debug(f"defillama price fetch falhou ({address}): {e}")
    return None


_yields_cache: dict[str, Any] = {"ts": 0.0, "data": None}
_YIELDS_TTL_S = 600


async def fetch_yields_pools() -> Optional[list[dict]]:
    """Lista de pools do yields.llama.fi, cacheada 10 min (payload é ~MB).

    Retorna None em falha (cache expirado e fetch falhou).
    """
    import time
    now = time.monotonic()
    if _yields_cache["data"] is not None and now - _yields_cache["ts"] < _YIELDS_TTL_S:
        return _yields_cache["data"]
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.get("https://yields.llama.fi/pools") as r:
                if r.status != 200:
                    return _yields_cache["data"]
                body = await r.json()
        data = body.get("data") or []
        _yields_cache["data"] = data
        _yields_cache["ts"] = now
        return data
    except Exception as e:
        logger.debug(f"defillama yields fetch falhou: {e}")
        return _yields_cache["data"]
