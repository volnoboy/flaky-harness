"""The situations a test can be run in."""
import contextlib
import os
import subprocess
import sys

NAMES = ("alone", "suite", "random", "parallel", "load")

# Exits by itself after two minutes in case the harness is killed.
BURN = "import time; end = time.time() + 120\nwhile time.time() < end: pass"


@contextlib.contextmanager
def cpu_load(workers=None):
    """Keep every CPU busy while the block runs."""
    burners = []
    try:
        for _ in range(workers or os.cpu_count() or 1):
            burners.append(subprocess.Popen([sys.executable, "-c", BURN]))
        yield
    finally:
        for burner in burners:
            burner.kill()
            burner.wait()


@contextlib.contextmanager
def copies(test_id, count=3):
    """Run extra copies of the test at the same time as the measured one."""
    others = []
    try:
        for _ in range(count):
            others.append(subprocess.Popen(
                [sys.executable, "-m", "pytest", test_id, "-q", "-p", "no:cacheprovider"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ))
        yield
    finally:
        for other in others:
            try:
                other.wait(timeout=30)
            except subprocess.TimeoutExpired:
                other.kill()
                other.wait()
