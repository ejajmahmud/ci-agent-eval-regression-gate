"""Core paired regression gating logic with McNemar test, p95 latency, and cost checks."""
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


class EvalGateError(ValueError):
    """Raised when eval suites are malformed or contain duplicate/invalid records."""


@dataclass(frozen=True)
class EvalTaskResult:
    """Outcome, latency, and cost for a single evaluated benchmark task."""

    task_id: str
    passed: bool
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    tokens: int = 0


@dataclass(frozen=True)
class GateThresholds:
    """Policy thresholds controlling CI merge PASS / WARN / BLOCK decisions."""

    max_pass_rate_drop: float = 0.02
    max_p95_latency_regression_pct: float = 25.0
    max_cost_regression_pct: float = 20.0
    mcnemar_alpha: float = 0.05
    block_on_stat_sig_regression: bool = True
    require_exact_task_match: bool = True
    min_paired_tasks: int = 1


@dataclass(frozen=True)
class GateViolation:
    """Specific threshold or statistical check breached by candidate suite."""

    code: str
    severity: str
    message: str
    observed: float
    threshold: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "observed": self.observed,
            "threshold": self.threshold,
        }


@dataclass(frozen=True)
class GateReport:
    """Full paired comparison report and CI merge gate verdict."""

    decision: str
    passed_gate: bool
    paired_tasks: int
    missing_in_candidate: Tuple[str, ...]
    extra_in_candidate: Tuple[str, ...]
    baseline_pass_rate: float
    candidate_pass_rate: float
    pass_rate_delta: float
    improvements_n01: int
    regressions_n10: int
    mcnemar_chi2: float
    mcnemar_p_value: float
    baseline_p95_ms: float
    candidate_p95_ms: float
    p95_latency_regression_pct: float
    baseline_mean_cost_usd: float
    candidate_mean_cost_usd: float
    cost_regression_pct: float
    violations: Tuple[GateViolation, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "decision": self.decision,
            "passed_gate": self.passed_gate,
            "paired_tasks": self.paired_tasks,
            "missing_in_candidate": list(self.missing_in_candidate),
            "extra_in_candidate": list(self.extra_in_candidate),
            "baseline_pass_rate": self.baseline_pass_rate,
            "candidate_pass_rate": self.candidate_pass_rate,
            "pass_rate_delta": self.pass_rate_delta,
            "improvements_n01": self.improvements_n01,
            "regressions_n10": self.regressions_n10,
            "mcnemar_chi2": self.mcnemar_chi2,
            "mcnemar_p_value": self.mcnemar_p_value,
            "baseline_p95_ms": self.baseline_p95_ms,
            "candidate_p95_ms": self.candidate_p95_ms,
            "p95_latency_regression_pct": self.p95_latency_regression_pct,
            "baseline_mean_cost_usd": self.baseline_mean_cost_usd,
            "candidate_mean_cost_usd": self.candidate_mean_cost_usd,
            "cost_regression_pct": self.cost_regression_pct,
            "violations": [v.to_dict() for v in self.violations],
        }


def percentile(values: Sequence[float], q: float) -> float:
    """Compute linear-interpolated percentile q in [0, 100]."""
    if not values:
        return 0.0
    if q < 0.0 or q > 100.0:
        raise EvalGateError("percentile q must be between 0 and 100")
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def mcnemar_exact_test(n01_improvements: int, n10_regressions: int) -> Tuple[float, float]:
    """Return (continuity_corrected_chi2, two_sided_exact_binomial_p_value)."""
    if n01_improvements < 0 or n10_regressions < 0:
        raise EvalGateError("discordant counts must be non-negative")
    n = n01_improvements + n10_regressions
    if n == 0:
        return 0.0, 1.0
    chi2 = ((max(0.0, abs(n01_improvements - n10_regressions) - 1.0)) ** 2) / float(n)
    k = min(n01_improvements, n10_regressions)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) * (0.5 ** n)
    p_val = min(1.0, 2.0 * tail)
    return round(chi2, 6), round(p_val, 8)


def results_from_dicts(raw: Sequence[Dict[str, Any]]) -> List[EvalTaskResult]:
    """Parse JSON dicts into EvalTaskResult objects."""
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise EvalGateError("eval results must be a list of objects")
    out: List[EvalTaskResult] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or "task_id" not in item:
            raise EvalGateError(f"eval record at index {idx} must be a dict with 'task_id'")
        out.append(
            EvalTaskResult(
                task_id=str(item["task_id"]),
                passed=bool(item.get("passed", False)),
                latency_ms=float(item.get("latency_ms", 0.0)),
                cost_usd=float(item.get("cost_usd", 0.0)),
                tokens=int(item.get("tokens", 0)),
            )
        )
    return out


def _index_unique(results: Sequence[EvalTaskResult], label: str) -> Dict[str, EvalTaskResult]:
    indexed: Dict[str, EvalTaskResult] = {}
    for item in results:
        if item.task_id in indexed:
            raise EvalGateError(f"duplicate task_id '{item.task_id}' in {label}")
        indexed[item.task_id] = item
    return indexed


def _pct_increase(baseline_val: float, candidate_val: float) -> float:
    if baseline_val <= 0.0:
        return 0.0 if candidate_val <= 0.0 else 100.0
    return ((candidate_val - baseline_val) / baseline_val) * 100.0


def evaluate_regression_gate(
    baseline: Sequence[EvalTaskResult],
    candidate: Sequence[EvalTaskResult],
    thresholds: Optional[GateThresholds] = None,
) -> GateReport:
    """Compare candidate against baseline eval results and emit a CI gate decision."""
    cfg = thresholds or GateThresholds()
    base_map = _index_unique(baseline, "baseline")
    cand_map = _index_unique(candidate, "candidate")

    missing = tuple(sorted(k for k in base_map if k not in cand_map))
    extra = tuple(sorted(k for k in cand_map if k not in base_map))
    paired_ids = sorted(k for k in base_map if k in cand_map)

    violations: List[GateViolation] = []
    if cfg.require_exact_task_match and (missing or extra):
        violations.append(
            GateViolation(
                code="TASK_SET_MISMATCH",
                severity="block",
                message=f"Task mismatch: missing={len(missing)}, extra={len(extra)}",
                observed=float(len(missing) + len(extra)),
                threshold=0.0,
            )
        )

    if len(paired_ids) < cfg.min_paired_tasks:
        raise EvalGateError(f"Need at least {cfg.min_paired_tasks} paired tasks, got {len(paired_ids)}")

    n_paired = len(paired_ids)
    base_passes = sum(1 for tid in paired_ids if base_map[tid].passed)
    cand_passes = sum(1 for tid in paired_ids if cand_map[tid].passed)
    base_rate = round(base_passes / float(n_paired), 6)
    cand_rate = round(cand_passes / float(n_paired), 6)
    delta = round(cand_rate - base_rate, 6)

    n01 = sum(1 for tid in paired_ids if (not base_map[tid].passed) and cand_map[tid].passed)
    n10 = sum(1 for tid in paired_ids if base_map[tid].passed and (not cand_map[tid].passed))
    chi2, p_val = mcnemar_exact_test(n01, n10)

    if -delta > cfg.max_pass_rate_drop:
        violations.append(
            GateViolation(
                code="PASS_RATE_DROP",
                severity="block",
                message=f"Pass rate dropped by {-delta:.4f} (allowed {cfg.max_pass_rate_drop:.4f})",
                observed=round(-delta, 6),
                threshold=cfg.max_pass_rate_drop,
            )
        )

    if n10 > n01 and p_val <= cfg.mcnemar_alpha:
        violations.append(
            GateViolation(
                code="MCNEMAR_SIGNIFICANT_REGRESSION",
                severity="block" if cfg.block_on_stat_sig_regression else "warn",
                message=f"Significant regression (n10={n10} > n01={n01}, p={p_val:.6f})",
                observed=p_val,
                threshold=cfg.mcnemar_alpha,
            )
        )

    base_p95 = round(percentile([base_map[t].latency_ms for t in paired_ids], 95.0), 3)
    cand_p95 = round(percentile([cand_map[t].latency_ms for t in paired_ids], 95.0), 3)
    p95_reg_pct = round(_pct_increase(base_p95, cand_p95), 3)
    if p95_reg_pct > cfg.max_p95_latency_regression_pct:
        violations.append(
            GateViolation(
                code="P95_LATENCY_REGRESSION",
                severity="block",
                message=f"p95 latency increased by {p95_reg_pct:.2f}% (limit {cfg.max_p95_latency_regression_pct:.2f}%)",
                observed=p95_reg_pct,
                threshold=cfg.max_p95_latency_regression_pct,
            )
        )

    base_cost = round(sum(base_map[t].cost_usd for t in paired_ids) / float(n_paired), 6)
    cand_cost = round(sum(cand_map[t].cost_usd for t in paired_ids) / float(n_paired), 6)
    cost_reg_pct = round(_pct_increase(base_cost, cand_cost), 3)
    if cost_reg_pct > cfg.max_cost_regression_pct:
        violations.append(
            GateViolation(
                code="COST_REGRESSION",
                severity="block",
                message=f"Mean cost/task increased by {cost_reg_pct:.2f}% (limit {cfg.max_cost_regression_pct:.2f}%)",
                observed=cost_reg_pct,
                threshold=cfg.max_cost_regression_pct,
            )
        )

    has_block = any(v.severity == "block" for v in violations)
    has_warn = any(v.severity == "warn" for v in violations)
    decision = "BLOCK" if has_block else ("WARN" if has_warn else "PASS")

    return GateReport(
        decision=decision,
        passed_gate=(decision != "BLOCK"),
        paired_tasks=n_paired,
        missing_in_candidate=missing,
        extra_in_candidate=extra,
        baseline_pass_rate=base_rate,
        candidate_pass_rate=cand_rate,
        pass_rate_delta=delta,
        improvements_n01=n01,
        regressions_n10=n10,
        mcnemar_chi2=chi2,
        mcnemar_p_value=p_val,
        baseline_p95_ms=base_p95,
        candidate_p95_ms=cand_p95,
        p95_latency_regression_pct=p95_reg_pct,
        baseline_mean_cost_usd=base_cost,
        candidate_mean_cost_usd=cand_cost,
        cost_regression_pct=cost_reg_pct,
        violations=tuple(violations),
    )
