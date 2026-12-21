"""Compare hosted models against the independently confirmed keys of OLYMPUS-generated papers.

Default is a DRY RUN: nothing leaves the machine. It writes every prompt that would be sent and estimates tokens and
cost locally. `--run` calls the Anthropic API and needs all of:
  * `--max-usd`, a hard budget cap checked before each call against the worst case
    (estimated input + max_tokens of output), and
  * credentials the SDK finds by itself (ANTHROPIC_API_KEY or `ant auth login`). This script never reads them.

What is sent: only the student view of OLYMPUS-generated questions (no keys, rubric, solutions, distractors or
origin). Teacher-authored or authorised-source items are refused, and so is any student record. Model answers are
scored locally against keys the local solver confirmed independently (ADR-0013/0014). Parts with no confirmed key
are recorded and never scored.

  python -m olympus_platform.acceptance.api_compare OUT --paper DIR [--paper DIR ...]
         [--model claude-haiku-5-5] [--escalate claude-sonnet-5-5] [--run --max-usd 5]
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from olympus_platform.solver.independent import FORBIDDEN, Result

# USD per million tokens (input, output), Claude API list prices as of 2026-11. Check before a paid run.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00), "claude-sonnet-5": (2.00, 10.00),
          "claude-opus-5-5": (4.00, 20.00)}
MAX_TOKENS = 16000
CHARS_PER_TOKEN = 3.5  # dry-run estimate only; the paid run records the API's real usage

SYSTEM = (
    "You are sitting a VCE Mathematical Methods (Units 3&4) exam question. Mathematics is written in Typst notation "
    "inside $...$. A figure, if present, is given as Typst drawing code. Work the question out fully, then give your "
    "final answers. Write each final answer as one exact value or expression in plain ASCII maths, e.g. 3/2, "
    "2*sqrt(3), e^(2*x) - 1, pi/6, (1, 3), x = 2 or x = -1. Do not round unless the question asks you to.\n"
    "In the JSON, each value is ONLY the final answer itself: a number, expression, equation, interval or a "
    "comma-separated list of values. No words, units, reasons or working. If a part asks for a function or rule, give "
    "just that rule; if it asks for a value where something happens, give just that value; if it asks you to show or "
    "justify a result, give just the value the part establishes.\n"
    "End your reply with a fenced ```json block holding a single object: for multiple choice "
    '{"choice": "<letter>"}; otherwise {"<part label>": "<final answer>", ...}, using the part labels given.'
)


@dataclass
class Item:
    qid: str
    paper: str
    kind: str
    prompt: str
    labels: dict  # part label -> part id
    gold: dict = field(default_factory=dict)  # part label -> confirmed key (written) | {"choice": letter} (MC)
    marks: dict = field(default_factory=dict)  # part label -> marks


def _label(part_id: str) -> str:
    return part_id.rsplit(":", 1)[-1]


def check_generated_paper(path: str) -> None:
    """Fail closed unless the directory is an OLYMPUS-generated paper: a seeded edition, an OLYMPUS bundle protocol,
    and an originality (similarity) record. Corpus, sealed or authorised-paper folders never qualify."""
    p = Path(path)
    if re.search(r"vce-central|sealed|corpus|cc1|split", str(p.resolve()), re.IGNORECASE):
        raise PermissionError(f"{path}: corpus or sealed location")
    try:
        edition = json.loads((p / "edition.json").read_text(encoding="utf-8"))
        bundle = json.loads((p / "bundle.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PermissionError(f"{path}: not a generated paper ({e.__class__.__name__})") from None
    if not (str(edition.get("protocol", "")).startswith("olympus/") and isinstance(edition.get("seed"), int)
            and bundle.get("protocol") in ("olympus-unified/1", "olympus-qualification/1") and (p / "similarity.json").is_file()):
        raise PermissionError(f"{path}: not a generated paper")


def build_items(paper_dirs: list[str]) -> list[Item]:
    from olympus_platform.learner import importers
    from olympus_platform.solver.adjudicate import adjudicate_questions, student_view

    items = []
    for path in paper_dirs:
        check_generated_paper(path)
        qs = [q for _, qq in importers.assessments_from_bundle(path, "api-compare", "api-compare") for q in qq]
        bad = [q.id for q in qs if q.origin != "olympus_generated"]
        if bad:  # fail closed: protected or teacher material never goes to an external service
            raise PermissionError(f"{path}: refusing to send non-generated items {bad[:5]}")
        adjudicated, rep = adjudicate_questions(qs)
        confirmed = {r["part"] for r in rep["rows"] if r.get("verdict") == "agree"}
        for q in adjudicated:
            sv = student_view(q)
            leaked = [f for f in FORBIDDEN if f in sv] + [f for p in sv["parts"] for f in FORBIDDEN if f in p]
            if leaked:
                raise PermissionError(f"{q.id}: student view still carries {leaked}")
            if q.kind == "multiple_choice":
                prompt = f"Question {sv['number']}\n\n{sv['context_text']}\n\n" + "\n".join(sv["options"])
                gold = {"choice": q.mc_key} if q.parts[0].id in confirmed and q.mc_key_status == "confirmed" else {}
                items.append(Item(q.id, path, "mc", prompt, {"choice": q.parts[0].id}, gold, {"choice": q.parts[0].marks}))
                continue
            lines = [f"Question {sv['number']}", "", sv["context_text"], ""]
            labels, gold, marks = {}, {}, {}
            for p, sp_ in zip(q.parts, sv["parts"], strict=True):
                lab = _label(p.id)
                labels[lab], marks[lab] = p.id, p.marks
                lines.append(f"Part {lab} ({p.marks} mark{'s' if p.marks != 1 else ''}): {sp_['text']}")
                fk = next((k for k in p.answer_keys if k.role == "final"), None)
                if p.id in confirmed and fk is not None:
                    gold[lab] = fk.answer
            items.append(Item(q.id, path, "written", "\n".join(lines), labels, gold, marks))
    return items


def parse_reply(text: str) -> dict | None:
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    for b in reversed(blocks):
        try:
            d = json.loads(b)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict):
            return {str(k): str(v) for k, v in d.items()}
    return None


def _answer_for(lab: str, answers: dict | None):
    """Accept the part label as given ('B1a') or without its question number ('a'), any case."""
    if not answers:
        return None
    norm = {re.sub(r"[\s().]", "", k).lower(): v for k, v in answers.items()}
    short = re.sub(r"^[A-Za-z]+\d+", "", lab).lower()
    return norm.get(lab.lower()) or (norm.get(short) if short else None)


MATH_WORDS = {"sqrt", "sin", "cos", "tan", "log", "ln", "exp", "pi", "abs", "Pr", "in"}


def components(answer: str) -> list[str]:
    """Pieces of a multi-component answer ('A(x)=..., domain 0<x<3'; 'maximum 42 at t = 6'; '[0,1]: -4/3; ...'),
    split at top-level commas/semicolons and at ordinary words, plus the right-hand side of each equation."""
    unlabelled = re.sub(r"\[[^\]]*\]\s*:\s*", "", answer)
    # a trailing note in brackets that contains words ('18/T (at t = T)', '20/9 (at x = 2)') is commentary
    bare = re.sub(r"\s+\((?=\s*[A-Za-z]{2,}\b)(?!\s*(?:sqrt|sin|cos|tan|ln|log|exp|pi)\b).*\)\s*$", "", answer).strip()
    pieces, depth, cur = [unlabelled.replace(";", ","), bare], 0, ""
    for ch in answer:
        depth += ch in "([{"
        depth -= ch in ")]}"
        if ch in ",;" and depth == 0:
            pieces.append(cur)
            cur = ""
        else:
            cur += ch
    pieces.append(cur)
    out = []
    for piece in pieces:
        for w in re.split(r"\b(?!(?:{})\b)[A-Za-z]{{2,}}\b".format("|".join(MATH_WORDS)), piece):
            w = w.strip(" :,")
            if w:
                out.append(w)
                if "=" in w and "<" not in w and ">" not in w:
                    out.append(w.rsplit("=", 1)[1].strip())
    return list(dict.fromkeys(out))


def score(item: Item, answers: dict | None) -> dict:
    """Per-part verdicts against the confirmed keys only: agree | contains_key | disagree | missing | no_gold.
    contains_key: the whole answer differs (it states more than the key records), but one of its components equals the
    key. Reported separately; never counted as agree."""
    from olympus_platform.solver.adjudicate import compare

    out = {}
    for lab in item.labels:
        if lab not in item.gold:
            out[lab] = "no_gold"
            continue
        got = _answer_for(lab, answers)
        if not got:
            out[lab] = "missing"
        elif item.kind == "mc":
            out[lab] = "agree" if got.strip().upper().rstrip(".") == item.gold[lab] else "disagree"
        else:
            def same(x, lab=lab):
                x = re.sub(r"\s*(<=|>=|<|>|=)\s*", r"\1", x.strip())  # Math-Verify misreads spaced relations
                try:
                    return compare(Result(part_id=item.labels[lab], status="solved", answer=x), item.gold[lab], item.prompt)["verdict"] == "agree"
                except Exception:  # noqa: BLE001 - an unreadable fragment of a model's answer is simply not a match
                    return False
            if same(got):
                out[lab] = "agree"
            else:
                out[lab] = "contains_key" if any(same(c) for c in components(got) if c != got) else "disagree"
    return out


def est_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICES.get(model, max(PRICES.values()))  # unknown (e.g. a fallback model): price as the dearest
    return tin / 1e6 * pin + tout / 1e6 * pout


class Budget:
    def __init__(self, cap: float, ledger: Path):
        self.cap, self.spent, self.ledger = cap, 0.0, ledger

    def allows(self, model: str, prompt: str) -> bool:
        return self.spent + cost(model, est_tokens(SYSTEM + prompt) * 2, MAX_TOKENS) <= self.cap

    def charge(self, row: dict):
        self.spent += row["usd"]
        with self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")


def call(client, model: str, prompt: str) -> dict:
    kw = {"model": model, "max_tokens": MAX_TOKENS, "system": SYSTEM, "messages": [{"role": "user", "content": prompt}],
              "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"}}
    if model == "claude-sonnet-5-5":  # refusal fallback (server-side, routed by category)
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


def run_model(client, model: str, items: list[Item], budget: Budget, out: Path) -> dict:
    results = {}
    for it in items:
        if not budget.allows(model, it.prompt):
            print(f"budget cap reached before {it.qid}; stopping {model}", file=sys.stderr)
            break
        saved = out / "replies" / f"{model}__{re.sub(r'[^\w-]', '_', it.qid)}.txt"
        if saved.is_file():  # resume: an answer already paid for is re-scored, not bought again
            ans = parse_reply(saved.read_text(encoding="utf-8"))
            results[it.qid] = {"stop_reason": "saved", "answers": ans, "verdicts": score(it, ans), "usd": 0.0}
            continue
        try:
            r = call(client, model, it.prompt)
        except Exception as e:  # any API or network error: stop spending, keep what was measured
            if e.__class__.__module__.split(".")[0] != "anthropic":
                raise
            print(f"API error on {it.qid} ({e.__class__.__name__}: {getattr(e, 'message', e)}); stopping {model}", file=sys.stderr)
            break
        answers = None if r["stop_reason"] == "refusal" else parse_reply(r["text"])
        verdicts = score(it, answers)
        budget.charge({"t": time.time(), "model": model, "served_by": r["model"], "qid": it.qid,
                       "input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"], "usd": r["usd"]})
        results[it.qid] = {"stop_reason": r["stop_reason"], "answers": answers, "verdicts": verdicts, "usd": r["usd"]}
        (out / "replies").mkdir(exist_ok=True)
        (out / "replies" / f"{model}__{re.sub(r'[^\w-]', '_', it.qid)}.txt").write_text(r["text"], encoding="utf-8")
    return results


def summarise(items: list[Item], results: dict) -> dict:
    s = {"agree": 0, "contains_key": 0, "disagree": 0, "missing": 0, "no_gold": 0, "not_run": 0}
    marks = {"agree": 0, "contains_key": 0, "gold": 0}
    for it in items:
        r = results.get(it.qid)
        for lab in it.labels:
            v = r["verdicts"][lab] if r else "not_run"
            s[v] += 1
            if lab in it.gold:
                marks["gold"] += it.marks[lab]
                marks["agree"] += it.marks[lab] if v == "agree" else 0
                marks["contains_key"] += it.marks[lab] if v == "contains_key" else 0
    s["marks_agree"], s["marks_contains_key"], s["marks_with_confirmed_key"] = marks["agree"], marks["contains_key"], marks["gold"]
    s["usd"] = round(sum(r["usd"] for r in results.values()), 4)
    return s


def dry_run(items: list[Item], models: list[str], assume_output: int, out: Path) -> dict:
    (out / "prompts").mkdir(parents=True, exist_ok=True)
    for it in items:
        (out / "prompts" / f"{re.sub(r'[^\w-]', '_', it.qid)}.txt").write_text(f"[system]\n{SYSTEM}\n\n[user]\n{it.prompt}\n",
                                                                               encoding="utf-8")
    tin = sum(est_tokens(SYSTEM + it.prompt) for it in items)
    tout = assume_output * len(items)
    papers = sorted({it.paper for it in items})
    return {"mode": "dry_run", "calls_per_model": len(items), "papers": len(papers),
            "parts": sum(len(it.labels) for it in items),
            "parts_with_confirmed_key": sum(len(it.gold) for it in items),
            "est_input_tokens": tin, "assumed_output_tokens": tout,
            "est_usd": {m: round(cost(m, tin, tout), 3) for m in models},
            "note": "input is estimated from characters; output (incl. thinking) is an assumption. A short paid pilot measures both."}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--paper", action="append", required=True)
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--escalate", default=None, help="re-ask this model only where the first model disagreed or gave nothing")
    ap.add_argument("--limit", type=int, default=0, help="only the first N items (pilot)")
    ap.add_argument("--only", default="", help="comma-separated question numbers, e.g. A3,A12,I2,B1 (pilot sample)")
    ap.add_argument("--assume-output", type=int, default=4000)
    ap.add_argument("--run", action="store_true", help="make paid API calls (default: dry run, nothing sent)")
    ap.add_argument("--max-usd", type=float, default=None)
    ap.add_argument("--rescore", action="store_true", help="re-score the replies saved in OUT; no API calls")
    a = ap.parse_args(argv)
    logging.disable(logging.INFO)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    items = build_items(a.paper)
    if a.only:
        want = {x.strip() for x in a.only.split(",") if x.strip()}
        items = [it for it in items if it.qid.rsplit(":", 1)[-1] in want]
    if a.limit:
        items = items[: a.limit]
    models = [a.model] + ([a.escalate] if a.escalate else [])
    if a.rescore:
        rep = {}
        for m in models:
            res = {}
            for it in items:
                f = out / "replies" / f"{m}__{re.sub(r'[^\w-]', '_', it.qid)}.txt"
                if f.is_file():
                    ans = parse_reply(f.read_text(encoding="utf-8"))
                    res[it.qid] = {"answers": ans, "verdicts": score(it, ans), "usd": 0.0}
            rep[m] = {**summarise([it for it in items if it.qid in res], res), "details": res}
        (out / "rescore.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print(json.dumps({m: {k: v for k, v in s.items() if k != "details"} for m, s in rep.items()}, indent=1))
        return 0
    if not a.run:
        rep = dry_run(items, models, a.assume_output, out)
        (out / "dry_run.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
        print(json.dumps(rep, indent=1))
        return 0
    if a.max_usd is None or a.max_usd <= 0:
        print("--run needs --max-usd (a hard budget cap)", file=sys.stderr)
        return 2
    try:
        import anthropic
    except ImportError:
        print("the anthropic SDK is not installed in this environment", file=sys.stderr)
        return 2
    client = anthropic.Anthropic()  # credentials come from the environment or `ant auth login`, never from here
    budget = Budget(a.max_usd, out / "ledger.jsonl")
    report = {"mode": "run", "max_usd": a.max_usd, "models": {}}
    first = run_model(client, a.model, items, budget, out)
    report["models"][a.model] = summarise(items, first)
    if a.escalate:
        redo = [it for it in items if it.qid in first and any(v in ("disagree", "missing", "contains_key") for v in first[it.qid]["verdicts"].values())]
        second = run_model(client, a.escalate, redo, budget, out)
        report["models"][a.escalate] = {"re_asked": len(redo), **summarise(redo, second)}
        report["models"][a.model]["details"] = first
        report["models"][a.escalate]["details"] = second
    else:
        report["models"][a.model]["details"] = first
    report["spent_usd"] = round(budget.spent, 4)
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({m: {k: v for k, v in s.items() if k != "details"} for m, s in report["models"].items()}, indent=1))
    print("spent USD", report["spent_usd"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
