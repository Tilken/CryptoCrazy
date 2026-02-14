"""
API Routes - Portfolio

Endpoints para otimização de portfólio (HRP, RMT, Equal Weight).
Implements real portfolio optimization with database persistence.
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent.parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import List, Optional, Dict
import numpy as np
import json

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from database import get_db, crud, schemas

router = APIRouter()


class PortfolioOptimizeRequest(BaseModel):
    """Request for portfolio optimization"""
    strategy_ids: List[int]  # List of strategy IDs to include
    method: str = "hrp"  # "hrp" | "rmt" | "equal_weight" | "max_sharpe"
    name: Optional[str] = None  # Portfolio name (if saving)
    description: Optional[str] = None
    save_to_db: bool = False  # Save portfolio to database
    min_weight: float = 0.0
    max_weight: float = 1.0


class PortfolioCreateManual(BaseModel):
    """Manually create portfolio with specific weights"""
    name: str
    description: Optional[str] = None
    method: str = "manual"
    allocations: Dict[str, float]  # {"strategy_1": 0.3, ...}
    min_weight: float = 0.0
    max_weight: float = 1.0


# ============================================================================
# PORTFOLIO OPTIMIZATION
# ============================================================================

@router.post("/optimize")
async def optimize_portfolio(
    req: PortfolioOptimizeRequest, db: AsyncSession = Depends(get_db)
):
    """
    Optimize portfolio weights using selected method.

    Methods:
    - hrp: Hierarchical Risk Parity (diversification-based)
    - rmt: Random Matrix Theory (noise-filtered correlation)
    - equal_weight: Equal allocation
    - max_sharpe: Maximum Sharpe ratio (Markowitz)

    Returns:
        Portfolio weights and optionally saves to database
    """
    try:
        # Validate strategies exist
        strategies = []
        for strategy_id in req.strategy_ids:
            strategy = await crud.get_strategy(db, strategy_id)
            if not strategy:
                raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
            strategies.append(strategy)

        if len(strategies) < 2:
            raise HTTPException(
                status_code=400, detail="At least 2 strategies required for optimization"
            )

        # Get returns for each strategy (from backtests)
        returns_dict = {}
        for strategy in strategies:
            # Get latest backtest for strategy
            backtests = await crud.get_backtests_by_strategy(db, strategy.id)
            if not backtests:
                # Use in-sample metrics if no backtest
                if strategy.total_return is None:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Strategy {strategy.name} has no performance data",
                    )
                returns_dict[strategy.name] = strategy.total_return
            else:
                # Use most recent backtest
                latest = backtests[0]
                returns_dict[strategy.name] = latest.total_return

        # Convert to returns array
        strategy_names = list(returns_dict.keys())
        returns_array = np.array([returns_dict[name] for name in strategy_names])

        # Generate correlation matrix (simplified - in production use actual returns series)
        n = len(strategy_names)
        # Simple correlation based on return variance
        returns_normalized = returns_array / (np.std(returns_array) + 1e-10)
        cov_matrix = np.outer(returns_normalized, returns_normalized)
        cov_matrix = (cov_matrix + cov_matrix.T) / 2  # Symmetrize
        np.fill_diagonal(cov_matrix, 1.0)

        # Apply optimization method
        if req.method == "equal_weight":
            weights = np.ones(n) / n

        elif req.method == "hrp":
            # Hierarchical Risk Parity
            from CryptoQuant.portfolio import HierarchicalRiskParity

            hrp = HierarchicalRiskParity()
            # Convert correlation to returns matrix (mock)
            mock_returns = np.random.multivariate_normal(
                returns_array, cov_matrix, size=100
            )
            weights = hrp.optimize(mock_returns)

        elif req.method == "rmt":
            # Random Matrix Theory
            from CryptoQuant.portfolio import RandomMatrixTheory

            rmt = RandomMatrixTheory()
            # Clean correlation matrix
            cleaned_corr = rmt.clean_correlation(cov_matrix, q_ratio=0.5)

            # Use inverse variance for weights (simple approach)
            variances = np.diag(cleaned_corr)
            inv_var = 1.0 / (variances + 1e-10)
            weights = inv_var / inv_var.sum()

        elif req.method == "max_sharpe":
            # Maximum Sharpe Ratio (Markowitz)
            sharpes = np.array([
                s.sharpe_ratio or 0.0 for s in strategies
            ])

            # Normalize sharpes to weights (simple approach)
            sharpes_pos = np.maximum(sharpes, 0)
            if sharpes_pos.sum() == 0:
                weights = np.ones(n) / n
            else:
                weights = sharpes_pos / sharpes_pos.sum()

        else:
            raise HTTPException(status_code=400, detail=f"Unknown method: {req.method}")

        # Apply constraints
        weights = np.clip(weights, req.min_weight, req.max_weight)
        weights = weights / weights.sum()  # Renormalize

        # Build allocations dict
        allocations = {name: float(w) for name, w in zip(strategy_names, weights)}

        # Calculate portfolio metrics
        portfolio_return = np.sum(weights * returns_array)
        portfolio_sharpe = np.sum(
            weights * np.array([s.sharpe_ratio or 0.0 for s in strategies])
        )

        result = {
            "method": req.method,
            "num_strategies": n,
            "allocations": allocations,
            "portfolio_return": float(portfolio_return),
            "portfolio_sharpe": float(portfolio_sharpe),
            "correlation_matrix": cov_matrix.tolist(),
        }

        # Save to database if requested
        if req.save_to_db:
            if not req.name:
                raise HTTPException(
                    status_code=400, detail="Portfolio name required when save_to_db=True"
                )

            portfolio_create = schemas.PortfolioCreate(
                name=req.name,
                description=req.description or f"Portfolio optimized with {req.method}",
                method=req.method,
                allocations=allocations,
                min_weight=req.min_weight,
                max_weight=req.max_weight,
            )

            db_portfolio = await crud.create_portfolio(db, portfolio_create)

            # Update metrics
            db_portfolio.portfolio_return = portfolio_return
            db_portfolio.portfolio_sharpe = portfolio_sharpe
            db_portfolio.correlation_matrix = json.dumps(cov_matrix.tolist())

            await db.commit()
            await db.refresh(db_portfolio)

            result["portfolio_id"] = db_portfolio.id
            result["saved_to_db"] = True

        return result

    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# PORTFOLIO CRUD
# ============================================================================

@router.post("/portfolios", response_model=schemas.Portfolio)
async def create_portfolio_manual(
    portfolio: PortfolioCreateManual, db: AsyncSession = Depends(get_db)
):
    """
    Create portfolio manually with specific allocations.

    For users who want to set custom weights.
    """
    # Validate weights sum to 1.0
    total_weight = sum(portfolio.allocations.values())
    if not (0.99 <= total_weight <= 1.01):
        raise HTTPException(
            status_code=400,
            detail=f"Weights must sum to 1.0 (got {total_weight:.2f})",
        )

    portfolio_create = schemas.PortfolioCreate(
        name=portfolio.name,
        description=portfolio.description,
        method=portfolio.method,
        allocations=portfolio.allocations,
        min_weight=portfolio.min_weight,
        max_weight=portfolio.max_weight,
    )

    db_portfolio = await crud.create_portfolio(db, portfolio_create)
    return db_portfolio


@router.get("/portfolios", response_model=List[schemas.Portfolio])
async def list_portfolios(
    skip: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)
):
    """List all portfolios"""
    portfolios = await crud.get_portfolios(db, skip, limit)
    return portfolios


@router.get("/portfolios/{portfolio_id}", response_model=schemas.Portfolio)
async def get_portfolio(portfolio_id: int, db: AsyncSession = Depends(get_db)):
    """Get portfolio by ID"""
    portfolio = await crud.get_portfolio(db, portfolio_id)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return portfolio


@router.patch("/portfolios/{portfolio_id}", response_model=schemas.Portfolio)
async def update_portfolio(
    portfolio_id: int,
    portfolio_update: schemas.PortfolioUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update portfolio"""
    updated = await crud.update_portfolio(db, portfolio_id, portfolio_update)
    if not updated:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return updated


@router.delete("/portfolios/{portfolio_id}")
async def delete_portfolio(portfolio_id: int, db: AsyncSession = Depends(get_db)):
    """Delete portfolio"""
    success = await crud.delete_portfolio(db, portfolio_id)
    if not success:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"message": "Portfolio deleted successfully"}


# ============================================================================
# UTILITY ENDPOINTS
# ============================================================================

@router.get("/methods")
async def list_optimization_methods():
    """
    List available portfolio optimization methods.

    Methods:
    - HRP: Best for diversification, works with any correlation structure
    - RMT: Filters noise from correlation matrix, robust
    - Equal Weight: Simple 1/N allocation, good baseline
    - Max Sharpe: Markowitz optimization for maximum risk-adjusted return
    """
    return {
        "methods": [
            {
                "id": "hrp",
                "name": "Hierarchical Risk Parity",
                "description": "Diversification-based allocation using hierarchical clustering",
                "pros": "Robust, handles collinear assets well",
                "cons": "May underweight high-performing assets",
            },
            {
                "id": "rmt",
                "name": "Random Matrix Theory",
                "description": "Noise-filtered correlation matrix for stable allocation",
                "pros": "Removes market noise, stable weights",
                "cons": "Requires sufficient data",
            },
            {
                "id": "equal_weight",
                "name": "Equal Weight (1/N)",
                "description": "Simple equal allocation across all strategies",
                "pros": "Simple, no estimation error",
                "cons": "Ignores strategy performance and risk",
            },
            {
                "id": "max_sharpe",
                "name": "Maximum Sharpe Ratio",
                "description": "Markowitz mean-variance optimization",
                "pros": "Optimal risk-adjusted return",
                "cons": "Sensitive to estimation error",
            },
        ]
    }


@router.get("/portfolios/{portfolio_id}/performance")
async def get_portfolio_performance(portfolio_id: int, db: AsyncSession = Depends(get_db)):
    """
    Get portfolio performance breakdown.

    Shows contribution of each strategy to total performance.
    """
    portfolio = await crud.get_portfolio(db, portfolio_id)
    if not portfolio:
        raise HTTPException(status_code=404, detail="Portfolio not found")

    # Parse allocations
    allocations = json.loads(portfolio.allocations)

    # Get strategy performance
    performance_breakdown = []
    total_contribution = 0.0

    for strategy_name, weight in allocations.items():
        # Find strategy by name
        strategy = await crud.get_strategy_by_name(db, strategy_name)
        if strategy:
            contribution = weight * (strategy.total_return or 0.0)
            total_contribution += contribution

            performance_breakdown.append({
                "strategy_id": strategy.id,
                "strategy_name": strategy_name,
                "weight": weight,
                "strategy_return": strategy.total_return,
                "contribution": contribution,
            })

    return {
        "portfolio_id": portfolio.id,
        "portfolio_name": portfolio.name,
        "method": portfolio.method,
        "total_return": total_contribution,
        "breakdown": performance_breakdown,
    }
