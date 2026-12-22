"""Write the API v1 OpenAPI document: python -m olympus_platform.api.openapi OUT.json (CI checks it is current)."""

import json
import sys
import tempfile
from pathlib import Path

from olympus_platform.api.app import create_app
from olympus_platform.learner.store import Store


def document() -> dict:
    with tempfile.TemporaryDirectory() as d:
        return create_app(Store(Path(d) / "s.sqlite")).openapi()


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes((json.dumps(document(), indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))
