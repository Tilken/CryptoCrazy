"""Etapa 1 — valida matemática V3 contra hypervisor Gamma cbBTC/USDC REAL na Base.

1. Acha o hypervisor via DeFiLlama yields (project=gamma, chain=Base, symbol CBBTC-USDC).
2. eth_call: token0/token1/decimals/getTotalAmounts/totalSupply/baseLower/baseUpper/currentTick.
3. Valida: tick->preço humano vs preço BTC da DeFiLlama; composição vs range;
   lp_amounts round-trip contra os amounts REAIS do hypervisor.
4. Valida lp_amounts contra a implementação EXATA em inteiros (sqrtPriceX96, Q96)
   do Uniswap V3 — referência independente.
"""
import asyncio
import json
import math
import sys
from pathlib import Path

BACKEND = Path(r"C:\Users\tilke\OneDrive\Documents\CryptoCrazy\Felipool\backend")
sys.path.insert(0, str(BACKEND))

import aiohttp
from core.portfolio_tracker.base import (
    eth_call, encode_call_simple, encode_call_balanceOf,
    decode_uint256, decode_uint256_pair, decode_int256, decode_address,
    fetch_price_defillama,
)
from core.portfolio_tracker.gamma_position import tick_to_human_price
from core.uniswap_math import lp_amounts, liquidity_from_amounts, lp_value

OUT = {}


async def find_gamma_hypervisors():
    """Acha hypervisors Gamma cbBTC/USDC na Base via DeFiLlama yields."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.get("https://yields.llama.fi/pools") as r:
            body = await r.json()
    hits = []
    for p in body.get("data", []):
        if p.get("project") != "gamma":
            continue
        if p.get("chain") != "Base":
            continue
        sym = (p.get("symbol") or "").upper()
        if "CBBTC" in sym and "USDC" in sym:
            hits.append({"pool": p.get("pool"), "symbol": sym, "apy": p.get("apy"),
                         "tvl": p.get("tvlUsd"), "underlying": p.get("underlyingTokens")})
    return hits


async def read_hypervisor(addr: str):
    d = {}
    d["token0"] = decode_address(await eth_call(8453, addr, encode_call_simple("token0()")))
    d["token1"] = decode_address(await eth_call(8453, addr, encode_call_simple("token1()")))
    d["dec0"] = decode_uint256(await eth_call(8453, d["token0"], encode_call_simple("decimals()")))
    d["dec1"] = decode_uint256(await eth_call(8453, d["token1"], encode_call_simple("decimals()")))
    d["total_supply"] = decode_uint256(await eth_call(8453, addr, encode_call_simple("totalSupply()")))
    a0, a1 = decode_uint256_pair(await eth_call(8453, addr, encode_call_simple("getTotalAmounts()")))
    d["amt0_raw"], d["amt1_raw"] = a0, a1
    d["base_lower"] = decode_int256(await eth_call(8453, addr, encode_call_simple("baseLower()")))
    d["base_upper"] = decode_int256(await eth_call(8453, addr, encode_call_simple("baseUpper()")))
    d["limit_lower"] = decode_int256(await eth_call(8453, addr, encode_call_simple("limitLower()")))
    d["limit_upper"] = decode_int256(await eth_call(8453, addr, encode_call_simple("limitUpper()")))
    d["current_tick"] = decode_int256(await eth_call(8453, addr, encode_call_simple("currentTick()")))
    d["pool"] = decode_address(await eth_call(8453, addr, encode_call_simple("pool()")))
    return d


# ── Referência EXATA Uniswap V3 (inteiros, sqrtPriceX96) ──
Q96 = 2 ** 96

def get_sqrt_ratio_at_tick(tick: int) -> int:
    """sqrt(1.0001^tick) * 2^96 — aproximação float suficiente p/ comparação (rel ~1e-12)."""
    return int((1.0001 ** (tick / 2)) * Q96)

def amounts_for_liquidity_exact(sqrtP: int, sqrtA: int, sqrtB: int, L: int):
    """Fórmulas LiquidityAmounts.sol do Uniswap (unidades raw)."""
    if sqrtA > sqrtB:
        sqrtA, sqrtB = sqrtB, sqrtA
    if sqrtP <= sqrtA:
        amt0 = L * Q96 * (sqrtB - sqrtA) // (sqrtA * sqrtB)
        amt1 = 0
    elif sqrtP >= sqrtB:
        amt0 = 0
        amt1 = L * (sqrtB - sqrtA) // Q96
    else:
        amt0 = L * Q96 * (sqrtB - sqrtP) // (sqrtP * sqrtB)
        amt1 = L * (sqrtP - sqrtA) // Q96
    return amt0, amt1


async def main():
    print("=== buscando hypervisors Gamma cbBTC/USDC na Base (DeFiLlama) ===")
    hits = await find_gamma_hypervisors()
    for h in hits:
        print(json.dumps(h))
    if not hits:
        print("NENHUM hypervisor encontrado via DeFiLlama — tentando via lista Gamma API")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
            async with s.get("https://wire2.gamma.xyz/hypervisors/allData?chain=base") as r:
                print("gamma api status:", r.status)
                if r.status == 200:
                    body = await r.json()
                    print(str(body)[:500])
        return

    # pool id do DeFiLlama costuma ser o address do hypervisor (ou address-chain)
    pool_id = hits[0]["pool"]
    addr = pool_id.split("-")[0] if "-" in pool_id else pool_id
    if not addr.startswith("0x") or len(addr) != 42:
        print(f"pool id nao parece address: {pool_id} — investigar manualmente")
        return
    print(f"\n=== lendo hypervisor {addr} on-chain (Base) ===")
    d = await read_hypervisor(addr)
    print(json.dumps(d, indent=1))

    dec0, dec1 = d["dec0"], d["dec1"]
    amt0 = d["amt0_raw"] / 10 ** dec0
    amt1 = d["amt1_raw"] / 10 ** dec1

    p_lower = tick_to_human_price(d["base_lower"], dec0, dec1)
    p_upper = tick_to_human_price(d["base_upper"], dec0, dec1)
    p_now = tick_to_human_price(d["current_tick"], dec0, dec1)
    print(f"\nrange base: [{p_lower:,.0f} .. {p_upper:,.0f}] atual {p_now:,.0f} (USDC por cbBTC)")
    print(f"in_range: {d['base_lower'] <= d['current_tick'] <= d['base_upper']}")
    print(f"composicao total: {amt0:.6f} cbBTC + {amt1:,.2f} USDC")

    # VALIDACAO 1: preço do tick vs DeFiLlama
    px_btc = await fetch_price_defillama(8453, d["token0"])
    px_usdc = await fetch_price_defillama(8453, d["token1"])
    print(f"\nDeFiLlama: token0=${px_btc:,.0f} token1=${px_usdc:.4f}")
    err = abs(p_now - px_btc) / px_btc * 100
    print(f"VALIDACAO tick->preco: {p_now:,.0f} vs {px_btc:,.0f} — erro {err:.2f}% {'OK' if err < 2 else 'FALHOU'}")

    # VALIDACAO 2: lp_amounts float vs implementação EXATA inteira
    print("\n=== lp_amounts (float, unidades humanas) vs LiquidityAmounts.sol (int, raw) ===")
    L_raw = 10 ** 12  # liquidez arbitrária p/ comparação
    sqrtP = get_sqrt_ratio_at_tick(d["current_tick"])
    sqrtA = get_sqrt_ratio_at_tick(d["base_lower"])
    sqrtB = get_sqrt_ratio_at_tick(d["base_upper"])
    e0, e1 = amounts_for_liquidity_exact(sqrtP, sqrtA, sqrtB, L_raw)
    # conversão: L_human = L_raw / 10^((dec0+dec1)/2)
    L_h = L_raw / 10 ** ((dec0 + dec1) / 2)
    f0, f1 = lp_amounts(p_now, p_lower, p_upper, L_h)
    e0h, e1h = e0 / 10 ** dec0, e1 / 10 ** dec1
    r0 = abs(f0 - e0h) / e0h * 100 if e0h else 0
    r1 = abs(f1 - e1h) / e1h * 100 if e1h else 0
    print(f"amt0: float {f0:.10f} vs exato {e0h:.10f} — erro {r0:.4f}%")
    print(f"amt1: float {f1:.6f} vs exato {e1h:.6f} — erro {r1:.4f}%")
    print(f"VALIDACAO lp_amounts: {'OK' if max(r0, r1) < 0.01 else 'FALHOU'}")

    # VALIDACAO 3: round-trip com composição REAL do hypervisor
    # o hypervisor = base + limit + saldos; então o fit de range único NÃO
    # deve bater perfeito — medimos o desvio pra calibrar a projeção de hedge
    print("\n=== fit de range único vs composição real do hypervisor ===")
    L_fit = liquidity_from_amounts(p_now, p_lower, p_upper, amt0, amt1)
    fa0, fa1 = lp_amounts(p_now, p_lower, p_upper, L_fit)
    v_real = amt0 * px_btc + amt1 * px_usdc
    v_fit = fa0 * px_btc + fa1 * px_usdc
    print(f"L_fit={L_fit:.4f}: fit ({fa0:.6f} cbBTC, {fa1:,.2f} USDC) vs real ({amt0:.6f}, {amt1:,.2f})")
    print(f"valor: fit ${v_fit:,.0f} vs real ${v_real:,.0f} — desvio {abs(v_fit-v_real)/v_real*100:.1f}%")
    frac0_real = amt0 * px_btc / v_real
    frac0_fit = fa0 * px_btc / v_fit if v_fit else 0
    print(f"fracao em cbBTC: real {frac0_real*100:.1f}% vs fit-range-unico {frac0_fit*100:.1f}%")

    # salva fixture pro report/backtest
    fixture = {**d, "p_lower": p_lower, "p_upper": p_upper, "p_now": p_now,
               "px_btc": px_btc, "px_usdc": px_usdc, "amt0": amt0, "amt1": amt1,
               "tvl_defillama": hits[0]["tvl"], "apy_defillama": hits[0]["apy"],
               "pool_id_defillama": pool_id, "hypervisor": addr,
               "frac0_real": frac0_real,
               "width_pct": (p_upper / p_lower - 1) * 100}
    out_path = Path(__file__).parent / "gamma_fixture.json"
    out_path.write_text(json.dumps(fixture, indent=1))
    print(f"\nfixture salvo em {out_path}")


asyncio.run(main())
