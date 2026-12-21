"""Rebuild supported mathematics from the final student PDF.

This module imports no authored question, planned model, or reference answer.
"""

import re
from dataclasses import dataclass, field
from itertools import pairwise

import sympy as s

from .examiner_visual import crosscheck_raster, extract_plot
from .modelling import (
    Evaluator,
    Unresolved,
    expression,
    finite_set,
    real_number,
    require,
)

SYMBOL = r"[A-Za-z]"
NUMBER = r"[−-]?\d+(?:\.\d+)?(?:/[−-]?\d+)?"
MARK = re.compile(r"\(([a-h])\) (.+) \[(\d+) marks?\]")
SINGLE = re.compile(r"(.+) \[1 mark\]")
CHOICE = re.compile(r"([A-E])\. (.+)")
HEADING = re.compile(r"Question (\d+)")
INTERNAL = re.compile(
    r"\b(?:root|integral|peak|maximiser|cell|rate|value|segment|compose)\s*\(|\bTrace[AB]\b"
)
UNITS = {
    "hours": ("time", s.Integer(1)),
    "minutes": ("time", s.Rational(1, 60)),
    "seconds": ("time", s.Rational(1, 3600)),
    "kilowatt-hours": ("energy", s.Integer(1)),
    "watt-hours": ("energy", s.Rational(1, 1000)),
    "kilowatts": ("power", s.Integer(1)),
    "watts": ("power", s.Rational(1, 1000)),
    "metres": ("length", s.Integer(1)),
    "kilometres": ("length", s.Integer(1000)),
    "litres": ("volume", s.Integer(1)),
    "grams": ("mass", s.Integer(1)),
    "milligrams": ("mass", s.Rational(1, 1000)),
    "dollars": ("currency", s.Integer(1)),
}


@dataclass
class Visible:
    symbols: dict = field(default_factory=dict)
    expressions: dict = field(default_factory=dict)
    domains: dict = field(default_factory=dict)
    units: dict = field(default_factory=dict)
    rates: dict = field(default_factory=dict)
    initial: dict = field(default_factory=dict)
    types: dict = field(default_factory=dict)
    density: tuple | None = None
    binomial: tuple | None = None
    counts: dict = field(default_factory=dict)
    narrative: int = 0

    def symbol(self, name):
        return self.symbols.setdefault(name, s.Symbol(name, real=True))

    def put(self, name, expr, x=None):
        require(
            name not in self.expressions, "Two visible rules define the same object."
        )
        self.expressions[name] = (x, expr)

    def rule(self, name):
        require(name in self.expressions, "A required mathematical rule is missing.")
        return self.expressions[name]

    def set_unit(self, name, unit):
        require(unit in UNITS, "The stated unit is outside the supported unit algebra.")
        require(
            name not in self.units or self.units[name] == unit,
            "Visible units for the same quantity conflict.",
        )
        self.units[name] = unit


def number(text):
    return s.Rational(text.replace("−", "-"))


def maths(raw, model):
    raw = (
        raw.replace("−", "-")
        .replace("²", "^2")
        .replace("³", "^3")
        .replace("⁴", "^4")
        .replace("×", "*")
    )
    raw = (
        raw.replace("√(", "sqrt(")
        .replace("ln(", "log(")
        .replace("e^(", "exp(")
        .replace("π", "pi")
    )
    tokens = re.findall(r"\d+(?:\.\d+)?|[A-Za-z]+|[()+*/^,-]", raw)
    require(
        "".join(tokens) == re.sub(r"\s+", "", raw),
        "The mathematical expression has unsupported ink.",
    )
    packed = []
    funcs = {"sin", "cos", "exp", "log", "sqrt", "abs"}
    for tok in tokens:
        if tok.isalpha() and tok not in funcs | {"pi"} and len(tok) > 1:
            require(
                all(c in model.symbols for c in tok),
                "A factor or variable is undeclared.",
            )
            packed.extend(tok)
        else:
            packed.append(tok)
    out = []
    for token in packed:
        left = out[-1] if out else ""
        if (
            (left == ")" or left[:1].isalnum())
            and (token == "(" or token[:1].isalnum())
            and not (left in funcs and token == "(")
        ):
            out.append("*")
        out.append(token)
    env = model.symbols | {k: v for k, (x, v) in model.expressions.items() if x is None}
    return Evaluator(env, {}, {}).run(expression("".join(out)))


def declarations(line, m, visual):
    if hit := re.fullmatch(rf"Let ({SYMBOL})\(({SYMBOL})\) = (.+)\.", line):
        name, var, formula = hit.groups()
        x = m.symbol(var)
        m.put(name, maths(formula, m), x)
        return
    if hit := re.fullmatch(rf"({SYMBOL}) is (?:the )?[a-z -]+ in ([a-z-]+)\.", line):
        name, unit = hit.groups()
        m.symbol(name)
        m.set_unit(name, unit)
        return
    if hit := re.fullmatch(
        rf"The model applies for ({NUMBER}) (≤|<) ({SYMBOL}) (≤|<) ({NUMBER})\.", line
    ):
        a, left, key, right, b = hit.groups()
        x = m.symbol(key)
        require(
            x not in m.domains and number(a) < number(b),
            "Conflicting or reversed model domain.",
        )
        m.domains[x] = s.Interval(
            number(a), number(b), left_open=left == "<", right_open=right == "<"
        )
        return
    if hit := re.fullmatch(
        rf"At ({SYMBOL}) = ({NUMBER}), ({SYMBOL}) = ({NUMBER})(?: ([a-z-]+))?\.", line
    ):
        var, x, name, val, unit = hit.groups()
        key = (name, m.symbol(var), number(x))
        require(key not in m.initial, "Conflicting measurements cover the same point.")
        m.initial[key] = (number(val), unit)
        return
    if hit := re.fullmatch(
        rf"The calibration readings for ({SYMBOL}) are plotted against ({SYMBOL})\.",
        line,
    ):
        name, var = hit.groups()
        require(
            visual is not None and visual.kind == "observations",
            "The calibration readings are available only from the printed markers.",
        )
        parse_axis(m, visual.x_label, var)
        parse_axis(m, visual.y_label, name)
        x = m.symbol(var)
        for a, b in visual.traces[0]:
            key = (name, x, s.Integer(a))
            require(
                key not in m.initial,
                "A written measurement conflicts with a plotted measurement.",
            )
            m.initial[key] = (s.Integer(b), None)
        return
    if hit := re.fullmatch(
        rf"The graph shows the rate of change of ({SYMBOL}) with respect to ({SYMBOL})\.",
        line,
    ):
        name, var = hit.groups()
        require(
            visual is not None, "The rate is only supplied by the missing visual trace."
        )
        require(name not in m.rates, "A rate relation was defined more than once.")
        x = m.symbol(var)
        m.rates[name] = (x, visual.rule(x))
        assign_plot_domain(m, x, visual)
        axis_unit = parse_axis(m, visual.x_label, var)
        if axis_unit:
            ordinates = re.fullmatch(r"Rate \(([a-z-]+)\)", visual.y_label)
            require(
                ordinates is not None and ordinates[1] in UNITS,
                "Power units do not appear on the visible plot.",
            )
            power = UNITS[ordinates[1]]
            require(
                power[0] == "power"
                and UNITS[axis_unit][0] == "time"
                and name in m.units
                and UNITS[m.units[name]][0] == "energy",
                "The plotted rate has incompatible physical dimensions.",
            )
            factor = power[1] * UNITS[axis_unit][1] / UNITS[m.units[name]][1]
            m.rates[name] = (x, visual.rule(x) * factor)
        return
    if hit := re.fullmatch(
        rf"The graph shows ({SYMBOL}) and ({SYMBOL}) as functions of ({SYMBOL})\.", line
    ):
        a, b, var = hit.groups()
        require(
            visual is not None and len(visual.traces) == 2,
            "Both named curves must be visible.",
        )
        require((a, b) == ("A", "B"), "Curve names conflict with the printed legend.")
        x = m.symbol(var)
        assign_plot_domain(m, x, visual)
        parse_axis(m, visual.x_label, var)
        ordinate = re.fullmatch(r"Position \(([a-z-]+)\)", visual.y_label)
        require(ordinate is not None, "The common ordinate unit is missing.")
        m.set_unit(a, ordinate[1])
        m.set_unit(b, ordinate[1])
        for j, name in enumerate((a, b)):
            m.put(name, visual.rule(x, j), x)
        return
    if hit := re.fullmatch(
        rf"The graph shows ({SYMBOL}) as a function of ({SYMBOL})\.", line
    ):
        name, var = hit.groups()
        require(
            visual is not None and len(visual.traces) == 1,
            "A unique visible curve is required.",
        )
        x = m.symbol(var)
        assign_plot_domain(m, x, visual)
        parse_axis(m, visual.x_label, var)
        require(
            visual.y_label.startswith(name + " ") or visual.y_label == name,
            "The ordinate names a different function.",
        )
        m.put(name, visual.rule(x), x)
        return
    if hit := re.fullmatch(
        rf"The graph shows the relative density of ({SYMBOL}) on its full support\.",
        line,
    ):
        name = hit[1]
        require(
            visual is not None
            and len(visual.traces) == 1
            and visual.y_label == "Relative density",
            "The visual density evidence is unavailable.",
        )
        label = re.fullmatch(r"([a-z]+) \(([a-z-]+)\)", visual.x_label)
        require(label is not None, "The density input units are not visible.")
        m.set_unit(label[1], label[2])
        x = m.symbol(label[1])
        a, b = visual.bounds
        require(
            all(y >= 0 for _, y in visual.traces[0]),
            "A plotted density cannot have negative weight.",
        )
        f = visual.rule(x)
        mass = s.integrate(f, (x, a, b))
        require(mass > 0, "The plotted density has no positive mass.")
        m.density = (name, x, f / mass, s.Interval(a, b))
        return
    if hit := re.fullmatch(
        r"There are (\d+) independent trials, each with probability ("
        + NUMBER
        + r") of success\.",
        line,
    ):
        n, p = hit.groups()
        require(
            0 < int(n) <= 100 and 0 < number(p) < 1 and m.binomial is None,
            "The trial parameters are not admissible.",
        )
        m.binomial = ("", int(n), number(p))
        return
    if hit := re.fullmatch(rf"Let ({SYMBOL}) be the number of successes\.", line):
        require(
            m.binomial is not None and not m.binomial[0],
            "The trial experiment does not define a unique count.",
        )
        m.binomial = (hit[1], *m.binomial[1:])
        return
    if hit := re.fullmatch(
        rf"The density of ({SYMBOL}) is given by ({SYMBOL}) over the stated interval and is zero elsewhere\.",
        line,
    ):
        event, name = hit.groups()
        x, f = m.rule(name)
        domain = get_domain(m, x)
        require(
            isinstance(domain, s.Interval)
            and domain.start.is_finite
            and domain.end.is_finite
            and m.density is None
            and maximum(-f, x, domain, False) <= 0
            and integrate(f, x, domain.start, domain.end) == 1,
            "The visible rule is not a normalised density on a finite support.",
        )
        m.density = (event, x, f, domain)
        return
    if hit := re.fullmatch(
        r"The experiment uses (\d+) independently selected items\.", line
    ):
        require(
            "replicates" not in m.types and 0 < int(hit[1]) <= 100,
            "The independent sample size is invalid.",
        )
        m.types["replicates"] = int(hit[1])
        return
    if hit := re.fullmatch(
        rf"Let ({SYMBOL}) be the number of items for which ({SYMBOL}) (≤|≥|<|>) ({NUMBER})\.",
        line,
    ):
        name, event, op, val = hit.groups()
        require(
            m.density
            and m.density[0] == event
            and "replicates" in m.types
            and m.binomial is None,
            "The count needs a visible event definition and independent sample size.",
        )
        p = probability(m, event, (op, number(val)))
        m.binomial = (name, m.types["replicates"], p)
        return
    if line == "One item is selected at random from the combined sample.":
        require("random sample" not in m.types, "Sampling semantics were repeated.")
        m.types["random sample"] = True
        return
    if hit := re.fullmatch(r"Of the (\d+) (.+?), (\d+) (.+?)\.", line):
        n, group, k, outcome = hit.groups()
        require(
            n.isdigit() and int(k) <= int(n) and int(n) > 0 and group not in m.counts,
            "The observed group counts conflict.",
        )
        m.counts[group] = (int(n), int(k), outcome)
        return
    if hit := re.fullmatch(
        r"Only the two widths and the opposite length require fencing\.", line
    ):
        require("fence" not in m.types, "Two conflicting fencing premises.")
        m.types["fence"] = True
        return
    if hit := re.fullmatch(
        r"There are ("
        + NUMBER
        + r") metres of fencing available, all of which is used\.",
        line,
    ):
        require("perimeter" not in m.types, "Conflicting resource limits.")
        m.types["perimeter"] = number(hit[1])
        return
    if hit := re.fullmatch(
        rf"The width is ({SYMBOL}) metres and the length is ({SYMBOL}) metres\.", line
    ):
        w, l = hit.groups()
        require(
            w != l and "dimensions" not in m.types,
            "Conflicting width and length symbols.",
        )
        m.types["dimensions"] = (w, l)
        m.symbol(w)
        m.symbol(l)
        m.set_unit(w, "metres")
        m.set_unit(l, "metres")
        return
    if hit := re.fullmatch(rf"The mixture contains ({NUMBER}) litres in total\.", line):
        require("total volume" not in m.types, "Conflicting mixture volumes.")
        m.types["total volume"] = number(hit[1])
        return
    if hit := re.fullmatch(
        rf"The weaker stock is ({NUMBER})% solute and the stronger stock is ({NUMBER})% solute\.",
        line,
    ):
        low, high = map(number, hit.groups())
        require(
            "stock concentrations" not in m.types and 0 <= low < high <= 100,
            "The concentrate proportions conflict.",
        )
        m.types["stock concentrations"] = (low / 100, high / 100)
        return
    if hit := re.fullmatch(
        rf"The weaker and stronger stocks cost ({NUMBER}) and ({NUMBER}) dollars per litre respectively\.",
        line,
    ):
        require("stock price" not in m.types, "Conflicting stock prices.")
        m.types["stock price"] = tuple(map(number, hit.groups()))
        return
    if hit := re.fullmatch(rf"The target mixture is ({NUMBER})% solute\.", line):
        require("target" not in m.types, "Conflicting mixture targets.")
        m.types["target"] = number(hit[1]) / 100
        return
    if line == "The two volumes add without loss.":
        require("volume additivity" not in m.types, "Repeated volume assumption.")
        m.types["volume additivity"] = True
        return
    # Narrative introductions are permitted only as an unquantified opening sentence.
    if (
        not m.narrative
        and not (m.symbols or m.types or m.binomial or m.counts)
        and re.fullmatch(r"[A-Z][A-Za-z ,’'-]{13,150}\.", line)
        and not re.search(
            r"\b(?:one|two|three|half|double|metres|minutes|hours|every|each|must|without|at least|only)\b",
            line,
            re.IGNORECASE,
        )
    ):
        m.narrative = 1
        return
    raise Unresolved(f"Unsupported or ambiguous visible condition: {line}")


def assign_plot_domain(m, x, visual):
    domain = s.Interval(*visual.bounds)
    require(
        x not in m.domains or m.domains[x] == domain,
        "Written and plotted domains conflict.",
    )
    m.domains[x] = domain


def parse_axis(m, label, var):
    if label == var:
        require(
            var not in m.units,
            "A dimensional plotted variable is missing its unit label.",
        )
        return None
    hit = re.fullmatch(r"([A-Za-z]) \(([a-z-]+)\)", label)
    require(
        hit is not None and hit[1] == var,
        "The axis labels conflict with the named variable.",
    )
    m.set_unit(var, hit[2])
    return hit[2]


def integrate(f, x, a, b):
    return s.integrate(f, (x, a, b))


def finish_model(m):
    if "fence" in m.types or "perimeter" in m.types or "dimensions" in m.types:
        require(
            {"fence", "perimeter", "dimensions"} <= m.types.keys(),
            "The physical fencing constraints are incomplete.",
        )
        w, length = m.types["dimensions"]
        perimeter = m.types["perimeter"]
        x = m.symbol(w)
        feasible = s.Interval.open(0, perimeter / 2)
        require(
            perimeter > 0 and x in m.domains and m.domains[x].is_subset(feasible),
            "The width limits admit impossible dimensions.",
        )
        m.put(length, perimeter - 2 * x, x)
        m.put("area", x * (perimeter - 2 * x), x)
    for name, (x, rate) in m.rates.items():
        entries = [
            (a, value, unit)
            for (obj, var, a), (value, unit) in m.initial.items()
            if obj == name and var == x
        ]
        require(entries, "An initial value of the accumulated quantity is missing.")
        anchor, value, unit = entries[0]
        require(
            m.domains[x].contains(anchor) == s.true,
            "The initial point is outside the plotted data.",
        )

        target_unit = m.units.get(name)

        def converted(amount, unit, target=target_unit):
            if unit:
                require(
                    unit in UNITS
                    and target in UNITS
                    and UNITS[unit][0] == UNITS[target][0],
                    "A stated initial value has incompatible units.",
                )
                return amount * UNITS[unit][1] / UNITS[target][1]
            return amount

        primitive = s.integrate(rate, x)
        f = primitive - primitive.subs(x, anchor) + converted(value, unit)
        require(
            not f.has(s.Integral),
            "The visible rate has no supported exact accumulation.",
        )
        for a, v, u in entries:
            require(
                s.simplify(f.subs(x, a) - converted(v, u)) == 0,
                "Visible initial conditions contradict the plotted rate.",
            )
        m.put(name, f, x)
    for (name, x, a), (value, unit) in m.initial.items():
        if name in m.rates:
            continue
        var, rule = m.rule(name)
        require(
            var == x and not unit and s.simplify(rule.subs(x, a) - value) == 0,
            "A visible measurement conflicts with the printed rule or unit.",
        )


def get_domain(m, x):
    return m.domains.get(x, s.S.Reals)


def extrema(f, x, domain):
    require(
        isinstance(domain, s.Interval)
        and domain.start.is_finite
        and domain.end.is_finite,
        "A finite declared interval is needed for a certified extremum.",
    )
    branches = s.piecewise_fold(f)
    pairs = (
        branches.as_expr_set_pairs()
        if isinstance(branches, s.Piecewise)
        else [(branches, s.S.Reals)]
    )
    checks = []
    for rule, subset in pairs:
        overlap = subset & domain
        if overlap == s.S.EmptySet:
            continue
        require(isinstance(overlap, s.Interval), "Unsupported isolated extrema branch.")
        lower, upper = overlap.start, overlap.end
        derivative = s.diff(rule, x)
        points = (
            (lower, upper)
            if derivative == 0
            else (lower, *finite_set(s.solveset(derivative, x, domain=overlap)), upper)
        )
        for p in points:
            value = s.simplify(rule.subs(x, p))
            require(real_number(value), "A plotted or analytic extremum is unresolved.")
            valid = (
                domain.contains(p) == s.true and s.simplify(f.subs(x, p) - value) == 0
            )
            checks.append((p, value, valid, derivative == 0))
    require(checks, "No extrema candidates are visible.")
    return checks


def maximum(f, x, domain, return_location):
    checks = extrema(f, x, domain)
    best = max(v for _, v, _, _ in checks)
    places = {p for p, v, valid, _ in checks if v == best and valid}
    require(places, "The requested greatest value is not attained.")
    if return_location:
        require(
            len(places) == 1
            and not any(v == best and flat for _, v, _, flat in checks),
            "The maximum occurs at more than one point.",
        )
        return places.pop()
    return best


def probability(m, event, threshold, given=None):
    if m.density and m.density[0] == event:
        _, x, f, domain = m.density

        def region(op, a):
            return {
                "≤": s.Interval(-s.oo, a),
                "≥": s.Interval(a, s.oo),
                "<": s.Interval.open(-s.oo, a),
                ">": s.Interval.open(a, s.oo),
            }[op] & domain

        allowed = region(*given) if given else domain
        wanted = region(*threshold) & allowed

        def area(r):
            return (
                integrate(f, x, r.start, r.end)
                if isinstance(r, s.Interval)
                else s.Integer(0)
            )

        total = area(allowed)
        require(total > 0, "The conditioning event has zero probability.")
        return area(wanted) / total
    if m.binomial and m.binomial[0] == event:
        _, n, p = m.binomial
        ops = {
            "≤": lambda k, a: k <= a,
            "≥": lambda k, a: k >= a,
            "<": lambda k, a: k < a,
            ">": lambda k, a: k > a,
            "=": lambda k, a: k == a,
        }
        allowed = [
            (k, s.binomial(n, k) * p**k * (1 - p) ** (n - k))
            for k in range(n + 1)
            if not given or ops[given[0]](k, given[1])
        ]
        total = sum(weight for _, weight in allowed)
        require(total > 0, "The conditioning event has zero probability.")
        return (
            sum(weight for k, weight in allowed if ops[threshold[0]](k, threshold[1]))
            / total
        )
    raise Unresolved(
        "A requested distribution does not appear in the student material."
    )


def task(body, m):
    body = re.sub(r"^(Find|Determine|Calculate|State|Give) ", "", body).removesuffix(
        "."
    )
    lambda val: maths(val, m)
    if hit := re.fullmatch(rf"(?:the value of )?({SYMBOL})\(({NUMBER})\)", body):
        name, point = hit.groups()
        x, f = m.rule(name)
        a = number(point)
        require(
            get_domain(m, x).contains(a) == s.true,
            "The evaluation point is outside the stated domain.",
        )
        return f.subs(x, a)
    if hit := re.fullmatch(rf"the rule for ({SYMBOL}|area)", body):
        return s.simplify(m.rule(hit[1])[1])
    if hit := re.fullmatch(
        rf"the (gradient|tangent) of ({SYMBOL}) at ({SYMBOL}) = ({NUMBER})", body
    ):
        mode, name, var, a = hit.groups()
        x, f = m.rule(name)
        point = number(a)
        require(
            x == m.symbol(var) and get_domain(m, x).interior.contains(point) == s.true,
            "The derivative point is outside the model interior.",
        )
        if isinstance(s.piecewise_fold(f), s.Piecewise):
            evaluator = Evaluator({}, {x: get_domain(m, x)}, {})
            slope = evaluator.apply("rate", (f, x, point))
        else:
            slope = s.diff(f, x).subs(x, point)
        return (
            slope
            if mode == "gradient"
            else s.expand(f.subs(x, point) + slope * (x - point))
        )
    if hit := re.fullmatch(
        rf"the equation of the tangent to the graph of ({SYMBOL}) at ({SYMBOL}) = ({NUMBER})",
        body,
    ):
        return task(f"Find the tangent of {hit[1]} at {hit[2]} = {hit[3]}.", m)
    if hit := re.fullmatch(
        rf"the (?:change in|average value of|total area under) ({SYMBOL}) (?:between|from) ({NUMBER}) (?:and|to) ({NUMBER})",
        body,
    ):
        name, a, b = hit.groups()
        x, f = m.rule(name)
        a, b = number(a), number(b)
        require(
            a < b and s.Interval(a, b).is_subset(get_domain(m, x).closure),
            "The requested interval is outside the domain.",
        )
        if body.startswith("the change"):
            return f.subs(x, b) - f.subs(x, a)
        total = integrate(f, x, a, b)
        return total / (b - a) if body.startswith("the average") else total
    if hit := re.fullmatch(
        rf"the (greatest|least) possible value of ({SYMBOL}|area)", body
    ):
        which, name = hit.groups()
        x, f = m.rule(name)
        sign = 1 if which == "greatest" else -1
        return sign * maximum(sign * f, x, get_domain(m, x), False)
    if hit := re.fullmatch(
        rf"the value of ({SYMBOL}) for which ({SYMBOL}|area) is (greatest|least)", body
    ):
        var, name, which = hit.groups()
        x, f = m.rule(name)
        require(
            x == m.symbol(var),
            "The optimiser variable conflicts with the displayed model.",
        )
        return maximum(f if which == "greatest" else -f, x, get_domain(m, x), True)
    if hit := re.fullmatch(
        rf"(all values|the first value|the value) of ({SYMBOL}) for which ({SYMBOL}|area) = ({NUMBER})",
        body,
    ):
        style, var, name, a = hit.groups()
        x, f = m.rule(name)
        require(
            x == m.symbol(var),
            "The requested input differs from the function variable.",
        )
        roots = finite_set(s.solveset(f - number(a), x, domain=get_domain(m, x)))
        if style == "all values":
            return roots
        require(
            roots and (len(roots) == 1 or style == "the first value"),
            "The requested root is absent or non-unique.",
        )
        return roots[0]
    if hit := re.fullmatch(
        rf"the positive value of ({SYMBOL}) for which ({SYMBOL}) = ({SYMBOL})", body
    ):
        var, f_name, g_name = hit.groups()
        x, f = m.rule(f_name)
        z, g = m.rule(g_name)
        require(
            x == z == m.symbol(var), "The compared functions use different variables."
        )
        roots = finite_set(
            s.solveset(f - g, x, domain=get_domain(m, x) & s.Interval.open(0, s.oo))
        )
        require(len(roots) == 1, "A unique positive intersection was not established.")
        return roots[0]
    if hit := re.fullmatch(
        rf"the area enclosed by the graphs of ({SYMBOL}) and ({SYMBOL})", body
    ):
        x, f = m.rule(hit[1])
        z, g = m.rule(hit[2])
        require(x == z, "The compared functions use different variables.")
        roots = finite_set(s.solveset(f - g, x, domain=get_domain(m, x)))
        require(len(roots) >= 2, "The visible curves do not enclose a region.")
        return sum(abs(integrate(f - g, x, a, b)) for a, b in pairwise(roots))
    if hit := re.fullmatch(
        rf"the horizontal intercept of the tangent to ({SYMBOL}) at ({SYMBOL}) = ({NUMBER})",
        body,
    ):
        name, var, a = hit.groups()
        x, f = m.rule(name)
        point = number(a)
        require(
            x == m.symbol(var) and get_domain(m, x).interior.contains(point) == s.true,
            "The tangent point is outside the stated domain.",
        )
        slope = s.diff(f, x).subs(x, point)
        require(
            real_number(slope) and slope != 0, "No unique horizontal intercept exists."
        )
        return point - f.subs(x, point) / slope
    if hit := re.fullmatch(
        rf"the point where ({SYMBOL}) and ({SYMBOL}) intersect", body
    ):
        x, f = m.rule(hit[1])
        z, g = m.rule(hit[2])
        require(x == z, "Plotted variables differ.")
        roots = finite_set(s.solveset(f - g, x, domain=get_domain(m, x)))
        require(len(roots) == 1, "A unique intersection was not established.")
        return roots[0], f.subs(x, roots[0])
    if hit := re.fullmatch(
        rf"P\(({SYMBOL}) (≤|≥|<|>|=) ({NUMBER})(?: \| ({SYMBOL}) (≤|≥|<|>|=) ({NUMBER}))?\)",
        body,
    ):
        name, op, a, cond, cop, b = hit.groups()
        require(not cond or name == cond, "The conditioning random variable conflicts.")
        return probability(m, name, (op, number(a)), (cop, number(b)) if cond else None)
    if hit := re.fullmatch(rf"the expected value of ({SYMBOL})", body):
        name = hit[1]
        if m.density and m.density[0] == name:
            _, x, f, domain = m.density
            return integrate(x * f, x, domain.start, domain.end)
        if m.binomial and m.binomial[0] == name:
            return m.binomial[1] * m.binomial[2]
        raise Unresolved("No distribution supplies the requested mean.")
    if hit := re.fullmatch(
        r"the probability that it (.+?) given that it is one of the (.+)", body
    ):
        event, group = hit.groups()
        require(
            "random sample" in m.types
            and group in m.counts
            and m.counts[group][2] == event,
            "The printed conditional population or uniform selection is not available.",
        )
        n, k, _ = m.counts[group]
        return s.Rational(k, n)
    remaining = re.fullmatch(
        rf"the amount remaining from a budget of ({NUMBER}) dollars", body
    )
    if (
        body
        in {
            "the volume of stronger stock required",
            "the total cost of the stocks used",
        }
        or remaining
    ):
        require(
            {"total volume", "stock concentrations", "target", "volume additivity"}
            <= m.types.keys(),
            "The student edition lacks a complete conservation model.",
        )
        total = m.types["total volume"]
        a, b = m.types["stock concentrations"]
        c = m.types["target"]
        require(
            0 < total and a <= c <= b, "The requested blend is physically infeasible."
        )
        strong = total * (c - a) / (b - a)
        if body.startswith("the volume"):
            return strong
        require("stock price" in m.types, "The prices of both stocks are needed.")
        p, q = m.types["stock price"]
        cost = p * (total - strong) + q * strong
        return number(remaining[1]) - cost if remaining else cost
    if hit := re.fullmatch(rf"the constant ({SYMBOL})", body):
        variable = m.symbol(hit[1])
        laws = []
        for (name, x, a), (v, unit) in m.initial.items():
            var, f = m.rule(name)
            require(
                var == x and not unit,
                "The calibration measure conflicts with the model.",
            )
            if variable in f.free_symbols:
                law = s.simplify(f.subs(x, a) - v)
                if law != 0:
                    laws.append(law)
        require(laws, "A parameter calibration is missing.")
        domain = get_domain(m, variable)
        proposed = finite_set(s.solveset(laws[0], variable, domain=domain))
        real = [
            value
            for value in proposed
            if all(s.simplify(law.subs(variable, value)) == 0 for law in laws)
        ]
        require(
            len(real) == 1, "The rule does not determine a unique admissible parameter."
        )
        for key, (x, f) in tuple(m.expressions.items()):
            m.expressions[key] = (x, f.subs(variable, real[0]))
        return real[0]
    raise Unresolved(f"Outside the supported natural-language operations: {body}")


def equivalent(a, b):
    if isinstance(a, tuple) or isinstance(b, tuple):
        return (
            isinstance(a, tuple)
            and isinstance(b, tuple)
            and len(a) == len(b)
            and all(equivalent(x, y) for x, y in zip(a, b))
        )
    return s.simplify(a - b) == 0


def visible_questions(pdf):
    import pymupdf as f

    with f.open(pdf) as doc:
        for page in doc:
            blocks = [
                (f.Rect(*b[:4]), " ".join(b[4].split()).replace("‑", "-"))
                for b in page.get_text("blocks")
                if len(b) > 6 and b[6] == 0
            ]
            heads = [
                (i, box, int(hit[1]))
                for i, (box, text) in enumerate(blocks)
                if (hit := HEADING.fullmatch(text))
            ]
            for j, (start, head, number) in enumerate(heads):
                stop = heads[j + 1][0] if j + 1 < len(heads) else len(blocks)
                band = f.Rect(
                    0,
                    head.y1,
                    page.rect.width,
                    heads[j + 1][1].y0 if j + 1 < len(heads) else page.rect.height - 31,
                )
                cells = [
                    (rect, text)
                    for rect, text in blocks[start + 1 : stop]
                    if band.contains(rect) and text
                ]
                sections = [box for box, text in cells if text == "Figure 1"]
                parts = [
                    (box, match.groups())
                    for box, text in cells
                    if (match := MARK.fullmatch(text))
                ]
                options = [
                    match.groups()
                    for _, text in cells
                    if (match := CHOICE.fullmatch(text))
                ]
                if options and not parts:
                    parts = [
                        (box, ("a", hit[1], "1"))
                        for box, text in cells
                        if (hit := SINGLE.fullmatch(text))
                    ]
                require(
                    parts and all(box.y0 > head.y1 for box, _ in parts),
                    "Scored questions are absent or clipped.",
                )
                require(
                    [hit[0] for _, hit in parts]
                    == [chr(97 + i) for i in range(len(parts))],
                    "The printed part numbering is incomplete.",
                )
                cutoff = sections[0].y0 if sections else parts[0][0].y0
                facts = [
                    text
                    for box, text in cells
                    if box.y0 < cutoff and not text.startswith("Total ")
                ]
                require(
                    not INTERNAL.search(" ".join(text for _, text in cells)),
                    "Internal execution syntax leaked into the student edition.",
                )
                visual = None
                if sections:
                    require(
                        len(sections) == 1,
                        "A single visible figure is supported per question.",
                    )
                    fig_band = f.Rect(
                        0, sections[0].y1, page.rect.width, parts[0][0].y0
                    )
                    visual = extract_plot(page, fig_band)
                    crosscheck_raster(page, visual, fig_band)
                yield (
                    number,
                    facts,
                    [(hit[1], int(hit[2])) for _, hit in parts],
                    options,
                    visual,
                )


def solve_pdf(path, observed_figures=None):
    answers = []
    for index, facts, parts, choices, visual in visible_questions(path):
        if observed_figures is not None and visual is not None:
            observed_figures[index] = visual
        model = Visible()
        for line in facts:
            declarations(line, model, visual)
        # Calibration consumes the visible measurement at its scored step.
        if any("the constant " in question for question, _ in parts):
            require(
                not model.rates,
                "Calibration of a plotted rate is outside the supported scope.",
            )
        else:
            finish_model(model)
        rows = []
        for question, marks in parts:
            value = task(question, model)
            require(
                isinstance(value, tuple)
                or isinstance(value, s.Expr)
                and value.is_finite is not False
                and not value.has(s.Integral, s.ConditionSet),
                "The final expression was not mathematically resolved.",
            )
            rows.append((value, marks))
        if any("the constant " in question for question, _ in parts):
            finish_model(model)
        selected = None
        if choices:
            require(
                len(parts) == 1 and [k for k, _ in choices] == list("ABCDE"),
                "The five printed choices are incomplete.",
            )
            parsed = [(a, maths(v, model)) for a, v in choices]
            found = [a for a, v in parsed if equivalent(v, rows[0][0])]
            require(
                len(found) == 1,
                "The student choices do not contain exactly one correct result.",
            )
            selected = found[0]
        answers.append((index, tuple(rows), selected))
    require(
        answers and [entry[0] for entry in answers] == list(range(1, len(answers) + 1)),
        "The numbered student questions are incomplete or duplicated.",
    )
    return tuple(answers)
