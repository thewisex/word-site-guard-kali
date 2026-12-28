#!/usr/bin/env python3
"""Persistent per-user local API for the Word and Site Guard browser."""

from __future__ import annotations

import logging
import signal
import threading

from guard_core import GuardState, LocalApiServer


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        state = GuardState()
        server = LocalApiServer(state)
    except (OSError, RuntimeError) as error:
        logging.error("Could not start local guard service: %s", error)
        raise SystemExit(1) from error

    stopped = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server.start()
    logging.info("Local browser guard API listening on 127.0.0.1:%s", server.port)
    stopped.wait()
    server.stop()


if __name__ == "__main__":
    main()
