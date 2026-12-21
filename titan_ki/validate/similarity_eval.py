"""Measure check_source_similarity on authorised Dev questions (metrics only).

For a seeded sample of questions with enough text, query the service with
(1) the exact parsed text, (2) the text with every number changed,
(3) the text with 30% of words dropped, and (4) a different question pair as a
negative control. Prints and writes rates only; no text leaves memory.

usage: python -I -B titan_ki/validate/similarity_eval.py --bank <dir> --catalog <json> --out <metrics.json>
"""

import argparse
import glob
import json
import os
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from titan_ki.service import call  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n", type=int, default=200)
    a = ap.parse_args()
    cat = {r["sha"] for r in json.load(open(a.catalog, encoding="utf8"))["catalog"]}
    pool = []
    for f in sorted(glob.glob(os.path.join(a.bank, "*.bank.json"))):
        d = json.load(open(f, encoding="utf8"))
        if d["paper"]["paper_id"] not in cat:
            continue
        for q in d["questions"]:
            text = (q.get("text") or "") + "\n" + "\n".join((x.get("text") or "") for x in q.get("sub_parts") or [])
            if len(re.findall(r"[A-Za-z0-9]+", text)) >= 25:
                pool.append((d["paper"]["paper_id"][:12], text))
    rng = random.Random(20261220)
    sample = rng.sample(pool, min(a.n, len(pool)))
    res = {"exact_self_top1": 0, "numbers_changed_flagged": 0, "words_dropped_flagged": 0,
           "cross_paper_near_duplicate": 0, "cross_paper_verbatim_reuse": 0}
    for i, (paper, text) in enumerate(sample):
        r = call("check_source_similarity", {"text": text})["result"]
        res["exact_self_top1"] += bool(r["matches"]) and r["matches"][0]["item_id"].split(":")[1] == paper and r["verdict"] == "near_duplicate"
        t2 = re.sub(r"\d+(\.\d+)?", lambda m: str(int(float(m.group(0))) + 3), text)
        res["numbers_changed_flagged"] += call("check_source_similarity", {"text": t2})["result"]["verdict"] != "no_close_match"
        words = text.split()
        t3 = " ".join(w for w in words if rng.random() > 0.3)
        res["words_dropped_flagged"] += call("check_source_similarity", {"text": t3})["result"]["verdict"] != "no_close_match"
        r4 = call("check_source_similarity", {"text": text})["result"]
        others = [m for m in r4["matches"] if m["item_id"].split(":")[1] != paper]
        o = others[0] if others else None
        near = bool(o) and (o["shingle_jaccard"] >= 0.6 or (o["word_jaccard"] >= 0.8 and o["shingle_jaccard"] >= 0.25))
        res["cross_paper_near_duplicate"] += near
        res["cross_paper_verbatim_reuse"] += near and o["shingle_jaccard"] >= 0.95
    n = len(sample)
    out = {k: {"k": v, "n": n, "rate": round(v / n, 4)} for k, v in res.items()}
    out["note"] = ("exact = parsed text of the same Dev question; numbers_changed = every number +3; words_dropped = ~30% words removed; "
                   "cross_paper_* = best match in a different paper at the near-duplicate rule; verbatim_reuse = shingle Jaccard >= 0.95 (genuine reuse between papers, e.g. trial publishers or NHT/main). Near-duplicate texts across papers can also legitimately match.")
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
