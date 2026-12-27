"""The agent loop, driven by a scripted model so no API call is made."""
from types import SimpleNamespace as NS

import pytest

from harness.agent import Workspace, fix


def use(name, **args):
    return NS(type="tool_use", id=name, name=name, input=args)


class ScriptedClient:
    def __init__(self, *turns):
        self.turns = list(turns)
        self.requests = []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **request):
        self.requests.append(list(request["messages"]))
        content = self.turns.pop(0)
        stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
        return NS(content=content, stop_reason=stop)


def test_tools_cannot_leave_the_copy(tmp_path):
    workspace = Workspace(tmp_path, None)
    for path in ("../secret", "/etc/passwd", ".env", ".git/config"):
        with pytest.raises(ValueError):
            workspace.resolve(path)


def test_loop_edits_a_copy_and_flags_a_weakened_test(tmp_path, monkeypatch):
    original = "def test_x():\n    assert False\n"
    (tmp_path / "test_x.py").write_text(original)
    monkeypatch.chdir(tmp_path)
    client = ScriptedClient(
        [use("read_file", path="missing.py")],
        [use("replace_in_file", path="test_x.py", old="assert False", new="pass")],
        [NS(type="text", text="done")],
    )

    patch, summary = fix("test_x.py::test_x", "report", lambda cwd: ("all passed", True),
                         client=client, log=lambda line: None)

    assert client.requests[1][-1]["content"][0]["is_error"]
    assert "+    pass" in patch
    assert "SUSPICIOUS" in summary and "fewer assert" in summary
    assert (tmp_path / "test_x.py").read_text() == original
