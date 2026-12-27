"""Flaky without any network: the worker sometimes outlasts the wait."""
import random
import threading
import time


def test_slow_worker():
    done = threading.Event()

    def work():
        time.sleep(random.uniform(0.05, 0.25))
        done.set()

    threading.Thread(target=work).start()
    assert done.wait(timeout=0.2), "worker did not finish in time"
