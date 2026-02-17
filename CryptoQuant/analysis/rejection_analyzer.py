"""
ML Analysis for Strategy Rejection Patterns
Analisa padrões em estratégias rejeitadas para melhorar taxa de aprovação
"""

import numpy as np
import pandas as pd
from typing import Dict, List, Any, Tuple
import logging
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class RejectionReason:
    """Razão de rejeição de uma estratégia"""
    strategy_id: str
    timestamp: datetime
    reason_type: str  # 'fitness', 'sharpe', 'trades', 'drawdown', 'validation', 'monte_carlo'
    reason_detail: str
    metrics: Dict[str, float]
    genome_features: Dict[str, Any]


def _default_rejection_log_dir() -> Path:
    """Diretório fixo para log de rejeições: CryptoQuant/logs/rejections (independente do cwd)."""
    # rejection_analyzer.py está em CryptoQuant/analysis/rejection_analyzer.py
    base = Path(__file__).resolve().parent.parent  # CryptoQuant
    return base / "logs" / "rejections"


class RejectionAnalyzer:
    """
    Analisa padrões em estratégias rejeitadas usando ML.
    Arquivos de log: CryptoQuant/logs/rejections/rejections_YYYYMMDD.jsonl
    """

    def __init__(self, log_dir: str = None):
        self.log_dir = Path(log_dir) if log_dir else _default_rejection_log_dir()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.rejections: List[RejectionReason] = []
        self.load_history()
        logger.info(f"Rejection log directory: {self.log_dir.absolute()}")

    def log_rejection(
        self,
        strategy_id: str,
        reason_type: str,
        reason_detail: str,
        metrics: Dict[str, float],
        genome_features: Dict[str, Any] = None
    ):
        """
        Registra uma rejeição para análise futura

        Args:
            strategy_id: ID único da estratégia
            reason_type: Tipo de rejeição (fitness, sharpe, trades, etc.)
            reason_detail: Detalhes específicos
            metrics: Métricas da estratégia (fitness, sharpe, trades, etc.)
            genome_features: Features do genome (operadores usados, profundidade, etc.)
        """
        rejection = RejectionReason(
            strategy_id=strategy_id,
            timestamp=datetime.now(),
            reason_type=reason_type,
            reason_detail=reason_detail,
            metrics=metrics,
            genome_features=genome_features or {}
        )

        self.rejections.append(rejection)

        # Save to file
        self._save_rejection(rejection)

        logger.info(f"Rejection logged: {reason_type} - {reason_detail}")

    def _save_rejection(self, rejection: RejectionReason):
        """Salva rejeição em arquivo JSON"""
        filename = self.log_dir / f"rejections_{datetime.now().strftime('%Y%m%d')}.jsonl"

        with open(filename, 'a') as f:
            data = {
                'strategy_id': rejection.strategy_id,
                'timestamp': rejection.timestamp.isoformat(),
                'reason_type': rejection.reason_type,
                'reason_detail': rejection.reason_detail,
                'metrics': rejection.metrics,
                'genome_features': rejection.genome_features,
            }
            f.write(json.dumps(data) + '\n')

    def load_history(self, days: int = 30):
        """Carrega histórico de rejeições dos últimos N dias"""
        self.rejections = []

        for file in self.log_dir.glob("rejections_*.jsonl"):
            try:
                with open(file, 'r') as f:
                    for line in f:
                        data = json.loads(line)
                        rejection = RejectionReason(
                            strategy_id=data['strategy_id'],
                            timestamp=datetime.fromisoformat(data['timestamp']),
                            reason_type=data['reason_type'],
                            reason_detail=data['reason_detail'],
                            metrics=data['metrics'],
                            genome_features=data.get('genome_features', {})
                        )
                        self.rejections.append(rejection)
            except Exception as e:
                logger.error(f"Error loading {file}: {e}")

        logger.info(f"Loaded {len(self.rejections)} rejection records")

    def analyze_patterns(self) -> Dict[str, Any]:
        """
        Analisa padrões nas rejeições

        Returns:
            Dict com análises e recomendações
        """
        if not self.rejections:
            return {
                'total_rejections': 0,
                'message': 'Nenhuma rejeição registrada'
            }

        df = self._to_dataframe()

        analysis = {
            'total_rejections': len(df),
            'period': {
                'start': df['timestamp'].min().isoformat(),
                'end': df['timestamp'].max().isoformat(),
            },
            'rejection_types': self._analyze_rejection_types(df),
            'metric_thresholds': self._analyze_metric_thresholds(df),
            'recommendations': self._generate_recommendations(df),
            'common_patterns': self._find_common_patterns(df),
        }

        return analysis

    def _to_dataframe(self) -> pd.DataFrame:
        """Converte rejeições para DataFrame"""
        data = []
        for r in self.rejections:
            row = {
                'strategy_id': r.strategy_id,
                'timestamp': r.timestamp,
                'reason_type': r.reason_type,
                'reason_detail': r.reason_detail,
            }
            # Add metrics as columns
            for key, value in r.metrics.items():
                row[f'metric_{key}'] = value

            # Add genome features
            for key, value in r.genome_features.items():
                row[f'genome_{key}'] = value

            data.append(row)

        return pd.DataFrame(data)

    def _analyze_rejection_types(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Analisa distribuição de tipos de rejeição"""
        type_counts = df['reason_type'].value_counts()
        total = len(df)

        return {
            'distribution': {
                reason: {
                    'count': int(count),
                    'percentage': round((count / total) * 100, 2)
                }
                for reason, count in type_counts.items()
            },
            'most_common': type_counts.index[0] if len(type_counts) > 0 else None,
        }

    def _analyze_metric_thresholds(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Analisa thresholds que causam mais rejeições"""
        metric_cols = [col for col in df.columns if col.startswith('metric_')]

        thresholds = {}
        for col in metric_cols:
            metric_name = col.replace('metric_', '')
            values = df[col].dropna()

            if len(values) > 0:
                thresholds[metric_name] = {
                    'mean': round(float(values.mean()), 4),
                    'median': round(float(values.median()), 4),
                    'std': round(float(values.std()), 4),
                    'min': round(float(values.min()), 4),
                    'max': round(float(values.max()), 4),
                    'q25': round(float(values.quantile(0.25)), 4),
                    'q75': round(float(values.quantile(0.75)), 4),
                }

        return thresholds

    def _find_common_patterns(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Identifica padrões comuns em rejeições"""
        patterns = []

        # Pattern 1: Sharpe ratio muito baixo
        if 'metric_sharpe_ratio' in df.columns:
            sharpe_rejections = df[df['reason_type'] == 'sharpe']
            if len(sharpe_rejections) > 0:
                avg_sharpe = sharpe_rejections['metric_sharpe_ratio'].mean()
                patterns.append({
                    'pattern': 'low_sharpe',
                    'description': f'Média de Sharpe Ratio em rejeições: {avg_sharpe:.4f}',
                    'frequency': len(sharpe_rejections),
                    'suggestion': 'Considere diminuir min_sharpe ou aumentar population_size'
                })

        # Pattern 2: Poucas trades
        if 'metric_num_trades' in df.columns:
            trade_rejections = df[df['reason_type'] == 'trades']
            if len(trade_rejections) > 0:
                avg_trades = trade_rejections['metric_num_trades'].mean()
                patterns.append({
                    'pattern': 'low_trades',
                    'description': f'Média de trades em rejeições: {avg_trades:.1f}',
                    'frequency': len(trade_rejections),
                    'suggestion': 'Estratégias geram poucas trades. Considere diminuir min_trades_per_week'
                })

        # Pattern 3: Validação falha (overfitting)
        if 'metric_validation_sharpe' in df.columns:
            val_rejections = df[df['reason_type'] == 'validation']
            if len(val_rejections) > 0:
                patterns.append({
                    'pattern': 'validation_failure',
                    'description': 'Estratégias falham em validação out-of-sample',
                    'frequency': len(val_rejections),
                    'suggestion': 'Possível overfitting. Aumente train_split ou use regularização'
                })

        # Pattern 4: Monte Carlo falha
        mc_rejections = df[df['reason_type'] == 'monte_carlo']
        if len(mc_rejections) > 0:
            patterns.append({
                'pattern': 'monte_carlo_failure',
                'description': 'Estratégias falham em simulação Monte Carlo',
                'frequency': len(mc_rejections),
                'suggestion': 'Estratégias não são robustas. Use mais dados ou indicadores diferentes'
            })

        return patterns

    def _generate_recommendations(self, df: pd.DataFrame) -> List[str]:
        """Gera recomendações baseadas nas análises"""
        recommendations = []

        # Analyze rejection rate by reason
        reason_counts = df['reason_type'].value_counts()
        total = len(df)

        # High sharpe rejections
        if 'sharpe' in reason_counts.index:
            sharpe_rate = reason_counts['sharpe'] / total
            if sharpe_rate > 0.3:
                recommendations.append(
                    f"⚠️ {sharpe_rate*100:.1f}% das rejeições são por Sharpe Ratio baixo. "
                    "Considere diminuir min_sharpe de 0.5 para 0.3"
                )

        # High trade count rejections
        if 'trades' in reason_counts.index:
            trade_rate = reason_counts['trades'] / total
            if trade_rate > 0.2:
                recommendations.append(
                    f"⚠️ {trade_rate*100:.1f}% das rejeições são por poucas trades. "
                    "Considere diminuir min_trades_per_week"
                )

        # High validation failures
        if 'validation' in reason_counts.index:
            val_rate = reason_counts['validation'] / total
            if val_rate > 0.3:
                recommendations.append(
                    f"⚠️ {val_rate*100:.1f}% das rejeições são por falha em validação. "
                    "Possível overfitting - aumente período de treino ou use mais dados"
                )

        # General: High rejection rate
        if total > 20:  # Minimum sample
            recommendations.append(
                f"📊 Total de {total} estratégias rejeitadas analisadas. "
                "Use os padrões identificados para ajustar filtros."
            )

        if not recommendations:
            recommendations.append("✅ Padrões normais detectados. Continue monitorando.")

        return recommendations

    def suggest_config_adjustments(self, current_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sugere ajustes na configuração baseados nas análises

        Args:
            current_config: Configuração atual

        Returns:
            Dict com sugestões de ajustes
        """
        df = self._to_dataframe()

        if len(df) < 10:
            return {
                'message': 'Poucos dados para sugerir ajustes (mínimo 10 rejeições)',
                'suggestions': {}
            }

        suggestions = {}
        reason_counts = df['reason_type'].value_counts()
        total = len(df)

        # Adjust min_sharpe
        if 'sharpe' in reason_counts.index:
            sharpe_rate = reason_counts['sharpe'] / total
            if sharpe_rate > 0.4 and 'metric_sharpe_ratio' in df.columns:
                sharpe_rejections = df[df['reason_type'] == 'sharpe']
                median_sharpe = sharpe_rejections['metric_sharpe_ratio'].median()

                current_min = current_config.get('min_sharpe', 0.5)
                suggested_min = max(0.2, median_sharpe * 0.9)  # 90% of median rejected

                suggestions['min_sharpe'] = {
                    'current': current_min,
                    'suggested': round(suggested_min, 2),
                    'reason': f'{sharpe_rate*100:.0f}% rejeitadas por Sharpe. Mediana: {median_sharpe:.2f}'
                }

        # Adjust min_trades_per_week
        if 'trades' in reason_counts.index:
            trade_rate = reason_counts['trades'] / total
            if trade_rate > 0.3 and 'metric_num_trades' in df.columns:
                current_min = current_config.get('min_trades_per_week', 1.0)
                suggested_min = max(0.5, current_min * 0.7)

                suggestions['min_trades_per_week'] = {
                    'current': current_min,
                    'suggested': round(suggested_min, 1),
                    'reason': f'{trade_rate*100:.0f}% rejeitadas por poucas trades'
                }

        # Adjust train_split (for validation failures)
        if 'validation' in reason_counts.index:
            val_rate = reason_counts['validation'] / total
            if val_rate > 0.3:
                current_split = current_config.get('train_split', 0.7)
                suggested_split = min(0.8, current_split + 0.1)

                suggestions['train_split'] = {
                    'current': current_split,
                    'suggested': round(suggested_split, 2),
                    'reason': f'{val_rate*100:.0f}% falham em validação - possível overfitting'
                }

        return {
            'message': 'Sugestões baseadas em análise de rejeições',
            'suggestions': suggestions,
            'apply_carefully': 'Aplicar ajustes pode aumentar aprovação, mas também riscos',
        }

    def export_report(self, output_file: str = None) -> str:
        """
        Exporta relatório completo de análise

        Args:
            output_file: Caminho do arquivo de saída (default: logs/rejection_report.json)

        Returns:
            Caminho do arquivo gerado
        """
        if output_file is None:
            output_file = self.log_dir / f"rejection_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

        analysis = self.analyze_patterns()

        with open(output_file, 'w') as f:
            json.dump(analysis, f, indent=2)

        logger.info(f"Report exported to {output_file}")
        return str(output_file)


# Singleton instance
_analyzer = None


def get_analyzer() -> RejectionAnalyzer:
    """Retorna instância singleton do analyzer"""
    global _analyzer
    if _analyzer is None:
        _analyzer = RejectionAnalyzer()
    return _analyzer
