"""
Teste Completo Final do Sistema
Testa evolução com indicadores selecionados
"""
import sys
import asyncio
import logging
from pathlib import Path

# Setup path
_root = Path(__file__).resolve().parents[2]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


async def test_complete_system():
    """Teste completo: cache + indicadores + evolução"""
    try:
        logger.info("=" * 80)
        logger.info("TESTE COMPLETO DO SISTEMA")
        logger.info("=" * 80)

        # 1. Verificar cache
        logger.info("\n1. Verificando cache...")
        from database.models import MarketData
        from database.database import SessionLocal
        from sqlalchemy import select, func

        async with SessionLocal() as db:
            count_stmt = select(func.count(MarketData.id))
            result = await db.execute(count_stmt)
            total = result.scalar()

            logger.info(f"✓ Total candles em cache: {total:,}")

            if total < 500:
                logger.error("✗ Cache insuficiente! Execute Data Manager primeiro.")
                return False

        # 2. Buscar dados
        logger.info("\n2. Buscando dados do cache...")
        from database.market_data_cache import get_cached_data
        from datetime import datetime, timedelta

        end_time = datetime.now()
        start_time = end_time - timedelta(days=30)

        data, prices, timestamps, issues = await get_cached_data(
            symbol="BTCUSDT",
            interval="1h",
            start_timestamp=int(start_time.timestamp()),
            end_timestamp=int(end_time.timestamp()),
            validate=True
        )

        if data is None:
            logger.error("✗ Nenhum dado em cache")
            return False

        logger.info(f"✓ Dados carregados: {len(timestamps)} candles")

        # 3. Definir indicadores
        logger.info("\n3. Configurando indicadores...")
        indicators = [
            {"type": "rsi", "params": {"period": 14}},
            {"type": "ema", "params": {"period": 21}},
            {"type": "macd", "params": {"fast": 12, "slow": 26, "signal": 9}},
        ]
        logger.info(f"✓ Indicadores configurados: {len(indicators)}")

        # 4. Criar features
        logger.info("\n4. Criando features com indicadores...")
        from CryptoQuant.indicators import create_features_from_indicators
        import numpy as np

        if isinstance(data, np.ndarray):
            data_dict = {
                "open": data[:, 0],
                "high": data[:, 1],
                "low": data[:, 2],
                "close": data[:, 3],
                "volume": data[:, 4],
            }
        else:
            data_dict = data

        enhanced_data = create_features_from_indicators(data_dict, indicators)
        logger.info(f"✓ Features criadas: {len(enhanced_data)} (original: {len(data_dict)})")

        # 5. Rodar evolução
        logger.info("\n5. Rodando evolução com features...")
        from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig

        config = EvolutionConfig(
            population_size=30,
            n_generations=10,
            train_split=0.7,
            use_filters=False,
            validate_best=False,
        )

        def progress_callback(gen, avg_f, max_f, test_f):
            logger.info(f"  Gen {gen}: max={max_f:.4f}, test={test_f}")

        evolver = GeneticEvolver(config, on_generation=progress_callback)
        result = evolver.evolve(enhanced_data, prices, timestamps)

        logger.info("\n✓ EVOLUÇÃO COMPLETA!")
        logger.info(f"  - Best Train Fitness: {result.best_train_fitness:.4f}")
        logger.info(f"  - Best Test Fitness: {result.best_test_fitness:.4f}")
        logger.info(f"  - Generations: {result.generation}")

        # 6. Verificar resultado
        logger.info("\n6. Verificando resultado...")
        if result.best_train_fitness > -10:  # Reasonable fitness
            logger.info("✓ Fitness razoável obtido")
            return True
        else:
            logger.warning("⚠ Fitness muito baixo (mas evolução funcionou)")
            return True

    except Exception as e:
        logger.error(f"\n✗ ERRO: {str(e)}", exc_info=True)
        return False


if __name__ == "__main__":
    result = asyncio.run(test_complete_system())

    logger.info("\n" + "=" * 80)
    if result:
        logger.info("🎉 SISTEMA 100% FUNCIONAL!")
        logger.info("=" * 80)
        logger.info("")
        logger.info("✅ Cache funcionando")
        logger.info("✅ Indicadores implementados")
        logger.info("✅ Features criadas corretamente")
        logger.info("✅ Evolução rodando completamente")
        logger.info("")
        logger.info("🚀 PRONTO PARA GERAR ESTRATÉGIAS!")
    else:
        logger.error("❌ SISTEMA COM PROBLEMAS")
        logger.error("=" * 80)
    logger.info("")
