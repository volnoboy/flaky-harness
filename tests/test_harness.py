"""Tests for the harness itself."""
import subprocess

from harness.__main__ import ERROR, FAIL, PASS, TIMEOUT, Result, fisher_p, run_once, summarize
from harness.fingerprint import fingerprint
from harness.probe import find_wait, rewrite


def test_broken_runs_are_harness_errors(monkeypatch):
    for code in (2, 5):
        monkeypatch.setattr(
            subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, code, "", "")
        )
        assert run_once("x")[0] == ERROR


def test_hung_run_is_a_timeout(monkeypatch):
    def hang(*a, **k):
        raise subprocess.TimeoutExpired("pytest", 1)

    monkeypatch.setattr(subprocess, "run", hang)
    assert run_once("x", timeout=1)[0] == TIMEOUT


def test_summary_ignores_hung_runs_in_ratio_and_timings():
    text = summarize([Result(PASS, 1.0, ""), Result(FAIL, 3.0, ""), Result(TIMEOUT, 60.0, "")])
    assert "pass ratio: 50.0% of 2" in text
    assert "max 3.00s" in text


def test_fingerprint_points_at_own_code_and_names_the_library_error():
    traceback = """
tests/test_api.py:19:
_ _ _
.venv/lib/python3.13/site-packages/requests/adapters.py:690: ReadTimeout
"""
    failure = fingerprint("requests.exceptions.ReadTimeout: timeout=2.5", traceback)
    assert failure.error == "ReadTimeout"
    assert failure.location == "tests/test_api.py:19"


def test_run_specific_values_do_not_split_a_group():
    one = fingerprint("AssertionError: took 0.62s <x at 0x7f01>", "t.py:3: AssertionError")
    two = fingerprint("AssertionError: took 0.91s <x at 0x7f99>", "t.py:3: AssertionError")
    assert one == two


def test_real_failures_are_grouped_by_line(tmp_path, monkeypatch):
    (tmp_path / "test_two.py").write_text(
        "def test_a():\n    assert 1 == 2\n\ndef test_b():\n    raise KeyError('x')\n"
    )
    monkeypatch.chdir(tmp_path)
    result = run_once("test_two.py")
    assert [(f.error, f.location) for f in result.failures] == [
        ("AssertionError", "test_two.py:2"),
        ("KeyError", "test_two.py:5"),
    ]


def test_suite_run_judges_only_the_target(tmp_path, monkeypatch):
    (tmp_path / "test_two.py").write_text(
        "import pytest\n"
        "def test_good():\n    pass\n"
        "def test_bad():\n    assert False\n"
        "@pytest.mark.skip\ndef test_off():\n    pass\n"
    )
    monkeypatch.chdir(tmp_path)
    assert run_once("test_two.py::test_good", condition="suite").outcome == PASS
    assert run_once("test_two.py::test_bad", condition="suite").outcome == FAIL
    assert run_once("test_two.py::test_off").outcome == ERROR


def test_fisher_separates_real_gaps_from_noise():
    assert fisher_p(0, 20, 20, 20) < 0.001
    assert fisher_p(5, 20, 7, 20) > 0.05


SLEEPY = """import time
def test_x():
    done = []
    time.sleep(0.1)
    assert done
"""


def test_find_wait_looks_back_for_a_sleep():
    wait = find_wait(SLEEPY, 5)
    assert (wait.kind, wait.line, wait.seconds) == ("sleep", 4, 0.1)


def test_rewrite_changes_the_limit_without_moving_lines():
    source = "def test_x():\n    assert event.wait(timeout=0.2), 'é'\n"
    new = rewrite(source, find_wait(source, 2), 5.0, measure=True)
    assert "timed(lambda: event.wait(timeout=5.0)), 'é'" in new
    assert new.count("\n") == source.count("\n")
