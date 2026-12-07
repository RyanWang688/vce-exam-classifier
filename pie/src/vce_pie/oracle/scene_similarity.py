"""Bounded originality screens for generated geometry and authorised Dev text."""

from fractions import Fraction as Q
from functools import reduce
from itertools import combinations
from math import gcd

from .compare import score, shingles
from .scene import Plane
from .scene_examples import CONTEXT
from .scene_tasks import TASKS
from .visual import SCENE


def geometry(scene):
    """Preserve relative time, height, axis crossings and open boundaries."""
    if isinstance(scene, Plane):
        points = tuple(p for line in scene.series for p in line.points)
        lo, hi = min(x for x, _ in points), max(x for x, _ in points)
        scale = max(abs(y) for _, y in points) or 1
        return (
            "plane",
            tuple(
                (
                    tuple((Q(x - lo, hi - lo), Q(y, scale)) for x, y in line.points),
                    line.open_ends,
                )
                for line in scene.series
            ),
            tuple(Q(x - lo, hi - lo) for x in scene.shade) if scene.shade else (),
        )
    flat = tuple(n for row in scene.cells for n in row)
    common = reduce(gcd, flat) or 1
    return "table", tuple(n // common for n in flat)


def screen_examples(examples, corpus=None):
    layouts = {e.code: geometry(e.scene) for e in examples}
    paths = {e.code: TASKS[e.task].operations for e in examples}
    conditions = {
        e.code: (
            TASKS[e.task].units,
            layouts[e.code][0],
            len(e.scene.series) if isinstance(e.scene, Plane) else len(e.scene.cells),
            bool(e.scene.shade) if isinstance(e.scene, Plane) else False,
        )
        for e in examples
    }
    contexts = {e.code: CONTEXT[e.task].measured for e in examples if e.task in CONTEXT}

    def collisions(records):
        return [(a, b) for a, b in combinations(records, 2) if records[a] == records[b]]

    old = SCENE.points
    lo, hi = old[0][0], old[-1][0]
    scale = max(abs(y) for _, y in old)
    original_flow = tuple((Q(x - lo, hi - lo), Q(y, scale)) for x, y in old)
    result = {
        "normalised_geometry_collisions": collisions(layouts),
        "same_task_path_collisions": collisions(paths),
        "coarse_condition_collisions": collisions(conditions),
        "context_object_collisions": collisions(contexts),
        "unique_normalised_geometries": len(set(layouts.values())),
        "matches_ORACLE_P1_flow_shape": [
            k
            for k, v in layouts.items()
            if v[0] == "plane" and v[1][0][0] == original_flow
        ],
        "pilot_table_shape_comparable": False,
        "historical_geometry_and_reasoning_path": "NOT RUN",
        "teacher_authenticity": "BLOCKED",
    }
    if corpus is None:
        return result
    targets = {k: shingles(task.question, 3) for k, task in TASKS.items()}
    best = dict.fromkeys(targets, 0.0)
    exact = dict.fromkeys(targets, 0)
    count = 0
    for paper in corpus.allowed.values():
        for question in corpus.open_paper(paper)["questions"]:
            texts = (
                question.get("text") or "",
                *(part.get("text") or "" for part in question.get("sub_parts") or []),
            )
            actual = shingles("\n".join(texts), 3)
            count += 1
            for key, target in targets.items():
                best[key] = max(best[key], score(actual, target))
                exact[key] += actual == target
    result.update(
        dev_questions=count,
        max_shingle_jaccard_by_task=best,
        exact_shingle_matches_by_task=exact,
    )
    return result
