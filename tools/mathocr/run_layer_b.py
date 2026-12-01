"""Layer B benchmark: automatic formula localisation + recognition from whole pages. Isolated env, offline, dev only.

Usage: python -I tools/mathocr/render_pages.py --gt <ref> --out <pages>   (project Python), then
       D:/tools/mathocr/venv/Scripts/python.exe -I tools/mathocr/run_layer_b.py --gt <oracle reference json> --pages <pages>
           --mfd <pix2text-mfd-1.5.onnx> --mfr <pix2text-mfr-1.5 dir> --out <dir> [--conf 0.25] [--dpi 300]

For every page in the reference: render at --dpi, detect formulas with the MFD detector (our own YOLO decoding with
onnxruntime; no Ultralytics code), crop every detection, recognise it with MFR, then match detections to reference boxes.
Writes <out>/detections.json (all boxes, scores, LaTeX, timings) and <out>/pred.json (one prediction per reference item;
"" when nothing was found = localisation failure, counted in the denominator).

Matching (all in page pixels at --dpi): a detection belongs to the reference item it overlaps most (intersection over the
reference box). Per item we report
  found        some detection covers >= 50% of the reference box
  complete     the crop actually sent to recognition (detection + 4 px) contains >= 98% of the dark pixels inside the
               reference box: nothing of the formula is cut off (box-overlap alone penalises tight-vs-loose boxes)
  extra_ratio  matched detection area / reference box area (> 1.5 means neighbouring text or formulas were swallowed)
  shared       the matched detection also matches another reference item (two formulas merged into one crop)
Precision needs every formula on a page annotated; pages whose reference is not exhaustive are reported as such.
"""
import argparse, hashlib, json, os, time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import numpy as np
import onnxruntime as ort
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("--gt", required=True)
ap.add_argument("--mfd", required=True)
ap.add_argument("--mfr", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--pages", required=True, help="dir from tools/mathocr/render_pages.py")
ap.add_argument("--dpi", type=int, default=300)
ap.add_argument("--conf", type=float, default=0.25)
ap.add_argument("--iou", type=float, default=0.45)
ap.add_argument("--imgsz", type=int, default=768)
args = ap.parse_args()
os.makedirs(args.out, exist_ok=True)
gt = json.load(open(args.gt, encoding="utf-8"))
K = args.dpi / gt["box_dpi"]


def letterbox(im, size):
    w, h = im.size
    r = size / max(w, h)
    nw, nh = round(w * r), round(h * r)
    canvas = Image.new("RGB", (size, size), (114, 114, 114))
    dx, dy = (size - nw) // 2, (size - nh) // 2
    canvas.paste(im.resize((nw, nh), Image.BILINEAR), (dx, dy))
    x = np.asarray(canvas, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0
    return x, r, dx, dy


def nms(boxes, scores, thr):
    order = scores.argsort()[::-1]
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        xx1 = np.maximum(boxes[i, 0], boxes[order[1:], 0]); yy1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        xx2 = np.minimum(boxes[i, 2], boxes[order[1:], 2]); yy2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.clip(xx2 - xx1, 0, None) * np.clip(yy2 - yy1, 0, None)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])
        iou = inter / (area(boxes[i]) + area(boxes[order[1:]]) - inter + 1e-9)
        order = order[1:][iou <= thr]
    return keep


def detect(sess, im):
    x, r, dx, dy = letterbox(im, args.imgsz)
    out = sess.run(None, {"images": x})[0][0]  # (6, N): cx, cy, w, h, score(embedding), score(isolated)
    cls = out[4:].argmax(0)
    score = out[4:].max(0)
    m = score >= args.conf
    cx, cy, w, h = out[0][m], out[1][m], out[2][m], out[3][m]
    boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], 1)
    boxes[:, [0, 2]] = (boxes[:, [0, 2]] - dx) / r
    boxes[:, [1, 3]] = (boxes[:, [1, 3]] - dy) / r
    score, cls = score[m], cls[m]
    keep = []
    for c in (0, 1):  # per-class NMS, as in the default YOLO post-processing
        idx = np.where(cls == c)[0]
        keep += [idx[k] for k in nms(boxes[idx], score[idx], args.iou)] if idx.size else []
    return [{"box": [round(float(v), 1) for v in boxes[i]], "score": round(float(score[i]), 3),
             "kind": "embedding" if cls[i] == 0 else "isolated"} for i in keep]


def overlap(det, ref):
    ix = max(0, min(det[2], ref[2]) - max(det[0], ref[0]))
    iy = max(0, min(det[3], ref[3]) - max(det[1], ref[1]))
    return ix * iy / max(1e-9, (ref[2] - ref[0]) * (ref[3] - ref[1]))


t0 = time.perf_counter()
sess = ort.InferenceSession(args.mfd, providers=["CPUExecutionProvider"])
from transformers import TrOCRProcessor
from optimum.onnxruntime import ORTModelForVision2Seq

processor = TrOCRProcessor.from_pretrained(args.mfr)
model = ORTModelForVision2Seq.from_pretrained(args.mfr, use_cache=False)
cold_ms = (time.perf_counter() - t0) * 1000

pages = {}
for item, src in gt["sources"].items():
    pages.setdefault((src["paper"], src["page"]), []).append(item)
det_report, preds, rows, det_ms, rec_ms, page_ms = [], {}, [], [], [], []
for (paper, page), items in sorted(pages.items()):
    info = gt["papers"][paper]
    path = os.path.join(gt["roots"][info["base"]], paper)
    if hashlib.sha256(open(path, "rb").read()).hexdigest() != info["sha256"]:
        raise SystemExit(f"input changed: {paper}")
    tp = time.perf_counter()
    im = Image.open(os.path.join(args.pages, f"{info['sha256'][:12]}_p{page}_{args.dpi}.png")).convert("RGB")
    t = time.perf_counter()
    dets = detect(sess, im)
    det_ms.append((time.perf_counter() - t) * 1000)
    for d in dets:
        x0, y0, x1, y1 = d["box"]
        crop = im.crop((max(0, int(x0) - 4), max(0, int(y0) - 4), min(im.width, int(x1) + 4), min(im.height, int(y1) + 4)))
        t = time.perf_counter()
        ids = model.generate(processor(images=[crop], return_tensors="pt").pixel_values, max_new_tokens=256)
        d["latex"] = processor.batch_decode(ids, skip_special_tokens=True)[0]
        rec_ms.append((time.perf_counter() - t) * 1000)
    page_ms.append((time.perf_counter() - tp) * 1000)
    refs = {it: [v * K for v in gt["sources"][it]["box"]] for it in items}
    ink = np.asarray(im.convert("L")) < 160

    def ink_kept(det_box, ref):
        x0, y0, x1, y1 = [int(round(v)) for v in ref]
        total = ink[y0:y1, x0:x1].sum()
        if not total:
            return 0.0
        d0, e0, d1, e1 = int(det_box[0]) - 4, int(det_box[1]) - 4, int(det_box[2]) + 4, int(det_box[3]) + 4
        kept = ink[max(y0, e0):min(y1, e1), max(x0, d0):min(x1, d1)].sum() if d1 > x0 and e1 > y0 and d0 < x1 and e0 < y1 else 0
        return float(kept) / float(total)
    owner = {}  # detection index -> reference items it matches
    for it, ref in refs.items():
        best = max(range(len(dets)), key=lambda i: overlap(dets[i]["box"], ref), default=None)
        cov = overlap(dets[best]["box"], ref) if best is not None else 0.0
        if best is not None and cov >= 0.5:
            owner.setdefault(best, []).append(it)
        b = dets[best]["box"] if best is not None else None
        kept = ink_kept(dets[best]["box"], ref) if best is not None and cov >= 0.5 else 0.0
        rows.append({"item": it, "found": cov >= 0.5, "coverage": round(cov, 3), "ink_kept": round(kept, 3), "complete": kept >= 0.98,
                     "extra_ratio": round(((b[2] - b[0]) * (b[3] - b[1])) / ((ref[2] - ref[0]) * (ref[3] - ref[1])), 2) if b and cov >= 0.5 else None,
                     "det": int(best) if cov >= 0.5 else None, "page": f"{paper}#{page}"})
        preds[it] = dets[best]["latex"] if cov >= 0.5 else ""
    for r in rows:
        if r["page"] == f"{paper}#{page}" and r["det"] is not None:
            r["shared"] = len(owner.get(r["det"], [])) > 1
    unmatched = [i for i in range(len(dets)) if not any(overlap(dets[i]["box"], ref) > 0.1 or overlap(ref, dets[i]["box"]) > 0.1 for ref in refs.values())]
    # precision inside question regions whose formulas are all annotated (reference "regions"); elsewhere it is unknown
    in_region = [i for i, d in enumerate(dets) for reg in gt.get("regions", {}).get(f"{paper}#{page}", [])
                 if reg[0] * K <= (d["box"][0] + d["box"][2]) / 2 <= reg[2] * K and reg[1] * K <= (d["box"][1] + d["box"][3]) / 2 <= reg[3] * K]
    false_pos = [i for i in in_region if i in unmatched]
    for i in in_region:
        dets[i]["in_annotated_region"] = True
        dets[i]["false_positive"] = i in false_pos
    det_report.append({"paper": paper, "page": page, "detections": dets, "unmatched_detections": len(unmatched),
                       "region_detections": len(in_region), "region_false_positives": len(false_pos),
                       "reference_exhaustive": gt.get("exhaustive_pages", {}).get(f"{paper}#{page}", False)})

q = lambda xs, p: round(sorted(xs)[min(len(xs) - 1, int(p * len(xs)))], 1) if xs else None
n = len(rows)
summary = {
    "items": n, "pages": len(pages),
    "found": sum(r["found"] for r in rows), "complete": sum(r["complete"] for r in rows),
    "merged_with_another_item": sum(bool(r.get("shared")) for r in rows),
    "oversized_crop_gt_1_5": sum(1 for r in rows if r["extra_ratio"] and r["extra_ratio"] > 1.5),
    "detections": sum(len(p["detections"]) for p in det_report),
    "detections_outside_reference": sum(p["unmatched_detections"] for p in det_report),
    "region_detections": sum(p.get("region_detections", 0) for p in det_report),
    "region_false_positives": sum(p.get("region_false_positives", 0) for p in det_report),
    "precision_in_annotated_regions": (lambda n, fp: round((n - fp) / n, 3) if n else None)(
        sum(p.get("region_detections", 0) for p in det_report), sum(p.get("region_false_positives", 0) for p in det_report)),
    "cold_start_ms": round(cold_ms, 1),
    "detect_ms_per_page": {"p50": q(det_ms, 0.5), "p95": q(det_ms, 0.95)},
    "recognise_ms_per_crop": {"p50": q(rec_ms, 0.5), "p95": q(rec_ms, 0.95), "p99": q(rec_ms, 0.99)},
    "page_ms": {"p50": q(page_ms, 0.5), "p95": q(page_ms, 0.95)},
    "settings": {"dpi": args.dpi, "conf": args.conf, "iou": args.iou, "imgsz": args.imgsz},
}
json.dump({"summary": summary, "rows": rows, "pages": det_report}, open(os.path.join(args.out, "detections.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"route": "MFD+MFR layer B", "predictions": preds}, open(os.path.join(args.out, "pred.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(summary, indent=1))
