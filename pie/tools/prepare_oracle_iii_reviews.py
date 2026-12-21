"""Prepare incremental original-page and frozen-extraction packets outside Git."""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.corpus import DevCorpus
from vce_pie.oracle.grammar import identity, read
from vce_pie.oracle.reconstruction import manifest_rows, original_path, question_pages


def select(cached, seed, prior, cohort, count):
    visual = {identity(row) for row in cached["visual"]}
    done = {identity(row) for _, row in seed} | {identity(r["source"]) for r in prior}
    quotas = Counter()
    out = []
    for row in cached["visual" if cohort == "visual" else "audit"]:
        key = identity(row)
        if (
            key in done
            or (cohort == "intersection" and key not in visual)
            or quotas[row["mode"]] >= count
        ):
            continue
        quotas[row["mode"]] += 1
        out.append(row)
    return out


def packet(rows, corpus, split, originals, folder, prefix):
    import pymupdf

    folder = folder.resolve()
    if any((path / ".git").exists() for path in (folder, *folder.parents)):
        raise ValueError("Source review evidence must stay outside Git.")
    index = manifest_rows(split)
    papers = defaultdict(list)
    for i, row in enumerate(rows, 1):
        paper = corpus.allowed[row["source_sha"]]
        papers[paper].append((i, row))
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for paper, cases in papers.items():
        bank = {q["source_id"]: q for q in corpus.open_paper(paper)["questions"]}
        with pymupdf.open(original_path(originals, index[paper.sha])) as pdf:
            for i, row in cases:
                code = f"{prefix}{i:02}"
                q = bank[row["question_anchor"]]
                pages = []
                for number, page, rect in question_pages(pdf, q):
                    name = f"{code}-p{number}.png"
                    page.get_pixmap(clip=rect, alpha=False).save(folder / name)
                    pages.append({"page": number, "original_crop": name})
                fields = {
                    k: q.get(k)
                    for k in ("text", "sub_parts", "marks", "figures", "section")
                }
                out.append({"id": code, "source": row, "titan": fields, "pages": pages})
    out.sort(key=lambda row: row["id"])
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("split", "bank", "originals", "cached", "seed", "folder"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--prior", type=Path)
    parser.add_argument(
        "--cohort", choices=("audit", "visual", "intersection"), default="intersection"
    )
    parser.add_argument("--per-mode", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--prefix", choices=("G", "H", "J", "K"), default="H")
    args = parser.parse_args()
    selected = select(
        read(args.cached),
        read(args.seed),
        read(args.prior) if args.prior else [],
        args.cohort,
        args.per_mode,
    )
    rows = packet(
        selected,
        DevCorpus(args.split, args.bank),
        args.split,
        args.originals,
        args.folder,
        args.prefix,
    )
    (args.folder / f"{args.prefix}-review-packet-private.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "prepared": len(rows),
                "modes": dict(Counter(r["source"]["mode"] for r in rows)),
            }
        )
    )


if __name__ == "__main__":
    main()
