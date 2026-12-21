"""Internal test assembly from intervention certificates, without a fixed item bank."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, product
from random import Random

from .assessment import pool, sets
from .discovery import draws


@dataclass(frozen=True)
class Intent:
    cases: int = 3
    transfer: bool = True
    plots: int = 1
    motion: bool = False
    density: bool = False
    marks: int | None = None
    minutes: int | None = None


def interpret(text):
    clauses = re.split("[，,；。]", text.strip().removesuffix("。"))
    if clauses[0] not in (
        "设计一份信息充分性测验",
        "让学生区分个例和普遍规律",
        "考查哪些条件足够",
        "让学生找出最少测量条件",
    ):
        raise ValueError("请完整说明测验目标。")
    args = {}

    def set_once(k, v):
        if k in args and args[k] != v:
            raise ValueError("要求互相冲突。")
        args[k] = v

    for c in clauses[1:]:
        c = c.strip()
        if c == "跨主题":
            set_once("transfer", True)
        elif c == "不限定学科跨度":
            set_once("transfer", False)
        elif c == "包含运动":
            set_once("motion", True)
        elif c == "包含概率密度":
            set_once("density", True)
        elif c in ("无图", "一题读图", "两题读图"):
            set_once("plots", ("无图", "一题读图", "两题读图").index(c))
        elif re.fullmatch(r"[123]道判断题", c):
            set_once("cases", int(c[0]))
        elif re.fullmatch(r"[1-9]\d?分钟", c):
            set_once("minutes", int(c[:-2]))
        elif re.fullmatch(r"[1-9]\d?分", c):
            set_once("marks", int(c[:-1]))
        else:
            raise ValueError("没有解析的限制 " + c)
    if "plots" not in args:
        args["plots"] = max(
            1, int(args.get("motion", False)) + int(args.get("density", False))
        )
    if args.get("cases") == 1 and "transfer" not in args:
        args["transfer"] = False
    return Intent(**args)


def visual_options(intent):
    variants = []
    for chosen in combinations(("motion", "density"), intent.plots):
        if (
            intent.motion
            and "motion" not in chosen
            or intent.density
            and "density" not in chosen
        ):
            continue
        marks = intent.cases * 7 + sum(13 if t == "motion" else 12 for t in chosen)
        # Planning allowance only, no empirical duration calibration.
        minutes = (3 * marks + 1) // 2 + 2 * len(chosen)
        if (
            intent.marks is not None
            and intent.marks != marks
            or intent.minutes is not None
            and minutes > intent.minutes
        ):
            continue
        variants.append((chosen, marks, minutes))
    if not variants:
        raise ValueError(
            "图像、分值或时间不相容。判断题每道 7 分，运动 13 分，密度 12 分。时间按每分 1.5 分钟向上取整，每图加 2 分钟。"
        )
    return variants


def gaps(cases, intent):
    missing = []
    if len(cases) != intent.cases:
        missing.append("length")
    if intent.transfer and len({c.family for c in cases}) < 2:
        missing.append("transfer")
    if not any(c.status == "exception" for c in cases):
        missing.append("conditional")
    if intent.cases >= 2 and not any(c.status == "open" for c in cases):
        missing.append("counterexample")
    if intent.cases >= 3 and not any(c.status == "law" for c in cases):
        missing.append("universal")
    if len({c.identity(False) for c in cases}) != len(cases):
        missing.append("repeat")
    if len({c.labels for c in cases}) != len(cases):
        missing.append("duplicate")
    return missing


@lru_cache(maxsize=128)
def twin(q):
    if q.status != "exception":
        raise ValueError("Requires local success without universal guarantee")
    s = draws(q.size, 2, True)
    columns = [s.values[s.labels.index(k)] for k in q.labels]
    groups = defaultdict(list)
    for i, value in enumerate(columns[-1]):
        key = tuple(str(Fraction(columns[k][i], s.denominator)) for k in sets(q.pair))
        groups[key].append(value)
    alternatives = [
        v
        for v, targets in groups.items()
        if len(set(targets)) > 1 and len(targets) <= 5
    ]
    if not alternatives:
        raise ValueError("No counterfactual within the publication limit")
    return replace(q, data=min(alternatives, key=lambda k: len(groups[k])), answer="?")


@lru_cache(maxsize=128)
def controls(q):
    """Keep reported readings fixed. Prefer changing the target alone."""
    from .assessment import conflicts

    if q.status != "exception" or q.family != "cards":
        raise ValueError("Expected an exceptional card item")
    s = draws(q.size, 2, True)

    def col(k):
        return s.values[s.labels.index(k)]

    matching = [
        i
        for i in range(len(col(q.labels[0])))
        if all(
            Fraction(col(q.labels[j])[i], s.denominator) == Fraction(v)
            for j, v in zip(sets(q.pair), q.data, strict=True)
        )
    ]
    free = sets(7 ^ q.pair)[0]
    found = []
    for spare in dict.fromkeys((q.labels[free], *s.labels)):
        readings = list(q.labels[:3])
        readings[free] = spare
        for target in s.labels:
            if (
                len({col(k) for k in (*readings, target)}) < 4
                or len({col(target)[i] for i in matching}) < 2
            ):
                continue
            profile = conflicts([col(k) for k in (*readings, target)])
            if profile[7]:
                candidate = replace(
                    q, labels=(*readings, target), universal=profile, answer="?"
                )
                if all(c.identity(False) != candidate.identity(False) for c in found):
                    found.append(candidate)
    return tuple(found)


@lru_cache(maxsize=8)
def bridge(seed):
    """Find a rank-two measurement plane with three distinct bases for transfer."""
    import sympy as sp

    from .assessment import Case, rank_profile
    from .genesis import POOL, label, row

    rng = Random(seed)
    ops = list(POOL)
    rng.shuffle(ops)
    matrix = {p: row(2, p) for p in ops}
    for a, b in combinations(ops, 2):
        normal = matrix[a].cross(matrix[b])
        if not any(normal):
            continue
        plane = [p for p in ops if matrix[p].dot(normal) == 0]
        for four in combinations(plane, 4):
            rows = [matrix[p] for p in four]
            if any(not any(v.cross(w)) for v, w in combinations(rows, 2)):
                continue
            coeff = sp.Matrix(rng.sample([-3, -2, -1, 1, 2, 3], 3))
            values = [str((v * coeff)[0]) for v in rows]
            if len(set(values)) == 4:
                return Case(
                    "curve",
                    2,
                    tuple(map(label, four)),
                    3,
                    tuple(values[:2]),
                    values[3],
                    rank_profile(rows),
                )
    return None


def plan(intent, seed):
    if intent.cases not in (1, 2, 3) or intent.plots not in (0, 1, 2):
        raise ValueError("超出组卷范围")
    options = visual_options(intent)
    rng = Random(seed)
    rows = list(pool(seed))
    if intent.cases >= 2:
        rows.extend(
            c
            for q in tuple(rows)
            if q.status == "exception"
            for c in controls(q)
            if c not in rows
        )
    if intent.cases == 3 and bridge(seed):
        rows.append(bridge(seed))
    rng.shuffle(rows)
    # Enumerate only groups with the required claim polarity.
    roles = ("exception", "open", "law")[: intent.cases]
    buckets = [[q for q in rows if q.status == role] for role in roles]
    best = None
    for group in product(*buckets):
        if gaps(group, intent):
            continue
        # Reward an exact numerical control before optimising proof diversity.
        matched = len(group) > 1 and group[1] in controls(group[0])
        score = (
            matched,
            matched and group[0].labels[:3] == group[1].labels[:3],
            len({q.pair for q in group}),
            len({len(q.minimal) for q in group}),
            -sum(q.size for q in group),
        )
        if best is None or score > best[0]:
            best = score, group
    if not best:
        raise ValueError("本次搜索没有同时满足迁移、正反证据和结构去重，请调整约束。")
    cases = list(best[1])
    rng.shuffle(cases)
    selected = min(options, key=lambda v: v[2])
    return cases, *selected


def feedback(r, chosen):
    name = "".join(sorted(chosen.upper().strip()))
    if not re.fullmatch("A?B?C?", name):
        raise ValueError("仅填写不重复的 A、B、C，空白表示不选。")
    if name not in r["sufficient"]:
        _group, v = next((g, w) for g, w in r["maximal"].items() if set(name) <= set(g))

        def desc(e):
            return "(" + ", ".join(map(str, e[0])) + ")"

        rep = "卡片数量" if r["domain"] == "cards" else "按 1、(x−1)、(x−1)² 排列的系数"
        return (
            "请逐项比较所选读数。"
            + rep
            + " "
            + desc(v[0])
            + " 与 "
            + desc(v[1])
            + " 在所选读数上一致，T 分别为 "
            + v[0][1]
            + " 和 "
            + v[1][1]
            + "。哪项新信息可以区分它们？"
        )
    if name not in r["minimal"]:
        remove = next(k for k in name if name.replace(k, "") in r["sufficient"])
        return "这些读数足够。试着删去 " + remove + "，重新论证是否仍有保证。"
    return "这是一个最小充分集合。请分别证明它足够，以及少任一项时为什么不够。仅凭选择无法判断理解程度。"
