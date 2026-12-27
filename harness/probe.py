"""How long would a wait need to be? Experiments on a throwaway copy of the project."""
import ast
import math
import shutil
import tempfile
from pathlib import Path
from typing import NamedTuple

POSITIONAL = {"sleep", "wait", "join"}  # calls whose first argument is seconds
MARGIN = 1.2


class Wait(NamedTuple):
    kind: str             # "timeout" returns early when ready, "sleep" never does
    line: int
    seconds: float
    literal: ast.Constant
    call: ast.Call


def waits_in(node):
    for call in ast.walk(node):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "attr", getattr(call.func, "id", ""))
        values = [k.value for k in call.keywords if k.arg == "timeout"]
        if name in POSITIONAL and call.args:
            values.append(call.args[0])
        for value in values:
            if isinstance(value, ast.Constant) and type(value.value) in (int, float):
                kind = "sleep" if name == "sleep" else "timeout"
                yield Wait(kind, value.lineno, float(value.value), value, call)
                break


def find_wait(source, line):
    """The wait on the failing line, or else the last sleep before it in that function."""
    tree = ast.parse(source)
    waits = list(waits_in(tree))
    for wait in waits:
        if wait.call.lineno <= line <= wait.call.end_lineno:
            return wait
    functions = [
        n for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.lineno <= line <= n.end_lineno
    ]
    if not functions:
        return None
    inner = max(functions, key=lambda n: n.lineno)
    earlier = [w for w in waits_in(inner) if w.kind == "sleep" and w.line < line]
    return max(earlier, key=lambda w: w.line, default=None)


def rewrite(source, wait, seconds, measure=False):
    """Change the limit (and optionally time the call) without moving any line."""
    data = source.encode()  # ast columns count bytes
    starts = [0]
    for text in data.splitlines(keepends=True):
        starts.append(starts[-1] + len(text))

    def span(node):
        return (starts[node.lineno - 1] + node.col_offset,
                starts[node.end_lineno - 1] + node.end_col_offset)

    a, b = span(wait.literal)
    edits = [(a, b, repr(seconds).encode())]
    if measure:
        start, end = span(wait.call)
        edits.append((start, start, b"__import__('harness.probe_runtime').probe_runtime.timed(lambda: "))
        edits.append((end, end, b")"))
    for start, end, text in sorted(edits, reverse=True):
        data = data[:start] + text + data[end:]
    return data.decode()


def probe(failure, runs, run):
    """Return report lines for one failure.

    run(cwd, log_path) must run the test once in cwd and return a Result.
    """
    path, _, line = failure.location.rpartition(":")
    title = f"{failure.error} at {failure.location}"
    if not Path(path).is_file():
        return [title, "  cannot probe: source file not found"]
    source = Path(path).read_text()
    wait = find_wait(source, int(line))
    if wait is None:
        return [title, "  no wait with a fixed number of seconds here, so nothing to lengthen"]
    title += f" ({wait.kind} of {wait.seconds}s on line {wait.line})"

    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder, "project")
        shutil.copytree(".", copy, symlinks=True, ignore=shutil.ignore_patterns(
            ".git", ".venv", "__pycache__", ".pytest_cache", ".env"))
        log = Path(folder, "durations")

        def trial(seconds, measure=False):
            (copy / path).write_text(rewrite(source, wait, seconds, measure))
            results = [run(str(copy), str(log)) for _ in range(runs)]
            return sum(r.outcome != "passed" for r in results)

        if wait.kind == "sleep":
            return [title, *search_sleep(wait.seconds, runs, trial)]
        return [title, *measure_timeout(wait.seconds, runs, trial, log)]


def confidence(runs):
    return f"0 failures in {runs} runs still allows a failure rate up to about {min(1, 3 / runs):.0%}"


def search_sleep(current, runs, trial):
    for factor in (1.5, 2, 4, 8):
        seconds = round(current * factor, 3)
        fails = trial(seconds)
        if not fails:
            return [f"  {seconds}s passed every run: {seconds - current:.3g}s extra",
                    f"  {confidence(runs)}",
                    "  better: wait for the condition itself instead of sleeping"]
    return [f"  still failed at {seconds}s: a longer sleep is unlikely to fix this"]


def measure_timeout(current, runs, trial, log):
    raised = max(current * 10, current + 5)
    fails = trial(raised, measure=True)
    if not log.exists():
        return ["  the edited line never ran in the copy, so nothing was measured"]
    times = sorted(float(t) for t in log.read_text().split())
    lines = [f"  with the limit at {raised:g}s: {fails}/{runs} failed, "
             f"wait took {times[0]:.3f}s to {times[-1]:.3f}s"]
    if fails:
        return lines + ["  still fails with a far longer limit: waiting is not the whole problem"]
    if times[-1] <= current:
        return lines + ["  the slow case did not happen again, so no new value is suggested"]
    suggested = math.ceil(times[-1] * MARGIN * 100) / 100
    again = trial(suggested)
    return lines + [
        f"  suggested limit: {suggested}s ({suggested - current:.2f}s extra, "
        f"longest seen plus {MARGIN - 1:.0%})",
        f"  checked with that limit: {again}/{runs} failed",
        f"  {confidence(runs)}",
    ]
