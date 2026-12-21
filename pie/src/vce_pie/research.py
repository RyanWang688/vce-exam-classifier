"""Run P-III construction, review, evidence and examination entry points."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import random
import sys

from .adaptive import distractors, mechanism_seeds
from .adversarial import A1
from .cognitive import CognitiveDemandEvaluator, PROGRESSIONS, SolutionGraph
from .construction import FAMILIES, QuestionSpecification, construct, research_cohort
from .curriculum import research_graph
from .examination import AREA_NAMES, AREAS, assemble, exercise_criteria, structure_family
from .quality import review_student_copy
from .questions import development_batch
from .student_solver import solve_visible


def models():
    return {f.task: f for f in FAMILIES}


def review_metrics():
    graph = research_graph()
    question_stats = Counter()
    demand = Counter()
    mechanism_ids = set()
    wrong_paths = 0
    failure_reasons = Counter()
    for index, family in enumerate(FAMILIES):
        for seed in range(4*index, 4*index+4):
            question_stats["requests"] += 1
            try:
                item = construct(QuestionSpecification(family.objective, seed, family.skills, family.id), graph)
            except (ValueError, ArithmeticError) as exc:
                question_stats["construction_failed"] += 1
                failure_reasons[str(exc)] += 1
                continue
            question_stats["constructed"] += 1
            review = review_student_copy(item, item.student_text)
            question_stats["understood"] += int(review.understood)
            question_stats["solved"] += int(review.solution is not None)
            question_stats[review.state] += 1
            if review.state != "MATH_VERIFIED":
                failure_reasons[review.reason] += 1
            if review.solution:
                demand[CognitiveDemandEvaluator().evaluate(review.solution).level] += 1
                wrong = distractors(review.solution)
                wrong_paths += len(wrong)
                mechanism_ids.update(path.mechanism.id for path in wrong)
    by_task = models()
    challenges = Counter()
    for sample in A1:
        f = by_task[sample.task]
        item = construct(QuestionSpecification(f.objective, sample.seed, family=f.id), graph)
        state = review_student_copy(item, sample.apply(item.student_text)).state
        challenges[state] += 1
        challenges[f"{sample.category}/{state}"] += 1

    legacy = {q.intent.target_skill for q in development_batch()}
    current = {f.objective for f in FAMILIES}
    requested = current | legacy
    constrained = [f for f in FAMILIES if f.skills]
    unconstrained_matches = constrained_matches = 0
    for family in constrained:
        item = construct(QuestionSpecification(family.objective, 0), graph)
        unconstrained_matches += set(family.skills) <= set(item.family.skills)
        selected = construct(QuestionSpecification(family.objective, 0, family.skills), graph)
        constrained_matches += set(family.skills) <= set(selected.family.skills)
    return {
        "batch": dict(question_stats),
        "failure_reasons": dict(failure_reasons),
        "adversarial_A1": dict(challenges),
        "curriculum_skills": len(graph.skills),
        "curriculum_relationships": len(graph.relationships),
        "official_locators": sum(map(len, graph.source_index["groups"].values())),
        "legacy_targets": len(legacy),
        "new_targets": len(current),
        "union_requests": len(requested),
        "operation_construction_pairs": len(FAMILIES),
        "structural_classes": len({structure_family(f.task) for f in FAMILIES}),
        "constrained_requests": len(constrained),
        "objective_only_constraint_matches": unconstrained_matches,
        "graph_constraint_matches": constrained_matches,
        "provisional_demand_levels": dict(demand),
        "mechanism_seeds": len(mechanism_seeds()),
        "active_mechanisms": len(mechanism_ids),
        "non_equivalent_wrong_paths": wrong_paths,
        "production_delivered": 0,
    }


def fenced(text):
    return f"```text\n{text}\n```"


def explain(solution):
    for node in SolutionGraph.from_solution(solution).nodes:
        step = node.evidence
        lines = ", ".join(map(str, step.source_lines))
        print(f"- **{node.id}** · {step.explanation} Result `{step.result}`. Student lines {lines}.")


def describe(item):
    graph = research_graph()
    qid = f"PIII-{item.specification.seed:03}"
    skill = graph.skills[item.family.objective]
    print(f"## {qid}\n\n**Construction** · {item.family.id}.\n")
    print(fenced(item.student_text))
    print(f"\n**Learning goal** · {skill.objective} ({skill.source}).")
    if item.family.skills:
        print(f"\n**Combined skills** · {', '.join(item.family.skills)}.")
    verdict = review_student_copy(item, item.student_text)
    print(f"\n**Controlled student-copy verification** · {verdict.state}. {verdict.reason}")
    print(f"\n**Student copy SHA-256** · `{item.digest}`.")
    if verdict.solution:
        solution = verdict.solution
        demand = CognitiveDemandEvaluator().evaluate(solution)
        answers = "; ".join(map(str, solution.answers))
        print(f"\n**Independent answer** · `{answers}`.")
        print(f"\n**Provisional demand** · level {demand.level}, {demand.reasoning_depth} steps, "
              f"{demand.estimated_minutes[0]}–{demand.estimated_minutes[1]} minutes.\n")
        explain(solution)
        print("\n**Research marking criteria**\n")
        for row in exercise_criteria(verdict):
            print(f"- {row}")
        if wrong := distractors(solution):
            print("\n**Diagnosable response pattern**\n")
            for path in wrong:
                print(f"- `{'; '.join(map(str, path.answer))}` · {path.step} {path.mechanism.correction}")
    print()


def catalogue():
    print("# Athena P-III · Student-copy evidence catalogue\n")
    print("One development example per construction and task pair. Production HOLD.\n")
    for item in research_cohort():
        if item.specification.seed % 4 == 0:
            describe(item)
    print("## Frozen failure examples\n")
    by_task = models()
    for index in (0, 5, 10, 15, 20, 25):
        alteration = A1[index]
        f = by_task[alteration.task]
        item = construct(QuestionSpecification(f.objective, alteration.seed, family=f.id))
        edited = alteration.apply(item.student_text)
        verdict = review_student_copy(item, edited)
        print(f"### {alteration.category} · {verdict.state}\n")
        print(fenced(edited))
        print(f"\n{verdict.reason}\n")


def examination(view):
    exam = assemble()
    bp = exam.blueprint
    print(f"# Athena Methods research paper · {view.title()} copy\n")
    print("Original research prototype. External acceptance BLOCKED. Production HOLD.\n")
    print(f"Reading time {bp.reading_minutes} min. Writing time {bp.writing_minutes} min. "
          f"Total {bp.total} marks. Technology-free. Show your working.\n")
    for i, (item, minutes) in enumerate(zip(exam.items, exam.planned_minutes), 1):
        print(f"## Question {i} · {item.marks} marks\n")
        print(fenced(item.question.student_text))
        print()
        if view == "teacher":
            solution = item.review.solution
            print(f"**Curriculum** · {AREA_NAMES[item.area]}, {item.question.family.objective}.")
            print(f"\n**Demand estimate** · {item.demand.level}/10, plan {minutes} min. PROVISIONAL.")
            print(f"\n**Verification** · {item.review.state}, SHA-256 `{solution.evidence.digest}`.")
            print(f"\n**Answer** · `{'; '.join(map(str, solution.answers))}`.\n")
            explain(solution)
            print("\n**Marking**\n")
            for row in item.criteria:
                print(f"- {row}")
            print()
    if view == "teacher":
        print("## Blueprint and quality checks\n")
        for area, quota in zip(AREAS, bp.area_marks):
            print(f"- {AREA_NAMES[area]} · {quota} marks.")
        levels = Counter(q.demand.level for q in exam.items)
        print(f"- Provisional difficulty distribution · {dict(sorted(levels.items()))}.")
        print(f"- Planned writing allocation · {sum(exam.planned_minutes)} min, pending teacher timing.")
        for label, passed in exam.checks:
            print(f"- {label.capitalize()} · {'pass' if passed else 'fail'}.")
        print("- All items constructed locally. Historical or cross-corpus similarity has not been evaluated.")
        print("- Teaching and official examination suitability await external review.")


def blind_pack():
    first = [q for q in research_cohort() if q.specification.seed % 4 == 0]
    random.Random(20261207).shuffle(first)
    print("# Athena Methods · blinded teacher review form\n")
    print("For each item, record course fit, learning goal, mathematical clarity, difficulty 1–10, "
          "expected writing minutes and any ambiguity. Review each item independently.\n")
    for index, q in enumerate(first, 1):
        print(f"## Review item {index:02}\n")
        print(fenced(q.student_text))
        print("\nReviewer observations\n")


def progressions():
    first = {q.family.task: q for q in research_cohort() if q.specification.seed % 4 == 0}
    print("# Athena Methods · proposed cognitive progressions\n")
    print("Teacher calibration PROVISIONAL. Listed tasks are research anchors.\n")
    for objective, tasks in PROGRESSIONS:
        print(f"## {objective}\n")
        for task in tasks:
            item = first[task]
            score = CognitiveDemandEvaluator().evaluate(solve_visible(item.student_text))
            print(f"- {task} · [PIII-{item.specification.seed:03}](OPERATION_ATHENA_GENERATIVE_PEDAGOGICAL_REASONING_REPORT.md"
                  f"#piii-{item.specification.seed:03}), "
                  f"observed estimate {score.level}.")
        print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generator = commands.add_parser("generate")
    generator.add_argument("objective")
    generator.add_argument("--seed", type=int, default=0)
    generator.add_argument("--support", action="append", default=[])
    generator.add_argument("--family")
    generator.add_argument("--cognitive-target", action="append", default=[])
    student = commands.add_parser("solve")
    student.add_argument("path", type=Path, nargs="?")
    exam = commands.add_parser("exam")
    exam.add_argument("view", choices=("student", "teacher"))
    for name in ("catalogue", "metrics", "blind-pack", "progressions"):
        commands.add_parser(name)
    args = parser.parse_args()
    try:
        if args.command == "generate":
            describe(construct(QuestionSpecification(
                args.objective, args.seed, tuple(args.support), args.family, tuple(args.cognitive_target),
            )))
        elif args.command == "solve":
            text = args.path.read_text(encoding="utf-8") if args.path else sys.stdin.read()
            solution = solve_visible(text.removesuffix("\n"))
            print(json.dumps({"answers": list(map(str, solution.answers)),
                              "evidence": asdict(solution.evidence),
                              "steps": [asdict(s) for s in solution.steps]}, indent=2))
        elif args.command == "exam":
            examination(args.view)
        elif args.command == "metrics":
            print(json.dumps(review_metrics(), indent=2))
        elif args.command == "blind-pack":
            blind_pack()
        elif args.command == "progressions":
            progressions()
        else:
            catalogue()
    except (ValueError, ArithmeticError, ImportError) as exc:
        parser.exit(2, f"BLOCKED: {exc}\n")


if __name__ == "__main__":
    main()
