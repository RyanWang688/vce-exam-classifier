"""Create the private, pre-implementation combination-demand holdout."""

import argparse
import hashlib
import json
import secrets
from pathlib import Path

FORMS = ("Exam 1", "Exam 2 / A", "Exam 2 / B")
FAMILIES = ("polynomial", "exponential", "binomial", "periodic")
PRIORITIES = ("value", "gradient", "threshold", "accumulation", "expectation", "shape")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private", type=Path)
    parser.add_argument("commitment", type=Path)
    args = parser.parse_args()
    target = args.private.resolve()
    if (
        any((p / ".git").exists() for p in target.parents)
        or target.exists()
        or args.commitment.exists()
    ):
        raise ValueError("The unseen request set must be created once outside Git.")
    rng = secrets.SystemRandom()
    rows = []
    for form in FORMS:
        generated = set()
        while len(generated) < 10:
            family = rng.choice(FAMILIES)
            priority = rng.choice(PRIORITIES)
            figure = rng.choice((True, False))
            if form == "Exam 2 / A":
                parts, marks = 1, 1
            elif form == "Exam 1":
                parts, marks = rng.choice(((2, 4), (3, 6), (4, 8)))
            else:
                parts, marks = rng.choice(((4, 9), (5, 12), (5, 13)))
            generated.add((family, priority, figure, parts, marks))
        for j, (family, priority, figure, parts, marks) in enumerate(
            sorted(generated), 1
        ):
            rows.append(
                {
                    "mode": form,
                    "family": family,
                    "priority": priority,
                    "figure": figure,
                    "parts": parts,
                    "marks": marks,
                    "seed": rng.randrange(1000, 1000000000),
                    "id": f"{FORMS.index(form) + 1}-{j:02}",
                }
            )
    digest = write_private(target, rows)
    doc = {
        "protocol": "oracle-iv-combination-holdout/v1",
        "sha256": digest,
        "rows": len(rows),
        "per_form": dict.fromkeys(FORMS, 10),
        "state": "SEALED UNTIL PLANNER COMMIT",
    }
    args.commitment.write_text(
        json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(doc, indent=2))


def write_private(target, rows):
    target.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    with target.open("xb") as stream:
        stream.write(content)
    return hashlib.sha256(content).hexdigest()


if __name__ == "__main__":
    main()
