"""Tests for the harness itself."""
import subprocess

from harness.__main__ import ERROR, FAIL, PASS, TIMEOUT, run_once, summarize


def fake_run(returncode):
    return lambda *a, **k: subprocess.CompletedProcess(a, returncode, "", "")


def test_exit_codes_are_classified(monkeypatch):
    for code, expected in [(0, PASS), (1, FAIL), (2, ERROR), (5, ERROR)]:
        monkeypatch.setattr(subprocess, "run", fake_run(code))
        assert run_once("x")[0] == expected


def test_hung_run_is_a_timeout(monkeypatch):
    def hang(*a, **k):
        raise subprocess.TimeoutExpired("pytest", 1)

    monkeypatch.setattr(subprocess, "run", hang)
    assert run_once("x", timeout=1)[0] == TIMEOUT


def test_summary_ignores_hung_runs_in_ratio_and_timings():
    text = summarize([(PASS, 1.0, ""), (FAIL, 3.0, ""), (TIMEOUT, 60.0, "")])
    assert "pass ratio: 50.0% of 2" in text
    assert "max 3.00s" in text
