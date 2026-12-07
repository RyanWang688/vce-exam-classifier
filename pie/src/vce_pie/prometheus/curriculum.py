"""Operation-grounded curriculum mappings and a repeatable legacy tag audit."""

from ..curriculum import research_graph
from ..construction import FAMILIES

# Two skills under one official dot point can have different mathematical evidence.
SEMANTICS = {
    "trigonometry": ("trig-graph", "U2.F.5", "identify amplitude and a period of a cosine rule"),
    "piecewise": ("function-domain", "U1.F.1", "test the shared branch value at a join"),
    "exponential": ("exp-graph", "U2.F.7", "derive a horizontal asymptote via a limit"),
    "logarithm": ("log-laws", "U2.A.2", "combine a positive multiple of a logarithm into one logarithm"),
    "density": ("density-normalise", "U34.P.9", "select the scale giving unit integral"),
    "compose": ("composition", "U34.A.3", "substitution into the outer rule"),
    "domain": ("function-domain", "U1.F.1", "affine preimage intersected with the input interval"),
    "roots": ("solve-quadratic", "U1.A.7", "complete real zeros of a quadratic, filtered by domain"),
    "sign": ("equation-on-domain", "U34.A.4", "partition at admissible roots and retain boundary membership"),
    "derivative": ("power-rule", "U2.C.4", "differentiate polynomial coefficients"),
    "tangent": ("tangent-line", "U34.C.4", "infer a line with the same value and derivative"),
    "stationary": ("stationary-points", "U2.C.5", "find interior zeros of the derivative"),
    "extrema": ("closed-extremum", "U34.C.5", "compare endpoints and stationary outputs"),
    "range": ("function-range", "U1.F.1", "classify all attained outputs"),
    "parameter": ("parameter-case", "U34.A.5", "classify horizontal levels by solution count"),
    "integral": ("definite-integral", "U34.C.8", "recover signed accumulation"),
    "partition": ("area-between", "U34.C.10", "split the integral at all crossings"),
    "area": ("area-between", "U34.C.10", "sum absolute segment integrals"),
    "balance": ("definite-integral", "U34.C.9", "solve for an additive constant via integral linearity"),
    "weights": ("random-variable", "U34.P.3", "tabulate exact mass by discrete outcome"),
    "probability": ("binomial-event", "U34.P.7", "sum binomial event masses"),
    "conditional": ("conditional-event", "U2.P.3", "divide joint mass by conditioning mass"),
    "variance": ("discrete-variance", "U34.P.4", "calculate the centred second moment"),
    "conditional-variance": ("discrete-variance", "U34.P.4", "calculate dispersion on a renormalised finite distribution"),
    "threshold": ("binomial-event", "U34.P.7", "invert monotonically decreasing tail masses"),
}


def crosswalk():
    graph = research_graph()
    for key, source, _ in SEMANTICS.values():
        if key in {"discrete-variance", "probability-complement"}:
            continue
        graph.requirements(key)
        prefix, number = source.rsplit(".", 1)
        if not 1 <= int(number) <= len(graph.source_index["groups"][prefix]):
            raise ValueError("Mapping does not point to the frozen study index.")
    return SEMANTICS.copy()


def audit_legacy():
    # Rule-level predicates are applied to all legacy construction declarations.
    observed = {
        "roots": "solve-quadratic",
        "positive": "equation-on-domain",
        "binomial-variance": "discrete-variance",
        "binomial-not-all": "probability-complement",
    }
    return tuple((f.task, f.objective, observed[f.task], 4)
                 for f in FAMILIES if f.task in observed and f.objective != observed[f.task])
