"""Tests against free public APIs (no keys). Be gentle: these are shared services."""
import random

import pytest
import requests

pytestmark = pytest.mark.network


def test_post_has_expected_fields():
    """Stable control: should pass whenever the service is up."""
    r = requests.get("https://jsonplaceholder.typicode.com/posts/1", timeout=10)
    r.raise_for_status()
    assert {"userId", "id", "title", "body"} <= r.json().keys()


def test_weather_is_fast_enough():
    """Depends on real latency: tight time budget."""
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={"latitude": 52.52, "longitude": 13.41, "current": "temperature_2m"},
        timeout=10,
    )
    r.raise_for_status()
    assert "temperature_2m" in r.json()["current"]
    assert r.elapsed.total_seconds() < 0.5, f"took {r.elapsed.total_seconds():.2f}s"


def test_pokemon_lookup():
    """Depends on real latency: short client timeout."""
    r = requests.get("https://pokeapi.co/api/v2/pokemon/ditto", timeout=0.5)
    r.raise_for_status()
    assert r.json()["name"] == "ditto"


def test_delayed_response():
    """Deliberately flaky: the server delay sometimes exceeds the timeout."""
    delay = random.choice([0, 0, 0, 3])
    r = requests.get(f"https://httpbin.org/delay/{delay}", timeout=2.5)
    assert r.status_code == 200
