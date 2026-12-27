"""Run one test many times. Usage: python -m harness TEST_ID [--runs N]"""
import argparse
import statistics
import subprocess
import sys
import time
from collections import Counter

PASS, FAIL, ERROR, TIMEOUT = "passed", "failed", "harness error", "timed out"


def run_once(test_id, timeout=60):
    """Run the test in a fresh process. Returns (outcome, seconds, output)."""
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", test_id, "-q"],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return TIMEOUT, time.perf_counter() - start, f"no result after {timeout}s"
    # pytest: 0 = passed, 1 = tests failed, anything else = it could not run them
    outcome = {0: PASS, 1: FAIL}.get(proc.returncode, ERROR)
    return outcome, time.perf_counter() - start, proc.stdout + proc.stderr


def summarize(results):
    """Turn a list of run_once results into report text."""
    counts = Counter(outcome for outcome, _, _ in results)
    lines = [f"runs: {len(results)}"]
    lines += [f"{name}: {counts[name]}" for name in (PASS, FAIL, TIMEOUT, ERROR)]

    judged = counts[PASS] + counts[FAIL]
    if judged:
        lines.append(f"pass ratio: {counts[PASS] / judged:.1%} of {judged}")

    # Hung and broken runs would distort the timings, so leave them out.
    durations = [s for outcome, s, _ in results if outcome in (PASS, FAIL)]
    if durations:
        lines.append(
            f"duration (includes pytest startup): min {min(durations):.2f}s, "
            f"median {statistics.median(durations):.2f}s, max {max(durations):.2f}s"
        )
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
        print(f"run {number}/{args.runs}: {result[0]} ({result[1]:.2f}s)", flush=True)

    print("\n" + summarize(results))

    # Show one example of each kind of problem.
    examples = {}
    for outcome, _, output in results:
        if outcome != PASS:
            examples.setdefault(outcome, output)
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
