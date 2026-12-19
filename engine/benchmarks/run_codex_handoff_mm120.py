"""Codex / ATHENA Handoff Evidence Generator (`nexus-math-service/v1`).

Produces:
1. Canonical JSON Schema: `docs/contracts/nexus-math-service-v1.schema.json`
2. Full 120-mark MM Exam 1 (40m) + Exam 2 (80m) per-part verification evidence manifest:
   `engine/tmp-bench/codex_handoff_mm120_evidence.json`
3. Clearly labeled mock-fixture joint-integration smoke check (`is_mock_fixture=True`).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.convergence.track_synthesizers import build_track_exam_ir  # noqa: E402
from mie.service.contract_v1 import (  # noqa: E402
    ConstraintInput,
    PartInput,
    QuestionVerificationRequest,
    StudentAnswerEvalRequest,
    export_contract_json_schema,
)
from mie.service.math_service_v1 import (  # noqa: E402
    check_feasibility,
    evaluate_student_answer,
    verify_exam_bundle,
    verify_question_parts,
)


def _exam_ir_to_requests(track_id: str, seed: int) -> list[QuestionVerificationRequest]:
    eir = build_track_exam_ir(track_id, seed=seed)
    reqs: list[QuestionVerificationRequest] = []
    for q in eir.all_questions:
        reqs.append(QuestionVerificationRequest(
            question_id=q.question_id,
            subject=q.subject,
            aos=q.aos,
            context=q.context,
            conditions=list(q.conditions),
            constraints=[
                ConstraintInput(
                    name=c.name,
                    kind=c.kind,
                    params=c.params,
                    target_part_id=c.target_part_id,
                    target_obligation_id=c.target_obligation_id,
                )
                for c in q.constraints
            ],
            parts=[
                PartInput(
                    part_id=p.part_id,
                    prompt_text=p.text,
                    marks=p.marks,
                    target=p.target,
                    uses=[str(u) for u in p.uses],
                    claimed_answer_text=p.claimed_answer_text,
                    claimed_answer_latex=p.claimed_answer_latex,
                    claimed_answer_value=(
                        p.claimed_answer
                        if isinstance(p.claimed_answer, (str, int, float, bool))
                        else (str(p.claimed_answer) if p.claimed_answer is not None else None)
                    ),
                )
                for p in q.parts
            ],
            options=list(q.options),
            key=q.key,
            is_mock_fixture=False,
        ))
    return reqs


def main() -> int:
    t0 = time.perf_counter()

    # 1. Export canonical JSON Schema for Codex / ATHENA & Claude / TITAN
    schema_path = ROOT / "docs" / "contracts" / "nexus-math-service-v1.schema.json"
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path.write_text(
        json.dumps(export_contract_json_schema(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"[schema] wrote {schema_path}")

    # 2. Full 120-mark MM Exam 1 (40m) + Exam 2 (80m) per-part evidence via nexus-math-service/v1
    mm1_reqs = _exam_ir_to_requests("vce_mm_exam1", seed=20261801)
    mm2_reqs = _exam_ir_to_requests("vce_mm_exam2", seed=20261802)
    bundle = verify_exam_bundle("VCE Mathematical Methods Exam 1 + Exam 2 (120 Marks)", mm1_reqs + mm2_reqs)
    print(
        f"[MM 120m] Q={bundle.total_questions} marks={bundle.total_marks} "
        f"verified={bundle.verified_marks}m unverified={bundle.unverified_marks}m "
        f"failed={bundle.failed_marks}m complete_verified={bundle.complete_verified} "
        f"maxima_available={bundle.maxima_available}"
    )

    # 3. Clearly labeled mock-fixture end-to-end joint-integration check
    mock_feas = check_feasibility([
        ConstraintInput(name="sample_ok", kind="int_sample_count", params={"n": 120, "p_num": 2, "p_den": 3}),
        ConstraintInput(name="sample_bad", kind="int_sample_count", params={"n": 100, "p_num": 2, "p_den": 3}),
    ])
    mock_q = verify_question_parts(QuestionVerificationRequest(
        question_id="MOCK-CODEX-1",
        subject="Mathematical Methods",
        aos="Algebra",
        context="Solve 2x + 4 = 10.",
        constraints=[ConstraintInput(
            name="lin_root", kind="linear_solution",
            params={"m_num": 2, "m_den": 1, "b_num": 4, "b_den": 1, "rhs_num": 10, "rhs_den": 1, "r_num": 3, "r_den": 1},
        )],
        parts=[PartInput(
            part_id="MOCK-CODEX-1_a", prompt_text="Find the value of x.", marks=2,
            target="solve_deg1", claimed_answer_text="3", claimed_answer_latex="3", claimed_answer_value=3,
        )],
        is_mock_fixture=True,
    ))
    mock_grade = evaluate_student_answer(StudentAnswerEvalRequest(
        question_id="MOCK-CODEX-1",
        part_id="MOCK-CODEX-1_a",
        obligation_id=mock_q.parts[0].obligation_id,
        gold_latex=r"\frac{3}{2}",
        student_answer_latex="1.5",
        marks_possible=2,
    ))
    print(
        f"[mock integration] feas={[f.status for f in mock_feas]} "
        f"q={mock_q.overall_status} grade={mock_grade.status} ({mock_grade.marks_awarded}/{mock_grade.marks_possible})"
    )

    out_path = ROOT / "engine" / "tmp-bench" / "codex_handoff_mm120_evidence.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "elapsed_seconds": round(time.perf_counter() - t0, 3),
                "mm120_bundle": bundle.model_dump(),
                "mock_joint_integration": {
                    "is_mock_fixture": True,
                    "feasibility": [f.model_dump() for f in mock_feas],
                    "question_verification": mock_q.model_dump(),
                    "student_grading": mock_grade.model_dump(),
                },
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"[saved] {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
