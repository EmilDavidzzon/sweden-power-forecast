"""Names used in the report: how models and zones are written, and how macros are called.

LaTeX macro names hold letters only, so ``gbm_v1`` in ``SE3`` becomes ``GbmSEthree``
and its live mean absolute error ``\\LiveMaeGbmSEthree``.
"""

from __future__ import annotations

ZONES = ("SE1", "SE2", "SE3", "SE4")
ZONE_MACRO = {"SE1": "SEone", "SE2": "SEtwo", "SE3": "SEthree", "SE4": "SEfour", "all": "All"}
MODELS = (
    "naive_d7",
    "naive_sd",
    "lear_v1",
    "gbm_v1",
    "gbm_adaptive_v1",
    "ensemble_v1",
    "claude_v1",
)
MODEL_MACRO = {
    "naive_d7": "NaiveWeek",
    "naive_sd": "NaiveSim",
    "lear_v1": "Lear",
    "gbm_v1": "Gbm",
    "gbm_adaptive_v1": "GbmAda",
    "ensemble_v1": "Ensemble",
    "claude_v1": "Claude",
}
MODEL_TEXT = {
    "naive_d7": "Naive last week",
    "naive_sd": "Naive similar day",
    "lear_v1": "LEAR",
    "gbm_v1": "GBM",
    "gbm_adaptive_v1": "GBM adaptive",
    "ensemble_v1": "Ensemble",
    "claude_v1": "Claude",
}
INTERVAL_MODELS = ("gbm_v1", "gbm_adaptive_v1", "claude_v1")
# line style and marker: the figures must also be readable in greyscale
MODEL_LINE = {
    "naive_d7": (":", "x"),
    "naive_sd": ("--", "+"),
    "lear_v1": ("-", "s"),
    "gbm_v1": ("-", "o"),
    "gbm_adaptive_v1": ("--", "o"),
    "ensemble_v1": ("-", "^"),
    "claude_v1": ("-.", "D"),
}
DIGIT_WORDS = ("Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")


def letters(text: object) -> str:
    """Digits spelled out and everything else that is not a letter dropped: ``56`` -> ``FiveSix``."""
    return "".join(
        DIGIT_WORDS[int(c)] if c.isdigit() else c for c in str(text) if c.isascii() and c.isalnum()
    )


def model_zone(model_id: str, zone: str) -> str:
    return MODEL_MACRO[model_id] + ZONE_MACRO[zone]
