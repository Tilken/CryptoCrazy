"""Parameter Plateau Stability and Cost-Stress Robustness Checks.

Anti-overfitting principle:
* A real edge sits on a **parameter plateau** (nearby parameter values behave
  similarly), not on an isolated needle spike.
* A real edge survives **cost stress** (1.5x fees & slippage).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

import numpy as np


@dataclass(frozen=True)
class ParameterStabilityResult:
    selected_sharpe: float
    neighbor_mean_sharpe: float
    neighbor_min_sharpe: float
    n_neighbors: int
    retention_ratio: float
    max_degradation_allowed: float
    passes: bool
    detail: str = "OK"

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_sharpe": round(self.selected_sharpe, 4),
            "neighbor_mean_sharpe": round(self.neighbor_mean_sharpe, 4),
            "neighbor_min_sharpe": round(self.neighbor_min_sharpe, 4),
            "n_neighbors": self.n_neighbors,
            "retention_ratio": round(self.retention_ratio, 4),
            "max_degradation_allowed": self.max_degradation_allowed,
            "passes": self.passes,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class CostStressResult:
    sharpe_by_multiplier: dict[str, float] = field(default_factory=dict)
    return_pct_by_multiplier: dict[str, float] = field(default_factory=dict)
    required_positive_at: float = 1.5
    passes: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "sharpe_by_multiplier": {k: round(v, 4) for k, v in self.sharpe_by_multiplier.items()},
            "return_pct_by_multiplier": {k: round(v, 4) for k, v in self.return_pct_by_multiplier.items()},
            "required_positive_at": self.required_positive_at,
            "passes": self.passes,
        }


def check_parameter_stability(
    selected_params: Mapping[str, Any],
    param_space: Mapping[str, Sequence[Any]],
    sharpe_by_config_key: Mapping[str, float],
    config_key_fn: Callable[[Mapping[str, Any]], str],
    *,
    max_degradation_ratio: float = 0.40,
) -> ParameterStabilityResult:
    """Evaluate immediate 1-step grid neighbors around ``selected_params``."""
    sel_key = config_key_fn(selected_params)
    sel_sr = float(sharpe_by_config_key.get(sel_key, 0.0))

    neighbor_srs: list[float] = []
    for pname, grid in param_space.items():
        vals = list(grid)
        if len(vals) < 2 or pname not in selected_params:
            continue
        cur_val = selected_params[pname]
        # Skip boolean toggles for numeric plateau sensitivity (only numeric/ordered neighbors)
        if isinstance(cur_val, bool):
            continue
        try:
            idx = vals.index(cur_val)
        except ValueError:
            continue
        for delta in (-1, +1):
            ni = idx + delta
            if 0 <= ni < len(vals):
                nb = dict(selected_params)
                nb[pname] = vals[ni]
                nk = config_key_fn(nb)
                if nk in sharpe_by_config_key:
                    neighbor_srs.append(float(sharpe_by_config_key[nk]))

    if not neighbor_srs:
        return ParameterStabilityResult(
            selected_sharpe=sel_sr,
            neighbor_mean_sharpe=sel_sr,
            neighbor_min_sharpe=sel_sr,
            n_neighbors=0,
            retention_ratio=1.0 if sel_sr > 0 else 0.0,
            max_degradation_allowed=max_degradation_ratio,
            passes=bool(sel_sr > 0),
            detail="no numeric grid neighbors (single point)",
        )

    nb_mean = float(np.mean(neighbor_srs))
    nb_min = float(np.min(neighbor_srs))
    if sel_sr <= 1e-9:
        retention = 0.0
        passes = False
    else:
        retention = nb_mean / sel_sr
        min_retention = 1.0 - max_degradation_ratio
        passes = bool(retention >= min_retention and nb_mean > 0.0)

    return ParameterStabilityResult(
        selected_sharpe=sel_sr,
        neighbor_mean_sharpe=nb_mean,
        neighbor_min_sharpe=nb_min,
        n_neighbors=len(neighbor_srs),
        retention_ratio=retention,
        max_degradation_allowed=max_degradation_ratio,
        passes=passes,
        detail="plateau stable" if passes else f"fragile peak (retention={retention:.2f})",
    )


def check_cost_stress(
    eval_at_multiplier: Callable[[float], tuple[float, float]],
    *,
    multipliers: Sequence[float] = (1.0, 1.5, 2.0),
    require_positive_at: float = 1.5,
) -> CostStressResult:
    """Re-evaluate strategy under stressed transaction cost multipliers (e.g. 1.0x, 1.5x, 2.0x)."""
    sr_map: dict[str, float] = {}
    ret_map: dict[str, float] = {}
    passes = True
    for m in multipliers:
        sr, ret_pct = eval_at_multiplier(float(m))
        key = f"{float(m):.1f}x"
        sr_map[key] = float(sr)
        ret_map[key] = float(ret_pct)
        if abs(float(m) - require_positive_at) < 1e-6:
            passes = bool(sr > 0.0 and ret_pct > 0.0)
    return CostStressResult(
        sharpe_by_multiplier=sr_map,
        return_pct_by_multiplier=ret_map,
        required_positive_at=require_positive_at,
        passes=passes,
    )
