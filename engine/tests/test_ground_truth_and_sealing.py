"""Tests for GroundTruthParser and SealedEvaluationEngine."""

from __future__ import annotations

import os

from mie.data.schemas import (
    CanonicalQuestion,
    DatasetSplit,
    OriginType,
    Provenance,
    QuestionType,
    Subject,
    SubPart,
)
from mie.ground_truth import (
    GroundTruthPaper,
    GroundTruthQuestion,
    SealedEvaluationEngine,
    parse_groundtruth_file,
)


def test_parse_real_validation_groundtruth():
    val_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "tests", "groundtruth", "validation.txt"))
    papers = parse_groundtruth_file(val_path, split_set=DatasetSplit.VAL)
    assert len(papers) == 20
    assert sum(len(p.questions) for p in papers) == 336
    assert all(p.review_status == "unreviewed_ai" for p in papers)


def test_sealed_evaluator_suppresses_item_details():
    gt = [
        GroundTruthPaper(
            paper_rel="blind/paper1.pdf",
            subject=Subject.MATHEMATICAL_METHODS,
            total_marks=5,
            parts_completeness="complete",
            split_set=DatasetSplit.BLIND_EXTERNAL_SEALED,
            questions=[
                GroundTruthQuestion(section="-", question_number="1", marks=5),
            ],
        )
    ]
    preds = {
        "blind/paper1.pdf": [
            CanonicalQuestion(
                source_id="pred-1",
                subject=Subject.MATHEMATICAL_METHODS,
                topic="Calculus: differentiation",
                question_type=QuestionType.SHORT_ANSWER,
                marks=5,
                stem="Test",
                parts=[SubPart(label="a", text="x", marks=5)],
                provenance=Provenance(origin_type=OriginType.EXAM_PARSED),
                legacy_passthrough={"section": "-", "question_number": "1"},
            )
        ]
    }
    engine = SealedEvaluationEngine()
    rep = engine.evaluate(gt, preds, DatasetSplit.BLIND_EXTERNAL_SEALED)
    assert rep.sealed is True
    assert rep.question_f1 == 1.0
    assert rep.mark_accuracy == 1.0
    assert rep.paper_total_match_rate == 1.0
    assert "suppressed" in rep.notes[0]
