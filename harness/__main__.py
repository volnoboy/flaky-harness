"""Run one test many times. Usage: python -m harness TEST_ID [--runs N] [--conditions LIST]"""
import argparse
import contextlib
import math
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from typing import NamedTuple

from harness import conditions
from harness.probe import probe
from harness.fingerprint import parse_report

PASS, FAIL, ERROR, TIMEOUT = "passed", "failed", "harness error", "timed out"


class Result(NamedTuple):
    outcome: str
    seconds: float           # whole process, including pytest startup
    output: str
    failures: tuple = ()     # fingerprints, see harness/fingerprint.py
    test_seconds: float = None  # time pytest measured for the test itself
    condition: str = "alone"


def run_once(test_id, timeout=60, condition="alone", suite=None, seed=0,
             cwd=None, extra_env=None):
    """Run the test in a fresh process, under one condition."""
    in_suite = condition in ("suite", "random")
    args = [suite or os.path.dirname(test_id.split("::")[0]) or "."] if in_suite else [test_id]
    env = {**os.environ, **(extra_env or {})}
    if condition == "random":
        args += ["-p", "harness.shuffle"]
        env["FLAKY_SHUFFLE_SEED"] = str(seed)
    around = {
        "load": conditions.cpu_load,
        "parallel": lambda: conditions.copies(test_id),
    }.get(condition, contextlib.nullcontext)

    with tempfile.TemporaryDirectory() as folder, around():
        report = os.path.join(folder, "report.xml")
        start = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", *args, "-q", f"--junitxml={report}"],
                capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd,
            )
        except subprocess.TimeoutExpired:
            seconds = time.perf_counter() - start
            return Result(TIMEOUT, seconds, f"no result after {timeout}s", condition=condition)
        seconds = time.perf_counter() - start
        output = proc.stdout + proc.stderr
        if condition == "random":
            output = f"shuffle seed: {seed}\n{output}"

        # pytest: 0 = passed, 1 = tests failed, anything else = it could not run them
        if proc.returncode not in (0, 1) or not os.path.exists(report):
            return Result(ERROR, seconds, output, condition=condition)
        # In a suite, only the target test counts, whatever the others did.
        found = parse_report(report, test_id)

    if found.failures:
        outcome = FAIL
    elif found.ran:
        outcome = PASS
    else:
        outcome = ERROR
        output = f"{test_id} was skipped or not found in this run\n{output}"
    return Result(outcome, seconds, output, tuple(found.failures), found.seconds, condition)


def fisher_p(fail_a, total_a, fail_b, total_b):
    """Chance of a gap this big if both conditions fail equally often (Fisher exact)."""
    fails, total = fail_a + fail_b, total_a + total_b

    def probability(k):
        return math.comb(total_a, k) * math.comb(total_b, fails - k) / math.comb(total, fails)

    seen = probability(fail_a)
    possible = range(max(0, fails - total_b), min(fails, total_a) + 1)
    return min(1.0, sum(p for p in map(probability, possible) if p <= seen * (1 + 1e-9)))


def compare(results):
    """One line per condition, each compared with the first."""
    groups = {}
    for r in results:
        groups.setdefault(r.condition, []).append(r)
    if len(groups) < 2:
        return []

    lines = ["", "by condition (hung runs count as failed):"]
    baseline = None
    for name, group in groups.items():
        judged = [r for r in group if r.outcome != ERROR]
        fails = sum(r.outcome != PASS for r in judged)
        if not judged:
            lines.append(f"  {name:9} could not run")
            continue
        line = f"  {name:9} {fails}/{len(judged)} failed ({fails / len(judged):.0%})"
        times = [r.test_seconds for r in judged if r.test_seconds is not None]
        if times:
            line += f", median test {statistics.median(times):.2f}s"
        if baseline is None:
            baseline = (name, fails, len(judged))
        elif fisher_p(baseline[1], baseline[2], fails, len(judged)) < 0.05:
            line += f"  <- differs from {baseline[0]}"
        lines.append(line)
    lines.append("  Unmarked gaps may be chance. More runs can show smaller ones.")
    return lines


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

    lines += compare(results)

    places = Counter(f for r in results for f in r.failures)
    if places:
        lines.append(f"\ndistinct failures: {len(places)}")
        for failure, count in places.most_common():
            lines.append(f"  {count}x {failure.error} at {failure.location}")
            lines.append(f"     {failure.message}")
    return "\n".join(lines)


def probe_failures(results, args):
    """Probe each distinct failing line under the condition where it failed most."""
    seen = {}
    for r in results:
        for f in r.failures:
            seen.setdefault((f.error, f.location), (f, Counter()))[1][r.condition] += 1

    package_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for failure, where in seen.values():
        condition = where.most_common(1)[0][0]

        def run(cwd, log, condition=condition):
            python_path = os.pathsep.join(
                p for p in (package_parent, os.environ.get("PYTHONPATH")) if p)
            return run_once(args.test_id, args.timeout, condition, args.suite,
                            random.randrange(10**6), cwd=cwd,
                            extra_env={"FLAKY_PROBE_LOG": log, "PYTHONPATH": python_path})

        print(f"\nprobing under '{condition}', {args.runs} runs per value ...", flush=True)
        print("\n".join(probe(failure, args.runs, run)))


def fix_test(results, names, args):
    """Hand the problem to the agent and save what it changed as a patch."""
    from harness.agent import fix

    def run_report(cwd):
        # Don't hand API credentials to code the model has edited.
        env = {"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""}
        again = [run_once(args.test_id, args.timeout, name, args.suite,
                          random.randrange(10**6), cwd=cwd, extra_env=env)
                 for _ in range(args.runs) for name in names]
        again.sort(key=lambda r: names.index(r.condition))
        return summarize(again), all(r.outcome == PASS for r in again)

    failed = next(r for r in results if r.outcome != PASS)
    report = f"{summarize(results)}\n\nfirst failing run:\n{failed.output[-8000:]}"
    print("\nasking the agent for a fix ...", flush=True)
    patch, summary = fix(args.test_id, report, run_report)
    print(f"\n{summary}")
    if patch:
        with open("fix.patch", "w") as file:
            file.write(patch)
        print(f"\n{patch}\nsaved to fix.patch. Apply it with: git apply fix.patch")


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
    parser.add_argument("--conditions", default="alone",
                        help=f"comma-separated: {', '.join(conditions.NAMES)}, or all")
    parser.add_argument("--suite", help="what suite and random run (default: the test's folder)")
    parser.add_argument("--seed", type=int, help="repeat an earlier run order")
    parser.add_argument("--probe", action="store_true",
                        help="find out how long a failing wait needs to be")
    parser.add_argument("--fix", action="store_true",
                        help="let Claude try a fix on a copy (runs model-written code)")
    parser.add_argument("--analyze", action="store_true",
                        help="send the first failed run's output to Claude")
    args = parser.parse_args(argv)
    if (args.probe or args.fix) and os.path.isabs(args.test_id):
        parser.error("--probe and --fix need a test path relative to the project folder")

    names = list(conditions.NAMES) if args.conditions == "all" else args.conditions.split(",")
    unknown = set(names) - set(conditions.NAMES)
    if unknown:
        parser.error(f"unknown condition: {', '.join(sorted(unknown))}")

    seed = random.randrange(10**6) if args.seed is None else args.seed
    rng = random.Random(seed)
    print(f"seed: {seed}")

    results = []
    total = args.runs * len(names)
    for _ in range(args.runs):
        # Mix the order every round, so a busy moment does not hit only one condition.
        for name in rng.sample(names, len(names)):
            result = run_once(args.test_id, args.timeout, name, args.suite, rng.randrange(10**6))
            results.append(result)
            print(f"run {len(results)}/{total} {name}: {result.outcome} "
                  f"({result.seconds:.2f}s)", flush=True)
    results.sort(key=lambda r: names.index(r.condition))

    print("\n" + summarize(results))

    # Show one example of each kind of problem.
    examples = {}
    for r in results:
        if r.outcome != PASS:
            examples.setdefault(r.outcome, r.output)
    for outcome, output in examples.items():
        print(f"\n--- first run that {outcome} ---\n{output}")

    if args.probe:
        probe_failures(results, args)

    if args.fix:
        if not examples:
            print("\nnothing failed, so there is nothing to fix")
        elif ERROR in examples:
            print("\nfix the harness errors first")
        else:
            fix_test(results, names, args)

    if args.analyze and FAIL in examples:
        from harness.claude import analyze
        print(analyze(examples[FAIL]))

    # 0 = every run passed, 1 = flaky or failing, 2 = the harness could not run it
    if ERROR in examples:
        return 2
    return 1 if examples else 0


if __name__ == "__main__":
    sys.exit(main())
