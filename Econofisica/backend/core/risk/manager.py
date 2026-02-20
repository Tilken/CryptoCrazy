"""
Gerenciador de Risco.

Verifica limites de risco por robô antes de executar trades:
  - Drawdown diário máximo
  - Drawdown máximo total
  - Tamanho máximo de posição
"""
import logging

logger = logging.getLogger(__name__)


class RiskManager:
    """
    Valida condições de risco antes de autorizar uma operação.
    """

    def __init__(
        self,
        max_daily_drawdown_pct: float = 5.0,
        max_drawdown_pct: float = 15.0,
        max_position_pct: float = 100.0,
    ):
        self.max_daily_drawdown_pct = max_daily_drawdown_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_position_pct = max_position_pct

    def can_open_position(
        self,
        capital_initial: float,
        capital_current: float,
        daily_pnl: float,
        position_size_pct: float = 100.0,
    ) -> tuple[bool, str]:
        """
        Verifica se é seguro abrir nova posição.

        Returns:
            (autorizado: bool, motivo: str)
        """
        if capital_current <= 0:
            return False, "Capital zerado — robô suspenso"

        # Drawdown total
        total_dd_pct = ((capital_initial - capital_current) / capital_initial) * 100
        if total_dd_pct >= self.max_drawdown_pct:
            return False, (
                f"Drawdown total {total_dd_pct:.1f}% excede limite {self.max_drawdown_pct:.1f}%"
            )

        # Drawdown diário
        daily_dd_pct = (abs(daily_pnl) / capital_initial) * 100
        if daily_pnl < 0 and daily_dd_pct >= self.max_daily_drawdown_pct:
            return False, (
                f"Drawdown diário {daily_dd_pct:.1f}% excede limite {self.max_daily_drawdown_pct:.1f}%"
            )

        # Tamanho da posição
        if position_size_pct > self.max_position_pct:
            return False, (
                f"Tamanho de posição {position_size_pct:.1f}% excede limite {self.max_position_pct:.1f}%"
            )

        return True, "OK"

    def compute_position_size(
        self,
        capital: float,
        position_size: float,
        position_size_type: str,
        max_risk_pct: float = 100.0,
    ) -> float:
        """
        Calcula o tamanho real da posição respeitando os limites de risco.

        Returns:
            Valor em USDT a alocar na posição
        """
        if position_size_type == "percent":
            usdt_amount = capital * (position_size / 100.0)
        else:
            usdt_amount = position_size

        # Aplica limite máximo
        max_allowed = capital * (max_risk_pct / 100.0)
        return min(usdt_amount, max_allowed, capital)
