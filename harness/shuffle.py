"""pytest plugin: run tests in a random order set by FLAKY_SHUFFLE_SEED."""
import os
import random


def pytest_collection_modifyitems(items):
    random.Random(int(os.environ["FLAKY_SHUFFLE_SEED"])).shuffle(items)
