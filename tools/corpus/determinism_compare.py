"""Compare the normalised core output of two or more runs of the same code on the same papers.

Usage: python -I determinism_compare.py <run dir> <run dir> [<run dir> ...] [--json out.json]

Core output per paper (from <key>.bank.json / result.json): error state, and for every question its section,
number, marks, sub-part labels and marks, a hash of the question text and of each sub-part text, the number
of figures, and the crop regions rounded to 0.001 of the page. Timing, ids and dates are ignored. A paper is
deterministic when this core output is identical in every run. Prints the differing papers and which fields
differ, so a non-deterministic module can be traced.
"""
import hashlib, json, os, sys

sys.stdout.reconfigure(encoding="utf-8")
argv = sys.argv[1:]
out = None
if "--json" in argv:
    i = argv.index("--json")
    out = argv[i + 1]
    argv = argv[:i] + argv[i + 2:]
runs = argv
h = lambda s: hashlib.sha1((s or "").encode("utf-8")).hexdigest()[:10]


def core(run, key):
    rf = os.path.join(run, key + ".result.json")
    if not os.path.exists(rf):
        return None
    r = json.load(open(rf, encoding="utf-8"))
    c = {"error": bool(r.get("error")), "n": r.get("n"), "marks": r.get("marks")}
    bf = os.path.join(run, key + ".bank.json")
    if os.path.exists(bf):
        qs = json.load(open(bf, encoding="utf-8"))["questions"]
        c["questions"] = [{
            "id": f"{q.get('section') or ''}|{q.get('question_number')}", "marks": q.get("marks"),
            "parts": [(p.get("label"), p.get("marks"), h(p.get("text"))) for p in q.get("sub_parts") or []],
            "text": h(q.get("text")), "figures": len(q.get("figures") or []),
            "crop": [(g.get("page"), round(g.get("topRatio") or 0, 3), round(g.get("cutBottom") or 0, 3)) for g in (q.get("crop") or {}).get("regions") or []],
        } for q in qs]
    return c


keys = sorted({f[:-12] for f in os.listdir(runs[0]) if f.endswith(".result.json")})
diffs = []
for key in keys:
    cores = [core(r, key) for r in runs]
    if any(c is None for c in cores):
        continue
    if all(json.dumps(c, sort_keys=True) == json.dumps(cores[0], sort_keys=True) for c in cores[1:]):
        continue
    fields = set()
    for c in cores[1:]:
        for k in ("error", "n", "marks"):
            if c[k] != cores[0][k]:
                fields.add(k)
        qa, qb = cores[0].get("questions") or [], c.get("questions") or []
        if [q["id"] for q in qa] != [q["id"] for q in qb]:
            fields.add("question ids")
        for x, y in zip(qa, qb):
            for k in ("marks", "parts", "text", "figures", "crop"):
                if x[k] != y[k]:
                    fields.add(k)
    rel = json.load(open(os.path.join(runs[0], key + ".result.json"), encoding="utf-8")).get("rel")
    diffs.append({"rel": rel, "fields": sorted(fields), "n": [c["n"] for c in cores], "marks": [c["marks"] for c in cores]})
compared = sum(1 for k in keys if all(os.path.exists(os.path.join(r, k + ".result.json")) for r in runs))
print(f"compared {compared} papers across {len(runs)} runs: {compared - len(diffs)} identical, {len(diffs)} differ")
for d in diffs:
    print(f"  {d['rel']}: {', '.join(d['fields'])}  n={d['n']} marks={d['marks']}")
if out:
    json.dump({"runs": runs, "compared": compared, "differ": diffs}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
