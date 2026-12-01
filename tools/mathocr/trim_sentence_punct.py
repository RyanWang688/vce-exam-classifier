r"""Localisation clean-up (route variant, not a scorer change): a detector crop of an inline formula often includes the
sentence's trailing comma / full stop. Remove one trailing , or . (with surrounding spacing commands) from each
prediction. A decimal point is never trailing; an ellipsis (\ldots, \cdots) is a command and is kept.
Usage: python -I tools/mathocr/trim_sentence_punct.py <pred.json> <out.json>"""
import json, re, sys

SPACE = r"(?:\s|\\[,:;!]|\\ |~|\\q?quad(?![a-zA-Z]))"
TRAIL = re.compile(SPACE + r"*[,.]" + SPACE + r"*$")
raw = json.load(open(sys.argv[1], encoding="utf-8"))
preds = raw.get("predictions", raw)
out, n = {}, 0
for k, v in preds.items():
    tex = v["latex"] if isinstance(v, dict) else v
    new = TRAIL.sub("", tex) if tex else tex
    n += new != tex
    out[k] = new
json.dump({"route": (raw.get("route") or "") + " + trailing punctuation trimmed", "predictions": out},
          open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"trimmed {n} of {len(out)}")
