"""Backchain a requested set of operations and construct a feasible object."""

from dataclasses import dataclass
from hashlib import sha256
from random import Random

from .model import (
    DEPENDENCIES, PROBABILITY, Density, Model, OutsideScope, Part, Problem, ReasoningGraph,
    Request, Rule, Trial, requirements,
)

PROMPTS = {
    "trigonometry": "Determine the amplitude and period of f.",
    "piecewise": "Determine the value at the join and establish continuity there.",
    "exponential": "Give the horizontal asymptote of the unrestricted exponential rule.",
    "logarithm": "Rewrite f(x) as a single natural logarithm plus a constant.",
    "density": "Find the normalising constant c for the displayed density.",
    "compose": "Expand the formula for h(x).",
    "domain": "Determine the admissible inputs of {name}.",
    "roots": "Find all zeros of {name} on its admissible domain.",
    "sign": "Give the intervals on which {name} is positive or negative.",
    "derivative": "Differentiate {name} with respect to x.",
    "tangent": "Find the tangent to y = {name}(x) at the stated input.",
    "stationary": "Locate the stationary inputs in the interior of the domain.",
    "extrema": "Compare the stationary values with the boundary values and find the absolute minimum and maximum.",
    "range": "Give the exact range of {name}.",
    "parameter": "Classify the real values of k by the number of solutions to {name}(x) = k on the admissible domain.",
    "integral": "Find the signed integral of {name} over its admissible domain.",
    "partition": "Find the signed integral on each interval between consecutive zeros and endpoints.",
    "area": "Find the geometric area between {name} and the horizontal axis over its admissible domain.",
    "balance": "Find the constant c such that {name}(x) + c has signed integral zero over the admissible domain.",
    "weights": "Construct the exact probability mass table for X.",
    "conditional-variance": "Find the variance of X given the stated condition.",
    "threshold": "Find the smallest count k from 0 to N + 1 for which P(X >= k) is at most 1/5, where N is the number of trials.",
    "probability": "Find the probability of the target event.",
    "conditional": "Find the probability of the target event given the stated condition.",
    "variance": "Find the variance of X.",
}


@dataclass(frozen=True)
class Constructed:
    request: Request
    problem: Problem
    text: str
    digest: str


def plan(request: Request):
    if not request.goals or set(request.goals) - DEPENDENCIES.keys():
        raise OutsideScope("The request includes an unimplemented mathematical operation.")
    if not 1 <= request.min_steps <= 9 or not 0 <= request.alternatives <= 2:
        raise OutsideScope("Unsupported depth or method requirement.")
    trial = set(request.goals) <= PROBABILITY
    continuous = "density" in request.goals
    domains = {
        "trigonometry": {"trigonometry", "domain", "roots", "derivative", "stationary", "range", "extrema", "parameter"},
        "piecewise": {"piecewise", "domain", "derivative", "stationary", "extrema", "range", "integral"},
        "exponential": {"exponential", "domain", "derivative", "stationary", "extrema", "range", "integral"},
    }
    for form, supported in domains.items():
        if form in request.goals and set(request.goals)-supported:
            raise OutsideScope(f"No certified {form} construction for that combination.")
    logarithmic = "logarithm" in request.goals
    if continuous and set(request.goals) - {"density", "probability", "conditional", "variance"}:
        raise OutsideScope("Unsupported operation for the continuous density model.")
    if logarithmic and set(request.goals) - {"logarithm", "domain", "derivative"}:
        raise OutsideScope("Unsupported operation for the logarithmic model.")
    if not trial and set(request.goals) & PROBABILITY:
        raise OutsideScope("No supported relationship links these two mathematical models.")
    if request.alternatives and "parameter" not in request.goals:
        raise OutsideScope("Two checked strategies currently require the parameter classification task.")
    # Prefer composition when a request wants to relate admissibility and parameter cases.
    composed = "compose" in request.goals or {"domain", "parameter"} <= set(request.goals)
    composed |= not trial and "domain" in request.goals and request.min_steps >= 5
    if set(domains) & set(request.goals):
        composed = False
    order = {}

    def visit(operation):
        if operation not in order:
            for parent in requirements(operation, composed, logarithmic, continuous):
                visit(parent)
            order[operation] = len(order)

    for goal in request.goals:
        visit(goal)
    graph = ReasoningGraph(tuple(Part(op, tuple(sorted(order[d] for d in requirements(op, composed, logarithmic, continuous))))
                                 for op in order))
    if graph.depth < request.min_steps:
        raise OutsideScope("The requested goals do not establish that depth of mathematical dependency.")
    return graph, composed, trial


def choose_model(request, graph, composed, trial):
    import sympy as s

    rng = Random(request.seed)
    x = s.Symbol("x", real=True)
    if "trigonometry" in graph.operations:
        a=rng.randint(2,5)
        b=rng.randint(-a,a)
        return Model(outer=Rule(a*s.cos(x)+b,(-s.pi,s.pi)),form="trigonometry")
    if "piecewise" in graph.operations:
        a,b=rng.randint(1,4),rng.randint(1,4)
        join,peak=rng.randint(-3,3),rng.randint(2,7)
        lo,hi=join-rng.randint(1,3),join+rng.randint(2,4)
        return Model(outer=Rule(a*x+(peak-a*join),tuple(map(s.Integer,(lo,join)))),
                     right_branch=Rule(-b*x+(peak+b*join),tuple(map(s.Integer,(join,hi)))),form="piecewise")
    if "exponential" in graph.operations:
        a,b=rng.randint(1,4),rng.randint(-3,3)
        return Model(outer=Rule(a*s.exp(x)+b,(s.S.Zero,s.Integer(rng.randint(1,3)))),form="exponential")
    if "density" in graph.operations:
        b = s.Integer(rng.randint(3, 8))
        return Model(density=Density(b, b-1, s.S.One))
    if "logarithm" in graph.operations:
        x = s.Symbol("x", real=True)
        a,c = rng.randint(2, 4), rng.randint(-4, 4)
        return Model(outer=Rule(a*s.log(x)+c, (s.S.One, s.Integer(rng.randint(3, 8)))), logarithmic=True)
    if trial:
        n = rng.randint(4, 7)
        given = rng.randint(1, n-2)
        return Model(trial=Trial(n, s.Rational(rng.randint(1, 4), 5), rng.randint(given+1, n), given))
    x = s.Symbol("x", real=True)
    vertex = rng.randint(-5, 5)
    radius = rng.randint(1, 3)
    width = rng.randint(radius+1, radius+3)
    # Roots and the vertex lie in the interval, with distinct boundary heights.
    lower, upper = vertex-radius-1, vertex+width+1
    spread = upper - vertex
    if spread == vertex-lower:
        upper += 1
    scale = rng.randint(1, 3)
    if composed:
        gain = rng.choice((-2, -1, 1, 2))
        offset = rng.randint(-4, 4)
        outer_vertex = gain*vertex + offset
        outer_domain = tuple(map(s.Integer, sorted((gain*lower+offset, gain*upper+offset))))
        outer = Rule(s.Integer(scale)*(x-outer_vertex)**2-scale*(gain*radius)**2, outer_domain)
        inner = Rule(gain*x+offset, (s.Integer(lower-2), s.Integer(upper+2)))
    else:
        outer = Rule(s.Integer(scale)*(x-vertex)**2-scale*radius**2, tuple(map(s.Integer, (lower, upper))))
        inner = None
    tangent = s.Integer(vertex+1) if "tangent" in graph.operations else None
    return Model(outer, inner, tangent_at=tangent)


def _render(problem):
    from sympy import sstr

    model, graph = problem.model, problem.graph
    name = "h" if model.inner else "f"
    lines = []
    if model.density:
        d = model.density
        lines.extend((
            f"X has density c*x on [0, {d.upper}], and zero elsewhere.",
            f"The target event is X >= {d.event}. The condition is X >= {d.given}.",
        ))
    elif model.trial:
        t = model.trial
        lines.extend((
            f"X counts successes in {t.count} independent trials with success probability {t.chance}.",
            f"The target event is X >= {t.event}. The condition is X >= {t.given}.",
        ))
    elif model.form == "piecewise":
        left,right=model.outer,model.right_branch
        lines.append(f"Let f(x) be {left.expression} on [{left.bounds[0]}, {left.bounds[1]}] and "
                     f"{right.expression} on [{right.bounds[0]}, {right.bounds[1]}].")
    else:
        for symbol, rule in (("f", model.outer), ("g", model.inner)):
            if rule:
                expression = sstr(rule.expression).replace("**", "^").replace("log(", "ln(")
                lines.append(f"Let {symbol}(x) = {expression} for x in [{rule.bounds[0]}, {rule.bounds[1]}].")
        if model.inner:
            lines.append("Define h = f composed with g.")
        if model.tangent_at is not None:
            lines.append(f"The tangent input is x = {model.tangent_at}.")
    for i, part in enumerate(graph.parts):
        using = " Use " + ", ".join(f"({chr(97+j)})" for j in part.uses) + "." if part.uses else ""
        lines.append(f"({chr(97+i)}) {PROMPTS[part.operation].format(name=name)}{using}")
    return "\n".join(lines)


def construct(request):
    graph, composed, trial = plan(request)
    problem = Problem(choose_model(request, graph, composed, trial), graph)
    text = _render(problem)
    return Constructed(request, problem, text, sha256(text.encode("utf-8")).hexdigest())
