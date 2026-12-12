"""Run the internal development protocol. No external or historical admission implied."""

import json
import re
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pymupdf
from vce_pie.oracle.choices import TOPICS, choice
from vce_pie.oracle.daedalus import issue, plan, verify

ROOT = Path(__file__).resolve().parents[2]


def drafts():
    longs = [
        plan("B", topic, n, marks, visual, 120 + i, goal=goal)
        for i, (topic, n, marks, visual, goal) in enumerate(
            [
                ("piecewise", 5, 12, True, "capacity"),
                ("density", 4, 9, True, None),
                ("motion", 5, 12, True, None),
                ("optimisation", 6, 14, True, None),
                ("piecewise", 4, 9, True, "excess"),
                ("binomial", 6, 14, True, None),
                ("periodic", 4, 9, True, None),
                ("inverse", 5, 11, False, None),
                ("piecewise", 6, 14, True, "reserve"),
                ("composition", 5, 12, True, None),
            ]
        )
    ]
    choices = [
        choice(t, 70 + 2 * i + j, j == 1 or t == "graph")
        for i, t in enumerate(TOPICS)
        for j in (0, 1)
    ]
    short = [
        plan("E1", topic, 3, 7, i % 2 == 0, 20 + i)
        for i, topic in enumerate(
            ["rational", "inverse", "periodic", "logarithm", "exponential", "tangent"]
        )
    ]
    return {"E1": short, "A": choices, "B": longs}


def batch(dest):
    dest.mkdir(parents=True, exist_ok=True)
    items_by_form = drafts()
    for kind, items in items_by_form.items():
        for role, raw in zip(("student", "teacher"), verify(items), strict=True):
            (dest / f"{kind}-{role}.pdf").write_bytes(raw)
    blind = dest / "student-only"
    blind.mkdir(exist_ok=True)
    for i, q in enumerate(items_by_form["B"]):
        (blind / f"{i + 1:02}.pdf").write_bytes(issue(q)[0])


def visible_budget(data, req):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        text = " ".join(" ".join(p.get_text().split()) for p in doc)
        if "DEVELOPMENT DRAFT" in text:
            marks = (
                [int(v) for v in re.findall(r"\[(\d+)\]", text)]
                if req["form"] != "A"
                else list(map(int, re.findall(r"(\d+) mark", text)))
            )
            graph = any(len(p.get_drawings()) > 2 for p in doc)
            name = {"A": "SECTION A", "B": "SECTION B", "E1": "EXAM 1"}[req["form"]]
        else:
            if req["form"] == "A":
                return False
            marks = list(map(int, re.findall(r"\[(\d+) marks?\]", text)))
            graph = "Figure 1" in text
            name = {"B": "Exam 2 / B", "E1": "Exam 1"}[req["form"]]
        return (
            name in text
            and len(marks) == req["parts"]
            and sum(marks) == req["marks"]
            and graph == req["figure"]
        )


def challenge():
    raw = (ROOT / "docs/pie/reports/ORACLE-V-internal.json").read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != "a9f4c54406b2cd65bbf232518c3e1c4947421249587c39562e5f937827df55ef":
        raise ValueError("Changed challenge")
    results = []
    for n, req in enumerate(json.loads(raw), 1):
        entry = {
            "id": n,
            "form": req["form"],
            "generated": False,
            "local_math": "NOT RUN",
            "requirement": "NOT RUN",
            "originality": "BLOCKED",
            "pdf": "NOT RUN",
            "status": "ABSTAIN",
        }
        try:
            item = plan(**req)
            entry.update(generated=True, requirement="PLANNED")
            student, _ = issue(item)
            with pymupdf.open(stream=student, filetype="pdf") as d:
                pixels = sha256()
                for page in d:
                    pixels.update(page.get_pixmap(colorspace=pymupdf.csGRAY).samples)
                entry["grey_sha256"] = pixels.hexdigest()
            budget_ok = visible_budget(student, req)
            entry["requirement"] = (
                "FORM / PARTS / MARKS / FIGURE" if budget_ok else "MISMATCH"
            )
            entry["teaching_intent"] = "UNREVIEWED"
            entry.update(
                local_math="LOCAL MATCH",
                pdf="LOCAL MATCH",
                status="LOCAL MATCH" if budget_ok else "FAILED",
            )
        except (
            ValueError,
            ArithmeticError,
            AssertionError,
            TypeError,
            IndexError,
            KeyError,
        ) as e:
            entry["reason"] = str(e)
            if entry["generated"]:
                entry.update(status="FAILED", pdf="FAILED")
        results.append(entry)
    counts = {
        form: Counter(r["status"] for r in results if r["form"] == form)
        for form in ("E1", "A", "B")
    }
    return {
        "protocol": "internal development / printed keys and budget only",
        "digest": digest,
        "forms": counts,
        "distinct_grey_editions": len(
            {r["grey_sha256"] for r in results if "grey_sha256" in r}
        ),
        "external": "NOT RUN",
        "rows": results,
    }


if __name__ == "__main__":
    if sys.argv[1] == "challenge":
        print(json.dumps(challenge(), indent=2))
    else:
        batch(Path(sys.argv[1]))
