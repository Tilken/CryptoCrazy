"""Aggregator: scan_all_positions(wallet) → list[PositionState] + summary."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, asdict
from typing import Any, Optional

from core.portfolio_tracker.base import PositionState, PositionStatus, now_iso
from core.portfolio_tracker.positions_config import POSITIONS, PositionConfig

logger = logging.getLogger(__name__)


@dataclass
class PortfolioSummary:
    wallet: str
    timestamp: str
    capital_invested_usd: float
    current_value_usd: float
    total_pnl_usd: float
    total_pnl_pct: float
    net_apr_weighted: float
    position_count: int
    healthy_count: int
    warning_count: int
    critical_count: int
    unknown_count: int
    chains_active: list[str]
    protocols_active: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


async def _dispatch(cfg: PositionConfig, wallet: str) -> PositionState:
    """Route a position config para o detector adequado."""
    p = cfg.protocol_kind
    if p == "morpho_vault":
        from core.portfolio_tracker.morpho_position import detect_morpho_vault_position
        return await detect_morpho_vault_position(cfg, wallet)
    if p == "pendle_pt":
        from core.portfolio_tracker.pendle_position import detect_pendle_pt_position
        return await detect_pendle_pt_position(cfg, wallet)
    if p == "pendle_yt":
        from core.portfolio_tracker.pendle_position import detect_pendle_yt_position
        return await detect_pendle_yt_position(cfg, wallet)
    if p == "pendle_spot":
        from core.portfolio_tracker.pendle_position import detect_pendle_spot_position
        return await detect_pendle_spot_position(cfg, wallet)
    if p == "hyperliquid_vault":
        from core.portfolio_tracker.hyperliquid_position import detect_hyperliquid_hlp_position
        return await detect_hyperliquid_hlp_position(cfg, wallet)
    if p == "ondo_usdy":
        from core.portfolio_tracker.ondo_position import detect_ondo_usdy_position
        return await detect_ondo_usdy_position(cfg, wallet)
    if p == "gamma_hypervisor":
        from core.portfolio_tracker.gamma_position import detect_gamma_position
        return await detect_gamma_position(cfg, wallet)
    if p == "revert_lend":
        from core.portfolio_tracker.revert_position import detect_revert_lend_position
        return await detect_revert_lend_position(cfg, wallet)

    from core.portfolio_tracker.base import PositionState, ProtocolKind, CHAIN_NAME_BY_ID
    return PositionState(
        position_id=cfg.position_id, protocol=ProtocolKind.UNKNOWN.value,
        chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
        chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
        contract_address=cfg.contract_address,
        principal_usd=cfg.principal_usd, current_value_usd=0,
        unrealized_pnl_usd=-cfg.principal_usd, unrealized_pnl_pct=-100,
        apy_current=0, status=PositionStatus.UNKNOWN.value,
        last_updated=now_iso(), label=cfg.label,
        raw_data={"reason": f"unsupported protocol_kind {p}"},
    )


async def scan_all_positions(
    wallet: str,
    positions: Optional[list[PositionConfig]] = None,
    concurrency: int = 4,
) -> list[PositionState]:
    """Scan paralelo de todas as posições configuradas para um wallet."""
    if positions is None:
        positions = POSITIONS
    sem = asyncio.Semaphore(concurrency)

    async def _one(cfg):
        async with sem:
            try:
                return await _dispatch(cfg, wallet)
            except Exception as e:
                logger.exception(f"scan {cfg.position_id} falhou")
                from core.portfolio_tracker.base import PositionState, ProtocolKind, CHAIN_NAME_BY_ID
                return PositionState(
                    position_id=cfg.position_id, protocol=cfg.protocol_kind,
                    chain=CHAIN_NAME_BY_ID.get(cfg.chain_id, str(cfg.chain_id)),
                    chain_id=cfg.chain_id, asset_symbol=cfg.asset_symbol,
                    contract_address=cfg.contract_address,
                    principal_usd=cfg.principal_usd, current_value_usd=0,
                    unrealized_pnl_usd=-cfg.principal_usd, unrealized_pnl_pct=-100,
                    apy_current=0, status=PositionStatus.UNKNOWN.value,
                    last_updated=now_iso(), label=cfg.label,
                    raw_data={"reason": f"dispatcher_err:{type(e).__name__}"},
                )

    return await asyncio.gather(*[_one(c) for c in positions])


def compute_summary(wallet: str, states: list[PositionState]) -> PortfolioSummary:
    """Agregação cross-position."""
    capital = sum(s.principal_usd for s in states)
    current = sum(s.current_value_usd for s in states)
    pnl = current - capital
    pnl_pct = (pnl / capital * 100) if capital > 0 else 0.0
    # APR ponderado pelo principal
    if capital > 0:
        weighted_apr = sum(s.principal_usd * s.apy_current for s in states) / capital
    else:
        weighted_apr = 0.0

    by_status = {PositionStatus.HEALTHY.value: 0, PositionStatus.WARNING.value: 0,
                 PositionStatus.CRITICAL.value: 0, PositionStatus.UNKNOWN.value: 0,
                 PositionStatus.EXPIRED.value: 0}
    chains = set()
    protocols = set()
    for s in states:
        by_status[s.status] = by_status.get(s.status, 0) + 1
        chains.add(s.chain)
        protocols.add(s.protocol)

    return PortfolioSummary(
        wallet=wallet, timestamp=now_iso(),
        capital_invested_usd=round(capital, 4),
        current_value_usd=round(current, 4),
        total_pnl_usd=round(pnl, 4),
        total_pnl_pct=round(pnl_pct, 4),
        net_apr_weighted=round(weighted_apr, 6),
        position_count=len(states),
        healthy_count=by_status[PositionStatus.HEALTHY.value],
        warning_count=by_status[PositionStatus.WARNING.value]
                       + by_status[PositionStatus.EXPIRED.value],
        critical_count=by_status[PositionStatus.CRITICAL.value],
        unknown_count=by_status[PositionStatus.UNKNOWN.value],
        chains_active=sorted(chains),
        protocols_active=sorted(protocols),
    )
