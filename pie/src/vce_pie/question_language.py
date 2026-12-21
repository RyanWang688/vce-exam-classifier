"""A bounded, visible question language for the Methods research cohort."""

from dataclasses import dataclass
from hashlib import sha256
import re

NUMBER = r"-?\d+(?:/\d+)?"
POLYNOMIAL = r"[0-9x+*^()\- ]{1,96}"
ARGUMENTS = {
    "number": NUMBER,
    "count": r"\d+",
    "unit": r"[A-Za-z]+",
}
# The argument data all appear verbatim in the student copy.
TASKS = {
    "evaluate": ("Evaluate f at x = {number}.",),
    "factor": ("Factor f(x) into linear factors over the reals.",),
    "parameter": ("Find the real value of k for which f(x) = k has exactly one real solution.",),
    "translate": ("Translate the graph of f by ({number}, {number}). Where does the point with original x = {number} move?",),
    "line-system": ("Find the intersection of the two lines. Give (x, y).",),
    "product-derivative": ("Find the derivative of f(x)g(x).",),
    "central-difference": ("Estimate f'({number}) using the central difference with spacing {number}.",),
    "roots": ("Find all x with f(x) = 0.",),
    "intersection": ("Find all x with f(x) = {number}.",),
    "positive": ("Find all x for which f(x) > 0.",),
    "compose": ("Evaluate f(g(x)) at x = {number}.",),
    "inverse": ("Find the single input with f(x) = {number}.",),
    "range": ("Find the range of f on its stated domain.",),
    "axis": ("Find the axis of symmetry of the graph of f.",),
    "derivative": ("Find f'(x).",),
    "rate": ("Calculate f'({number}).",),
    "tangent": ("Find the equation y = mx + c of the tangent at x = {number}. Give (m, c).",),
    "stationary": ("Find all stationary inputs strictly inside the stated domain.",),
    "maximum": ("Find the maximum value of f on the stated domain.",),
    "integral": ("Find the signed integral of f over the stated domain.",),
    "area": ("Find the geometric area between f and the x-axis over the stated domain.",),
    "average": ("Find the average value of f over the stated domain.",),
    "initial": ("Find F(x) given F'(x) = f(x) and F(0) = {number}.",),
    "unit-rate": ("Find the instantaneous rate at x = {number}. Give your answer in {unit}/{unit}.",),
    "tangent-parts": (
        "(a) Find the gradient of f at x = {number}.",
        "(b) Using the gradient from part (a), find the y-intercept of that tangent.",
    ),
    "binomial-point": ("Find P(X = {count}).",),
    "binomial-tail": ("Find P(X >= {count}).",),
    "binomial-window": ("Find P({count} <= X <= {count}).",),
    "binomial-mean": ("Find the expected value of X.",),
    "binomial-variance": ("Find the variance of X.",),
    "binomial-conditional": ("Find P(X >= {count} given X >= {count}).",),
    "binomial-not-all": ("Find the probability that the trials are not all successful.",),
}


@dataclass(frozen=True)
class VisibleConditions:
    task: str
    arguments: tuple[str, ...]
    function: str = ""
    domain: str = ""
    other_function: str = ""
    trials: str = ""
    probability: str = ""
    units: tuple[str, ...] = ()


@dataclass(frozen=True)
class QuestionEvidence:
    digest: str
    conditions: VisibleConditions
    # Lines are 1-based and measured in the final frozen student copy.
    lines: tuple[tuple[str, int, str], ...]


class UnsupportedQuestion(ValueError):
    """The submitted text exceeds the verified grammar or lacks conditions."""


def question_digest(student_text: str) -> str:
    return sha256(student_text.encode("utf-8")).hexdigest()


def _task_pattern(task):
    fragments = []
    for row in TASKS[task]:
        cursor = 0
        parts = []
        for field in re.finditer(r"\{(\w+)\}", row):
            parts.extend((re.escape(row[cursor:field.start()]), f"({ARGUMENTS[field[1]]})"))
            cursor = field.end()
        fragments.append("".join(parts) + re.escape(row[cursor:]))
    return re.compile("\n".join(fragments))


PATTERNS = {task: _task_pattern(task) for task in TASKS}


def parse_question(student_text: str) -> QuestionEvidence:
    """Observe the text and line locations. No generator fields enter this function."""
    if not student_text or len(student_text) > 1024:
        raise UnsupportedQuestion("Empty or overlong question.")
    rows = student_text.split("\n")
    fields = {}
    evidence = []

    def take(name, pattern):
        if not rows or not (match := re.fullmatch(pattern, rows[0])):
            raise UnsupportedQuestion(f"Missing or unsupported {name} statement.")
        line = rows.pop(0)
        evidence.append((name, len(evidence) + 1, line))
        return match.groups()

    if rows[0].startswith("Let f"):
        fields["function"], = take("function", rf"Let f\(x\) = ({POLYNOMIAL})\.")
        fields["domain"], = take("domain", rf"Domain of x: (all real numbers|\[{NUMBER}, {NUMBER}\])\.")
        if rows and rows[0].startswith("Let g"):
            fields["other_function"], = take("composition rule", rf"Let g\(x\) = ({POLYNOMIAL})\.")
        if rows and rows[0].startswith("Input unit"):
            fields["units"] = take("measurement units", r"Input unit: ([A-Za-z]+)\. Output unit: ([A-Za-z]+)\.")
    else:
        fields["trials"], fields["probability"] = take(
            "probability model",
            rf"X counts successes in ({ARGUMENTS['count']}) independent trials\. "
            rf"Each has success probability ({NUMBER})\.",
        )

    for task, pattern in PATTERNS.items():
        match = pattern.fullmatch("\n".join(rows))
        if match:
            args = match.groups()
            if bool(fields.get("trials")) != task.startswith("binomial-"):
                raise UnsupportedQuestion("Task and model disagree.")
            if bool(fields.get("other_function")) != (task in {"compose", "line-system", "product-derivative"}):
                raise UnsupportedQuestion("The task and number of displayed rules disagree.")
            if bool(fields.get("units")) != (task == "unit-rate"):
                raise UnsupportedQuestion("Units are required only for the stated rate model.")
            for row in rows:
                evidence.append(("task", len(evidence) + 1, row))
            return QuestionEvidence(
                question_digest(student_text), VisibleConditions(task, args, **fields), tuple(evidence)
            )
    raise UnsupportedQuestion("Unsupported task or part dependency.")
