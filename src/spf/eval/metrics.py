"""Forecast accuracy metrics (SPEC.md Section 8)."""

from __future__ import annotations

import numpy as np


def pinball_loss(truth: np.ndarray, quantile: np.ndarray, alpha: float) -> float:
    """Mean pinball (quantile) loss of ``quantile`` as the ``alpha`` quantile forecast."""
    error = np.asarray(truth, dtype=float) - np.asarray(quantile, dtype=float)
    return float(np.mean(np.maximum(alpha * error, (alpha - 1) * error)))
