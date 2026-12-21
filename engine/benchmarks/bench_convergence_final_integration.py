"""Controlled TITAN-Prior Ablation & Numbas Node.js Verification Runner."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SRC = ROOT / "engine" / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))

from mie.convergence import (  # noqa: E402
    build_track_exam_ir,
    export_exam_ir_to_numbas,
    validate_numbas_export_with_node,
)
from mie.synthesis.titan_priors import TitanExamPriors  # noqa: E402


def _mock_priors(figure_rate: float) -> TitanExamPriors:
    return TitanExamPriors(
        mm_papers=10, mm_questions=100, mm_empirical_facility_items=10,
        facility_mean=0.55, facility_std=0.15, facility_quartiles=(0.45, 0.55, 0.65),
        section_counts={}, area_counts={}, figure_rate=figure_rate, marks_mean=3.0, calibration_items=(),
    )


def main() -> int:
    t0 = time.perf_counter()

    # 1. Controlled TITAN-prior ablation: prove changing figure_rate actually changes generated ExamIR!
    ablation = []
    for rate in (0.05, 0.20, 0.35):
        with patch("mie.convergence.track_synthesizers.load_titan_mm_priors", return_value=_mock_priors(rate)):
            eir = build_track_exam_ir("vce_sm_practice", seed=20261701)
            n_plots = sum(1 for q in eir.all_questions if q.plot is not None)
            ablation.append({
                "titan_figure_rate": rate,
                "actual_plots_generated": n_plots,
                "total_questions": len(eir.all_questions),
                "total_marks": eir.total_marks,
                "instruction_note": eir.instructions[1],
            })
            print(f"[ablation] rate={rate:.2f} -> actual_plots={n_plots}/{len(eir.all_questions)}")

    # 2. Real NEXUS -> Numbas `.exam` JSON export & Node.js validation
    eir_sm = build_track_exam_ir("vce_sm_practice", seed=20261701)
    numbas_path = ROOT / "docs" / "deliverables" / "convergence_exams" / "vce_sm_practice.numbas.exam.json"
    numbas_payload = export_exam_ir_to_numbas(eir_sm, out_path=numbas_path)
    node_check = validate_numbas_export_with_node(numbas_payload)
    print(f"[numbas] exported={numbas_path.name} node_check={node_check}")

    out = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "production_status": "HOLD",
        "titan_prior_ablation": ablation,
        "numbas_export": {
            "path": str(numbas_path),
            "node_validation": node_check,
        },
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
    }
    eval_path = ROOT / "engine" / "tmp-bench" / "convergence_final_integration.json"
    eval_path.parent.mkdir(parents=True, exist_ok=True)
    eval_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[saved] {eval_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
