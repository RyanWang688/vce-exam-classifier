"""Versioned Athena-side adapter contract. Remote NEXUS service remains blocked."""

from .model import OutsideScope
from .solve import solve_student_text

VERSION = "athena-student-document-v1"


def solve_request(payload):
    if set(payload) != {"version", "student_text"} or payload["version"] != VERSION:
        raise ValueError("Expected only the versioned student document.")
    if not isinstance(payload["student_text"], str):
        raise ValueError("student_text must be plain visible text.")
    try:
        solution = solve_student_text(payload["student_text"])
    except (OutsideScope, ArithmeticError) as exc:
        return {"protocol": VERSION, "upstream": "BLOCKED", "state": "ABSTAINED", "reason": str(exc)}
    return {
        "protocol": VERSION, "upstream": "BLOCKED", "state": "LOCALLY VERIFIED",
        "steps": [{"operation": s.operation, "value": str(s.value), "certificate": s.certificate}
                  for s in solution.steps],
    }
