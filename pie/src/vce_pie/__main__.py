import argparse
import json
from collections import Counter
from dataclasses import asdict

from .core import methods


def render_review(questions):
    from .math_gateway import review

    outcomes = [(question, review(question)) for question in questions]
    counts = Counter(evidence.state for _, evidence in outcomes)
    print("# Mathematical Methods · original Athena development questions\n")
    print("Production HOLD. Difficulty estimates and rubrics await teacher review.\n")
    print(f"Requests: {len(outcomes)}. Constructed: {len(outcomes)}. "
          f"Independently solved: {sum(e.independent_answer is not None for _, e in outcomes)}. "
          f"Math verified: {counts['MATH_VERIFIED']}. Rejected: {counts['REJECTED']}. "
          f"Abstained: {counts['DRAFT'] + counts['SOLVED']}.\n")
    for question, evidence in outcomes:
        intent = question.intent
        difficulty = intent.difficulty
        print(f"## {question.id} · {intent.target_skill} · level {difficulty.level} · {evidence.state}\n")
        print(question.stem)
        print(f"\n**Learning objective** — {intent.objective}")
        print(f"\n**Demand estimate** — procedural {difficulty.procedural}/10, "
              f"conceptual {difficulty.conceptual}/10. {difficulty.rationale}")
        print(f"\n**Worked solution and marking criteria** ({intent.marks} marks)\n")
        for index, (step, criterion) in enumerate(zip(question.solution, intent.rubric, strict=True), 1):
            print(f"{index}. {step} ({criterion.marks} mark)")
        print(f"\n**Independent recomputation** — `{evidence.independent_answer}`. "
              f"{evidence.verdict}. {evidence.detail}")
        print(f"\n**Likely misconception to probe** — {intent.misconception}.\n")


def main():
    parser = argparse.ArgumentParser(description="Inspect or review the Mathematical Methods development slice")
    parser.add_argument("--skill", help="Filter by a curriculum skill ID")
    parser.add_argument("--review-batch", action="store_true", help="Review original questions with local MIE")
    parser.add_argument("--level", type=int, choices=range(1, 11), help="Filter the review by provisional level")
    args = parser.parse_args()
    curriculum = methods()
    try:
        skill = curriculum.skill(args.skill) if args.skill else None
        if args.review_batch:
            from .questions import development_batch

            selected = tuple(
                q for q in development_batch()
                if (not skill or q.intent.target_skill == skill.id)
                and (args.level is None or q.intent.difficulty.level == args.level)
            )
            if not selected:
                parser.error("No question designs match the requested skill and level.")
            render_review(selected)
            return
        if args.level is not None:
            parser.error("--level requires --review-batch.")
    except (ValueError, ImportError) as exc:
        parser.error(str(exc))
    result = {"skill": asdict(skill), "path": curriculum.learning_path(skill.id)} if skill else asdict(curriculum)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
