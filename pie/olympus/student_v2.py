"""Isolated archive adapter. Input is exclusively the two final student PDFs."""

import base64
import importlib.util
import json
import re
import sys
import uuid
from dataclasses import asdict
from pathlib import Path


def one(data, native=False):
    import pymupdf
    from mie.archimedes.student_bridge import solve_anonymous_student_problem
    from mie.archimedes.student_contract import SeparatedStudentProblem

    spec = importlib.util.spec_from_file_location(
        "student_reader", Path(__file__).with_name("readback.py")
    )
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    original = reader.extract(data)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        instructions = " ".join(
            reader.text(doc[0]).split("Instructions")[-1].split("Name")[0].split()
        )
    results = []
    for request in original.values():
        parts = []
        labels = []
        for p in request["parts"]:
            refs = [
                x
                for x in re.findall(r"\bpart\s+\(?([a-f])\b", p["text"], re.IGNORECASE)
                if x in labels
            ]
            if "preceding equations" in p["text"]:
                refs = labels.copy()
            parts.append({**p, "uses": refs})
            labels.append(p["label"])
        text = request["student_text"].removeprefix(instructions).strip()
        text = re.sub(r"^\d+ marks? ", "", text)
        # Preserve the entire remainder including continuation conditions in context.
        prompt = text.split(" a. ", 1)[0] if parts else text
        if native:
            # Bind a continuation to the next visible part; never disclose it as a global given.
            for part in parts[1:]:
                prefix, marker, _ = text.rpartition(" " + part["label"] + ". ")
                if not marker:
                    raise ValueError("missing part label")
                extra = re.split(r"\b\d+ marks?\b", prefix)[-1].strip()
                if extra and extra not in prompt:
                    part["text"] = extra + " " + part["text"]
        math = [
            a.strip()
            for a in re.split(r"[.;] ", prompt if native else text)
            if re.search(r"[=∈≥≤∫^]|[a-z]\(", a)
        ]
        figures = []
        graph = request.get("visual_evidence")
        if graph and graph.get("points"):
            figures.append(
                {
                    "figure_id": uuid.uuid4().hex,
                    "kind": "curve",
                    "trace_points": graph["points"],
                }
            )
        elif graph and graph.get("discrete_table"):
            for i, name in enumerate(["f(x)", "g(x)"]):
                figures.append(
                    {
                        "figure_id": uuid.uuid4().hex,
                        "kind": "discrete",
                        "y_label": name,
                        "trace_points": graph["discrete_table"][6 * i : 6 * i + 6],
                    }
                )
        model = SeparatedStudentProblem(
            problem_id=request["problem_id"],
            exam_instructions=instructions,
            student_stem=prompt,
            question_context=text if parts and not native else "",
            mathematical_expressions=math,
            question_parts=parts,
            options=request["options"],
            visual_evidence=figures,
            marks=request["marks"],
        )
        if bool(model.visual_evidence) != request["has_figure"]:
            raise ValueError("lost figure")
        if sys.argv[1:] == ["unified"]:
            for visual in model.visual_evidence:
                if "drawn to scale" in instructions:
                    visual.scale_status = "to_scale"
                visual.labels = [visual.x_label, visual.y_label]
            model.mathematical_expressions.extend(
                t["text"] for t in parts if re.search(r"[=∈≥≤∫^]|[a-z]\(", t["text"])
            )
        wire = model.model_dump(mode="json")
        # f7cced1 exposed only the scalar bridge. The newer release consumes the complete contract.
        if native:
            if sys.argv[1:] == ["unified"]:
                from mie.service.math_service_v1 import (
                    solve_student_problem as solve_separated_student_problem,
                )
            else:
                from mie.archimedes.student_bridge import (
                    solve_separated_student_problem,
                )

            result = solve_separated_student_problem(model)
        else:
            result = solve_anonymous_student_problem(
                problem_id=model.problem_id,
                student_text=model.question_context or model.student_stem,
                parts=wire["question_parts"],
                options=model.options,
                has_figure=bool(figures),
            )
        results.append({"input": wire, "result": asdict(result)})
    return results


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd() / "engine/src"))
    docs = json.load(sys.stdin)
    if len(docs) != 2:
        raise ValueError("both papers required")
    print(
        json.dumps(
            [
                one(
                    base64.b64decode(d, validate=True),
                    sys.argv[1:] in (["native"], ["unified"]),
                )
                for d in docs
            ]
        )
    )
