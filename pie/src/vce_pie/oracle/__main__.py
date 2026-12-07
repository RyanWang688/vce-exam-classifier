"""Run ORACLE against the frozen Dev-only extraction."""

import argparse
import json
from pathlib import Path

from .corpus import DevCorpus
from .study import discover


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split",type=Path,required=True)
    parser.add_argument("--bank",type=Path,required=True)
    parser.add_argument("--local-ledger",type=Path)
    args=parser.parse_args()
    metrics,_=discover(DevCorpus(args.split,args.bank),args.local_ledger)
    print(json.dumps(metrics,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
