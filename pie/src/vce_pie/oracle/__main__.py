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
    parser.add_argument("--comparison",action="store_true")
    args=parser.parse_args()
    corpus=DevCorpus(args.split,args.bank)
    if args.comparison:
        if args.local_ledger:
            parser.error("--comparison does not write a question ledger.")
        from .compare import screen
        metrics=screen(corpus)
    else:
        metrics,_=discover(corpus,args.local_ledger)
    print(json.dumps(metrics,ensure_ascii=False,indent=2,default=str))


if __name__=="__main__":
    main()
