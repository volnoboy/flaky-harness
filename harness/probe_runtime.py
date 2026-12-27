"""Imported by the edited copy of a test to time one call."""
import os
import time


def timed(call):
    start = time.perf_counter()
    try:
        return call()
    finally:
        with open(os.environ["FLAKY_PROBE_LOG"], "a") as log:
            log.write(f"{time.perf_counter() - start}\n")
