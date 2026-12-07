"""Hand-derived development cases. Expected answers are independent of the CAS."""
from pathlib import Path
from runpy import run_path

import pytest

from mie.math_engine import MathVerificationEngine
from mie.math_semantic import parse_to_canonical_ir


@pytest.mark.parametrize(("left", "right", "equivalent"), [
    (r"\frac{x^2-y^2}{x-y}", "x+y", False),
    (r"\frac{2x-2y}{2x-2y}", r"\frac{x-y}{x-y}", True),
    (r"\{x:x\in\mathbb{R}, x\ne 2\}", r"\mathbb{R}\setminus\{2\}", True),
    (r"\{-2<x<4\}", r"(-2,4)", True),
    (r"f:[0,2]\to\mathbb{R}", r"f:[0,2]\to\mathbb{C}", False),
    (r"\arccos(x)", r"\arccos(x), x\ge -1", True),
    (r"\frac{x-7}{x-7}", "1", False),
    (r"\frac{x-7}{x-7}=1", "1=1", False),
    (r"\frac{x-7}{x-7}", r"1, x\ne 7", True),
    (r"\sqrt{x+4}", r"\sqrt{x+4}, x\ge -4", True),
    (r"\sqrt{x+4}", r"\sqrt{x+4}, x> -4", False),
    (r"\ln((x-5)^2)", r"2\ln(x-5)", False),
    (r"\frac{1}{x-7}", r"(x-7)^{-1}", True),
    (r"(x-8)^2=0", "x=8", True),
    (r"(x-8)^2=9", "x=11", False),
    (r"\sqrt{x+6}=x", "x=3", True),
    (r"\sqrt{x+6}=x", "x^2=x+6", False),
    (r"\sqrt{(x+3)^2}", "x+3", False),
    (r"\sqrt{(x+3)^2}", r"\left|x+3\right|", True),
    (r"(2+3i)^2", "-5+12i", True),
    (r"(2+3i)^2", "5+12i", False),
])
def test_domain_and_solution_equivalence(left, right, equivalent):
    result = MathVerificationEngine().verify_equivalence(left, right)
    assert result.status.value == ("proved_correct" if equivalent else "proved_incorrect"), result.proof_trace


def test_frozen_proofs_preserve_decided_coverage_and_report_only_adjudicated_disagreement():
    # Leave the IV-C labels frozen. Both log expressions in B_trap07 have x > 1
    # as their effective domain, so equivalence is mathematically required.
    path = Path(__file__).resolve().parents[1] / "benchmarks/bench_phase4c_reasoning_and_retrieval.py"
    cases = run_path(str(path))["_strict_proof_cases"]()
    engine = MathVerificationEngine()
    decided = 0
    for case in cases:
        expected = case["expected_equivalent"] or case["case_id"] == "B_trap07"
        result = engine.verify_equivalence(case["expr_a"], case["expr_b"])
        if result.status.value in {"proved_correct", "proved_incorrect"}:
            assert (result.status.value == "proved_correct") == expected, (case["case_id"], result.proof_trace)
            decided += 1
    assert len(cases) == 151
    assert decided == 151


def test_explicit_unit_survives_tex_control_space_and_comparison():
    ir = parse_to_canonical_ir(r"12\ \text{cm}^{3}")
    assert ir.parse_ok and ir.units == "cm^3" and ir.sympy_obj_repr == "12"
    engine = MathVerificationEngine()
    assert engine.verify_equivalence(r"12\ \text{cm}^{3}", "12").status.value == "unverifiable"
    assert engine.verify_equivalence(r"12\ \text{cm}^{3}", r"12\,\mathrm{cm}^3").status.value == "proved_correct"


def test_complex_poles_survive_complete_cancellation():
    import sympy as sp

    verifier = MathVerificationEngine()
    ratio = r"\frac{z^2+1}{z^2+1}"
    assert verifier.verify_equivalence(ratio, "1", domain=sp.S.Complexes).status.value == "proved_incorrect"
    assert verifier.verify_equivalence(ratio, r"\frac{2z^2+2}{2z^2+2}", domain=sp.S.Complexes).status.value == "proved_correct"


@pytest.mark.parametrize("ratio", [r"\dfrac{x}{x}", r"\tfrac{x}{x}", r"\frac{\frac{x}{x}}{2}"])
def test_nested_and_display_fraction_guards(ratio):
    ir = parse_to_canonical_ir(ratio)
    assert any(c.variables == ["x"] and not c.preserved_in_lowering for c in ir.constraints)
    other = "1/2" if ratio.startswith(r"\frac") else "1"
    assert MathVerificationEngine().verify_equivalence(ratio, other).status.value == "proved_incorrect"


def test_logarithm_base_and_argument_are_separate_obligations():
    ir = parse_to_canonical_ir(r"\log_{b}(x)")
    predicates = {c.kind.value: c for c in ir.constraints}
    assert predicates["log_base_valid"].variables == ["b"]
    assert predicates["log_positive"].variables == ["x"]
    verifier = MathVerificationEngine()
    import sympy as sp

    base = predicates["log_base_valid"]
    valid = verifier._effective_domain_from_constraints([base], sp.Symbol("b", real=True), sp.S.Reals)
    assert valid == sp.Interval.open(0, sp.oo) - sp.FiniteSet(1)


def test_unknown_piecewise_guard_stays_symbolic():
    from mie.math_engine.latex_parser import parse_math_expression

    pw = parse_math_expression(r"\begin{cases} 3 & enabled \\ 4 & \text{otherwise}\end{cases}")
    assert pw.parse_ok and {s.name for s in pw.sympy_obj.free_symbols} == {"enabled"}
    guards = pw.sympy_obj.free_symbols
    guard, = guards
    assert pw.sympy_obj.subs(guard, True) == 3 and pw.sympy_obj.subs(guard, False) == 4


def test_caller_supplied_solution_domain_must_be_understood():
    engine = MathVerificationEngine()
    assert engine.verify_solution_set("x=2", "{2}", domain_raw="bad[[").status.value == "unverifiable"
    assert engine.verify_solution_set(r"\frac{z^2+1}{z^2+1}=1", r"\mathbb{C}",
                                      var_name="z", complex_domain=True).status.value == "proved_incorrect"


@pytest.mark.parametrize(("left", "right", "expected"), [
    (r"f:[0,2]\to A", r"f:[0,2]\to B", "unverifiable"),
    (r"f:[0,2]\to R", r"f:[0,2]\to\mathbb{R}", "proved_correct"),
    (r"g:[0,2]\to R", r"f:[0,2]\to R", "unverifiable"),
    (r"f:[0,2]\to R", "x", "proved_incorrect"),
    (r"\Pr(A\mid B)=0.5", r"\Pr(A\mid B)=0.6", "unverifiable"),
    (r"\Pr(A\mid B)=0.5", r"\Pr(A\mid B)=0.5", "proved_correct"),
    (r"x^2=4 \quad x>0", "x=2", "proved_correct"),
    (r"\{x:x\in\mathbb{R}\}", r"\mathbb{R}", "proved_correct"),
    (r"\{x\ne 2\}", r"\mathbb{R}\setminus\{2\}", "proved_correct"),
    (r"\begin{cases}x^2 for x<0 \\ 1 & \text{otherwise}\end{cases}",
     r"\begin{cases}x^2 & x<0 \\ 1 & x\ge 0\end{cases}", "proved_correct"),
    (r"\begin{cases}0 & x<0 \\ 2 & x>0\end{cases}",
     r"\begin{cases}0 & x<0 \\ 2 & x\ge 0\end{cases}", "proved_incorrect"),
    (r"log(3*x*y)", "log(3*x)+log(y)", "proved_incorrect"),
])
def test_typed_proof_obligations(left, right, expected):
    result = MathVerificationEngine().verify_equivalence(left, right)
    assert result.status.value == expected, result.proof_trace


def test_legacy_ir_without_a_ledger_retains_the_original_pole():
    from mie.math_semantic import CanonicalMathIR

    ir = parse_to_canonical_ir(r"\frac{x-1}{x-1}")
    old = CanonicalMathIR.model_validate(ir.model_dump(exclude={"constraints"}))
    result = MathVerificationEngine().verify_ir_equivalence(old, parse_to_canonical_ir("1"))
    assert result.status.value == "proved_incorrect"
    assert result.constraints_checked


def test_piecewise_membership_uses_the_whole_interval():
    import sympy as sp

    from mie.math_engine.latex_parser import parse_math_expression

    parsed = parse_math_expression(r"\begin{cases} 3 & for\ x\in(-\infty,2] \\ 9 & x>2\end{cases}")
    x = sp.Symbol("x", real=True)
    assert parsed.parse_ok and parsed.sympy_obj.subs(x, 2) == 3
    assert parsed.sympy_obj.subs(x, 3) == 9


@pytest.mark.parametrize(("source", "kinds"), [
    (r"\tan ^{2}(x)", {"trig_pole_exclusion"}),
    (r"\tan^{-1}(x)", set()),
    (r"x / (x-1)", {"denominator_nonzero"}),
    (r"\log_b(x)", {"log_base_valid", "log_positive"}),
    (r"\log_{2} (x)", {"log_positive"}),
    (r"x\mapsto x+1, x>0", {"side_condition"}),
])
def test_operator_or_mapping_obligations(source, kinds):
    ir = parse_to_canonical_ir(source)
    assert ir.parse_ok and {c.kind.value for c in ir.constraints} == kinds


def test_alternative_notation_preserves_mathematical_structure():
    verifier = MathVerificationEngine()
    assert verifier.verify_equivalence(r"\cos 3((x+1)/2)", r"\cos((3x+3)/2)").status.value == "proved_correct"
    assert verifier.verify_equivalence(r"\binom{5}{2}", "10").status.value == "proved_correct"
    mapping = parse_to_canonical_ir(r"x\to 2x")
    assert mapping.parse_ok and mapping.ast_root.op == "MappingTransform"
    probability = parse_to_canonical_ir(r"\Pr(A)+\Pr(B)")
    assert probability.parse_ok and len(probability.ast_root.args) == 2
    assert verifier.verify_equivalence(r"\Pr(A)+\Pr(B)", r"\Pr(A)-\Pr(B)").status.value == "unverifiable"


@pytest.mark.parametrize(("formula", "candidate", "domain"), [
    ("x^2=1", "{1}", r"[0,3]; x\ne 2"),
    ("x=2, x>3", "{}", None),
    ("x>1, x<3", "(1,3)", None),
    ("2=3", "{}", None),
    (r"x\in\mathbb{Z}", r"\{0,1,2\}", "[0,2]"),
])
def test_restricted_solution_sets(formula, candidate, domain):
    result = MathVerificationEngine().verify_solution_set(formula, candidate, domain_raw=domain)
    assert result.status.value == "proved_correct", result.proof_trace


@pytest.mark.parametrize(("lhs_rule", "rhs_rule", "guard", "excluded"), [
    # The cancelled pole at -2 lies outside the selected branch.
    (r"\frac{x+2}{x+2}", "1", "x>0", None),
    # The pole at 2 lies in the selected branch. It must not fall through.
    (r"\frac{x-2}{x-2}", "1", "x>0", "{2}"),
    # A pole at the endpoint matters only when that endpoint selects the branch.
    (r"\frac{x}{x}", "1", "x>0", None),
    (r"\frac{x}{x}", "1", r"x\ge 0", "{0}"),
    # The fallback makes this a total function on the reals.
    (r"\sqrt{x}", r"\sqrt{x}", "x>0", None),
    (r"\ln(x)", r"\ln(x)", "x>0", None),
])
def test_piecewise_operator_domain_is_local_to_the_selected_branch(lhs_rule, rhs_rule, guard, excluded):
    left = rf"\begin{{cases}}{lhs_rule} & {guard} \\ 0 & \text{{otherwise}}\end{{cases}}"
    right = rf"\begin{{cases}}{rhs_rule} & {guard} \\ 0 & \text{{elsewhere}}\end{{cases}}"
    result = MathVerificationEngine().verify_equivalence(left, right)
    if excluded is None:
        assert result.status.value == "proved_correct", result.proof_trace
        assert result.domain_checked in {"Reals", "Interval(-oo, oo)"}
    else:
        assert result.status.value == "proved_incorrect", result.proof_trace
        assert result.counterexample == excluded


@pytest.mark.parametrize(("left", "right", "expected"), [
    # Earlier selection shadows a later branch's excluded point.
    (r"\begin{cases}2 & x\le 2 \\ \frac{x-2}{x-2} & x>1\end{cases}",
     r"\begin{cases}2 & x\le 2 \\ 1 & x>2\end{cases}", "proved_correct"),
    # SymPy collapses identical lowered branches to a constant. Keep the source pole.
    (r"\begin{cases}\frac{x-2}{x-2} & x>0 \\ 1 & \text{otherwise}\end{cases}", "1", "proved_incorrect"),
    (r"\begin{cases}\frac{x+2}{x+2} & x>0 \\ 1 & \text{otherwise}\end{cases}", "1", "proved_correct"),
    # Root and log constraints can be on opposite sides of a split.
    (r"\begin{cases}\ln(x) & x>0 \\ \sqrt{-x} & x\le 0\end{cases}",
     r"\begin{cases}\ln(x) & x>0 \\ \sqrt{-x} & \text{otherwise}\end{cases}", "proved_correct"),
])
def test_piecewise_source_support_survives_order_and_cas_simplification(left, right, expected):
    result = MathVerificationEngine().verify_equivalence(left, right)
    assert result.status.value == expected, result.proof_trace
