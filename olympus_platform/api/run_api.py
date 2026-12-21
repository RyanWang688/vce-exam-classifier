"""Start the OLYMPUS API on 127.0.0.1 only (never exposed). usage: python -m olympus_platform.api.run_api <store.sqlite> [port]"""

import sys

import uvicorn

from olympus_platform.api.app import create_app
from olympus_platform.gateway.gateway import Gateway
from olympus_platform.learner.store import Store


def main():
    path = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
    store = Store(path)
    app = create_app(store, Gateway(path + ".ledger"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
