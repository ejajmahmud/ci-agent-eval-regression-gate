"""Unit tests for ci-agent-eval-regression-gate."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ci_agent_eval_regression_gate import (
    EvalGateError,
    EvalTaskResult,
    GateThresholds,
    evaluate_regression_gate,
    mcnemar_exact_test,
    percentile,
)
from ci_agent_eval_regression_gate.cli import main as cli_main


class TestCiAgentEvalRegressionGate(unittest.TestCase):
    def test_passing_improvement_passes_gate(self) -> None:
        base = [EvalTaskResult(f"t{i}", i < 7, 300.0 + i * 10, 0.01) for i in range(10)]
        cand = [EvalTaskResult(f"t{i}", i < 9, 290.0 + i * 10, 0.01) for i in range(10)]
        rep = evaluate_regression_gate(base, cand)
        self.assertEqual(rep.decision, "PASS")
        self.assertTrue(rep.passed_gate)
        self.assertEqual(rep.improvements_n01, 2)
        self.assertEqual(rep.regressions_n10, 0)

    def test_mcnemar_significant_regression_blocks(self) -> None:
        chi2, p = mcnemar_exact_test(0, 8)
        self.assertGreater(chi2, 5.0)
        self.assertLess(p, 0.01)
        base = [EvalTaskResult(f"t{i}", True, 200.0, 0.01) for i in range(12)]
        cand = [EvalTaskResult(f"t{i}", i >= 8, 200.0, 0.01) for i in range(12)]
        rep = evaluate_regression_gate(base, cand)
        self.assertEqual(rep.decision, "BLOCK")
        codes = {v.code for v in rep.violations}
        self.assertIn("MCNEMAR_SIGNIFICANT_REGRESSION", codes)
        self.assertIn("PASS_RATE_DROP", codes)

    def test_p95_latency_and_cost_regression_block(self) -> None:
        self.assertEqual(percentile([10.0, 20.0, 30.0, 40.0], 50.0), 25.0)
        base = [EvalTaskResult(f"t{i}", True, 100.0, 0.01) for i in range(10)]
        cand = [EvalTaskResult(f"t{i}", True, 250.0 if i == 9 else 100.0, 0.02) for i in range(10)]
        rep = evaluate_regression_gate(base, cand, GateThresholds(max_p95_latency_regression_pct=20.0, max_cost_regression_pct=15.0))
        self.assertFalse(rep.passed_gate)
        codes = {v.code for v in rep.violations}
        self.assertIn("P95_LATENCY_REGRESSION", codes)
        self.assertIn("COST_REGRESSION", codes)

    def test_task_mismatch_and_duplicate_id_errors(self) -> None:
        base = [EvalTaskResult("t1", True, 100.0, 0.01), EvalTaskResult("t2", True, 100.0, 0.01)]
        cand = [EvalTaskResult("t1", True, 100.0, 0.01), EvalTaskResult("t3", True, 100.0, 0.01)]
        rep = evaluate_regression_gate(base, cand)
        self.assertEqual(rep.decision, "BLOCK")
        self.assertEqual(rep.missing_in_candidate, ("t2",))
        self.assertEqual(rep.extra_in_candidate, ("t3",))
        with self.assertRaises(EvalGateError):
            evaluate_regression_gate([EvalTaskResult("dup", True), EvalTaskResult("dup", False)], cand)

    def test_cli_demo_and_input_exit_codes(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["results"][0]["report"]["decision"], "PASS")
        self.assertEqual(parsed["results"][1]["report"]["decision"], "BLOCK")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "evals.json"
            p.write_text(
                json.dumps({
                    "baseline": [{"task_id": "a", "passed": True, "latency_ms": 100, "cost_usd": 0.01}],
                    "candidate": [{"task_id": "a", "passed": True, "latency_ms": 105, "cost_usd": 0.01}],
                }),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc_ok = cli_main(["--input", str(p)])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(json.loads(out.getvalue())["passed_gate"])
