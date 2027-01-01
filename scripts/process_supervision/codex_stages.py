"""One read-only Codex app-server turn. The process runner owns pipes and deadlines."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable


def _fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate protocol key")
    return result


def _invalid(_):
    raise ValueError("non-finite protocol number")


def _require(condition):
    if not condition:
        raise ValueError("invalid staged Codex exchange")


def _identifier(value):
    _require(type(value) is str and 0 < len(value) <= 256 and value.isprintable())
    return value


def _starting_turn(turn):
    _require(type(turn) is dict and turn.get("status") == "inProgress"
             and turn.get("items") == [] and turn.get("error") is None)
    return _identifier(turn.get("id"))


def _task_echo(item, expected, previous):
    identity = _identifier(item.get("id"))
    _require((previous is None or previous == identity) and item.get("content") == expected)
    return identity


class AnswerDeltas:
    """Reconcile optional Codex text fragments within one bounded turn."""

    def __init__(self):
        self._streams: dict[str, bytearray] = {}

    def append(self, item_id: str, delta: object) -> bool:
        if type(delta) is not str:
            return False
        self._streams.setdefault(item_id, bytearray()).extend(delta.encode())
        return True

    def matches(self, completed: dict[str, dict]) -> bool:
        for item_id, streamed in self._streams.items():
            item = completed.get(item_id)
            if (not item or item.get("type") != "agentMessage"
                    or type(item.get("text")) is not str or item["text"].encode() != streamed):
                return False
        return True


class CodexStages:
    """No turn before all source checks and ordered client acknowledgements."""

    def __init__(self, frames: tuple[str, ...], entry: Path, recheck: Callable[[Callable[[], None]], None],
                 *, global_entry: Path | None = None):
        _require(type(frames) is tuple and frames and callable(recheck))
        _require(all(type(s) is str and s.strip() for s in frames))
        self.frames = frames
        self.sources = (entry,) if global_entry is None else (global_entry, entry)
        self.recheck = recheck
        self._sent = 0
        self._thread = None
        self._settings = None
        self._turn = None
        self._start_notified = False
        self._answer_id = None
        self._deltas = AnswerDeltas()
        self._completed_answer = None
        self._output = None
        self.warnings = 0
        self._digest = hashlib.sha256()

    def _bind_answer(self, value):
        identity = _identifier(value)
        _require(self._answer_id is None or self._answer_id == identity)
        self._answer_id = identity

    def _answer_text(self, item):
        self._bind_answer(item.get("id"))
        text = item.get("text")
        _require(item.get("phase") in (None, "final_answer") and type(text) is str and text.strip())
        return text

    def _send(self, pipe, method, params):
        self._sent += 1
        record = {"method": method, "params": params}
        if method != "initialized":
            record["id"] = self._sent
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        pipe.write_line(line)

    def _read(self, pipe, *, expected_input=None, starting=False):
        terminal = expected_input is not None
        task_id = None
        task_completed = False
        while True:
            line = pipe.read_line()
            self._digest.update(line)
            obj = json.loads(line.decode("utf-8"), object_pairs_hook=_fields, parse_constant=_invalid)
            _require(type(obj) is dict and "error" not in obj)
            if "id" in obj:
                # No server request (including approval) can be answered as a reply.
                _require(not terminal and "method" not in obj and type(obj["id"]) is int
                         and obj["id"] == self._sent and type(obj.get("result")) is dict)
                return obj["result"]
            name, info = obj.get("method"), obj.get("params")
            _require(type(info) is dict)
            if "threadId" in info:
                _require(self._thread is not None and info["threadId"] == self._thread)
            if name == "turn/completed":
                _require(terminal and info.get("threadId") == self._thread)
                # Codex can omit the user message from the turn summary.
                # Require a completed echo and reconcile every summary copy.
                turn = info["turn"]
                echoes = [item for item in turn["items"] if item["type"] == "userMessage"]
                _require(len(echoes) <= 1 and (task_completed or len(echoes) == 1))
                if echoes:
                    _task_echo(echoes[0], expected_input, task_id)
                return turn
            if name in ("item/started", "item/completed"):
                _require(terminal and info.get("turnId") == self._turn
                         and info.get("threadId") == self._thread
                         and info["item"]["type"] in ("userMessage", "agentMessage", "reasoning"))
                if info["item"]["type"] == "userMessage":
                    _require(not task_completed and (task_id is None or name == "item/completed"))
                    task_id = _task_echo(info["item"], expected_input, task_id)
                    task_completed = name == "item/completed"
                if info["item"]["type"] == "agentMessage":
                    _require(self._completed_answer is None)
                    if name == "item/started":
                        self._bind_answer(info["item"].get("id"))
                    else:
                        self._completed_answer = self._answer_text(info["item"])
            elif name == "turn/started":
                # The start notification can race its RPC reply. It never
                # authorizes items or completion before that reply.
                _require((starting or terminal) and not self._start_notified
                         and info.get("threadId") == self._thread)
                turn = _starting_turn(info.get("turn"))
                if starting:
                    self._turn = turn
                else:
                    _require(turn == self._turn)
                self._start_notified = True
            elif name == "thread/settings/updated":
                settings = info["threadSettings"]
                _require(self._settings is not None and info["threadId"] == self._thread
                         and all(settings[k] == v for k, v in self._settings.items()))
            elif name == "warning":
                self.warnings += 1
            elif name == "thread/started":
                _require(info["thread"]["id"] == self._thread)
            else:
                _require(name in {"remoteControl/status/changed", "thread/status/changed",
                                  "account/rateLimits/updated", "thread/tokenUsage/updated",
                                  "item/agentMessage/delta", "item/reasoning/summaryTextDelta",
                                  "item/reasoning/summaryPartAdded", "item/reasoning/textDelta"})
                if name.startswith("item/") or name == "thread/tokenUsage/updated":
                    _require(terminal and info.get("threadId") == self._thread
                             and info.get("turnId") == self._turn)
                if name == "item/agentMessage/delta":
                    _require(self._completed_answer is None)
                    self._bind_answer(info.get("itemId"))
                    _require(self._deltas.append(self._answer_id, info.get("delta")))

    def _request(self, pipe, method, **params):
        self._send(pipe, method, params)
        return self._read(pipe, starting=method == "turn/start")

    def run(self, pipe, *, cwd: Path, model: str, effort: str, body: bytes):
        _require(self._sent == 0)
        self._request(pipe, "initialize", clientInfo={"name": "orche", "version": "1"},
                      capabilities={"experimentalApi": True})
        self._send(pipe, "initialized", {})
        started = self._request(pipe, "thread/start", model=model, cwd=str(cwd),
                                ephemeral=True, allowProviderModelFallback=False,
                                config={"web_search": "disabled", "agents": {"enabled": False},
                                        "features": {"apps": False, "shell_tool": False,
                                                     "multi_agent_v2": False, "goals": False}},
                                sandbox="read-only", approvalPolicy="untrusted")
        self._thread = _identifier(started["thread"]["id"])
        _require(started["model"] == model and Path(started["cwd"]) == cwd
                 and started["approvalPolicy"] == "untrusted"
                 and started["sandbox"] == {"type": "readOnly", "networkAccess": False}
                 and tuple(Path(x) for x in started["instructionSources"]) == self.sources)
        self._settings = dict(model=model, modelProvider=started["modelProvider"],
                              cwd=started["cwd"], sandboxPolicy=started["sandbox"],
                              approvalPolicy=started["approvalPolicy"], effort=effort)
        for frame in self.frames:
            self.recheck(pipe.check_active)
            message = {"type": "message", "role": "user",
                       "content": [{"type": "input_text", "text": frame}]}
            reply = self._request(pipe, "thread/inject_items", threadId=self._thread, items=[message])
            _require(reply == {})
        self.recheck(pipe.check_active)
        task = [{"type": "text", "text": body.decode(), "text_elements": []}]
        response = self._request(pipe, "turn/start", threadId=self._thread, model=model,
                                 effort=effort, input=task)
        acknowledged = _starting_turn(response.get("turn"))
        _require(self._turn is None or self._turn == acknowledged)
        self._turn = acknowledged
        completed = self._read(pipe, expected_input=task)
        _require(completed["id"] == self._turn and completed["status"] == "completed"
                 and completed.get("error") is None)
        items = completed["items"]
        _require(all(item["type"] in ("userMessage", "reasoning", "agentMessage") for item in items))
        answers = [item for item in items if item["type"] == "agentMessage"]
        _require(len(answers) == 1)
        text = self._answer_text(answers[0])
        _require(self._deltas.matches({self._answer_id: answers[0]}))
        _require(self._completed_answer is None or self._completed_answer == text)
        self.recheck(pipe.check_active)
        self._output = text.encode()

    def result(self, raw: bytes, limit: int) -> bytes:
        # Never reinterpret partial, trailing or foreign capture as an exec transcript.
        _require(self._output is not None and len(self._output) <= limit
                 and hashlib.sha256(raw).digest() == self._digest.digest())
        return self._output
