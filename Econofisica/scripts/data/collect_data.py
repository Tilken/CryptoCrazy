"""
Econofisica Data Collector — baixa dados historicos 5m para todos os simbolos pinados.

Uso:
    python collect_data.py                  # Todos os simbolos, 730 dias (2 anos)
    python collect_data.py --days 90        # Todos os simbolos, 90 dias
    python collect_data.py --symbols BTCUSDT ETHUSDT  # Simbolos especificos
    python collect_data.py --symbols BTCUSDT --days 365
"""
import asyncio
import argparse
import sys
import os
import time
import logging

# Ensure project root is in PYTHONPATH (script lives at scripts/data/)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("collector")


async def get_pinned_symbols() -> list[str]:
    """Busca simbolos pinados do banco de dados."""
    from sqlalchemy import select
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import PinnedSymbolModel

    try:
        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(PinnedSymbolModel.symbol).where(
                    PinnedSymbolModel.is_active == True
                )
            )
            symbols = [row[0] for row in r.fetchall()]
            return symbols
    except Exception as e:
        logger.warning(f"Erro ao buscar simbolos pinados: {e}")
        return []


async def get_cache_status(symbol: str) -> dict:
    """Retorna status do cache para um simbolo."""
    from backend.core.data.central import central_status
    return await central_status(symbol)


async def download_symbol(symbol: str, days: int) -> dict:
    """Baixa dados 5m para um simbolo."""
    from backend.core.data.central import download_base_5m
    return await download_base_5m(symbol, days)


async def download_oi(symbol: str, days: int) -> dict:
    """Baixa Open Interest 5m para um simbolo."""
    from backend.core.data.central import download_oi_5m
    return await download_oi_5m(symbol, days)


async def get_oi_status(symbol: str) -> int:
    """Retorna quantos registros OI temos no cache."""
    from sqlalchemy import select, func
    from backend.database.db import AsyncSessionLocal
    from backend.database.models import OpenInterestModel

    try:
        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(func.count(OpenInterestModel.id)).where(
                    OpenInterestModel.symbol == symbol.upper()
                )
            )
            return r.scalar() or 0
    except Exception:
        return 0


async def main():
    parser = argparse.ArgumentParser(description="Econofisica Data Collector")
    parser.add_argument("--days", type=int, default=730, help="Dias de historico (default: 730 = 2 anos)")
    parser.add_argument("--symbols", nargs="+", help="Simbolos especificos (default: todos os pinados)")
    parser.add_argument("--skip-existing", action="store_true", help="Pular simbolos que ja tem dados suficientes")
    parser.add_argument("--no-oi", action="store_true", help="Nao baixar Open Interest (default: baixa OI)")
    args = parser.parse_args()

    print("=" * 60)
    print("  Econofisica — Data Collector")
    print("=" * 60)
    print()

    # Determina simbolos
    if args.symbols:
        symbols = [s.upper() for s in args.symbols]
        print(f"  Simbolos: {', '.join(symbols)} (manual)")
    else:
        symbols = await get_pinned_symbols()
        if not symbols:
            # Fallback: simbolos default
            symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
            print(f"  Nenhum simbolo pinado. Usando default: {', '.join(symbols)}")
        else:
            print(f"  Simbolos pinados: {', '.join(symbols)}")

    print(f"  Dias de historico: {args.days}")
    print(f"  Candles esperados por simbolo: ~{args.days * 288:,}")
    print()

    # Check status de cada um
    target_candles = args.days * 288  # 288 candles de 5m por dia
    to_download = []

    for s in symbols:
        status = await get_cache_status(s)
        current = status.get("total_candles_5m", 0)
        days_approx = status.get("days_approx", 0)

        if args.skip_existing and current >= target_candles * 0.9:
            print(f"  [{s}] {current:,} candles ({days_approx} dias) — OK, pulando")
        else:
            pct = round(current / max(target_candles, 1) * 100) if current else 0
            print(f"  [{s}] {current:,} candles ({days_approx} dias) — {pct}% do alvo")
            to_download.append(s)

    if not to_download:
        print("\n  Todos os simbolos ja tem dados suficientes!")
        return

    print(f"\n  Baixando {len(to_download)} simbolo(s)...")
    print("-" * 60)

    total_start = time.time()
    results = {}

    for i, symbol in enumerate(to_download, 1):
        print(f"\n  [{i}/{len(to_download)}] {symbol} — baixando {args.days} dias de 5m...")
        start = time.time()

        try:
            result = await download_symbol(symbol, args.days)
            elapsed = time.time() - start
            downloaded = result.get("downloaded", 0)
            total_db = result.get("total_in_db", 0)
            results[symbol] = {"ok": True, "downloaded": downloaded, "total": total_db, "time": elapsed}
            print(f"    OK: {downloaded:,} candles baixados ({total_db:,} no DB) em {elapsed:.0f}s")
        except Exception as e:
            elapsed = time.time() - start
            results[symbol] = {"ok": False, "error": str(e), "time": elapsed}
            print(f"    ERRO: {e} ({elapsed:.0f}s)")

        # Open Interest
        if not args.no_oi:
            try:
                oi_start = time.time()
                oi_result = await download_oi(symbol, args.days)
                oi_elapsed = time.time() - oi_start
                oi_dl = oi_result.get("downloaded", 0)
                oi_total = oi_result.get("total_in_db", 0)
                results[symbol]["oi_downloaded"] = oi_dl
                results[symbol]["oi_total"] = oi_total
                print(f"    OI: {oi_dl:,} registros baixados ({oi_total:,} no DB) em {oi_elapsed:.0f}s")
            except Exception as e:
                print(f"    OI ERRO: {e} (continuando)")

    # Resumo
    total_elapsed = time.time() - total_start
    print("\n" + "=" * 60)
    print("  RESUMO")
    print("=" * 60)
    ok = sum(1 for r in results.values() if r["ok"])
    fail = len(results) - ok
    total_candles = sum(r.get("downloaded", 0) for r in results.values())
    print(f"  Sucesso: {ok}/{len(results)}")
    if fail > 0:
        print(f"  Falhas: {fail}")
        for s, r in results.items():
            if not r["ok"]:
                print(f"    {s}: {r['error']}")
    print(f"  Total candles baixados: {total_candles:,}")
    print(f"  Tempo total: {total_elapsed:.0f}s ({total_elapsed/60:.1f} min)")
    print()


if __name__ == "__main__":
    asyncio.run(main())
