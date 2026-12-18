"""Offline tests for HoldoutVault immutability, burn protection, and tamper hashes."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quant_core.data.holdout_vault import (
    UNLOCK_ENV_VAR,
    HoldoutStatus,
    HoldoutVault,
    HoldoutViolation,
)


def _write_registry(tmp_path: Path) -> Path:
    reg = tmp_path / "holdout_registry.yaml"
    reg.write_text(
        """
active_train_end_utc: "2026-09-30T23:59:59Z"
windows:
  - id: "burned_old"
    start_utc: "2026-04-01T00:00:00Z"
    end_utc: "2026-09-29T23:59:59Z"
    status: "burned"
    burned_at_utc: "2026-09-29T16:10:38Z"
    reason: "legacy"
    hashes: {}
  - id: "virgin_v1"
    start_utc: "2026-10-01T00:00:00Z"
    end_utc: null
    status: "locked"
    burned_at_utc: null
    reason: "virgin"
    hashes: {}
""".strip(),
        encoding="utf-8",
    )
    return reg


def _make_df(start: str, end: str) -> pd.DataFrame:
    idx = pd.date_range(start, end, freq="1D", tz="UTC", name="timestamp")
    c = np.linspace(100.0, 120.0, len(idx), dtype=np.float64)
    return pd.DataFrame(
        {"open": c, "high": c + 1.0, "low": c - 1.0, "close": c, "volume": np.ones(len(idx))},
        index=idx,
    )


def test_default_registry_tracks_burned_legacy_and_virgin_window():
    vault = HoldoutVault()
    assert vault.get_window("legacy_econofisica_2026_q2q3").status == HoldoutStatus.BURNED
    assert vault.get_window("quant_core_phase1_virgin_v1").status == HoldoutStatus.BURNED
    virgin = vault.active_virgin_window()
    assert virgin is not None
    assert virgin.id.startswith("quant_core_phase1_virgin_")
    assert virgin.status == HoldoutStatus.LOCKED


def test_research_guard_blocks_holdout_timestamps(tmp_path: Path):
    vault = HoldoutVault(_write_registry(tmp_path))
    full = _make_df("2026-09-25", "2026-10-05")

    with pytest.raises(HoldoutViolation, match="Holdout leak"):
        vault.assert_research_only(full, context="test")

    train = vault.filter_research_only(full)
    assert train.index.max() <= vault.train_end_utc
    vault.assert_research_only(train, context="filtered")


def test_holdout_unlock_burn_and_hash_tamper_detection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    reg = _write_registry(tmp_path)
    vault = HoldoutVault(reg)
    full = _make_df("2026-09-25", "2026-10-10")

    # Locked by default
    monkeypatch.delenv(UNLOCK_ENV_VAR, raising=False)
    with pytest.raises(HoldoutViolation, match="is locked"):
        vault.slice_holdout(full, "virgin_v1")

    # Unlock via env var
    monkeypatch.setenv(UNLOCK_ENV_VAR, "1")
    ho = vault.slice_holdout(full, "virgin_v1")
    assert ho.index.min() >= pd.Timestamp("2026-10-01", tz="UTC")

    # Burned window stays blocked even when unlocked
    with pytest.raises(HoldoutViolation, match="already BURNED"):
        vault.slice_holdout(full, "burned_old")

    # Seal hashes & detect tamper
    vault.seal_hashes("virgin_v1", {"BTC:4h": ho})
    assert vault.verify_hashes("virgin_v1", {"BTC:4h": ho}) == {"BTC:4h": True}
    tampered = ho.copy()
    tampered.iloc[0, tampered.columns.get_loc("close")] += 0.01
    assert vault.verify_hashes("virgin_v1", {"BTC:4h": tampered}) == {"BTC:4h": False}

    # Burn permanently and reload from disk
    vault.mark_burned("virgin_v1", reason="final eval", series_map={"BTC:4h": ho})
    reloaded = HoldoutVault(reg)
    assert reloaded.get_window("virgin_v1").status == HoldoutStatus.BURNED
    with pytest.raises(HoldoutViolation, match="already BURNED"):
        reloaded.slice_holdout(full, "virgin_v1")
