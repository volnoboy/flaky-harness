# flaky-harness

Finds out why a pytest test is flaky.

## Setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

    uv sync

`uv run` also syncs by itself, so there is no environment to activate.

For `--analyze`, sign in to the Claude API:

    ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart

With a key in `.env` (copy `.env.example`), add `--env-file .env` after `uv run`.

`--fix` sends the report and any project file the agent reads to the API. It edits a
temporary copy and writes `fix.patch`, but it **runs model-written code on your machine**
with your permissions. Use a container if that is a concern.

`--analyze` sends the test output (which may include source lines and values) to the API.

## Use

    uv run python -m harness tests/test_local.py::test_slow_worker --runs 20
    uv run python -m harness tests/test_local.py::test_slow_worker --analyze
    uv run python -m harness tests/test_order.py::test_reads_cache --runs 20 --conditions alone,suite,random
    uv run python -m harness tests/test_local.py::test_slow_worker --runs 40 --probe
    uv run python -m harness tests/test_local.py::test_slow_worker --runs 20 --fix
    uv run pytest -m "not network"

The network tests call jsonplaceholder, Open-Meteo, PokeAPI and httpbin.
Don't run them hundreds of times in a row: you may be rate limited.

## Roadmap

1. Repeat runs, pass ratio, timings (done)
2. Failure fingerprints (done)
3. Conditions: suite, random order, parallel, CPU load (done)
4. Wait-time probing with --probe (done)
5. Agent that proposes a fix and verifies it, with --fix (done)
