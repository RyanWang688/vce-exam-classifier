"""Run the Pix2Text MFR (formula recognition) ONNX model on formula crops. Isolated env: D:/tools/mathocr/venv.

Usage: D:/tools/mathocr/venv/Scripts/python.exe tools/mathocr/run_pix2text_mfr.py --model D:/tools/mathocr/models/pix2text-mfr-1.5
           --images <dir with crops> --out <predictions.json>
Writes {file: {"latex": ..., "ms": ...}} plus cold-start time, per-formula P50/P95/P99 and peak RSS. CPU only,
no network access needed once the model is on disk (HF_HUB_OFFLINE is set).
"""
import argparse, json, os, sys, time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--images", required=True)
ap.add_argument("--out", required=True)
args = ap.parse_args()

t0 = time.perf_counter()
from PIL import Image
from transformers import TrOCRProcessor
from optimum.onnxruntime import ORTModelForVision2Seq

processor = TrOCRProcessor.from_pretrained(args.model)
model = ORTModelForVision2Seq.from_pretrained(args.model, use_cache=False)
cold_ms = (time.perf_counter() - t0) * 1000

files = sorted(f for f in os.listdir(args.images) if f.lower().endswith(".png"))
preds, times = {}, []
for f in files:
    image = Image.open(os.path.join(args.images, f)).convert("RGB")
    t = time.perf_counter()
    pixel_values = processor(images=[image], return_tensors="pt").pixel_values
    ids = model.generate(pixel_values, max_new_tokens=256)
    text = processor.batch_decode(ids, skip_special_tokens=True)[0]
    ms = (time.perf_counter() - t) * 1000
    times.append(ms)
    preds[f] = {"latex": text, "ms": round(ms, 1)}


def peak_rss_mb():
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        # The earlier version called psapi without argtypes: the 64-bit pseudo handle was truncated to a 32-bit int,
        # the call failed silently and the zeroed struct was reported as 0 MB. Declare the types and check the result.
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return None
        return round(pmc.PeakWorkingSetSize / 2 ** 20, 1)
    except Exception:
        return None


xs = sorted(times)
q = lambda p: round(xs[min(len(xs) - 1, int(p * len(xs)))], 1) if xs else None
out = {"model": args.model, "cold_start_ms": round(cold_ms, 1), "per_formula_ms": {"p50": q(0.5), "p95": q(0.95), "p99": q(0.99)},
       "peak_rss_mb": peak_rss_mb(), "device": "cpu", "predictions": preds}
json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if k != "predictions"}, indent=1))
