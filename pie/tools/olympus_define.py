"""Use only original author-supplied finite definitions."""

import json
from argparse import ArgumentParser
from pathlib import Path

from vce_pie.oracle.architect_books import save
from vce_pie.oracle.olympus_transfer import publish

if __name__ == "__main__":
    ap = ArgumentParser()
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "maps", help="JSON array of 2 or 3 function tables, domain starting at 1"
    )
    ap.add_argument("--conditions", type=int, default=2)
    ap.add_argument("--multiplicity", type=int, default=None)
    ap.add_argument("--length", type=int, default=3)
    a = ap.parse_args()
    save(a.output, publish(json.loads(a.maps), a.conditions, a.multiplicity, a.length))
