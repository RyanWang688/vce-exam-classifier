"""Run the frozen diversity groups: python -m olympus_platform.authoring.run_diversity OUT [--groups G1,G2]."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from olympus_platform.authoring import signature as SG
from olympus_platform.authoring.pipeline import Slot, produce, student_view
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.gateway.tasks import live_providers, spent

PROTOCOL = Path(__file__).parent / "protocol" / "frozen-2026-12-22.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--groups", default="")
    ap.add_argument("--max-usd", type=float, default=3.0)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    proto = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    from olympus_platform.learner.importers import curriculum_nodes

    nodes = {n.id: n.name for n in curriculum_nodes()}
    gw = Gateway(out / "ledger.sqlite", providers=live_providers())
    want = set(filter(None, args.groups.split(",")))
    results = json.loads((out / "results.json").read_text(encoding="utf-8")) if (out / "results.json").exists() else {}
    for g in proto["diversity_groups"]:
        if want and g["id"] not in want:
            continue
        res = results.setdefault(g["id"], {"items": []})
        while len(res["items"]) < proto["items_per_group"]:
            if spent(gw) >= args.max_usd:
                print("budget reached", spent(gw))
                break
            i = len(res["items"])
            avoid = [it["summary"] for it in res["items"] if it.get("summary")]
            slot = Slot(f"{g['id']}-{i + 1}", g["kind"], g["marks"], g["technology"], g["nodes"], g["difficulty"], g["emphasis"],
                        avoid=avoid)
            rec = produce(gw, slot, nodes, out / g["id"])
            item = rec.get("item") or {}
            summ = ""
            if item:
                d = item["design"]
                summ = (f"objects: {', '.join(d['mathematical_objects'])}; tasks: "
                        f"{' -> '.join(p['task_type'] for p in item['parts'])}; strategy: {d['solution_strategy']}")
            res["items"].append({"slot": slot.id, "status": rec.get("status"), "attempts": rec.get("attempt", 0) + 1,
                                 "cost": rec.get("cost"), "summary": summ, "item": item, "record_id": rec.get("id")})
            (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            print(g["id"], i + 1, rec.get("status"), "spent", spent(gw), flush=True)
    # signatures: tag every produced item (accepted or not) from student text only
    for res in results.values():
        todo = [(it["slot"], student_view(it["item"])) for it in res["items"] if it["item"] and "tag" not in it]
        if todo:
            tags, _ = SG.tag(gw, todo)
            for it in res["items"]:
                if it["slot"] in tags:
                    it["tag"] = tags[it["slot"]]
        sigs, acc_sigs = [], []
        for it in res["items"]:
            if it["item"] and "tag" in it:
                fams = SG.item_families(it["item"])
                it["signature"] = SG.signature(fams, it["tag"])
                sigs.append(tuple(map(tuple, it["signature"])))
                if it["status"] in ("ACCEPTED", "TEACHER_REVIEW_PARTS"):
                    acc_sigs.append(sigs[-1])
        res["diversity_all"] = SG.group_diversity(sigs)
        res["diversity_accepted"] = SG.group_diversity(acc_sigs)
        res["accepted"] = sum(it["status"] in ("ACCEPTED", "TEACHER_REVIEW_PARTS") for it in res["items"])
    (out / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({g: {k: r[k] for k in ("accepted", "diversity_all", "diversity_accepted")} for g, r in results.items()}, indent=1))
    print("total spent", spent(gw))


if __name__ == "__main__":
    main()
