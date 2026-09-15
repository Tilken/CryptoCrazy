"""Plano de mint: verifica on-chain, calcula ticks/amounts e monta o fee.

O que este módulo NÃO faz, por design: assinar, enviar ou sequer conhecer
chave privada. Ele devolve um plano; quem assina é a carteira do usuário.

A verificação on-chain vem antes de qualquer número: se o
NonfungiblePositionManager não apontar para o factory configurado, ou se o
factory não conhecer a pool pedida, o plano é recusado com o motivo. Ver
`docs/ARQUITETURA_FEE_INTEGRADOR.md`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from core.mint.config import (
    CHAINS, INTEGRATOR_FEE_BPS, ZERO_ADDRESS, ChainContracts, MintablePool,
    compute_fee, get_pool, get_token,
)
from core.mint.keccak import function_selector
from core.mint.ticks import (
    amounts_for_value, build_tick_range, tick_to_price01, to_raw_amount,
)
from core.portfolio_tracker.base import RPCError, eth_call

logger = logging.getLogger(__name__)

SEL = {
    name: function_selector(name) for name in (
        "factory()", "getPool(address,address,uint24)", "token0()", "token1()",
        "fee()", "tickSpacing()", "slot0()", "decimals()", "symbol()",
        "liquidity()",
    )
}


def _pad_addr(addr: str) -> str:
    return addr.lower().replace("0x", "").rjust(64, "0")


def _pad_uint(value: int) -> str:
    return hex(value)[2:].rjust(64, "0")


def _as_addr(hex_result: str) -> str:
    if not hex_result or len(hex_result) < 42:
        return ZERO_ADDRESS
    return "0x" + hex_result[-40:]


def _as_int(hex_result: str, signed: bool = False) -> int:
    if not hex_result or hex_result in ("0x", "0x0"):
        return 0
    value = int(hex_result[:66], 16)
    if signed and value >= 2 ** 255:
        value -= 2 ** 256
    return value


def _slot0_tick(hex_result: str) -> int:
    """slot0() devolve (sqrtPriceX96, tick, ...); tick é a 2ª palavra.

    O tick é `int24` no Solidity, mas o ABI o devolve **estendido em sinal
    para 256 bits** — um tick negativo chega como 2²⁵⁶−|tick|, não 2²⁴−|tick|.
    Decodificar com a largura de int24 produz um número astronômico em vez de
    um preço; por isso o complemento de dois é feito em 256 bits.
    """
    raw = hex_result[2:] if hex_result.startswith("0x") else hex_result
    if len(raw) < 128:
        raise RPCError("slot0() devolveu payload curto demais")
    word = int(raw[64:128], 16)
    if word >= 2 ** 255:
        word -= 2 ** 256
    if not (-887272 <= word <= 887272):
        raise RPCError(f"tick fora da faixa válida da Uniswap v3: {word}")
    return word


@dataclass
class PoolVerification:
    ok: bool
    pool_address: str
    token0: str
    token1: str
    dec0: int
    dec1: int
    fee_tier: int
    tick_spacing: int
    current_tick: int
    liquidity: int
    checks: list[dict] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "ok": self.ok, "pool_address": self.pool_address,
            "token0": self.token0, "token1": self.token1,
            "dec0": self.dec0, "dec1": self.dec1,
            "fee_tier": self.fee_tier, "tick_spacing": self.tick_spacing,
            "current_tick": self.current_tick, "liquidity": str(self.liquidity),
            "checks": self.checks, "error": self.error,
        }


async def verify_pool(pool: MintablePool) -> PoolVerification:
    """Confere no RPC que os endereços configurados são de fato o que dizem.

    Nenhum número sai daqui sem que factory, pool e tokens tenham sido
    confirmados pela própria chain.
    """
    chain: ChainContracts = CHAINS[pool.chain_id]
    tok_a = get_token(pool.chain_id, pool.token_a)
    tok_b = get_token(pool.chain_id, pool.token_b)
    # token0 é o de MENOR endereço — a regra da Uniswap, não a intuição
    t0, t1 = sorted([tok_a, tok_b], key=lambda t: t.address.lower())

    checks: list[dict] = []
    fail = lambda msg: PoolVerification(
        False, ZERO_ADDRESS, t0.address, t1.address, t0.decimals, t1.decimals,
        pool.fee_tier, 0, 0, 0, checks, msg)

    try:
        # 1) o position manager aponta para o factory que configuramos?
        npm_factory = _as_addr(await eth_call(
            pool.chain_id, chain.position_manager, SEL["factory()"]))
        ok = npm_factory.lower() == chain.factory.lower()
        checks.append({"check": "NPM.factory() == factory configurado",
                       "ok": ok, "got": npm_factory, "want": chain.factory.lower()})
        if not ok:
            return fail("NonfungiblePositionManager não bate com o factory "
                        "configurado — endereço errado na config")

        # 2) o factory conhece esta pool?
        data = (SEL["getPool(address,address,uint24)"] + _pad_addr(t0.address)
                + _pad_addr(t1.address) + _pad_uint(pool.fee_tier))
        pool_addr = _as_addr(await eth_call(pool.chain_id, chain.factory, data))
        ok = pool_addr.lower() != ZERO_ADDRESS
        checks.append({"check": "factory.getPool(token0, token1, fee) != 0",
                       "ok": ok, "got": pool_addr})
        if not ok:
            return fail(f"factory não conhece pool {pool.token_a}/{pool.token_b} "
                        f"no tier {pool.fee_tier} — par ou tier errado")

        # 3) a pool confirma tokens e tier?
        p_t0 = _as_addr(await eth_call(pool.chain_id, pool_addr, SEL["token0()"]))
        p_t1 = _as_addr(await eth_call(pool.chain_id, pool_addr, SEL["token1()"]))
        p_fee = _as_int(await eth_call(pool.chain_id, pool_addr, SEL["fee()"]))
        ok = (p_t0.lower() == t0.address.lower()
              and p_t1.lower() == t1.address.lower() and p_fee == pool.fee_tier)
        checks.append({"check": "pool.token0/token1/fee batem com o pedido",
                       "ok": ok, "got": f"{p_t0}/{p_t1}/{p_fee}"})
        if not ok:
            return fail("a pool encontrada não corresponde aos tokens/tier pedidos")

        # 4) tickSpacing e estado vêm da própria pool, nunca de tabela local
        spacing = _as_int(await eth_call(pool.chain_id, pool_addr, SEL["tickSpacing()"]))
        tick = _slot0_tick(await eth_call(pool.chain_id, pool_addr, SEL["slot0()"]))
        liq = _as_int(await eth_call(pool.chain_id, pool_addr, SEL["liquidity()"]))
        checks.append({"check": "pool.tickSpacing() > 0", "ok": spacing > 0,
                       "got": spacing})
        if spacing <= 0:
            return fail("tickSpacing inválido")

        # 5) decimals on-chain — se divergir da config, a config está errada
        d0 = _as_int(await eth_call(pool.chain_id, t0.address, SEL["decimals()"]))
        d1 = _as_int(await eth_call(pool.chain_id, t1.address, SEL["decimals()"]))
        ok = d0 == t0.decimals and d1 == t1.decimals
        checks.append({"check": "decimals on-chain == config", "ok": ok,
                       "got": f"{d0}/{d1}", "want": f"{t0.decimals}/{t1.decimals}"})
        if not ok:
            return fail(f"decimals divergem: on-chain {d0}/{d1}, "
                        f"config {t0.decimals}/{t1.decimals}")

        return PoolVerification(True, pool_addr, t0.address, t1.address,
                                d0, d1, p_fee, spacing, tick, liq, checks)
    except RPCError as e:
        return fail(f"RPC falhou: {e}")
    except Exception as e:                       # noqa: BLE001
        logger.exception("verify_pool falhou")
        return fail(f"{type(e).__name__}: {e}")


@dataclass
class MintPlan:
    pool: dict
    verification: dict
    range: dict
    amounts: dict
    fee: dict
    calls: list[dict]
    notes: list[str]
    disclaimer: str

    def to_dict(self) -> dict:
        return {
            "pool": self.pool, "verification": self.verification,
            "range": self.range, "amounts": self.amounts, "fee": self.fee,
            "calls": self.calls, "notes": self.notes, "disclaimer": self.disclaimer,
        }


DISCLAIMER = (
    "O Felipool monta a transação e você assina na sua carteira. O principal "
    "nunca passa por nós: a posição é mintada direto para o seu endereço e o "
    "fee de integrador é uma transferência explícita, visível antes de assinar. "
    "Não custodiamos, não movemos e não conseguimos resgatar seus fundos."
)


PRICE_WARN_PCT = 2.0
PRICE_REJECT_PCT = 20.0


async def build_mint_plan(
    pool_key: str,
    capital_usd: float,
    down: float,
    up: float,
    recipient: str,
    usd_price_hint: Optional[float] = None,
    slippage_bps: int = 50,
    fee_bps: int = INTEGRATOR_FEE_BPS,
    deadline_seconds: int = 1800,
) -> MintPlan:
    """Monta o plano completo: verifica, calcula, e devolve as calls.

    O preço de referência é SEMPRE o da própria pool (tick do slot0).
    `usd_price_hint` é só conferência: se o preço que o front mostrou
    divergir do on-chain, o plano avisa — e recusa se a divergência for
    grande. Sem isso, um preço velho centraria o range no lugar errado e o
    usuário depositaria 100% de um único ativo sem perceber.
    """
    pool = get_pool(pool_key)
    ver = await verify_pool(pool)
    if not ver.ok:
        raise ValueError(f"verificação on-chain falhou: {ver.error}")

    tok_a = get_token(pool.chain_id, pool.token_a)
    volatile_is_token0 = tok_a.address.lower() == ver.token0.lower()

    # preço vindo do TICK DA POOL — verdade on-chain
    price01_now = tick_to_price01(ver.current_tick, ver.dec0, ver.dec1)
    usd_price = price01_now if volatile_is_token0 else 1.0 / price01_now

    price_warnings: list[str] = []
    if usd_price_hint and usd_price_hint > 0:
        drift = abs(usd_price_hint - usd_price) / usd_price * 100.0
        if drift >= PRICE_REJECT_PCT:
            raise ValueError(
                f"preço da tela (US$ {usd_price_hint:,.2f}) diverge "
                f"{drift:.1f}% do preço on-chain (US$ {usd_price:,.2f}). "
                "Plano recusado — recarregue antes de montar a posição.")
        if drift >= PRICE_WARN_PCT:
            price_warnings.append(
                f"O preço da tela (US$ {usd_price_hint:,.2f}) está {drift:.1f}% "
                f"longe do on-chain (US$ {usd_price:,.2f}). O range foi centrado "
                "no preço ON-CHAIN.")

    rng = build_tick_range(usd_price, down, up, volatile_is_token0,
                           ver.dec0, ver.dec1, ver.tick_spacing)

    # `amounts_for_value` mede o valor em unidades de TOKEN1. Se token1 é a
    # stable, o valor em token1 é o próprio capital em USD; se token1 é o
    # volátil, precisa converter pelo preço. (volátil = token0 ⟺ stable = token1.)
    value_token1 = capital_usd if volatile_is_token0 else capital_usd / usd_price
    amt0, amt1 = amounts_for_value(value_token1, price01_now,
                                   rng.price_lower01, rng.price_upper01)

    fee = compute_fee(amt0, amt1, ver.dec0, ver.dec1, capital_usd,
                      pool.chain_id, fee_bps)

    raw0, raw1 = to_raw_amount(amt0, ver.dec0), to_raw_amount(amt1, ver.dec1)
    min0 = raw0 * (10_000 - slippage_bps) // 10_000
    min1 = raw1 * (10_000 - slippage_bps) // 10_000
    chain = CHAINS[pool.chain_id]

    calls: list[dict] = []
    if not fee.waived and fee.recipient:
        if fee.amount0_raw > 0:
            calls.append({"kind": "fee_transfer", "token": ver.token0,
                          "to": fee.recipient, "amount_raw": str(fee.amount0_raw),
                          "human": fee.amount0_human,
                          "why": "fee de integrador, perna token0"})
        if fee.amount1_raw > 0:
            calls.append({"kind": "fee_transfer", "token": ver.token1,
                          "to": fee.recipient, "amount_raw": str(fee.amount1_raw),
                          "human": fee.amount1_human,
                          "why": "fee de integrador, perna token1"})
    if raw0 > 0:
        calls.append({"kind": "approve", "token": ver.token0,
                      "spender": chain.position_manager, "amount_raw": str(raw0),
                      "why": "autoriza o position manager a puxar token0"})
    if raw1 > 0:
        calls.append({"kind": "approve", "token": ver.token1,
                      "spender": chain.position_manager, "amount_raw": str(raw1),
                      "why": "autoriza o position manager a puxar token1"})
    calls.append({
        "kind": "mint", "to": chain.position_manager,
        "why": "cria a posição — recipient é VOCÊ, não o Felipool",
        "params": {
            "token0": ver.token0, "token1": ver.token1, "fee": ver.fee_tier,
            "tickLower": rng.tick_lower, "tickUpper": rng.tick_upper,
            "amount0Desired": str(raw0), "amount1Desired": str(raw1),
            "amount0Min": str(min0), "amount1Min": str(min1),
            "recipient": recipient,
            "deadline_seconds": deadline_seconds,
        },
    })

    notes = [
        f"token0 = {ver.token0} ({'volátil' if volatile_is_token0 else 'stable'}), "
        f"token1 = {ver.token1} — ordenados por endereço, como a Uniswap exige.",
        f"Range alinhado ao tickSpacing {ver.tick_spacing} para FORA: "
        f"nunca sai mais estreito do que o pedido.",
        f"Preço de referência veio do tick {ver.current_tick} da própria pool.",
    ]
    if fee.waived:
        notes.append(f"Fee dispensado: {fee.waived_reason}")
    notes.extend(price_warnings)

    return MintPlan(
        pool={"key": pool.key, "label": pool.label, "chain_id": pool.chain_id,
              "chain": chain.name, "is_testnet": chain.is_testnet,
              "position_manager": chain.position_manager,
              "explorer": chain.explorer,
              "pair_key": pool.pair_key, "pool_key": pool.pool_key},
        verification=ver.to_dict(),
        range={**rng.to_dict(),
               "requested_down_pct": round(down * 100, 3),
               "requested_up_pct": round(up * 100, 3),
               "volatile_is_token0": volatile_is_token0,
               "price01_now": price01_now,
               "usd_price_onchain": usd_price,
               "usd_price_hint": usd_price_hint,
               "usd_lower": usd_price * (1 - down),
               "usd_upper": usd_price * (1 + up)},
        amounts={"amount0_human": amt0, "amount1_human": amt1,
                 "amount0_raw": str(raw0), "amount1_raw": str(raw1),
                 "amount0_min_raw": str(min0), "amount1_min_raw": str(min1),
                 "slippage_bps": slippage_bps,
                 "capital_usd": capital_usd},
        fee=fee.to_dict(),
        calls=calls,
        notes=notes,
        disclaimer=DISCLAIMER,
    )
