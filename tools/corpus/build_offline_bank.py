"""Build the offline question bank (import format of the web app) from the training corpus.

Usage: python -I build_bank.py <corpus_root> <nested_root> <results_dir> <out_dir>

- Every unique exam / solutions / report file (pdf, docx, doc) becomes a whole-paper record with its
  original file as a source asset, classified by subject, unit, year, publisher, exam number and kind.
- Solutions and reports that match an exam (same publisher, year, exam number, subject) are attached to
  that exam (paper.attachments); unmatched ones stay as their own records.
- Questions split by the browser run (<results_dir>/<key>.bank.json + images) are merged in.
- Output: <out_dir>/bank/ (bank.json + assets/), <out_dir>/vce-offline-bank.zip and <out_dir>/catalog.csv.
"""
import csv, datetime, difflib, hashlib, json, os, re, shutil, sys, zipfile, collections

sys.stdout.reconfigure(encoding="utf-8")
corpus_root, nested_root, results_dir, out_dir = sys.argv[1:5]
NOW = datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")
MIME = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".doc": "application/msword"}
PUBLISHERS = [
    ("Heffernan", r"heffernan"), ("Kilbaha", r"kilbaha"), ("NEAP", r"neap"), ("MAV", r"\bmav\b|mav[_-]"), ("TSSM", r"tssm"),
    ("Insight", r"insight"), ("Engage", r"engage"), ("TSFX", r"tsfx"), ("iartv", r"iartv"), ("FHS", r"\bfhs\b"), ("SACE", r"\bsace\b"),
    ("Legacy", r"legac"), ("QATs", r"\bqats?\b"), ("Elite", r"\belite\b"), ("AEA", r"\baea\b"), ("Exampro", r"exampro"),
    ("Chemistry Assoc", r"chemassoc"), ("Chemology", r"chemology"), ("VCAA", r"\bvcaa\b|\bnht\b"),
]


def walk(root, prefix):
    for d, _, files in os.walk(root):
        if "__MACOSX" in d:
            continue
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in MIME and not f.startswith("._"):
                path = os.path.join(d, f)
                yield prefix + os.path.relpath(path, root).replace("\\", "/"), path, ext


def kind_of(rel):
    low = rel.split("/")[-1].lower()
    if re.search(r"exam ?rep|examrep|report|assessment[\s_-]*guide|marking[\s_-]*guide|feedback", low):
        return "report"
    if re.search(r"question and answer booklet|q&a ?book", low):
        return "exam"
    if re.search(r"solution|solns?\b|\bsol\b|answers?\b|\bans\b|worked|suggested|_\d?a\.(pdf|docx?)$|\bsoln", low):
        return "solutions"
    if re.search(r"formula|data ?book|cover|answer ?sheet|\bform\b", low):
        return "other"
    return "exam"


def subject_hint(rel):
    low = rel.lower()
    if re.search(r"chem", low):
        return "Chemistry"
    if re.search(r"special|\bspec\b|\bsm\b|sm\d|smu|mathsp|specialist", low):
        return "Specialist Mathematics"
    if re.search(r"method|\bmm\b|mm\d|mathmeth|\bmam\b", low):
        return "Mathematical Methods"
    if re.search(r"general|further|\bgm\b|gm\d|\bfm\b", low):
        return "General Mathematics"
    if re.search(r"\bsace\b", low):
        return "SACE Mathematics"
    return None


def meta_of(rel):
    name = rel.split("/")[-1]
    low = rel.lower()
    years = re.findall(r"(?<!\d)(19[89]\d|20[0-3]\d)(?!\d)", name) or re.findall(r"(?<!\d)(19[89]\d|20[0-3]\d)(?!\d)", rel)
    publisher = next((p for p, pattern in PUBLISHERS if re.search(pattern, low)), None)
    if not publisher and re.match(r"^\d{4}/[^/]+$", rel):
        publisher = "VCAA" if re.search(r"nht|vcaa|examination", low) else None
    exam = re.search(r"exam(?:ination)?[\s_-]*(\d)\b|_(?:mm|sm|gm)\d\d_(\d)|\bcat[\s_-]*(\d)|paper[\s_-]*(\d)|\bex(\d)\b|maths?(\d)\b|(?:mm|sm|gm)(\d)\b|book[\s_-]*(\d)", name, re.I)
    number = next((g for g in exam.groups() if g), None) if exam else None
    if not number and re.search(r"tech[\s_-]*free", name, re.I):
        number = "1"
    if not number and re.search(r"tech[\s_-]*active", name, re.I):
        number = "2"
    return {
        "year": int(years[0]) if years else None,
        "publisher": publisher,
        "exam": number,
        "trial": bool(re.search(r"trial|practice|mock|sample", low)),
    }


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# 1. all files, deduplicated by content
files = {}
for rel, path, ext in list(walk(corpus_root, "")) + list(walk(nested_root, "@zip/")):
    h = sha256(path)
    if h in files:
        files[h]["aliases"].append(rel)
        continue
    files[h] = {"sha": h, "rel": rel, "path": path, "ext": ext, "aliases": [], "size": os.path.getsize(path)}
print("unique files", len(files))

# 2. browser results (split questions)
results = {}
for f in os.listdir(results_dir):
    if f.endswith(".result.json"):
        r = json.load(open(os.path.join(results_dir, f), encoding="utf-8"))
        results[r["sha"]] = r

# 3. paper records
bank_dir = os.path.join(out_dir, "bank")
if os.path.isdir(bank_dir):
    shutil.rmtree(bank_dir)
os.makedirs(os.path.join(bank_dir, "assets"))
papers, questions, assets = [], [], []
by_sha = {}
used_paper_ids, used_question_ids = set(), set()
for h, item in sorted(files.items(), key=lambda kv: kv[1]["rel"]):
    rel = item["rel"]
    kind = kind_of(rel)
    if kind == "other":
        continue
    meta = meta_of(rel)
    result = results.get(h)
    split = None
    if result and os.path.exists(os.path.join(results_dir, f"{result['key']}.bank.json")):
        split = json.load(open(os.path.join(results_dir, f"{result['key']}.bank.json"), encoding="utf-8"))
    detected = (result or {}).get("paper") or {}
    subject = subject_hint(rel) or (detected.get("subject") if detected.get("subject") not in (None, "", "Unknown") else None) or "未识别"
    if split and subject != "未识别":
        split["paper"]["subject"] = subject
    status = "unsupported" if item["ext"] == ".doc" else ("ok" if result and result.get("n") else ("no-questions" if result else ("not-run" if kind == "exam" else "attachment")))
    paper_id = split["paper"]["paper_id"] if split else h
    if paper_id in used_paper_ids:
        paper_id = h  # two files with the same source info: keep both, keyed by content
    used_paper_ids.add(paper_id)
    if split:
        # question IDs come from the source info, so two such files would overwrite each other's questions
        renamed = {}
        for q in split["questions"]:
            if q["source_id"] in used_question_ids:
                renamed[q["source_id"]] = f"{q['source_id']}-{h[:8]}"
            used_question_ids.add(renamed.get(q["source_id"], q["source_id"]))
        for q in split["questions"]:
            q["paper_id"] = paper_id
            old = q["source_id"]
            if old in renamed:
                q["source_id"] = renamed[old]
                if q.get("snapshot_asset"):
                    q["snapshot_asset"] = q["snapshot_asset"].replace(old, renamed[old], 1)
                for f in q.get("figures") or []:
                    if f.get("image_asset"):
                        f["image_asset"] = f["image_asset"].replace(old, renamed[old], 1)
        for a in split["assets"]:
            if a["owner"] in renamed:
                a["id"] = a["id"].replace(a["owner"], renamed[a["owner"]], 1)
                a["owner"] = renamed[a["owner"]]
        split["paper"]["question_ids"] = [q["source_id"] for q in split["questions"]]
    asset_id = f"{paper_id}#source-0"
    file_name = rel.split("/")[-1]
    asset_file = f"assets/{len(assets)}-{h[:12]}{item['ext']}"
    shutil.copyfile(item["path"], os.path.join(bank_dir, asset_file))
    assets.append({"id": asset_id, "kind": "source", "owner": paper_id, "mime": MIME[item["ext"]], "size": item["size"], "file": asset_file})
    title = re.sub(r"\.(pdf|docx?)$", "", file_name, flags=re.I)
    base = {
        "schema_version": 2, "paper_id": paper_id, "subject": subject, "unit": "Units 3 & 4" if subject in ("Mathematical Methods", "Specialist Mathematics", "General Mathematics") else None,
        "year": meta["year"], "publisher": meta["publisher"], "paper_title": title,
        "paper_type": f"Exam {meta['exam']}" if meta["exam"] else None,
        "kind": kind, "info": {}, "file_name": file_name, "files": [file_name], "file_type": item["ext"].lstrip("."),
        "source_assets": [asset_id], "crop": None, "question_ids": [], "attachments": [],
        "meta": {"corpus": {"rel": rel, "aliases": item["aliases"], "sha": h}, "parse_status": status, "trial": meta["trial"]},
        "created_at": NOW, "updated_at": NOW, "created_by": "corpus", "updated_by": "corpus",
    }
    if split:
        paper = split["paper"]
        keep = {k: paper[k] for k in paper if k not in ("corpus",)}
        base.update({k: v for k, v in keep.items() if k in ("info", "crop", "question_ids", "file_type", "files", "file_name", "unit")})
        base["meta"].update({k: v for k, v in (paper.get("meta") or {}).items() if k not in ("corpus",)})
        base["paper_type"] = base["paper_type"] or paper.get("paper_type")
        base["year"] = base["year"] or paper.get("year")
        base["publisher"] = base["publisher"] or (paper.get("publisher") if paper.get("publisher") != "Unknown" else None)
        base["source_assets"] = [asset_id]
        if base["file_type"] == "images":  # two-up scans were analysed as split page images
            base["meta"]["note"] = "原卷是横纸两页的扫描件，切题按切开后的页面；这里存的是原 PDF，重新打开需要重新分析"
            base["file_type"] = "pdf"
            base["files"] = [file_name]
            base["crop"] = None
        for q in split["questions"]:
            q = dict(q)
            q["subject"] = subject if subject != "未识别" else q.get("subject")
            src = dict(q.get("source") or {})
            src.update({"year": base["year"], "publisher": base["publisher"]})
            q["source"] = src
            questions.append(q)
        for a in split["assets"]:
            path = os.path.join(results_dir, a["file"])
            if not os.path.exists(path):
                continue
            ext = os.path.splitext(a["file"])[1]
            target = f"assets/{len(assets)}-{h[:12]}{ext}"
            shutil.copyfile(path, os.path.join(bank_dir, target))
            assets.append({"id": a["id"], "kind": a["kind"], "owner": a["owner"], "mime": a["mime"], "size": os.path.getsize(path), "file": target})
    papers.append(base)
    by_sha[h] = base

# 4. attach solutions / reports to their exam: same publisher, year and exam number (and subject when both
#    are known); among several candidates take the one whose file name is closest once words like
#    "solutions" are removed.
def stem_name(p):
    rel = p["meta"]["corpus"]["rel"].lower()
    rel = re.sub(r"\.(pdf|docx?)$", "", rel)
    rel = re.sub(r"solutions?|solns?|answers?|suggested|worked|booklet|incl|with|report|assessment|guide|marking|\(|\)", " ", rel)
    return re.sub(r"[\s_\-&]+", " ", rel).strip()


exams = collections.defaultdict(dict)
for p in papers:
    if p["kind"] == "exam" and p["publisher"] and p["year"] and p["paper_type"]:
        exams[(p["publisher"], p["year"], p["paper_type"])][p["paper_id"]] = p
attached = set()
for p in papers:
    if p["kind"] == "exam" or not (p["publisher"] and p["year"] and p["paper_type"]):
        continue
    candidates = [c for c in exams.get((p["publisher"], p["year"], p["paper_type"]), {}).values()
                  if p["subject"] == "未识别" or c["subject"] in (p["subject"], "未识别")]
    if not candidates:
        continue
    target = stem_name(p)
    scored = sorted(((difflib.SequenceMatcher(None, target, stem_name(c)).ratio(), c) for c in candidates), key=lambda x: -x[0])
    best, exam = scored[0]
    if len(scored) > 1 and best - scored[1][0] < 0.05 and stem_name(exam) != stem_name(scored[1][1]):
        continue  # too close to call (the same exam saved as .pdf and .doc is fine: take the first)
    if best < 0.55:
        continue
    exam["attachments"].append({"kind": p["kind"], "asset": p["source_assets"][0], "file_name": p["file_name"]})
    for a in assets:
        if a["id"] == p["source_assets"][0]:
            a["owner"] = exam["paper_id"]
    if exam["subject"] == "未识别" and p["subject"] != "未识别":
        exam["subject"] = p["subject"]
    attached.add(p["paper_id"])
papers = [p for p in papers if p["paper_id"] not in attached]
# an exam whose subject is still unknown takes the subject its folder siblings agree on
questions_by_paper_id = collections.defaultdict(list)
for q in questions:
    questions_by_paper_id[q.get("paper_id")].append(q)
by_folder = collections.defaultdict(collections.Counter)
for p in papers:
    if p["subject"] != "未识别":
        by_folder[os.path.dirname(p["meta"]["corpus"]["rel"])][p["subject"]] += 1
# only when the folder is unanimous (publisher folders mix Methods and Specialist, so most are not)
for p in papers:
    if p["subject"] == "未识别":
        seen = by_folder.get(os.path.dirname(p["meta"]["corpus"]["rel"]))
        if seen and len(seen) == 1 and sum(seen.values()) >= 3:
            p["subject"] = next(iter(seen))
            p["meta"]["subject_from"] = "folder"
for p in papers:
    for q in questions_by_paper_id.get(p["paper_id"], []):
        if p["subject"] != "未识别":
            q["subject"] = p["subject"]

# 5. write bank.json, zip and catalog
bank = {"format": "vce-question-bank", "schema_version": 2, "exported_at": NOW, "papers": papers, "questions": questions, "specs": [], "feedback": [], "assets": assets}
json.dump(bank, open(os.path.join(bank_dir, "bank.json"), "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
# The browser reads a whole ZIP into memory, so the bank is split into parts of about 300 MB.
# Each part is a complete bank file (its papers, their questions and files); import them one by one.
for old in os.listdir(out_dir):
    if old.startswith("vce-offline-bank") and old.endswith(".zip"):
        os.remove(os.path.join(out_dir, old))
asset_by_id = {a["id"]: a for a in assets}
questions_by_paper = collections.defaultdict(list)
for q in questions:
    questions_by_paper[q.get("paper_id")].append(q)
assets_by_owner = collections.defaultdict(list)
for a in assets:
    assets_by_owner[a["owner"]].append(a)
LIMIT = 300 * 1024 * 1024
chunks, current, size = [], [], 0
for p in sorted(papers, key=lambda p: (p["subject"], p["year"] or 0, p["publisher"] or "", p["paper_type"] or "")):
    own = list(assets_by_owner[p["paper_id"]]) + [a for q in questions_by_paper[p["paper_id"]] for a in assets_by_owner[q["source_id"]]]
    own = list({a["file"]: a for a in own}.values())  # a question listed twice must not put its files in twice
    weight = sum(a["size"] for a in own)
    if current and size + weight > LIMIT:
        chunks.append(current)
        current, size = [], 0
    current.append((p, own))
    size += weight
if current:
    chunks.append(current)
zip_paths = []
for index, chunk in enumerate(chunks, 1):
    part = {"format": "vce-question-bank", "schema_version": 2, "exported_at": NOW,
            "papers": [p for p, _ in chunk], "questions": [q for p, _ in chunk for q in questions_by_paper[p["paper_id"]]],
            "specs": [], "feedback": [], "assets": [a for _, own in chunk for a in own]}
    zip_path = os.path.join(out_dir, f"vce-offline-bank-{index:02d}-of-{len(chunks):02d}.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        z.writestr("bank.json", json.dumps(part, ensure_ascii=False, indent=1))
        for a in part["assets"]:
            z.write(os.path.join(bank_dir, a["file"]), a["file"])
    zip_paths.append(zip_path)
with open(os.path.join(out_dir, "catalog.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["subject", "year", "publisher", "paper_type", "kind", "questions", "status", "attachments", "file", "corpus_path"])
    for p in sorted(papers, key=lambda p: (p["subject"], -(p["year"] or 0), p["publisher"] or "", p["paper_type"] or "")):
        w.writerow([p["subject"], p["year"], p["publisher"], p["paper_type"], p["kind"], len(p["question_ids"]), p["meta"]["parse_status"],
                    "; ".join(a["file_name"] for a in p["attachments"]), p["file_name"], p["meta"]["corpus"]["rel"]])
c = collections.Counter
print("papers", len(papers), "attached", len(attached), "questions", len(questions), "assets", len(assets))
print("kind", c(p["kind"] for p in papers).most_common())
print("subject", c(p["subject"] for p in papers).most_common())
print("status", c(p["meta"]["parse_status"] for p in papers).most_common())
print("zips", [(os.path.basename(z), round(os.path.getsize(z) / 1e6)) for z in zip_paths])
