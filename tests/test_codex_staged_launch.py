"""Ownership boundary between staged retrieval, Codex and terminal capture."""
import json
from pathlib import Path

import pytest

from scripts.process_supervision.codex_stages import CodexStages


START_FAILURES = ("mismatch", "premature", "early-tool", "embedded", "repeated",
                  "reply-tool", "failed-start", "error-start", "wrong-thread", "foreign-usage")


TASK_FAILURES = ("no-task", "start-only", "changed-task", "changed-task-id", "extra-input",
                 "repeated-task", "late-task-start", "changed-summary", "duplicate-summary")


ANSWER_FAILURES = ("replaced-answer", "foreign-delta", "commentary-event",
                   "commentary-summary", "missing-answer-id", "changed-stream", "truncated-stream")
SUCCESSES = ("pair", "early", "summary-only", "both", "streamed", "answer-summary")


HOOK_FAILURES = ("hook-open", "hook-error", "hook-foreign", "hook-rebound", "hook-replay", "hook-absent",
                 "hook-early-stop", "hook-late-prompt", "hook-missing-member")


class Pipe:
    def __init__(self, root, fault):
        self.root = root
        self.fault = fault
        self.input = []
        self.sent = []
        self.raw = b""

    def hooks(self, event, order):
        for source, folder in (("user", self.root / "home"), ("project", self.root / ".codex")):
            if order == 3 and self.fault == "hook-missing-member" and source == "user":
                continue
            run = dict(id=source + event + str(order), eventName=event, handlerType="command", executionMode="sync",
                       scope="thread" if event == "sessionStart" else "turn", source=source,
                       sourcePath=str(folder / "hooks.json"), displayOrder=order, status="running", entries=[])
            info = dict(threadId="t", turnId="one", run=run)
            self.input.append(dict(method="hook/started", params=info))
            finish = dict(info, run=dict(run, status="completed"))
            if source == "project" and event == "stop":
                if self.fault == "hook-open":
                    return
                if self.fault == "hook-error":
                    finish["run"]["status"] = "failed"
                if self.fault == "hook-foreign":
                    finish["turnId"] = "other"
                if self.fault == "hook-rebound":
                    finish["run"]["displayOrder"] += 1
                if self.fault == "hook-replay":
                    self.input.append(dict(method="hook/completed", params=finish))
            self.input.append(dict(method="hook/completed", params=finish))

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
            assert request["params"]["config"] == {
                "web_search": "disabled", "agents": {"enabled": False},
                "features": {"apps": False, "shell_tool": False, "multi_agent_v2": False, "goals": False},
            }
            result = dict(thread={"id": "t"}, cwd=str(self.root), model="m", modelProvider="p",
                          approvalPolicy="untrusted", sandbox=dict(type="readOnly", networkAccess=False),
                          instructionSources=[str(self.root / "AGENTS.md")])
            if self.fault in ("pair", "reversed", "duplicate", *HOOK_FAILURES):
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
            turn = dict(id="one", status="inProgress", items=[], error=None)
            if self.fault == "early" or self.fault in START_FAILURES:
                notification = dict(turn)
                if self.fault == "mismatch":
                    notification["id"] = "other"
                if self.fault == "embedded":
                    notification["items"] = [dict(type="commandExecution")]
                if self.fault == "failed-start":
                    notification["status"] = "failed"
                if self.fault == "error-start":
                    notification["error"] = {"message": "failed"}
                event = dict(method="turn/started", params=dict(
                    threadId="foreign" if self.fault == "wrong-thread" else "t", turn=notification))
                self.input.append(event)
                if self.fault == "reply-tool":
                    turn["items"] = [dict(type="commandExecution")]
                if self.fault == "premature":
                    self.input.append(dict(method="turn/completed", params=dict(threadId="t", turn={"id": "one"})))
                if self.fault == "early-tool":
                    self.input.append(dict(method="item/started", params=dict(
                        threadId="t", turnId="one", item={"type": "commandExecution"})))
            result = {"turn": turn}
        self.input.append(dict(id=seq, result=result))
        if method == "turn/start":
            if self.fault == "repeated":
                self.input.append(event)
            if self.fault == "foreign-usage":
                self.input.append(dict(method="thread/tokenUsage/updated", params=dict(threadId="t", turnId="other")))
            if self.fault in ("pair", *HOOK_FAILURES) and self.fault != "hook-absent":
                self.hooks("sessionStart", 0)
                self.hooks("sessionStart", 3)
                if self.fault != "hook-late-prompt":
                    self.hooks("userPromptSubmit", 1)
                if self.fault == "hook-early-stop":
                    self.hooks("stop", 2)
            task = dict(type="userMessage", id="u", content=request["params"]["input"])
            if self.fault not in ("no-task", "summary-only"):
                started = dict(method="item/started", params=dict(threadId="t", turnId="one", item=task))
                self.input.append(started)
                if self.fault != "start-only":
                    seen = task.copy()
                    if self.fault == "changed-task":
                        seen["content"] = [dict(task["content"][0], text="other")]
                    if self.fault == "changed-task-id":
                        seen["id"] = "another"
                    if self.fault == "extra-input":
                        seen["content"] = task["content"] * 2
                    event = dict(method="item/completed", params=dict(threadId="t", turnId="one", item=seen))
                    self.input.append(event)
                    if self.fault == "repeated-task":
                        self.input.append(event)
                    if self.fault == "late-task-start":
                        self.input.append(started)
            answer = dict(type="agentMessage", id="answer", text="GATE: REVISE")
            if self.fault in ("replaced-answer", "foreign-delta", "streamed", "changed-stream", "truncated-stream"):
                answer["phase"] = "final_answer"
                start_id = "other" if self.fault == "replaced-answer" else answer["id"]
                delta_id = "other" if self.fault == "foreign-delta" else answer["id"]
                self.input.append(dict(method="item/started", params=dict(
                    threadId="t", turnId="one", item=dict(answer, id=start_id, text=""))))
                chunks = ["GATE: ", "BLOCKED" if self.fault == "changed-stream" else "REVISE"]
                if self.fault == "truncated-stream":
                    chunks.pop()
                for chunk in chunks:
                    self.input.append(dict(method="item/agentMessage/delta", params=dict(
                        threadId="t", turnId="one", itemId=delta_id, delta=chunk)))
            notification = answer.copy()
            if self.fault == "conflict":
                notification["text"] = "GATE: BLOCKED"
            if self.fault == "wrong-id":
                notification["id"] = "another"
            if self.fault == "commentary-event":
                notification["phase"] = "commentary"
            if self.fault == "commentary-summary":
                answer["phase"] = "commentary"
            if self.fault == "missing-answer-id":
                del answer["id"]
            if self.fault not in ("missing-answer-id", "answer-summary"):
                self.input.append(dict(method="item/completed",
                                       params=dict(threadId="t", turnId="one", item=notification)))
            if self.fault in ("pair", *HOOK_FAILURES) and self.fault != "hook-absent":
                if self.fault == "hook-late-prompt":
                    self.hooks("userPromptSubmit", 1)
                if self.fault != "hook-early-stop":
                    self.hooks("stop", 2)
            items = [answer]
            if self.fault in ("summary-only", "both", "duplicate-summary"):
                items.insert(0, task)
            if self.fault == "duplicate-summary":
                items.insert(0, task)
            if self.fault == "changed-summary":
                items.insert(0, dict(task, id="different"))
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
    "reversed", "duplicate", "missing-global",
    "two", "tool", "foreign", "conflict", "wrong-id", "cancelled",
    *START_FAILURES, *TASK_FAILURES, *ANSWER_FAILURES, *HOOK_FAILURES, *SUCCESSES, None,
])
def test_staged_turn_has_one_owner_and_one_exact_capture(tmp_path: Path, fault):
    pipe = Pipe(tmp_path, fault)
    checks = []

    def check(guard):
        guard()
        checks.append(len(pipe.sent))
        if fault == "drift" and len(checks) == 3:
            raise ValueError("changed")

    home = tmp_path / "home" / "AGENTS.md" if fault in ("pair", "reversed", "duplicate", "missing-global", *HOOK_FAILURES) else None
    events = {s: ("SessionStart", "SessionStart", "UserPromptSubmit", "Stop") for s in ("user", "project")}
    stage = CodexStages(("a", "b"), tmp_path / "AGENTS.md", check, global_entry=home,
                        hook_events=events if home else None)
    args = dict(cwd=tmp_path, model="m", effort="high", body=b"task")
    if fault and fault not in SUCCESSES:
        with pytest.raises((ValueError, InterruptedError)):
            stage.run(pipe, **args)
        if fault == "cancelled":
            assert len(pipe.sent) == 4
        if fault not in ("two", "tool", "foreign", "conflict", "wrong-id", *START_FAILURES,
                         *TASK_FAILURES, *ANSWER_FAILURES, *HOOK_FAILURES):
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
