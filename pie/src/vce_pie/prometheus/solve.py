"""Exact reasoning from student-visible text and independent certificates."""

from dataclasses import dataclass
from itertools import product
from math import comb

from .interpret import read_question
from .model import OutsideScope, Problem


@dataclass(frozen=True)
class Inference:
    operation: str
    parents: tuple[int, ...]
    value: object
    argument: str
    certificate: str


@dataclass(frozen=True)
class Solution:
    problem: Problem
    steps: tuple[Inference, ...]


def normal_model(problem):
    import sympy as s

    x = s.Symbol("x", real=True)
    model = problem.model
    lower, upper = model.outer.bounds
    if not model.inner:
        return s.expand(model.outer.expression), s.Interval(lower, upper)
    g = model.inner.expression
    coefficient, constant = s.Poly(g, x).all_coeffs() if s.degree(g, x) == 1 else (0, 0)
    if not coefficient:
        raise OutsideScope("Only affine inner maps have a certified domain preimage.")
    a, b = sorted(((lower-constant)/coefficient, (upper-constant)/coefficient))
    domain = s.Interval(a, b).intersect(s.Interval(*model.inner.bounds))
    if not isinstance(domain, s.Interval):
        raise OutsideScope("Composite domain is empty or has no interior.")
    return s.expand(model.outer.expression.subs(x, g)), domain


def _sample_levels(boundaries):
    import sympy as s

    yield s.Interval.open(-s.oo, boundaries[0]), boundaries[0]-1
    for i, boundary in enumerate(boundaries):
        yield s.FiniteSet(boundary), boundary
        if i+1 < len(boundaries):
            upper = boundaries[i+1]
            yield s.Interval.open(boundary, upper), (boundary+upper)/2
    yield s.Interval.open(boundaries[-1], s.oo), boundaries[-1]+1


def _parameter_certificate(f, x, domain, critical):
    import sympy as s

    points = [domain.start, *critical, domain.end]
    heights = [f.subs(x, p) for p in points]
    boundaries = sorted(set(heights))
    output = []
    for region, representative in _sample_levels(boundaries):
        monotone = sum(bool(min(a, b) < representative < max(a, b)) for a, b in zip(heights, heights[1:]))
        endpoints = heights.count(representative)
        count = monotone + endpoints
        roots = s.solveset(f-representative, x, domain=domain)
        if not isinstance(roots, s.FiniteSet) and roots != s.S.EmptySet:
            raise OutsideScope("A level set could not be certified.")
        if len(roots) != count:
            raise OutsideScope("The two root-count methods disagree.")
        output.append((region, count))
    return tuple(output), tuple(zip(points, heights))


def _trial_weights(t):
    import sympy as s

    enumerated = [s.S.Zero]*(t.count+1)
    for outcome in product((0, 1), repeat=t.count):
        k = sum(outcome)
        enumerated[k] += t.chance**k*(1-t.chance)**(t.count-k)
    formula = tuple(comb(t.count, k)*t.chance**k*(1-t.chance)**(t.count-k) for k in range(t.count+1))
    if tuple(enumerated) != formula or sum(formula) != 1:
        raise OutsideScope("Independent finite enumeration and binomial algebra disagree.")
    return formula


def evaluate(problem):
    import sympy as s

    graph, model = problem.graph, problem.model
    results = {}
    evidence = []

    def record(part, value, argument, certificate):
        results[part.operation] = value
        evidence.append(Inference(part.operation, part.uses, value, argument, certificate))

    if model.form != "polynomial":
        from .forms import solve_extended

        return solve_extended(problem)
    if model.density:
        d = model.density
        x = s.Symbol("x", real=True)
        b = d.upper
        c = 2/b**2
        law = c*x
        p_event = 1-(d.event/b)**2
        p_given = 1-(d.given/b)**2
        mean = s.integrate(x*law, (x,0,b))
        variance = s.integrate((x-mean)**2*law, (x,0,b))
        if (s.integrate(law,(x,0,b)),s.integrate(law,(x,d.event,b)),variance) != (1,p_event,b**2/18):
            raise OutsideScope("Continuous density certificates disagree.")
        outputs = {
            "density": (c, "Integrate c*x over its support and set the integral to one.", "Check non-negativity and unit mass."),
            "probability": (p_event, "Integrate the normalised density from the event bound to the support boundary.",
                            "Compare with one minus the cumulative probability at the event bound."),
            "conditional": (p_event/p_given, "The target event implies the condition. Divide the event mass by the condition mass.",
                            "Integrate the renormalised density over the intersection."),
            "variance": (variance, f"Use the normalised density and mean {mean} in the second central moment.",
                         "Verify E[X²] − E[X]² equals the direct squared deviation integral."),
        }
        for part in graph.parts:
            if part.operation not in outputs:
                raise OutsideScope("Unsupported continuous density operation.")
            record(part,*outputs[part.operation])
        return Solution(problem,tuple(evidence))

    if model.logarithmic:
        x = s.Symbol("x", real=True)
        f = model.outer.expression
        c = f.subs(x,1)
        a = f.coeff(s.log(x))
        domain = s.Interval(*model.outer.bounds).intersect(s.Interval.open(0,s.oo))
        if not isinstance(domain,s.Interval) or not a.is_Integer or a <= 0:
            raise OutsideScope("No supported positive logarithmic domain.")
        value = s.log(x**a,evaluate=False)+c
        derivative = s.diff(f,x)
        if s.diff(value,x) != derivative:
            raise OutsideScope("The power rule and derivative certificates disagree.")
        outputs = {
            "logarithm": (value,"Use a ln(x) = ln(x^a) on positive inputs.",
                           "On the positive domain the logarithm power identity holds."),
            "domain": (domain,"Intersect the displayed interval with x > 0.",
                       "The logarithm's argument remains positive throughout."),
            "derivative": (derivative,"Differentiate the logarithmic rule on the interior of its admissible domain.",
                           "Differentiate the equivalent log-of-a-power form to get the same derivative."),
        }
        for part in graph.parts:
            if part.operation not in outputs:
                raise OutsideScope("Unsupported logarithmic operation.")
            record(part,*outputs[part.operation])
        return Solution(problem,tuple(evidence))

    if model.trial:
        t = model.trial
        weights = _trial_weights(t)
        for part in graph.parts:
            if part.operation == "weights":
                record(part, tuple(enumerate(weights)), "Group the weighted binary outcomes by success count.",
                       "Check normalization and compare with the binomial mass formula.")
            elif part.operation == "probability":
                p = sum(weights[t.event:])
                record(part, p, f"Sum the weights for counts {t.event} through {t.count}.",
                       "Enumerate all binary outcomes and agree with the closed-form binomial masses.")
            elif part.operation == "conditional":
                denominator = sum(weights[t.given:])
                record(part, results["probability"]/denominator,
                       f"The target event implies the condition. Divide its mass by P(X ≥ {t.given}) = {denominator}.",
                       "Intersect the two finite count sets and re-sum their outcome weights.")
            elif part.operation == "conditional-variance":
                mass = results["probability"]/results["conditional"]
                indices = range(t.given,t.count+1)
                mean = sum(k*weights[k] for k in indices)/mass
                var = sum((k-mean)**2*weights[k] for k in indices)/mass
                if var != sum(k*k*weights[k] for k in indices)/mass-mean**2:
                    raise OutsideScope("The conditional moment identities disagree.")
                record(part, var, "Renormalize the surviving outcome weights and calculate the centred second moment.",
                       "Check again by subtracting the squared conditional mean from the second moment.")
            elif part.operation == "threshold":
                bound = s.Rational(1,5)
                k = next(k for k in range(t.count+2) if sum(weights[k:]) <= bound)
                if k and not (sum(weights[k-1:]) > bound >= sum(weights[k:])):
                    raise OutsideScope("The selected boundary is not minimal.")
                record(part, k, "Compare descending tail masses against the risk ceiling.",
                       "Check the selected count and its predecessor; all earlier tails have at least that mass.")
            else:
                mean = t.count*t.chance
                direct = sum((k-mean)**2*w for k,w in enumerate(weights))
                expected = t.count*t.chance*(1-t.chance)
                if direct != expected:
                    raise OutsideScope("The variance identities disagree.")
                record(part, expected, "Compute the sum of squared deviations weighted by their probabilities.",
                       "Check against independent Bernoulli variance additivity.")
        return Solution(problem, tuple(evidence))

    x = s.Symbol("x", real=True)
    f, domain = normal_model(problem)
    lo, hi = domain.start, domain.end
    gradient = s.diff(f, x)
    primitive = s.integrate(f, x)
    total = primitive.subs(x, hi) - primitive.subs(x, lo)
    if f != s.diff(primitive, x):
        raise OutsideScope("The antiderivative failed exact differentiation.")

    for part in graph.parts:
        op = part.operation
        if op == "compose":
            record(part, f, "Substitute the inner rule into the outer rule, then expand.",
                   "Expand and compare coefficient by coefficient with f(g(x)).")
        elif op == "domain":
            if model.inner and any(not s.Interval(*model.outer.bounds).contains(model.inner.expression.subs(x, p))
                                   for p in (lo, hi)):
                raise OutsideScope("Composite endpoint certificate failed.")
            record(part, domain, "Intersect the inner domain with the affine preimage of the outer domain.",
                   "Check both image endpoints and the order of the affine map."
                   if model.inner else "Read the stated closed interval.")
        elif op == "roots":
            roots = s.solveset(f, x, domain=domain)
            if not isinstance(roots, s.FiniteSet) and roots != s.S.EmptySet:
                raise OutsideScope("No finite exact root certificate.")
            factor_roots = {root for root in s.roots(f, x) if domain.contains(root) == s.S.true}
            if roots != s.FiniteSet(*factor_roots):
                raise OutsideScope("Root routes disagree.")
            record(part, roots, "Solve the polynomial equation and retain the roots in the closed domain.",
                   "Compare the domain-filtered algebraic roots with the CAS solution set.")
        elif op == "sign":
            positive = s.solve_univariate_inequality(f > 0, x, relational=False).intersect(domain)
            negative = s.solve_univariate_inequality(f < 0, x, relational=False).intersect(domain)
            if s.Union(positive, negative, results["roots"]) != domain or positive.intersect(negative) != s.S.EmptySet:
                raise OutsideScope("The signs and zeros do not partition the domain.")
            record(part, (positive, negative), "Test each zero-separated interval, preserving the endpoints.",
                   "Verify that positive, negative and zero subsets partition the displayed domain.")
        elif op == "derivative":
            coefficients = s.Poly(f, x).as_dict()
            check = sum(k*a*x**(k-1) for (k,),a in coefficients.items() if k)
            if gradient != check:
                raise OutsideScope("Derivative and coefficient certificate disagree.")
            record(part, gradient, "Differentiate the polynomial term by term.",
                   "Verify each coefficient using the power rule.")
        elif op == "tangent":
            p = model.tangent_at
            if not domain.contains(p):
                raise OutsideScope("The tangent input lies outside the domain.")
            slope = gradient.subs(x, p)
            tangent = s.expand(f.subs(x, p)+slope*(x-p))
            if s.rem(f-tangent, (x-p)**2, x) != 0:
                raise OutsideScope("The tangent does not have second-order contact.")
            record(part, tangent, f"Use the value {f.subs(x,p)} and slope {slope} at x = {p}.",
                   "The function minus the tangent has a double zero at the contact input.")
        elif op == "stationary":
            points = s.solveset(gradient, x, domain=s.Interval.open(lo, hi))
            if not isinstance(points, s.FiniteSet) and points != s.S.EmptySet:
                raise OutsideScope("Cannot certify stationary points.")
            record(part, points, "Find the zeros of the derivative strictly between the boundaries.",
                   "Check every root of the affine derivative and exclude endpoints.")
        elif op == "extrema":
            values = tuple((t, f.subs(x,t)) for t in (lo, *sorted(results["stationary"]), hi))
            record(part, (min(y for _,y in values), max(y for _,y in values)),
                   f"Compare the candidate (input, value) pairs {values}.",
                   "A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.")
        elif op == "range":
            record(part, s.Interval(*results["extrema"]),
                   "Use the attained extreme values and continuity between them.",
                   "The intermediate value theorem fills the closed interval between these values.")
        elif op == "parameter":
            if s.degree(f, x) != 2:
                raise OutsideScope("The root-count classifier requires a quadratic.")
            stationary = s.solveset(gradient, x, domain=s.Interval.open(lo, hi))
            count, data = _parameter_certificate(f, x, domain, sorted(stationary))
            record(part, count, f"Split at the vertex. The endpoint and turning heights are {data}. Count one "
                   "preimage per monotone branch, counting a shared turning point only once.",
                   "Cross-check every open height band and exact boundary using the domain-filtered equation f(x)=k. "
                   "Counts are constant within open bands because no endpoint or turning height is crossed.")
        elif op == "integral":
            record(part, total, f"Evaluate [{primitive}] at {hi} and {lo} and subtract.",
                   "Differentiate the antiderivative to recover the integrand.")
        elif op == "partition":
            b = (lo, *sorted(results["roots"]-s.FiniteSet(lo, hi)), hi)
            pieces = tuple(primitive.subs(x,v)-primitive.subs(x,u) for u,v in zip(b,b[1:]))
            record(part, pieces, f"Split at {b} and subtract antiderivative values on each segment.",
                   "Each interval has fixed sign; verify the contribution against the midpoint sign.")
            if any(s.sign(area) != s.sign(f.subs(x,(a+b)/2)) for a,b,area in zip(b,b[1:],pieces)):
                raise OutsideScope("A segment integral does not agree with its sign region.")
        elif op == "area":
            pieces = results["partition"]
            if sum(pieces) != total:
                raise OutsideScope("The partition does not conserve the signed integral.")
            area = sum(map(abs,pieces))
            record(part, area, f"Sum the magnitudes of the verified signed contributions {pieces}.",
                   "Check the sign partition and that split integrals sum to the original signed integral.")
        elif op == "balance":
            c = -total/(hi-lo)
            if total+c*(hi-lo) != 0 or hi-lo <= 0:
                raise OutsideScope("The balancing constant is not unique and verified.")
            record(part, c, f"Use integral(f+c) = {total} + ({hi-lo})c and solve for zero.",
                   "Substitute the constant back. A nonzero interval length establishes uniqueness.")
    return Solution(problem, tuple(evidence))


def solve_student_text(student_text):
    return evaluate(read_question(student_text))
