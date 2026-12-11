"""P7 evidence slice: assemble evidence-slice/v1 records (contracts/evidence-slice.v1.schema.json) for 20 dev questions.

Usage: python -I p7_slice.py --probe <p7-evidence-probe output> --before <text probe output on the earlier commit>
           --verdicts <61-set verdict json> --fixtures <tmp-fixtures dir> --parser-commit <sha> --before-commit <sha>
           --out <dir outside the repo> --manifest <text-free manifest json, may be in the repo>

Selection (docs/eval/P7_EVIDENCE_SLICE.md section 2): the 61-question frozen dev regression set only (used in development,
never described as unseen). Categories are filled in the order abstain, conflict, partial, success, 5 each; inside a category
candidates are ranked by how many not-yet-covered risk tags they add, then by 61-set id. Each question is used once.
Records contain exam text: --out must be outside the repository. The manifest holds ids, categories, counts and hashes only.
"""
import argparse, collections, hashlib, json, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser()
for name in ("probe", "before", "verdicts", "fixtures", "parser-commit", "parser-sha256", "before-commit", "out", "manifest"):
    ap.add_argument(f"--{name}", required=True)
args = ap.parse_args()
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if os.path.abspath(args.out).lower().startswith(REPO.lower()):
    sys.exit("write slice records outside the repository: they contain exam text")

SCORER_VERSION = "tokens-v1"
LATEX = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]", re.S)
CONTENT = {"g", "o", "s", "x"}
UNKNOWN = "\ufffd"


def load_probe(path):
    raw = json.load(open(path, encoding="utf-8"))
    return json.loads(raw) if isinstance(raw, str) else raw


now, before = load_probe(args.probe), load_probe(args.before)
verdicts = json.load(open(args.verdicts, encoding="utf-8"))
rows = verdicts["rows"]
# P5 whole-question status of the frozen 61 (report sections 17, 23.4, 24.5): base99 C plus the later W->C questions.
C_NOW = {r["id"] for r in rows if r["v99"] == "C"} | {4, 7, 9, 12, 19, 22, 24, 36, 38, 45, 46, 48, 37, 47, 10, 13}
assert len(C_NOW) == 36, len(C_NOW)
IMPROVED_STILL_W = {5, 21, 23, 29, 31, 32, 40, 54}  # report 23.4 / 24.5: improved, whole question still wrong


def norm_latex(raw):
    return re.sub(r"\s+", " ", re.sub(r"\\displaystyle|\\left|\\right(?=[^a-zA-Z])", "", raw)).strip()


def fingerprint(latex_normalized):
    tokens = re.findall(r"\\[A-Za-z]+|\\.|\S", latex_normalized)
    return hashlib.sha256((SCORER_VERSION + "|" + " ".join(tokens)).encode("utf-8")).hexdigest()[:16]


def formulas_of(q, record_id, doc16):
    regs = q.get("regs") or []
    first = regs[0] if regs else {"page": q.get("page") or 0, "topRatio": 0, "cutBottom": 1}
    key = f"p{first['page']}:{round((first.get('topRatio') or 0) * 200)}-{round((first.get('cutBottom') or 1) * 200)}:{q['sec'] or '-'}:{q['n']}"
    out = []
    for where, text in [("stem", q.get("text") or "")] + [(p["label"], p.get("text") or "") for p in q.get("parts") or []]:
        for m in LATEX.finditer(text):
            raw = m.group(0)[2:-2]
            n = norm_latex(raw)
            out.append({"occurrence_id": f"{doc16}:{key}#{len(out)}", "in": where, "ordinal": len(out), "latex": raw,
                        "content_fingerprint": {"value": fingerprint(n), "scorer_version": SCORER_VERSION},
                        "anchor_granularity": "question_region+ordinal", "source_ids": "unavailable", "explicit_uncertainty": UNKNOWN in raw})
    return out


def find_q(paper, sec, number, occurrence=1):
    hits = [q for q in paper["qs"] if (q["sec"] or "") == (sec or "") and q["n"] == str(number)]
    return hits[occurrence - 1] if len(hits) >= occurrence else None


def risk_tags(q, ev):
    text = "\n".join([q["text"]] + [p["text"] for p in q["parts"]])
    tags = set()
    if re.search(r"\\underset\{\\sim\}|\\tilde|\\vec|\\overrightarrow", text): tags.add("vector")
    if re.search(r"\\begin\{(?:b|p|v)?matrix\}|\\begin\{array\}", text): tags.add("matrix")
    if re.search(r"\\begin\{cases\}|\\left\\\{", text): tags.add("piecewise")
    if "\\int" in text: tags.add("integral")
    if re.search(r"\^\{[^{}]*\\frac|\^\{[^{}]*\^", text): tags.add("nested-script")
    if UNKNOWN in text: tags.add("explicit-uncertainty")
    if q["figs"]: tags.add("figure")
    if any(e["route"] != "vector" or e["l3_skipped_scan"] for e in ev.values()): tags.add("scan")
    if any(n["fate"] == "dropped" and n["kind"] in CONTENT and n.get("reason") != "in-figure" for e in ev.values() for n in e["nodes"]): tags.add("dropped-content")
    return tags


CONFLICT_KINDS = {"differ", "old-split", "old-wide", "old-dropped-part", "old-none"}
candidates = []
for r in rows:
    paper = now.get(r["rel"])
    q = find_q(paper, r["section"], r["number"]) if paper and "qs" in paper else None
    if not q:
        sys.exit(f"61-set question not found in probe output: {r['id']} {r['rel']} {r['section']} {r['number']}")
    ev = q["evidence"]
    units = [u for e in ev.values() for u in e["l3"]]
    text = "\n".join([q["text"]] + [p["text"] for p in q["parts"]])
    cats = set()
    if UNKNOWN in text or any(u["decision"] == "abstain" for u in units) or any(e["l3_skipped_scan"] for e in ev.values()):
        cats.add("abstain")
    if any(u["decision"] == "conflict" or u["vs_production"] in CONFLICT_KINDS or any(s["vs_production"] not in ("agree", "unknown") for s in u["scripts"]) for u in units):
        cats.add("conflict")
    if r["id"] in IMPROVED_STILL_W:
        cats.add("partial")
    if r["id"] in C_NOW:
        cats.add("success")
    candidates.append({"id": r["id"], "row": r, "q": q, "cats": cats, "tags": risk_tags(q, ev)})

chosen, covered = [], set()
for cat in ("abstain", "conflict", "partial", "success"):
    pool = [c for c in candidates if cat in c["cats"] and c["id"] not in {x["id"] for x, _ in chosen}]
    for _ in range(5):
        if not pool:
            break
        pool.sort(key=lambda c: (-len(c["tags"] - covered), c["id"]))
        pick = pool.pop(0)
        chosen.append((pick, cat))
        covered |= pick["tags"]

os.makedirs(args.out, exist_ok=True)
records, manifest_rows = [], []
sha_cache = {}
for c, cat in chosen:
    r, q = c["row"], c["q"]
    path = os.path.join(args.fixtures, "corpus", r["rel"])
    if path not in sha_cache:
        sha_cache[path] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    sha = sha_cache[path]
    doc16 = sha[:16]
    record_id = f"{sha[:12]}:{q['sec'] or '-'}:{q['n']}"
    size = now[r["rel"]]["size"]
    no_geometry = not size
    if no_geometry:
        # the page kept no pdf.js document (image route): page sizes come from the file itself; ATLAS evidence could not be
        # placed inside the question regions, so the evidence lists are empty and the record says so.
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            size = {str(i + 1): [float(pg.width), float(pg.height)] for i, pg in enumerate(pdf.pages)}
    frac = lambda page, box: [round(box[0] / size[str(page)][0], 4), round(box[1] / size[str(page)][1], 4),
                              round(box[2] / size[str(page)][0], 4), round(box[3] / size[str(page)][1], 4)]
    nodes, glyphs, l1d, l1o, l2d, structs, conflicts, figs = [], [], [], [], [], [], [], []
    routes, skipped = {}, False
    for pg, e in sorted(q["evidence"].items(), key=lambda kv: int(kv[0])):
        page = int(pg)
        routes[pg] = e["route"]
        skipped = skipped or bool(e["l3_skipped_scan"])
        for n in e["nodes"]:
            box = frac(page, [n["x0"], n["y0"], n["x1"], n["y1"]])
            anchor = f"{doc16}:p{page}:{n['kind']}:" + "-".join(str(round(v * 1000)) for v in box)
            rec = {"id": n["id"], "geometry_anchor": anchor, "page": page, "kind": n["kind"], "ch": n.get("ch"), "font": (n.get("font") or "").split("+")[-1] or None,
                   "box": box, "fate": n["fate"], "reason": n.get("reason")}
            if n.get("wide"): rec["wide"] = True
            nodes.append(rec)
            if n["kind"] == "f":
                figs.append({"source_id": n["id"], "page": page, "box": box, "fate": n["fate"]})
        for g in e["glyphs"]:
            glyphs.append({"node_id": g["id"], "box": frac(page, g["box"]), "candidates": g["candidates"], "candidates_at_script_scale": g.get("candidatesAtScriptScale", []),
                           "margin": g.get("margin"), "decision": g.get("decision"), "reason": g.get("reason"), "local": g.get("local", {}), "geometry": g.get("geometry", {})})
        if e["l1"]:
            l1d += [{"page": page, **d} for d in e["l1"]["role_diffs"]]
            l1o += [{"page": page, **o} for o in e["l1"]["orphans"]]
        l2d += [{"page": page, **d} for d in e["l2"]]
        for u in e["l3"]:
            uid = f"{record_id}#u{len(structs)}"
            structs.append({"unit_id": uid, "page": page, "type": u["type"], "decision": u["decision"], "reason": u["reason"], "tex": u["tex"], "core_tex": u["core_tex"],
                            "source_ids": u["ids"], "box": frac(page, u["box"]) if u["box"] else None, "scripts": u["scripts"],
                            "vs_production": u["vs_production"], "production_tex": u["production_tex"], "tree": u["trace"]})
            if u["decision"] == "conflict":
                conflicts.append({"kind": "l3-internal", "unit_id": uid, "detail": f"{u['type']}: {u['reason']}"})
            if u["vs_production"] in CONFLICT_KINDS:
                conflicts.append({"kind": "l3-vs-production", "unit_id": uid, "detail": f"{u['vs_production']}: l3 {u['core_tex'] or u['tex']} / production {u['production_tex']}"})
            for s in u["scripts"]:
                if s["vs_production"] not in ("agree", "unknown"):
                    conflicts.append({"kind": "l3-vs-production-script", "unit_id": uid, "detail": f"{s['role']} {s['vs_production']}"})
                if s.get("rival"):
                    conflicts.append({"kind": "l3-script-rival", "unit_id": uid, "detail": f"{s['role']} vs {s['rival'].get('role')}"})
    for d in l2d:
        if d.get("rival"):
            conflicts.append({"kind": "l2-rival", "unit_id": None, "detail": f"{d.get('kind')}: {d.get('text')} host {d.get('host')} rival {d.get('rival')}"})
    formulas = formulas_of(q, record_id, doc16)
    text = "\n".join([q["text"]] + [p["text"] for p in q["parts"]])
    markers = text.count(UNKNOWN)
    # a content node dropped with reason "in-figure" belongs to a figure the question keeps as an image: not text loss
    dropped = sum(1 for n in nodes if n["fate"] == "dropped" and n["kind"] in CONTENT and n["reason"] != "in-figure")
    dropped_in_figure = sum(1 for n in nodes if n["fate"] == "dropped" and n["kind"] in CONTENT and n["reason"] == "in-figure")
    unknown_glyphs = sum(1 for g in glyphs if g["decision"] == UNKNOWN)
    abstain_units = sum(1 for s in structs if s["decision"] == "abstain")
    missing = "unassessable" if no_geometry or any(v != "vector" for v in routes.values()) else "possible_silent_loss" if dropped else "explicit" if markers else "none_detected"
    # events between the earlier commit and this one for the same question (occurrence_id keyed, as contract_events.py)
    events = []
    bq = find_q(before.get(r["rel"], {"qs": []}), r["section"], r["number"])
    old = {f["occurrence_id"]: f for f in formulas_of(bq, record_id, doc16)} if bq else {}
    new = {f["occurrence_id"]: f for f in formulas}
    for key in sorted(set(old) | set(new), key=lambda k: (k.split("#")[0], int(k.split("#")[1]))):
        a, b = old.get(key), new.get(key)
        if a and b and a["content_fingerprint"]["value"] == b["content_fingerprint"]["value"]:
            continue
        events.append({"event": "corrected" if a and b else "withdrawn" if a else "inserted", "occurrence_id": key,
                       "from": {"parser_commit": args.before_commit, "content_fingerprint": a["content_fingerprint"] if a else None, "latex": a["latex"] if a else None},
                       "to": {"parser_commit": args.parser_commit, "content_fingerprint": b["content_fingerprint"] if b else None, "latex": b["latex"] if b else None}})
    verdict = "C" if c["id"] in C_NOW else "W"
    record = {
        "contract": "evidence-slice/v1", "contract_minor": 0,
        "slice": {"id": "p7-dev-slice-2026-12-11", "version": "1.0.0", "parser_commit": args.parser_commit, "parser_sha256": args.parser_sha256,
                  "purpose": "interface research sample for NEXUS / ATHENA; not production admission evidence"},
        "record_id": record_id,
        "document": {"sha256": sha, "file_name": os.path.basename(r["rel"]), "file_type": "pdf",
                     "publisher": r["rel"].split("/")[-2] if "/" in r["rel"] else None,
                     "year": int(m.group(0)) if (m := re.search(r"(19|20)\d\d", os.path.basename(r["rel"]))) else None, "page_count": len(size)},
        "dataset": {"set": "dev", "tuning_status": "frozen 61-question dev regression set: used throughout development, not unseen", "frozen61_id": c["id"]},
        "sample": {"category": cat, "rule": "docs/eval/P7_EVIDENCE_SLICE.md section 2", "risk_tags": sorted(c["tags"])},
        "question": {"section": q["sec"] or None, "number": q["n"], "type": q["type"], "marks": q["marks"],
                     "regions": [{"page": g["page"], "top": round(g.get("topRatio") or 0, 4), "bottom": round(g.get("cutBottom") or 1, 4), "shared_stem": bool(g.get("shared")),
                                  "page_size_pt": size.get(str(g["page"]))} for g in q["regs"]],
                     "stem": q["text"], "parts": [{"label": p["label"], "parent": p["label"].rsplit(".", 1)[0] if "." in p["label"] else None, "marks": p["marks"], "text": p["text"]} for p in q["parts"]]},
        "formulas": formulas,
        "source_nodes": nodes,
        "glyph_candidates": glyphs,
        "relations": {"l1_role_diffs": l1d, "l1_orphans": l1o, "l2_diffs": l2d},
        "structures": structs,
        "dependencies": {"figures": [{"sub_part": f["sub_part"], "page": f["page"]} for f in q["figs"]], "figure_nodes": figs,
                         "tables": sorted({s["unit_id"] for s in structs if s["vs_production"] == "in-table"}),
                         "shared_stem": any(g.get("shared") for g in q["regs"])},
        "uncertainty": {"explicit_markers": markers, "abstain_units": abstain_units, "kept_unknown_glyphs": unknown_glyphs,
                        "dropped_content_nodes": dropped, "dropped_in_figure": dropped_in_figure, "structure_skipped_scan": skipped, "missing_information": missing},
        "conflicts": conflicts,
        "integrity": {"document_hash_checked": True, "routes": routes,
                      "evidence_complete": not no_geometry and all(v == "vector" for v in routes.values()) and not any(s["vs_production"] == "unknown" for s in structs),
                      "notes": ([] if all(v == "vector" for v in routes.values()) else ["OCR / image route: L3 builds no structure and boxes are approximate"])
                               + (["no pdf.js page geometry for this paper (image route): ATLAS evidence could not be placed in the question regions; "
                                   "the page route reads 'vector' only because the scan was not marked (P6 defect Q3)"] if no_geometry else [])
                               + ([f"question pages {sorted(g['page'] for g in q['regs'] if str(g['page']) not in size)} do not exist in the file "
                                   f"({len(size)} pages): the app numbered the pages differently; page_size_pt is null there"] if any(str(g["page"]) not in size for g in q["regs"]) else [])},
        "verdict": {"whole_question": verdict, "judged_against": "original page image, whole question (stem, parts, options)",
                    "judge": "Claude, internal review (not independent)", "parser_commit": args.parser_commit,
                    "note": None if verdict == "C" else "whole question wrong at this commit; see report sections 23.1 / 24.5 for the remaining defect classes"},
        "events": events,
    }
    records.append(record)
    manifest_rows.append({"record_id": record_id, "frozen61_id": c["id"], "category": cat, "verdict": verdict, "risk_tags": sorted(c["tags"]),
                          "formulas": len(formulas), "source_nodes": len(nodes), "glyph_candidates": len(glyphs), "structures": len(structs),
                          "abstain_units": abstain_units, "conflicts": len(conflicts), "explicit_markers": markers, "dropped_content_nodes": dropped,
                          "missing_information": missing, "events": dict(collections.Counter(e["event"] for e in events))})

path = os.path.join(args.out, "evidence-slice-v1.0.0.jsonl")
with open(path, "w", encoding="utf-8", newline="\n") as f:
    for rec in records:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
manifest = {"contract": "evidence-slice/v1", "slice": "p7-dev-slice-2026-12-11", "version": "1.0.0", "parser_commit": args.parser_commit,
            "parser_sha256": args.parser_sha256, "events_from_commit": args.before_commit, "records": len(records), "records_sha256": digest,
            "note": "text-free manifest; the records (exam text) are kept outside the repository",
            "categories": dict(collections.Counter(m["category"] for m in manifest_rows)),
            "verdicts": dict(collections.Counter(m["verdict"] for m in manifest_rows)),
            "risk_tags_covered": sorted(covered), "rows": manifest_rows}
json.dump(manifest, open(args.manifest, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in manifest.items() if k != "rows"}, ensure_ascii=False, indent=1))
for m in manifest_rows:
    print(m["frozen61_id"], m["category"], m["verdict"], m["risk_tags"], m["structures"], m["conflicts"], m["explicit_markers"], m["dropped_content_nodes"], m["events"])
