"""Empirical difficulty evidence and error mechanisms from public VCAA exam reports.

Only reports whose exam is in the TITAN Dev set are accepted (matched by
subject, year, exam and sitting against papers.json). Stored per item:
observed facility, mark distribution, mean mark, MC distractor shares and
error-mechanism tags with locators. Not stored: correct-answer letters,
answers, worked solutions or report wording.

usage: python -I -B titan_ki/build/reports.py --reports <dir with manifest.tsv> [--excerpts <local file>]
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, docx_blocks, sha256_file, write_json  # noqa: E402

HEAD = re.compile(r"^Question\s+(\d{1,2})\s*([a-h])?\s*\.?\s*((?:i{1,3}|iv|v|vi{0,3})?)\s*\.?$", re.I)
ERR = re.compile(r"\b(students?|candidates?|responses?)\b[^.]*\b(did not|didn't|failed|incorrect|incorrectly|often|forgot|confus|omitt|neglect|mistak|error|common|unable|struggl|misread|misinterpret|attempted|wrote|gave|instead|rather than|not (?:able|aware|recognis))|\b(common|frequent|typical) (error|mistake|misconception|incorrect)|\bmany\b[^.]*\b(students|responses)\b", re.I)
MECH = [
    ("domain_or_restriction", r"domain|restrict|interval|endpoint|maximal"),
    ("missing_or_extra_solutions", r"all (the )?solutions|additional solution|extra solution|only (one|found one)|missing solution|general solution|both solutions|rejected|reject"),
    ("sign_error", r"\bsign\b|negative|positive"),
    ("chain_rule", r"chain rule"),
    ("product_quotient_rule", r"product rule|quotient rule"),
    ("integration_constant_or_bounds", r"constant of integration|\+ ?c\b|terminals|limits of integration|bounds"),
    ("conditional_probability", r"conditional|given that|given\b"),
    ("parameter_range", r"values? of [a-z]\b|parameter|range of values|strict|inclusive|inequalit"),
    ("graph_reading_or_sketching", r"graph|asymptote|open circle|closed circle|intercept|sketch|shape|scale|axes"),
    ("technology_use_or_interpretation", r"\bCAS\b|technology|calculator|syntax"),
    ("exact_vs_approximate", r"exact|decimal|approximat|round|correct to|significant figure"),
    ("notation_or_communication", r"notation|\bdx\b|bracket|equals sign|mathematical language|label"),
    ("insufficient_reasoning_or_working", r"show that|working|justif|explain|insufficient|reason|clearly"),
    ("units_or_context", r"\bunits?\b|context|in terms of the"),
    ("algebraic_manipulation", r"algebra|simplif|expand|factor|arithmetic|substitut|index laws|log laws|logarithm laws"),
    ("distribution_model_choice", r"binomial|normal|distribution|bernoulli|parameters|standard deviation|variance|mean"),
    ("derivative_or_tangent_concept", r"derivative|gradient|tangent|stationary|inflection|rate"),
    ("area_or_integral_setup", r"area|integral|integrat"),
    ("inverse_or_composite_function", r"inverse|composite|composition"),
    ("transformation_order", r"dilation|translation|reflection|transformation|order"),
    ("partial_solution_set", r"but not both|only one of|one of the|not both|either .* or"),
    ("incomplete_final_answer", r"did not (evaluate|provide|give|complete|simplify|state)|left (the|their) answer|incomplete|stopped"),
    ("wrong_quantity_or_substitution", r"instead of|rather than|confused .* with|used the wrong|substituted"),
    ("common_wrong_value", r"common(ly)? incorrect (answer|response)|was a common|frequent incorrect"),
    ("probability_setup", r"tree diagram|probabilit|outcomes|sample space|independen|mutually exclusive|complement"),
    ("line_geometry", r"perpendicular|parallel|equation of the (line|tangent|normal)|straight line"),
    ("logarithm_or_exponent_rules", r"\bbase\b|logarithm|log|exponent|index|power"),
    ("method_selection", r"method|approach|strategy|appropriate"),
]
POSITIVE = re.compile(r"\b(were able to|correctly|successfully|did (this )?well|answered (this )?(question )?(correctly|well)|handled .* well|most students (correctly|were able))\b", re.I)
NEGATED = re.compile(r"\b(but|however|although|not|unable|few)\b", re.I)
SUBJ = {"MM": "MM", "SM": "SM", "GM": "GM"}


def label(letter, roman):
    return (letter or "").lower() + ("." + roman.lower() if roman else "")


def parse_report(path):
    items, mechs = {}, []
    cur = None
    para_n = 0
    for idx, typ, style, payload in docx_blocks(path):
        if typ == "p":
            t = payload.strip()
            m = HEAD.match(t)
            if m and (style.startswith("VCAAHeading") or len(t) < 25):
                cur = ("B", m.group(1), label(m.group(2), m.group(3)))
                items.setdefault(cur, {"source_paragraph": idx})
                continue
            if style.startswith("VCAAHeading") and re.search(r"multiple-choice|Section A", t, re.I):
                cur = None
            if cur and t:
                for s_i, sent in enumerate(re.split(r"(?<=[.!?])\s+", t)):
                    if POSITIVE.search(sent) and not NEGATED.search(sent.split(POSITIVE.search(sent).group(0), 1)[1]):
                        continue
                    if ERR.search(sent):
                        tags = [k for k, rx in MECH if re.search(rx, sent, re.I)]
                        mechs.append({"item": cur, "paragraph": idx, "sentence": s_i, "tags": tags or ["unspecified"],
                                      "_excerpt": sent[:400]})
            continue
        rows = payload
        if not rows or not rows[0]:
            continue
        head = [h.strip().lower() for h in rows[0]]
        if head[:2] == ["question", "correct answer"] and any(h.startswith("%") for h in head):
            opts = [h for h in head if re.fullmatch(r"% ?[a-e]", h)]
            for r in rows[1:]:
                if not r or not r[0].strip().isdigit():
                    continue
                try:
                    pct = {h[-1].upper(): float(r[head.index(h)]) for h in opts if r[head.index(h)] != ""}
                except ValueError:
                    continue
                ans = r[1].strip().upper()
                na = None
                if "% n/a" in head and r[head.index("% n/a")] != "":
                    try:
                        na = float(r[head.index("% n/a")])
                    except ValueError:
                        na = None
                if ans not in pct:
                    continue
                distract = sorted((v for k, v in pct.items() if k != ans), reverse=True)
                key = ("A", r[0].strip(), "")
                items[key] = {"type": "mc", "facility": round(pct[ans] / 100, 4), "n_options": len(pct),
                              "facility_method": "keyed_option_share", "pct_sum": round(sum(pct.values()) + (na or 0), 2),
                              "distractor_shares_desc": [round(x / 100, 4) for x in distract],
                              "no_response_share": None if na is None else round(na / 100, 4),
                              "source_table": idx}
                comment = r[-1] if len(r) > len(head) - 1 and head[-1] == "comments" else ""
                if comment and ERR.search(comment):
                    tags = [k for k, rx in MECH if re.search(rx, comment, re.I)]
                    mechs.append({"item": key, "paragraph": idx, "sentence": int(r[0]), "tags": tags or ["unspecified"],
                                  "_excerpt": comment[:400]})
            continue
        if head and head[0] in ("marks", "mark") and head[-1] == "average" and len(rows) >= 2 and cur:
            try:
                marks = [int(h) for h in head[1:-1]]
                dist = [float(x) for x in rows[1][1:-1]]
                avg = float(rows[1][-1])
            except ValueError:
                continue
            mx = max(marks)
            tot = sum(dist)
            dist_mean = sum(m * d for m, d in zip(marks, dist)) / tot if tot else None
            complete = abs(tot - 100) <= 2 and len(marks) == mx + 1
            f_dist = round(dist_mean / mx, 4) if (mx and complete) else None
            f_off = round(avg / mx, 4) if mx else None
            # Published average is given to 0.1 (error <= 0.05); each percentage to 1 (error <= 0.5 points).
            bound = 0.05 + 0.005 * sum(marks) + (abs(tot - 100) * mx / 100 if tot else 0)
            gap = None if dist_mean is None else round(dist_mean - avg, 4)
            items[cur].update({"type": "cr", "max_mark": mx, "mean_mark": avg,
                               "facility": f_dist if f_dist is not None else f_off,
                               "facility_method": "distribution" if f_dist is not None else "official_mean",
                               "facility_from_distribution": f_dist, "facility_from_official_mean": f_off,
                               "mean_from_distribution": None if dist_mean is None else round(dist_mean, 4),
                               "pct_sum": round(tot, 2), "distribution_complete": complete,
                               "mean_gap_distribution_minus_official": gap, "rounding_bound": round(bound, 4),
                               "within_rounding": None if gap is None else abs(gap) <= bound + 1e-9,
                               "mark_distribution_pct": dict(zip(map(str, marks), dist)), "source_table": idx})
    return items, mechs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", required=True)
    ap.add_argument("--excerpts", help="optional local (non-repo) file for report excerpts used in validation")
    a = ap.parse_args()
    papers = json.load(open(DATA / "papers.json", encoding="utf8"))["papers"]
    qs = json.load(open(DATA / "questions.json", encoding="utf8"))["questions"]
    by_paper = {}
    for q in qs:
        by_paper.setdefault(q["paper"], []).append(q)
    rdir = Path(a.reports)
    rows = list(csv.DictReader(open(rdir / "manifest.tsv", encoding="utf8"), delimiter="\t"))
    evidence, mechanisms, sources, unmatched = [], [], [], []
    excerpts = []
    for r in rows:
        if r["status"] != "ok" or r["sitting"] == "spec":
            continue
        f = rdir / r["file"]
        digest = sha256_file(f)
        if digest != r["sha256"]:
            raise SystemExit(f"report changed since download: {r['file']}")
        cand = [p for p in papers if p["stratum"] == "vcaa_official" and p["subject"] == SUBJ.get(r["subject"])
                and str(p["year"]) == r["year"] and p["exam"] == r["exam"] and p["sitting"] == r["sitting"]]
        src = {"report": r["file"], "url": r["url"], "sha256": digest, "subject": r["subject"], "year": int(r["year"]),
               "exam": r["exam"], "sitting": r["sitting"]}
        if len(cand) != 1:
            src["status"] = f"not used: {len(cand)} Dev papers match"
            sources.append(src)
            continue
        paper = cand[0]
        src["paper"] = paper["sha"]
        items, mechs = parse_report(f)
        qmap = {}
        for q in by_paper.get(paper["sha"], []):
            sec = "A" if (q["question_type"] == "multiple choice") else "B"
            qmap[(sec, str(q["question_number"]), "")] = q
            for p in q["parts"]:
                qmap[(sec, str(q["question_number"]), (p["label"] or "").lower())] = (q, p)
        linked = 0
        for key, it in sorted(items.items()):
            if "facility" not in it:
                continue
            sec, num, lab = key
            target = qmap.get(key) or (qmap.get((sec, num, "")) if not lab else None)
            if target is None and paper["exam"] == "1":
                target = qmap.get(("B", num, lab)) or qmap.get(("A", num, lab))
            link = "exact"
            if target is None and "." in lab and qmap.get((sec, num, lab.split(".")[0])):
                # Parse merged the first roman sub-part into its letter part.
                target, link = qmap[(sec, num, lab.split(".")[0])], "parent_part_fallback"
            bank_marks = None
            if isinstance(target, tuple):
                qid = target[0]["id"] + ":" + target[1]["label"]
                pos = target[0]["question_number"]
                bank_marks = target[1].get("marks")
            elif target:
                qid, pos = target["id"], target["question_number"]
                bank_marks = target.get("marks")
            else:
                qid, pos = None, num
                unmatched.append({"report": r["file"], "item": f"{sec}{num}{lab}"})
            linked += qid is not None
            evidence.append({
                "item_id": qid, "paper": paper["sha"], "report_item": f"{'Section A ' if sec == 'A' else ''}Q{num}{lab}",
                "subject": r["subject"], "year": int(r["year"]), "exam": r["exam"], "sitting": r["sitting"],
                "evidence_source": "vcaa_examination_report", "population": "all VCE candidates sitting this examination",
                "observed_facility": it["facility"], "facility_method": it.get("facility_method"),
                "facility_from_distribution": it.get("facility_from_distribution"),
                "facility_from_official_mean": it.get("facility_from_official_mean"),
                "official_mean_mark": it.get("mean_mark"), "mean_from_distribution": it.get("mean_from_distribution"),
                "pct_sum": it.get("pct_sum"), "distribution_complete": it.get("distribution_complete"),
                "mean_gap_distribution_minus_official": it.get("mean_gap_distribution_minus_official"),
                "rounding_bound": it.get("rounding_bound"), "within_rounding": it.get("within_rounding"),
                "mean_mark": it.get("mean_mark"), "max_mark": it.get("max_mark", 1),
                "bank_marks": bank_marks, "marks_agree": None if bank_marks is None else bank_marks == it.get("max_mark", 1),
                "mark_distribution_pct": it.get("mark_distribution_pct"),
                "mc_distractor_shares_desc": it.get("distractor_shares_desc"), "mc_no_response_share": it.get("no_response_share"),
                "sample_size": None, "observed_discrimination": None,
                "missing_reason": {"sample_size": "not published in examination reports",
                                   "observed_discrimination": "requires student-level responses; reports publish only marginal distributions"},
                "item_position": pos, "locator": {"report_sha256": digest, "body_index": it.get("source_table")},
                "link": link if qid else "unlinked",
                "match": ("none" if not qid else "exact" if link == "exact" and bank_marks == it.get("max_mark", 1)
                          else "medium"),
                "match_rule": ("no Dev item with this question/part label" if not qid else
                               "label match and bank marks equal report maximum" if link == "exact" and bank_marks == it.get("max_mark", 1)
                               else "parent-part fallback" if link != "exact" else
                               "label match but bank marks missing or differ from report maximum"),
                "confidence": "none" if not qid else "high" if link == "exact" and bank_marks == it.get("max_mark", 1) else "medium",
            })
        for m in mechs:
            sec, num, lab = m["item"]
            t = qmap.get(m["item"]) or qmap.get((sec, num, ""))
            qid = (t[0]["id"] + ":" + t[1]["label"]) if isinstance(t, tuple) else (t["id"] if t else None)
            mechanisms.append({"item_id": qid, "paper": paper["sha"], "subject": r["subject"], "year": int(r["year"]),
                               "exam": r["exam"], "report_item": f"{'Section A ' if sec == 'A' else ''}Q{num}{lab}",
                               "mechanisms": m["tags"], "evidence_source": "vcaa_examination_report",
                               "locator": {"report_sha256": digest, "body_index": m["paragraph"], "sentence": m["sentence"]},
                               "method": "titan-report-rules-v1"})
            excerpts.append({**{k: v for k, v in m.items() if k != "item"}, "report": r["file"], "item": f"{sec}{num}{lab}"})
        src.update({"status": "used", "items_parsed": sum(1 for v in items.values() if "facility" in v),
                    "items_linked": linked, "mechanism_statements": len(mechs)})
        sources.append(src)
    out = {"schema": "titan-ki/difficulty-evidence/v1", "sources": sources, "items": evidence, "unmatched_items": unmatched,
           "notes": ["observed_facility = mean of the published mark distribution / max mark when the distribution is complete "
                     "(constructed response; official average kept in facility_from_official_mean), or proportion choosing the keyed option (MC).",
                     "within_rounding = |distribution mean - official average| <= 0.05 + 0.005*sum(marks) + |sum% - 100|*max/100. "
                     "Gaps beyond this cannot come from rounding of the published figures; both values are kept.",
                     "Correct-answer letters, answers and report wording are not stored.",
                     "No sample sizes or item-level discrimination are published; they are null with missing_reason."]}
    print(write_json("difficulty_evidence.json", out))
    print(write_json("misconception_evidence.json", {"schema": "titan-ki/misconception-evidence/v1", "sources": sources,
                                                     "statements": mechanisms,
                                                     "notes": ["Each statement is a locator to a report sentence about student errors, tagged by rule. Report wording is not stored."]}))
    if a.excerpts:
        Path(a.excerpts).write_text(json.dumps(excerpts, ensure_ascii=False, indent=1), encoding="utf8")
    for s in sources:
        print(s["report"], s["status"], s.get("items_parsed"), s.get("items_linked"), s.get("mechanism_statements"))
    print("unmatched", len(unmatched))


if __name__ == "__main__":
    main()
