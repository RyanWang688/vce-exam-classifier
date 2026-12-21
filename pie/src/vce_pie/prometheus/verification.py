"""Independent channels for transmission, semantic agreement and local mathematics."""

from dataclasses import dataclass
from hashlib import sha256

from .interpret import read_question
from .model import OutsideScope
from .solve import evaluate


@dataclass(frozen=True)
class Assessment:
    integrity: bool
    semantics: str
    mathematics: str
    reason: str
    solution: object = None


def _same_model(a, b):
    import sympy as s

    if (a.trial, a.density, a.tangent_at, a.logarithmic, a.form) != (b.trial, b.density, b.tangent_at, b.logarithmic, b.form):
        return False
    for rule, other in ((a.outer,b.outer),(a.inner,b.inner),(a.right_branch,b.right_branch)):
        if (rule is None) != (other is None):
            return False
        if rule and (rule.bounds != other.bounds or s.expand(rule.expression-other.expression) != 0):
            return False
    return True


def review(item, student_text):
    intact = sha256(student_text.encode("utf-8")).hexdigest() == item.digest
    try:
        observed = read_question(student_text)
    except (OutsideScope, ArithmeticError) as exc:
        return Assessment(intact, "ABSTAINED", "NOT RUN", str(exc))
    equivalent = _same_model(item.problem.model, observed.model) and item.problem.graph == observed.graph
    semantic_state = "EQUIVALENT" if equivalent else "CHANGED"
    try:
        solution = evaluate(observed)
    except (OutsideScope, ArithmeticError) as exc:
        return Assessment(intact, semantic_state, "ABSTAINED", str(exc))
    return Assessment(intact, semantic_state, "LOCALLY VERIFIED",
                      "Exact supported mathematics; changed semantic inputs require new admission."
                      if not equivalent else "Exact supported mathematics and equivalent observed conditions.",
                      solution)
