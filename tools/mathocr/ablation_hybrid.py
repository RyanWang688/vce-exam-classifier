"""Ablation of candidate fusion on one reference (reads a hybrid_verify.py report with several routes).

Routes compared, per formula:
  A  parser alone                     its candidate is the answer
  C  visual alone (MFD+MFR)           its candidate is the answer
  D  hybrid, both always computed     parser if glyph-verified, else visual if glyph-verified, else conflict / unverified
  E  hybrid with routing              like D, but the visual route is run ONLY for formulas the parser cannot verify
     (D and E give the same answers; E is how much visual recognition the routing saves)
An answer counts as "trusted" only when it is glyph-verified; everything else is kept with its candidates as uncertain.
Correctness is the frozen scorer plus recorded human adjudication (see hybrid_verify.py).

Usage: python -I tools/mathocr/ablation_hybrid.py <hybrid report.json> --parser <route> --visual <route>
"""
import argparse, json

ap = argparse.ArgumentParser()
ap.add_argument("report")
ap.add_argument("--parser", required=True)
ap.add_argument("--visual", required=True)
args = ap.parse_args()
rep = json.load(open(args.report, encoding="utf-8"))["routes"]
P = {r["item"]: r for r in rep[args.parser]["rows"]}
V = {r["item"]: r for r in rep[args.visual]["rows"]}
n = len(P)


def summarise(name, picks, visual_calls):
    trusted = [r for r in picks if r and r["decision"] == "accept_verified"]
    answered = [r for r in picks if r and r["candidate"]]
    return {
        "route": name, "items": n,
        "correct": sum(bool(r and r["correct_adjudicated"]) for r in picks),
        "severe": sum(bool(r and r["severe"] and not r["correct_adjudicated"]) for r in picks),
        "trusted": len(trusted), "trusted_correct": sum(r["correct_adjudicated"] for r in trusted),
        "trusted_wrong": [r["item"] for r in trusted if not r["correct_adjudicated"]],
        "uncertain_kept": n - len(trusted), "answered": len(answered), "visual_calls": visual_calls,
    }


A = summarise("A parser alone", [P[i] for i in P], 0)
C = summarise("C visual alone", [V[i] for i in P], n)
D_picks, calls = [], 0
for i in P:
    if P[i]["decision"] == "accept_verified":
        D_picks.append(P[i])
        continue
    calls += 1
    if V[i]["decision"] == "accept_verified":
        D_picks.append(V[i])
    else:
        # no verified candidate: keep the parser's payload (with the visual one as an alternative) as uncertain
        keep = dict(P[i] if P[i]["candidate"] else V[i])
        keep["decision"] = "conflict_or_unverified"
        D_picks.append(keep)
D = summarise("D hybrid (both computed)", D_picks, n)
E = dict(summarise("E hybrid + routing", D_picks, calls))
for s in (A, C, D, E):
    print(json.dumps(s, ensure_ascii=False))
