"""Run one test many times. Usage: python -m harness TEST_ID [--runs N]"""
import argparse
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from typing import NamedTuple

from harness.fingerprint import parse_report

PASS, FAIL, ERROR, TIMEOUT = "passed", "failed", "harness error", "timed out"


class Result(NamedTuple):
    outcome: str
    seconds: float           # whole process, including pytest startup
    output: str
    failures: tuple = ()     # fingerprints, see harness/fingerprint.py
    test_seconds: float = None  # time pytest measured for the test itself


def run_once(test_id, timeout=60):
    """Run the test in a fresh process."""
    with tempfile.TemporaryDirectory() as folder:
        report = os.path.join(folder, "report.xml")
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", test_id, "-q", f"--junitxml={report}"],
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            seconds = time.perf_counter() - start
            return Result(TIMEOUT, seconds, f"no result after {timeout}s")
        seconds = time.perf_counter() - start
        # pytest: 0 = passed, 1 = tests failed, anything else = it could not run them
        outcome = {0: PASS, 1: FAIL}.get(proc.returncode, ERROR)
        failures, test_seconds = (), None
        if outcome != ERROR and os.path.exists(report):
            failures, test_seconds = parse_report(report)
    return Result(outcome, seconds, proc.stdout + proc.stderr, tuple(failures), test_seconds)


def timing(label, values):
    return (f"{label}: min {min(values):.2f}s, "
            f"median {statistics.median(values):.2f}s, max {max(values):.2f}s")


def summarize(results):
    """Turn a list of Results into report text."""
    counts = Counter(r.outcome for r in results)
    lines = [f"runs: {len(results)}"]
    lines += [f"{name}: {counts[name]}" for name in (PASS, FAIL, TIMEOUT, ERROR)]

    judged = counts[PASS] + counts[FAIL]
    if judged:
        lines.append(f"pass ratio: {counts[PASS] / judged:.1%} of {judged}")

    # Hung and broken runs would distort the timings, so leave them out.
    finished = [r for r in results if r.outcome in (PASS, FAIL)]
    if finished:
        lines.append(timing("process duration", [r.seconds for r in finished]))
    measured = [r.test_seconds for r in finished if r.test_seconds is not None]
    if measured:
        lines.append(timing("test duration", measured))

    places = Counter(f for r in results for f in r.failures)
    if places:
        lines.append(f"\ndistinct failures: {len(places)}")
        for failure, count in places.most_common():
            lines.append(f"  {count}x {failure.error} at {failure.location}")
            lines.append(f"     {failure.message}")
    return "\n".join(lines)


def positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m harness")
    parser.add_argument("test_id")
    parser.add_argument("--runs", type=positive_int, default=1)
    parser.add_argument("--timeout", type=float, default=60,
                        help="seconds before a run counts as hung")
    parser.add_argument("--analyze", action="store_true",
                        help="send the first failed run's output to Claude")
    args = parser.parse_args(argv)

    results = []
    for number in range(1, args.runs + 1):
        result = run_once(args.test_id, args.timeout)
        results.append(result)
        print(f"run {number}/{args.runs}: {result.outcome} ({result.seconds:.2f}s)", flush=True)

    print("\n" + summarize(results))

    # Show one example of each kind of problem.
    examples = {}
    for r in results:
        if r.outcome != PASS:
            examples.setdefault(r.outcome, r.output)
    for outcome, output in examples.items():
        print(f"\n--- first run that {outcome} ---\n{output}")

    if args.analyze and FAIL in examples:
        from harness.claude import analyze
        print(analyze(examples[FAIL]))

    # 0 = every run passed, 1 = flaky or failing, 2 = the harness could not run it
    if ERROR in examples:
        return 2
    return 1 if examples else 0


if __name__ == "__main__":
    sys.exit(main())
