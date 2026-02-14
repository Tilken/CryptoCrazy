"""
Strategy Log - Registro detalhado de estratégias para análise e melhoria

Escreve eventos em JSON Lines (uma linha JSON por evento) para:
- Análise de rejeições (onde e por quê as estratégias falham)
- Auditoria de estratégias aprovadas (tree, métricas, contexto)
- Ajuste de hiperparâmetros e filtros
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional
import threading


def _to_serializable(obj: Any) -> Any:
    """Converte valores para tipos serializáveis em JSON."""
    if obj is None:
        return None
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {k: _to_serializable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_serializable(x) for x in obj]
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "__dict__"):
        return _to_serializable({k: v for k, v in obj.__dict__.items() if not k.startswith("_")})
    try:
        return float(obj)
    except (TypeError, ValueError):
        return str(obj)


class StrategyLogger:
    """
    Logger de eventos de mineração: início de run, rejeições e estratégias salvas.
    Um arquivo por sessão (strategy_log_YYYYMMDD_HHMMSS.jsonl) ou append em strategy_log.jsonl.
    """

    def __init__(self, log_dir: str, append: bool = True, filename: Optional[str] = None):
        """
        Args:
            log_dir: Diretório do databank (ex: data/databank). Será convertido em path absoluto.
            append: Se True, usa strategy_log.jsonl e adiciona eventos. Se False, cria arquivo com timestamp.
            filename: Nome fixo do arquivo (ex: strategy_log.jsonl). Se None e append=True, usa strategy_log.jsonl.
        """
        self.log_dir = Path(log_dir).resolve()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.append = append
        if filename:
            self.log_path = self.log_dir / filename
        elif append:
            self.log_path = self.log_dir / "strategy_log.jsonl"
        else:
            self.log_path = self.log_dir / f"strategy_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        self._lock = threading.Lock()

    def _write_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        payload["event"] = event_type
        payload["ts"] = datetime.now().isoformat()
        line = json.dumps(_to_serializable(payload), ensure_ascii=False) + "\n"
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line)

    def log_run_start(
        self,
        attempt_id: int,
        config: Dict[str, Any],
        n_candles: int,
        source_timeframe: str = "1h",
        symbol: Optional[str] = None,
    ) -> None:
        """Registra início de uma tentativa de mineração."""
        self._write_event("run_start", {
            "attempt_id": attempt_id,
            "config": config,
            "data": {
                "n_candles": n_candles,
                "source_timeframe": source_timeframe,
                "symbol": symbol,
            },
        })

    def log_rejection(
        self,
        attempt_id: int,
        stage: str,
        reason: str,
        generation: Optional[int] = None,
        train_fitness: Optional[float] = None,
        test_fitness: Optional[float] = None,
        metrics: Optional[Dict[str, Any]] = None,
        monte_carlo: Optional[Dict[str, Any]] = None,
        validation: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Registra rejeição em um estágio do funil (IS, OOS, MC, validation, multi_tf)."""
        payload = {
            "attempt_id": attempt_id,
            "stage": stage,
            "reason": reason,
            "generation": generation,
            "train_fitness": train_fitness,
            "test_fitness": test_fitness,
            "metrics": metrics or {},
            "monte_carlo": monte_carlo,
            "validation": validation,
        }
        self._write_event("rejection", payload)

    def log_strategy_saved(
        self,
        strategy_id: str,
        attempt_id: int,
        tree_repr: str,
        metrics: Dict[str, Any],
        generation: Optional[int] = None,
        n_candles: int = 0,
        source_timeframe: str = "1h",
        symbol: Optional[str] = None,
        config_snapshot: Optional[Dict[str, Any]] = None,
        validation_results: Optional[Dict[str, Any]] = None,
        monte_carlo_results: Optional[Dict[str, Any]] = None,
        filter_results: Optional[list] = None,
    ) -> None:
        """Registra estratégia aprovada e salva no databank."""
        self._write_event("strategy_saved", {
            "strategy_id": strategy_id,
            "attempt_id": attempt_id,
            "tree_repr": tree_repr,
            "metrics": metrics,
            "generation": generation,
            "data": {
                "n_candles": n_candles,
                "source_timeframe": source_timeframe,
                "symbol": symbol,
            },
            "config_snapshot": config_snapshot or {},
            "validation_results": validation_results,
            "monte_carlo_results": monte_carlo_results,
            "filter_results": filter_results,
        })
