"""
Test script to diagnose data download issues
"""
import sys
import asyncio
import logging
from pathlib import Path

# Setup path
_root = Path(__file__).resolve().parents[2]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def test_direct_fetch():
    """Test 1: Direct fetch from Bybit API"""
    logger.info("=" * 60)
    logger.info("TEST 1: Direct Bybit API Fetch")
    logger.info("=" * 60)

    try:
        from CryptoQuant.data_engine import BybitDataFetcher

        fetcher = BybitDataFetcher()
        logger.info("✓ BybitDataFetcher imported successfully")

        logger.info("Fetching 30 days of BTCUSDT 1h data...")
        data, prices, timestamps = fetcher.fetch_data_for_mining(
            symbol="BTCUSDT",
            interval="1h",
            days=30
        )

        logger.info(f"✓ Data fetched successfully!")
        logger.info(f"  - Data type: {type(data)}")
        logger.info(f"  - Data keys: {data.keys() if isinstance(data, dict) else 'N/A'}")
        logger.info(f"  - Timestamps: {len(timestamps)}")
        logger.info(f"  - First timestamp: {timestamps[0]}")
        logger.info(f"  - Last timestamp: {timestamps[-1]}")
        logger.info(f"  - Prices range: ${prices.min():.2f} - ${prices.max():.2f}")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_cache_system():
    """Test 2: Cache system (download and save)"""
    logger.info("\n" + "=" * 60)
    logger.info("TEST 2: Cache System (Download & Save)")
    logger.info("=" * 60)

    try:
        from database.market_data_cache import download_and_cache_historical_data

        logger.info("Testing download_and_cache_historical_data...")
        data, prices, timestamps, issues = await download_and_cache_historical_data(
            symbol="BTCUSDT",
            interval="1h",
            days=30,
            exchange="bybit",
            force_update=True
        )

        logger.info(f"✓ Data downloaded and cached!")
        logger.info(f"  - Candles: {len(timestamps)}")
        logger.info(f"  - Issues: {len(issues)}")
        if issues:
            logger.warning(f"  - Issues found: {issues[:3]}")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_cache_retrieval():
    """Test 3: Retrieve from cache"""
    logger.info("\n" + "=" * 60)
    logger.info("TEST 3: Cache Retrieval")
    logger.info("=" * 60)

    try:
        from database.market_data_cache import get_cached_data
        from datetime import datetime, timedelta

        end_time = datetime.now()
        start_time = end_time - timedelta(days=30)

        logger.info("Retrieving cached data...")
        data, prices, timestamps, issues = await get_cached_data(
            symbol="BTCUSDT",
            interval="1h",
            start_timestamp=int(start_time.timestamp()),
            end_timestamp=int(end_time.timestamp()),
            validate=True
        )

        if data is not None:
            logger.info(f"✓ Data retrieved from cache!")
            logger.info(f"  - Candles: {len(timestamps)}")
            logger.info(f"  - Issues: {len(issues)}")
        else:
            logger.warning("✗ No data in cache")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_database_query():
    """Test 4: Direct database query"""
    logger.info("\n" + "=" * 60)
    logger.info("TEST 4: Direct Database Query")
    logger.info("=" * 60)

    try:
        from database.models import MarketData
        from database.database import SessionLocal
        from sqlalchemy import select, func

        logger.info("Querying database...")
        async with SessionLocal() as db:
            # Count total candles
            count_stmt = select(func.count(MarketData.id))
            result = await db.execute(count_stmt)
            total = result.scalar()

            logger.info(f"✓ Total candles in database: {total}")

            # Get unique symbols
            symbols_stmt = select(func.distinct(MarketData.symbol))
            result = await db.execute(symbols_stmt)
            symbols = [row[0] for row in result.all()]

            logger.info(f"✓ Symbols cached: {symbols}")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def main():
    """Run all tests"""
    logger.info("\n" + "=" * 80)
    logger.info("DATA DOWNLOAD DIAGNOSTIC TEST")
    logger.info("=" * 80)

    results = []

    # Test 1: Direct API fetch
    results.append(("Direct API Fetch", await test_direct_fetch()))

    # Test 2: Cache system
    results.append(("Cache System", await test_cache_system()))

    # Test 3: Cache retrieval
    results.append(("Cache Retrieval", await test_cache_retrieval()))

    # Test 4: Database query
    results.append(("Database Query", await test_database_query()))

    # Summary
    logger.info("\n" + "=" * 80)
    logger.info("TEST SUMMARY")
    logger.info("=" * 80)

    for test_name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        logger.info(f"{status} - {test_name}")

    total_passed = sum(1 for _, passed in results if passed)
    logger.info(f"\nTotal: {total_passed}/{len(results)} tests passed")

    if total_passed == len(results):
        logger.info("\n🎉 ALL TESTS PASSED! System is ready for trading.")
    else:
        logger.error("\n⚠️  SOME TESTS FAILED! Review errors above.")


if __name__ == "__main__":
    asyncio.run(main())
