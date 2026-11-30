import os, re, sys, json, collections
sys.stdout.reconfigure(encoding="utf-8")
root = sys.argv[1]
rows = []
for d, _, files in os.walk(root):
    if "__MACOSX" in d: continue
    for f in files:
        p = os.path.join(d, f); rel = os.path.relpath(p, root)
        ext = os.path.splitext(f)[1].lower()
        low = f.lower()
        if re.search(r"solution|sol\b|answers?\b|ans\b|worked|marking|report|assessment guide|guide|suggested|feedback|\bsoln", low): kind = "answers/report"
        elif re.search(r"formula|data ?book|sheet\b", low): kind = "formula"
        else: kind = "exam?"
        if re.search(r"special|spec|\bsm\b|sm\d|smu|mathsp", low): subj = "Specialist"
        elif re.search(r"method|\bmm\b|mm\d|mathmeth|\bmam\b", low): subj = "Methods"
        elif re.search(r"general|further|\bgm\b|gm\d|\bfm\b|further", low): subj = "General/Further"
        elif re.search(r"chem", low): subj = "Chemistry"
        else: subj = "?"
        top = rel.split(os.sep)[0]
        rows.append(dict(rel=rel, ext=ext, size=os.path.getsize(p), kind=kind, subj=subj, top=top))
c = collections.Counter
print("files", len(rows))
print("ext", c(r["ext"] for r in rows).most_common())
print("kind", c(r["kind"] for r in rows).most_common())
print("subj", c(r["subj"] for r in rows).most_common())
ex = [r for r in rows if r["kind"]=="exam?" and r["ext"] in (".pdf",".docx",".doc")]
print("exam candidates", len(ex), c(r["ext"] for r in ex).most_common())
print("exam by subj", c(r["subj"] for r in ex).most_common())
print("exam by top", c(r["top"] for r in ex).most_common())
json.dump(rows, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
