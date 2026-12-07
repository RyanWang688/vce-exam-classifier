"""Compile visible mathematical declarations and solve their dependency graph."""

import ast
import operator
import re
from dataclasses import dataclass

import sympy as s

from ..prometheus.model import Part, ReasoningGraph
from ..prometheus.solve import Inference


class Unresolved(ValueError):
    """The student copy does not identify a supported result."""


@dataclass(frozen=True)
class Declaration:
    name: str
    expression: ast.expr
    marks: int = 0


@dataclass(frozen=True)
class Problem:
    variables: dict
    declarations: tuple[Declaration, ...]
    figure: tuple = ()

    @property
    def graph(self):
        previous = {}
        parts = []
        for i, step in enumerate(self.declarations):
            symbols = {
                n.id for n in ast.walk(step.expression) if isinstance(n, ast.Name)
            }
            dependencies = tuple(sorted(previous[x] for x in symbols & previous.keys()))
            operation = step.expression
            label = (
                operation.func.id
                if isinstance(operation, ast.Call)
                and isinstance(operation.func, ast.Name)
                else "evaluate"
            )
            parts.append(Part(label, dependencies))
            previous[step.name] = i
        return ReasoningGraph(tuple(parts))


IDENT = r"[A-Za-z][A-Za-z0-9_]{0,19}"
DOMAIN = re.compile(rf"Domain ({IDENT}) = ([\[(])([^,]+), ([^,]+)([\])])")
DECL = re.compile(rf"(Given|Find) ({IDENT}) = (.+?)(?: \[(\d) marks?\])?")
BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
FUNCTIONS = {
    "sin": s.sin,
    "cos": s.cos,
    "exp": s.exp,
    "log": s.log,
    "sqrt": s.sqrt,
    "abs": s.Abs,
}
OPERATIONS = {
    "value",
    "rate",
    "integral",
    "root",
    "zeros",
    "peak",
    "maximiser",
    "segment",
    "choose",
    "period",
    "cell",
    "compose",
    "mass",
    "probability",
    *FUNCTIONS,
}
CONSTANTS = {"pi": s.pi}
TRACES = {"TraceA", "TraceB"}
RESERVED = OPERATIONS | CONSTANTS.keys() | TRACES


def expression(source):
    try:
        node = ast.parse(source.replace("^", "**"), mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise Unresolved("The displayed expression is malformed.") from exc
    if len(list(ast.walk(node))) > 110:
        raise Unresolved("The displayed expression exceeds the supported complexity.")
    return node


def compile_copy(student):
    """Only visible Given, Domain and Find lines supply mathematical input."""
    if len(student) > 20_000:
        raise Unresolved("The displayed copy exceeds the supported length.")
    variables = {}
    steps = []
    figure = ()
    names = set(RESERVED)
    for line in student.splitlines():
        line = line.strip()
        if line.startswith("Domain "):
            match = DOMAIN.fullmatch(line)
            if not match:
                raise Unresolved("A printed domain is malformed.")
            key, left, lo, hi, right = match.groups()
            if key in names:
                raise Unresolved("The copy repeats a mathematical symbol.")
            a, b = (Evaluator({}, {}, {}).run(expression(bound)) for bound in (lo, hi))
            if a.is_real is not True or b.is_real is not True or (a < b) != s.true:
                raise Unresolved("The printed domain must have ordered real endpoints.")
            variables[key] = s.Interval(
                a, b, left_open=left == "(", right_open=right == ")"
            )
            names.add(key)
        elif line.startswith(("Given ", "Find ")):
            match = DECL.fullmatch(line)
            if not match:
                raise Unresolved("A printed declaration is malformed.")
            mode, key, source, marks = match.groups()
            if key in names or (mode == "Find") != bool(marks) or marks == "0":
                raise Unresolved("A declaration has a repeated name or invalid marks.")
            node = expression(source)
            references = {q.id for q in ast.walk(node) if isinstance(q, ast.Name)}
            if references - names:
                raise Unresolved(
                    "A displayed expression depends on a missing prior statement."
                )
            steps.append(Declaration(key, node, int(marks or 0)))
            names.add(key)
        elif line.startswith("Figure: "):
            match = re.fullmatch(
                rf"Figure: graph ({IDENT}) [|] ([A-Za-z/ -]+) [|] ([A-Za-z/ -]+)", line
            )
            if figure or (not match and line != "Figure: table"):
                raise Unresolved("A visible figure declaration is invalid or repeated.")
            figure = ("graph", *match.groups()) if match else ("table",)
        elif line and not line.startswith(
            ("Context: ", "Units: ", "Interpretation: ", "# ")
        ):
            raise Unresolved(
                "Use printed mathematical declarations or labelled contextual prose."
            )
    if not any(step.marks for step in steps):
        raise Unresolved("The student copy has no displayed question.")
    return Problem(
        {s.Symbol(k, real=True): v for k, v in variables.items()}, tuple(steps), figure
    )


def real_number(n):
    return (
        isinstance(n, s.Expr)
        and not n.free_symbols
        and n.is_real is True
        and n.is_finite is True
    )


def require(ok, message):
    if not ok:
        raise Unresolved(message)


def finite_set(values):
    if not isinstance(values, s.FiniteSet):
        if values == s.S.EmptySet:
            return ()
        raise Unresolved("The solution set is outside the finite exact scope.")
    return tuple(sorted(values, key=float))


class Evaluator:
    def __init__(self, values, domains, observations):
        self.values = values
        self.domains = domains
        self.observations = observations

    def run(self, node):
        if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
            value = s.Rational(str(node.value))
            require(
                abs(value) < 10**9,
                "A displayed constant is outside the supported range.",
            )
            return value
        if isinstance(node, ast.Name):
            if node.id in self.values:
                return self.values[node.id]
            if node.id in CONSTANTS:
                return CONSTANTS[node.id]
            raise Unresolved("A required displayed value or observation is absent.")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = self.run(node.operand)
            require(isinstance(value, s.Expr), "Unary arithmetic requires a scalar.")
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
            a, b = self.run(node.left), self.run(node.right)
            require(
                isinstance(a, s.Expr) and isinstance(b, s.Expr),
                "Expected scalar expressions.",
            )
            if isinstance(node.op, ast.Pow):
                require(
                    b.is_Rational and abs(b) <= 12,
                    "The power is outside the supported range.",
                )
            if isinstance(node.op, ast.Div):
                require(b.is_zero is not True, "The denominator is zero.")
            value = BINARY[type(node.op)](a, b)
            if isinstance(value, s.Rational):
                require(
                    max(abs(int(value.p)).bit_length(), int(value.q).bit_length())
                    <= 512,
                    "An intermediate rational exceeds the supported size.",
                )
            return value
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and not node.keywords
        ):
            return self.apply(node.func.id, tuple(self.run(n) for n in node.args))
        raise Unresolved("Unsupported syntax in visible mathematics.")

    def apply(self, name, args):
        if name in FUNCTIONS:
            require(
                len(args) == 1 and isinstance(args[0], s.Expr),
                "Expected a scalar function input.",
            )
            return FUNCTIONS[name](args[0])
        if name == "cell":
            require(
                len(args) == 2 and all(isinstance(a, s.Integer) for a in args),
                "Expected visible integer table indices.",
            )
            key = (int(args[0]), int(args[1]))
            require(key in self.observations, "The requested visible cell is absent.")
            return self.observations[key]
        if name == "choose":
            require(
                len(args) == 2 and all(a.is_Integer and 0 <= a <= 1000 for a in args),
                "Invalid binomial counts.",
            )
            return s.binomial(*args)
        if name == "period":
            require(
                len(args) == 1 and real_number(args[0]) and args[0] != 0,
                "The frequency must be nonzero and known.",
            )
            return 2 * s.pi / s.Abs(args[0])
        if name == "segment":
            require(len(args) == 5, "A bounded segment needs two rules and a cut.")
            a, b, x, cut, indicator = args
            require(
                x in self.domains
                and real_number(cut)
                and self.domains[x].contains(cut) == s.true
                and indicator in (0, 1),
                "The segment must have a real interior cut and explicit inclusion.",
            )
            return s.Piecewise((a, x <= cut if indicator else x < cut), (b, True))
        if name == "compose":
            require(
                len(args) == 4,
                "Composition needs two rules and two declared variables.",
            )
            outer, x, inner, z = args
            require(
                x in self.domains
                and z in self.domains
                and isinstance(outer, s.Expr)
                and isinstance(inner, s.Expr)
                and inner.free_symbols <= {z},
                "Composition requires a single-variable inner rule.",
            )
            bounds = s.Interval(
                -self.apply("peak", (-inner, z)), self.apply("peak", (inner, z))
            )
            require(
                bounds.is_subset(self.domains[x]),
                "The inner rule leaves the outer domain.",
            )
            return outer.subs(x, inner)
        if name == "probability":
            require(
                len(args) == 2 and all(isinstance(n, s.Integer) for n in args),
                "An empirical probability requires integer counts.",
            )
            numerator, denominator = args
            require(
                0 <= numerator <= denominator and denominator > 0,
                "The counts do not form a probability.",
            )
            return numerator / denominator
        require(
            len(args) >= 2 and args[1] in self.domains,
            "The operation requires a declared variable.",
        )
        f, x, *extra = args
        require(isinstance(f, s.Expr), "The operation needs a scalar function.")
        domain = self.domains[x]
        if name in {"value", "rate"}:
            require(
                len(extra) == 1 and domain.contains(extra[0]) == s.true,
                "The requested point is outside the domain.",
            )
            if name == "rate":
                a = extra[0]
                require(
                    domain.interior.contains(a) == s.true,
                    "A two-sided rate needs an interior point.",
                )
                f = s.piecewise_fold(f)
                if isinstance(f, s.Piecewise):
                    pairs = f.as_expr_set_pairs()
                    slopes = []
                    for side, half in (
                        ("-", s.Interval.open(-s.oo, a)),
                        ("+", s.Interval.open(a, s.oo)),
                    ):
                        rules = [
                            rule
                            for rule, where in pairs
                            if (where & half).closure.contains(a) == s.true
                        ]
                        require(
                            len(rules) == 1,
                            "A segment does not establish a unique local rule.",
                        )
                        quotient = (rules[0] - f.subs(x, a)) / (x - a)
                        slopes.append(s.limit(quotient, x, a, dir=side))
                    require(
                        slopes[0] == slopes[1] and real_number(slopes[0]),
                        "The local rate does not exist.",
                    )
                    return slopes[0]
                f = s.diff(f, x)
            return f.subs(x, extra[0])
        if name == "integral":
            require(len(extra) == 2, "Integration requires two explicit endpoints.")
            lo, hi = extra
            require(
                (lo < hi) == s.true and s.Interval(lo, hi).is_subset(domain.closure),
                "The requested integral is outside the model bounds.",
            )
            return s.integrate(f, (x, lo, hi))
        require(not extra, "Unexpected operation arguments.")
        if name == "mass":
            require(
                -self.apply("peak", (-f, x)) >= 0,
                "The visible density has negative values.",
            )
            total = self.apply("integral", (f, x, domain.start, domain.end))
            require(
                real_number(total) and total > 0,
                "The visible density must have finite positive mass.",
            )
            return total
        if name in {"root", "zeros"}:
            roots = finite_set(s.solveset(f, x, domain=domain))
            if name == "root":
                require(
                    len(roots) == 1, "A unique admissible root was not established."
                )
                return roots[0]
            return roots
        if name in {"peak", "maximiser"}:
            if x not in f.free_symbols and name == "peak":
                return f
            require(
                not isinstance(f, s.Piecewise)
                and s.calculus.util.continuous_domain(f, x, domain) == domain,
                "Extrema require a continuous single rule in the declared domain.",
            )
            critical = finite_set(s.solveset(s.diff(f, x), x, domain=domain))
            candidates = (domain.start, *critical, domain.end)
            values = tuple(f.subs(x, k) for k in candidates)
            require(
                all(real_number(v) for v in values),
                "An endpoint or extremum is not finite.",
            )
            maximum = max(values)
            attained = tuple(
                dict.fromkeys(
                    k
                    for k, v in zip(candidates, values, strict=True)
                    if v == maximum and domain.contains(k) == s.true
                )
            )
            require(
                bool(attained), "The supremum is not attained on the printed domain."
            )
            if name == "peak":
                return maximum
            require(len(attained) == 1, "There is no unique maximiser.")
            return attained[0]
        raise Unresolved("The requested operation is outside the student protocol.")


def infer(problem, observations=None):
    observations = observations or {}
    values = {str(x): x for x in problem.variables}
    values.update({k: v for k, v in observations.items() if k in TRACES})
    evaluator = Evaluator(values, problem.variables, observations)
    results = []
    for step, part in zip(problem.declarations, problem.graph.parts, strict=True):
        try:
            value = evaluator.run(step.expression)
            if isinstance(value, s.Expr):
                value = s.simplify(value)
        except (ArithmeticError, TypeError, NotImplementedError, RecursionError) as exc:
            raise Unresolved(
                "Exact inference could not certify a mathematical result."
            ) from exc
        if step.marks and not (
            real_number(value)
            or isinstance(value, tuple)
            and all(real_number(v) for v in value)
        ):
            raise Unresolved(
                "The displayed target has no certified finite real answer."
            )
        if isinstance(value, s.Expr):
            require(
                not (value.free_symbols - problem.variables.keys()),
                "An unresolved variable remains.",
            )
        values[step.name] = value
        results.append(
            Inference(
                part.operation,
                part.uses,
                value,
                ast.unparse(step.expression),
                "Exact symbolic operations on the public declarations",
            )
        )
    return tuple(results)


def solve_copy(student, figure=None):
    problem = compile_copy(student)
    if figure is None:
        require(not problem.figure, "The student figure is required by this copy.")
        return problem, infer(problem)
    from .vector import observations

    return problem, infer(problem, observations(figure, problem))


def emit(problem, context):
    """Publish declarations; scoring references use the graph of named subresults."""
    lines = [f"Context: {context}"]
    for x, domain in problem.variables.items():
        a, b = ("(" if domain.left_open else "["), (")" if domain.right_open else "]")
        lines.append(f"Domain {x} = {a}{domain.start}, {domain.end}{b}")
    if problem.figure:
        kind, *data = problem.figure
        lines.append(
            "Figure: table" if kind == "table" else f"Figure: graph {' | '.join(data)}"
        )
    for d in problem.declarations:
        expr = ast.unparse(d.expression).replace("**", "^")
        lines.append(
            f"Find {d.name} = {expr} [{d.marks} marks]"
            if d.marks
            else f"Given {d.name} = {expr}"
        )
    return "\n".join(lines)
