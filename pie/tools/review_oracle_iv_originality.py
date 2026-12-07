"""Compare the original Examiner drafts with the authenticated Dev ledger."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.examiner_items import EXAM_ONE_EXTRAS, FLAGSHIP, SUPPLEMENT
from vce_pie.oracle.examiner_originality import index, preflight


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("split", "bank", "ledger", "cache", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    start = perf_counter()
    identifier, rows, reused = index(args.split, args.bank, args.ledger, args.cache)
    result = preflight((*FLAGSHIP, *EXAM_ONE_EXTRAS, *SUPPLEMENT), rows)
    result.update(
        index_id=identifier,
        cache_reused=reused,
        seconds=round(perf_counter() - start, 3),
        paid_calls=0,
    )
    args.report.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}, indent=2))


if __name__ == "__main__":
    main()
