"""
Teste direto da evolução para diagnosticar erro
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


async def test_evolution():
    """Teste direto de evolução"""
    try:
        logger.info("=" * 80)
        logger.info("TESTE DIRETO DE EVOLUÇÃO")
        logger.info("=" * 80)

        # 1. Importar módulos
        logger.info("\n1. Importando módulos...")
        from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
        from database.market_data_cache import get_cached_data
        from datetime import datetime, timedelta
        logger.info("✓ Módulos importados")

        # 2. Buscar dados do cache
        logger.info("\n2. Buscando dados do cache...")
        end_time = datetime.now()
        start_time = end_time - timedelta(days=365)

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
        logger.info(f"  - Tipo de data: {type(data)}")
        logger.info(f"  - Keys: {data.keys() if isinstance(data, dict) else 'N/A'}")
        logger.info(f"  - Prices shape: {prices.shape if hasattr(prices, 'shape') else len(prices)}")

        # 3. Preparar dados para evolução
        logger.info("\n3. Preparando dados...")
        import numpy as np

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

        logger.info(f"✓ Data preparada: shape = {data_array.shape}")

        # 4. Criar config de evolução
        logger.info("\n4. Criando configuração...")
        config = EvolutionConfig(
            population_size=20,  # Small for quick test
            n_generations=5,     # Just 5 generations
            train_split=0.7,
            use_filters=False,   # Disable filters for now
            validate_best=False, # Disable validation for now
        )
        logger.info("✓ Config criada")

        # 5. Criar evolver
        logger.info("\n5. Criando evolver...")

        def progress_callback(gen, avg_fitness, max_fitness, test_fitness):
            logger.info(f"  Gen {gen}: avg={avg_fitness:.4f}, max={max_fitness:.4f}, test={test_fitness}")

        evolver = GeneticEvolver(config, on_generation=progress_callback)
        logger.info("✓ Evolver criado")

        # 6. Rodar evolução
        logger.info("\n6. Rodando evolução...")
        logger.info("  (Isso pode demorar 1-2 minutos...)")

        result = evolver.evolve(data_array, prices, timestamps)

        logger.info("\n✓ EVOLUÇÃO COMPLETA!")
        logger.info(f"  - Best Train Fitness: {result.best_train_fitness:.4f}")
        logger.info(f"  - Best Test Fitness: {result.best_test_fitness:.4f}")
        logger.info(f"  - Generation: {result.generation}")
        logger.info(f"  - Best Genome: {result.best_genome}")

        return True

    except Exception as e:
        logger.error(f"\n✗ ERRO: {str(e)}", exc_info=True)
        return False


if __name__ == "__main__":
    result = asyncio.run(test_evolution())
    if result:
        logger.info("\n" + "=" * 80)
        logger.info("✓ TESTE PASSOU - Evolução funciona!")
        logger.info("=" * 80)
    else:
        logger.error("\n" + "=" * 80)
        logger.error("✗ TESTE FALHOU - Revisar erros acima")
        logger.error("=" * 80)
