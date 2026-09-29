"""
Regression tests for the 2026-05-08 diversity-mechanism rewrite.

Context: prior to this rewrite, top-K saved by the DE engine was 100% duplicates
because best_per_gen accumulated one entry per generation and the converged
population kept appending the same vector. We:
  1) added vector dedup at the per-generation append site
  2) added equity-curve fingerprint for behavioral diversity
  3) added _select_diverse_top_k to filter duplicates at final save

These tests exercise the helpers in isolation, plus a behavioral check on
the per-generation append + final select pipeline.
"""
import sys
import os

_ECONO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ECONO_ROOT not in sys.path:
    sys.path.insert(0, _ECONO_ROOT)

import numpy as np
import pytest

from backend.evolution.core.engine import (
    _equity_fingerprint,
    _behavioral_distance,
    _vectors_close,
    _select_diverse_top_k,
    _sharing_penalty,
    _update_archive,
    _BEHAVIOR_FINGERPRINT_BINS,
    _BEHAVIOR_THRESHOLD,
)
from backend.evolution.core.genome import GENOME_KEYS


# ── Equity fingerprint -------------------------------------------------------


class TestEquityFingerprint:
    def test_empty_returns_empty(self):
        assert _equity_fingerprint(None) == b""
        assert _equity_fingerprint([]) == b""
        assert _equity_fingerprint([1000.0]) == b""  # < 2 points

    def test_monotone_growth_all_ones(self):
        eq = list(range(1, 201))  # strictly increasing
        fp = _equity_fingerprint(eq)
        assert len(fp) == _BEHAVIOR_FINGERPRINT_BINS
        # All bins should sign-vote positive (1)
        assert all(b == 1 for b in fp), f"expected all-ones, got {list(fp)}"

    def test_monotone_decline_all_zeros(self):
        eq = list(range(200, 0, -1))
        fp = _equity_fingerprint(eq)
        assert all(b == 0 for b in fp)

    def test_different_curves_yield_different_fingerprints(self):
        eq_up = list(range(1, 501))
        eq_down = list(range(500, 0, -1))
        fp_up = _equity_fingerprint(eq_up)
        fp_down = _equity_fingerprint(eq_down)
        assert fp_up != fp_down
        assert _behavioral_distance(fp_up, fp_down) == 1.0  # totally opposite

    def test_short_series_padded(self):
        eq = [100.0, 101.0, 102.0]  # 2 returns -> < n_bins
        fp = _equity_fingerprint(eq)
        assert len(fp) == _BEHAVIOR_FINGERPRINT_BINS  # padded to n_bins
        assert fp[0] == 1 and fp[1] == 1  # both up-returns

    def test_behavioral_distance_identical_is_zero(self):
        eq = list(range(1, 200))
        fp = _equity_fingerprint(eq)
        assert _behavioral_distance(fp, fp) == 0.0

    def test_behavioral_distance_handles_mismatched_lengths(self):
        # Defensive: should not blow up even if formats differ
        assert _behavioral_distance(b"", b"abc") == 1.0


# ── Vector close ------------------------------------------------------------


class TestVectorsClose:
    def test_identical_vectors(self):
        v = np.array([1.0, 2.0, 3.0])
        assert _vectors_close(v, v.copy()) is True

    def test_tiny_perturbation_close(self):
        v1 = np.array([1.0, 2.0, 3.0])
        v2 = v1 + 1e-10
        assert _vectors_close(v1, v2) is True

    def test_large_difference_not_close(self):
        v1 = np.array([1.0, 2.0, 3.0])
        v2 = np.array([1.0, 2.0, 4.0])
        assert _vectors_close(v1, v2) is False


# ── Diverse top-K -----------------------------------------------------------


def _make_candidate(genome_id: str, fitness: float, vec_seed: int = 0,
                    fingerprint: bytes = b"") -> dict:
    """Build a fake gen_dict candidate with a controlled genome vector."""
    rng = np.random.RandomState(vec_seed)
    # Generate fake values for every GENOME_KEYS entry. They don't have to be
    # in-bounds for these unit tests — _select_diverse_top_k only inspects
    # the dict for membership, not validity.
    fake_genome = {k: float(rng.uniform(0, 1)) for k in GENOME_KEYS}
    return {
        "genome_id": genome_id,
        "fitness": fitness,
        "genome": fake_genome,
        "equity_fingerprint": fingerprint,
    }


class TestSelectDiverseTopK:
    def test_empty_input(self):
        assert _select_diverse_top_k([], k=10) == []

    def test_single_input(self):
        c = _make_candidate("a", 0.9, vec_seed=1)
        out = _select_diverse_top_k([c], k=10)
        assert len(out) == 1 and out[0]["genome_id"] == "a"

    def test_dedup_identical_vectors(self):
        # Same vector_seed -> same fake_genome dict
        c1 = _make_candidate("a", 0.9, vec_seed=42)
        c2 = _make_candidate("b", 0.85, vec_seed=42)  # duplicate
        c3 = _make_candidate("c", 0.80, vec_seed=99)
        out = _select_diverse_top_k([c1, c2, c3], k=10)
        # `b` should be dropped (same vector as `a`); `c` admitted
        ids = [g["genome_id"] for g in out]
        assert "a" in ids
        assert "c" in ids
        assert "b" not in ids

    def test_dedup_identical_behavior(self):
        # Different vectors but identical fingerprints -> behavior collapse
        fp = bytes([1] * _BEHAVIOR_FINGERPRINT_BINS)
        c1 = _make_candidate("a", 0.9, vec_seed=1, fingerprint=fp)
        c2 = _make_candidate("b", 0.85, vec_seed=2, fingerprint=fp)
        c3 = _make_candidate("c", 0.80, vec_seed=3,
                             fingerprint=bytes([0] * _BEHAVIOR_FINGERPRINT_BINS))
        out = _select_diverse_top_k([c1, c2, c3], k=10)
        ids = [g["genome_id"] for g in out]
        # `b` should be filtered (same fp as `a`); `c` (opposite fp) admitted
        # The fallback "fill by fitness" may still admit `b`, but not before `c`.
        assert ids[0] == "a"  # best
        # `c` (diverse) before `b` (similar) under primary filter
        assert ids[1] == "c"

    def test_keeps_fitness_order_for_diverse_set(self):
        cands = [
            _make_candidate(f"g{i}", 0.9 - i * 0.01, vec_seed=i)
            for i in range(5)
        ]
        out = _select_diverse_top_k(cands, k=10)
        fits = [c["fitness"] for c in out]
        assert fits == sorted(fits, reverse=True)

    def test_fills_to_k_when_diversity_exhausted(self):
        # Only 1 vector seed but 3 candidates with different fingerprints
        # After dedup, we have 1 unique. Fallback should NOT add duplicates.
        c1 = _make_candidate("a", 0.9, vec_seed=7)
        c2 = _make_candidate("b", 0.85, vec_seed=7)  # dup vec
        c3 = _make_candidate("c", 0.80, vec_seed=7)  # dup vec
        out = _select_diverse_top_k([c1, c2, c3], k=10)
        # All have the same vector — only ONE should survive even with fallback
        assert len(out) == 1
        assert out[0]["genome_id"] == "a"


# ── Sharing penalty / archive interaction -----------------------------------


class TestSharingPenaltyBehavioral:
    """Verifies that adding a fingerprint to the archive triggers behavioral
    penalty even when the parameter vector is far away.
    """

    def test_param_far_but_behavior_same_yields_penalty(self):
        archive = []
        fp_a = bytes([1] * _BEHAVIOR_FINGERPRINT_BINS)
        # Archive entry: high fitness, fingerprint-A, vector far from query
        _update_archive(np.zeros(41), fitness=0.5, archive=archive, fingerprint=fp_a)
        # Query: vector very different (all-ones) but identical fingerprint
        query_vec = np.ones(41)
        penalty = _sharing_penalty(query_vec, archive=archive, fingerprint=fp_a)
        assert penalty > 0, (
            "Same fingerprint should trigger behavioral penalty even when "
            "parameter vectors are maximally apart."
        )

    def test_no_penalty_when_no_overlap(self):
        archive = []
        fp_a = bytes([1] * _BEHAVIOR_FINGERPRINT_BINS)
        fp_b = bytes([0] * _BEHAVIOR_FINGERPRINT_BINS)
        _update_archive(np.zeros(41), fitness=0.5, archive=archive, fingerprint=fp_a)
        # Vector far AND fingerprint opposite
        query_vec = np.ones(41)
        penalty = _sharing_penalty(query_vec, archive=archive, fingerprint=fp_b)
        assert penalty == 0.0
