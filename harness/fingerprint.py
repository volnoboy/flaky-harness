"""Read pytest's JUnit XML and reduce each failure to a comparable fingerprint."""
import re
import xml.etree.ElementTree as ET
from typing import NamedTuple


class Failure(NamedTuple):
    error: str     # exception type, e.g. AssertionError
    location: str  # file:line in your code
    message: str   # with run-specific values removed


# A traceback entry in pytest output: "path/file.py:12: ErrorType"
ENTRY = re.compile(r"^(\S[^\n]*?\.py):(\d+):(?: (\w+))?\s*$", re.MULTILINE)

# Values that change from run to run. Short integers such as HTTP status codes stay.
NOISE = [
    (re.compile(r"0x[0-9a-fA-F]+"), "<addr>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"), "<uuid>"),
    (re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:?\d\d)?"), "<time>"),
    (re.compile(r"\d+\.\d+"), "<n>"),
    (re.compile(r"\d{4,}"), "<n>"),
]


def normalize(message):
    lines = message.strip().splitlines()
    text = lines[0] if lines else ""
    for pattern, replacement in NOISE:
        text = pattern.sub(replacement, text)
    return text


def is_own_code(path):
    return "site-packages" not in path and not path.startswith(("/", ".."))


def fingerprint(message, traceback):
    entries = ENTRY.findall(traceback)
    if not entries:
        return Failure("unknown", "unknown", normalize(message))
    # The last entry names the exception; it may be deep inside a library.
    error = entries[-1][2] or "unknown"
    # Report the deepest line that is yours, since that is what you can change.
    own = [e for e in entries if is_own_code(e[0])]
    path, line, _ = (own or entries)[-1]
    return Failure(error, f"{path}:{line}", normalize(message))


def matches(case, target):
    """Is this JUnit testcase the test named by target (path::Class::name)?"""
    path, *parts = target.split("::")
    module = path.removesuffix(".py").replace("/", ".").removeprefix("..")
    classname, name = case.get("classname", ""), case.get("name", "")
    if not path.endswith(".py"):
        return True
    if not parts:
        return classname == module or classname.startswith(module + ".")
    *classes, wanted = parts
    return classname == ".".join([module, *classes]) and (
        name == wanted or name.startswith(wanted + "[")
    )


class Report(NamedTuple):
    ran: int          # matching tests that were not skipped
    failures: list
    seconds: float    # time pytest measured for the matching tests


def parse_report(xml_path, target):
    """Read the results for target from a JUnit XML file."""
    cases = [c for c in ET.parse(xml_path).getroot().iter("testcase") if matches(c, target)]
    failures = [
        fingerprint(node.get("message", ""), node.text or "")
        for case in cases
        for node in case
        if node.tag in ("failure", "error")
    ]
    ran = sum(case.find("skipped") is None for case in cases)
    return Report(ran, failures, sum(float(c.get("time", 0)) for c in cases))
