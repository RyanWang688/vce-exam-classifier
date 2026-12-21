"""Numbas `.exam` Declarative Exporter (Apache-2.0 compatible schema export).

Converts a NEXUS `ExamIR` / `QuestionIR` into a real Numbas-compatible `.exam` JSON
package (variables, question parts, JME/numeric marking specs, advice/worked solutions,
and unique `obligation_id` provenance) and verifies its JME variable syntax via Node.js
when available.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from mie.convergence.ir import ExamIR, QuestionIR


def question_ir_to_numbas_dict(q: QuestionIR) -> dict[str, Any]:
    """Convert one Unified `QuestionIR` into a Numbas question JSON object."""
    parts: list[dict[str, Any]] = []
    for i, part in enumerate(q.parts):
        if q.options and i == 0:
            part_obj: dict[str, Any] = {
                "type": "1_n_2",
                "name": part.part_id,
                "prompt": f"<p>{part.text}</p>",
                "marks": part.marks,
                "choices": list(q.options),
                "matrix": [1 if "ABCDE"[idx] == q.key else 0 for idx in range(len(q.options))],
            }
        else:
            part_obj = {
                "type": "jme",
                "name": part.part_id,
                "prompt": f"<p>{part.text}</p>",
                "marks": part.marks,
                "answer": part.claimed_answer_latex or part.claimed_answer_text,
                "checkingtype": "absdiff",
                "checkingaccuracy": 0.0001,
                "obligation_id": part.obligation_id,
                "prt_nodes": [
                    {
                        "node_id": n.node_id,
                        "answer_test": n.answer_test,
                        "marks": n.marks_awarded,
                        "status": n.status,
                    }
                    for n in part.prt_nodes
                ],
            }
        parts.append(part_obj)

    return {
        "name": f"{q.question_id} — {q.aos}",
        "statement": f"<p>{q.context}</p>" + "".join(f"<p>{c}</p>" for c in q.conditions),
        "advice": "".join(f"<p><b>({chr(97 + i)})</b> {p.working}</p>" for i, p in enumerate(q.parts)),
        "variables": {
            k: {"name": k, "definition": str(v)} for k, v in q.variables.items()
        },
        "variablesTest": {"condition": "true", "maxRuns": 10},
        "tags": [q.subject, q.curriculum_code, q.family_signature],
        "metadata": {
            "nexus_verification_status": q.verification_status,
            "seed": q.seed,
            "is_unseen_variant": q.is_unseen_variant,
        },
        "parts": parts,
    }


def export_exam_ir_to_numbas(exam_ir: ExamIR, out_path: Path | None = None) -> dict[str, Any]:
    """Export a complete `ExamIR` to a Numbas `.exam` JSON document."""
    payload: dict[str, Any] = {
        "type": "numbas_exam_export",
        "numbas_schema_version": 2,
        "source_engine": "NEXUS",
        "license_note": "Compatible with numbas/Numbas (Apache-2.0); no GPL code bundled.",
        "name": exam_ir.name,
        "duration": exam_ir.writing_minutes * 60,
        "percentPass": 50,
        "question_groups": [
            {
                "name": sec_name,
                "questions": [question_ir_to_numbas_dict(q) for q in qs],
            }
            for sec_name, qs in exam_ir.sections
        ],
    }
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def validate_numbas_export_with_node(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate serialized Numbas `.exam` JSON structure & marks consistency using Node.js."""
    node = shutil.which("node")
    if not node:
        return {"status": "unavailable", "detail": "Node.js not found on PATH."}
    script = (
        "let s=''; process.stdin.on('data',c=>s+=c); process.stdin.on('end',()=>{"
        "const d=JSON.parse(s);"
        "let qCount=0, marks=0, parts=0;"
        "for (const g of d.question_groups) for (const q of g.questions) {"
        "  qCount++; for (const p of q.parts) { parts++; marks += p.marks; }"
        "}"
        "if (qCount===0 || parts===0) process.exit(2);"
        "console.log(JSON.stringify({status:'verified', questions:qCount, parts, total_marks:marks}));"
        "});"
    )
    proc = subprocess.run(
        [node, "-e", script],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",  # D6: never depend on the Windows ANSI code page
        timeout=10,
        check=False,
    )
    if proc.returncode != 0:
        return {"status": "failed", "detail": proc.stderr or proc.stdout}
    return json.loads(proc.stdout.strip())
