"""Run one test once. Usage: python -m harness TEST_ID [--analyze]"""
import argparse
import subprocess
import sys
import time


def run_once(test_id):
    start = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", test_id, "-q"],
        capture_output=True, text=True, timeout=60,
    )
    return proc.returncode, time.perf_counter() - start, proc.stdout + proc.stderr


def main():
    parser = argparse.ArgumentParser(prog="python -m harness")
    parser.add_argument("test_id")
    parser.add_argument("--analyze", action="store_true",
                        help="send a failed run's output to Claude")
    args = parser.parse_args()

    # TODO step 1: add --runs N, count results, handle TimeoutExpired,
    # print the pass ratio and min/median/max duration.
    code, seconds, output = run_once(args.test_id)
    print(f"exit={code} duration={seconds:.2f}s")

    if code != 0:
        print(output)
        if args.analyze:
            from harness.claude import analyze
            print(analyze(output))
    return code


if __name__ == "__main__":
    sys.exit(main())
