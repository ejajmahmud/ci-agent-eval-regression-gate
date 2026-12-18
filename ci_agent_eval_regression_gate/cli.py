"""CLI entrypoint for ci-agent-eval-regression-gate."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import EvalGateError, GateThresholds, evaluate_regression_gate, results_from_dicts


def _demo_cases() -> List[Dict[str, Any]]:
    base = [
        {"task_id": f"task_{i:02d}", "passed": i <= 14, "latency_ms": 400 + (i * 15), "cost_usd": 0.012}
        for i in range(1, 21)
    ]
    cand_pass = [
        {"task_id": f"task_{i:02d}", "passed": i <= 16, "latency_ms": 390 + (i * 14), "cost_usd": 0.011}
        for i in range(1, 21)
    ]
    cand_reg = [
        {"task_id": f"task_{i:02d}", "passed": i <= 6, "latency_ms": 950 + (i * 30), "cost_usd": 0.025}
        for i in range(1, 21)
    ]
    return [
        {"label": "improving_candidate", "baseline": base, "candidate": cand_pass},
        {"label": "regressing_candidate", "baseline": base, "candidate": cand_reg},
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="ci-agent-eval-regression-gate", description="Gate CI merges on paired agent eval regressions.")
    parser.add_argument("--demo", action="store_true", help="Run built-in passing and blocking CI gate scenarios")
    parser.add_argument("--input", type=str, help="Path to JSON bundle {baseline: [...], candidate: [...], thresholds?: {...}}")
    parser.add_argument("--max-pass-drop", type=float, default=0.02, help="Max allowed pass-rate drop (0.02 = 2%%)")
    args = parser.parse_args(argv)

    if args.demo:
        thresholds = GateThresholds(max_pass_rate_drop=args.max_pass_drop)
        out = []
        for case in _demo_cases():
            rep = evaluate_regression_gate(
                results_from_dicts(case["baseline"]),
                results_from_dicts(case["candidate"]),
                thresholds=thresholds,
            )
            out.append({"case": case["label"], "report": rep.to_dict()})
        print(json.dumps({"demo": True, "results": out}, indent=2))
        return 0

    if not args.input:
        parser.error("Provide --input <file.json> or --demo")

    try:
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
        th_raw = dict(data.get("thresholds") or {})
        th_raw.setdefault("max_pass_rate_drop", args.max_pass_drop)
        thresholds = GateThresholds(**th_raw)
        rep = evaluate_regression_gate(
            results_from_dicts(data["baseline"]),
            results_from_dicts(data["candidate"]),
            thresholds=thresholds,
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError, EvalGateError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(rep.to_dict(), indent=2))
    return 0 if rep.passed_gate else 1


if __name__ == "__main__":
    raise SystemExit(main())
