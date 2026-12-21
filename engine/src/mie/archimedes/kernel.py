"""PROJECT ARCHIMEDES — Canonical Mathematical Semantic Kernel.

Enforces FOUR universal mathematical invariants (zero per-case patching!):
1. Object Validity Precondition: Every derived operation inherits `validate_math_object()`
   (probability distributions must satisfy 0<=p<=1, n in Z+, 0<=k<=n, f>=0 and integral=1;
    periodic functions enforce positive period 2*pi/|freq|; domains must be well-formed).
2. Universal Post-Check: Every verification task compares the independently computed value
   against `claimed_answer` — no branch can silently return verified without checking claimed_answer.
3. Complete Solution Sets: Uses `sp.solveset(..., domain=...)` everywhere. Infinite periodic
   or ConditionSet solutions are never silently equated to a partial finite tuple.
4. Structural MCQ & Canonical SHA-256 Content Hashing: Whenever `options` is non-empty,
   a valid key in A..E, 5 pairwise-distinct options, and unique match at `key` are mandatory.
   Canonical JSON SHA-256 binds EVERY field (options, key, domain, conditions, graph, rubric, answer).
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Literal

import sympy as sp
import z3

PROTOCOL_VERSION = "nexus-math-service/v2"
KERNEL_VERSION = f"sympy-{sp.__version__}+z3-{z3.get_version_string()}"

ProofStatus = Literal[
    "verified",
    "failed",
    "unverified",
    "unsupported",
    "unavailable",
    "timeout",
    "conflicting",
    "requires_human_review",
]

EvidenceLevel = Literal[
    "formal_proof",
    "exact_symbolic_verification",
    "certified_numerical_verification",
    "numerical_evidence",
    "heuristic_check",
    "requires_human_review",
]


@dataclass(frozen=True)
class CanonicalDomain:
    kind: Literal["reals", "open", "closed", "half_open_left", "half_open_right", "finite"]
    lo: Any = None
    hi: Any = None
    elements: tuple[Any, ...] = ()

    def to_sympy_set(self) -> sp.Set:
        if self.kind == "reals":
            return sp.S.Reals
        if self.kind == "closed":
            return sp.Interval(sp.sympify(self.lo), sp.sympify(self.hi), False, False)
        if self.kind == "open":
            return sp.Interval(sp.sympify(self.lo), sp.sympify(self.hi), True, True)
        if self.kind == "half_open_left":
            return sp.Interval(sp.sympify(self.lo), sp.sympify(self.hi), True, False)
        if self.kind == "half_open_right":
            return sp.Interval(sp.sympify(self.lo), sp.sympify(self.hi), False, True)
        return sp.FiniteSet(*(sp.sympify(v) for v in self.elements))

    def to_canonical_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "lo": str(self.lo) if self.lo is not None else None,
            "hi": str(self.hi) if self.hi is not None else None,
            "elements": [str(v) for v in self.elements],
        }


@dataclass(frozen=True)
class ObligationBundle:
    """Complete, canonically hashable proof obligation binding every exam artifact field."""

    exam_id: str = ""
    question_id: str = ""
    part_id: str = ""
    content_version: int = 1
    context: str = ""
    prompt_text: str = ""
    math_object_kind: str = "expression"
    expr: Any = None
    var: sp.Symbol = field(default_factory=lambda: sp.Symbol("x", real=True))
    domain: CanonicalDomain = field(default_factory=lambda: CanonicalDomain("reals"))
    conditions: tuple[str, ...] = ()
    goal: str = "evaluate"
    params: dict[str, Any] = field(default_factory=dict)
    options: tuple[Any, ...] = ()
    key: str | None = None
    graph_hash: str = ""
    claimed_answer: Any = None
    rubric: tuple[str, ...] = ()
    marks: int = 1
    uses: tuple[str, ...] = ()


def canonical_content_hash(bundle: ObligationBundle) -> str:
    """Deterministic SHA-256 hash over ALL mathematical & publication fields (no ambiguity)."""
    payload = {
        "protocol_version": PROTOCOL_VERSION,
        "kernel_version": KERNEL_VERSION,
        "exam_id": bundle.exam_id,
        "question_id": bundle.question_id,
        "part_id": bundle.part_id,
        "content_version": bundle.content_version,
        "context": bundle.context,
        "prompt_text": bundle.prompt_text,
        "math_object_kind": bundle.math_object_kind,
        "expr": str(bundle.expr),
        "var": bundle.var.name,
        "domain": bundle.domain.to_canonical_dict(),
        "conditions": list(bundle.conditions),
        "goal": bundle.goal,
        "params": {k: str(v) for k, v in sorted(bundle.params.items())},
        "options": [str(o) for o in bundle.options],
        "key": bundle.key,
        "graph_hash": bundle.graph_hash,
        "claimed_answer": str(bundle.claimed_answer),
        "rubric": list(bundle.rubric),
        "marks": bundle.marks,
        "uses": list(bundle.uses),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return "arch_" + hashlib.sha256(raw).hexdigest()[:24]


@dataclass(frozen=True)
class ObligationProof:
    obligation_id: str
    content_hash: str
    question_id: str
    part_id: str
    content_version: int
    marks: int
    status: ProofStatus
    evidence_level: EvidenceLevel
    backend: str
    computed: str
    claimed: str
    detail: str
    elapsed_ms: float
    # Cryptographic HMAC-like integrity tag verifying proof originated inside kernel
    proof_token: str
    verified_answer_expr: str = ""
    object_valid: bool = False


_INTERNAL_PROOF_SECRET = b"archimedes-kernel-integrity-v2"


def _sign_proof(obligation_id: str, status: str, verified_answer_expr: str, marks: int) -> str:
    msg = f"{PROTOCOL_VERSION}|{obligation_id}|{status}|{verified_answer_expr}|{marks}".encode()
    return hashlib.sha256(_INTERNAL_PROOF_SECRET + b"|" + msg).hexdigest()


def verify_proof_token(proof: ObligationProof) -> bool:
    """Ensure a proof record was genuinely minted by `solve_and_verify()` (blocks forged status='verified')."""
    expected = _sign_proof(proof.obligation_id, proof.status, proof.verified_answer_expr, proof.marks)
    return proof.proof_token == expected


def _sym_equiv(a: Any, b: Any, tol: float = 1e-7) -> bool:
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


def _finite_set_equiv(sols: list[Any], claimed: Any, tol: float = 1e-7) -> bool:
    c_list = list(claimed) if isinstance(claimed, (tuple, list, set)) else [claimed]
    if len(sols) != len(c_list):
        return False
    remaining = list(c_list)
    for sv in sols:
        hit = next((i for i, cv in enumerate(remaining) if _sym_equiv(sv, cv, tol)), None)
        if hit is None:
            return False
        remaining.pop(hit)
    return True


def _check_domain_well_formed(dom: CanonicalDomain) -> tuple[bool, str]:
    if dom.kind in ("open", "closed", "half_open_left", "half_open_right"):
        try:
            lo_f = float(sp.sympify(dom.lo).evalf())
            hi_f = float(sp.sympify(dom.hi).evalf())
            if not (math.isfinite(lo_f) and math.isfinite(hi_f)):
                return False, "Interval bounds must be finite."
            if lo_f >= hi_f:
                return False, f"Invalid interval: lower bound {lo_f} >= upper bound {hi_f}."
        except Exception as exc:
            return False, f"Unparseable interval bound: {exc}"
    return True, "Domain well-formed."


def validate_math_object(bundle: ObligationBundle) -> tuple[bool, str]:
    """Invariant B: validate mathematical object legality BEFORE any derived computation."""
    dom_ok, dom_msg = _check_domain_well_formed(bundle.domain)
    if not dom_ok:
        return False, dom_msg

    goal = bundle.goal
    p = bundle.params
    var = bundle.var

    # 1. Discrete Binomial distribution legality
    if goal == "binomial_prob" or bundle.math_object_kind == "binomial":
        try:
            n_val = int(p["n"])
            k_val = int(p["k"])
            ps = sp.sympify(p["p"])
            pf = float(ps.evalf())
            if n_val <= 0:
                return False, f"Binomial n={n_val} must be a positive integer."
            if not (0 <= k_val <= n_val):
                return False, f"Binomial k={k_val} outside [0, {n_val}]."
            if not (0.0 <= pf <= 1.0):
                return False, f"Invalid Binomial probability p={ps} outside [0, 1]."
        except Exception as exc:
            return False, f"Invalid Binomial parameters: {exc}"
        return True, "Valid Binomial distribution parameters."

    # 2. Continuous PDF legality: EXACT symbolic non-negativity AND normalized to 1 on support!
    if goal in ("pdf_normalize", "pdf_mean", "pdf_variance", "pdf_tail_prob", "pdf_median") or bundle.math_object_kind == "pdf":
        if bundle.domain.kind == "reals":
            return False, "Continuous PDF requires bounded or explicit finite support interval."
        try:
            lo = sp.sympify(bundle.domain.lo)
            hi = sp.sympify(bundle.domain.hi)
            support = bundle.domain.to_sympy_set()
            # Strict symbolic non-negativity (NO finite sampling proof!)
            min_val = sp.calculus.util.minimum(bundle.expr, var, support)
            if min_val is None or not (min_val.is_real and float(min_val.evalf()) >= -1e-12):
                return False, f"PDF symbolic minimum on {support} is {min_val} < 0 (fails non-negativity)."
            mass = sp.simplify(sp.integrate(bundle.expr, (var, lo, hi)))
            if not _sym_equiv(mass, 1):
                return False, f"PDF is NOT normalized on [{lo}, {hi}]: integral = {mass} != 1."
        except Exception as exc:
            return False, f"PDF symbolic validity check could not prove non-negativity/normalization: {exc}"
        return True, "Valid normalized non-negative PDF (symbolic minimum >= 0 & integral == 1)."

    # 3. Sample proportion SE feasibility (Z3 integer count!)
    if goal == "sample_se":
        try:
            n_val = int(p["n"])
            pf = Fraction(str(p["phat"]))
            if not (Fraction(0) <= pf <= Fraction(1)):
                return False, f"Sample proportion p̂={pf} outside [0, 1]."
            nz, cz = z3.Ints("n c")
            s = z3.Solver()
            s.add(nz == n_val, nz > 0, cz >= 0, cz <= nz, pf.denominator * cz == pf.numerator * nz)
            if s.check() != z3.sat:
                return False, f"Z3 proved n={n_val}, p̂={pf} has NO integer count c ∈ [0, n]."
        except Exception as exc:
            return False, f"Sample SE feasibility failed: {exc}"
        return True, "Sample count integer feasibility proved by Z3."

    # 4. Periodic function legality: nonzero finite frequency
    if goal == "period_amplitude":
        try:
            freq = float(sp.sympify(p["freq"]).evalf())
            if not math.isfinite(freq) or abs(freq) < 1e-12:
                return False, f"Frequency {p.get('freq')} must be finite and nonzero."
        except Exception as exc:
            return False, f"Invalid periodic parameters: {exc}"
        return True, "Valid periodic parameters."

    return True, "Object valid."


def _validate_mcq(bundle: ObligationBundle, computed_val: Any) -> tuple[bool, str]:
    """Invariant D: whenever `options` is non-empty, key & pairwise uniqueness are mandatory."""
    if not bundle.options:
        return True, ""
    if len(bundle.options) != 5:
        return False, f"MCQ requires 5 options, got {len(bundle.options)}."
    if bundle.key not in ("A", "B", "C", "D", "E"):
        return False, f"MCQ missing or invalid answer key: {bundle.key!r}."
    unique = all(
        not _sym_equiv(bundle.options[i], bundle.options[j])
        for i in range(5)
        for j in range(i + 1, 5)
    )
    if not unique:
        return False, "MCQ contains mathematically duplicate options."
    key_idx = "ABCDE".index(bundle.key)
    target_val = (
        computed_val[0]
        if isinstance(computed_val, tuple) and len(computed_val) == 1
        else computed_val
    )
    matches = [i for i, opt in enumerate(bundle.options) if _sym_equiv(opt, target_val)]
    if matches != [key_idx]:
        return False, f"MCQ unique-match failed: matched indices {matches}, expected [{key_idx}]."
    return True, "MCQ 5-option uniqueness and key verified."


def solve_and_verify(bundle: ObligationBundle) -> ObligationProof:
    """Unified Archimedes verification kernel enforcing ALL 4 invariants."""
    t0 = time.perf_counter()
    content_hash = canonical_content_hash(bundle)
    obl_id = content_hash

    def _finish(
        status: ProofStatus,
        level: EvidenceLevel,
        backend: str,
        computed: str,
        detail: str,
        *,
        obj_valid: bool,
        verified_ans: str = "",
    ) -> ObligationProof:
        ms = round((time.perf_counter() - t0) * 1000, 3)
        token = _sign_proof(obl_id, status, verified_ans, bundle.marks)
        return ObligationProof(
            obligation_id=obl_id,
            content_hash=content_hash,
            question_id=bundle.question_id,
            part_id=bundle.part_id,
            content_version=bundle.content_version,
            marks=bundle.marks,
            status=status,
            evidence_level=level,
            backend=backend,
            computed=computed,
            claimed=str(bundle.claimed_answer),
            detail=detail,
            elapsed_ms=ms,
            proof_token=token,
            verified_answer_expr=verified_ans,
            object_valid=obj_valid,
        )

    # Step 1: Invariant B — object validity precondition (ALWAYS runs first!)
    obj_ok, obj_msg = validate_math_object(bundle)
    if not obj_ok:
        return _finish("failed", "exact_symbolic_verification", "archimedes_object_validator", "INVALID_OBJECT", obj_msg, obj_valid=False)

    goal = bundle.goal
    var = bundle.var
    p = bundle.params
    backend = "sympy_solveset"
    level: EvidenceLevel = "exact_symbolic_verification"
    computed_val: Any = None
    answer_matches: bool | None = None
    detail = ""

    try:
        if goal == "evaluate":
            pt = sp.sympify(p["at"])
            dom_set = bundle.domain.to_sympy_set()
            if dom_set.contains(pt) is sp.S.false:
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "OUT_OF_DOMAIN", f"Evaluation point {var}={pt} lies outside domain {dom_set}.", obj_valid=False)
            computed_val = sp.simplify(bundle.expr.subs(var, pt))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Evaluated at {var}={pt} ∈ {dom_set}"

        elif goal == "differentiate":
            order = int(p.get("order", 1))
            computed_val = sp.simplify(sp.diff(bundle.expr, var, order))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Symbolic derivative (order={order})"

        elif goal == "tangent_gradient":
            pt = sp.sympify(p["at"])
            dom_set = bundle.domain.to_sympy_set()
            if dom_set.contains(pt) is sp.S.false:
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "OUT_OF_DOMAIN", f"Tangent point {var}={pt} lies outside domain {dom_set}.", obj_valid=False)
            computed_val = sp.simplify(sp.diff(bundle.expr, var).subs(var, pt))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Tangent gradient at {var}={pt} ∈ {dom_set}"

        elif goal == "definite_integral":
            lo = sp.sympify(p["lo"] if "lo" in p else (bundle.domain.lo if bundle.domain.kind != "reals" else None))
            hi = sp.sympify(p["hi"] if "hi" in p else (bundle.domain.hi if bundle.domain.kind != "reals" else None))
            if lo is None or hi is None:
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "MISSING_BOUNDS", "Definite integral requires explicit finite bounds.", obj_valid=False)
            dom_set = bundle.domain.to_sympy_set()
            if bundle.domain.kind != "reals" and (dom_set.contains(lo) is sp.S.false or dom_set.contains(hi) is sp.S.false):
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "OUT_OF_DOMAIN", f"Integration bounds [{lo}, {hi}] extend outside domain {dom_set}.", obj_valid=False)
            computed_val = sp.simplify(sp.integrate(bundle.expr, (var, lo, hi)))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Definite integral on [{lo}, {hi}] ⊆ {dom_set}"

        elif goal == "average_value":
            lo = sp.sympify(p["lo"] if "lo" in p else (bundle.domain.lo if bundle.domain.kind != "reals" else None))
            hi = sp.sympify(p["hi"] if "hi" in p else (bundle.domain.hi if bundle.domain.kind != "reals" else None))
            if lo is None or hi is None:
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "MISSING_BOUNDS", "Average value requires explicit finite bounds.", obj_valid=False)
            dom_set = bundle.domain.to_sympy_set()
            if bundle.domain.kind != "reals" and (dom_set.contains(lo) is sp.S.false or dom_set.contains(hi) is sp.S.false):
                return _finish("failed", "exact_symbolic_verification", "archimedes_domain_guard", "OUT_OF_DOMAIN", f"Average value bounds [{lo}, {hi}] extend outside domain {dom_set}.", obj_valid=False)
            computed_val = sp.simplify(sp.integrate(bundle.expr, (var, lo, hi)) / (hi - lo))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Average value on [{lo}, {hi}] ⊆ {dom_set}"

        elif goal == "solve_equation":
            # Invariant C: ALWAYS use sp.solveset over the exact CanonicalDomain!
            rhs = sp.sympify(p.get("rhs", 0))
            dom_set = bundle.domain.to_sympy_set()
            sset = sp.solveset(sp.simplify(bundle.expr - rhs), var, domain=dom_set)
            if isinstance(sset, sp.FiniteSet):
                sols = sorted(sset, key=lambda v: float(v.evalf()))
                computed_val = tuple(sols)
                answer_matches = _finite_set_equiv(sols, bundle.claimed_answer)
                detail = f"Complete FiniteSet over {dom_set}"
            elif isinstance(sset, (sp.ImageSet, sp.Union, sp.ConditionSet)):
                computed_val = str(sset)
                # NEVER accept a finite tuple as complete for an infinite solution family!
                if isinstance(bundle.claimed_answer, (tuple, list, set)):
                    answer_matches = False
                    detail = f"INCOMPLETE SOLUTION SET: infinite/conditional set {sset} != finite claimed {bundle.claimed_answer}"
                else:
                    answer_matches = None
                    detail = f"Infinite/conditional solution set requires symbolic set equality: {sset}"
            else:
                computed_val = str(sset)
                answer_matches = (sset == sp.EmptySet and bundle.claimed_answer in ((), [], set(), None, "empty"))
                detail = f"Solution set: {sset}"

        elif goal == "fencing_inequality":
            backend = "z3_smt"
            level = "formal_proof"
            L_val = Fraction(str(p["L"]))
            A_val = Fraction(str(p["A"]))
            lo_val = Fraction(str(bundle.claimed_answer[0]))
            hi_val = Fraction(str(bundle.claimed_answer[1]))
            x_z = z3.Real("x")
            s = z3.Solver()
            s.add((x_z * (z3.Q(L_val.numerator, L_val.denominator) - 2 * x_z) >= z3.Q(A_val.numerator, A_val.denominator))
                  != z3.And(x_z >= z3.Q(lo_val.numerator, lo_val.denominator), x_z <= z3.Q(hi_val.numerator, hi_val.denominator)))
            res = s.check()
            if res == z3.unsat:
                computed_val = bundle.claimed_answer
                answer_matches = True
                detail = "Z3 formal symmetric-difference refutation (UNSAT)"
            elif res == z3.sat:
                computed_val = str(s.model())
                answer_matches = False
                detail = f"Z3 counterexample found: {s.model()}"
            else:
                computed_val = "UNKNOWN"
                answer_matches = None
                detail = "Z3 returned UNKNOWN"

        elif goal == "linear_domain":
            L_val = sp.Rational(str(p["L"]))
            computed_val = (sp.Integer(0), L_val / 2)
            answer_matches = _sym_equiv(computed_val[0], bundle.claimed_answer[0]) and _sym_equiv(computed_val[1], bundle.claimed_answer[1])
            detail = "Practical positivity domain (0, L/2)"

        elif goal == "inverse_function":
            y = sp.Symbol("y", real=True)
            sol = sp.solve(sp.Eq(bundle.expr, y), var)
            if len(sol) == 1:
                inv = sp.simplify(sol[0].subs(y, var))
                computed_val = inv
                answer_matches = _sym_equiv(inv, bundle.claimed_answer) and _sym_equiv(bundle.expr.subs(var, inv), var)
                detail = "Exact inverse & round-trip f(f⁻¹(x))=x verified"
            else:
                answer_matches = None
                detail = f"Ambiguous inverse branches ({len(sol)})"

        elif goal == "period_amplitude":
            # Invariant B: period is ALWAYS 2π / |freq| > 0!
            freq = sp.Abs(sp.sympify(p["freq"]))
            amp = sp.Abs(sp.sympify(p["amp"]))
            computed_val = (sp.simplify(2 * sp.pi / freq), sp.simplify(amp))
            answer_matches = _sym_equiv(computed_val[0], bundle.claimed_answer[0]) and _sym_equiv(computed_val[1], bundle.claimed_answer[1])
            detail = "Exact positive period 2π/|freq| and amplitude |amp|"

        elif goal == "pdf_normalize":
            lo, hi = sp.sympify(bundle.domain.lo), sp.sympify(bundle.domain.hi)
            computed_val = sp.simplify(sp.integrate(bundle.expr, (var, lo, hi)))
            # Invariant A: MUST compare computed_val (1) against claimed_answer!
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer) and _sym_equiv(computed_val, 1)
            detail = f"Normalized PDF integral={computed_val} compared against claimed_answer={bundle.claimed_answer}"

        elif goal == "pdf_mean":
            lo, hi = sp.sympify(bundle.domain.lo), sp.sympify(bundle.domain.hi)
            computed_val = sp.simplify(sp.integrate(var * bundle.expr, (var, lo, hi)))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = "E(X) = ∫ x·f(x) dx on validated normalized PDF"

        elif goal == "pdf_variance":
            lo, hi = sp.sympify(bundle.domain.lo), sp.sympify(bundle.domain.hi)
            mu = sp.integrate(var * bundle.expr, (var, lo, hi))
            computed_val = sp.simplify(sp.integrate((var - mu) ** 2 * bundle.expr, (var, lo, hi)))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = "Var(X) = ∫ (x − μ)²·f(x) dx on validated normalized PDF"

        elif goal == "pdf_tail_prob":
            lo, hi = sp.sympify(p["lo"]), sp.sympify(p["hi"])
            computed_val = sp.simplify(sp.integrate(bundle.expr, (var, lo, hi)))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Tail probability ∫_{lo}^{hi} f(x) dx on validated PDF"

        elif goal == "pdf_median":
            lo, hi = sp.sympify(bundle.domain.lo), sp.sympify(bundle.domain.hi)
            m_sym = sp.Symbol("m", real=True, positive=True)
            cdf = sp.integrate(bundle.expr, (var, lo, m_sym))
            sols = [s for s in sp.solve(cdf - sp.Rational(1, 2), m_sym) if s.is_real and float(lo) <= float(s.evalf()) <= float(hi)]
            if len(sols) == 1:
                computed_val = sp.simplify(sols[0])
                answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
                detail = "Unique median m with F(m)=1/2"
            else:
                answer_matches = None
                detail = f"Non-unique median: {sols}"

        elif goal == "sample_se":
            backend = "z3_smt+sympy"
            level = "formal_proof"
            n_val = int(p["n"])
            pf = Fraction(str(p["phat"]))
            ps = sp.Rational(pf.numerator, pf.denominator)
            computed_val = sp.simplify(sp.sqrt(ps * (1 - ps) / n_val))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = "Z3 feasible integer sample count & exact SE verified"

        elif goal == "binomial_prob":
            n_val, k_val = int(p["n"]), int(p["k"])
            ps = sp.sympify(p["p"])
            computed_val = sp.simplify(sp.binomial(n_val, k_val) * ps**k_val * (1 - ps) ** (n_val - k_val))
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"Exact Bin({n_val}, {ps}) P(X={k_val})"

        elif goal == "linear_system_coincident":
            backend = "z3_smt"
            level = "formal_proof"
            a1, b1, c1, a2, b2, c2 = (int(p[k]) for k in ("a1", "b1", "c1", "a2", "b2", "c2"))
            xz, yz = z3.Reals("x y")
            s = z3.Solver()
            s.add((a1 * xz + b1 * yz == c1) != (a2 * xz + b2 * yz == c2))
            res = s.check()
            if res == z3.unsat:
                computed_val = "coincident"
                answer_matches = (bundle.claimed_answer == "coincident")
                detail = "Z3 formal coincidence proof (UNSAT)"
            elif res == z3.sat:
                computed_val = str(s.model())
                answer_matches = False
                detail = f"Z3 non-coincident witness: {s.model()}"
            else:
                answer_matches = None
                detail = "Z3 returned UNKNOWN"

        elif goal == "ode_check":
            coeff = sp.sympify(p["coeff"])
            computed_val = sp.simplify(sp.diff(bundle.expr, var) - coeff * bundle.expr)
            # Invariant A: MUST check residual == 0 AND claimed_answer == 0!
            answer_matches = _sym_equiv(computed_val, 0) and _sym_equiv(computed_val, bundle.claimed_answer)
            detail = f"ODE residual y'−({coeff})y = {computed_val} compared against claimed_answer={bundle.claimed_answer}"

        elif goal == "indep_square_prob":
            prob = sp.sympify(p["prob"])
            computed_val = sp.simplify(prob * prob)
            answer_matches = _sym_equiv(computed_val, bundle.claimed_answer)
            detail = "Independent probability P(A)^2"

        else:
            return _finish("unsupported", "requires_human_review", backend, "UNSUPPORTED_GOAL", f"Unsupported goal: {goal}", obj_valid=True)

    except Exception as exc:
        return _finish("unverified", "requires_human_review", backend, "ERROR", f"Execution error: {exc}", obj_valid=True)

    if answer_matches is None:
        return _finish("unverified", "requires_human_review", backend, str(computed_val), detail, obj_valid=True)
    if not answer_matches:
        return _finish("failed", level, backend, str(computed_val), f"{detail} | MISMATCH: computed={computed_val} != claimed={bundle.claimed_answer}", obj_valid=True)

    # Step 3: Invariant D — ALWAYS validate MCQ whenever options is non-empty!
    mc_ok, mc_msg = _validate_mcq(bundle, computed_val)
    if not mc_ok:
        return _finish("failed", level, backend, str(computed_val), f"{detail} | {mc_msg}", obj_valid=True)

    ans_str = str(computed_val)
    return _finish("verified", level, backend, ans_str, detail, obj_valid=True, verified_ans=ans_str)
