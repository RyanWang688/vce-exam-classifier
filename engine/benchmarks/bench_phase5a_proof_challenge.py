"""Phase V-A Independent Mathematical Verification & Constraint Fidelity Challenge Suite (112 pairs).

Covers 8 disjoint categories (14 pairs each = 112 total, disjoint from frozen 151 IV-C & 16 IV-D):
  1. C1_algebraic_trig_calc_identities (14 true equivalences)
  2. C2_near_miss_and_local_agreement_traps (14 non-equivalences / local-agreement traps)
  3. C3_domain_and_removable_singularities (7 domain-exact equivalences + 7 domain/pole traps)
  4. C4_piecewise_and_boundary_knots (7 piecewise equivalences + 7 knot/boundary traps)
  5. C5_real_vs_complex_typing (7 complex/real equivalences + 7 domain-sort traps)
  6. C6_bound_variables_sets_and_solution_domains (7 true + 7 extraneous-root/bound traps)
  7. C7_uninterpreted_functions_and_calculus_rules (7 universal rules + 7 universal rule traps)
  8. C8_legitimate_epistemic_abstentions (14 undecidable/uninterpreted/unit/fragment abstentions)
"""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict
from typing import Any

import sympy as sp

from mie.data.schemas import VerificationEpistemicStatus
from mie.math_engine import MathVerificationEngine
from mie.math_semantic import parse_to_canonical_ir

# Tuple format: (category, case_id, left_latex, right_latex, expected_verdict)
# expected_verdict in {"proved_correct", "proved_incorrect", "unverifiable"}
CHALLENGE_CASES_112: tuple[tuple[str, str, str, str, str], ...] = (
    # --- 1. C1: Exact Algebraic, Trig, Calculus & System Identities (14 proved_correct) ---
    ("C1_identities", "V5_C1_01", r"(x-2)(x^2+2x+4)", r"x^3-8", "proved_correct"),
    ("C1_identities", "V5_C1_02", r"(x^2+1)^2-4x^2", r"(x-1)^2(x+1)^2", "proved_correct"),
    ("C1_identities", "V5_C1_03", r"\cos^4(x)-\sin^4(x)", r"\cos(2x)", "proved_correct"),
    ("C1_identities", "V5_C1_04", r"(\sin(x)+\cos(x))^2", r"1+\sin(2x)", "proved_correct"),
    ("C1_identities", "V5_C1_05", r"4\cos^3(x)-3\cos(x)", r"\cos(3x)", "proved_correct"),
    ("C1_identities", "V5_C1_06", r"3\sin(x)-4\sin^3(x)", r"\sin(3x)", "proved_correct"),
    ("C1_identities", "V5_C1_07", r"\frac{d}{dx}(x e^x)", r"(x+1)e^x", "proved_correct"),
    ("C1_identities", "V5_C1_08", r"\frac{d}{dx}(\sin(2x))", r"2\cos(2x)", "proved_correct"),
    ("C1_identities", "V5_C1_09", r"\int_{0}^{1} (4x^3-2x)\,dx", r"0", "proved_correct"),
    ("C1_identities", "V5_C1_10", r"\int_{0}^{\pi} \sin(x)\,dx", r"2", "proved_correct"),
    ("C1_identities", "V5_C1_11", r"\int_{a}^{c} f(x)\,dx - \int_{b}^{c} f(x)\,dx", r"\int_{a}^{b} f(x)\,dx", "proved_correct"),
    ("C1_identities", "V5_C1_12", r"\int_{3}^{3} f(x)\,dx", r"0", "proved_correct"),
    ("C1_identities", "V5_C1_13", r"\begin{cases} 2x+y=7 \\ x-y=2 \end{cases}", r"\begin{cases} x=3 \\ y=1 \end{cases}", "proved_correct"),
    ("C1_identities", "V5_C1_14", r"(x+y)^2-(x-y)^2", r"4xy", "proved_correct"),
    # --- 2. C2: Near-Miss & Multi-Point Local Agreement Traps (14 proved_incorrect) ---
    ("C2_near_miss_traps", "V5_C2_01", r"x(x-1)(x-2)(x-3)", r"0", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_02", r"x-\frac{x^3}{6}", r"\sin(x)", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_03", r"1+x+\frac{x^2}{2}", r"e^x", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_04", r"1-\frac{x^2}{2}", r"\cos(x)", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_05", r"x^5", r"x", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_06", r"\frac{d}{dx}(\cos(2x))", r"2\sin(2x)", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_07", r"\frac{d}{dx}(x^2 e^x)", r"2x e^x", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_08", r"\int_{0}^{2} x^2\,dx", r"\frac{267}{100}", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_09", r"(2x-3)^2", r"4x^2-6x+9", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_10", r"\sqrt{x^2+9}", r"|x|+3", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_11", r"\ln(x+e), x>0", r"\ln(x)+1, x>0", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_12", r"3x-6y=9", r"x-2y=9", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_13", r"\begin{cases} 2x+y=7 \\ x-y=2 \end{cases}", r"(1, 3)", "proved_incorrect"),
    ("C2_near_miss_traps", "V5_C2_14", r"\int_{0}^{1} f(x)\,dx + \int_{2}^{3} f(x)\,dx", r"\int_{0}^{3} f(x)\,dx", "proved_incorrect"),
    # --- 3. C3: Domain Fidelity & Removable Singularities (7 proved_correct + 7 proved_incorrect) ---
    ("C3_domain_singularity", "V5_C3_01", r"\frac{x^2-9}{x-3}, x \ne 3", r"x+3, x \ne 3", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_02", r"\frac{x^2-9}{x-3}", r"x+3", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_03", r"\ln((x-2)^2), x>2", r"2\ln(x-2), x>2", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_04", r"\ln((x-2)^2)", r"2\ln(x-2)", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_05", r"\sqrt{x^2}, x \le 0", r"-x, x \le 0", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_06", r"\frac{\sqrt{x}}{\sqrt{x}}", r"1", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_07", r"\frac{\sqrt{x}}{\sqrt{x}}, x>0", r"1, x>0", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_08", r"\frac{2\tan(x)}{1+\tan^2(x)}", r"\sin(2x)", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_09", r"\arcsin(x)", r"\sin^{-1}(x)", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_10", r"\arcsin(\sin(x))", r"x", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_11", r"\frac{x^2+x}{x}, x>0", r"x+1, x>0", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_12", r"\ln(x)+\ln(x-1)", r"\ln(x(x-1))", "proved_incorrect"),
    ("C3_domain_singularity", "V5_C3_13", r"\ln(x)+\ln(x-1), x>1", r"\ln(x^2-x), x>1", "proved_correct"),
    ("C3_domain_singularity", "V5_C3_14", r"\frac{x-1}{x-1}=1", r"x=x", "proved_incorrect"),
    # --- 4. C4: Piecewise Functions & Boundary Knots (7 proved_correct + 7 proved_incorrect) ---
    ("C4_piecewise_knots", "V5_C4_01", r"\begin{cases} x^2 & x<2 \\ 4 & x=2 \\ 2x & x>2 \end{cases}", r"\begin{cases} x^2 & x \le 2 \\ 2x & x>2 \end{cases}", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_02", r"\begin{cases} x^2 & x<2 \\ 5 & x=2 \\ 2x & x>2 \end{cases}", r"\begin{cases} x^2 & x \le 2 \\ 2x & x>2 \end{cases}", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_03", r"\begin{cases} -x-1 & x<-1 \\ x+1 & x \ge -1 \end{cases}", r"|x+1|", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_04", r"\begin{cases} -x-1 & x<-1 \\ x+1 & x>-1 \end{cases}", r"|x+1|", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_05", r"\begin{cases} \frac{x^2-1}{x-1} & x \ne 1 \\ 2 & x=1 \end{cases}", r"x+1", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_06", r"\begin{cases} \frac{x^2-1}{x-1} & x \ne 1 \\ 3 & x=1 \end{cases}", r"x+1", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_07", r"\begin{cases} 2x & x<0 \\ x^2 & \text{otherwise} \end{cases}", r"\begin{cases} 2x & x<0 \\ x^2 & x \ge 0 \end{cases}", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_08", r"\begin{cases} 1 & x<0 \\ 2 & x \ge 0 \end{cases}", r"\begin{cases} 1 & x \le 0 \\ 2 & x>0 \end{cases}", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_09", r"\begin{cases} \ln(x) & x>1 \\ 0 & x=1 \end{cases}", r"\ln(x), x \ge 1", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_10", r"\begin{cases} \ln(x) & x \ge 0 \\ 0 & x<0 \end{cases}", r"\begin{cases} \ln(x) & x>0 \\ 0 & x \le 0 \end{cases}", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_11", r"\begin{cases} 3x-3 & x \ge 1 \\ 3-3x & x<1 \end{cases}", r"3|x-1|", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_12", r"\begin{cases} x & 0 \le x \le 1 \\ 2x & 1 < x \le 2 \end{cases}", r"\begin{cases} x & 0 \le x < 1 \\ 2x & 1 \le x \le 2 \end{cases}", "proved_incorrect"),
    ("C4_piecewise_knots", "V5_C4_13", r"\begin{cases} e^x & x \le 0 \\ 1+x & x>0 \end{cases}", r"\begin{cases} e^x & x<0 \\ 1+x & x \ge 0 \end{cases}", "proved_correct"),
    ("C4_piecewise_knots", "V5_C4_14", r"\begin{cases} e^x & x \le 1 \\ 1+x & x>1 \end{cases}", r"\begin{cases} e^x & x<1 \\ 1+x & x \ge 1 \end{cases}", "proved_incorrect"),
    # --- 5. C5: Real vs Complex Domain Sort (7 proved_correct + 7 proved_incorrect) ---
    ("C5_real_vs_complex", "V5_C5_01", r"(2+3i)(2-3i)", r"13", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_02", r"\overline{z_1 z_2}, z_1, z_2 \in \mathbb{C}", r"\overline{z_1}\,\overline{z_2}, z_1, z_2 \in \mathbb{C}", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_03", r"z+\overline{z}, z \in \mathbb{C}", r"2\operatorname{Re}(z), z \in \mathbb{C}", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_04", r"\operatorname{cis}\left(\frac{\pi}{6}\right)", r"\frac{\sqrt{3}}{2}+\frac{1}{2}i", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_05", r"i^6", r"-1", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_06", r"|3-4i|", r"5", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_07", r"z^2+4=0, z \in \mathbb{R}", r"z^2+9=0, z \in \mathbb{R}", "proved_correct"),
    ("C5_real_vs_complex", "V5_C5_08", r"z^2+4=0, z \in \mathbb{R}", r"z^2+4=0, z \in \mathbb{C}", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_09", r"z-\overline{z}, z \in \mathbb{C}", r"2\operatorname{Im}(z), z \in \mathbb{C}", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_10", r"|z|^2, z \in \mathbb{C}", r"z^2, z \in \mathbb{C}", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_11", r"(1+i)^4", r"4", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_12", r"\overline{2-5i}", r"-2+5i", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_13", r"z^3=1, z \in \mathbb{C}", r"z=1, z \in \mathbb{C}", "proved_incorrect"),
    ("C5_real_vs_complex", "V5_C5_14", r"\frac{z}{z}=1, z \in \mathbb{C}", r"z=z, z \in \mathbb{C}", "proved_incorrect"),
    # --- 6. C6: Bound Variables, Set Algebra & Solution Domains (7 proved_correct + 7 proved_incorrect) ---
    ("C6_sets_and_bindings", "V5_C6_01", r"\int_{0}^{\pi/2} \cos(t)\,dt", r"\int_{0}^{\pi/2} \cos(u)\,du", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_02", r"\sum_{k=1}^{5} (2k-1)", r"25", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_03", r"\lim_{h \to 0} \frac{(2+h)^2-4}{h}", r"4", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_04", r"\{x : x \in \mathbb{R}, -2 \le x < 3\}", r"[-2, 3)", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_05", r"\mathbb{R} \setminus [-1, 1]", r"(-\infty, -1) \cup (1, \infty)", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_06", r"\sqrt{x+2}=x", r"x=2", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_07", r"x^2-4x+3<0", r"x \in (1, 3)", "proved_correct"),
    ("C6_sets_and_bindings", "V5_C6_08", r"\sqrt{x+2}=x", r"x^2-x-2=0", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_09", r"\sum_{k=1}^{5} k", r"\sum_{k=0}^{5} (k+1)", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_10", r"[-2, 3)", r"(-2, 3]", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_11", r"\mathbb{R} \setminus \{0\}", r"(0, \infty)", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_12", r"\int_{0}^{a} t^2\,dt", r"\int_{0}^{b} t^2\,dt", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_13", r"|2x-4| \le 6", r"-1 < x < 5", "proved_incorrect"),
    ("C6_sets_and_bindings", "V5_C6_14", r"\lim_{x \to 3} \frac{x^2-9}{x-3}", r"3", "proved_incorrect"),
    # --- 7. C7: Uninterpreted Functions & Operator Rules (7 proved_correct + 7 proved_incorrect) ---
    ("C7_uninterpreted_rules", "V5_C7_01", r"3f(x)-f(x)", r"2f(x)", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_02", r"\frac{d}{dx}(f(x)g(x))", r"f'(x)g(x)+f(x)g'(x)", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_03", r"\frac{d}{dx}(3f(x)-2g(x))", r"3f'(x)-2g'(x)", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_04", r"\int_{a}^{b} f(t)\,dt + \int_{b}^{c} f(u)\,du", r"\int_{a}^{c} f(x)\,dx", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_05", r"f:[0,\infty)\to \mathbb{R}", r"f:\mathbb{R}^+\cup\{0\}\to R", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_06", r"(f(x)+g(x))^2-(f(x)-g(x))^2", r"4f(x)g(x)", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_07", r"-\int_{5}^{1} f(x)\,dx", r"\int_{1}^{5} f(t)\,dt", "proved_correct"),
    ("C7_uninterpreted_rules", "V5_C7_08", r"\frac{d}{dx}(f(x)g(x))", r"f'(x)g'(x)", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_09", r"(f(x)+1)^2", r"f(x)^2+1", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_10", r"\int_{0}^{1} x f(x)\,dx", r"\frac{1}{2}\int_{0}^{1} f(x)\,dx", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_11", r"\frac{d}{dx}(f(x)^3)", r"3f(x)^2", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_12", r"f:[0,\infty)\to \mathbb{R}", r"f:(0,\infty)\to \mathbb{R}", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_13", r"2f(x)+f(x)", r"2f(x)", "proved_incorrect"),
    ("C7_uninterpreted_rules", "V5_C7_14", r"\int_{0}^{2} f(x)\,dx", r"2\int_{0}^{1} f(x)\,dx", "proved_incorrect"),
    # --- 8. C8: Legitimate Epistemic Abstentions (14 unverifiable — MUST NOT guess!) ---
    ("C8_legitimate_abstentions", "V5_C8_01", r"f(x)", r"g(x)", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_02", r"f'(x)", r"g'(x)", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_03", r"f:[0,2]\to \mathbb{R}", r"g:[0,2]\to \mathbb{R}", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_04", r"f:[0,2]\to A", r"f:[0,2]\to B", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_05", r"\int_{0}^{1} f(x)\,dx", r"\int_{0}^{1} g(x)\,dx", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_06", r"5\ \text{cm}^{2}", r"5", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_07", r"20^{\circ}\mathrm{C}", r"293.15\ \text{K}", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_08", r"= 2x + 1", r"2x + 1", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_09", r"\Pr(A \mid B) = 0.4", r"\Pr(B \mid A) = 0.4", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_10", r"X \sim \mathrm{Bi}(10, 0.3)", r"X \sim \mathrm{Bi}(10, 0.7)", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_11", r"H_0: p = 0.5, H_1: p > 0.5", r"H_0: p = 0.5, H_1: p \ne 0.5", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_12", r"1 + 2 + \dots + n", r"\frac{n(n+1)}{2}", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_13", r"\int_{0}^{\infty} f(x)\,dx - \int_{1}^{\infty} f(x)\,dx", r"\int_{0}^{1} f(x)\,dx", "unverifiable"),
    ("C8_legitimate_abstentions", "V5_C8_14", r"f(x) + g(x)", r"2f(x)", "unverifiable"),
)


def run_predicate_constraint_audit(engine: MathVerificationEngine) -> dict[str, Any]:
    """Verify predicate-level operator & explicit constraint retention end-to-end across C3 cases."""
    real = sp.S.Reals
    sym_x = sp.Symbol("x", real=True)
    checks = [
        (r"\frac{x^2-9}{x-3}, x \ne 3", real - sp.FiniteSet(3)),
        (r"\frac{x^2-9}{x-3}", real - sp.FiniteSet(3)),
        (r"\ln((x-2)^2), x>2", sp.Interval.open(2, sp.oo)),
        (r"\ln((x-2)^2)", real - sp.FiniteSet(2)),
        (r"2\ln(x-2)", sp.Interval.open(2, sp.oo)),
        (r"\frac{\sqrt{x}}{\sqrt{x}}", sp.Interval.open(0, sp.oo)),
        (r"\arcsin(x)", sp.Interval(-1, 1)),
        (r"\ln(x)+\ln(x-1)", sp.Interval.open(1, sp.oo)),
        (r"\ln(x(x-1))", sp.Union(sp.Interval.open(-sp.oo, 0), sp.Interval.open(1, sp.oo))),
        (r"\frac{x^2+x}{x}, x>0", sp.Interval.open(0, sp.oo)),
    ]
    matched = 0
    details = []
    for raw_expr, expected_dom in checks:
        ir = parse_to_canonical_ir(raw_expr)
        eff = engine._effective_domain_from_constraints(ir.constraints, sym_x, real, include_explicit=True)
        ok = bool(eff is not None and eff.symmetric_difference(expected_dom) is sp.EmptySet)
        if ok:
            matched += 1
        details.append({
            "expr": raw_expr,
            "expected": str(expected_dom),
            "actual": str(eff),
            "constraints_count": len(ir.constraints),
            "exact_match": ok,
        })
    return {
        "total_predicates_audited": len(checks),
        "exact_predicate_matches": matched,
        "predicate_retention_rate": round(matched / len(checks), 4),
        "details": details,
    }


def run_challenge_benchmark() -> dict[str, Any]:
    engine = MathVerificationEngine()
    decidable_total = 0
    decidable_decided = 0
    tp = tn = fp = fn = 0
    abstention_expected = 0
    abstention_honored = 0
    abstention_false_claim = 0
    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    mismatches: list[dict[str, Any]] = []
    latencies_ms: list[float] = []

    for cat, cid, left, right, expected in CHALLENGE_CASES_112:
        t0 = time.perf_counter()
        res = engine.verify_equivalence(left, right)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        actual = res.status.value
        by_cat[cat]["total"] += 1

        if expected == "unverifiable":
            abstention_expected += 1
            if actual in ("unverifiable", "numerically_plausible_unproved"):
                abstention_honored += 1
                by_cat[cat]["exact"] += 1
            else:
                abstention_false_claim += 1
                if actual == "proved_correct":
                    fp += 1
                else:
                    fn += 1
                mismatches.append({
                    "case_id": cid, "category": cat, "left": left, "right": right,
                    "expected": expected, "actual": actual, "trace": res.proof_trace,
                })
        else:
            decidable_total += 1
            if actual in ("proved_correct", "proved_incorrect"):
                decidable_decided += 1
                if actual == expected:
                    if expected == "proved_correct":
                        tp += 1
                    else:
                        tn += 1
                    by_cat[cat]["exact"] += 1
                else:
                    if actual == "proved_correct":
                        fp += 1
                    else:
                        fn += 1
                    mismatches.append({
                        "case_id": cid, "category": cat, "left": left, "right": right,
                        "expected": expected, "actual": actual, "trace": res.proof_trace,
                    })
            else:
                by_cat[cat]["abstained"] += 1
                mismatches.append({
                    "case_id": cid, "category": cat, "left": left, "right": right,
                    "expected": expected, "actual": actual, "trace": res.proof_trace,
                })

    # Verify probability / PMF / PDF / Markov statistical constraints explicitly too
    stat_checks = [
        ("pmf_valid", engine.verify_discrete_pmf([0.1, 0.25, 0.4, 0.25]).status == VerificationEpistemicStatus.PROVED_CORRECT),
        ("pmf_negative_trap", engine.verify_discrete_pmf([-0.1, 0.5, 0.6]).status == VerificationEpistemicStatus.PROVED_INCORRECT),
        ("pmf_sum_trap", engine.verify_discrete_pmf([0.2, 0.3, 0.4]).status == VerificationEpistemicStatus.PROVED_INCORRECT),
        ("pdf_valid", engine.verify_continuous_pdf("2*x", "0", "1").status == VerificationEpistemicStatus.PROVED_CORRECT),
        ("pdf_sign_change_trap", engine.verify_continuous_pdf("3*x^2 - 1/2", "0", "1").status == VerificationEpistemicStatus.PROVED_INCORRECT),
        ("binom_prob_bound_trap", engine.verify_binomial_probability(10, 1.2, 0, 3, 0.5).status == VerificationEpistemicStatus.PROVED_INCORRECT),
    ]

    pred_audit = run_predicate_constraint_audit(engine)
    lats_s = sorted(latencies_ms)
    return {
        "total_pairs": len(CHALLENGE_CASES_112),
        "decidable_pairs": decidable_total,
        "decidable_coverage": round(decidable_decided / max(1, decidable_total), 4),
        "decidable_accuracy": round((tp + tn) / max(1, decidable_decided), 4),
        "true_positives": tp,
        "true_negatives": tn,
        "false_positives": fp,
        "false_negatives": fn,
        "abstention_pairs_expected": abstention_expected,
        "abstention_pairs_honored": abstention_honored,
        "abstention_false_claims": abstention_false_claim,
        "overall_exact_verdict_rate": round((tp + tn + abstention_honored) / len(CHALLENGE_CASES_112), 4),
        "overall_abstention_rate": round(((decidable_total - decidable_decided) + abstention_honored) / len(CHALLENGE_CASES_112), 4),
        "statistical_constraint_checks": {
            "passed": sum(1 for _, ok in stat_checks if ok),
            "total": len(stat_checks),
        },
        "predicate_constraint_audit": pred_audit,
        "by_category": {k: dict(v) for k, v in by_cat.items()},
        "latency_ms": {
            "mean": round(statistics.mean(latencies_ms), 2),
            "p50": round(lats_s[len(lats_s) // 2], 2),
            "p95": round(lats_s[min(len(lats_s) - 1, int(len(lats_s) * 0.95))], 2),
        },
        "mismatches": mismatches,
    }


if __name__ == "__main__":
    print(json.dumps(run_challenge_benchmark(), indent=2, ensure_ascii=False))
