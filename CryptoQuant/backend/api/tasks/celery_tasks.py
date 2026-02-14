"""
Celery tasks para operações longas (evolução genética, etc.).

Por padrão, a API usa FastAPI BackgroundTasks. Este módulo permite
escalar a execução de tarefas pesadas usando Celery + Redis.
"""

import os
import sys
from pathlib import Path
from typing import Dict, Any

# Garante que o diretório PAI de `CryptoQuant/` esteja no sys.path
# Para este arquivo (backend/api/tasks/celery_tasks.py), parents[4] == "CryptoCrazy"
_root = Path(__file__).resolve().parents[4]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from celery import Celery


# Configure Celery
celery_app = Celery(
    "cryptoquant",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/0"),
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(bind=True, max_retries=3)
def run_evolution_task(self, task_id: str, config: Dict[str, Any]):
    """
    Celery task para evolução genética.

    Args:
        task_id: ID único da tarefa
        config: Configuração da evolução. Esperado:
            {
              "symbol": str,
              "interval": str,
              "days": int,
              "evolution_params": { ... argumentos de EvolutionConfig ... }
            }
    """
    try:
        from CryptoQuant.evolution import GeneticEvolver, EvolutionConfig
        from CryptoQuant.data_engine import BybitDataFetcher

        # Update state inicial
        self.update_state(
            state="PROGRESS",
            meta={"status": "Fetching data...", "progress": 0.0},
        )

        # Fetch data
        fetcher = BybitDataFetcher()
        data, prices, timestamps = fetcher.fetch_data_for_mining(
            symbol=config["symbol"],
            interval=config["interval"],
            days=config["days"],
        )

        # Cria configuração da evolução
        evolution_config = EvolutionConfig(**config["evolution_params"])

        # Callback para updates de progresso
        total_gens = max(1, evolution_config.n_generations)

        def progress_callback(
            gen: int, avg_fitness: float, max_fitness: float, test_fitness
        ):
            self.update_state(
                state="PROGRESS",
                meta={
                    "status": f"Generation {gen}",
                    "progress": float(gen) / float(total_gens),
                    "best_fitness": float(max_fitness),
                },
            )

        # Cria evolver com callback de geração
        evolver = GeneticEvolver(
            evolution_config,
            on_generation=progress_callback,
        )

        # Executa evolução
        result = evolver.evolve(data, prices, timestamps)

        return {
            "status": "completed",
            "result": {
                "best_train_fitness": result.best_train_fitness,
                "best_test_fitness": result.best_test_fitness,
                "generation": result.generation,
            },
        }

    except Exception as e:
        # Atualiza estado com falha para facilitar debugging no Flower
        self.update_state(
            state="FAILURE",
            meta={"error": str(e)},
        )
        raise

