"""Offline hand-derived proof cases frozen separately from the IV-C regression set."""
import json
from collections import Counter

import sympy as sp

from mie.math_engine import MathVerificationEngine
from mie.math_semantic import parse_to_canonical_ir

# (category, left, right, expected equivalence). Every case stays in the denominator.
CASES = [
    ("domain", r"\ln(x^2+1)", r"\ln(1+x^2)", True),
    ("domain", r"\frac{x^2+2x+1}{x+1}", "x+1", False),
    ("domain", r"\frac{x^2-16}{x+4}", r"x-4, x\ne -4", True),
    ("domain", r"\sqrt{9-x^2}", r"\sqrt{9-x^2}, x<3", False),
    ("domain", r"\ln(x-4)", r"\ln(x-4), x>4", True),
    ("domain", r"\sqrt{x^2+2x+1}", "x+1", False),
    ("solution", "x^2=25", r"\{-5,5\}", True),
    ("solution", "x^2=25", r"\{5\}", False),
    ("solution", r"\sqrt{2x+3}=x", "x=3", True),
    ("solution", r"\sqrt{2x+3}=x", "x^2=2x+3", False),
    ("complex", "(1-2i)^2", "-3-4i", True),
    ("complex", "(1-2i)^2", "-3+4i", False),
    ("branch", r"\begin{cases}0 & x<1 \\ 1 & x\ge 1\end{cases}",
               r"\begin{cases}0 & x\le 1 \\ 1 & x>1\end{cases}", False),
    ("branch", r"\begin{cases}-x & x<0 \\ x & x\ge 0\end{cases}", r"\left|x\right|", True),
    ("proof", r"(x+1)^3-(x-1)^3", "6x^2+2", True),
    ("proof", r"x(x-1)(x+1)(x-2)(x+2)", "0", False),
]


def domain_ledger_audit(engine):
    # Individual expected guards (including tautologies) on each operand of the
    # six domain pairs. These exact sets are derived from the original operators.
    real = sp.S.Reals
    ge = sp.Interval(-3, 3)
    positive = sp.Interval.open(4, sp.oo)
    expected = [
        [[("log_positive", real)], [("log_positive", real)]],
        [[("denominator", real - sp.FiniteSet(-1))], []],
        [[("denominator", real - sp.FiniteSet(-4))], [("side_condition", real - sp.FiniteSet(-4))]],
        [[("even_root_nonnegative", ge)], [("even_root_nonnegative", ge), ("side_condition", sp.Interval.open(-sp.oo, 3))]],
        [[("log_positive", positive)], [("log_positive", positive), ("side_condition", positive)]],
        [[("even_root_nonnegative", real)], []],
    ]
    retained = total = 0
    for (_, left, right, _), pair in zip(CASES[:6], expected, strict=True):
        verdict = engine.verify_equivalence(left, right)
        for expr, guards in zip((left, right), pair, strict=True):
            ir = parse_to_canonical_ir(expr)
            for kind, allowed in guards:
                total += 1
                for guard in ir.constraints:
                    actual_kind = guard.kind.value
                    if actual_kind not in {kind, *({"denominator_nonzero", "removable_singularity"} if kind == "denominator" else set())}:
                        continue
                    domain = engine._effective_domain_from_constraints([guard], sp.Symbol("x", real=True), real)
                    if domain == allowed and f"{actual_kind}:{guard.condition_latex}" in verdict.constraints_checked:
                        retained += 1
                        break
    return {"retained": retained, "expected": total}


def main():
    counts = Counter()
    outcomes = []
    engine = MathVerificationEngine()
    for kind, left, right, expected in CASES:
        result = engine.verify_equivalence(left, right)
        actual = {"proved_correct": True, "proved_incorrect": False}.get(result.status.value)
        outcome = "abstained" if actual is None else "correct" if actual == expected else "fp" if actual else "fn"
        counts[outcome] += 1
        outcomes.append({"kind": kind, "status": result.status.value, "outcome": outcome})
    total = len(outcomes)
    decided = total - counts["abstained"]
    errors = counts["fp"] + counts["fn"]
    domain_cases = [r for r in outcomes if r["kind"] == "domain"]
    print(json.dumps({
        "total": total, "counts": counts, "outcomes": outcomes,
        "proof_coverage": decided / total, "decided_accuracy": counts["correct"] / decided if decided else None,
        "false_positives": counts["fp"], "false_negatives": counts["fn"],
        "wrong_proof_rate": errors / total, "severe_math_error_rate": errors / total,
        "abstention_rate": counts["abstained"] / total,
        "domain_correct_over_all": sum(r["outcome"] == "correct" for r in domain_cases) / len(domain_cases),
        "condition_retention": domain_ledger_audit(engine),
    }, indent=2))


if __name__ == "__main__":
    main()
