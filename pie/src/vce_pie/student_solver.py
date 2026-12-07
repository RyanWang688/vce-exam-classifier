"""Independent parser-to-solution path for controlled student-facing text."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from re import search

from .question_language import QuestionEvidence, UnsupportedQuestion, parse_question


@dataclass(frozen=True)
class ReasoningStep:
    operation: str
    explanation: str
    result: str
    source_lines: tuple[int, ...]


@dataclass(frozen=True)
class StudentSolution:
    evidence: QuestionEvidence
    answers: tuple
    steps: tuple[ReasoningStep, ...]


def solve_visible(student_text: str) -> StudentSolution:
    """Accept the exact student copy only. Unsupported cases abstain."""
    import sympy as sp
    from mie.math_engine import parse_math_expression

    evidence = parse_question(student_text)
    observed = evidence.conditions
    task = observed.task
    steps = []

    def step(operation, explanation, result, *fields):
        lines = tuple(i for name, i, _ in evidence.lines if name in fields)
        steps.append(ReasoningStep(operation, explanation, str(result), lines))
        return result

    def finish(*answers):
        return StudentSolution(evidence, answers, tuple(steps))

    if task.startswith("binomial-"):
        n, p = int(observed.trials), Fraction(observed.probability)
        args = tuple(map(int, observed.arguments))
        if not 1 <= n <= 10 or not 0 < p < 1 or any(not 0 <= k <= n for k in args):
            raise UnsupportedQuestion("Trial model exceeds the exact finite support.")
        weights = [Fraction(0)] * (n + 1)
        for outcome in product((0, 1), repeat=n):
            count = sum(outcome)
            weights[count] += p**count * (1-p)**(n-count)
        step("distribution", "Accumulate the exact weights of ordered outcomes by success count.", weights,
             "probability model")
        first_moment = sum(k * weight for k, weight in enumerate(weights))
        if task == "binomial-point":
            answer = weights[args[0]]
        elif task == "binomial-tail":
            answer = sum(weights[args[0]:])
        elif task == "binomial-window":
            if args[0] > args[1]:
                raise UnsupportedQuestion("Event bounds are reversed.")
            answer = sum(weights[args[0]:args[1]+1])
        elif task == "binomial-mean":
            answer = first_moment
        elif task == "binomial-variance":
            answer = sum((k-first_moment)**2 * w for k, w in enumerate(weights))
        elif task == "binomial-conditional":
            answer = sum(weights[max(args):]) / sum(weights[args[1]:])
        else:
            answer = sum(weights[:-1])
        return finish(step("event", "Select the requested event weights or compute the requested moment.", answer,
                           "task", "probability model"))

    x = sp.Symbol("x", real=True)

    def polynomial(raw, field):
        if search(r"\d{7}|\^(?![0-6](?!\d))", raw):
            raise UnsupportedQuestion("Polynomial literal is outside the supported bounds.")
        parsed = parse_math_expression(raw)
        if not parsed.parse_ok or not isinstance(parsed.sympy_obj, sp.Expr):
            raise UnsupportedQuestion(f"Invalid {field}.")
        value = parsed.sympy_obj
        if value.free_symbols - {x} or not value.is_polynomial(x):
            raise UnsupportedQuestion(f"Expected a polynomial for {field}.")
        polynomial = sp.Poly(value, x)
        if polynomial.degree() > 6 or any(not coefficient.is_Rational for coefficient in polynomial.all_coeffs()):
            raise UnsupportedQuestion(f"{field} exceeds supported polynomial degree or coefficient type.")
        return value

    f = polynomial(observed.function, "function")
    if observed.domain == "all real numbers":
        domain = sp.S.Reals
    else:
        lower, upper = map(sp.Rational, observed.domain[1:-1].split(", "))
        if lower >= upper:
            raise UnsupportedQuestion("Domain endpoints must increase.")
        domain = sp.Interval(lower, upper)
    if task in {"range", "maximum", "integral", "area", "average"} and domain == sp.S.Reals:
        raise UnsupportedQuestion("This operation requires a closed finite interval.")

    args = observed.arguments
    if task in {"evaluate", "compose", "rate", "tangent", "unit-rate", "tangent-parts"}:
        point = sp.Rational(args[0])
        if not domain.contains(point) and task != "compose":
            raise UnsupportedQuestion("Requested input is outside the displayed domain.")
    if task == "factor":
        roots = sp.solveset(f, x, domain=domain)
        if sp.degree(f, x) != 2 or not isinstance(roots, sp.FiniteSet) or len(roots) != 2:
            raise UnsupportedQuestion("Two distinct real linear factors are required.")
        step("roots", "Find both polynomial zeros.", roots, "function", "domain")
        return finish(step("factor", "Use the factor theorem and preserve the leading coefficient.",
                           sp.factor(f), "function", "task"))
    if task == "parameter":
        if sp.degree(f, x) != 2 or domain != sp.S.Reals:
            raise UnsupportedQuestion("The parameter rule requires a full-domain quadratic.")
        axis, = sp.solveset(sp.diff(f, x), x, domain=domain)
        step("vertex", "Find the unique vertex input.", axis, "function")
        return finish(step("discriminant-boundary", "A horizontal line touches the parabola only at the vertex value.",
                           f.subs(x, axis), "function", "task"))
    if task == "translate":
        horizontal, vertical, point = map(sp.Rational, args)
        if not domain.contains(point):
            raise UnsupportedQuestion("The source point does not belong to the graph.")
        height = step("source-point", "Read the original height from the rule.", f.subs(x, point), "function", "task")
        step("transform", "Add the translation vector to the original coordinates.",
             (point+horizontal, height+vertical), "task")
        return finish(point+horizontal, height+vertical)
    if task in {"line-system", "product-derivative"}:
        g = polynomial(observed.other_function, "second function")
        if task == "line-system":
            if sp.degree(f, x) != 1 or sp.degree(g, x) != 1:
                raise UnsupportedQuestion("Both rules must be lines.")
            roots = sp.solveset(f-g, x, domain=domain)
            if not isinstance(roots, sp.FiniteSet) or len(roots) != 1:
                raise UnsupportedQuestion("The lines must have a unique displayed intersection.")
            solution, = roots
            step("eliminate", "Equate the two expressions and solve for the common input.", solution, "function",
                 "composition rule", "domain")
            return finish(solution, step("substitute", "Substitute the common input to find its height.",
                                         f.subs(x, solution), "function"))
        expansion = step("expand", "Expand the product before differentiating term by term.", sp.expand(f*g),
                         "function", "composition rule")
        return finish(step("differentiate", "Differentiate the expanded polynomial.", sp.diff(expansion, x), "task"))
    if task == "central-difference":
        point, spacing = map(sp.Rational, args)
        if spacing <= 0 or not (domain.contains(point-spacing) and domain.contains(point+spacing)):
            raise UnsupportedQuestion("Symmetric samples must lie within the domain.")
        left, right = f.subs(x, point-spacing), f.subs(x, point+spacing)
        step("symmetric-samples", "Evaluate both sampled heights.", (left, right), "function", "task", "domain")
        return finish(step("secant", "Divide the height difference by twice the spacing.",
                           (right-left)/(2*spacing), "task"))
    if task == "evaluate":
        return finish(step("substitute", "Substitute the visible input into f.", f.subs(x, point), "function", "task"))
    if task in {"roots", "intersection", "inverse"}:
        level = sp.S.Zero if task == "roots" else sp.Rational(args[0])
        equation = step("rearrange", "Set the difference between the rule and target value to zero.",
                        sp.expand(f - level), "function", "task")
        roots = sp.solveset(equation, x, domain=domain)
        if not isinstance(roots, sp.FiniteSet) and roots != sp.S.EmptySet:
            raise UnsupportedQuestion("Unable to certify a finite solution set.")
        if task == "inverse" and len(roots) != 1:
            raise UnsupportedQuestion("The inverse input is not unique.")
        roots = step("restrict", "Solve for every zero in the displayed domain.", roots, "domain", "task")
        return finish(next(iter(roots)) if task == "inverse" else roots)
    if task == "positive":
        solution = sp.solve_univariate_inequality(f > 0, x, relational=False).intersect(domain)
        return finish(step("sign-intervals", "Use the zeros to solve the strict sign condition.", solution,
                           "function", "domain", "task"))
    if task == "compose":
        g = polynomial(observed.other_function, "second function")
        intermediate = step("inner", "Evaluate g at the stated input.", g.subs(x, point), "composition rule", "task")
        if not domain.contains(intermediate):
            raise UnsupportedQuestion("The intermediate value is outside the domain of f.")
        return finish(step("outer", "Use the result as the input to f.", f.subs(x, intermediate), "function"))
    if task in {"integral", "area", "average", "initial"}:
        antiderivative = step("antiderivative", "Integrate each polynomial term.", sp.integrate(f, x), "function")
        if task == "initial":
            if not domain.contains(0):
                raise UnsupportedQuestion("The initial condition is outside the domain.")
            constant = step("initial-condition", "Find the additive constant using F(0).",
                            sp.Rational(args[0]) - antiderivative.subs(x, 0), "task")
            return finish(step("recover", "Add the calculated constant.", antiderivative + constant, "task"))
        boundaries = [domain.start, domain.end]
        if task == "area":
            zeros = sp.solveset(f, x, domain=sp.Interval.open(*boundaries))
            if not isinstance(zeros, sp.FiniteSet) and zeros != sp.S.EmptySet:
                raise UnsupportedQuestion("Unable to certify all sign changes.")
            boundaries[1:1] = sorted(zeros)
            step("partition", "Split the interval at all interior zeros.", boundaries, "function", "domain")
        amounts = [antiderivative.subs(x, b) - antiderivative.subs(x, a)
                   for a, b in zip(boundaries, boundaries[1:])]
        total = sum(map(abs, amounts)) if task == "area" else sum(amounts)
        if task == "average":
            total = step("normalise", "Divide the signed integral by the interval length.",
                         total / (domain.end-domain.start), "domain", "task")
        return finish(step("accumulate", "Evaluate the required accumulation.", total, "domain", "task"))

    gradient = step("differentiate", "Differentiate the displayed polynomial.", sp.diff(f, x), "function")
    if task == "derivative":
        return finish(gradient)
    if task in {"rate", "unit-rate", "tangent", "tangent-parts"}:
        slope = step("gradient", "Evaluate the derivative at the stated input.", gradient.subs(x, point), "task")
        if task == "unit-rate":
            input_unit, output_unit = observed.units
            if args[1:] != (output_unit, input_unit):
                raise UnsupportedQuestion("Requested rate units disagree with the model.")
            step("units", "Express the derivative in output units per input unit.",
                 f"{output_unit}/{input_unit}", "measurement units", "task")
        if task in {"rate", "unit-rate"}:
            return finish(slope)
        intercept = step("tangent-intercept", "Use the visible point and its gradient in y = mx + c.",
                         f.subs(x, point) - slope * point, "function", "task")
        return finish(slope, intercept)

    if task == "axis":
        if sp.degree(f, x) != 2 or domain != sp.S.Reals:
            raise UnsupportedQuestion("A quadratic with full real domain is required.")
        axis, = sp.solveset(gradient, x, domain=domain)
        return finish(step("symmetry", "The quadratic is symmetric about its stationary input.", axis, "function"))
    interior = domain if domain == sp.S.Reals else sp.Interval.open(domain.start, domain.end)
    stationary = sp.solveset(gradient, x, domain=interior)
    if not isinstance(stationary, sp.FiniteSet) and stationary != sp.S.EmptySet:
        raise UnsupportedQuestion("Unable to certify all stationary inputs.")
    step("stationary", "Locate every interior zero of the gradient.", stationary, "domain", "function")
    if task == "stationary":
        return finish(stationary)
    if task not in {"range", "maximum"}:
        raise UnsupportedQuestion("Unsupported mathematical operation.")
    values = [f.subs(x, a) for a in (domain.start, *stationary, domain.end)]
    step("endpoints", "Compare the outputs at both endpoints and all interior stationary inputs.",
         values, "function", "domain")
    if task == "range":
        return finish(sp.Interval(min(values), max(values)))
    return finish(max(values))
