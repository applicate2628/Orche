"""Ownership boundary between staged retrieval, Codex and terminal capture."""
import json
from pathlib import Path

import pytest

from scripts.process_supervision.codex_stages import CodexStages


class Pipe:
    def __init__(self, root, fault):
        self.root = root
        self.fault = fault
        self.input = []
        self.sent = []
        self.raw = b""

    def check_active(self):
        if self.fault == "cancelled" and len(self.sent) == 4:
            raise InterruptedError

    def write_line(self, line):
        request = json.loads(line)
        self.sent.append(request)
        method = request["method"]
        if method == "initialized":
            return
        result = {}
        seq = request["id"]
        if method == "thread/start":
            assert request["params"]["allowProviderModelFallback"] is False
            result = dict(thread={"id": "t"}, cwd=str(self.root), model="m", modelProvider="p",
                          approvalPolicy="untrusted", sandbox=dict(type="readOnly", networkAccess=False),
                          instructionSources=[str(self.root / "AGENTS.md")])
            if self.fault in ("pair", "reversed", "duplicate"):
                result["instructionSources"].insert(0, str(self.root / "home" / "AGENTS.md"))
                if self.fault == "reversed":
                    result["instructionSources"].reverse()
                if self.fault == "duplicate":
                    result["instructionSources"][0] = result["instructionSources"][1]
            if self.fault == "extra-source":
                result["instructionSources"].append(str(self.root / "more"))
        elif method == "thread/inject_items" and seq == 5:
            if self.fault == "replay":
                seq -= 1
            if self.fault == "interrupted":
                raise InterruptedError
            if self.fault == "server-request":
                self.input.append(dict(id=seq, method="approval", params={}, result={}))
            if self.fault == "settings":
                self.input.append(dict(method="thread/settings/updated",
                                       params=dict(threadId="t", threadSettings={"model": "other"})))
        elif method == "turn/start":
            result = {"turn": {"id": "one"}}
        self.input.append(dict(id=seq, result=result))
        if method == "turn/start":
            answer = dict(type="agentMessage", id="answer", text="GATE: REVISE")
            notification = answer.copy()
            if self.fault == "conflict":
                notification["text"] = "GATE: BLOCKED"
            if self.fault == "wrong-id":
                notification["id"] = "another"
            self.input.append(dict(method="item/completed",
                                   params=dict(threadId="t", turnId="one", item=notification)))
            items = [answer]
            if self.fault == "two":
                items.append(answer)
            if self.fault == "tool":
                items.append(dict(type="commandExecution"))
            turn = dict(status="completed", items=items, id="other" if self.fault == "foreign" else "one")
            self.input.append(dict(method="turn/completed", params=dict(threadId="t", turn=turn)))

    def read_line(self):
        line = json.dumps(self.input.pop(0)).encode() + b"\n"
        self.raw += line
        return line


@pytest.mark.parametrize("fault", [
    "extra-source", "replay", "interrupted", "server-request", "settings", "drift",
    "pair", "reversed", "duplicate", "missing-global",
    "two", "tool", "foreign", "conflict", "wrong-id", "cancelled", None,
])
def test_staged_turn_has_one_owner_and_one_exact_capture(tmp_path: Path, fault):
    pipe = Pipe(tmp_path, fault)
    checks = []

    def check(guard):
        guard()
        checks.append(len(pipe.sent))
        if fault == "drift" and len(checks) == 3:
            raise ValueError("changed")

    home = tmp_path / "home" / "AGENTS.md" if fault in ("pair", "reversed", "duplicate", "missing-global") else None
    stage = CodexStages(("a", "b"), tmp_path / "AGENTS.md", check, global_entry=home)
    args = dict(cwd=tmp_path, model="m", effort="high", body=b"task")
    if fault and fault != "pair":
        with pytest.raises((ValueError, InterruptedError)):
            stage.run(pipe, **args)
        if fault == "cancelled":
            assert len(pipe.sent) == 4
        if fault not in ("two", "tool", "foreign", "conflict", "wrong-id"):
            assert all(row["method"] != "turn/start" for row in pipe.sent)
        with pytest.raises(ValueError):
            stage.result(pipe.raw, 512)
        return
    stage.run(pipe, **args)
    assert checks == [3, 4, 5, 6]
    assert [r["params"]["items"][0]["content"][0]["text"] for r in pipe.sent[3:5]] == ["a", "b"]
    assert pipe.sent[-1]["params"]["input"][0]["text"] == "task"
    assert stage.result(pipe.raw, 512) == b"GATE: REVISE"
    for raw, size in ((pipe.raw + b"{}\n", 512), (pipe.raw[:-1], 512), (pipe.raw, 2)):
        with pytest.raises(ValueError):
            stage.result(raw, size)
    with pytest.raises(ValueError):
        stage.run(pipe, **args)
