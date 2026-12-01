"""Sealed blind-test evaluation engine emitting aggregate metrics without leaking item details."""

from __future__ import annotations

from pydantic import Field

from mie.data.schemas import SEALED_SPLITS, CanonicalQuestion, DatasetSplit, StrictModel
from mie.ground_truth.models import GroundTruthPaper


class SealedEvaluationReport(StrictModel):
    split_set: DatasetSplit
    sealed: bool
    papers_evaluated: int
    total_gt_questions: int
    total_pred_questions: int
    matched_questions: int
    question_precision: float
    question_recall: float
    question_f1: float
    mark_accuracy: float
    paper_total_match_rate: float
    subpart_count_accuracy: float
    notes: list[str] = Field(default_factory=list)


class SealedEvaluationEngine:
    """Evaluates predicted question structures against independent GroundTruthPaper specs.

    For sealed splits (`holdout_sealed`, `blind_external_sealed`), item-level failure details
    are strictly suppressed so optimization loops cannot overfit blind test cases.
    """

    def evaluate(
        self,
        ground_truth: list[GroundTruthPaper],
        predictions_by_paper: dict[str, list[CanonicalQuestion]],
        split_set: DatasetSplit,
    ) -> SealedEvaluationReport:
        is_sealed = split_set in SEALED_SPLITS
        total_gt = 0
        total_pred = 0
        matched = 0
        mark_exact = 0
        total_match_papers = 0
        part_checked = 0
        part_exact = 0

        for gt_paper in ground_truth:
            preds = predictions_by_paper.get(gt_paper.paper_rel, [])
            total_gt += len(gt_paper.questions)
            total_pred += len(preds)

            pred_sum = sum(q.marks for q in preds)
            if pred_sum == gt_paper.total_marks:
                total_match_papers += 1

            pred_map = {
                (str(q.legacy_passthrough.get("section") or "-"), str(q.legacy_passthrough.get("question_number") or i + 1)): q
                for i, q in enumerate(preds)
            }
            for gt_q in gt_paper.questions:
                key = (gt_q.section, gt_q.question_number)
                pq = pred_map.get(key)
                if pq is None:
                    continue
                matched += 1
                if pq.marks == gt_q.marks:
                    mark_exact += 1
                if gt_paper.parts_completeness == "complete" and gt_q.sub_parts:
                    part_checked += 1
                    if len(pq.parts) == len(gt_q.sub_parts):
                        part_exact += 1

        prec = matched / total_pred if total_pred else 0.0
        rec = matched / total_gt if total_gt else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        n_papers = len(ground_truth)

        notes = ["Sealed blind-test mode: per-question errors suppressed."] if is_sealed else []
        return SealedEvaluationReport(
            split_set=split_set,
            sealed=is_sealed,
            papers_evaluated=n_papers,
            total_gt_questions=total_gt,
            total_pred_questions=total_pred,
            matched_questions=matched,
            question_precision=round(prec, 4),
            question_recall=round(rec, 4),
            question_f1=round(f1, 4),
            mark_accuracy=round(mark_exact / matched, 4) if matched else 0.0,
            paper_total_match_rate=round(total_match_papers / n_papers, 4) if n_papers else 0.0,
            subpart_count_accuracy=round(part_exact / part_checked, 4) if part_checked else 0.0,
            notes=notes,
        )
