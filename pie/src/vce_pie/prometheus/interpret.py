"""Independent reading of supported written questions. The renderer is not imported."""

from fractions import Fraction
import re

from .model import Density, Model, OutsideScope, Part, Problem, ReasoningGraph, Rule, Trial, validate_graph

NUM = r"-?\d{1,6}(?:/\d{1,6})?"
NAME = r"[hf]"
# Alternative surfaces have deliberately independent wording.
READERS = {
    "trigonometry": (r"determine the amplitude and period of f",),
    "piecewise": (r"determine the value at the join and establish continuity there",),
    "exponential": (r"give the horizontal asymptote of the unrestricted exponential rule",),
    "logarithm": (r"rewrite f\(x\) as a single natural logarithm plus a constant",),
    "density": (r"find the normalising constant c for the displayed density",),
    "compose": (r"expand the formula for h\(x\)", r"write an expanded rule for h"),
    "domain": (rf"determine the admissible inputs of ({NAME})", rf"state the domain of ({NAME})"),
    "roots": (rf"find all zeros of ({NAME}) on its admissible domain", rf"solve ({NAME})\(x\) = 0 on the domain"),
    "sign": (rf"give the intervals on which ({NAME}) is positive or negative", rf"state where ({NAME}) is above or below zero"),
    "derivative": (rf"differentiate ({NAME}) with respect to x", rf"find ({NAME})'\(x\)"),
    "tangent": (rf"find the tangent to y = ({NAME})\(x\) at the stated input",),
    "stationary": (r"locate the stationary inputs in the interior of the domain",),
    "extrema": (r"compare the stationary values with the boundary values and find the absolute minimum and maximum",
                r"find the global extrema, checking the endpoints"),
    "range": (rf"give the exact range of ({NAME})", rf"state the image of ({NAME})"),
    "parameter": (rf"classify the real values of k by the number of solutions to ({NAME})\(x\) = k on the admissible domain",
                  rf"for each real k, count the admissible solutions of ({NAME})\(x\) = k"),
    "integral": (rf"find the signed integral of ({NAME}) over its admissible domain",),
    "partition": (r"find the signed integral on each interval between consecutive zeros and endpoints",),
    "area": (rf"find the geometric area between ({NAME}) and the horizontal axis over its admissible domain",),
    "balance": (rf"find the constant c such that ({NAME})\(x\) \+ c has signed integral zero over the admissible domain",),
    "weights": (r"construct the exact probability mass table for x",),
    "conditional-variance": (r"find the variance of x given the stated condition",),
    "threshold": (r"find the smallest count k from 0 to n \+ 1 for which p\(x >= k\) is at most 1/5, where n is the number of trials",),
    "probability": (r"find the probability of the target event", r"calculate the marginal event probability"),
    "conditional": (r"find the probability of the target event given the stated condition",),
    "variance": (r"find the variance of x", r"calculate var\(x\)"),
}


def normalize(text):
    return text.translate(str.maketrans({"−": "-", "×": "*", "·": "*", "≥": ">=", "′": "'"})).replace(
        "²", "^2"
    ).replace("³", "^3").replace("**", "^")


def _poly(raw):
    import sympy as s
    from mie.math_engine import parse_math_expression

    if not re.fullmatch(r"[x0-9 +*^/()\-]{1,100}", raw):
        raise OutsideScope("Unsupported expression notation.")
    if re.search(r"\d{7}|\^(?![0-4](?!\d))|/(?=\s*[^0-9])", raw):
        raise OutsideScope("Power or divisor outside polynomial bounds.")
    x = s.Symbol("x", real=True)
    parsed = parse_math_expression(raw)
    if not parsed.parse_ok or not isinstance(parsed.sympy_obj, s.Expr):
        raise OutsideScope("MIE could not read the displayed rule.")
    try:
        p = s.Poly(parsed.sympy_obj, x, domain=s.QQ)
    except (s.PolynomialError, s.CoercionFailed) as exc:
        raise OutsideScope("The displayed rule is not a rational polynomial.") from exc
    if not 1 <= p.degree() <= 2:
        raise OutsideScope("Only nonconstant linear and quadratic source rules are supported.")
    return parsed.sympy_obj


def read_question(text):
    import sympy as s

    if not 0 < len(text) <= 5500:
        raise OutsideScope("Missing or overlong student document.")
    rows = [normalize(line.strip()) for line in text.splitlines() if line.strip()]
    rules = {}
    composed = False
    tangent = None
    trial_data = event_data = density_upper = None
    logarithmic = False
    form = "polynomial"
    right_branch = None
    parts = []
    targets = set()

    for row in rows:
        body = re.fullmatch(r"\(([a-z])\) (.+)", row)
        if body:
            letter, task = body.groups()
            if ord(letter)-97 != len(parts):
                raise OutsideScope("Part labels are missing or out of sequence.")
            wording, _, cited = task.partition(" Use ")
            if cited and not re.fullmatch(r"\([a-z]\)(?:, \([a-z]\))*\.", cited):
                raise OutsideScope("Malformed part reference.")
            refs = tuple(ord(k)-97 for k in re.findall(r"\(([a-z])\)", cited))
            for op, patterns in READERS.items():
                match = next((m for pattern in patterns if (m := re.fullmatch(pattern, wording.lower().rstrip(".")))), None)
                if match:
                    parts.append(Part(op, refs))
                    targets.update(match.groups())
                    break
            else:
                raise OutsideScope("A visible task is outside the independent reader's coverage.")
            continue

        if parts:
            raise OutsideScope("A new condition follows the task list.")
        trig = re.fullmatch(r"Let f\(x\) = (\d{1,2})\*cos\(x\)(?: ([+-]) (\d{1,3}))? for x in \[-pi, pi\]\.",row)
        exp_rule = re.fullmatch(rf"Let f\(x\) = (?:(\d{{1,2}})\*)?exp\(x\)(?: ([+-]) (\d{{1,3}}))? for x in \[({NUM}), ({NUM})\]\.",row)
        pieces = re.fullmatch(rf"Let f\(x\) be (.+?) on \[({NUM}), ({NUM})\] and (.+?) on \[({NUM}), ({NUM})\]\.",row)
        if trig or exp_rule or pieces:
            if rules or form!="polynomial":
                raise OutsideScope("Repeated or mixed extended function declarations.")
            x=s.Symbol("x",real=True)
            if trig:
                coeff, sign, offset=trig.groups()
                rules["f"]=Rule(int(coeff)*s.cos(x)+int((sign or "+")+(offset or "0")),(-s.pi,s.pi))
                form="trigonometry"
            elif exp_rule:
                coeff,sign,offset,lo,hi=exp_rule.groups()
                a,b=map(s.Rational,(lo,hi))
                if a>=b:
                    raise OutsideScope("Invalid exponential interval.")
                rules["f"]=Rule(int(coeff or 1)*s.exp(x)+int((sign or "+")+(offset or "0")),(a,b))
                form="exponential"
            else:
                left,a,b,right,c,d=pieces.groups()
                a,b,c,d=map(s.Rational,(a,b,c,d))
                f,g=_poly(left),_poly(right)
                if not a<b==c<d or s.degree(f,x)!=1 or s.degree(g,x)!=1:
                    raise OutsideScope("The supported piecewise model requires two lines sharing one join.")
                rules["f"]=Rule(f,(a,b))
                right_branch=Rule(g,(c,d))
                form="piecewise"
            continue
        given = re.fullmatch(
            rf"(?:Let |Suppose )?([fg])\(x\) = (.+?)(?: for x in |; x in )\[({NUM}),\s*({NUM})\]\.", row
        )
        if given:
            var, raw, a, b = given.groups()
            bounds = s.Rational(a), s.Rational(b)
            if var in rules or bounds[0] >= bounds[1]:
                raise OutsideScope("Duplicate object or empty source interval.")
            logarithm = re.fullmatch(r"(\d{1,2})\*ln\(x\)(?: ([+-]) (\d{1,3}))?", raw)
            if logarithm and var == "f":
                x = s.Symbol("x", real=True)
                coeff, sign, offset = logarithm.groups()
                value = s.Integer(coeff)*s.log(x) + int((sign or "+")+(offset or "0"))
                rules[var] = Rule(value, bounds)
                logarithmic = True
            else:
                rules[var] = Rule(_poly(raw), bounds)
        elif row in {"Define h = f composed with g.", "Write h(x) = f(g(x))."} and not composed:
            composed = True
        elif (point := re.fullmatch(rf"The tangent input is x = ({NUM})\.", row)) and tangent is None:
            tangent = s.Rational(point[1])
        elif (trials := re.fullmatch(
                rf"X counts successes in (\d{{1,2}}) independent trials with success probability ({NUM})\.", row
        ) or re.fullmatch(
                rf"A batch contains (\d{{1,2}}) independent tests, each passing with probability ({NUM})\. Let X be the number of passes\.", row
        )) and trial_data is None:
            trial_data = int(trials[1]), Fraction(trials[2])
        elif (density := re.fullmatch(rf"X has density c\*x on \[0, ({NUM})\], and zero elsewhere\.", row)) and density_upper is None:
            density_upper = s.Rational(density[1])
        elif (events := re.fullmatch(
                rf"The target event is X >= ({NUM})\. The condition is X >= ({NUM})\.", row
        )) and event_data is None:
            event_data = tuple(map(s.Rational, events.groups()))
        else:
            raise OutsideScope("The reader cannot account for every visible condition.")

    if not parts or targets - {"h" if composed else "f"}:
        raise OutsideScope("The question is missing a valid target.")
    if density_upper is not None:
        if rules or trial_data or event_data is None or composed or tangent is not None:
            raise OutsideScope("Incomplete or contradictory continuous model.")
        event, given = event_data
        if not 0 <= given <= event < density_upper:
            raise OutsideScope("Continuous event thresholds are outside the density support.")
        model = Model(density=Density(density_upper, event, given))
    elif trial_data is not None:
        if rules or event_data is None or composed or tangent is not None:
            raise OutsideScope("Incomplete or contradictory trial evidence.")
        n, p = trial_data
        event, given = event_data
        if not (1 <= n <= 10 and 0 < p < 1 and 0 <= given <= event <= n and event.is_Integer and given.is_Integer):
            raise OutsideScope("Trial probabilities or conditioning bounds are invalid.")
        model = Model(trial=Trial(n, s.Rational(p), int(event), int(given)))
    else:
        if event_data is not None or set(rules) != ({"f", "g"} if composed else {"f"}):
            raise OutsideScope("The required function rules or their domains are missing.")
        if (tangent is not None) != any(p.operation == "tangent" for p in parts):
            raise OutsideScope("The tangent point is missing or unused.")
        if logarithmic and (composed or tangent is not None or any(p.operation not in {"logarithm", "domain", "derivative"} for p in parts)):
            raise OutsideScope("Unsupported logarithmic operation.")
        if not logarithmic and any(p.operation == "logarithm" for p in parts):
            raise OutsideScope("Missing logarithmic rule.")
        if density_upper is not None and any(p.operation not in {"density", "probability", "conditional", "variance"} for p in parts):
            raise OutsideScope("Unsupported density operation.")
        if form != "polynomial" and (composed or logarithmic or tangent is not None):
            raise OutsideScope("Mixed source forms are outside this reader.")
        model = Model(rules["f"], rules.get("g"), tangent_at=tangent, logarithmic=logarithmic,
                      form=form,right_branch=right_branch)
    graph = ReasoningGraph(tuple(parts))
    validate_graph(graph, composed, bool(model.trial or model.density), logarithmic, model.density is not None)
    return Problem(model, graph)
