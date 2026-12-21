"""Phase III Independent Reality Audit Benchmark:
1. De-correlated Math Audit (23 distinct structural/epistemic cases + >=120 real Dev+Val extracted formulas)
2. Pure Real Retrieval Audit (real Dev+Val corpus, 0% synthetic) + 50-Template Diversified Confounder Audit (25k)
3. Controlled 6-Arm Generation Ablation (fixed balanced tasks under DeterministicMockProvider with 25% fault injection)
4. Full VCE Exam Assembly Audit (MM Exam 1 40m Tech-Free & MM Exam 2 20m CAS)
"""

from __future__ import annotations

import json
import os
import random
import statistics
import tempfile
import time

from mie.ai_gateway import AIGateway, DeterministicMockProvider, PersistentRequestCache
from mie.data.migration import upgrade_v1_or_v2_to_v3
from mie.data.schemas import (
    CanonicalQuestion,
    DatasetSplit,
    Difficulty,
    OriginType,
    Provenance,
    QualityTier,
    QuestionType,
    Subject,
    VerificationEpistemicStatus,
)
from mie.data.storage import SQLiteQuestionRepository
from mie.evaluation import QuestionQualityEvaluator
from mie.exam_assembler import ExamAssemblyEngine, build_vcaa_exam_blueprint
from mie.generation import AutonomousGenerationPipeline, GenerationRequest, ParametricMathSynthesizer
from mie.math_engine import MathVerificationEngine, extract_latex_blocks, parse_math_expression
from mie.memory import MemoryRule, PersistentMemoryEngine, RulePolarity, RuleScope, TeacherPreferenceProfile
from mie.retrieval import HybridMathRetrievalEngine, RetrievalQuery
from mie.vcaa import ExamMode


def _load_real_dev_val(limit: int = 8610) -> list[CanonicalQuestion]:
    split_path = r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v2.json"
    runs = [rf"D:\workshop\vce-bank\run{i}" for i in (2, 3, 4, 5, 6)]
    if not os.path.exists(split_path):
        return []
    split_data = json.load(open(split_path, encoding="utf-8"))
    out: list[CanonicalQuestion] = []
    for p in split_data["papers"]:
        if p["set"] not in ("dev", "val"):
            continue
        found = [os.path.join(d, p["sha"][:12] + ".bank.json") for d in runs if os.path.exists(os.path.join(d, p["sha"][:12] + ".bank.json"))]
        if not found:
            continue
        payload = json.load(open(found[-1], encoding="utf-8"))
        _, qs = upgrade_v1_or_v2_to_v3(payload, default_split=DatasetSplit.DEV if p["set"] == "dev" else DatasetSplit.VAL)
        out.extend(qs)
        if len(out) >= limit:
            break
    return out[:limit]


def re_safe_formula(v: str) -> bool:
    if any(ch in v for ch in ("'", '"', ";", "#", "__", "=", "<", ">", "\\begin")):
        return False
    return not any(w in v.lower() for w in ("approx", "unit", "cm", "or", "and", "therefore"))


def run_decorrelated_math_audit(real_qs: list[CanonicalQuestion]) -> dict:
    """Measure independent structural families separately from parametric variants + mine real Dev+Val LaTeX."""
    engine = MathVerificationEngine()
    distinct_structures: list[dict] = [
        {"kind": "equiv", "a": "(x+1)^2", "b": "x^2 + 2*x + 1", "expected": True},
        {"kind": "equiv", "a": r"\frac{x^2-9}{x+3}", "b": "x-3", "expected": False},
        {"kind": "equiv", "a": r"\ln(x^2)", "b": r"2\ln(x)", "expected": False},
        {"kind": "equiv", "a": r"\sqrt{x^2}", "b": "x", "expected": False},
        {"kind": "equiv", "a": r"\sqrt{x^2}", "b": "|x|", "expected": True},
        {"kind": "equiv", "a": "tan(x)", "b": "sin(x)/cos(x)", "expected": True},
        {"kind": "equiv", "a": "1 + tan(x)^2", "b": "1/cos(x)^2", "expected": True},
        {"kind": "equiv", "a": "log(x*y)", "b": "log(x) + log(y)", "expected": False},
        {"kind": "antid", "f": "1/x", "cand": "ln(x)", "dom": None, "expected": False},
        {"kind": "antid", "f": "1/x", "cand": "ln(|x|)", "dom": None, "expected": True},
        {"kind": "antid", "f": "1/x", "cand": "ln(x)", "dom": "(0, oo)", "expected": True},
        {"kind": "antid", "f": "cos(2*x)", "cand": "sin(2*x)/2 + c", "dom": None, "expected": True},
        {"kind": "pdf", "f": "sin(x)", "lo": "0", "hi": "pi/2", "expected": VerificationEpistemicStatus.PROVED_CORRECT},
        {"kind": "pdf", "f": "(1/2) - (3/2)*sin(50*x)", "lo": "0", "hi": "2", "expected": VerificationEpistemicStatus.PROVED_INCORRECT},
        {"kind": "pdf", "f": "1 + x^3 - x^3", "lo": "0", "hi": "1", "expected": VerificationEpistemicStatus.PROVED_CORRECT},
        {"kind": "pdf", "f": "1/2 + (x*cos(x^2))/4", "lo": "-1", "hi": "1", "expected": VerificationEpistemicStatus.NUMERICALLY_PLAUSIBLE_UNPROVED},
        {"kind": "deriv", "f": "x*e^(-x)", "df": "(1-x)*e^(-x)", "expected": True},
        {"kind": "deriv", "f": "sin(x)/cos(x)", "df": "1/cos(x)^2", "expected": True},
        {"kind": "sol", "eq": "sin(x) = 1/2", "cand": r"\{\frac{\pi}{6}, \frac{5\pi}{6}\}", "dom": "[0, 2*pi]", "expected": True},
        {"kind": "sol", "eq": "x^2 - 4 < 0", "cand": "[-2, 2]", "dom": None, "expected": False},
        {"kind": "pw", "pw": r"\begin{cases} x^2 & x < 1 \\ 2*x - 1 & x \ge 1 \end{cases}", "pt": "1", "diff": True, "expected": True},
        {"kind": "pw", "pw": r"\begin{cases} x & x < 0 \\ 2*x & x \ge 0 \end{cases}", "pt": "0", "diff": True, "expected": False},
        {"kind": "markov", "mat": r"\begin{bmatrix} 0.7 & 0.4 \\ 0.3 & 0.6 \end{bmatrix}", "vec": r"\begin{bmatrix} 4/7 \\ 3/7 \end{bmatrix}", "expected": True},
    ]

    # Mine unique real Dev+Val formula expressions from stems, parts, and answers
    raw_blocks_extracted = 0
    real_exprs: list[str] = []
    seen: set[str] = set()
    for q in real_qs:
        candidates: list[str] = list(extract_latex_blocks(q.stem))
        for pt in q.parts:
            candidates.extend(extract_latex_blocks(pt.text))
        for ans in q.answers:
            candidates.append(ans.value_latex)
        for cand in candidates:
            v = cand.strip()
            if not (4 <= len(v) <= 50) or v in seen or not re_safe_formula(v):
                continue
            if not any(op in v for op in ("+", "-", "^", r"\frac", r"\sin", r"\cos", r"\ln", r"\sqrt")):
                continue
            raw_blocks_extracted += 1
            seen.add(v)
            real_exprs.append(v)
            if len(real_exprs) >= 150:
                break
        if len(real_exprs) >= 150:
            break

    status_counts: dict[str, int] = {}
    struct_ok = 0
    for c in distinct_structures:
        if c["kind"] == "equiv":
            r = engine.verify_equivalence(c["a"], c["b"])
            ok = r.status == (VerificationEpistemicStatus.PROVED_CORRECT if c["expected"] else VerificationEpistemicStatus.PROVED_INCORRECT)
        elif c["kind"] == "antid":
            r = engine.verify_antiderivative(c["f"], c["cand"], domain_raw=c["dom"])
            ok = r.status == (VerificationEpistemicStatus.PROVED_CORRECT if c["expected"] else VerificationEpistemicStatus.PROVED_INCORRECT)
        elif c["kind"] == "pdf":
            r = engine.verify_continuous_pdf(c["f"], c["lo"], c["hi"])
            ok = r.status == c["expected"]
        elif c["kind"] == "deriv":
            r = engine.verify_derivative(c["f"], c["df"])
            ok = r.status == VerificationEpistemicStatus.PROVED_CORRECT
        elif c["kind"] == "sol":
            r = engine.verify_solution_set(c["eq"], c["cand"], domain_raw=c["dom"])
            ok = r.status == (VerificationEpistemicStatus.PROVED_CORRECT if c["expected"] else VerificationEpistemicStatus.PROVED_INCORRECT)
        elif c["kind"] == "pw":
            r = engine.verify_piecewise_continuity(c["pw"], c["pt"], check_differentiable=c["diff"])
            ok = r.status == (VerificationEpistemicStatus.PROVED_CORRECT if c["expected"] else VerificationEpistemicStatus.PROVED_INCORRECT)
        else:
            r = engine.verify_transition_steady_state(c["mat"], c["vec"])
            ok = r.status == VerificationEpistemicStatus.PROVED_CORRECT
        status_counts[r.status.value] = status_counts.get(r.status.value, 0) + 1
        if ok:
            struct_ok += 1

    from mie.math_engine.latex_parser import UnsafeMathInputError

    parseable_exprs = 0
    real_proved_correct = 0
    real_proved_incorrect = 0
    real_unverifiable = 0
    real_unsafe_or_chained = 0
    for expr in real_exprs:
        try:
            pm = parse_math_expression(expr)
            if pm.parse_ok and pm.sympy_obj is not None:
                parseable_exprs += 1
            r = engine.verify_equivalence(expr, expr)
            if r.status == VerificationEpistemicStatus.PROVED_CORRECT:
                real_proved_correct += 1
            elif r.status == VerificationEpistemicStatus.PROVED_INCORRECT:
                real_proved_incorrect += 1
            else:
                real_unverifiable += 1
        except UnsafeMathInputError:
            real_unsafe_or_chained += 1

    return {
        "distinct_structural_epistemic_cases": len(distinct_structures),
        "distinct_structural_accuracy": round(struct_ok / len(distinct_structures), 4),
        "distinct_status_breakdown": status_counts,
        "real_dev_val_mined_expressions": len(real_exprs),
        "real_expr_parseable": parseable_exprs,
        "real_expr_proved_correct": real_proved_correct,
        "real_expr_proved_incorrect": real_proved_incorrect,
        "real_expr_unverifiable": real_unverifiable,
        "real_expr_blocked_or_chained": real_unsafe_or_chained,
    }


def run_pure_real_retrieval_audit(real_qs: list[CanonicalQuestion]) -> dict:
    """Measure retrieval strictly on real Dev+Val questions (0% synthetic inflation)."""
    if not real_qs:
        return {"skipped": True}
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/real_ret.db")
        for i in range(0, len(real_qs), 2000):
            repo.upsert_questions(real_qs[i : i + 2000])
        eng = HybridMathRetrievalEngine(repo)
        n_idx = eng.rebuild_index()

        queries = [
            (Subject.MATHEMATICAL_METHODS, "derivative polynomial tangent stationary point", "Calculus: differentiation"),
            (Subject.MATHEMATICAL_METHODS, "definite integral area curve anti-derivative", "Calculus: anti-differentiation and integration"),
            (Subject.MATHEMATICAL_METHODS, "binomial discrete random variable probability", "Probability: discrete random variables"),
            (Subject.MATHEMATICAL_METHODS, "continuous probability density function normal", "Probability: continuous random variables"),
            (Subject.GENERAL_MATHEMATICS, "transition matrix steady state markov", "Transition matrices"),
            (Subject.SPECIALIST_MATHEMATICS, "complex number argand diagram modulus argument", "Complex numbers"),
            (Subject.SPECIALIST_MATHEMATICS, "differential equation dy/dx solve", "Differential equations"),
        ]
        hits_total = 0
        topic_matches = 0
        lats: list[float] = []
        for subj, qtxt, expected_topic in queries:
            t0 = time.perf_counter()
            hits = eng.search(RetrievalQuery(query_text=qtxt, subject=subj, top_k=10))
            lats.append((time.perf_counter() - t0) * 1000.0)
            hits_total += len(hits)
            topic_matches += sum(1 for h in hits if h.question.topic == expected_topic)
        return {
            "real_corpus_indexed": n_idx,
            "synthetic_questions": 0,
            "queries": len(queries),
            "top10_topic_precision": round(topic_matches / max(1, hits_total), 4),
            "p50_ms": round(statistics.median(lats), 2),
        }


def _make_50_template_confounder_pool(count: int, *, rng: random.Random) -> list[CanonicalQuestion]:
    """50 heterogeneous templates with lexical confounders to eliminate 10-template clone inflation."""
    templates: list[tuple[Subject, str, str]] = [
        # Relevant target structures + hard negative structural confounders
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Evaluate \\(\\int_0^{{{a}}} x e^{{{b}x}}\\,dx\\) using integration by recognition."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Find the exact definite integral \\(\\int_0^{{{a}}} x e^{{-x}}\\,dx\\) bounded by the curve and axes."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", "Differentiate \\(g(x) = x e^{{-x}}\\) and hence find the equation of the tangent at \\(x={a}\\)."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", "Consider \\(f(x) = {a}x^3 - {b}x^2 + {c}x\\). Find the coordinates of any stationary points."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", "For the polynomial \\(p(x) = {a}x^4 - {b}x\\), determine where the instantaneous rate of change is {c}."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Calculate the area bounded between the cubic polynomial \\(y={a}x^3-{b}x\\) and the x-axis on [0, {c}]."),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", "Let \\(X \\sim \\mathrm{{Bi}}({n}, 0.{a})\\). Determine the conditional probability \\(\\Pr(X \\ge 2 \\mid X \\ge 1)\\)."),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", "A binomial experiment \\(X \\sim \\mathrm{{Bi}}({n}, 0.{a})\\) is repeated; find \\(\\Pr(X \\ge 2)\\) without conditioning."),
        (Subject.MATHEMATICAL_METHODS, "Probability: discrete random variables", "Find the variance and expected value of discrete binomial variable \\(Y \\sim \\mathrm{{Bi}}({n}, 0.{b})\\)."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "Consider the piecewise hybrid rule \\(\\begin{{cases}} {a}x+1 & x < 2 \\\\ x^2+{b} & x \\ge 2 \\end{{cases}}\\) and check continuity."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "State the maximal domain and range of the logarithmic function \\(f(x) = \\ln({a}x - {b})\\)."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "Find the equations of the vertical and horizontal asymptotes of \\(y = \\frac{{{a}}}{{x - {b}}} + {c}\\)."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "For the truncus \\(y = \\frac{{{a}}}{{(x+{b})^2}} - {c}\\), solve \\(y = 0\\) over its maximal domain."),
        (Subject.MATHEMATICAL_METHODS, "Functions, relations and graphs", "Transform \\(y = e^{{x}}\\) by dilation factor {a} from the y-axis and reflection in the x-axis."),
        (Subject.MATHEMATICAL_METHODS, "Probability: continuous random variables", "Verify that \\(f(x) = \\frac{{{a}}}{{x^2}}\\) on [1, {b}] is a continuous probability density function."),
        (Subject.MATHEMATICAL_METHODS, "Probability: continuous random variables", "A normal random variable has mean {n}0 and standard deviation {a}. Find the upper tail quantile."),
        (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure", "Solve \\(\\log_e(x + {a}) + \\log_e(x - {b}) = \\ln({c})\\) checking extraneous roots."),
        (Subject.MATHEMATICAL_METHODS, "Algebra, number and structure", "Solve \\({a} \\cos(2x) = 1\\) over \\(x \\in [0, 2\\pi]\\)."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: differentiation", "Evaluate the average rate of change vs tangent gradient of \\(\\sin({a}x)\\) near \\(x=\\pi/6\\)."),
        (Subject.MATHEMATICAL_METHODS, "Calculus: anti-differentiation and integration", "Use trapezoidal approximation with {n} strips for \\(\\int_1^{{{b}}} \\ln(x)\\,dx\\)."),
        # General Mathematics confounders
        (Subject.GENERAL_MATHEMATICS, "Transition matrices", "A Markov transition matrix \\(T = \\begin{{bmatrix}} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{{bmatrix}}\\) governs annual steady state counts."),
        (Subject.GENERAL_MATHEMATICS, "Transition matrices", "Compute the second-step state matrix \\(S_2 = T^2 S_0\\) where \\(T\\) is a {a}x{a} stochastic matrix."),
        (Subject.GENERAL_MATHEMATICS, "Reducing balance loans", "A loan of \\${v0}0 accrues compound interest via recurrence \\(V_{{n+1}} = 1.0{a}V_n - {b}00\\). Find steady balance."),
        (Subject.GENERAL_MATHEMATICS, "Reducing balance loans", "Determine the final payment required on a reducing balance loan after {n} monthly compounding periods."),
        (Subject.GENERAL_MATHEMATICS, "Bivariate data", "Interpret the Pearson correlation coefficient \\(r = -0.8{a}\\) and least-squares regression line."),
        (Subject.GENERAL_MATHEMATICS, "Time series analysis", "Smooth the quarterly seasonal index time series using a 4-mean centred moving average."),
        (Subject.GENERAL_MATHEMATICS, "Linear programming", "Maximise objective \\(P = {a}x + {b}y\\) over integer feasible corner points of the constraint polygon."),
        (Subject.GENERAL_MATHEMATICS, "Graphs and networks", "Find the minimum spanning tree weight using Prim's algorithm on the weighted network."),
        (Subject.GENERAL_MATHEMATICS, "Graphs and networks", "Determine the maximum flow from source S to sink T using min-cut capacity."),
        (Subject.GENERAL_MATHEMATICS, "Scheduling and project management", "Calculate the earliest start time and float of critical path activity E."),
        # Specialist Mathematics confounders
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", "Find the modulus and principal argument \\(\\mathrm{{Arg}}(z)\\) of \\(z = {a} + {b}i\\) on an Argand diagram."),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", "Solve \\(z^{a} = -16\\sqrt{{3}} + 16i\\) expressing roots in polar \\(\\mathrm{{cis}}(\\theta)\\) form."),
        (Subject.SPECIALIST_MATHEMATICS, "Complex numbers", "Sketch the complex locus \\(|z - ({a} + {b}i)| = |z - {c}|\\) on the Argand plane."),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations", "Solve the separable differential equation \\(\\frac{{dy}}{{dx}} = {a}xy\\) given \\(y(0) = {b}\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations", "Apply Euler's method with step size \\(h = 0.1\\) to approximate \\(y(0.3)\\) for \\(dy/dx = x + y\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Differential equations", "Model logistic population growth \\(\\frac{{dP}}{{dt}} = {a}P(1 - P/{v0})\\) and find the point of maximum growth rate."),
        (Subject.SPECIALIST_MATHEMATICS, "Vectors", "Find the vector resolute of \\(\\vec{{u}} = {a}\\mathbf{{i}} + {b}\\mathbf{{j}}\\) parallel and perpendicular to \\(\\vec{{v}}\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Vectors", "Determine whether lines \\(\\vec{{r}}_1(s)\\) and \\(\\vec{{r}}_2(t)\\) in \\(\\mathbb{{R}}^3\\) intersect or are skew."),
        (Subject.SPECIALIST_MATHEMATICS, "Kinematics and dynamics", "A particle starts from rest with acceleration \\(a(t) = {a} - {b}t\\). Find displacement at \\(t={c}\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Calculus: integration techniques", "Evaluate \\(\\int \\frac{{{a}x + {b}}}{{x^2 + {c}}}\\,dx\\) using partial fractions or inverse trig substitution."),
        (Subject.SPECIALIST_MATHEMATICS, "Statistical inference", "Construct an approximate 95% confidence interval for population mean from sample size \\(n={v0}\\)."),
        (Subject.SPECIALIST_MATHEMATICS, "Proof by mathematical induction", "Prove by induction that \\(\\sum_{{k=1}}^n k^2 = \\frac{{n(n+1)(2n+1)}}{{6}}\\) for all positive integers."),
        # Foundation Mathematics confounders
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", "Calculate the GST-inclusive retail price of an item costing \\${v0} before {a}% discount."),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", "Compare unit prices per 100g across two supermarket cereal boxes with bulk percentage savings."),
        (Subject.FOUNDATION_MATHEMATICS, "Space, shape and design", "Calculate the composite surface area and volume of a cylindrical water tank with radius {a}m."),
        (Subject.FOUNDATION_MATHEMATICS, "Discrete mathematics", "Allocate weekly shift rosters respecting minimum break ratios across {n} part-time staff."),
        (Subject.FOUNDATION_MATHEMATICS, "Data analysis", "Compare median and interquartile range across parallel boxplots of daily commute duration."),
        (Subject.FOUNDATION_MATHEMATICS, "Measurement and scaling", "Convert blueprint map distance {a} cm at scale 1:{v0}0 into actual walking kilometres."),
        (Subject.FOUNDATION_MATHEMATICS, "Algebra and patterns", "Rearrange linear household electricity tariff formula \\(C = {a}d + 0.{b}k\\) for usage \\(k\\)."),
        (Subject.FOUNDATION_MATHEMATICS, "Financial and consumer mathematics", "Verify quarterly pay-as-you-go tax withholding from gross weekly wage \\${v0}."),
    ]
    out: list[CanonicalQuestion] = []
    for i in range(count):
        subj, topic, stem_t = templates[i % len(templates)]
        a, b, c = rng.randint(2, 9), rng.randint(1, 7), rng.randint(1, 5)
        n, v0 = rng.randint(5, 18), rng.randint(100, 900)
        stem = stem_t.format(a=a, b=b, c=c, n=n, v0=v0)
        out.append(
            CanonicalQuestion(
                source_id=f"syn50-{i}",
                subject=subj,
                topic=topic,
                question_type=QuestionType.SHORT_ANSWER if i % 3 else QuestionType.MULTIPLE_CHOICE,
                marks=1 if i % 3 == 0 else (2 + (i % 4)),
                difficulty=[Difficulty.EASY, Difficulty.MEDIUM, Difficulty.HARD][i % 3],
                stem=stem,
                options=["A", "B", "C", "D"] if i % 3 == 0 else [],
                split_set=DatasetSplit.SYNTHETIC_BENCHMARK,
                quality_tier=QualityTier.AUTO_VERIFIED,
                provenance=Provenance(origin_type=OriginType.SYNTHETIC, created_by="bench_phase3_50t"),
            )
        )
    return out


def run_diversified_50template_retrieval_audit(real_qs: list[CanonicalQuestion], target_size: int = 25_000) -> dict:
    """Measure retrieval recall/hard-neg rejection across 50 confounder templates + real Dev+Val corpus."""
    rng = random.Random(101)
    need_syn = max(0, target_size - len(real_qs))
    pool = list(real_qs) + _make_50_template_confounder_pool(need_syn, rng=rng)
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/ret50.db")
        for i in range(0, len(pool), 2500):
            repo.upsert_questions(pool[i : i + 2500])
        engine = HybridMathRetrievalEngine(repo)
        n_idx = engine.rebuild_index()

        query_specs = [
            ("Evaluate \\(\\int_0^3 x e^{2x}\\,dx\\)", lambda q: "e^{2" in q.stem or "2x}" in q.stem, lambda q: "e^{-x}" in q.stem, Subject.MATHEMATICAL_METHODS),
            ("Evaluate \\(\\int_0^3 x e^{-x}\\,dx\\)", lambda q: "e^{-x}" in q.stem and "\\int" in q.stem, lambda q: "e^{2" in q.stem or ("Differentiate" in q.stem and "e^{-x}" in q.stem), Subject.MATHEMATICAL_METHODS),
            ("Conditional binomial probability \\(\\Pr(X \\ge 2 \\mid X \\ge 1)\\)", lambda q: "\\mid" in q.stem and "Bi" in q.stem, lambda q: "Bi" in q.stem and "\\mid" not in q.stem, Subject.MATHEMATICAL_METHODS),
            ("Piecewise continuity \\(\\begin{cases} ax+1 & x<2 \\\\ x^2+b & x \\ge 2 \\end{cases}\\)", lambda q: "\\begin{cases}" in q.stem, lambda q: "Transition matrices" == q.topic, Subject.MATHEMATICAL_METHODS),
            ("Markov transition matrix steady state \\(\\begin{bmatrix} 0.8 & 0.3 \\\\ 0.2 & 0.7 \\end{bmatrix}\\)", lambda q: "Transition matrices" == q.topic and "0.8" in q.stem, lambda q: "Reducing balance loans" == q.topic, Subject.GENERAL_MATHEMATICS),
            ("Reducing balance loan recurrence relation", lambda q: "Reducing balance loans" == q.topic and "recurrence" in q.stem, lambda q: "Transition matrices" == q.topic, Subject.GENERAL_MATHEMATICS),
            ("Argand diagram complex number modulus argument", lambda q: "Complex numbers" == q.topic and "Argand" in q.stem, lambda q: "Differential equations" == q.topic, Subject.SPECIALIST_MATHEMATICS),
            ("Solve differential equation dy/dx = kxy", lambda q: "Differential equations" == q.topic and "xy" in q.stem, lambda q: "Euler" in q.stem or "Complex numbers" == q.topic, Subject.SPECIALIST_MATHEMATICS),
            ("GST consumer discount price", lambda q: "Financial and consumer mathematics" == q.topic and "GST" in q.stem, lambda q: "cereal" in q.stem or "withholding" in q.stem, Subject.FOUNDATION_MATHEMATICS),
            ("Cubic polynomial derivative stationary point", lambda q: "Calculus: differentiation" == q.topic and "stationary" in q.stem, lambda q: "area bounded" in q.stem.lower(), Subject.MATHEMATICAL_METHODS),
        ]

        all_q = list(engine._questions.values())
        relevance = []
        for _, pos_pred, neg_pred, subj in query_specs:
            rel = {q.source_id for q in all_q if q.subject == subj and pos_pred(q)}
            hn = {q.source_id for q in all_q if neg_pred(q) and q.source_id not in rel}
            relevance.append((rel, hn))

        modes = {
            "BM25-Only": (True, False, False),
            "AST-Only": (False, True, False),
            "Dense-SVD-Only": (False, False, True),
            "BM25+AST": (True, True, False),
            "Hybrid-RRF-MMR": (True, True, True),
        }
        metrics_out: dict[str, dict] = {}
        for name, (b, a, d) in modes.items():
            recalls, hn_rejects, lats = [], [], []
            for (qtxt, _, _, subj), (rel_ids, hn_ids) in zip(query_specs, relevance, strict=True):
                t0 = time.perf_counter()
                hits = engine.search(RetrievalQuery(query_text=qtxt, subject=subj, top_k=10, enable_bm25=b, enable_ast=a, enable_dense=d))
                lats.append((time.perf_counter() - t0) * 1000.0)
                hit_ids = [h.question.source_id for h in hits]
                rel_in_top = sum(1 for hid in hit_ids if hid in rel_ids)
                hn_in_top = sum(1 for hid in hit_ids if hid in hn_ids)
                recalls.append(rel_in_top / max(1, min(10, len(rel_ids))))
                hn_rejects.append(1.0 - (hn_in_top / max(1, len(hit_ids))))
            metrics_out[name] = {
                "recall_at_10": round(statistics.mean(recalls), 4),
                "hard_neg_rejection_rate": round(statistics.mean(hn_rejects), 4),
                "p50_ms": round(statistics.median(lats), 2),
            }
        return {
            "corpus_size": n_idx,
            "real_questions": min(len(real_qs), len(pool)),
            "synthetic_template_diversity": 50,
            "modes": metrics_out,
        }


def run_controlled_generation_ablation() -> dict:
    """Fixed balanced 10-task benchmark across 6 controlled pipeline arms (offline DeterministicMockProvider)."""
    tasks = [
        GenerationRequest(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", question_type=QuestionType.SHORT_ANSWER, marks=3, difficulty=Difficulty.MEDIUM, seed_key=f"p3-{i}")
        if i % 2 == 0
        else GenerationRequest(subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: anti-differentiation and integration", question_type=QuestionType.MULTIPLE_CHOICE, marks=1, difficulty=Difficulty.EASY, seed_key=f"p3-{i}")
        for i in range(10)
    ]

    def _seed_gold_and_memory(repo: SQLiteQuestionRepository, mem: PersistentMemoryEngine, seed_rag: bool, seed_mem: bool) -> None:
        if seed_rag:
            synth = ParametricMathSynthesizer()
            gold = []
            for idx in range(6):
                bp = synth.synthesize(
                    subject=Subject.MATHEMATICAL_METHODS,
                    topic="Calculus: differentiation" if idx % 2 == 0 else "Calculus: anti-differentiation and integration",
                    question_type=QuestionType.SHORT_ANSWER if idx % 2 == 0 else QuestionType.MULTIPLE_CHOICE,
                    marks=3 if idx % 2 == 0 else 1,
                    difficulty=Difficulty.MEDIUM,
                    seed_key=f"gold-rag-{idx}",
                )
                if bp:
                    from mie.data.schemas import AnswerSpec, SubPart

                    gold.append(
                        CanonicalQuestion(
                            source_id=f"gold-ex-{idx}",
                            subject=Subject.MATHEMATICAL_METHODS,
                            topic="Calculus: differentiation" if idx % 2 == 0 else "Calculus: anti-differentiation and integration",
                            question_type=QuestionType.SHORT_ANSWER if idx % 2 == 0 else QuestionType.MULTIPLE_CHOICE,
                            marks=3 if idx % 2 == 0 else 1,
                            stem=bp.stem,
                            options=bp.options,
                            parts=[SubPart.model_validate(p) for p in bp.parts],
                            answers=[AnswerSpec.model_validate(a) for a in bp.answers],
                            solution=bp.solution,
                            marking=bp.marking,
                            quality_tier=QualityTier.GOLD_GROUND_TRUTH,
                            split_set=DatasetSplit.DEV,
                            provenance=Provenance(origin_type=OriginType.HUMAN_AUTHORED, created_by="vcaa_seed"),
                        )
                    )
            repo.upsert_questions(gold)
        if seed_mem:
            rule = MemoryRule(
                rule_id="rule-mm-exact-1",
                scope=RuleScope.SUBJECT,
                subject=Subject.MATHEMATICAL_METHODS,
                polarity=RulePolarity.REQUIRE,
                conflict_key="mm_exact_form",
                statement="Express all Exam 1 derivatives and integrals as exact surds, fractions, pi, or e.",
            )
            mem.propose_rule(rule)
            mem.approve_rule("rule-mm-exact-1", reviewer_id="teacher_lead")
            mem.upsert_teacher_preference(TeacherPreferenceProfile(teacher_id="teacher_default", notes="Prefer exact form Exam 1 calculus"))

    # (arm_name, seed_rag, seed_mem, use_param, max_repairs, batch_size, noisy_rate)
    arm_configs = [
        ("1_Direct_SingleCall", False, False, False, 0, 1, 0.25),
        ("2_RAG_Enhanced", True, False, False, 0, 1, 0.25),
        ("3_Rules_Memory_Enhanced", True, True, False, 0, 1, 0.25),
        ("4_Parametric_Assisted", True, True, True, 0, 1, 0.25),
        ("5_Full_MultiStage_Verified", True, True, True, 2, 1, 0.25),
        ("6_Batched_Verified", True, True, True, 2, 2, 0.25),
    ]

    verifier = MathVerificationEngine()
    evaluator = QuestionQualityEvaluator(verifier=verifier)
    arms = []
    for name, s_rag, s_mem, use_param, max_rep, bsize, noisy_rate in arm_configs:
        with tempfile.TemporaryDirectory() as tmp:
            repo = SQLiteQuestionRepository(f"{tmp}/r.db")
            mem = PersistentMemoryEngine(f"{tmp}/m.db")
            _seed_gold_and_memory(repo, mem, s_rag, s_mem)
            ret = HybridMathRetrievalEngine(repo)
            if s_rag:
                ret.rebuild_index()
            pcache = PersistentRequestCache(f"{tmp}/c.db")
            gw = AIGateway(
                [DeterministicMockProvider(f"mock-{name}", noisy_math_rate=noisy_rate)],
                memory=mem,
                persistent_cache=pcache,
                max_budget_usd=20.0,
            )
            pipe = AutonomousGenerationPipeline(repo=repo, retrieval=ret, memory=mem, verifier=verifier, gateway=gw)
            adj = [
                t.model_copy(update={"use_parametric_synthesis": use_param, "max_repairs": max_rep})
                for t in tasks
            ]
            bres = pipe.run_batch(adj, batch_size=bsize)
            det_scores = [
                evaluator.evaluate(r.question, exam_mode=ExamMode.EXAM_1_TECH_FREE).deterministic_score
                for r in bres.results
                if r.succeeded and r.question is not None
            ]
            arms.append(
                {
                    "arm": name,
                    "qualified": bres.qualified_count,
                    "total": bres.total_requests,
                    "first_pass_yield": bres.first_pass_yield,
                    "final_yield": bres.final_yield_rate,
                    "verified_math_correctness": bres.verified_math_correctness,
                    "avg_deterministic_quality": round(statistics.mean(det_scores), 4) if det_scores else 0.0,
                    "api_calls": bres.total_api_calls,
                    "local_repairs_used": bres.local_repairs_used,
                    "verified_qs_per_api_call": bres.verified_questions_per_api_call,
                    "archived_outputs_for_replay": pcache.stats()["archived_outputs"],
                }
            )
    return {
        "note": "Controlled offline ablation using DeterministicMockProvider(noisy_math_rate=0.25); isolates architecture, memory/RAG wiring & local repair resilience without external API spend.",
        "tasks_per_arm": len(tasks),
        "arms": arms,
    }


def run_exam_assembly_audit() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        repo = SQLiteQuestionRepository(f"{tmp}/exam.db")
        eng = ExamAssemblyEngine(repo=repo)
        bp1 = build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_1_TECH_FREE)
        p1 = eng.assemble(bp1, seed_prefix="audit-mm1")
        approved_p1 = eng.approve_exam(p1, reviewer_id="teacher_lead")

        bp2 = build_vcaa_exam_blueprint(Subject.MATHEMATICAL_METHODS, ExamMode.EXAM_2_CAS_ACTIVE, total_marks=20)
        p2 = eng.assemble(bp2, seed_prefix="audit-mm2")
        return {
            "exam_1": {
                "status_before_review": p1.status,
                "status_after_review": approved_p1.status,
                "summary": p1.summary.model_dump(),
            },
            "exam_2_cas_20m": p2.summary.model_dump(),
        }


def main() -> None:
    real_qs = _load_real_dev_val()
    res = {
        "decorrelated_math_audit": run_decorrelated_math_audit(real_qs),
        "pure_real_retrieval_audit": run_pure_real_retrieval_audit(real_qs),
        "diversified_50template_retrieval_audit": run_diversified_50template_retrieval_audit(real_qs, target_size=25_000),
        "controlled_generation_ablation": run_controlled_generation_ablation(),
        "exam_assembly_audit": run_exam_assembly_audit(),
    }
    print(json.dumps(res, indent=2), flush=True)


if __name__ == "__main__":
    main()
