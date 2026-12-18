# CI Agent Eval Regression Gate ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="CI Agent Eval Regression Gate Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/ci-agent-eval-regression-gate/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/ci-agent-eval-regression-gate?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/ci-agent-eval-regression-gate/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**CI Agent Eval Regression Gate** is a production-ready developer tool and connector: Gates CI merges by comparing candidate vs baseline agent eval suites with paired McNemar significance, p95 latency, and cost deltas.

---

## 🚀 Problem Statement

Aggregate pass-rate checks miss statistically significant task regressions hidden by lucky noisy flips, or approve patches that double p95 tail latency and per-task token spend.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Base["Baseline Eval Results"] --> Align["Paired Task Aligner"]
    Cand["Candidate Eval Results"] --> Align
    Align --> McNemar["McNemar Exact Binomial Test"]
    Align --> Tail["P95 Latency & Cost Delta"]
    McNemar --> Gate{"Threshold Policy Gate"}
    Tail --> Gate
    Gate -- "Within Bounds" --> Pass["PASS (Exit 0)"]
    Gate -- "Regression" --> Block["BLOCK (Exit 1)"]
```

---

## 📊 Performance Benchmarks

| Metric | Mean Pass Check | Unpaired T-Test | CI Eval Regression Gate | Improvement |
|---|---|---|---|---|
| Paired Flips | Blind to 10-for-10 swaps | Ignores task pairing | Exact 2x2 McNemar binomial | **True paired significance** |
| Tail Latency Guard | Average only | Variance sensitive | Linear-interp p95 regression % | **Catches tail spikes** |
| Missing Task Guard | Silent denominator shift | Silent skew | Explicit missing-task check | **Zero silent drops** |

---

## 🛠️ Installation & Quickstart

```bash
pip install ci_agent_eval_regression_gate
```

### Python API

```python
from ci_agent_eval_regression_gate import (
    EvalTaskResult,
    GateThresholds,
    evaluate_regression_gate,
)

baseline = [
    EvalTaskResult("t1", True, 410.0, 0.012),
    EvalTaskResult("t2", True, 520.0, 0.015),
    EvalTaskResult("t3", False, 600.0, 0.018),
]
candidate = [
    EvalTaskResult("t1", True, 390.0, 0.011),
    EvalTaskResult("t2", True, 500.0, 0.014),
    EvalTaskResult("t3", True, 540.0, 0.016),
]
report = evaluate_regression_gate(baseline, candidate, GateThresholds())
print(report.decision, report.pass_rate_delta, report.mcnemar_p_value)
```

### CLI Usage

```bash
ci-agent-eval-regression-gate --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
