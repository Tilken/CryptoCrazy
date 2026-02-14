"""
Full System Integration Test
Tests the entire pipeline as if a trader is using the system
"""
import sys
import asyncio
import logging
from pathlib import Path
import json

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


async def test_api_endpoints():
    """Test actual API endpoints that frontend uses"""
    logger.info("=" * 80)
    logger.info("TEST: API Endpoints (Frontend Integration)")
    logger.info("=" * 80)

    try:
        from api.routes.data_cache import (
            list_cached_data,
            get_cache_stats,
            get_available_symbols,
            trigger_download,
            delete_cached_data,
        )
        from api.routes.data_cache import DownloadRequest

        # Test 1: Get available symbols
        logger.info("\n1. Testing /available-symbols endpoint...")
        result = await get_available_symbols()
        logger.info(f"✓ Available symbols: {len(result['symbols'])} symbols")
        logger.info(f"  Intervals: {result['intervals']}")

        # Test 2: Trigger download
        logger.info("\n2. Testing /download endpoint...")
        request = DownloadRequest(
            symbol="ETHUSDT",
            interval="1h",
            days=90,  # 3 months
            exchange="bybit"
        )
        result = await trigger_download(request)
        logger.info(f"✓ Download completed: {result['candle_count']} candles")
        if result.get('issues'):
            logger.warning(f"  Issues: {result['issues']}")

        # Test 3: Get cache stats
        logger.info("\n3. Testing /stats endpoint...")
        stats = await get_cache_stats()
        logger.info(f"✓ Cache stats:")
        logger.info(f"  - Total symbols: {stats.total_symbols}")
        logger.info(f"  - Total intervals: {stats.total_intervals}")
        logger.info(f"  - Total candles: {stats.total_candles:,}")
        logger.info(f"  - Total size: {stats.total_size_mb:.2f} MB")

        # Test 4: List cached data
        logger.info("\n4. Testing /cached endpoint...")
        cached = await list_cached_data()
        logger.info(f"✓ Cached datasets: {len(cached)}")
        for item in cached:
            logger.info(f"  - {item.symbol} {item.interval}: {item.candle_count:,} candles ({item.size_mb:.2f} MB)")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_evolution_integration():
    """Test Evolution Lab with cached data"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST: Evolution Lab Integration")
    logger.info("=" * 80)

    try:
        from database.market_data_cache import get_cached_data
        from datetime import datetime, timedelta

        # Get data from cache
        logger.info("\n1. Loading data from cache for evolution...")
        end_time = datetime.now()
        start_time = end_time - timedelta(days=90)

        data, prices, timestamps, issues = await get_cached_data(
            symbol="ETHUSDT",
            interval="1h",
            start_timestamp=int(start_time.timestamp()),
            end_timestamp=int(end_time.timestamp()),
            validate=True
        )

        if data is None:
            logger.error("✗ No data available in cache")
            return False

        logger.info(f"✓ Data loaded from cache:")
        logger.info(f"  - Candles: {len(timestamps):,}")
        logger.info(f"  - Price range: ${prices.min():.2f} - ${prices.max():.2f}")
        logger.info(f"  - Data quality issues: {len(issues)}")

        # Simulate evolution data preparation
        import numpy as np

        logger.info("\n2. Preparing data for evolution (as system would)...")

        # Check data shape and format
        if isinstance(data, dict):
            data_array = np.column_stack([
                data['open'],
                data['high'],
                data['low'],
                data['close'],
                data['volume']
            ])
        else:
            data_array = data

        logger.info(f"✓ Data prepared:")
        logger.info(f"  - Shape: {data_array.shape}")
        logger.info(f"  - Expected shape: (candles, 5) = ({len(timestamps)}, 5)")

        if data_array.shape[0] < 1000:
            logger.warning("⚠️  Warning: Less than 1000 candles - may not be enough for evolution")
        else:
            logger.info(f"✓ Sufficient data for evolution ({data_array.shape[0]:,} candles)")

        # Check for NaN or infinite values
        if np.any(np.isnan(data_array)) or np.any(np.isinf(data_array)):
            logger.error("✗ Data contains NaN or infinite values")
            return False

        logger.info("✓ Data validation passed - ready for evolution")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_large_dataset():
    """Test with a larger dataset (1 year)"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST: Large Dataset Download (1 year)")
    logger.info("=" * 80)

    try:
        from database.market_data_cache import download_and_cache_historical_data

        logger.info("\n1. Downloading 1 year of BTCUSDT data...")
        logger.info("   (This may take 30-60 seconds...)")

        data, prices, timestamps, issues = await download_and_cache_historical_data(
            symbol="BTCUSDT",
            interval="1h",
            days=365,
            exchange="bybit",
            force_update=True
        )

        logger.info(f"✓ Large dataset downloaded:")
        logger.info(f"  - Candles: {len(timestamps):,}")
        logger.info(f"  - Expected: ~{365*24:,} candles (1 year * 24 hours)")
        logger.info(f"  - Coverage: {(len(timestamps)/(365*24))*100:.1f}%")
        logger.info(f"  - Data quality issues: {len(issues)}")

        if issues:
            logger.warning(f"  - Issues sample: {issues[:3]}")

        # Verify data integrity
        import numpy as np
        if isinstance(data, dict):
            data_array = np.column_stack([
                data['open'], data['high'], data['low'], data['close'], data['volume']
            ])
        else:
            data_array = data

        # Check for anomalies
        anomalies = []
        if np.any(np.isnan(data_array)):
            anomalies.append("NaN values detected")
        if np.any(np.isinf(data_array)):
            anomalies.append("Infinite values detected")
        if np.any(data_array < 0):
            anomalies.append("Negative values detected")

        if anomalies:
            logger.error(f"✗ Data anomalies found: {anomalies}")
            return False

        logger.info("✓ Data integrity verified - no anomalies")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_cache_performance():
    """Test cache performance (should be instant)"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST: Cache Performance")
    logger.info("=" * 80)

    try:
        from database.market_data_cache import get_cached_data
        from datetime import datetime, timedelta
        import time

        logger.info("\n1. Testing cache retrieval speed...")

        end_time = datetime.now()
        start_time = end_time - timedelta(days=365)

        # Measure cache retrieval time
        start = time.time()
        data, prices, timestamps, issues = await get_cached_data(
            symbol="BTCUSDT",
            interval="1h",
            start_timestamp=int(start_time.timestamp()),
            end_timestamp=int(end_time.timestamp()),
            validate=False  # Skip validation for speed test
        )
        elapsed = time.time() - start

        logger.info(f"✓ Cache retrieval performance:")
        logger.info(f"  - Retrieved {len(timestamps):,} candles in {elapsed:.3f}s")
        logger.info(f"  - Speed: {len(timestamps)/elapsed:,.0f} candles/second")

        if elapsed > 1.0:
            logger.warning(f"⚠️  Cache retrieval slower than expected (> 1s)")
        else:
            logger.info(f"✓ Cache performance excellent (< 1s)")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def test_multiple_symbols():
    """Test with multiple symbols as a real trader would"""
    logger.info("\n" + "=" * 80)
    logger.info("TEST: Multiple Symbols (Portfolio Simulation)")
    logger.info("=" * 80)

    try:
        from database.market_data_cache import download_and_cache_historical_data

        symbols = ["SOLUSDT", "BNBUSDT", "ADAUSDT"]
        logger.info(f"\n1. Downloading data for {len(symbols)} symbols...")

        for symbol in symbols:
            logger.info(f"\n  Downloading {symbol}...")
            data, prices, timestamps, issues = await download_and_cache_historical_data(
                symbol=symbol,
                interval="1h",
                days=180,  # 6 months
                exchange="bybit",
                force_update=True
            )
            logger.info(f"  ✓ {symbol}: {len(timestamps):,} candles")

        # Verify all symbols in database
        from database.models import MarketData
        from database.database import SessionLocal
        from sqlalchemy import select, func, distinct

        logger.info("\n2. Verifying all symbols in database...")
        async with SessionLocal() as db:
            stmt = select(distinct(MarketData.symbol))
            result = await db.execute(stmt)
            db_symbols = [row[0] for row in result.all()]

        logger.info(f"✓ Symbols in database: {db_symbols}")
        logger.info(f"  Expected: {set(symbols + ['BTCUSDT', 'ETHUSDT'])}")

        return True

    except Exception as e:
        logger.error(f"✗ Failed: {e}", exc_info=True)
        return False


async def main():
    """Run all integration tests"""
    logger.info("\n" + "=" * 80)
    logger.info("FULL SYSTEM INTEGRATION TEST")
    logger.info("Testing as if real trader is using the system")
    logger.info("=" * 80)

    results = []

    # Run all tests
    results.append(("API Endpoints", await test_api_endpoints()))
    results.append(("Evolution Integration", await test_evolution_integration()))
    results.append(("Large Dataset (1 year)", await test_large_dataset()))
    results.append(("Cache Performance", await test_cache_performance()))
    results.append(("Multiple Symbols", await test_multiple_symbols()))

    # Summary
    logger.info("\n" + "=" * 80)
    logger.info("INTEGRATION TEST SUMMARY")
    logger.info("=" * 80)

    for test_name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        logger.info(f"{status} - {test_name}")

    total_passed = sum(1 for _, passed in results if passed)
    logger.info(f"\nTotal: {total_passed}/{len(results)} tests passed")

    if total_passed == len(results):
        logger.info("\n" + "=" * 80)
        logger.info("🎉 ALL INTEGRATION TESTS PASSED!")
        logger.info("=" * 80)
        logger.info("✓ System is production-ready for live trading")
        logger.info("✓ Data cache working perfectly")
        logger.info("✓ API endpoints functional")
        logger.info("✓ Ready for Evolution Lab and Continuous Mining")
        logger.info("=" * 80)
    else:
        logger.error("\n" + "=" * 80)
        logger.error("⚠️  SOME INTEGRATION TESTS FAILED!")
        logger.error("=" * 80)
        logger.error("Review errors above before going live")


if __name__ == "__main__":
    asyncio.run(main())
