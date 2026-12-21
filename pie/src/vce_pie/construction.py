"""Curriculum-selected mathematical constructions and frozen student copies."""

from dataclasses import dataclass
from fractions import Fraction
from math import comb
import re

from .curriculum import research_graph
from .question_language import TASKS, VisibleConditions, question_digest


@dataclass(frozen=True)
class QuestionSpecification:
    objective: str
    seed: int
    supporting_skills: tuple[str, ...] = ()
    family: str | None = None
    cognitive_targets: tuple[str, ...] = ()


@dataclass(frozen=True)
class QuestionFamily:
    task: str
    objective: str
    construct: str
    skills: tuple[str, ...] = ()

    @property
    def id(self):
        return f"{self.construct}/{self.task}"


@dataclass(frozen=True)
class ConstructionIR:
    family: QuestionFamily
    specification: QuestionSpecification
    public_conditions: VisibleConditions
    expected: tuple
    student_text: str
    digest: str


FAMILIES = (
    QuestionFamily("factor", "factor-polynomial", "expanded-quadratic", ("algebra-expand",)),
    QuestionFamily("parameter", "parameter-case", "shifted-square", ("quadratic-vertex",)),
    QuestionFamily("translate", "graph-translate", "shifted-square", ("function-value",)),
    QuestionFamily("line-system", "linear-system", "two-lines", ("algebra-expand",)),
    QuestionFamily("product-derivative", "product-rule", "different-polynomial-factors", ("power-rule",)),
    QuestionFamily("central-difference", "central-difference", "cubic-sampling", ("secant-rate",)),
    QuestionFamily("evaluate", "function-value", "shifted-square"),
    QuestionFamily("roots", "polynomial-roots", "factor-product"),
    QuestionFamily("intersection", "equation-on-domain", "shifted-square", ("quadratic-vertex",)),
    QuestionFamily("positive", "polynomial-roots", "factor-product", ("graph-read",)),
    QuestionFamily("compose", "composition", "affine-into-square", ("function-value",)),
    QuestionFamily("inverse", "inverse-function", "restricted-square", ("function-domain",)),
    QuestionFamily("range", "function-range", "shifted-square", ("quadratic-vertex",)),
    QuestionFamily("axis", "quadratic-vertex", "shifted-square"),
    QuestionFamily("derivative", "chain-rule", "shifted-cube", ("power-rule",)),
    QuestionFamily("rate", "tangent-rate", "shifted-square", ("power-rule",)),
    QuestionFamily("tangent", "tangent-line", "shifted-square", ("tangent-rate",)),
    QuestionFamily("stationary", "stationary-points", "two-stationary-cubic", ("solve-quadratic",)),
    QuestionFamily("maximum", "closed-extremum", "concave-square", ("quadratic-vertex",)),
    QuestionFamily("integral", "definite-integral", "affine-sign-crossing", ("anti-power",)),
    QuestionFamily("area", "area-between", "affine-sign-crossing", ("definite-integral",)),
    QuestionFamily("average", "definite-integral", "affine-sign-crossing", ("secant-rate",)),
    QuestionFamily("initial", "initial-value", "affine", ("anti-power",)),
    QuestionFamily("unit-rate", "tangent-rate", "volume-polynomial", ("power-rule",)),
    QuestionFamily("tangent-parts", "tangent-line", "shifted-square", ("tangent-rate",)),
    QuestionFamily("binomial-point", "binomial-event", "repeated-trials"),
    QuestionFamily("binomial-tail", "binomial-event", "repeated-trials"),
    QuestionFamily("binomial-window", "binomial-event", "repeated-trials"),
    QuestionFamily("binomial-mean", "discrete-mean", "repeated-trials"),
    QuestionFamily("binomial-variance", "discrete-mean", "repeated-trials", ("random-variable",)),
    QuestionFamily("binomial-conditional", "conditional-event", "repeated-trials", ("binomial-event",)),
    QuestionFamily("binomial-not-all", "event-union", "repeated-trials", ("binomial-event",)),
)


COGNITIVE_TARGETS = {
    "combine-rules": {"compose", "line-system", "product-derivative"},
    "restrict-domain": {"intersection", "inverse", "stationary"},
    "compare-endpoints": {"range", "maximum"},
    "split-signed-interval": {"area"},
    "connect-prior-result": {"tangent-parts"},
    "interpret-rate-units": {"unit-rate"},
    "condition-on-event": {"binomial-conditional"},
}


def _render(conditions):
    c = conditions
    if c.trials:
        rows = [f"X counts successes in {c.trials} independent trials. Each has success probability {c.probability}."]
    else:
        rows = [f"Let f(x) = {c.function}.", f"Domain of x: {c.domain}."]
        if c.other_function:
            rows.append(f"Let g(x) = {c.other_function}.")
        if c.units:
            rows.append(f"Input unit: {c.units[0]}. Output unit: {c.units[1]}.")
    cursor = iter(c.arguments)
    for sentence in TASKS[c.task]:
        rows.append(re.sub(r"\{\w+\}", lambda _: next(cursor), sentence))
    return "\n".join(rows)


def _probability(task, seed):
    n = 5 + seed % 4
    p = Fraction(2 + seed % 3, 5)
    a = 1 + seed % 3
    b = a + 2
    weights = tuple(comb(n, k) * p**k * (1-p)**(n-k) for k in range(n+1))
    arguments, expected = {
        "binomial-point": ((a,), weights[a]),
        "binomial-tail": ((b,), 1-sum(weights[:b])),
        "binomial-window": ((a, b), sum(weights[a:b+1])),
        "binomial-mean": ((), n*p),
        "binomial-variance": ((), n*p*(1-p)),
        "binomial-conditional": ((b, a), sum(weights[b:]) / sum(weights[a:])),
        "binomial-not-all": ((), 1-p**n),
    }[task]
    return VisibleConditions(task, tuple(map(str, arguments)), trials=str(n), probability=str(p)), (expected,)


def _polynomial(family, seed):
    import sympy as sp

    x = sp.Symbol("x", real=True)
    a, c = seed % 7 - 3, 2 + seed % 5
    b = a + 2 + seed % 3
    d = 1 + seed % 3
    task = family.task
    domain = "all real numbers"
    args = ()
    additional = {}
    f = f"(x{-a:+d})^2+{c}"
    if task == "factor":
        f = f"x^2{-a-b:+d}*x{a*b:+d}"
        expected = ((x-a)*(x-b),)
    elif task == "parameter":
        expected = (c,)
    elif task == "translate":
        args, expected = (b, -d, a+d), (a+d+b, d*d+c-d)
    elif task == "line-system":
        f = f"{d+1}*x{c-(d+1)*a:+d}"
        additional["other_function"] = f"{-d}*x{c+d*a:+d}"
        expected = (a, c)
    elif task == "product-derivative":
        additional["other_function"] = f"{d}*x{b:+d}"
        expected = (2*(x-a)*(d*x+b) + d*((x-a)**2+c),)
    elif task == "central-difference":
        f, domain = f"x^3{b:+d}*x+{c}", f"[{a-d-1}, {a+d+1}]"
        args, expected = (a, d), (3*a*a+d*d+b,)
    elif family.construct == "factor-product":
        f = f"(x{-a:+d})*(x{-b:+d})"
        expected = (sp.FiniteSet(a, b),) if task == "roots" else (
            sp.Union(sp.Interval.open(-sp.oo, a), sp.Interval.open(b, sp.oo)),
        )
    elif task == "evaluate":
        args, expected = (a+d,), (d*d+c,)
    elif task == "intersection":
        args, domain, expected = (c+d*d,), f"[{a-1}, {a+d+1}]", (
            sp.FiniteSet(a-d, a+d) if d == 1 else sp.FiniteSet(a+d),
        )
    elif task == "compose":
        additional["other_function"] = f"2*x{a:+d}"
        args, expected = (d,), (4*d*d+c,)
    elif task == "inverse":
        args, domain, expected = (c+d*d,), f"[{a}, {a+d+2}]", (a+d,)
    elif task == "range":
        domain, expected = f"[{a-2}, {a+d+2}]", (sp.Interval(c, c+(d+2)**2),)
    elif task == "axis":
        expected = (a,)
    elif task == "derivative":
        f, expected = f"(2*x{-a:+d})^3+{c}", (6*(2*x-a)**2,)
    elif task in {"rate", "tangent", "tangent-parts"}:
        point = a+d
        args = (point,)
        expected = (2*d,) if task == "rate" else (2*d, d*d+c-2*d*point)
    elif task == "stationary":
        f, domain = f"x^3-{3*d*d}*x+{c}", f"[{-d-1}, {d+1}]"
        expected = (sp.FiniteSet(-d, d),)
    elif task == "maximum":
        f = f"-(x{-a:+d})^2+{c}"
        lower = a + 1 if seed % 2 else a - 1
        domain, expected = f"[{lower}, {a+d+1}]", (c-1 if lower > a else c,)
    elif task in {"integral", "area", "average"}:
        f, domain = f"{d}*(x{-a:+d})", f"[{a-2}, {a+3+d}]"
        negative, positive = 2*d, Fraction(d*(d+3)**2, 2)
        if task == "area":
            expected = (negative+positive,)
        elif task == "average":
            expected = ((positive-negative)/(d+5),)
        else:
            expected = (positive-negative,)
    elif task == "unit-rate":
        f, domain = f"{d}*x^2+{c}", "[0, 8]"
        args, expected = (2+a % 4, "L", "h"), (2*d*(2+a % 4),)
        additional["units"] = ("h", "L")
    elif task == "initial":
        f, args = f"{2*d}*x+{a}", (c,)
        expected = (d*x*x+a*x+c,)
    else:
        raise ValueError(f"Unsupported construction task {task}")
    return VisibleConditions(
        task, tuple(map(str, args)), function=f, domain=domain, **additional,
    ), expected


def construct(specification: QuestionSpecification, graph=None) -> ConstructionIR:
    graph = graph or research_graph()
    graph.requirements(specification.objective)
    for skill in specification.supporting_skills:
        graph.requirements(skill)
    if set(specification.cognitive_targets) - COGNITIVE_TARGETS.keys():
        raise ValueError("Unknown cognitive target.")
    supported = [
        family for family in FAMILIES
        if family.objective == specification.objective
        and set(specification.supporting_skills) <= set(family.skills)
        and (specification.family is None or specification.family == family.id)
        and all(family.task in COGNITIVE_TARGETS[target] for target in specification.cognitive_targets)
    ]
    if not supported:
        raise ValueError("No construction satisfies the requested learning objective and skills.")
    family = supported[specification.seed % len(supported)]
    if family.construct == "repeated-trials":
        public, answers = _probability(family.task, specification.seed)
    else:
        public, answers = _polynomial(family, specification.seed)
    text = _render(public)
    return ConstructionIR(family, specification, public, answers, text, question_digest(text))


def research_cohort():
    graph = research_graph()
    for family_index, family in enumerate(FAMILIES):
        for replica in range(4):
            yield construct(
                QuestionSpecification(family.objective, 4*family_index+replica, family.skills, family.id),
                graph,
            )
