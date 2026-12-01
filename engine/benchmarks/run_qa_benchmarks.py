"""CLI entrypoint to run the vce_bench_v1 QA platform benchmark."""

from __future__ import annotations

import json

from mie.benchmarks.qa_platform import run_qa_benchmark


def main() -> None:
    metrics = run_qa_benchmark()
    print(json.dumps([m.model_dump() for m in metrics], indent=2))


if __name__ == "__main__":
    main()
