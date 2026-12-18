"""CI Agent Eval Regression Gate: paired McNemar significance, p95 latency, and cost merge gating."""
from .core import (
    EvalGateError,
    EvalTaskResult,
    GateReport,
    GateThresholds,
    GateViolation,
    evaluate_regression_gate,
    mcnemar_exact_test,
    percentile,
    results_from_dicts,
)

__version__ = "0.1.0"
__all__ = [
    "EvalGateError",
    "EvalTaskResult",
    "GateReport",
    "GateThresholds",
    "GateViolation",
    "evaluate_regression_gate",
    "mcnemar_exact_test",
    "percentile",
    "results_from_dicts",
]
