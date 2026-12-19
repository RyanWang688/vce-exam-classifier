"""Phase XI: Exact-Coordinate Vector SVG Diagram Engine & Separated Student/Teacher PDF Publisher."""

from __future__ import annotations

import html
import math
import re
import subprocess
from pathlib import Path
from typing import Any, Literal

import numpy as np
import sympy as sp
from pydantic import Field

from mie.data.schemas import StrictModel

_HEADLESS_BROWSER_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def find_headless_pdf_browser() -> Path | None:
    """Locate local headless Chromium/Chrome/Edge executable for offline HTML-to-PDF rendering."""
    for p in _HEADLESS_BROWSER_CANDIDATES:
        if p.exists():
            return p
    return None


class MathVisualSpec(StrictModel):
    """Structured pedagogical mathematical visual specification rendered deterministically as vector SVG/table."""

    kind: Literal["none", "function_plot", "shaded_area", "argand_circle", "right_triangle", "normal_curve", "data_table"] = "none"
    title: str = ""
    expr: str = "x**2 - 4"
    x_min: float = -3.0
    x_max: float = 5.0
    y_min: float = -4.0
    y_max: float = 8.0
    shade_a: float | None = None
    shade_b: float | None = None
    x_label: str = "x"
    y_label: str = "y"
    center_re: float = 0.0
    center_im: float = 2.0
    radius: float = 2.0
    tri_base_label: str = "b"
    tri_height_label: str = "h"
    tri_hyp_label: str = "c"
    tri_angle_label: str = "θ"
    norm_mu: float = 50.0
    norm_sigma: float = 10.0
    table_headers: list[str] = Field(default_factory=list)
    table_rows: list[list[str]] = Field(default_factory=list)
    caption: str = ""


def _safe_eval_expr(expr_str: str, xs: np.ndarray) -> np.ndarray | None:
    """Safely evaluate 1D real math expression over numpy vector `xs` using SymPy lambdify."""
    s = (expr_str or "x").strip().replace("^", "**")
    s = re.sub(r"(\d)\s*([a-zA-Z(])", r"\1*\2", s)
    s = s.replace("\\sin", "sin").replace("\\cos", "cos").replace("\\tan", "tan").replace("\\ln", "log").replace("\\exp", "exp")
    x = sp.Symbol("x", real=True)
    try:
        sym = sp.sympify(s, locals={"x": x, "pi": sp.pi, "e": sp.E, "E": sp.E, "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt})
        fn = sp.lambdify(x, sym, modules=["numpy"])
        with np.errstate(all="ignore"):
            ys = np.asarray(fn(xs), dtype=np.float64)
        if ys.ndim == 0:
            ys = np.full_like(xs, float(ys), dtype=np.float64)
        return ys
    except Exception:
        return None


def _clean_latex_to_text(raw: str) -> str:
    """Convert inline LaTeX markers gently into clean Unicode/readable HTML while keeping formulas legible."""
    t = str(raw or "")
    t = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", t)
    t = re.sub(r"\\sqrt\{([^{}]+)\}", r"√(\1)", t)
    for k, v in (
        (r"\le", "≤"),
        (r"\ge", "≥"),
        (r"\neq", "≠"),
        (r"\implies", "⇒"),
        (r"\cdot", "·"),
        (r"\times", "×"),
        (r"\pi", "π"),
        (r"\theta", "θ"),
        (r"\infty", "∞"),
        (r"\in", "∈"),
        (r"\setminus", " \\ "),
        (r"\Pr", "Pr"),
        (r"\mathrm{E}", "E"),
        (r"\mathrm{Var}", "Var"),
        (r"\mathrm{Arg}", "Arg"),
        (r"\ln", "ln"),
        (r"\log_e", "ln"),
        (r"\sin", "sin"),
        (r"\cos", "cos"),
        (r"\tan", "tan"),
        (r"^\circ", "°"),
    ):
        t = t.replace(k, v)
    t = t.replace(r"\(", "").replace(r"\)", "").replace(r"\[", "").replace(r"\]", "")
    t = t.replace("$", "")
    return html.escape(t).replace("\n", "<br/>")


def render_math_visual_svg(spec: MathVisualSpec | None) -> str:
    """Render deterministic, high-contrast vector SVG diagram or bordered HTML table."""
    if spec is None or spec.kind == "none":
        return ""

    e = html.escape
    if spec.kind == "data_table":
        hdrs = spec.table_headers or ["Category", "Value"]
        rows = spec.table_rows or [["Row 1", "—"], ["Row 2", "—"]]
        th = "".join(f"<th>{_clean_latex_to_text(h)}</th>" for h in hdrs)
        trs = "".join(
            "<tr>" + "".join(f"<td>{_clean_latex_to_text(c)}</td>" for c in r) + "</tr>"
            for r in rows
        )
        cap = f"<figcaption>{_clean_latex_to_text(spec.caption)}</figcaption>" if spec.caption else ""
        return (
            f"<figure class='math-visual'><div class='vis-title'>{e(spec.title)}</div>"
            f"<table class='data-tbl'><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>{cap}</figure>"
        )

    W, H = 430.0, 240.0
    pad = 36.0

    def _map_xy(xv: float, yv: float, x0: float, x1: float, y0: float, y1: float) -> tuple[float, float]:
        px = pad + ((xv - x0) / max(1e-6, x1 - x0)) * (W - 2 * pad)
        py = (H - pad) - ((yv - y0) / max(1e-6, y1 - y0)) * (H - 2 * pad)
        return px, py

    body: list[str] = [f"<rect x='0' y='0' width='{W}' height='{H}' fill='#ffffff' stroke='#d8e0ec' rx='6'/>"]

    if spec.kind in ("function_plot", "shaded_area", "normal_curve"):
        if spec.kind == "normal_curve":
            mu = float(spec.norm_mu)
            sig = max(0.1, float(spec.norm_sigma))
            x0, x1 = mu - 3.6 * sig, mu + 3.6 * sig
            xs = np.linspace(x0, x1, 240)
            ys = (1.0 / (sig * math.sqrt(2.0 * math.pi))) * np.exp(-0.5 * ((xs - mu) / sig) ** 2)
            y0, y1 = 0.0, float(np.max(ys)) * 1.18
            sa = (mu - sig) if spec.shade_a is None else float(spec.shade_a)
            sb = (mu + sig) if spec.shade_b is None else float(spec.shade_b)
        else:
            x0, x1 = float(spec.x_min), float(spec.x_max)
            if x1 <= x0:
                x0, x1 = -3.0, 5.0
            xs = np.linspace(x0, x1, 240)
            ys = _safe_eval_expr(spec.expr, xs)
            if ys is None:
                ys = xs * 0.0
            y0, y1 = float(spec.y_min), float(spec.y_max)
            if y1 <= y0:
                y0, y1 = -4.0, 8.0
            sa = spec.shade_a
            sb = spec.shade_b

        # Subtle grid + axes
        for gx in np.linspace(x0, x1, 7):
            px, _ = _map_xy(float(gx), y0, x0, x1, y0, y1)
            body.append(f"<line x1='{px:.1f}' y1='{pad:.1f}' x2='{px:.1f}' y2='{H-pad:.1f}' stroke='#eef2f7' stroke-width='1'/>")
        for gy in np.linspace(y0, y1, 6):
            _, py = _map_xy(x0, float(gy), x0, x1, y0, y1)
            body.append(f"<line x1='{pad:.1f}' y1='{py:.1f}' x2='{W-pad:.1f}' y2='{py:.1f}' stroke='#eef2f7' stroke-width='1'/>")

        ax_x0, ax_y0 = _map_xy(x0, 0.0 if y0 <= 0.0 <= y1 else y0, x0, x1, y0, y1)
        ax_x1, _ = _map_xy(x1, 0.0 if y0 <= 0.0 <= y1 else y0, x0, x1, y0, y1)
        ay_x, ay_y0 = _map_xy(0.0 if x0 <= 0.0 <= x1 else x0, y0, x0, x1, y0, y1)
        _, ay_y1 = _map_xy(0.0 if x0 <= 0.0 <= x1 else x0, y1, x0, x1, y0, y1)
        body.append(f"<line x1='{ax_x0:.1f}' y1='{ax_y0:.1f}' x2='{ax_x1:.1f}' y2='{ax_y0:.1f}' stroke='#334155' stroke-width='1.5'/>")
        if spec.kind != "normal_curve":
            body.append(f"<line x1='{ay_x:.1f}' y1='{ay_y0:.1f}' x2='{ay_x:.1f}' y2='{ay_y1:.1f}' stroke='#334155' stroke-width='1.5'/>")
        body.append(f"<text x='{ax_x1 - 6:.1f}' y='{ax_y0 - 6:.1f}' font-size='11' font-family='Georgia,serif' fill='#1e293b'>{e(spec.x_label)}</text>")
        if spec.kind != "normal_curve":
            body.append(f"<text x='{ay_x + 6:.1f}' y='{ay_y1 + 10:.1f}' font-size='11' font-family='Georgia,serif' fill='#1e293b'>{e(spec.y_label)}</text>")

        # Shaded region if requested
        if (spec.kind in ("shaded_area", "normal_curve")) and sa is not None and sb is not None and sb > sa:
            mask = (xs >= sa) & (xs <= sb) & np.isfinite(ys)
            if np.any(mask):
                sx_pts = xs[mask]
                sy_pts = np.clip(ys[mask], y0, y1)
                poly_pts: list[str] = []
                p_start = _map_xy(float(sx_pts[0]), 0.0 if y0 <= 0.0 <= y1 else y0, x0, x1, y0, y1)
                poly_pts.append(f"{p_start[0]:.1f},{p_start[1]:.1f}")
                for xx, yy in zip(sx_pts, sy_pts, strict=True):
                    px, py = _map_xy(float(xx), float(yy), x0, x1, y0, y1)
                    poly_pts.append(f"{px:.1f},{py:.1f}")
                p_end = _map_xy(float(sx_pts[-1]), 0.0 if y0 <= 0.0 <= y1 else y0, x0, x1, y0, y1)
                poly_pts.append(f"{p_end[0]:.1f},{p_end[1]:.1f}")
                body.append(f"<polygon points='{' '.join(poly_pts)}' fill='rgba(37, 99, 235, 0.22)' stroke='none'/>")
                body.append(f"<text x='{p_start[0]:.1f}' y='{H-pad+14:.1f}' text-anchor='middle' font-size='10' fill='#1e3a8a'>{sa:.2g}</text>")
                body.append(f"<text x='{p_end[0]:.1f}' y='{H-pad+14:.1f}' text-anchor='middle' font-size='10' fill='#1e3a8a'>{sb:.2g}</text>")

        # Curve polyline split cleanly on inf/out-of-bounds
        seg: list[str] = []
        for xx, yy in zip(xs, ys, strict=True):
            if np.isfinite(yy) and (y0 - 0.5) <= yy <= (y1 + 0.5):
                px, py = _map_xy(float(xx), float(max(y0, min(y1, yy))), x0, x1, y0, y1)
                seg.append(f"{px:.1f},{py:.1f}")
            elif len(seg) >= 2:
                body.append(f"<polyline points='{' '.join(seg)}' fill='none' stroke='#1d4ed8' stroke-width='2.2'/>")
                seg = []
        if len(seg) >= 2:
            body.append(f"<polyline points='{' '.join(seg)}' fill='none' stroke='#1d4ed8' stroke-width='2.2'/>")

        if spec.kind == "normal_curve":
            mu = float(spec.norm_mu)
            px_m, _ = _map_xy(mu, 0.0, x0, x1, y0, y1)
            body.append(f"<line x1='{px_m:.1f}' y1='{pad:.1f}' x2='{px_m:.1f}' y2='{H-pad:.1f}' stroke='#64748b' stroke-dasharray='4,3'/>")
            body.append(f"<text x='{px_m:.1f}' y='{H-pad+14:.1f}' text-anchor='middle' font-size='10' fill='#0f172a'>μ={mu:g}</text>")

    elif spec.kind == "argand_circle":
        cx, cy, r = float(spec.center_re), float(spec.center_im), max(0.2, float(spec.radius))
        lim = max(abs(cx) + r, abs(cy) + r, 4.0) * 1.25
        x0, x1, y0, y1 = -lim, lim, -lim, lim
        ox, oy = _map_xy(0.0, 0.0, x0, x1, y0, y1)
        body.append(f"<line x1='{pad:.1f}' y1='{oy:.1f}' x2='{W-pad:.1f}' y2='{oy:.1f}' stroke='#334155' stroke-width='1.5'/>")
        body.append(f"<line x1='{ox:.1f}' y1='{pad:.1f}' x2='{ox:.1f}' y2='{H-pad:.1f}' stroke='#334155' stroke-width='1.5'/>")
        body.append(f"<text x='{W-pad-14:.1f}' y='{oy-6:.1f}' font-size='11' fill='#1e293b'>Re(z)</text>")
        body.append(f"<text x='{ox+6:.1f}' y='{pad+10:.1f}' font-size='11' fill='#1e293b'>Im(z)</text>")
        px_c, py_c = _map_xy(cx, cy, x0, x1, y0, y1)
        rx = (r / (2.0 * lim)) * (W - 2 * pad)
        ry = (r / (2.0 * lim)) * (H - 2 * pad)
        body.append(f"<ellipse cx='{px_c:.1f}' cy='{py_c:.1f}' rx='{rx:.1f}' ry='{ry:.1f}' fill='rgba(37,99,235,0.12)' stroke='#1d4ed8' stroke-width='2.2'/>")
        body.append(f"<circle cx='{px_c:.1f}' cy='{py_c:.1f}' r='3.5' fill='#dc2626'/>")
        body.append(f"<text x='{px_c+6:.1f}' y='{py_c-5:.1f}' font-size='10.5' fill='#dc2626'>({cx:g}, {cy:g}) r={r:g}</text>")

    elif spec.kind == "right_triangle":
        bx, by = 95.0, 195.0
        tx, ty = 325.0, 195.0
        hx, hy = 325.0, 58.0
        body.append(f"<polygon points='{bx},{by} {tx},{ty} {hx},{hy}' fill='rgba(37,99,235,0.08)' stroke='#1d4ed8' stroke-width='2.2'/>")
        body.append(f"<rect x='{tx-14}' y='{ty-14}' width='14' height='14' fill='none' stroke='#334155' stroke-width='1.3'/>")
        body.append(f"<text x='{(bx+tx)/2:.1f}' y='{by+18:.1f}' text-anchor='middle' font-size='12' fill='#0f172a'>{e(spec.tri_base_label)}</text>")
        body.append(f"<text x='{tx+12:.1f}' y='{(ty+hy)/2:.1f}' font-size='12' fill='#0f172a'>{e(spec.tri_height_label)}</text>")
        body.append(f"<text x='{(bx+hx)/2 - 22:.1f}' y='{(by+hy)/2 - 8:.1f}' font-size='12' fill='#1e3a8a'>{e(spec.tri_hyp_label)}</text>")
        body.append(f"<text x='{bx+36:.1f}' y='{by-10:.1f}' font-size='11.5' fill='#b91c1c'>{e(spec.tri_angle_label)}</text>")

    cap_h = f"<figcaption>{_clean_latex_to_text(spec.caption)}</figcaption>" if spec.caption else ""
    title_h = f"<div class='vis-title'>{e(spec.title)}</div>" if spec.title else ""
    svg = f"<svg viewBox='0 0 {W:.0f} {H:.0f}' width='{W:.0f}' height='{H:.0f}' xmlns='http://www.w3.org/2000/svg'>{''.join(body)}</svg>"
    return f"<figure class='math-visual'>{title_h}{svg}{cap_h}</figure>"


_BASE_CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
body { font-family: "Times New Roman", Georgia, serif; font-size: 11pt; line-height: 1.48; color: #111827; max-width: 780px; margin: 0 auto; }
h1, h2, h3 { font-family: "Segoe UI", Arial, sans-serif; color: #0f294a; }
.exam-cover { border: 2px solid #0f294a; border-radius: 6px; padding: 14px 18px; margin-bottom: 18px; background: #f8fafc; }
.exam-cover h1 { margin: 0 0 4px 0; font-size: 16pt; }
.meta-row { font-family: "Segoe UI", Arial, sans-serif; font-size: 9.5pt; color: #334155; margin-top: 6px; }
.instructions { border-left: 4px solid #1d4ed8; background: #eff6ff; padding: 8px 12px; font-size: 9.8pt; margin-bottom: 16px; }
.qblock { border-bottom: 1px solid #e2e8f0; padding: 10px 0 14px 0; break-inside: avoid; }
.qhead { display: flex; justify-content: space-between; font-family: "Segoe UI", Arial, sans-serif; font-weight: 700; font-size: 11pt; color: #0f294a; margin-bottom: 6px; }
.qbody { margin-bottom: 8px; }
.parts { list-style: none; padding-left: 12px; margin: 6px 0; }
.parts li { margin-bottom: 8px; }
.opts { list-style: none; padding-left: 14px; margin: 6px 0; }
.opts li { margin-bottom: 3px; }
.workbox { border: 1px dashed #cbd5e1; border-radius: 4px; height: 48px; margin-top: 8px; }
.math-visual { margin: 10px 0; text-align: center; break-inside: avoid; }
.vis-title { font-family: "Segoe UI", Arial, sans-serif; font-size: 9.5pt; font-weight: 600; color: #334155; margin-bottom: 4px; }
figcaption { font-size: 9pt; color: #475569; margin-top: 3px; font-style: italic; }
table.data-tbl, table.audit-tbl { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 9.5pt; }
table.data-tbl th, table.data-tbl td, table.audit-tbl th, table.audit-tbl td { border: 1px solid #94a3b8; padding: 5px 8px; text-align: left; }
table.data-tbl th, table.audit-tbl th { background: #e2e8f0; font-family: "Segoe UI", Arial, sans-serif; }
.tcard { border: 1px solid #cbd5e1; border-radius: 6px; padding: 10px 14px; margin-bottom: 12px; break-inside: avoid; background: #fcfcfd; }
.badge { display: inline-block; padding: 2px 7px; border-radius: 4px; font-family: "Segoe UI", Arial, sans-serif; font-size: 8.5pt; font-weight: 600; }
.b-ok { background: #dcfce7; color: #166534; }
.b-warn { background: #fef3c7; color: #92400e; }
.b-bad { background: #fee2e2; color: #991b1b; }
"""


def render_student_exam_html(spec: Any, traces: list[Any]) -> str:
    """Render STRICTLY STUDENT-ONLY printable HTML (zero answers, zero solutions, zero rubrics)."""
    e = html.escape
    sections: list[str] = []
    has_sec_b = any(tr.final_author.question_type.value == "multiple choice" for tr in traces) and any(
        tr.final_author.question_type.value != "multiple choice" for tr in traces
    ) and spec.track_id == "vce_mm_exam2"

    in_sec_b = False
    if has_sec_b:
        sections.append("<h2>Section A — Multiple-Choice Questions (20 Marks)</h2>")

    for idx, tr in enumerate(traces, start=1):
        d = tr.final_author
        p = d.problem
        if has_sec_b and (not in_sec_b) and d.question_type.value != "multiple choice":
            in_sec_b = True
            sections.append("<div style='page-break-before: always;'></div><h2>Section B — Extended-Response Questions (60 Marks)</h2>")

        vis_h = render_math_visual_svg(d.visual_spec)
        parts_h = "".join(
            f"<li><strong>({e(pt.label)})</strong> [{pt.marks} mark{'s' if pt.marks != 1 else ''}] {_clean_latex_to_text(pt.text)}</li>"
            for pt in p.parts
        )
        opts_h = "".join(f"<li>{_clean_latex_to_text(o)}</li>" for o in p.options)
        work_h = "" if p.options else f"<div class='workbox' style='height:{min(140, 26 + 18 * p.marks)}px'></div>"
        q_num = idx if not in_sec_b else idx - 20
        sections.append(
            f"<div class='qblock'><div class='qhead'><span>Question {q_num}</span><span>{p.marks} mark{'s' if p.marks != 1 else ''}</span></div>"
            f"<div class='qbody'>{_clean_latex_to_text(p.stem)}</div>{vis_h}"
            f"{f'<ul class=parts>{parts_h}</ul>' if parts_h else ''}"
            f"{f'<ul class=opts>{opts_h}</ul>' if opts_h else ''}"
            f"{work_h}</div>"
        )

    instr = (
        "Answer ALL questions in the spaces provided. In all questions where more than 1 mark is available, "
        "appropriate working MUST be shown. Unless otherwise specified, give exact values."
    )
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{e(spec.title)} (Student Paper)</title>"
        f"<style>{_BASE_CSS}</style></head><body>"
        f"<div class='exam-cover'><h1>{e(spec.title)} — STUDENT EXAMINATION PAPER</h1>"
        f"<div>{e(spec.subtitle)}</div>"
        f"<div class='meta-row'>Target Cohort: <strong>{e(spec.grade_level)}</strong> · Total Questions: <strong>{len(traces)}</strong> · Total Marks: <strong>{sum(t.final_author.marks for t in traces)}</strong></div></div>"
        f"<div class='instructions'><strong>Instructions:</strong> {e(instr)}</div>"
        f"{''.join(sections)}</body></html>"
    )


def render_teacher_guide_html(spec: Any, exam_res: Any) -> str:
    """Render COMPLETE TEACHER EDITION with solutions, alternative methods, rubrics, IRT difficulty & autonomous audit."""
    e = html.escape
    cards: list[str] = []
    audit_rows: list[str] = []

    for idx, tr in enumerate(exam_res.items, start=1):
        d = tr.final_author
        p = d.problem
        mg = "".join(f"<li>{_clean_latex_to_text(m)}</li>" for m in d.marking_guide)
        errs = "; ".join(html.escape(x) for x in d.common_student_errors)
        ans_str = "; ".join(f"{k}: {_clean_latex_to_text(v)}" for k, v in d.expected_final_answers.items())
        v_badge = "b-ok" if tr.after_math_status == "independently_verified" else "b-warn"
        p_badge = "b-ok" if tr.after_ped_verdict == "publishable" else "b-bad"

        cards.append(
            f"<div class='tcard'><h3>Question {idx} ({p.marks}m · {e(d.slot_id)} · Origin: {e(d.origin)})</h3>"
            f"<p><strong>Prompt:</strong> {_clean_latex_to_text(p.stem)}</p>"
            f"<p><strong>Final Answer(s):</strong> {ans_str}</p>"
            f"<p><strong>Worked Solution:</strong> {_clean_latex_to_text(d.worked_solution)}</p>"
            f"{f'<p><strong>Alternative Method:</strong> {_clean_latex_to_text(d.alternative_solution)}</p>' if d.alternative_solution else ''}"
            f"<div><strong>Marking Rubric:</strong><ul>{mg}</ul></div>"
            f"<p><strong>Common Student Errors:</strong> {errs}</p>"
            f"<p><strong>Psychometrics & Originality:</strong> Facility <code>{tr.after_facility:.1%}</code> "
            f"(<code>{e(tr.after_difficulty_3class)}</code>, Tier <code>{e(tr.after_tier)}</code>, Teacher Score <code>{tr.after_score:.2f}/5.0</code>, "
            f"Max Dev Bank Cosine Sim <code>{tr.max_dev_cosine_sim:.3f}</code>) | "
            f"<span class='badge {v_badge}'>{e(tr.after_math_status)}</span> "
            f"<span class='badge {p_badge}'>{e(tr.after_ped_verdict)}</span></p></div>"
        )
        audit_rows.append(
            f"<tr><td>{idx}</td><td><code>{e(d.slot_id)}</code></td>"
            f"<td>{e(tr.before_math_status)} / {e(tr.before_ped_verdict)} ({tr.before_score:.2f})</td>"
            f"<td>{e(tr.after_math_status)} / {e(tr.after_ped_verdict)} ({tr.after_score:.2f})</td>"
            f"<td>{tr.revision_count}</td>"
            f"<td>{e('; '.join(tr.before_defects[:2]) or 'Passed first pass')}</td></tr>"
        )

    qm = exam_res.metrics
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{e(spec.title)} (Teacher Edition)</title>"
        f"<style>{_BASE_CSS}</style></head><body>"
        f"<div class='exam-cover'><h1>{e(spec.title)} — TEACHER MARKING GUIDE & AUDIT EDITION</h1>"
        f"<div>{e(spec.subtitle)}</div>"
        f"<div class='meta-row'>Publishable Before -> After: <strong>{qm.publishable_before}/{len(exam_res.items)} &rarr; {qm.publishable_after}/{len(exam_res.items)}</strong> | "
        f"Independently Verified: <strong>{qm.independently_verified_after}/{len(exam_res.items)}</strong> | "
        f"Mean Score: <strong>{qm.mean_score_after:.2f}/5.0</strong> | "
        f"E/M/H Counts: <strong>{qm.easy_count}/{qm.medium_count}/{qm.hard_count}</strong> | "
        f"Mean Originality MaxSim: <strong>{qm.mean_max_dev_cosine:.3f}</strong></div></div>"
        f"<h2>Part I — Solutions, Alternative Methods &amp; Marking Criteria</h2>{''.join(cards)}"
        f"<div style='page-break-before: always;'></div><h2>Part II — Autonomous NEXUS &harr; ATHENA Verification &amp; Revision Audit</h2>"
        f"<table class='audit-tbl'><thead><tr><th>#</th><th>Slot</th><th>Initial Pass</th><th>Final Pass</th><th>Revs</th><th>Critique Notes</th></tr></thead>"
        f"<tbody>{''.join(audit_rows)}</tbody></table></body></html>"
    )


def html_to_pdf(html_path: Path, pdf_path: Path, browser_path: Path | None = None) -> bool:
    """Render HTML file to clean A4 PDF locally via headless Chrome or Edge."""
    exe = browser_path or find_headless_pdf_browser()
    if exe is None:
        return False
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()
    cmd = [
        str(exe),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path.resolve()}",
        uri,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60.0, check=False)
    return res.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 4096


def publish_separated_exam_pdfs(
    spec: Any,
    exam_res: Any,
    out_dir: Path,
    stem_name: str,
) -> dict[str, str]:
    """Publish strictly separated Student & Teacher HTML + PDF documents and verify zero answer leak."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stu_html_p = out_dir / f"{stem_name}_STUDENT.html"
    tch_html_p = out_dir / f"{stem_name}_TEACHER.html"
    stu_pdf_p = out_dir / f"{stem_name}_STUDENT.pdf"
    tch_pdf_p = out_dir / f"{stem_name}_TEACHER.pdf"

    stu_html = render_student_exam_html(spec, exam_res.items)
    tch_html = render_teacher_guide_html(spec, exam_res)
    # Separation guard: ensure Teacher-only headers never appear inside Student edition
    for forbidden in ("TEACHER MARKING GUIDE", "Worked Solution:", "Marking Rubric:", "blind_solver"):
        assert forbidden not in stu_html, f"Answer leakage detected in student HTML: {forbidden}"

    stu_html_p.write_text(stu_html, encoding="utf-8")
    tch_html_p.write_text(tch_html, encoding="utf-8")
    stu_ok = html_to_pdf(stu_html_p, stu_pdf_p)
    tch_ok = html_to_pdf(tch_html_p, tch_pdf_p)
    return {
        "student_html": str(stu_html_p),
        "teacher_html": str(tch_html_p),
        "student_pdf": str(stu_pdf_p) if stu_ok else "",
        "teacher_pdf": str(tch_pdf_p) if tch_ok else "",
        "pdfs_rendered": str(bool(stu_ok and tch_ok)),
    }
