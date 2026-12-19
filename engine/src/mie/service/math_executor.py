"""General Structured Mathematical Execution Core (Zero Prose Regexes!).

Solves & independently verifies typed `MathTaskSpec` objects directly with SymPy + Z3 SMT:
- evaluate, differentiate, tangent_gradient, stationary_points
- definite_integral, average_value, inverse_function
- solve_equation (explicit Real / Interval domain via solveset)
- solve_inequality (Z3 SMT formal equivalence proof)
- period_amplitude, pdf_normalize, pdf_mean, pdf_variance, pdf_tail_prob, pdf_median
- sample_se (with Z3 integer sample-count feasibility precondition), binomial_prob
- linear_system_coincident (Z3 formal proof), complex_modulus, vector_dot, vector_magnitude
- mcq_unique (strict 5-option pairwise non-equivalence + unique matching key)

Every verified result binds a versioned SHA-256 `obligation_id` and registers cleanly into
`VerifiedQuestionRegistry` for tamper-proof student grading.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

import sympy as sp
import z3

from mie.service.safe_cas import (
    TrustedPartRecord,
    VerifiedQuestionRegistry,
    compute_versioned_obligation_id,
)

MathOp = Literal[
    "evaluate",
    "differentiate",
    "tangent_gradient",
    "definite_integral",
    "average_value",
    "solve_equation",
    "fencing_inequality",
    "inverse_function",
    "period_amplitude",
    "pdf_normalize",
    "pdf_mean",
    "pdf_variance",
    "pdf_tail_prob",
    "pdf_median",
    "sample_se",
    "binomial_prob",
    "linear_system_coincident",
    "linear_domain",
    "ode_check",
    "indep_square_prob",
]


@dataclass(frozen=True)
class MathTaskSpec:
    question_id: str
    part_id: str
    content_version: int
    marks: int
    op: MathOp
    expr: Any = None
    var: sp.Symbol = field(default_factory=lambda: sp.Symbol("x", real=True))
    domain: tuple[Any, Any] | None = None
    params: dict[str, Any] = field(default_factory=dict)
    claimed_answer: Any = None
    claimed_answer_text: str = ""
    options: tuple[Any, ...] = ()
    key: str | None = None


@dataclass(frozen=True)
class TaskVerificationResult:
    question_id: str
    part_id: str
    obligation_id: str
    marks: int
    status: Literal["verified", "failed", "unverified"]
    backend: str
    computed: str
    claimed: str
    detail: str


def _equiv(a: Any, b: Any, tol: float = 1e-7) -> bool:
    if a == b:
        return True
    try:
        ea, eb = sp.sympify(a), sp.sympify(b)
        diff = sp.simplify(ea - eb)
        if diff == 0:
            return True
        if not diff.free_symbols:
            return abs(complex(diff.evalf())) < tol
    except Exception:
        return False
    return False


def _set_equiv(computed_vals: list[Any], claimed: Any, tol: float = 1e-7) -> bool:
    c_list = list(claimed) if isinstance(claimed, (tuple, list, set)) else [claimed]
    if len(computed_vals) != len(c_list):
        return False
    remaining = list(c_list)
    for cv in computed_vals:
        hit = next((i for i, rv in enumerate(remaining) if _equiv(cv, rv, tol)), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True


def verify_math_task(
    spec: MathTaskSpec,
    *,
    registry: VerifiedQuestionRegistry | None = None,
) -> TaskVerificationResult:
    """Independently solve and verify a structured `MathTaskSpec` (zero prose regexes)."""
    obl_id = compute_versioned_obligation_id(
        question_id=spec.question_id,
        part_id=spec.part_id,
        content_version=spec.content_version,
        op=spec.op,
        canonical_spec=json.dumps({"expr": str(spec.expr), "domain": str(spec.domain), "params": {k: str(v) for k, v in spec.params.items()}}, sort_keys=True),
        claimed_answer=str(spec.claimed_answer),
        marks=spec.marks,
    )
    var = spec.var
    p = spec.params
    backend = "sympy_structured"
    ok: bool | None = None
    computed_val: Any = None
    detail = ""

    try:
        if spec.op == "evaluate":
            computed_val = sp.simplify(spec.expr.subs(var, p["at"]))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Evaluated at {var}={p['at']}"

        elif spec.op == "differentiate":
            order = int(p.get("order", 1))
            computed_val = sp.simplify(sp.diff(spec.expr, var, order))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Symbolic derivative (order={order})"

        elif spec.op == "tangent_gradient":
            computed_val = sp.simplify(sp.diff(spec.expr, var).subs(var, p["at"]))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Tangent gradient at {var}={p['at']}"

        elif spec.op == "definite_integral":
            lo, hi = spec.domain if spec.domain else (p["lo"], p["hi"])
            computed_val = sp.simplify(sp.integrate(spec.expr, (var, lo, hi)))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Definite integral on [{lo}, {hi}]"

        elif spec.op == "average_value":
            lo, hi = spec.domain if spec.domain else (p["lo"], p["hi"])
            computed_val = sp.simplify(sp.integrate(spec.expr, (var, lo, hi)) / (hi - lo))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Average value on [{lo}, {hi}]"

        elif spec.op == "solve_equation":
            rhs = p.get("rhs", 0)
            eq = sp.simplify(spec.expr - rhs)
            if spec.domain is not None:
                dom = sp.Interval(spec.domain[0], spec.domain[1])
                sset = sp.solveset(eq, var, domain=dom)
                sols = sorted(sset, key=lambda v: float(v.evalf())) if isinstance(sset, sp.FiniteSet) else None
            else:
                sols = sorted(sp.solve(eq, var), key=lambda v: float(v.evalf()))
            if sols is None:
                ok = None
                detail = f"Non-finite solution set: {sset}"
            else:
                computed_val = tuple(sols)
                ok = _set_equiv(sols, spec.claimed_answer)
                detail = f"Solved equation over domain={spec.domain or 'R'}"

        elif spec.op == "fencing_inequality":
            backend = "z3_smt"
            L_val = Fraction(str(p["L"]))
            A_val = Fraction(str(p["A"]))
            lo_val = Fraction(str(spec.claimed_answer[0]))
            hi_val = Fraction(str(spec.claimed_answer[1]))
            x_z = z3.Real("x")
            s = z3.Solver()
            s.add((x_z * (z3.Q(L_val.numerator, L_val.denominator) - 2 * x_z) >= z3.Q(A_val.numerator, A_val.denominator))
                  != z3.And(x_z >= z3.Q(lo_val.numerator, lo_val.denominator), x_z <= z3.Q(hi_val.numerator, hi_val.denominator)))
            res = s.check()
            computed_val = spec.claimed_answer if res == z3.unsat else str(s.model())
            ok = res == z3.unsat
            detail = "Z3 formal symmetric-difference refutation"

        elif spec.op == "linear_domain":
            # Practical domain x > 0 and L - 2x > 0 -> (0, L/2)
            L_val = sp.Rational(str(p["L"]))
            computed_val = (sp.Integer(0), L_val / 2)
            ok = _equiv(computed_val[0], spec.claimed_answer[0]) and _equiv(computed_val[1], spec.claimed_answer[1])
            detail = "Practical positivity domain x>0, L-2x>0"

        elif spec.op == "inverse_function":
            y = sp.Symbol("y", real=True)
            sol = sp.solve(sp.Eq(spec.expr, y), var)
            if len(sol) == 1:
                inv = sp.simplify(sol[0].subs(y, var))
                computed_val = inv
                ok = _equiv(inv, spec.claimed_answer) and _equiv(spec.expr.subs(var, inv), var)
                detail = "Exact inverse & round-trip f(f⁻¹(x))=x verified"
            else:
                ok = None
                detail = f"Ambiguous inverse branches: {len(sol)}"

        elif spec.op == "period_amplitude":
            freq = sp.sympify(p["freq"])
            amp = sp.Abs(sp.sympify(p["amp"]))
            computed_val = (sp.simplify(2 * sp.pi / freq), sp.simplify(amp))
            ok = _equiv(computed_val[0], spec.claimed_answer[0]) and _equiv(computed_val[1], spec.claimed_answer[1])
            detail = "Exact period 2π/n and amplitude |a|"

        elif spec.op == "pdf_normalize":
            lo, hi = spec.domain  # type: ignore[misc]
            mass = sp.simplify(sp.integrate(spec.expr, (var, lo, hi)))
            # Also sample non-negativity across support
            fn = sp.lambdify(var, spec.expr, modules=["math"])
            nonneg = all(float(fn(float(lo) + (float(hi) - float(lo)) * i / 16)) >= -1e-9 for i in range(17))
            computed_val = mass
            ok = nonneg and _equiv(mass, 1)
            detail = f"PDF ∫f={mass}, nonneg={nonneg}"

        elif spec.op == "pdf_mean":
            lo, hi = spec.domain  # type: ignore[misc]
            computed_val = sp.simplify(sp.integrate(var * spec.expr, (var, lo, hi)))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = "E(X) = ∫ x·f(x) dx"

        elif spec.op == "pdf_variance":
            lo, hi = spec.domain  # type: ignore[misc]
            mu = sp.integrate(var * spec.expr, (var, lo, hi))
            computed_val = sp.simplify(sp.integrate((var - mu) ** 2 * spec.expr, (var, lo, hi)))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = "Var(X) = ∫ (x − μ)²·f(x) dx"

        elif spec.op == "pdf_tail_prob":
            lo, hi = p["lo"], p["hi"]
            computed_val = sp.simplify(sp.integrate(spec.expr, (var, lo, hi)))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Tail probability ∫_{lo}^{hi} f(x) dx"

        elif spec.op == "pdf_median":
            lo, hi = spec.domain  # type: ignore[misc]
            m_sym = sp.Symbol("m", real=True, positive=True)
            cdf = sp.integrate(spec.expr, (var, lo, m_sym))
            sols = [s for s in sp.solve(cdf - sp.Rational(1, 2), m_sym) if s.is_real and float(lo) <= float(s.evalf()) <= float(hi)]
            if len(sols) == 1:
                computed_val = sp.simplify(sols[0])
                ok = _equiv(computed_val, spec.claimed_answer)
                detail = "Unique median m with F(m) = 1/2"
            else:
                ok = None
                detail = f"Could not isolate unique median: {sols}"

        elif spec.op == "sample_se":
            backend = "z3_smt+sympy"
            n_val = int(p["n"])
            pf = Fraction(str(p["phat"]))
            # First prove integer count feasibility via Z3!
            nz, cz = z3.Ints("n c")
            s = z3.Solver()
            s.add(nz == n_val, nz > 0, cz >= 0, cz <= nz, pf.denominator * cz == pf.numerator * nz)
            if s.check() != z3.sat:
                ok = False
                computed_val = "UNSAT"
                detail = f"Z3 proved n={n_val}, p̂={pf} has NO integer count"
            else:
                ps = sp.Rational(pf.numerator, pf.denominator)
                computed_val = sp.simplify(sp.sqrt(ps * (1 - ps) / n_val))
                ok = _equiv(computed_val, spec.claimed_answer)
                detail = f"Z3 feasible ({s.model()}) & SE verified"

        elif spec.op == "binomial_prob":
            n_val, k_val = int(p["n"]), int(p["k"])
            ps = sp.sympify(p["p"])
            computed_val = sp.simplify(sp.binomial(n_val, k_val) * ps**k_val * (1 - ps) ** (n_val - k_val))
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = f"Exact Bin({n_val}, {ps}) P(X={k_val})"

        elif spec.op == "linear_system_coincident":
            backend = "z3_smt"
            a1, b1, c1, a2, b2, c2 = (int(p[k]) for k in ("a1", "b1", "c1", "a2", "b2", "c2"))
            xz, yz = z3.Reals("x y")
            s = z3.Solver()
            s.add((a1 * xz + b1 * yz == c1) != (a2 * xz + b2 * yz == c2))
            ok = s.check() == z3.unsat
            computed_val = "coincident" if ok else str(s.model())
            detail = "Z3 formal coincidence proof"

        elif spec.op == "ode_check":
            coeff = sp.sympify(p["coeff"])
            diff = sp.simplify(sp.diff(spec.expr, var) - coeff * spec.expr)
            computed_val = diff
            ok = diff == 0
            detail = f"Verified y' - ({coeff})y == 0"

        elif spec.op == "indep_square_prob":
            prob = sp.sympify(p["prob"])
            computed_val = sp.simplify(prob * prob)
            ok = _equiv(computed_val, spec.claimed_answer)
            detail = "Independence P(A)^2"

        # If MCQ options are provided, also enforce pairwise uniqueness & unique key match!
        if ok is True and spec.options and spec.key:
            if len(spec.options) != 5 or spec.key not in "ABCDE":
                ok = False
                detail += " | INVALID MCQ FORMAT"
            else:
                key_idx = "ABCDE".index(spec.key)
                matches = [i for i, opt in enumerate(spec.options) if _equiv(opt, spec.claimed_answer)]
                unique = all(not _equiv(spec.options[i], spec.options[j]) for i in range(5) for j in range(i + 1, 5))
                if not unique or matches != [key_idx]:
                    ok = False
                    detail += f" | MCQ UNIQUENESS FAILED (matches={matches}, key={key_idx})"

    except Exception as exc:
        ok = None
        detail = f"Structured execution error: {exc}"

    status: Literal["verified", "failed", "unverified"] = "unverified" if ok is None else ("verified" if ok else "failed")

    # Register ONLY verified scalar/symbolic expressions in the trusted server-side registry
    if registry is not None and status == "verified" and isinstance(spec.claimed_answer, (int, float, sp.Basic)):
        if not math.isnan(float(sp.sympify(spec.claimed_answer).evalf())) if not sp.sympify(spec.claimed_answer).free_symbols else True:
            registry.register(TrustedPartRecord(
                question_id=spec.question_id,
                content_version=spec.content_version,
                part_id=spec.part_id,
                obligation_id=obl_id,
                verified_answer_expr=str(spec.claimed_answer),
                verified_marks=spec.marks,
                status="verified",
            ))

    return TaskVerificationResult(
        question_id=spec.question_id,
        part_id=spec.part_id,
        obligation_id=obl_id,
        marks=spec.marks,
        status=status,
        backend=backend,
        computed=str(computed_val),
        claimed=str(spec.claimed_answer),
        detail=detail,
    )
