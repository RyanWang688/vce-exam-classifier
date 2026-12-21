"""Parser for tests/groundtruth/validation.txt format into validated GroundTruthPaper objects."""

from __future__ import annotations

import re

from mie.data.schemas import DatasetSplit
from mie.data.taxonomy import normalize_subject
from mie.ground_truth.models import GroundTruthPaper, GroundTruthQuestion, GroundTruthSubPart


def _parse_parts(raw: str) -> list[GroundTruthSubPart]:
    out: list[GroundTruthSubPart] = []
    for item in raw.split(","):
        tok = item.strip()
        if not tok:
            continue
        m = re.match(r"^([^\s]+)\s+(\d+|\?)$", tok)
        if m:
            lbl, mk = m.group(1), m.group(2)
            out.append(GroundTruthSubPart(label=lbl, marks=None if mk == "?" else int(mk)))
    return out


def parse_groundtruth_file(
    path: str,
    split_set: DatasetSplit = DatasetSplit.VAL,
) -> list[GroundTruthPaper]:
    """Parse structured ground-truth files without depending on classifier outputs."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    papers: list[GroundTruthPaper] = []
    cur: dict | None = None
    annotator = "unknown"
    review_status = "unreviewed_ai"

    def flush() -> None:
        if not cur:
            return
        papers.append(
            GroundTruthPaper(
                paper_rel=cur["paper_rel"],
                subject=normalize_subject(cur.get("subject")),
                exam_number=cur.get("exam"),
                total_marks=cur.get("total", 0),
                parts_completeness=cur.get("parts", "partial"),
                evidence_source=cur.get("source", ""),
                annotator=annotator,
                review_status=review_status,  # type: ignore[arg-type]
                split_set=split_set,
                questions=cur["questions"],
            )
        )

    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("## "):
            flush()
            cur = {"paper_rel": s[3:].strip(), "questions": []}
            continue
        if s.startswith("#"):
            if "未经老师复核" in s:
                review_status = "unreviewed_ai"
            if "标注人：" in s:
                annotator = s.split("标注人：", 1)[1].strip()
            continue
        if cur is None:
            continue
        if s.startswith("subject:"):
            for part in s.split(";"):
                if ":" not in part:
                    continue
                k, v = [x.strip() for x in part.split(":", 1)]
                if k == "subject":
                    cur["subject"] = v
                elif k == "exam" and v.isdigit():
                    cur["exam"] = int(v)
                elif k == "total" and v.isdigit():
                    cur["total"] = int(v)
            continue
        if s.startswith("source:"):
            for part in s.split(";"):
                if ":" not in part:
                    continue
                k, v = [x.strip() for x in part.split(":", 1)]
                if k == "source":
                    cur["source"] = v
                elif k == "parts" and v in ("complete", "partial"):
                    cur["parts"] = v
            continue

        # Question line: e.g. "A1-20: 1" or "B3: 12 [a 1, b 2]" or "-5: 3"
        m = re.match(r"^([A-Z\-])(\d+)(?:-(\d+))?\s*:\s*(\d+)(?:\s*\[(.*)\])?$", s)
        if m:
            sec = m.group(1)
            start_n = int(m.group(2))
            end_n = int(m.group(3)) if m.group(3) else start_n
            marks = int(m.group(4))
            parts = _parse_parts(m.group(5)) if m.group(5) else []
            for qn in range(start_n, end_n + 1):
                cur["questions"].append(
                    GroundTruthQuestion(
                        section=sec,
                        question_number=str(qn),
                        marks=marks,
                        sub_parts=parts if start_n == end_n else [],
                    )
                )

    flush()
    return papers
