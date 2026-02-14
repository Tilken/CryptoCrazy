"""
defi_llama_loader.py - Carregador de dados DeFi Llama para pool Uniswap V3 USDC/WETH (0.05%) Arbitrum.

Engenharia de Dados DeFi
- GET yields.llama.fi/pools → filtrar pool Arbitrum + uniswap-v3 + USDC + WETH (0.05%)
- GET yields.llama.fi/chart/{poolUUID} → histórico TVL e APY
- Deriva Volume estimado: (APY_Base / Fee_Tier) * TVL / 365
- Output: defi_llama_pool_data.csv + gráfico TVL vs Volume
"""

from pathlib import Path
from datetime import datetime
import json
import urllib.request
import urllib.error

import pandas as pd
import matplotlib.pyplot as plt


DEFI_DIR = Path(__file__).resolve().parent
POOLS_URL = "https://yields.llama.fi/pools"
CHART_URL_TEMPLATE = "https://yields.llama.fi/chart/{}"
OUTPUT_CSV = DEFI_DIR / "defi_llama_pool_data.csv"
FEE_TIER = 0.0005  # 0.05%
DAYS_PER_YEAR = 365

# Arbitrum: endereços conhecidos (lowercase para comparação)
ARB_USDC_NATIVE = "0xaf88d065e77c8cc2239327c5edb3a432268e5831"
ARB_USDC_BRIDGED = "0xff970a61a04b1ca14834a43f5de4533ebddb5cc8"
ARB_WETH = "0x82af49447d8a07e3bd95bd0d56f35241523fab1"


def _fetch_json(url: str) -> dict:
    """Faz GET na URL e retorna o JSON parseado."""
    req = urllib.request.Request(url, headers={"User-Agent": "DefiLoader/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _symbol_has_usdc_and_weth(symbol: str) -> bool:
    """True se symbol contém USDC e (WETH ou ETH)."""
    s = (symbol or "").upper()
    return "USDC" in s and ("WETH" in s or "ETH" in s)


def _underlying_tokens_match_arbitrum(tokens: list | None) -> bool:
    """True se underlyingTokens contém USDC e WETH da Arbitrum (ou par com 2 tokens)."""
    if not tokens or len(tokens) < 2:
        return False
    low = [str(t).lower().strip() for t in tokens if t is not None]
    has_usdc = any(
        "af88d065e77c8cc2239327c5edb3a432268e5831" in t or "ff970a61a04b1ca14834a43f5de4533ebddb5cc8" in t
        for t in low
    )
    has_weth = any("82af49447d8a07e3bd95bd0d56f35241523fab1" in t for t in low)
    if has_usdc and has_weth:
        return True
    return len(low) >= 2


def _pool_meta_is_005(pool_meta: str | None) -> bool:
    """True se poolMeta indica fee 0.05%."""
    if not pool_meta:
        return False
    return "0.05" in str(pool_meta)


def find_uniswap_v3_usdc_weth_arbitrum_pool() -> str:
    """
    Identifica a pool Uniswap V3 USDC/WETH 0.05% na Arbitrum.
    Retorna o UUID (campo 'pool') da pool.
    """
    data = _fetch_json(POOLS_URL)
    if data.get("status") != "success":
        raise RuntimeError("yields.llama.fi/pools retornou status != success")
    pools = data.get("data") or []

    for p in pools:
        if p.get("chain") != "Arbitrum":
            continue
        if p.get("project") != "uniswap-v3":
            continue
        if not _symbol_has_usdc_and_weth(p.get("symbol") or ""):
            continue
        if not _pool_meta_is_005(p.get("poolMeta")):
            continue
        if not _underlying_tokens_match_arbitrum(p.get("underlyingTokens")):
            continue
        pool_id = p.get("pool")
        if pool_id:
            return pool_id

    # Fallback: mesmo critério mas sem exigir poolMeta 0.05% se só houver uma USDC/WETH
    for p in pools:
        if p.get("chain") != "Arbitrum" or p.get("project") != "uniswap-v3":
            continue
        if not _symbol_has_usdc_and_weth(p.get("symbol") or ""):
            continue
        if not _underlying_tokens_match_arbitrum(p.get("underlyingTokens")):
            continue
        pool_id = p.get("pool")
        if pool_id:
            return pool_id

    raise ValueError(
        "Pool Uniswap V3 USDC/WETH (0.05%) Arbitrum não encontrada em yields.llama.fi/pools"
    )


def fetch_chart_data(pool_uuid: str) -> list[dict]:
    """Baixa histórico da pool: lista de { timestamp, tvlUsd, apy, apyBase? }."""
    url = CHART_URL_TEMPLATE.format(pool_uuid)
    data = _fetch_json(url)
    return data.get("data") or []


def apy_to_decimal(apy_val) -> float:
    """Converte APY da API (e.g. 5 para 5%) para decimal (0.05)."""
    if apy_val is None or (isinstance(apy_val, float) and (apy_val != apy_val)):
        return 0.0
    v = float(apy_val)
    if v > 1.5:  # provavelmente já em % (ex: 5.2)
        return v / 100.0
    return v


def derive_volume_usd(tvl_usd: float, apy_decimal: float, fee_tier: float = FEE_TIER) -> float:
    """
    Volume estimado (USD) por dia.
    Fórmula reversa: APY_base ≈ (Volume_annual * Fee_Tier) / TVL
    => Volume_annual = APY_base * TVL / Fee_Tier
    => Volume_daily = Volume_annual / 365
    """
    if tvl_usd <= 0 or fee_tier <= 0:
        return 0.0
    volume_annual = apy_decimal * tvl_usd / fee_tier
    return volume_annual / DAYS_PER_YEAR


def build_dataframe(chart_data: list[dict]) -> pd.DataFrame:
    """Constrói DataFrame com Date, TVL_USD, Estimated_Volume_USD, APY."""
    rows = []
    for point in chart_data:
        ts = point.get("timestamp")
        tvl = point.get("tvlUsd")
        apy_raw = point.get("apyBase") if point.get("apyBase") is not None else point.get("apy")
        if ts is None:
            continue
        try:
            if isinstance(ts, str) and ("T" in ts or "-" in ts):
                date = pd.to_datetime(ts).strftime("%Y-%m-%d")
            else:
                ts_int = int(ts)
                if ts_int < 1e12:
                    ts_int *= 1000
                date = datetime.utcfromtimestamp(ts_int / 1000.0).strftime("%Y-%m-%d")
        except Exception:
            date = str(ts)[:10] if isinstance(ts, str) else str(ts)
        tvl_f = float(tvl) if tvl is not None else 0.0
        apy_dec = apy_to_decimal(apy_raw)
        vol = derive_volume_usd(tvl_f, apy_dec)
        rows.append(
            {
                "Date": date,
                "TVL_USD": tvl_f,
                "Estimated_Volume_USD": vol,
                "APY": apy_dec * 100.0,
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df.sort_values("Date").drop_duplicates(subset=["Date"], keep="last").reset_index(drop=True)
    return df


def save_csv(df: pd.DataFrame) -> None:
    """Salva CSV na pasta Defi."""
    df.to_csv(OUTPUT_CSV, index=False)
    print(f"CSV salvo: {OUTPUT_CSV} ({len(df)} linhas)")


def plot_tvl_vs_volume(df: pd.DataFrame) -> None:
    """Gráfico TVL e Volume ao longo do tempo; verificação de sanidade (Volume não >> TVL)."""
    if df.empty or "Date" not in df.columns:
        print("Sem dados para plotar.")
        return
    fig, ax1 = plt.subplots(figsize=(12, 6))
    dates = pd.to_datetime(df["Date"])
    ax1.plot(dates, df["TVL_USD"], color="blue", linewidth=0.8, alpha=0.9, label="TVL (USD)")
    ax1.set_xlabel("Data")
    ax1.set_ylabel("TVL (USD)", color="blue")
    ax1.tick_params(axis="y", labelcolor="blue")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="upper left")

    ax2 = ax1.twinx()
    ax2.plot(dates, df["Estimated_Volume_USD"], color="orange", linewidth=0.8, alpha=0.9, label="Volume estimado (USD/dia)")
    ax2.set_ylabel("Volume estimado (USD/dia)", color="orange")
    ax2.tick_params(axis="y", labelcolor="orange")
    ax2.legend(loc="upper right")

    plt.title("Uniswap V3 USDC/WETH 0.05% Arbitrum | TVL e Volume estimado (DeFi Llama)")
    fig.tight_layout()
    out_path = DEFI_DIR / "defi_llama_tvl_volume.png"
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Gráfico salvo: {out_path}")

    # Sanidade: Volume não deve ser consistentemente > 100x TVL
    if "TVL_USD" in df.columns and "Estimated_Volume_USD" in df.columns:
        df_valid = df[(df["TVL_USD"] > 0)]
        if not df_valid.empty:
            ratio = (df_valid["Estimated_Volume_USD"] / df_valid["TVL_USD"]).replace([float("inf"), -float("inf")], 0)
            if (ratio > 100).any():
                print("  [Aviso] Alguns dias com Volume estimado > 100x TVL; revisar APY/Fee_Tier se necessário.")
            else:
                print("  Verificação: Volume estimado não excede 100x TVL de forma consistente.")


def main() -> None:
    print("DeFi Llama Loader | Uniswap V3 USDC/WETH 0.05% Arbitrum\n")
    print("1. Buscando pool em yields.llama.fi/pools ...")
    pool_uuid = find_uniswap_v3_usdc_weth_arbitrum_pool()
    print(f"   Pool UUID: {pool_uuid}")

    print("2. Baixando histórico (chart)...")
    chart_data = fetch_chart_data(pool_uuid)
    print(f"   Pontos obtidos: {len(chart_data)}")

    if not chart_data:
        print("Nenhum dado no chart. Abortando.")
        return

    print("3. Enriquecendo (derivando Volume a partir de APY e TVL)...")
    df = build_dataframe(chart_data)
    print(f"   Registros: {len(df)}")

    print("4. Salvando CSV...")
    save_csv(df)

    print("5. Gerando gráfico TVL vs Volume...")
    plot_tvl_vs_volume(df)

    print("\nConcluído.")


if __name__ == "__main__":
    main()
