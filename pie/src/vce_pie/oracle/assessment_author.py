"""Teacher-side assessment workflow. Never import this module in an independent solver."""

import json
import re
import subprocess
import unicodedata
from functools import lru_cache

import pymupdf

from .contrast import make
from .exam_learning import GATE, VERSION, authorised
from .logos import learn
from .print_review import require
from .singularity_book import Budget, build


@lru_cache(maxsize=1)
def _learn():
    votes, stats = learn(authorised())
    require(len(votes) == 1 and stats["ink_accepted"] >= 2, "unconfirmed evidence")
    return next(iter(votes)).audit()


def rules_for_author():
    status = json.loads(
        subprocess.check_output([str(GATE), "ATHENA", "status"], timeout=60)
    )
    require(
        status
        == {
            "role": "ATHENA",
            "version": VERSION,
            "available": 36,
            "verified_bytes": None,
        },
        "gateway mismatch",
    )
    if _learn.cache_info().currsize:
        authorised()
    return _learn()


def printed_check(data):
    """Read only printed table data. Product expansion and counting use no learned factors."""
    from fractions import Fraction

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        lines = [
            unicodedata.normalize("NFKC", p.get_text()).replace("−", "-") for p in doc
        ]
    pages = [t for t in lines if "Case\nu\na\nv\nb" in t]
    require(len(pages) == 1, "case table missing")
    page = pages[0]
    raw = page.split("Case\nu\na\nv\nb")[1]
    rows = re.findall(r"\n([A-D])\n(-?\d+)\n(-?\d+)\n(-?\d+)\n(-?\d+)", raw)
    require(2 <= len(rows) <= 4, "case count")
    out = []
    for label, *vals in rows:
        require(label == "ABCD"[len(out)], "case order")
        u, a, v, b = map(int, vals)
        if "gradient" in page:

            def h(x, u=u, a=a, v=v, b=b):
                return (u + a * x) * (v + b * x)

            result = Fraction(h(1) - h(-1), 2)
        elif "runner" in page:
            result = Fraction(u, u + v)
        else:
            raise ValueError("unknown case")
        out.append(str(result))
    return out


def generate(budget, topic, rules):
    extra = ()
    if topic != "none":
        q, detail = make(topic, rules, budget.seed)
        extra = (("reasoning", "contrast", q),)
    from dataclasses import replace

    # Student-vector replay, XIII level/offset, XIV and XV balanced/calculus.
    prior = (
        (1, 0, 1, 2, 1, 0, 1, 2),
        (1, 0, 1, 2, 1, 0, 1, 3),
        (1, 2, 1, 2, 1, 0, 1, 3),
        (2, 0, 2, 4, 2, 1, 2, 3),
    )
    budget = replace(
        budget, excluded_curves=tuple(sorted(set(prior + budget.excluded_curves)))
    )
    books, trace = build(budget, rules, additions=extra)
    if extra:
        require(
            printed_check(books["student"][1]) == detail["answers"], "case mismatch"
        )
        trace["contrast"] = detail
    return books, trace


def teacher(payload):
    if payload.get("mode") == "written":
        from .written_exam import written_exam

        if (
            set(payload) != {"mode", "seed", "domain", "answer", "decision"}
            or not re.fullmatch("[0-9]{1,4}", payload["seed"])
            or payload["domain"] not in ("rates", "proportions")
            or any(payload[k] not in ("0", "1") for k in ("answer", "decision"))
        ):
            raise ValueError("请提供两个评分示例。")
        try:
            rules = rules_for_author()
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
            raise ValueError("教学证据未获确认，已停止。") from exc
        try:
            return written_exam(
                rules,
                int(payload["seed"]),
                payload["domain"],
                int(payload["answer"]),
                int(payload["decision"]),
            )
        except ValueError as exc:
            raise ValueError("此版本没有通过数学或出版检查，请更换版本。") from exc
    if (
        set(payload) != {"marks", "seed", "topic", "focus", "frame", "visuals", "mode"}
        or payload["mode"] != "assessment"
    ):
        raise ValueError("请检查测验设置。")
    if (
        payload["topic"] not in ("gradient", "conditional", "none")
        or payload["frame"] not in ("yes", "no")
        or payload["visuals"] not in ("1", "2")
        or payload["focus"] not in ("calculus", "probability", "balanced")
        or not re.fullmatch(r"[0-9]{1,4}", payload["seed"])
        or not re.fullmatch("([23][0-9]|40)", payload["marks"])
    ):
        raise ValueError("请选择 20 至 40 分、1 至 2 道读图题及有效版本。")
    budget = Budget(
        int(payload["marks"]),
        int(payload["visuals"]),
        int(payload["seed"]),
        payload["frame"] == "yes",
        payload["focus"],
    )
    try:
        rules = rules_for_author()
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
        raise ValueError("授权证据不可用，已停止生成。") from exc
    try:
        books, trace = generate(budget, payload["topic"], rules)
    except ValueError as exc:
        raise ValueError(
            "未找到满足要求并通过回读的测验。请调整分值、版本或题目要求。"
        ) from exc
    return books, trace
