"""Examiner review of OLYMPUS-generated papers by a hosted model, before a teacher sees them.

The solver checks keys (ADR-0011/0014), but not whether a question is well posed. This asks a model, acting as a
senior VCE Mathematical Methods examiner, for real defects only: mathematical errors in stems, keys or criteria;
ambiguity; a stated result that does not answer the question; marks out of line with the demand; multiple-choice
items with no or several correct options; notation that would render wrongly; content outside Units 3&4.

What is sent: one OLYMPUS-generated paper at a time (questions, criteria, keys, distractor notes). The same
`check_generated_paper` guard as api_compare refuses anything else; no student record is ever read. Findings are
leads for the teacher and for us, never applied automatically.

Default is a DRY RUN (prompts written, cost estimated). `--run` needs `--max-usd` and credentials the SDK finds
itself (this script never reads them).

  python -m olympus_platform.acceptance.paper_review OUT --paper DIR [--paper DIR ...] [--run --max-usd 0.6]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from olympus_platform.acceptance.api_compare import (
    MAX_TOKENS,
    PRICES,
    check_generated_paper,
    cost,
    est_tokens,
)

SYSTEM = (
    "You are a senior VCE Mathematical Methods (Units 3&4) examiner reviewing a generated practice paper before a "
    "teacher releases it. Mathematics is written in Typst notation (e.g. $integral_0^1 x dif x$, $sqrt(3)$, "
    "$e^(2x)$). Report only real defects a careful teacher would want fixed:\n"
    "- math_error: a stem, key, criterion or option that is mathematically wrong;\n"
    "- ambiguous: wording with two defensible readings that lead to different answers;\n"
    "- result_mismatch: the marking criteria's stated result does not answer what the part asks;\n"
    "- marks: marks clearly out of line with the work demanded;\n"
    "- mc_options: no correct option, more than one correct option, or a distractor that is also defensible;\n"
    "- notation: notation that would be misread or render wrongly;\n"
    "- scope: content outside VCE Mathematical Methods Units 3&4.\n"
    "Check the mathematics yourself before reporting. Do not report style preferences or things that are merely "
    "unusual. If you are not sure something is a defect, leave it out.\n"
    "Reply with a short summary, then a final ```json block: "
    '{"findings": [{"id": "B5b", "severity": "critical|major|minor", "category": "...", '
    '"evidence": "short quote", "explanation": "...", "fix": "..."}]}. An empty list is a valid answer.'
)


def paper_text(path: str) -> str:
    """The paper as an examiner reads it: every question, part, mark, criterion, key and MC option."""
    e = json.loads((Path(path) / "edition.json").read_text(encoding="utf-8"))
    out = [f"Paper seed {e.get('seed')} (generated)."]
    for m in e.get("mc", []):
        opts = "; ".join(f"{chr(65 + i)}. {c}" for i, c in enumerate(m.get("choices", [])))
        notes = "; ".join(f"{chr(65 + i)}: {n}" for i, n in enumerate(m.get("notes", [])))
        out.append(f"[{m['id']}] (MC, 1 mark) {m.get('stem', '')}\n  Options: {opts}\n  Key: {m.get('key')}\n"
                   f"  Distractor notes: {notes}")
    for q in e.get("questions", []):
        ctx, cont = q.get("context", ""), q.get("continuation", "")
        # a split question reprints its stem on the continuation page; show only what that page adds
        extra = cont[len(ctx):].strip() if cont.startswith(ctx) else cont
        out.append(f"[{q['id']}] {ctx}" + (f"\n  (Continuation page adds: {extra})" if extra else ""))
        for p in q.get("parts", []):
            crit = " | ".join(p.get("criteria", []))
            out.append(f"  ({p['id']}, {p.get('marks')} marks) {p.get('prompt', '')}\n    Criteria: {crit}")
    return "\n".join(out)


def call(client, model: str, prompt: str) -> dict:
    kw = {"model": model, "max_tokens": MAX_TOKENS, "system": SYSTEM, "messages": [{"role": "user", "content": prompt}],
          "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}
    if model in ("claude-sonnet-5-5", "claude-opus-5-5"):  # refusal fallback, routed by category
        stream = client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], extra_body={"fallbacks": "default"}, **kw)
    else:
        stream = client.messages.stream(**kw)
    with stream as s:
        msg = s.get_final_message()
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    served = getattr(msg, "model", model) or model
    u = msg.usage
    return {"text": text, "stop_reason": msg.stop_reason, "model": served, "input_tokens": u.input_tokens,
            "output_tokens": u.output_tokens, "usd": cost(served, u.input_tokens, u.output_tokens)}


def findings(text: str) -> list[dict]:
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    try:
        return list(json.loads(blocks[-1]).get("findings", [])) if blocks else []
    except json.JSONDecodeError:
        return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--paper", action="append", required=True)
    ap.add_argument("--model", default="claude-sonnet-5-5", choices=sorted(PRICES))
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--max-usd", type=float)
    a = ap.parse_args(argv)
    if a.run and not a.max_usd:
        ap.error("--run needs --max-usd")
    out = Path(a.out)
    (out / "replies").mkdir(parents=True, exist_ok=True)
    client = None
    if a.run:
        import anthropic

        client = anthropic.Anthropic()
    spent, report = 0.0, {}
    for path in a.paper:
        check_generated_paper(path)
        text = paper_text(path)
        name = re.sub(r"[^\w-]", "_", Path(path).parent.name)
        (out / "replies" / f"{name}.prompt.txt").write_text(text, encoding="utf-8")
        worst = cost(a.model, est_tokens(SYSTEM + text) * 2, MAX_TOKENS)
        saved = out / "replies" / f"{a.model}__{name}.txt"
        if saved.exists():
            reply = saved.read_text(encoding="utf-8")
        elif not a.run:
            report[name] = {"dry_run_worst_case_usd": round(worst, 4)}
            continue
        elif spent + worst > a.max_usd:
            print(f"budget cap reached before {name}; stopping", file=sys.stderr)
            break
        else:
            try:
                r = call(client, a.model, text)
            except Exception as e:  # noqa: BLE001 - any API failure stops the run; nothing is retried blindly
                print(f"API error on {name}: {e.__class__.__name__}; stopping", file=sys.stderr)
                break
            spent += r["usd"]
            with (out / "ledger.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({k: v for k, v in r.items() if k != "text"} | {"paper": name, "purpose": "paper_review"}) + "\n")
            reply = r["text"]
            saved.write_text(reply, encoding="utf-8")
        report[name] = {"findings": findings(reply)}
    (out / "review.json").write_text(json.dumps({"model": a.model, "spent_usd": round(spent, 4), "papers": report}, indent=1,
                                                ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (len(v["findings"]) if "findings" in v else v) for k, v in report.items()}, indent=1))
    print(f"spent USD {spent:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
