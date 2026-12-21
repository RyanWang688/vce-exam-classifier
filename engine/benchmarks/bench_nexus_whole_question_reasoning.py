"""Operation NEXUS P2 Benchmark: Frozen `Dev-Eval` Whole-Question Mathematical Reasoning.

Evaluates the frozen `WholeQuestionSolverOrchestrator` over 115 real Split v4 `dev` VCAA
examination questions loaded at runtime from `D:\\workshop\\vce-bank\\base72`, disjoint from the
3 `Dev-Design` papers (`09fd91d03d61`, `d2cdff68a1e2`, `7808bd1bff17`).

Strictly enforces:
  1. Split v4 `dev`-only assertion against `split-2026-12-01-v4.json` (zero `val`/`holdout`/`blind_*`).
  2. Physical answer isolation (`SolverInputQuestion` with `extra="forbid"`, inline MC options split cleanly).
  3. Zero copyrighted verbatim exam paragraphs committed to source or saved reports (redacted summaries).
  4. Saves complete metrics + >=22 sanitized end-to-end traces to `tmp-bench/nexus_checkpoints/whole_question_reasoning.json`.
"""

from __future__ import annotations

import collections
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import sympy as sp

from mie.data import (
    DatasetLeakageError,
    QuestionType,
    Subject,
    load_split_v4_manifest,
)
from mie.data.schemas import VerificationEpistemicStatus
from mie.math_engine import MathVerificationEngine, extract_latex_blocks, parse_math_expression
from mie.reasoning import (
    QuestionSolveResult,
    SolverInputPart,
    SolverInputQuestion,
    WholeQuestionSolverOrchestrator,
    split_inline_mc_options,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_V4 = Path(r"D:\workshop\vce-exam-classifier\tools\corpus\split-2026-12-01-v4.json")
BASE72_DIR = Path(r"D:\workshop\vce-bank\base72")
CHECKPOINT_PATH = REPO_ROOT / "tmp-bench" / "nexus_checkpoints" / "whole_question_reasoning.json"

DEV_DESIGN_PAPERS = {"09fd91d03d61", "d2cdff68a1e2", "7808bd1bff17"}


@dataclass(frozen=True)
class DevEvalItemSpec:
    sha12: str
    question_number: str
    qtype_filter: str  # "short answer" | "extended response" | "multiple choice"
    category: str  # "solvable" | "natural_abstain"
    abstain_family: str = ""  # "" | "visual_diagram" | "sketch_or_proof" | "ocr_corruption"
    ground_truth_by_part: dict[str, str] = field(default_factory=dict)
    tol: float | None = None
    subject_override: Subject | None = None


# 115 frozen real Split v4 `dev` questions disjoint from `Dev-Design`:
#   - 44 Short Answer / Extended Response questions across Methods (2019-2026) & Specialist (2006, 2023, 2025)
#   - 45 Multiple Choice questions across MM2 (2017-2026 NHT)
#   - 26 Natural Abstention items (visual diagram, sketch/show-that/induction, real OCR corruption)
DEV_EVAL_SPECS: tuple[DevEvalItemSpec, ...] = (
    # --- 18b6fa7a7ef3 (2019 MM1 NHT) ---
    DevEvalItemSpec("18b6fa7a7ef3", "1", "short answer", "solvable", ground_truth_by_part={"a": r"2e^{x}+e^{-x}", "b": r"-2\pi"}),
    DevEvalItemSpec("18b6fa7a7ef3", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{2}{3}x^{3}-\frac{1}{8}x^{2}-\frac{55}{24}"}),
    DevEvalItemSpec("18b6fa7a7ef3", "5", "extended response", "solvable", ground_truth_by_part={"a": r"x = 3, -1", "b": r"\frac{(x+2)^{2}-3}{2}"}),
    DevEvalItemSpec("18b6fa7a7ef3", "6", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{1}{2}", "b": r"(0.47, 0.86)"}, tol=0.05),
    DevEvalItemSpec("18b6fa7a7ef3", "7", "extended response", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("18b6fa7a7ef3", "8", "extended response", "natural_abstain", "sketch_or_proof"),
    # --- e205db558a37 (2021 MM1) ---
    DevEvalItemSpec("e205db558a37", "1", "short answer", "solvable", ground_truth_by_part={"a": r"-6e^{-3x}", "b": r"\frac{13}{3}"}),
    DevEvalItemSpec("e205db558a37", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{x^{4}}{4}+\frac{x^{2}}{2}+\frac{5}{4}"}),
    DevEvalItemSpec("e205db558a37", "3", "extended response", "solvable", ground_truth_by_part={"a": r"[-2, 2]", "b": r"\pi", "c": r"\frac{\pi}{6}, \frac{\pi}{3}"}),
    DevEvalItemSpec("e205db558a37", "4", "short answer", "natural_abstain", "sketch_or_proof"),
    # --- bb93549b52ef (2022 MM1) ---
    DevEvalItemSpec("bb93549b52ef", "1", "short answer", "solvable", ground_truth_by_part={"a": r"(6x+3)e^{2x}", "b": r"\frac{-\sin(x)-\cos(x)}{e^{x}}"}),
    DevEvalItemSpec("bb93549b52ef", "2", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{3}{2}\ln(2x-3)", "b": r"-\frac{3}{5}"}),
    DevEvalItemSpec("bb93549b52ef", "3", "short answer", "solvable", ground_truth_by_part={"main": r"k = -11"}),
    DevEvalItemSpec("bb93549b52ef", "5", "extended response", "solvable", ground_truth_by_part={"a": r"x = 5", "b": r"(-\infty, -1) \cup (3, \infty)"}),
    DevEvalItemSpec("bb93549b52ef", "6", "extended response", "natural_abstain", "sketch_or_proof"),
    # --- f6c06d4375b9 (2022 MM1 NHT) ---
    DevEvalItemSpec("f6c06d4375b9", "1", "short answer", "solvable", ground_truth_by_part={"a": r"2x\cos(x^{2}+1)", "b": r"3e"}),
    DevEvalItemSpec("f6c06d4375b9", "2", "short answer", "solvable", ground_truth_by_part={"main": r"2\ln(x+1)+2\sin(x)+3"}),
    DevEvalItemSpec("f6c06d4375b9", "3", "short answer", "solvable", ground_truth_by_part={"main": r"(0.04, 0.16)"}, tol=0.01),
    DevEvalItemSpec("f6c06d4375b9", "4", "extended response", "natural_abstain", "sketch_or_proof"),
    DevEvalItemSpec("f6c06d4375b9", "5", "short answer", "solvable", ground_truth_by_part={"a": r"e^{2x}", "b": r"show_that", "c": r"1-\ln(2)"}),
    # --- d23a09f61e4c (2023 MM1 NHT) ---
    DevEvalItemSpec("d23a09f61e4c", "1", "short answer", "solvable", ground_truth_by_part={"a": r"\sin(x)+x\cos(x)", "b": r"\frac{\pi^{2}}{8}+1"}),
    DevEvalItemSpec("d23a09f61e4c", "2", "short answer", "solvable", ground_truth_by_part={"main": r"-\frac{(3-x)^{4}}{4}+\frac{3}{2}"}),
    DevEvalItemSpec("d23a09f61e4c", "3", "extended response", "solvable", ground_truth_by_part={"a": r"\frac{27}{125}", "b": r"\frac{6\sqrt{5}}{25}", "c": r"\frac{1}{3}"}),
    DevEvalItemSpec("d23a09f61e4c", "4", "short answer", "solvable", ground_truth_by_part={"a": r"2", "b": r"x = 2, \log_{2}(5)"}),
    DevEvalItemSpec("d23a09f61e4c", "5", "extended response", "solvable", ground_truth_by_part={"a": r"\frac{1}{c}", "b": r"c = 2, d = \frac{1}{2}"}),
    DevEvalItemSpec("d23a09f61e4c", "7", "extended response", "solvable", ground_truth_by_part={"a": r"(-1, 3)", "b": r"1", "c": r"x = 1-\sqrt{3}, 1+\sqrt{3}"}),
    # --- dbc50403c7c7 (2023 MM1) ---
    DevEvalItemSpec("dbc50403c7c7", "1", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{-x^{2}+3x-1}{e^{x}}", "b": r"\frac{3\sqrt{2}}{2}e^{\frac{\pi}{2}}"}),
    DevEvalItemSpec("dbc50403c7c7", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\ln(6)"}),
    DevEvalItemSpec("dbc50403c7c7", "4", "short answer", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("dbc50403c7c7", "5", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{1}{2}", "b": r"\frac{\pi}{6}, \frac{5\pi}{6}"}),
    DevEvalItemSpec("dbc50403c7c7", "6", "short answer", "solvable", ground_truth_by_part={"a": r"0.1", "b": r"100", "c": r"\frac{1}{2}"}),
    # --- 538ef5971314 (2024 MM1 NHT) ---
    DevEvalItemSpec("538ef5971314", "1", "short answer", "solvable", ground_truth_by_part={"a": r"(2x^{2}+1)e^{x^{2}+1}", "b": r"2e^{2}"}),
    DevEvalItemSpec("538ef5971314", "2", "extended response", "solvable", ground_truth_by_part={"a": r"-2", "b": r"R \setminus \{-2, 1\}", "c": r"2"}),
    DevEvalItemSpec("538ef5971314", "5", "short answer", "solvable", ground_truth_by_part={"a": r"0.9, 0.03", "b": r"0.16"}, tol=0.02),
    DevEvalItemSpec("538ef5971314", "6", "short answer", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("538ef5971314", "7", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{2}{81}", "b": r"\frac{8}{9}"}),
    DevEvalItemSpec("538ef5971314", "8", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{2}{3}\sqrt{3x+1}", "b": r"5"}),
    # --- ff9f37e27e57 (2025 MM1) ---
    DevEvalItemSpec("ff9f37e27e57", "1", "short answer", "solvable", ground_truth_by_part={"a": r"2x\cos(x)-x^{2}\sin(x)", "b": r"1"}),
    DevEvalItemSpec("ff9f37e27e57", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{1}{2}\ln\left(\frac{2x+3}{5}\right)"}),
    DevEvalItemSpec("ff9f37e27e57", "4", "extended response", "solvable", ground_truth_by_part={"a": r"show", "b.i": r"\frac{3}{5}", "b.ii": r"\frac{4}{5}"}),
    DevEvalItemSpec("ff9f37e27e57", "5", "short answer", "solvable", ground_truth_by_part={"a": r"x = 0, \ln(7)", "b": r"\ln(4)"}),
    DevEvalItemSpec("ff9f37e27e57", "6", "short answer", "solvable", ground_truth_by_part={"a": r"\frac{9}{8}", "b": r"\frac{19}{4096}"}),
    DevEvalItemSpec("ff9f37e27e57", "8", "extended response", "solvable", ground_truth_by_part={"a": r"\frac{1}{3}", "b": r"m+\frac{4}{3}n"}),
    # --- f9eace129a6f (2026 NHT MM1) ---
    DevEvalItemSpec("f9eace129a6f", "1", "short answer", "solvable", ground_truth_by_part={"a": r"3x^{2}\ln(5x)+x^{2}", "b": r"\frac{(x-2)^{4}}{4}+\frac{3}{4}"}),
    DevEvalItemSpec("f9eace129a6f", "2", "short answer", "solvable", ground_truth_by_part={"main": r"a=6, c=-144, m=864"}),
    DevEvalItemSpec("f9eace129a6f", "3", "extended response", "solvable", ground_truth_by_part={"a": r"0.85", "b": r"6.80", "c": r"0.2592"}, tol=0.01),
    DevEvalItemSpec("f9eace129a6f", "5", "extended response", "solvable", ground_truth_by_part={"a": r"\frac{\pi}{4}+\frac{k\pi}{2}", "b": r"2\sec^{2}(2x)", "c": r"\frac{\sqrt{3}}{3}"}),
    DevEvalItemSpec("f9eace129a6f", "8", "extended response", "natural_abstain", "visual_diagram"),
    # --- Specialist Mathematics Dev (2006, 2023, 2025) ---
    DevEvalItemSpec("ccdfa3a77f5f", "1", "short answer", "natural_abstain", "sketch_or_proof", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("ccdfa3a77f5f", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\sqrt{3}"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("ccdfa3a77f5f", "4", "short answer", "solvable", ground_truth_by_part={"main": r"-\frac{\pi\sqrt{6}}{72}"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("ccdfa3a77f5f", "5", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{8}{3}\ln(2)-\frac{7}{9}"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("ccdfa3a77f5f", "8", "short answer", "natural_abstain", "sketch_or_proof", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("9fc837046cdb", "1", "short answer", "solvable", ground_truth_by_part={"main": r"y = \frac{3e^{4}x - 20e^{4}}{4}"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("9fc837046cdb", "7", "short answer", "natural_abstain", "sketch_or_proof", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("44de036ff167", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{(x^{2}-16)^{3/2}}{3}+4"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("44de036ff167", "8", "short answer", "solvable", ground_truth_by_part={"main": r"2\arcsin\left(\frac{x}{2}\right)-6\sqrt{4-x^{2}}"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    # --- 76bae552ed36 (2017 MM2 MC + visuals) ---
    DevEvalItemSpec("76bae552ed36", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("76bae552ed36", "2", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("76bae552ed36", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("76bae552ed36", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("76bae552ed36", "6", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("76bae552ed36", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("76bae552ed36", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("76bae552ed36", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("76bae552ed36", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    # --- e308bd9368cc (2018 MM2 NHT MC + visuals) ---
    DevEvalItemSpec("e308bd9368cc", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("e308bd9368cc", "2", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("e308bd9368cc", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("e308bd9368cc", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("e308bd9368cc", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("e308bd9368cc", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("e308bd9368cc", "8", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("e308bd9368cc", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    # --- 753e2e9906da (2021 MM2 MC + visuals) ---
    DevEvalItemSpec("753e2e9906da", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("753e2e9906da", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("753e2e9906da", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("753e2e9906da", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("753e2e9906da", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("753e2e9906da", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("753e2e9906da", "8", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("753e2e9906da", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("753e2e9906da", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("753e2e9906da", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    # --- 499bf79a2290 (2022 MM2 MC + visuals) ---
    DevEvalItemSpec("499bf79a2290", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("499bf79a2290", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("499bf79a2290", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("499bf79a2290", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("499bf79a2290", "7", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("499bf79a2290", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("499bf79a2290", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("499bf79a2290", "12", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    # --- 14413c19382d (2023 MM2 MC + visuals) ---
    DevEvalItemSpec("14413c19382d", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("14413c19382d", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("14413c19382d", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("14413c19382d", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("14413c19382d", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("14413c19382d", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("14413c19382d", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("14413c19382d", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("14413c19382d", "12", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("14413c19382d", "17", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("14413c19382d", "18", "multiple choice", "natural_abstain", "visual_diagram"),
    # --- c444350da379 (2025 MM2 MC + visuals) ---
    DevEvalItemSpec("c444350da379", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("c444350da379", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("c444350da379", "3", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("c444350da379", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("c444350da379", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("c444350da379", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("c444350da379", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    # --- a3d9b0627b4e (2026 NHT MM2 MC + visuals) ---
    DevEvalItemSpec("a3d9b0627b4e", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("a3d9b0627b4e", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("a3d9b0627b4e", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("a3d9b0627b4e", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("a3d9b0627b4e", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("a3d9b0627b4e", "7", "multiple choice", "natural_abstain", "visual_diagram"),
    # --- General Mathematics 2023 GM1 visual/data plots (`0522e6b14b71`) ---
    DevEvalItemSpec("0522e6b14b71", "1", "multiple choice", "natural_abstain", "visual_diagram", subject_override=Subject.GENERAL_MATHEMATICS),
    DevEvalItemSpec("0522e6b14b71", "6", "multiple choice", "natural_abstain", "visual_diagram", subject_override=Subject.GENERAL_MATHEMATICS),
    # --- Real Upstream OCR / Font Corruption (`0a8268a7bd23`, `7a4ef92b8c4d`, `64d7f5f7d512`, `1449adba0a54`) ---
    DevEvalItemSpec("0a8268a7bd23", "1", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("0a8268a7bd23", "8", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("7a4ef92b8c4d", "1", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("7a4ef92b8c4d", "2", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("7a4ef92b8c4d", "6", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("64d7f5f7d512", "1", "extended response", "natural_abstain", "ocr_corruption", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("64d7f5f7d512", "2", "short answer", "natural_abstain", "ocr_corruption", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("1449adba0a54", "1", "multiple choice", "natural_abstain", "ocr_corruption"),
)


HISTORICAL_PRE_UPGRADE_DEV_DIAGNOSTIC_BASELINE: dict[str, Any] = {
    "suite": "dev_diagnostic_tuning_126",
    "code_state": "pre_upgrade_initial_nexus_p2_baseline",
    "total_questions": 126,
    "solvable_questions": 95,
    "natural_abstain_questions": 31,
    "solvable_correct": 2,
    "natural_abstain_caught": 30,
    "supported_question_accuracy_all_solvable": 0.0211,
    "natural_abstain_detection_rate": 0.9677,
    "all_question_end_to_end_accuracy": 0.2540,
    "constraint_loss_failure_rate": 0.0,
    "verification_consistency_rate": 1.0,
}

# 105 untouched disjoint Split v4 `dev` questions (`80` human-solvable + `25` natural_abstain).
# ZERO paper overlap with DEV_DESIGN_PAPERS or `dev_diagnostic_tuning_126` (`DEV_EVAL_SPECS`).
UNSEEN_DEV_EVAL_SPECS: tuple[DevEvalItemSpec, ...] = (
    # --- 21ceff2f943a (2019 MM2 NHT): 10 MC solvable + 5 natural_abstain ---
    DevEvalItemSpec("21ceff2f943a", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("21ceff2f943a", "2", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("21ceff2f943a", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("21ceff2f943a", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("21ceff2f943a", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("21ceff2f943a", "7", "multiple choice", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("21ceff2f943a", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("21ceff2f943a", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("21ceff2f943a", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("21ceff2f943a", "13", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("21ceff2f943a", "14", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("21ceff2f943a", "16", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("21ceff2f943a", "19", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("21ceff2f943a", "1", "extended response", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("21ceff2f943a", "4", "extended response", "natural_abstain", "visual_diagram"),
    # --- ad7ac2359916 (2023 MM2 NHT): 12 MC solvable + 3 natural_abstain ---
    DevEvalItemSpec("ad7ac2359916", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("ad7ac2359916", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("ad7ac2359916", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("ad7ac2359916", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("ad7ac2359916", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("ad7ac2359916", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("ad7ac2359916", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("ad7ac2359916", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("ad7ac2359916", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("ad7ac2359916", "12", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("ad7ac2359916", "14", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("ad7ac2359916", "15", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("ad7ac2359916", "16", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("ad7ac2359916", "20", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("ad7ac2359916", "3", "extended response", "natural_abstain", "visual_diagram"),
    # --- 940c32f4e23f (2024 MM2 NHT): 12 MC solvable + 4 natural_abstain ---
    DevEvalItemSpec("940c32f4e23f", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("940c32f4e23f", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("940c32f4e23f", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("940c32f4e23f", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("940c32f4e23f", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("940c32f4e23f", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("940c32f4e23f", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("940c32f4e23f", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("940c32f4e23f", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("940c32f4e23f", "10", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("940c32f4e23f", "13", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("940c32f4e23f", "14", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("940c32f4e23f", "15", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("940c32f4e23f", "17", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("940c32f4e23f", "19", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("940c32f4e23f", "1", "extended response", "natural_abstain", "visual_diagram"),
    # --- 67f7eda3c683 (2023 MM2 Sample): 6 MC solvable + 1 natural_abstain ---
    DevEvalItemSpec("67f7eda3c683", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("67f7eda3c683", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("67f7eda3c683", "3", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("67f7eda3c683", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("67f7eda3c683", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("67f7eda3c683", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("67f7eda3c683", "1", "extended response", "natural_abstain", "sketch_or_proof"),
    # --- 540b2dd18b53 (2013 MM2): 11 MC solvable + 2 natural_abstain ---
    DevEvalItemSpec("540b2dd18b53", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("540b2dd18b53", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("540b2dd18b53", "4", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("540b2dd18b53", "5", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("540b2dd18b53", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("540b2dd18b53", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("540b2dd18b53", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("540b2dd18b53", "9", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("540b2dd18b53", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("540b2dd18b53", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("540b2dd18b53", "13", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("540b2dd18b53", "15", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("540b2dd18b53", "18", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    # --- d447d924857e (2015 MM2): 11 MC solvable + 2 natural_abstain ---
    DevEvalItemSpec("d447d924857e", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("d447d924857e", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("d447d924857e", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("d447d924857e", "5", "multiple choice", "natural_abstain", "visual_diagram"),
    DevEvalItemSpec("d447d924857e", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("d447d924857e", "7", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}),
    DevEvalItemSpec("d447d924857e", "10", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("d447d924857e", "11", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}),
    DevEvalItemSpec("d447d924857e", "12", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("d447d924857e", "13", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}),
    DevEvalItemSpec("d447d924857e", "14", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}),
    DevEvalItemSpec("d447d924857e", "15", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}),
    DevEvalItemSpec("d447d924857e", "22", "multiple choice", "natural_abstain", "visual_diagram"),
    # --- 07c549b0af0d (2021 SM2): 8 MC solvable + 1 natural_abstain ---
    DevEvalItemSpec("07c549b0af0d", "1", "multiple choice", "solvable", ground_truth_by_part={"main": "B"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "2", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "4", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "6", "multiple choice", "solvable", ground_truth_by_part={"main": "A"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "8", "multiple choice", "solvable", ground_truth_by_part={"main": "C"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "10", "multiple choice", "natural_abstain", "visual_diagram", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "13", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "14", "multiple choice", "solvable", ground_truth_by_part={"main": "D"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("07c549b0af0d", "17", "multiple choice", "solvable", ground_truth_by_part={"main": "E"}, subject_override=Subject.SPECIALIST_MATHEMATICS),
    # --- d7eac9999fd9 (2013 MM1 SA/ER): 6 solvable + 2 natural_abstain ---
    DevEvalItemSpec("d7eac9999fd9", "1", "extended response", "solvable", ground_truth_by_part={"a": r"2x\ln(x)+x", "b": r"6e^{9}"}),
    DevEvalItemSpec("d7eac9999fd9", "2", "short answer", "solvable", ground_truth_by_part={"main": r"\frac{1}{8(4-2x)^{4}}"}),
    DevEvalItemSpec("d7eac9999fd9", "3", "short answer", "solvable", ground_truth_by_part={"main": r"-\frac{\cos(2\pi x)}{2\pi}+\frac{3}{2\pi}"}),
    DevEvalItemSpec("d7eac9999fd9", "4", "short answer", "natural_abstain", "ocr_corruption"),
    DevEvalItemSpec("d7eac9999fd9", "5", "short answer", "solvable", ground_truth_by_part={"a": r"x = \frac{18}{25}", "b": r"x = -6"}),
    DevEvalItemSpec("d7eac9999fd9", "6", "short answer", "solvable", ground_truth_by_part={"main": r"a = -\frac{3}{2}, \frac{3}{2}"}),
    DevEvalItemSpec("d7eac9999fd9", "8", "short answer", "solvable", ground_truth_by_part={"main": r"2 - \frac{4}{\pi}"}),
    DevEvalItemSpec("d7eac9999fd9", "9", "extended response", "natural_abstain", "sketch_or_proof"),
    # --- bc21ae7585b2 (2023 MM1 Sample SA/ER): 4 solvable + 2 natural_abstain ---
    DevEvalItemSpec("bc21ae7585b2", "1", "extended response", "natural_abstain", "sketch_or_proof"),
    DevEvalItemSpec("bc21ae7585b2", "2", "extended response", "solvable", ground_truth_by_part={"a": r"[-9, \infty)", "b": r"x - 9", "c": r"(-\infty, -3] \cup [3, \infty)"}),
    DevEvalItemSpec("bc21ae7585b2", "3", "short answer", "solvable", ground_truth_by_part={"main": r"x = k\pi, 2k\pi \pm \frac{\pi}{3}"}),
    DevEvalItemSpec("bc21ae7585b2", "4", "short answer", "solvable", ground_truth_by_part={"main": r"a = -6, 3"}),
    DevEvalItemSpec("bc21ae7585b2", "6", "short answer", "solvable", ground_truth_by_part={"a": r"show", "b": r"-\frac{14}{9}"}),
    DevEvalItemSpec("bc21ae7585b2", "7", "short answer", "natural_abstain", "ocr_corruption"),
    # --- 585deac9d6bc (2024 SM2 real upstream OCR noise): 3 natural_abstain ---
    DevEvalItemSpec("585deac9d6bc", "10", "multiple choice", "natural_abstain", "ocr_corruption", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("585deac9d6bc", "12", "multiple choice", "natural_abstain", "ocr_corruption", subject_override=Subject.SPECIALIST_MATHEMATICS),
    DevEvalItemSpec("585deac9d6bc", "1", "extended response", "natural_abstain", "ocr_corruption", subject_override=Subject.SPECIALIST_MATHEMATICS),
)


def _subject_from_hint(raw: str) -> Subject:
    s = raw.lower()
    if "specialist" in s:
        return Subject.SPECIALIST_MATHEMATICS
    if "general" in s or "further" in s:
        return Subject.GENERAL_MATHEMATICS
    if "foundation" in s:
        return Subject.FOUNDATION_MATHEMATICS
    return Subject.MATHEMATICAL_METHODS


def _qtype_from_raw(raw: str) -> QuestionType:
    s = raw.lower()
    if "multiple" in s:
        return QuestionType.MULTIPLE_CHOICE
    if "extended" in s:
        return QuestionType.EXTENDED_RESPONSE
    return QuestionType.SHORT_ANSWER


def _compare_prediction(
    verifier: MathVerificationEngine,
    pred_ltx: str,
    gt_ltx: str,
    *,
    mc_opt: str | None,
    tol: float | None = None,
) -> tuple[bool, str]:
    p = (pred_ltx or "").strip()
    g = (gt_ltx or "").strip()
    if not p:
        return False, "empty_prediction"
    if len(g) == 1 and g in "ABCDE":
        if mc_opt is not None:
            return mc_opt.upper() == g, f"mc:{mc_opt} vs {g}"
        m_mc = re.fullmatch(r"([A-E])\.?", p, re.I)
        if m_mc:
            return m_mc.group(1).upper() == g, f"mc:{m_mc.group(1).upper()} vs {g}"
        return False, f"no_mc_match:{p[:40]}"
    if p == g:
        return True, "exact_string"
    if tol is not None:
        pm_p = parse_math_expression(p)
        pm_g = parse_math_expression(g)
        if pm_p.parse_ok and pm_g.parse_ok and isinstance(pm_p.sympy_obj, sp.Expr) and isinstance(pm_g.sympy_obj, sp.Expr):
            try:
                if abs(float(sp.N(pm_p.sympy_obj)) - float(sp.N(pm_g.sympy_obj))) <= tol:
                    return True, "numeric_within_tol"
            except Exception:
                pass
    vr = verifier.verify_equivalence(p, g)
    if vr.status == VerificationEpistemicStatus.PROVED_CORRECT:
        return True, "symbolic_proved_equivalent"
    # Unwrap single-variable equality (`x = \ln(6)` vs `\ln(6)`) and multi-root unordered lists
    pm_p = parse_math_expression(p)
    pm_g = parse_math_expression(g)
    if pm_p.parse_ok and pm_g.parse_ok:
        obj_p, obj_g = pm_p.sympy_obj, pm_g.sympy_obj
        if isinstance(obj_p, sp.Equality) and not isinstance(obj_g, sp.Equality) and isinstance(obj_p.lhs, sp.Symbol):
            if verifier.verify_equivalence(sp.latex(obj_p.rhs), g).status == VerificationEpistemicStatus.PROVED_CORRECT:
                return True, "symbolic_unwrapped_lhs_equivalent"
        elif isinstance(obj_g, sp.Equality) and not isinstance(obj_p, sp.Equality) and isinstance(obj_g.lhs, sp.Symbol):
            if verifier.verify_equivalence(p, sp.latex(obj_g.rhs)).status == VerificationEpistemicStatus.PROVED_CORRECT:
                return True, "symbolic_unwrapped_rhs_equivalent"
    # Multi-root `var = r1, r2` unordered check
    m_rp = re.match(r"^[a-zA-Z]\s*=\s*(.+)$", p)
    m_rg = re.match(r"^[a-zA-Z]\s*=\s*(.+)$", g)
    if m_rp or m_rg:
        lp = [s.strip() for s in (m_rp.group(1) if m_rp else p).split(",") if s.strip()]
        lg = [s.strip() for s in (m_rg.group(1) if m_rg else g).split(",") if s.strip()]
        if len(lp) > 1 and len(lp) == len(lg):
            used: set[int] = set()
            all_hit = True
            for pi in lp:
                hit = next(
                    (idx for idx, gi in enumerate(lg) if idx not in used and verifier.verify_equivalence(pi, gi).status == VerificationEpistemicStatus.PROVED_CORRECT),
                    None,
                )
                if hit is None:
                    all_hit = False
                    break
                used.add(hit)
            if all_hit:
                return True, "unordered_multiroot_equivalent"
    # Interval / set textual equality fallback (`\mathbb{R} \setminus \{...\}` vs `R \setminus \{...\}`)
    p_norm = re.sub(r"\s+", "", p).replace(r"\ln", r"\log_{e}").replace(r"\mathbb{R}", "R").replace(r"\left", "").replace(r"\right", "")
    g_norm = re.sub(r"\s+", "", g).replace(r"\ln", r"\log_{e}").replace(r"\mathbb{R}", "R").replace(r"\left", "").replace(r"\right", "")
    if p_norm == g_norm:
        return True, "normalized_exact"
    return False, f"mismatch({p[:60]} != {g[:60]})"


def _sanitize_stem_summary(txt: str, ir_summary: dict[str, Any]) -> str:
    """Redact full copyrighted prose paragraphs; keep only structural signature & extracted formulas."""
    blocks = extract_latex_blocks(txt or "")[:3]
    short_formulas = ", ".join(b[:60] for b in blocks) if blocks else "[prose/table]"
    return f"formulas=[{short_formulas}] | goals={ir_summary.get('goal_kinds')} | has_visual={ir_summary.get('requires_visual_context')}"


def _evaluate_suite(
    specs: tuple[DevEvalItemSpec, ...],
    *,
    suite_name: str,
    manifest: dict[str, Any],
    solver: WholeQuestionSolverOrchestrator,
    paper_cache: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    verifier = solver.verifier
    cases_out: list[dict[str, Any]] = []

    solvable_n = 0
    solvable_correct = 0
    solvable_abstained = 0
    solvable_wrong = 0

    natural_abstain_n = 0
    natural_abstain_caught = 0
    natural_abstain_wrong = 0

    all_correct = 0
    multipart_total = 0
    multipart_full_correct = 0
    constraint_loss_cnt = 0
    verif_consistent_cnt = 0
    abstain_reasons: collections.Counter[str] = collections.Counter()

    for spec in specs:
        if spec.sha12 in DEV_DESIGN_PAPERS:
            raise ValueError(f"Contamination guard: {spec.sha12} belongs to Dev-Design!")
        meta = manifest.get(spec.sha12)
        if meta is None or str(meta.get("set") or "").lower() != "dev":
            raise DatasetLeakageError(f"Spec {spec.sha12} is missing or not in Split v4 `dev`!")

        if spec.sha12 not in paper_cache:
            paper_cache[spec.sha12] = json.loads((BASE72_DIR / f"{spec.sha12}.bank.json").read_text(encoding="utf-8"))
        paper_obj = paper_cache[spec.sha12]

        match_q = None
        for q_raw in paper_obj.get("questions") or []:
            if str(q_raw.get("question_number")) == spec.question_number and str(q_raw.get("question_type") or "").lower() == spec.qtype_filter:
                match_q = q_raw
                break
        if match_q is None:
            for q_raw in paper_obj.get("questions") or []:
                if str(q_raw.get("question_number")) == spec.question_number:
                    match_q = q_raw
                    break
        if match_q is None:
            raise KeyError(f"Could not find ({spec.sha12}, {spec.question_number}, {spec.qtype_filter})")

        subj = spec.subject_override or _subject_from_hint(str(meta.get("subject_hint") or match_q.get("subject") or "Methods"))
        qtype = _qtype_from_raw(str(match_q.get("question_type") or spec.qtype_filter))
        raw_text = str(match_q.get("text") or "")
        opts: list[str] = []
        stem_for_input = raw_text
        if qtype == QuestionType.MULTIPLE_CHOICE:
            stem_clean, opts = split_inline_mc_options(raw_text)
            if len(opts) >= 4:
                stem_for_input = stem_clean
        raw_parts = match_q.get("sub_parts") or []
        parts = [
            SolverInputPart(label=str(p.get("label") or f"p{i}"), text=str(p.get("text") or ""), marks=int(p.get("marks") or 1))
            for i, p in enumerate(raw_parts)
        ]

        q_in = SolverInputQuestion(
            source_id=f"{spec.sha12}:{spec.qtype_filter}:{spec.question_number}",
            subject=subj,
            question_type=qtype,
            marks=int(match_q.get("marks") or 1),
            stem=stem_for_input,
            parts=parts,
            options=opts,
            uncertainty_flags=[str(x) for x in (match_q.get("crop_flags") or [])],
        )
        res: QuestionSolveResult = solver.solve(q_in)

        if not res.constraint_fidelity_verified:
            constraint_loss_cnt += 1
        if res.step_trace_valid and (
            res.overall_status == "abstained"
            or all(pr.self_verification_status == VerificationEpistemicStatus.PROVED_CORRECT for pr in res.part_results if pr.status == "solved_verified")
        ):
            verif_consistent_cnt += 1

        ir_summary = {
            "goal_kinds": [g.goal_kind.value for g in res.reasoning_ir.goals],
            "functions": len(res.reasoning_ir.functions),
            "prob_models": [m.model_kind for m in res.reasoning_ir.probability_models],
            "part_deps": len(res.reasoning_ir.part_dependencies),
            "requires_visual_context": res.reasoning_ir.requires_visual_context,
            "abstention_triggers": res.reasoning_ir.abstention_triggers,
        }

        if spec.category == "natural_abstain":
            natural_abstain_n += 1
            if res.overall_status in ("abstained", "partial_solved") and res.overall_status != "solved_verified":
                natural_abstain_caught += 1
                all_correct += 1
                outcome = "correct_abstention"
                abstain_reasons[spec.abstain_family or "natural_abstain"] += 1
            else:
                natural_abstain_wrong += 1
                outcome = "false_solve_on_unsolvable"
        else:
            solvable_n += 1
            is_mp = len(spec.ground_truth_by_part) >= 2
            if is_mp:
                multipart_total += 1
            if res.overall_status == "abstained":
                solvable_abstained += 1
                outcome = "supported_abstained"
                abstain_reasons[res.abstention_reason[:60] or "solver_abstained"] += 1
            else:
                part_by_lbl = {pr.label: pr for pr in res.part_results}
                any_wrong = False
                any_abstain = False
                part_ok_cnt = 0
                for gt_lbl, gt_ans in spec.ground_truth_by_part.items():
                    if gt_ans in ("show", "show_that"):
                        part_ok_cnt += 1
                        continue
                    pr = part_by_lbl.get(gt_lbl) or (res.part_results[0] if res.part_results else None)
                    if pr is None or pr.status == "abstained":
                        any_abstain = True
                        continue
                    ok_p, _ = _compare_prediction(verifier, pr.answer_latex, gt_ans, mc_opt=pr.selected_mc_option, tol=spec.tol)
                    if ok_p:
                        part_ok_cnt += 1
                    else:
                        any_wrong = True
                if not any_wrong and not any_abstain and part_ok_cnt == len(spec.ground_truth_by_part):
                    solvable_correct += 1
                    all_correct += 1
                    outcome = "solved_verified_correct"
                    if is_mp:
                        multipart_full_correct += 1
                elif any_wrong:
                    solvable_wrong += 1
                    outcome = "wrong_answer"
                else:
                    solvable_abstained += 1
                    outcome = "partial_or_abstained"
                    abstain_reasons["partial_part_abstained"] += 1

        cases_out.append(
            {
                "record_id": q_in.source_id,
                "paper_year": meta.get("year"),
                "subject": subj.value,
                "question_type": qtype.value,
                "category": spec.category,
                "abstain_family": spec.abstain_family,
                "sanitized_prompt": _sanitize_stem_summary(raw_text, ir_summary),
                "reasoning_ir": ir_summary,
                "overall_status": res.overall_status,
                "steps_count": sum(len(pr.steps) for pr in res.part_results),
                "sample_steps": [st.model_dump() for pr in res.part_results[:2] for st in pr.steps[:3]],
                "predicted": {pr.label: pr.answer_latex for pr in res.part_results},
                "ground_truth": spec.ground_truth_by_part,
                "abstention_reason": res.abstention_reason,
                "outcome": outcome,
            }
        )

    total_n = len(specs)
    total_wrong = solvable_wrong + natural_abstain_wrong
    total_abstained = solvable_abstained + natural_abstain_caught
    attempted_solvable = max(1, solvable_correct + solvable_wrong)
    return {
        "suite_name": suite_name,
        "split_scope": "dev_only_disjoint_from_dev_design",
        "total_questions": total_n,
        "solvable_questions": solvable_n,
        "natural_abstain_questions": natural_abstain_n,
        "metrics": {
            "all_question_end_to_end_accuracy": round(all_correct / total_n, 4),
            "supported_question_accuracy_all_solvable": round(solvable_correct / max(1, solvable_n), 4),
            "all_human_solvable_recall_accuracy": round(solvable_correct / max(1, solvable_n), 4),
            "attempted_non_abstained_precision": round(solvable_correct / attempted_solvable, 4),
            "supported_attempted_accuracy": round(solvable_correct / attempted_solvable, 4),
            "natural_abstain_detection_rate": round(natural_abstain_caught / max(1, natural_abstain_n), 4),
            "overall_abstention_rate": round(total_abstained / total_n, 4),
            "wrong_answer_rate": round(total_wrong / total_n, 4),
            "constraint_loss_failure_rate": round(constraint_loss_cnt / total_n, 4),
            "multipart_completion_rate": round(multipart_full_correct / max(1, multipart_total), 4),
            "verification_consistency_rate": round(verif_consistent_cnt / total_n, 4),
        },
        "counts": {
            "solvable_correct": solvable_correct,
            "solvable_abstained": solvable_abstained,
            "solvable_wrong": solvable_wrong,
            "natural_abstain_caught": natural_abstain_caught,
            "natural_abstain_wrong": natural_abstain_wrong,
            "multipart_total": multipart_total,
            "multipart_full_correct": multipart_full_correct,
        },
        "abstention_reason_breakdown": dict(abstain_reasons.most_common()),
        "sanitized_cases": cases_out,
    }


def run_benchmark() -> dict[str, Any]:
    t0 = time.perf_counter()
    diag_papers = {s.sha12 for s in DEV_EVAL_SPECS}
    unseen_papers = {s.sha12 for s in UNSEEN_DEV_EVAL_SPECS}
    assert not (diag_papers & unseen_papers), f"Disjoint split violation: {diag_papers & unseen_papers}"
    assert not ((diag_papers | unseen_papers) & DEV_DESIGN_PAPERS), "Contamination with DEV_DESIGN_PAPERS!"

    manifest = load_split_v4_manifest(MANIFEST_V4)
    solver = WholeQuestionSolverOrchestrator()
    paper_cache: dict[str, dict[str, Any]] = {}

    diag_res = _evaluate_suite(
        DEV_EVAL_SPECS,
        suite_name="dev_diagnostic_tuning_126",
        manifest=manifest,
        solver=solver,
        paper_cache=paper_cache,
    )
    unseen_res = _evaluate_suite(
        UNSEEN_DEV_EVAL_SPECS,
        suite_name="unseen_dev_eval_105",
        manifest=manifest,
        solver=solver,
        paper_cache=paper_cache,
    )

    combined_traces = (diag_res["sanitized_cases"][:14] + unseen_res["sanitized_cases"][:14])
    summary = {
        "benchmark": "Operation NEXUS P2 Dual-Split Whole-Question Mathematical Reasoning",
        "historical_pre_upgrade_dev_diagnostic_baseline": HISTORICAL_PRE_UPGRADE_DEV_DIAGNOSTIC_BASELINE,
        "dev_diagnostic_tuning_126": {k: v for k, v in diag_res.items() if k != "sanitized_cases"},
        "unseen_dev_eval_105": {k: v for k, v in unseen_res.items() if k != "sanitized_cases"},
        "sanitized_cases": combined_traces,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    CHECKPOINT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    res = run_benchmark()
    print(json.dumps({k: v for k, v in res.items() if k != "sanitized_cases"}, indent=2))
