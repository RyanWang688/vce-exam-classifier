"""Phase VII NOESIS: Fail-Closed Bridge from TITAN ABSOLUTE Visual/Table Crops to VisualMathEvidence."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mie.sapience.world_model import VisualMathEvidence


def _has_upstream_defect(question_record: dict[str, Any]) -> list[str]:
    """Collect explicit upstream TITAN uncertainty or defect markers from titan-evidence/v1."""
    notes: list[str] = []
    ev = question_record.get("evidence")
    if isinstance(ev, dict):
        if ev.get("defects"):
            notes.append(f"evidence_defects:{ev.get('defects')}")
        for fld in ("question", "glyphs", "formula", "structure"):
            val = ev.get(fld)
            if val in ("insufficient_evidence", "known_defect", "conflicted"):
                notes.append(f"evidence_{fld}:{val}")
        if ev.get("unseen"):
            notes.append(f"evidence_unseen:{','.join(str(x) for x in ev['unseen'])}")
    for mprob in question_record.get("math_problems") or []:
        notes.append(f"math_problem:{mprob}")
    return notes


def _parse_inline_discrete_pmf_table(text: str) -> list[tuple[str, str]]:
    """Extract a clean discrete PMF `(x, p(x))` table from LaTeX `\\begin{tabular}` or `\\begin{array}`."""
    m = re.search(r"\\begin\{(?:tabular|array)\}(?:\{[^}]*\})?(.*?)\\end\{(?:tabular|array)\}", text, re.DOTALL)
    if not m:
        return []
    body = m.group(1).replace(r"\hline", "")
    rows = [r.strip() for r in re.split(r"\\\\", body) if r.strip()]
    if len(rows) < 2:
        return []
    cells_0 = [c.strip().strip("$") for c in rows[0].split("&")]
    cells_1 = [c.strip().strip("$") for c in rows[1].split("&")]
    if len(cells_0) != len(cells_1) or len(cells_0) < 3:
        return []
    h0 = cells_0[0].lower().replace(" ", "")
    h1 = cells_1[0].lower().replace(" ", "")
    if h0 not in ("x", "$x$") or ("pr" not in h1 and "p(" not in h1):
        return []
    pairs: list[tuple[str, str]] = []
    for xv, pv in zip(cells_0[1:], cells_1[1:], strict=True):
        if not xv or not pv:
            return []
        pairs.append((xv, pv))
    return pairs


def extract_titan_visual_evidence(question_record: dict[str, Any]) -> VisualMathEvidence | None:
    """Convert raw TITAN bank question fields into an audited `VisualMathEvidence` contract.

    Never fabricates diagram coordinates from raw image crops. Unparsed figure crops preserve
    `asset_refs` and fail closed with `source_verified=False`.
    """
    if not isinstance(question_record, dict):
        return None
    from mie.sapience.world_model import VisualMathEvidence

    asset_refs: list[str] = []
    snap = question_record.get("snapshot_asset")
    if isinstance(snap, str) and snap:
        asset_refs.append(snap)

    figs = question_record.get("figures") or []
    for f in figs:
        if isinstance(f, dict) and isinstance(f.get("image_asset"), str) and f["image_asset"]:
            asset_refs.append(f["image_asset"])

    uncertainty = _has_upstream_defect(question_record)
    has_blocking_defect = any(
        u.startswith(("evidence_defects:", "evidence_question:known_defect", "evidence_formula:insufficient_evidence", "evidence_question:insufficient_evidence"))
        for u in uncertainty
    )

    # 1. Check explicitly provided structured geometric/tabular fields
    raw_points = question_record.get("points") or []
    pts: list[tuple[str, str]] = []
    for pt in raw_points:
        if isinstance(pt, (list, tuple)) and len(pt) == 2:
            pts.append((str(pt[0]), str(pt[1])))

    x_ints = [str(x) for x in (question_record.get("x_intercepts") or [])]
    y_int = str(question_record["y_intercept"]) if question_record.get("y_intercept") is not None else None
    v_asym = [str(x) for x in (question_record.get("vertical_asymptotes") or [])]
    h_asym = [str(x) for x in (question_record.get("horizontal_asymptotes") or [])]
    shaded = [
        (str(iv[0]), str(iv[1]))
        for iv in (question_record.get("shaded_intervals") or [])
        if isinstance(iv, (list, tuple)) and len(iv) == 2
    ]

    discrete_table: list[tuple[str, str]] = []
    raw_dt = question_record.get("discrete_table") or []
    for row in raw_dt:
        if isinstance(row, (list, tuple)) and len(row) == 2:
            discrete_table.append((str(row[0]), str(row[1])))

    if not discrete_table:
        full_text = "\n".join(
            [
                str(question_record.get("text") or ""),
                *(str(sp_item.get("text") or "") for sp_item in (question_record.get("sub_parts") or []) if isinstance(sp_item, dict)),
            ]
        )
        discrete_table = _parse_inline_discrete_pmf_table(full_text)

    if discrete_table and not figs and not has_blocking_defect:
        return VisualMathEvidence(
            points=pts,
            x_intercepts=x_ints,
            y_intercept=y_int,
            vertical_asymptotes=v_asym,
            horizontal_asymptotes=h_asym,
            shaded_intervals=shaded,
            discrete_table=discrete_table,
            notes=["Extracted clean structured discrete probability table from TITAN question record."],
            source_verified=True,
            asset_refs=list(dict.fromkeys(asset_refs)),
            extraction_method="titan_structured_table",
            uncertainty_notes=uncertainty,
        )

    has_structured_geom = bool(pts or x_ints or y_int is not None or v_asym or h_asym or shaded)
    if has_structured_geom and not has_blocking_defect:
        verified_flag = bool(question_record.get("visual_source_verified", False))
        return VisualMathEvidence(
            points=pts,
            x_intercepts=x_ints,
            y_intercept=y_int,
            vertical_asymptotes=v_asym,
            horizontal_asymptotes=h_asym,
            shaded_intervals=shaded,
            discrete_table=discrete_table,
            notes=["Structured diagram primitives supplied from TITAN record."],
            source_verified=verified_flag,
            asset_refs=list(dict.fromkeys(asset_refs)),
            extraction_method="titan_structured_geometry" if verified_flag else "titan_unverified_geometry",
            uncertainty_notes=uncertainty,
        )

    if figs:
        box_notes = [
            f"page={f.get('page')} box_2d={f.get('box_2d')} status={f.get('status')}"
            for f in figs
            if isinstance(f, dict)
        ]
        unc = list(
            dict.fromkeys(
                [
                    *uncertainty,
                    "Raw figure crop/bounding box only; structured coordinates not verified by TITAN diagram parser (fail-closed).",
                ]
            )
        )
        return VisualMathEvidence(
            notes=box_notes,
            discrete_table=discrete_table,
            source_verified=False,
            asset_refs=list(dict.fromkeys(asset_refs)),
            extraction_method="titan_raw_crop_only",
            uncertainty_notes=unc,
        )

    return None


__all__ = ["extract_titan_visual_evidence"]
