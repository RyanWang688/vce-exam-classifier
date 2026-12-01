"""Source-attributed VCAA VCE Mathematics Knowledge Graph (in-memory zero-daemon multigraph)."""

from __future__ import annotations

from collections import defaultdict, deque

from mie.data.schemas import Subject
from mie.knowledge_graph.models import (
    AssessmentSkillNode,
    ConceptNode,
    EdgeRelation,
    FormulaTheoremNode,
    KnowledgeEdge,
    MisconceptionNode,
    SolutionStrategyNode,
)


class VCEKnowledgeGraph:
    """Typed knowledge graph linking concepts, formulas, strategies, misconceptions, prerequisites & VCAA versions."""

    def __init__(self) -> None:
        self.concepts: dict[str, ConceptNode] = {}
        self.formulas: dict[str, FormulaTheoremNode] = {}
        self.strategies: dict[str, SolutionStrategyNode] = {}
        self.misconceptions: dict[str, MisconceptionNode] = {}
        self.skills: dict[str, AssessmentSkillNode] = {}
        self.edges: list[KnowledgeEdge] = []
        self._out: dict[str, list[KnowledgeEdge]] = defaultdict(list)
        self._in: dict[str, list[KnowledgeEdge]] = defaultdict(list)

    def add_edge(self, edge: KnowledgeEdge) -> None:
        self.edges.append(edge)
        self._out[edge.source_id].append(edge)
        self._in[edge.target_id].append(edge)

    def get_prerequisites(self, concept_id: str) -> list[ConceptNode]:
        """Return topological prerequisites (BFS upstream along PREREQUISITE_OF edges)."""
        visited: set[str] = set()
        out: list[ConceptNode] = []
        q: deque[str] = deque([concept_id])
        while q:
            cur = q.popleft()
            for e in self._in.get(cur, ()):
                if e.relation == EdgeRelation.PREREQUISITE_OF and e.source_id not in visited:
                    visited.add(e.source_id)
                    if e.source_id in self.concepts:
                        out.append(self.concepts[e.source_id])
                    q.append(e.source_id)
        return out

    def find_composable_pairs(self, subject: Subject | None = None) -> list[tuple[ConceptNode, ConceptNode, str]]:
        """Return valid multi-concept synthesis combinations grounded by VCAA Study Design edges."""
        pairs: list[tuple[ConceptNode, ConceptNode, str]] = []
        for e in self.edges:
            if e.relation != EdgeRelation.COMPOSES_WITH:
                continue
            ca = self.concepts.get(e.source_id)
            cb = self.concepts.get(e.target_id)
            if ca and cb and (subject is None or (ca.subject == subject and cb.subject == subject)):
                pairs.append((ca, cb, e.rationale))
        return pairs

    def get_misconceptions_for_concept(self, concept_id: str) -> list[MisconceptionNode]:
        res: list[MisconceptionNode] = []
        for e in self._out.get(concept_id, ()):
            if e.relation == EdgeRelation.HAS_MISCONCEPTION and e.target_id in self.misconceptions:
                res.append(self.misconceptions[e.target_id])
        return res

    def get_formulas_for_concept(self, concept_id: str) -> list[FormulaTheoremNode]:
        res: list[FormulaTheoremNode] = []
        for e in self._out.get(concept_id, ()):
            if e.relation == EdgeRelation.USES_FORMULA and e.target_id in self.formulas:
                res.append(self.formulas[e.target_id])
        return res

    def match_solution_strategies(
        self,
        text: str,
        *,
        ir_tags: set[str] | None = None,
        subject: Subject | None = None,
        top_k: int = 3,
    ) -> list[tuple[SolutionStrategyNode, float]]:
        """Score relevant mathematical solution strategies from text cues & CanonicalMathIR tags."""
        low = (text or "").lower()
        tags = ir_tags or set()
        subj_strats: set[str] | None = None
        if subject is not None:
            subj_strats = {
                e.target_id
                for cid, c in self.concepts.items()
                if c.subject == subject
                for e in self._out.get(cid, ())
                if e.relation == EdgeRelation.SOLVED_BY_STRATEGY
            }

        scored: list[tuple[float, SolutionStrategyNode]] = []
        for st in self.strategies.values():
            if subj_strats is not None and st.node_id not in subj_strats:
                continue
            kw_hits = sum(1 for kw in st.keywords if kw in low)
            ir_hits = sum(1 for tg in st.ir_tags if tg in tags)
            score = kw_hits * 1.0 + ir_hits * 1.8
            if score > 0:
                scored.append((score, st))
        scored.sort(key=lambda x: (-x[0], x[1].node_id))
        return [(st, sc) for sc, st in scored[:top_k]]

    def map_study_design_version(self, subject: Subject, topic_text: str, year: int) -> list[str]:
        """Map legacy syllabus topics & flag removed content using version edges."""
        notes: list[str] = []
        low = (topic_text or "").lower()
        for e in self.edges:
            if e.relation != EdgeRelation.MAPS_STUDY_DESIGN_VERSION:
                continue
            subj_meta = e.metadata.get("subject")
            max_year = int(e.metadata.get("removed_after_year", 9999))
            kws = e.metadata.get("keywords", [])
            if (subj_meta == subject.value or subj_meta == "*") and year <= max_year:
                if any(k in low for k in kws):
                    notes.append(e.rationale)
        return notes

    def stats(self) -> dict[str, int]:
        return {
            "concepts": len(self.concepts),
            "formulas": len(self.formulas),
            "strategies": len(self.strategies),
            "misconceptions": len(self.misconceptions),
            "skills": len(self.skills),
            "edges": len(self.edges),
        }


def build_default_vcaa_knowledge_graph() -> VCEKnowledgeGraph:
    """Construct the canonical VCAA 2016-2027 VCE Mathematics Knowledge Graph."""
    g = VCEKnowledgeGraph()

    concepts = [
        ConceptNode(node_id="mm.func_dom", subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", title="Maximal Domains, Range & Hybrid Functions", definition="Maximal real domain ensuring positive log arguments, non-negative even roots, and non-zero denominators; piecewise continuity & differentiability.", domain_constraints="Subset of R"),
        ConceptNode(node_id="mm.inv_comp", subject=Subject.MATHEMATICAL_METHODS, topic="Functions, relations and graphs", title="Inverse & Composite Functions", definition="f^{-1} exists iff f is one-to-one; dom(f^{-1}) = ran(f) and ran(f^{-1}) = dom(f); fog defined when ran(g) subset dom(f)."),
        ConceptNode(node_id="mm.alg_exp_log", subject=Subject.MATHEMATICAL_METHODS, topic="Algebra, number and structure", title="Exponential, Logarithmic & Discriminant Equations", definition="Exact solving of e^{kx}, ln(g(x)) = c with extraneous root checks in dom(g), and tangent/intersection discriminant Delta = 0."),
        ConceptNode(node_id="mm.diff_rules", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", title="Chain, Product & Quotient Rules", definition="Analytical differentiation of composite, product, and rational elementary functions including exponential, log, and circular."),
        ConceptNode(node_id="mm.stat_tangent", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: differentiation", title="Stationary Points, Tangents & Normals", definition="f'(x_0) = 0 locates stationary points classified via sign test or f''(x_0); tangent slope f'(x_0), normal slope -1/f'(x_0)."),
        ConceptNode(node_id="mm.int_recog", subject=Subject.MATHEMATICAL_METHODS, topic="Calculus: anti-differentiation and integration", title="Anti-differentiation, Fundamental Theorem & By Recognition", definition="Using d/dx F(x) = f(x) to evaluate exact indefinite/definite integrals and bounded areas above/below the axis."),
        ConceptNode(node_id="mm.prob_disc", subject=Subject.MATHEMATICAL_METHODS, topic="Probability: discrete random variables", title="Binomial & Conditional Probability", definition="X ~ Bi(n, p) with Pr(A|B) = Pr(A intersect B)/Pr(B), E(X)=np, Var(X)=np(1-p)."),
        ConceptNode(node_id="mm.prob_cont", subject=Subject.MATHEMATICAL_METHODS, topic="Probability: continuous random variables", title="Continuous PDFs & Normal Quantiles", definition="f(x) >= 0 on support and integral_support f(x)dx = 1; normal standardisation Z = (X - mu)/sigma."),
        ConceptNode(node_id="sm.complex", subject=Subject.SPECIALIST_MATHEMATICS, topic="Complex numbers", title="Argand Polar Form, Conjugates & De Moivre Roots", definition="z = r cis(theta), conjugate bar(z) = a - bi, n-th roots equally spaced by 2*pi/n on circle radius r^{1/n}."),
        ConceptNode(node_id="sm.ode", subject=Subject.SPECIALIST_MATHEMATICS, topic="Differential equations", title="Separable/Logistic ODEs & Euler Approximation", definition="Analytic IVP separation of variables int g(y)dy = int h(x)dx vs numerical Euler y_{n+1} = y_n + h*f(x_n, y_n)."),
        ConceptNode(node_id="sm.vectors", subject=Subject.SPECIALIST_MATHEMATICS, topic="Vectors", title="Vector Dot Product, Resolute & Kinematics", definition="Vector resolute parallel (u.hat(v))hat(v), orthogonal vectors u.v = 0, and r(t) integration/differentiation."),
        ConceptNode(node_id="gm.markov", subject=Subject.GENERAL_MATHEMATICS, topic="Transition matrices", title="Stochastic Transition Matrices & Steady State", definition="S_{n+1} = T S_n where columns of T sum to 1; steady state satisfies T S = S and sum(S_i) = 1."),
        ConceptNode(node_id="gm.loans", subject=Subject.GENERAL_MATHEMATICS, topic="Reducing balance loans", title="Financial Recurrence & Reducing Balance Loans", definition="V_{n+1} = R*V_n - D models compound interest reducing balance repayments."),
        ConceptNode(node_id="gm.networks", subject=Subject.GENERAL_MATHEMATICS, topic="Graphs and networks", title="Minimum Spanning Tree & Max-Flow Min-Cut", definition="Prim/Kruskal MST minimisation and max-flow equal to minimum s-t cut capacity."),
        ConceptNode(node_id="fm.finance", subject=Subject.FOUNDATION_MATHEMATICS, topic="Financial and consumer mathematics", title="GST, Discounts & Consumer Comparisons", definition="Percentage markup/discount multi-stage inverse GST calculations (1/11 of GST-inclusive price)."),
        ConceptNode(node_id="fm.measure", subject=Subject.FOUNDATION_MATHEMATICS, topic="Measurement and scaling", title="Scale Factors, Surface Area & Composite Volume", definition="Linear scale factor k implies area scale k^2 and volume scale k^3."),
    ]
    for c in concepts:
        g.concepts[c.node_id] = c

    formulas = [
        FormulaTheoremNode(node_id="f.chain", title="Chain Rule", latex=r"\frac{d}{dx}f(g(x)) = f'(g(x))g'(x)", applicability_conditions="f differentiable at g(x) and g differentiable at x"),
        FormulaTheoremNode(node_id="f.int_inv", title="Logarithmic Antiderivative", latex=r"\int \frac{1}{x}\,dx = \ln|x| + c", applicability_conditions="Valid on R\\{0}; ln(x) + c valid only for x > 0", proof_conditions="Absolute value required when interval crosses or includes negative reals"),
        FormulaTheoremNode(node_id="f.bayes_cond", title="Conditional Probability", latex=r"\Pr(A \mid B) = \frac{\Pr(A \cap B)}{\Pr(B)}", applicability_conditions="Pr(B) > 0"),
        FormulaTheoremNode(node_id="f.cont_pdf", title="PDF Normalization & Non-negativity", latex=r"\int_{-\infty}^{\infty} f(x)\,dx = 1,\quad f(x) \ge 0", applicability_conditions="f piecewise continuous on support"),
        FormulaTheoremNode(node_id="f.demoivre", title="De Moivre's Theorem", latex=r"(r\,\mathrm{cis}(\theta))^n = r^n\,\mathrm{cis}(n\theta)", applicability_conditions="r >= 0, n in Z"),
        FormulaTheoremNode(node_id="f.markov_ss", title="Markov Steady State", latex=r"T S^* = S^*,\quad \sum S^*_i = 1", applicability_conditions="T regular column-stochastic matrix"),
    ]
    for f in formulas:
        g.formulas[f.node_id] = f

    strategies = [
        SolutionStrategyNode(node_id="s.cubic_stat", name="Stationary Point & Inverse Polynomial Identification", steps=["Compute f'(x)", "Solve f'(x)=0 over domain", "Use y-values & second derivative / sign diagram"], keywords=["cubic", "polynomial", "derivative", "stationary", "turning", "tangent"], ir_tags=["ast:derivative"]),
        SolutionStrategyNode(node_id="s.int_by_recog", name="Integration by Recognition", steps=["Differentiate product/composite g(x)", "Express target integrand in terms of g'(x)", "Integrate algebraically & apply limits"], cognitive_load="high", keywords=["hence", "integrate", "recognition", "definite integral", "area", "e^{", "e^-"], ir_tags=["ast:integral", "ast:neg_exp", "ast:scaled_pos_exp"]),
        SolutionStrategyNode(node_id="s.cond_binomial", name="Conditional Binomial Conditioning Reduction", steps=["Identify condition event B", "Compute intersection A cap B / B using Bi(n,p)", "Divide exact probabilities"], keywords=["binomial", "conditional", "given", "bi("], ir_tags=["ast:binomial", "ast:conditional_prob"]),
        SolutionStrategyNode(node_id="s.piecewise_smooth", name="Piecewise Limit & Left-Right Derivative Matching", steps=["Equate left and right limits at knot", "Equate left and right derivatives for differentiability"], keywords=["piecewise", "hybrid", "continuous", "differentiable", "cases"], ir_tags=["ast:piecewise"]),
        SolutionStrategyNode(node_id="s.ode_sep", name="Separable Differential Equation IVP", steps=["Separate variables g(y)dy = h(x)dx", "Integrate both sides + constant C", "Substitute initial condition"], keywords=["differential equation", "dy/dx", "initial", "separable"], ir_tags=["ast:ode"]),
        SolutionStrategyNode(node_id="s.markov_iter", name="Transition Matrix Iteration & Steady State Solve", steps=["Verify column sums == 1", "Iterate S_n = T^n S_0 or solve (T - I)S = 0"], keywords=["transition", "matrix", "steady state", "markov"], ir_tags=["ast:matrix"]),
        SolutionStrategyNode(node_id="s.loan_rec", name="Reducing Balance Recurrence & Amortization", steps=["Set V_0 principal and multiplier R = 1 + r/100k", "Iterate V_{n+1} = R V_n - D"], keywords=["loan", "reducing", "balance", "recurrence", "annuity", "interest"], ir_tags=["ast:recurrence"]),
        SolutionStrategyNode(node_id="s.complex_polar", name="Argand Polar Modulus & Root Extraction", steps=["Compute r = sqrt(a^2+b^2) and principal Arg(z)", "Apply De Moivre modulo 2pi"], keywords=["complex", "argand", "modulus", "argument", "cis"], ir_tags=["ast:complex"]),
    ]
    for s in strategies:
        g.strategies[s.node_id] = s

    misconceptions = [
        MisconceptionNode(node_id="m.log_abs", code="LOG_OMIT_ABS", title="Omitted |x| in integral of 1/x", description="Writing ln(x) instead of ln(|x|) on negative or two-sided real domain.", error_pattern=r"\int 1/x -> \ln(x)", remediation="Check domain sign before dropping absolute value."),
        MisconceptionNode(node_id="m.chain_drop", code="OMIT_CHAIN_FACTOR", title="Omitted inner derivative g'(x) in chain rule", description="Differentiating e^{kx} as e^{kx} or ln(kx+b) as 1/(kx+b).", error_pattern=r"d/dx e^{kx} -> e^{kx}", remediation="Multiply outer derivative by inner derivative k."),
        MisconceptionNode(node_id="m.cond_denom", code="OMIT_CONDITIONAL_DENOM", title="Ignoring conditional denominator Pr(B)", description="Reporting Pr(A intersect B) instead of Pr(A intersect B)/Pr(B).", error_pattern=r"Pr(A|B) -> Pr(A \cap B)", remediation="Condition restricts sample space to B; divide by Pr(B)."),
        MisconceptionNode(node_id="m.log_linear", code="LOG_DISTRIBUTIVITY_FALLACY", title="Assuming ln(x*y) = ln(x) + ln(y) everywhere on R", description="Ignoring domain restriction x > 0 and y > 0.", error_pattern=r"\ln(xy) = \ln(x)+\ln(y) for negative x,y", remediation="Verify component domains before expanding logs."),
        MisconceptionNode(node_id="m.euler_analytic", code="EULER_CONFUSED_WITH_EXACT", title="Confusing Euler step approximation with exact analytic ODE", description="Applying exact separation when numerical step size h is specified or vice versa.", error_pattern="dy/dx Euler vs exact confusion", remediation="Inspect step size h vs initial condition."),
    ]
    for m in misconceptions:
        g.misconceptions[m.node_id] = m

    skills = [
        AssessmentSkillNode(node_id="sk.mm_tech_free", topic="Calculus: differentiation", ao1_weight=0.5, ao2_weight=0.35, ao3_weight=0.15, typical_marks="2-5"),
        AssessmentSkillNode(node_id="sk.mm_extended", topic="Calculus: anti-differentiation and integration", ao1_weight=0.25, ao2_weight=0.55, ao3_weight=0.2, typical_marks="4-7"),
    ]
    for sk in skills:
        g.skills[sk.node_id] = sk

    edges = [
        KnowledgeEdge(source_id="mm.func_dom", target_id="mm.inv_comp", relation=EdgeRelation.PREREQUISITE_OF, rationale="Domain & 1-1 check precedes inverse rule"),
        KnowledgeEdge(source_id="mm.alg_exp_log", target_id="mm.diff_rules", relation=EdgeRelation.PREREQUISITE_OF, rationale="Algebraic simplification supports differentiation"),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="mm.stat_tangent", relation=EdgeRelation.PREREQUISITE_OF, rationale="Stationary points require f'(x)"),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="mm.int_recog", relation=EdgeRelation.PREREQUISITE_OF, rationale="Integration by recognition inverts product/chain differentiation"),
        KnowledgeEdge(source_id="mm.int_recog", target_id="mm.prob_cont", relation=EdgeRelation.PREREQUISITE_OF, rationale="PDF normalization & expectation require definite integration"),
        KnowledgeEdge(source_id="mm.func_dom", target_id="mm.prob_cont", relation=EdgeRelation.COMPOSES_WITH, rationale="Continuous PDF support requires domain boundary discipline"),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="mm.alg_exp_log", relation=EdgeRelation.COMPOSES_WITH, rationale="Tangent/discriminant parameter constraints combine calculus and algebra"),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="mm.int_recog", relation=EdgeRelation.COMPOSES_WITH, rationale="Multi-part integration by recognition depends strictly on differentiation part (a)"),
        KnowledgeEdge(source_id="sm.vectors", target_id="sm.ode", relation=EdgeRelation.COMPOSES_WITH, rationale="Kinematics trajectory integrates vector acceleration/velocity ODEs"),
        KnowledgeEdge(source_id="sm.complex", target_id="mm.alg_exp_log", relation=EdgeRelation.PREREQUISITE_OF, rationale="Complex polynomial factorization builds on real roots"),
        KnowledgeEdge(source_id="gm.markov", target_id="gm.loans", relation=EdgeRelation.COMPOSES_WITH, rationale="Iterative state/balance recurrences share fixed-point steady reasoning"),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="f.chain", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="mm.int_recog", target_id="f.int_inv", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="mm.prob_disc", target_id="f.bayes_cond", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="mm.prob_cont", target_id="f.cont_pdf", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="sm.complex", target_id="f.demoivre", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="gm.markov", target_id="f.markov_ss", relation=EdgeRelation.USES_FORMULA),
        KnowledgeEdge(source_id="mm.stat_tangent", target_id="s.cubic_stat", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="mm.int_recog", target_id="s.int_by_recog", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="mm.prob_disc", target_id="s.cond_binomial", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="mm.func_dom", target_id="s.piecewise_smooth", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="sm.ode", target_id="s.ode_sep", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="gm.markov", target_id="s.markov_iter", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="gm.loans", target_id="s.loan_rec", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="sm.complex", target_id="s.complex_polar", relation=EdgeRelation.SOLVED_BY_STRATEGY),
        KnowledgeEdge(source_id="mm.int_recog", target_id="m.log_abs", relation=EdgeRelation.HAS_MISCONCEPTION),
        KnowledgeEdge(source_id="mm.diff_rules", target_id="m.chain_drop", relation=EdgeRelation.HAS_MISCONCEPTION),
        KnowledgeEdge(source_id="mm.prob_disc", target_id="m.cond_denom", relation=EdgeRelation.HAS_MISCONCEPTION),
        KnowledgeEdge(source_id="mm.alg_exp_log", target_id="m.log_linear", relation=EdgeRelation.HAS_MISCONCEPTION),
        KnowledgeEdge(source_id="sm.ode", target_id="m.euler_analytic", relation=EdgeRelation.HAS_MISCONCEPTION),
        KnowledgeEdge(
            source_id="gm.networks",
            target_id="fm.measure",
            relation=EdgeRelation.MAPS_STUDY_DESIGN_VERSION,
            rationale="Pre-2023 Further Mathematics Geometry & Measurement module removed from 2023-2027 General Mathematics Study Design.",
            metadata={"subject": Subject.FURTHER_MATHEMATICS.value, "removed_after_year": 2022, "keywords": ["spherical geometry", "great circle", "geometry and measurement"]},
        ),
        KnowledgeEdge(
            source_id="sm.vectors",
            target_id="sm.ode",
            relation=EdgeRelation.MAPS_STUDY_DESIGN_VERSION,
            rationale="Mechanics/Statics & Lami equilibrium removed from 2023-2027 Specialist Mathematics Study Design.",
            metadata={"subject": Subject.SPECIALIST_MATHEMATICS.value, "removed_after_year": 2022, "keywords": ["statics", "pulley", "lami", "rigid body"]},
        ),
    ]
    for e in edges:
        g.add_edge(e)
    return g
