"""HoldoutVault — Cryptographically hashed, burn-tracked IS/OOS boundary enforcement.

Fixes the two structural holdout leaks identified in the Econofisica audit:
1. Feature/data loaders could silently return post-cutoff holdout bars unless
   every caller remembered to slice manually. Here, ``ParquetDataStore`` enforces
   ``HoldoutVault`` automatically on every read.
2. Reading a holdout window multiple times silently burned OOS validity. Here,
   every holdout window lives in ``configs/holdout_registry.yaml`` with explicit
   status (``locked`` vs ``burned``), SHA-256 dataset hashes, and a mandatory
   environment unlock guard (``QUANT_UNLOCK_HOLDOUT=1``).
"""

from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
import yaml

from ..domain.market_data import compute_dataframe_hash

DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "holdout_registry.yaml"
)
UNLOCK_ENV_VAR = "QUANT_UNLOCK_HOLDOUT"


class HoldoutViolation(RuntimeError):
    """Raised whenever research/tuning code touches locked holdout data or reuses a burned window."""


class HoldoutStatus(str, Enum):
    LOCKED = "locked"
    BURNED = "burned"


def _parse_utc(value: str | dt.datetime | pd.Timestamp | None) -> pd.Timestamp | None:
    if value is None:
        return None
    ts = pd.Timestamp(value)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    else:
        ts = ts.tz_convert("UTC")
    return ts


def _fmt_utc(ts: pd.Timestamp | None) -> str | None:
    if ts is None:
        return None
    return ts.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class HoldoutWindow:
    id: str
    start_utc: pd.Timestamp
    end_utc: pd.Timestamp | None
    status: HoldoutStatus
    burned_at_utc: pd.Timestamp | None = None
    reason: str = ""
    hashes: Mapping[str, str] = field(default_factory=dict)

    def to_yaml_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "start_utc": _fmt_utc(self.start_utc),
            "end_utc": _fmt_utc(self.end_utc),
            "status": self.status.value,
            "burned_at_utc": _fmt_utc(self.burned_at_utc),
            "reason": self.reason,
            "hashes": dict(self.hashes),
        }


class HoldoutVault:
    """Enforces immutable separation between research/WFA data and virgin holdout windows."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        self.registry_path = Path(registry_path) if registry_path else DEFAULT_REGISTRY_PATH
        self._train_end_utc: pd.Timestamp
        self._windows: dict[str, HoldoutWindow] = {}
        self.reload()

    def reload(self) -> None:
        if not self.registry_path.exists():
            raise FileNotFoundError(f"Holdout registry not found: {self.registry_path}")
        raw = yaml.safe_load(self.registry_path.read_text(encoding="utf-8")) or {}
        cutoff = _parse_utc(raw.get("active_train_end_utc"))
        if cutoff is None:
            raise ValueError("holdout_registry.yaml must define active_train_end_utc")
        self._train_end_utc = cutoff

        self._windows = {}
        for item in raw.get("windows") or []:
            win = HoldoutWindow(
                id=str(item["id"]),
                start_utc=_parse_utc(item["start_utc"]),  # type: ignore[arg-type]
                end_utc=_parse_utc(item.get("end_utc")),
                status=HoldoutStatus(str(item["status"]).lower()),
                burned_at_utc=_parse_utc(item.get("burned_at_utc")),
                reason=str(item.get("reason", "")),
                hashes=dict(item.get("hashes") or {}),
            )
            self._windows[win.id] = win

    @property
    def train_end_utc(self) -> pd.Timestamp:
        return self._train_end_utc

    @property
    def windows(self) -> dict[str, HoldoutWindow]:
        return dict(self._windows)

    def get_window(self, window_id: str) -> HoldoutWindow:
        if window_id not in self._windows:
            raise KeyError(
                f"Unknown holdout window {window_id!r}. Available: {sorted(self._windows)}"
            )
        return self._windows[window_id]

    def active_virgin_window(self) -> HoldoutWindow | None:
        for w in self._windows.values():
            if w.status == HoldoutStatus.LOCKED:
                return w
        return None

    @staticmethod
    def is_env_unlocked() -> bool:
        return os.environ.get(UNLOCK_ENV_VAR, "").strip().lower() in ("1", "true", "yes")

    def assert_research_only(self, df: pd.DataFrame, *, context: str = "") -> None:
        """Fail loudly if ``df`` contains any timestamp past ``train_end_utc``."""
        if df is None or len(df) == 0:
            return
        if not isinstance(df.index, pd.DatetimeIndex):
            raise HoldoutViolation("Expected UTC DatetimeIndex for holdout check")
        max_ts = df.index.max()
        if max_ts.tzinfo is None:
            raise HoldoutViolation("Refusing tz-naive timestamps in HoldoutVault")
        max_utc = max_ts.tz_convert("UTC")
        if max_utc > self._train_end_utc:
            ctx = f" [{context}]" if context else ""
            raise HoldoutViolation(
                f"Holdout leak detected{ctx}: max timestamp {max_utc.isoformat()} "
                f"> active_train_end_utc {self._train_end_utc.isoformat()}. "
                "Research/optimization paths may never read holdout data."
            )

    def filter_research_only(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return strict copy truncated to ``index <= active_train_end_utc``."""
        if len(df) == 0:
            return df.copy()
        return df[df.index <= self._train_end_utc].copy()

    def slice_holdout(
        self,
        df: pd.DataFrame,
        window_id: str,
        *,
        allow_burned_audit: bool = False,
    ) -> pd.DataFrame:
        """Extract a holdout slice ONLY when explicitly unlocked via environment guard."""
        win = self.get_window(window_id)
        if not self.is_env_unlocked():
            raise HoldoutViolation(
                f"Holdout window {window_id!r} is locked. Set {UNLOCK_ENV_VAR}=1 "
                "only for a single final out-of-sample evaluation."
            )
        if win.status == HoldoutStatus.BURNED and not allow_burned_audit:
            raise HoldoutViolation(
                f"Holdout window {window_id!r} was already BURNED at "
                f"{_fmt_utc(win.burned_at_utc)}. Reusing a burned holdout invalidates OOS proof."
            )
        sub = df[df.index >= win.start_utc]
        if win.end_utc is not None:
            sub = sub[sub.index <= win.end_utc]
        return sub.copy()

    def verify_hashes(self, window_id: str, series_map: Mapping[str, pd.DataFrame]) -> dict[str, bool]:
        """Verify stored SHA-256 hashes for a holdout window against loaded DataFrames."""
        win = self.get_window(window_id)
        results: dict[str, bool] = {}
        for key, df in series_map.items():
            expected = win.hashes.get(key)
            if expected is None:
                continue
            actual = compute_dataframe_hash(df)
            results[key] = actual == expected
        return results

    def seal_hashes(self, window_id: str, series_map: Mapping[str, pd.DataFrame]) -> dict[str, str]:
        """Record SHA-256 hashes on a locked window without burning it (for tamper detection)."""
        win = self.get_window(window_id)
        if win.status == HoldoutStatus.BURNED:
            raise HoldoutViolation(f"Cannot reseal already burned window {window_id!r}")
        merged = dict(win.hashes)
        for key, df in series_map.items():
            merged[key] = compute_dataframe_hash(df)
        self._windows[window_id] = HoldoutWindow(
            id=win.id,
            start_utc=win.start_utc,
            end_utc=win.end_utc,
            status=win.status,
            burned_at_utc=win.burned_at_utc,
            reason=win.reason,
            hashes=merged,
        )
        self._persist()
        return merged

    def mark_burned(
        self,
        window_id: str,
        *,
        reason: str,
        series_map: Mapping[str, pd.DataFrame] | None = None,
    ) -> HoldoutWindow:
        """Permanently mark a holdout window as burned after its single final evaluation."""
        win = self.get_window(window_id)
        if win.status == HoldoutStatus.BURNED:
            raise HoldoutViolation(f"Holdout window {window_id!r} is already burned")
        hashes = dict(win.hashes)
        if series_map:
            for key, df in series_map.items():
                hashes[key] = compute_dataframe_hash(df)
        burned = HoldoutWindow(
            id=win.id,
            start_utc=win.start_utc,
            end_utc=win.end_utc,
            status=HoldoutStatus.BURNED,
            burned_at_utc=pd.Timestamp.now(tz="UTC"),
            reason=f"{win.reason} | BURNED: {reason}".strip(" |"),
            hashes=hashes,
        )
        self._windows[window_id] = burned
        self._persist()
        return burned

    def _persist(self) -> None:
        payload = {
            "active_train_end_utc": _fmt_utc(self._train_end_utc),
            "windows": [w.to_yaml_dict() for w in self._windows.values()],
        }
        tmp = self.registry_path.with_suffix(".yaml.tmp")
        tmp.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        tmp.replace(self.registry_path)

    def summary(self) -> str:
        lines = [f"HoldoutVault ({self.registry_path.name}): train <= {_fmt_utc(self._train_end_utc)}"]
        for w in self._windows.values():
            end_str = _fmt_utc(w.end_utc) or "OPEN"
            lines.append(
                f"  - [{w.status.value.upper():6s}] {w.id}: "
                f"{_fmt_utc(w.start_utc)} -> {end_str} (hashes={len(w.hashes)})"
            )
        return "\n".join(lines)
