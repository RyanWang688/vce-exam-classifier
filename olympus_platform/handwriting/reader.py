"""Read handwritten mathematics from page images (olympus-handwriting/1).

The reader transcribes; it never solves. The prompt forbids completing or correcting mathematics, the reply is
schema-checked JSON, and every line carries its own confidence and page region so a teacher can compare it with
the original image. Writing that cannot be tied to a printed question label is returned as `unmatched`.
"""

from __future__ import annotations

import io

READER = "olympus-handwriting/1"
PROMPT_VERSION = "read-v1"
MAX_EDGE = 1568

_S = {"type": "string"}
READ_SCHEMA = {
    "type": "object",
    "properties": {
        "page_label": _S,
        "parts": {"type": "array", "items": {"type": "object", "properties": {
            "question": _S, "part": _S,
            "lines": {"type": "array", "items": {"type": "object", "properties": {
                "text": _S, "confidence": {"type": "number"}, "crossed_out": {"type": "boolean"},
                "box": {"type": "array", "items": {"type": "number"}}},
                "required": ["text", "confidence", "crossed_out", "box"], "additionalProperties": False}},
            "final_answer": _S, "final_confidence": {"type": "number"}, "illegible": {"type": "boolean"}, "blank": {"type": "boolean"}},
            "required": ["question", "part", "lines", "final_answer", "final_confidence", "illegible", "blank"],
            "additionalProperties": False}},
        "unmatched": {"type": "array", "items": {"type": "object", "properties": {"text": _S, "box": {"type": "array", "items": {"type": "number"}}},
                                                  "required": ["text", "box"], "additionalProperties": False}},
    },
    "required": ["page_label", "parts", "unmatched"],
    "additionalProperties": False,
}

SYSTEM = """You transcribe a student's handwritten mathematics from a photographed or scanned exam answer page.
Rules:
- Transcribe EXACTLY what is written, including mistakes. Never correct, complete, simplify or improve the mathematics,
  never add a step the student did not write, never fill in a missing answer.
- Write mathematics as plain linear text: fractions as (a)/(b), powers as x^2 or e^(2x), roots as sqrt(x), logs as
  log_e(x) or ln(x), integrals as int_0^2 (f(x)) dx, derivatives as f'(x) or dy/dx, intervals as [a, b) etc.,
  inequalities with <=, >=, sets with { }.
- Link writing to the printed question and part labels on the page (e.g. "Question 3", "b."). Use the question number
  and part letter exactly as printed. Writing you cannot link goes in `unmatched`.
- Each written line is one entry with its own confidence (0-1) and its box [x0, y0, x1, y1] as fractions of the page.
- Struck-through or scribbled-out work: transcribe it if you can and set crossed_out true.
- final_answer: the student's final answer for the part (boxed, underlined, labelled, or else the last line that is not
  crossed out), transcribed exactly; "" if there is none. final_confidence is your confidence in that transcription.
- illegible: true when the final answer cannot be read reliably. blank: true when the answer space is empty.
- For multiple-choice answer sheets: one entry per question with part "", final_answer the filled letter
  (or "" if none, or "?" if more than one is filled)."""


def page_images(data: bytes, media_type: str) -> list[tuple[str, bytes]]:
    """PDF or image bytes -> list of (media_type, PNG/JPEG bytes) scaled to the reader's size limit."""
    from PIL import Image

    out = []
    if media_type == "application/pdf":
        import fitz

        doc = fitz.open(stream=data, filetype="pdf")
        for pg in doc:
            pix = pg.get_pixmap(dpi=150)
            out.append(("image/png", pix.tobytes("png")))
    else:
        out.append((media_type, data))
    res = []
    for mt, b in out:
        im = Image.open(io.BytesIO(b)).convert("RGB")
        s = MAX_EDGE / max(im.size)
        if s < 1:
            im = im.resize((round(im.size[0] * s), round(im.size[1] * s)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        res.append(("image/jpeg", buf.getvalue()))
    return res


def read_page(gw, image: tuple[str, bytes], expected: list[str], *, school_id: str, data_classes, envelope=None, route=None):
    from olympus_platform.gateway.tasks import run_task

    prompt = ("Printed question/part labels that may appear on this page: " + ", ".join(expected) +
              "\nTranscribe the page into the JSON schema.")
    r = run_task(gw, "handwriting_read", school_id=school_id, prompt=prompt, system=SYSTEM, schema=READ_SCHEMA,
                 data_classes=data_classes, images=[image], prompt_version=PROMPT_VERSION, learner_envelope=envelope, route=route)
    return r.data, {"model": r.model, "ledger": r.ledger_id, "cost": r.cost_usd}
