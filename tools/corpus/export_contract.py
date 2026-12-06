"""Export parser results as question-record/v1 (contracts/question-record.v1.schema.json).

Usage: python -I export_contract.py --results <run dir> --split <split json> --set dev,val --commit <commit>
           --out <records.jsonl> [--summary <summary.json>]

One JSON line per question. Blind sets are refused (they stay sealed until acceptance). The output contains
exam text: write it outside the repository (it is copyrighted); only the schema, this exporter and summary
counts are versioned. kb_eligible is true only for records without any uncertainty flag.
"""
import argparse, collections, hashlib, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
ap.add_argument("--results", required=True)
ap.add_argument("--split", required=True)
ap.add_argument("--set", default="dev,val")
ap.add_argument("--commit", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--summary")
ap.add_argument("--fidelity-gt", help="json {record_id: {status, method, scope, ref}} from an independent full-page review")
ap.add_argument("--minor", type=int, default=1, help="2 = also write the additive v1.2 formula identity fields (TITAN P4, partial)")
args = ap.parse_args()
sets = args.set.split(",")
if any(s.startswith("blind") or s == "holdout" for s in sets):
    sys.exit("refusing to export sealed sets (holdout / blind_*) before acceptance")
if os.path.abspath(args.out).startswith(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))):
    sys.exit("write records outside the repository: they contain exam text")

split = json.load(open(args.split, encoding="utf-8"))
fidelity_gt = json.load(open(args.fidelity_gt, encoding="utf-8")) if args.fidelity_gt else {}
LATEX = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)
SCORER_VERSION = "tokens-v1"  # content_fingerprint normalisation: latex_normalized split into commands / single characters


def v12_fields(formula, record, region_key, ordinal, commit):
    """v1.2 (TITAN P4, partial). Identity is split from content (docs/handoff/contract-v1.2-proposal.md).
    The parser does not yet keep a box or the native glyph run per formula, so the anchor is the question region plus
    the formula's ordinal inside it (anchor_granularity says so): a formula inserted earlier in the same question
    still shifts later anchors. Glyph evidence is reported as unavailable, never reconstructed."""
    tokens = re.findall(r"\\[A-Za-z]+|\\.|\S", formula["latex_normalized"])
    fingerprint = hashlib.sha256((SCORER_VERSION + "|" + " ".join(tokens)).encode("utf-8")).hexdigest()[:16]
    anchor = f"{record['document']['sha256'][:16]}:{region_key}"
    route = "native" if formula["source"] in ("text-layer", "docx") else "visual"
    return {
        "source_anchor": anchor, "anchor_granularity": "question_region+ordinal",
        "occurrence_id": f"{anchor}#{ordinal}",
        "content_fingerprint": {"value": fingerprint, "scorer_version": SCORER_VERSION},
        "extraction": {"parser_commit": commit, "route": formula["source"], "scorer_version": SCORER_VERSION},
        "glyph_evidence": "unavailable",
        "candidates": [{"route": route, "latex": formula["latex_extracted"], "producer": {"parser_commit": commit},
                        "verification": {"glyph_inventory": "unavailable", "script_sizes": "unavailable"}}],
        "selected": {"route": route, "reason": "only_candidate"},
        # one candidate cannot be in conflict with another; a damaged formula is unverified, never "verified"
        "uncertainty": "unverified",
    }


stats = collections.Counter()
flag_counts = collections.Counter()
with open(args.out, "w", encoding="utf-8", newline="\n") as out:
    for p in split["papers"]:
        if p["set"] not in sets:
            continue
        bf = os.path.join(args.results, p["sha"][:12] + ".bank.json")
        if not os.path.exists(bf):
            stats["papers_missing"] += 1
            continue
        bank = json.load(open(bf, encoding="utf-8"))
        occurrence = collections.Counter()
        paper = bank["paper"]
        ocr_pages = {n for n, pg in (paper.get("crop") or {}).get("pages", []) if pg.get("ocrPage")}
        snapshots = {a["owner"]: a["id"] for a in bank.get("assets", []) if a.get("kind") == "snapshot"}
        stats["papers"] += 1
        for q in bank["questions"]:
            regions = [{"page": r["page"], "top": round(r.get("topRatio") or 0, 4), "bottom": round(r.get("cutBottom") or 1, 4),
                        "shared_stem": bool(r.get("shared"))} for r in (q.get("crop") or {}).get("regions") or []]
            pages = sorted({r["page"] for r in regions} or ({q["page"]} if q.get("page") else set()))
            parts = q.get("sub_parts") or []
            texts = [q.get("text") or ""] + [x.get("text") or "" for x in parts]
            latex = [m.group(0)[2:-2].strip() for t in texts for m in LATEX.finditer(t)]
            if paper.get("file_type") == "docx":
                source = "docx"
            elif pages and all(n in ocr_pages for n in pages):
                source = "ocr"
            elif pages and any(n in ocr_pages for n in pages):
                source = "mixed"
            else:
                source = "text-layer"
            part_sum = sum(x.get("marks") or 0 for x in parts)
            marks = q.get("marks")
            hb = q.get("heading_box") or {}
            if marks is None:
                evidence = "none"
            elif hb.get("withMarks"):
                evidence = "heading"
            elif parts and part_sum == marks:
                evidence = "sum-of-parts"
            elif q.get("question_type") == "multiple choice" and marks == 1:
                evidence = "multiple-choice-default"
            else:
                evidence = "total-line"
            flags = []
            if marks is None:
                flags.append("marks-missing")
            if q.get("marks_mismatch"):
                flags.append("parts-sum-mismatch")
            if q.get("math_problems"):
                flags.append("formula-unparsed")
            if source in ("ocr", "mixed"):
                flags.append("ocr-text")
            if q.get("crop_flags"):
                flags.append("crop-flagged")
            # review reasons about topics are classification notes, not extraction quality: kept apart, they do not
            # block kb_eligible; the part-sum reason duplicates parts-sum-mismatch.
            topic_notes = [r for r in q.get("review_reasons") or [] if "知识点" in r]
            flags += [f"review:{r}" for r in q.get("review_reasons") or [] if "知识点" not in r and "小问分值之和" not in r]
            confidence = float(q.get("confidence") or 0)
            if source in ("ocr", "mixed"):
                confidence = min(confidence, 0.6)
            section = q.get("section")
            base_id = f"{p['sha'][:12]}:{section or '-'}:{q['question_number']}"
            # the same section + number twice in one paper is a numbering error; ids stay unique and stable (#2, #3 ...)
            occurrence[base_id] += 1
            record_id = base_id if occurrence[base_id] == 1 else f"{base_id}#{occurrence[base_id]}"
            if occurrence[base_id] > 1:
                flags.append("duplicate-question-number")
            # v1.1 per-formula entries (raw glyphs / OMML are not retained by the parser yet)
            formulas = []
            for where, t in [("stem", q.get("text") or "")] + [(x["label"], x.get("text") or "") for x in parts]:
                for m in LATEX.finditer(t):
                    raw = m.group(0)[2:-2]
                    norm = re.sub(r"\s+", " ", re.sub(r"\\displaystyle|\\left|\\right(?=[^a-zA-Z])", "", raw)).strip()
                    depth, ok = 0, True
                    for ch in raw:
                        depth += ch == "{"
                        depth -= ch == "}"
                        ok = ok and depth >= 0
                    renders = ok and depth == 0 and "�" not in raw
                    formulas.append({"formula_id": f"{record_id}#f{len(formulas)}", "in": where, "index_in_text": m.start(),
                                     "latex_extracted": raw, "latex_normalized": norm, "source": source, "raw_source": "none",
                                     "renders": renders, "flags": [] if renders else ["structure-damaged"]})
            whole = "\n".join(texts)
            balance = 0
            for ch in whole:
                balance += (ch == "{") - (ch == "}")
                if balance < 0:
                    break
            whole_damaged = balance != 0 or whole.count("\\(") != whole.count("\\)") or whole.count("\\[") != whole.count("\\]")
            if (whole_damaged or any(not f["renders"] for f in formulas)) and "formula-unparsed" not in flags:
                flags.append("formula-structure-damaged")  # caught independently of the parser's own detectors
            # inputs that are not supported VCE exams (SACE, examiner reports) are archived, never knowledge-base candidates
            if p.get("input_type", "vce") != "vce":
                flags.append(f"input:{p.get('input_type')}")
            # admission tier the parser can certify
            # Round 46: no warnings is not evidence. structure_verified needs a positive source-fidelity verdict from an
            # independent full-page review (--fidelity-gt); without one the best the parser can claim is "extracted".
            fidelity = fidelity_gt.get(record_id) or fidelity_gt.get(base_id)
            latex_ok = all(f["renders"] for f in formulas) and "formula-structure-damaged" not in flags
            if not (q.get("text") or parts) or p.get("input_type", "vce") != "vce":
                tier = "archive"
            elif fidelity and fidelity.get("status") == "verified" and not flags:
                tier = "structure_verified"
            else:
                tier = "extracted"
            verification = {
                "warning_free": not flags, "latex_syntax_ok": latex_ok, "structure_valid": None,
                "source_fidelity": {"status": (fidelity or {}).get("status", "not_verified"), "method": (fidelity or {}).get("method"),
                                    "scope": (fidelity or {}).get("scope"), "evidence_ref": (fidelity or {}).get("ref")},
                "semantics": "not_assessed", "answers": "not_assessed", "teacher_review": "not_assessed",
                "uncertainty": sorted({f.split(":")[0] for f in flags}) + ([] if fidelity else ["source fidelity not verified"]),
            }
            stats[f"fidelity:{verification['source_fidelity']['status']}"] += 1
            stats["warning_free_candidates"] += not flags
            record = {
                "verification": verification,
                "contract": "question-record/v1", "contract_minor": 1,
                "formulas": formulas,
                "admission": {"tier": tier, "parser_max_tier": "structure_verified", "reasons": flags[:8], "mie_quality_tier": "raw_parsed"},
                "record_id": record_id,
                "document": {"sha256": p["sha"], "file_name": paper.get("file_name"), "file_type": paper.get("file_type"),
                             "publisher": paper.get("publisher"), "year": paper.get("year"), "subject": paper.get("subject"),
                             "paper_type": paper.get("paper_type"), "input_type": p.get("input_type", "vce")},
                "dataset": {"split": os.path.basename(args.split), "set": p["set"]},
                "parser": {"commit": args.commit, "mode": "rules", "schema_version": q.get("schema_version")},
                "question": {"section": section, "number": str(q["question_number"]), "type": q.get("question_type"), "pages": pages,
                             "regions": regions, "heading_box": q.get("heading_box"),
                             "parts": [{"label": x["label"], "parent": x["label"].rsplit(".", 1)[0] if "." in x["label"] else None,
                                        "marks": x.get("marks"), "text": x.get("text") or ""} for x in parts]},
                "content": {"text": q.get("text") or "", "latex_segments": latex, "source": source, "confidence": round(confidence, 3)},
                "marks": {"value": marks, "evidence": evidence, "parts_consistent": not q.get("marks_mismatch")},
                "assets": {"snapshot": snapshots.get(q.get("source_id")),
                           "figures": [{"asset": f.get("image_asset"), "page": f.get("page"), "sub_part": f.get("sub_part")} for f in q.get("figures") or []]},
                "quality": {"flags": flags, "kb_eligible": not flags, "classification_notes": topic_notes},
            }
            if args.minor >= 2:
                record["contract_minor"] = 2
                first = regions[0] if regions else {"page": (pages or [0])[0], "top": 0, "bottom": 1}
                region_key = f"p{first['page']}:{round(first['top'] * 200)}-{round(first['bottom'] * 200)}:{section or '-'}:{q['question_number']}"
                for ordinal, formula in enumerate(record["formulas"]):
                    formula.update(v12_fields(formula, record, region_key, ordinal, args.commit))
                stats["v12_formulas"] += len(record["formulas"])
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            stats["records"] += 1
            stats["kb_eligible"] += not flags
            stats[f"source:{source}"] += 1
            stats[f"marks:{evidence}"] += 1
            stats[f"tier:{tier}"] += 1
            stats["formulas"] += len(formulas)
            stats["formulas_damaged"] += sum(not f["renders"] for f in formulas)
            flag_counts.update(f.split(":")[0] if f.startswith("review:") else f for f in flags)
summary = {"contract": "question-record/v1", "commit": args.commit, "split": os.path.basename(args.split), "sets": sets,
           **dict(stats), "flags": dict(flag_counts)}
print(json.dumps(summary, ensure_ascii=False, indent=1))
if args.summary:
    json.dump(summary, open(args.summary, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
