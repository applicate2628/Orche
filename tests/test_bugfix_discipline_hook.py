"""Regression tests for the bugfix-discipline PreToolUse hook's genuine-user
detection (Task 8 false-positive fix).

The hook used to match bug-trigger phrases against the most recent role=user
transcript entry. In Claude Code, tool_result blocks and harness injections
(system-reminder, task-notification) are ALSO recorded as role=user, so a long
tool-heavy turn made the "last user message" a tool_result or notification full
of trigger words ("fix", "Error:", "broken") → the guard fired on legitimate
edits. The fix (last_genuine_user_message) skips tool_result / injected entries
and strips injected spans, so triggers match only the human's actual message.

These tests assert: (1) genuine bug reports still fire the guard; (2) trigger
words coming only from tool_result / system-reminder / task-notification do NOT
fire it; (3) a real bug report buried behind many tool_result entries is still
found (false-negative fix); (4) override marker and discipline-engaged turns
still allow. Run against BOTH the Claude and Codex copies of the hook.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from _module_loading_support import load_module

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS = (
    REPO_ROOT / 'adapters/claude' / "agents" / "scripts" / "check-bugfix-discipline.py",
    REPO_ROOT / "src.codex" / "skills" / "lead" / "scripts" / "check-bugfix-discipline.py",
)


def user(text: str) -> dict:
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def tool_result(text: str) -> dict:
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": text}]}}


def assistant(text: str) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def codex_user(text: str) -> dict:
    # Codex rollout shape: the message is nested under `payload`, blocks are input_text.
    return {"type": "response_item", "payload": {"type": "message", "role": "user",
            "content": [{"type": "input_text", "text": text}]}}


def codex_function_call(name: str, arguments: str) -> dict:
    # Codex model tool call (the call the model makes, not its output).
    return {"type": "response_item", "payload": {"type": "function_call", "name": name, "arguments": arguments}}


def top_level_tool_output(text: str) -> dict:
    # A non-user, non-assistant tool-output entry whose text is read by the
    # extract_text top-level fallback (the override-bypass shape Codex found).
    return {"type": "function_call_output", "output": text}


def assistant_tool_use(name: str, input_obj: dict) -> dict:
    # An assistant entry whose only content is a tool_use block (e.g. an Edit
    # whose new_string contains the marker because it edits a doc about it).
    return {"type": "assistant", "message": {"role": "assistant",
            "content": [{"type": "tool_use", "name": name, "input": input_obj}]}}


def compact_summary(text: str) -> dict:
    """The harness's post-compaction continuation prompt.

    role=user with real prose, so every text-shaped genuine-user test passes it --
    but no human typed it. Marked by the harness's own `isCompactSummary` flag, which
    is what the hook keys on (the preamble's wording is not ours and can change).
    """
    entry = user(text)
    entry["isCompactSummary"] = True
    return entry

def run_hook(script: Path, entries: list[dict], tool_name: str = "Edit") -> subprocess.CompletedProcess:
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
        transcript = f.name
    envelope = {"transcript_path": transcript, "tool_name": tool_name}
    return subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(envelope, ensure_ascii=False),
        capture_output=True, text=True, encoding="utf-8",
    )


def denies(p: subprocess.CompletedProcess) -> bool:
    return '"permissionDecision"' in p.stdout and '"deny"' in p.stdout


def test_framed_patch_invocation_variants_share_code_guard() -> None:
    with tempfile.TemporaryDirectory() as directory:
        transcript = Path(directory) / "turn.jsonl"
        transcript.write_text(
            json.dumps(user("fix the broken renderer")) + "\n" +
            json.dumps(assistant("Looking at the failure.")) + "\n",
            encoding="utf-8",
        )
        markdown = "*** Begin Patch\n*** Update File: docs/guide.md\n@@\n-old\n+new\n*** End Patch"
        code = "*** Begin Patch\n*** Update File: src/app.py\n@@\n-old\n+new\n*** End Patch"
        for script in HOOKS:
            for name in ("apply_patch", "functions.apply_patch"):
                for key in ("command", "patch", "input"):
                    envelope = {"transcript_path": str(transcript), "tool_name": name, "tool_input": {key: markdown}}
                    result = subprocess.run([sys.executable, "-B", str(script)], input=json.dumps(envelope),
                                            capture_output=True, text=True, encoding="utf-8")
                    assert result.returncode == 0 and result.stdout == "" and result.stderr == ""
                for payload in ({"patch": code}, {"patch": markdown, "input": markdown},
                                {"patch": markdown.replace("*** End Patch", "*** Update File: src/app.py\n@@\n+x\n*** End Patch")}):
                    envelope = {"transcript_path": str(transcript), "tool_name": name, "tool_input": payload}
                    result = subprocess.run([sys.executable, "-B", str(script)], input=json.dumps(envelope),
                                            capture_output=True, text=True, encoding="utf-8")
                    assert result.returncode == 0 and denies(result) and result.stderr == ""


@pytest.mark.parametrize("platform", ["nt", "posix"])
def test_local_exclusion_probe_uses_windows_console_policy(tmp_path, monkeypatch, platform) -> None:
    canon = REPO_ROOT / "scripts/universal-hooks/scripts/check-bugfix-discipline.py"
    monkeypatch.syspath_prepend(str(canon.parent))
    hook = load_module(canon, "bugfix_discipline_probe")
    local_exclude = tmp_path / ".git" / "info" / "exclude"
    local_exclude.parent.mkdir(parents=True)
    local_exclude.touch()
    run = Mock(return_value=subprocess.CompletedProcess([], 0, f"true\n{local_exclude}\n"))
    process = SimpleNamespace(
        run=run, DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE,
        SubprocessError=subprocess.SubprocessError, CREATE_NO_WINDOW=0x08000000,
    )
    monkeypatch.setattr(hook, "subprocess", process)
    monkeypatch.setattr(hook, "os", SimpleNamespace(
        name=platform, get_exec_path=lambda: [str(tmp_path)], environ={},
    ))
    monkeypatch.setattr(hook, "shutil", SimpleNamespace(which=lambda path: path))

    assert hook._is_repository_exclusion(str(tmp_path), (str(local_exclude),))
    run.assert_called_once()
    assert run.call_args.kwargs["timeout"] == 2
    assert run.call_args.kwargs.get("creationflags", 0) == (
        process.CREATE_NO_WINDOW if platform == "nt" else 0
    )

    run.return_value.returncode = 1
    assert not hook._is_repository_exclusion(str(tmp_path), (str(local_exclude),))
    run.side_effect = subprocess.TimeoutExpired([], 2)
    assert not hook._is_repository_exclusion(str(tmp_path), (str(local_exclude),))


def test_repository_local_exclusion_is_not_a_code_fix(tmp_path, monkeypatch) -> None:
    # All Git state, including the only rule written below, belongs to this fixture.
    for key in tuple(os.environ):
        if key.upper().startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def git(root, *args, code=0):
        proc = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=10)
        assert proc.returncode == code, proc.stderr
        return proc.stdout

    repo = tmp_path / "project with spaces"
    repo.mkdir()
    git(repo, "init", "-q", "--template=")
    exclude = repo / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_bytes(b"# Existing rules\n/other.local\n")
    # Same basename and suffix, but tracked application data, not metadata.
    tracked = repo / "info" / "exclude"
    tracked.parent.mkdir()
    tracked.write_bytes(b"accepted")
    git(repo, "add", "--", "info/exclude")
    git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "Fixture")
    linked = tmp_path / "linked checkout"
    git(repo, "worktree", "add", "--detach", str(linked))
    transcript = tmp_path / "turn.jsonl"
    transcript.write_text(json.dumps(codex_user("Fix the broken renderer.")) + "\n", encoding="utf-8")
    original = exclude.read_bytes()
    prefix = "*** Begin Patch\n"
    suffix = "*** End Patch"

    def update(target):
        return f"*** Update File: {target}\n@@\n existing\n+example\n"

    def run(script, name, data, cwd=repo, env=None):
        envelope = {
            "cwd": None if cwd is None else str(cwd),
            "transcript_path": str(transcript),
            "tool_name": name,
            "tool_input": data,
        }
        result = subprocess.run(
            [sys.executable, "-B", str(script)], input=json.dumps(envelope),
            capture_output=True, text=True, encoding="utf-8", cwd=repo, env=env,
        )
        assert result.returncode == 0 and result.stderr == "", result
        return denies(result)

    for script in HOOKS:
        assert not run(script, "apply_patch", {"patch": prefix + update(".git/info/exclude") + suffix})
        assert not run(script, "Edit", {"file_path": str(exclude)})
        assert not run(script, "Edit", {"file_path": str(exclude)}, cwd=linked)
        assert run(script, "apply_patch", {"patch": prefix + update(".git/info/exclude") + suffix},
                   cwd=linked)
        assert run(script, "apply_patch", {"patch": prefix + update("src/app.py") + suffix})
        assert run(script, "apply_patch", {"patch": prefix + update(".git/info/exclude") + update("src/app.py") + suffix})
        assert run(script, "Edit", {"file_path": str(repo / ".git" / "config")})
        assert run(script, "Edit", {"file_path": str(tracked)})
        assert run(script, "apply_patch", {"patch": prefix + update("info/exclude") + suffix})
        assert run(script, "Edit", {"file_path": str(exclude)}, cwd=repo / ".git")
        assert run(script, "Edit", {"file_path": str(exclude), "path": "src/app.py"})
        assert run(script, "Edit", {"file_path": str(exclude)}, cwd=tmp_path)
        assert run(script, "Edit", {"file_path": " " + str(exclude)})
        assert run(script, "Edit", {"file_path": str(exclude), "path": ""})
        assert run(script, "Edit", {"file_path": str(exclude)}, cwd=None)
        relative_path_only = {**os.environ, "PATH": "."}
        assert run(script, "Edit", {"file_path": str(exclude)}, env=relative_path_only)
        assert run(script, "Edit", {"file_path": str(exclude)}, cwd="relative")
        alias = prefix + "*** Update File: .git/info/exclude\n*** Move to: src/app.py\n@@\n existing\n+example\n" + suffix
        assert run(script, "apply_patch", {"patch": alias})
    assert exclude.read_bytes() == original

    # A separate Git oracle for the owner's approved, literal rule, not a hook writer.
    local, adjacent = "copy[1].bin", "copy1.bin"
    (repo / local).write_bytes(b"accepted")
    assert git(repo, "hash-object", "--no-filters", local) == git(repo, "rev-parse", "HEAD:info/exclude")
    tracked.write_bytes(b"staged")
    git(repo, "add", "--", "info/exclude")
    tracked.write_bytes(b"unstaged")
    for root in (repo, linked):
        (root / adjacent).write_bytes(b"keep visible")
        common = git(root, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
        assert Path(common.decode().strip()).samefile(exclude)

    def state(root):
        return (git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")[:-1],
                git(root, "diff", "--cached", "--binary"), git(root, "diff", "--binary"))

    before, other = state(repo), state(linked)
    assert set(before[0]) == {local.encode(), adjacent.encode()} and all(before[1:])
    assert other[0] == [adjacent.encode()]
    literal = b"/copy\\[1\\].bin"
    exclude.write_bytes(original + literal + b"\n")
    for root in (repo, linked):
        assert b":3:" + literal + b"\t" in git(root, "check-ignore", "-v", "--", local)
        git(root, "check-ignore", "-v", "--", adjacent, code=1)
    assert state(repo) == ([adjacent.encode()], *before[1:])
    assert state(linked) == other
    for script in HOOKS:
        assert not run(script, "Edit", {"file_path": str(exclude)}, cwd=linked)
    assert exclude.read_bytes() == original + literal + b"\n"


class TestBugfixDisciplineGenuineUser(unittest.TestCase):
    def assert_outcome(self, entries: list[dict], should_deny: bool, tool_name: str = "Edit") -> None:
        for script in HOOKS:
            with self.subTest(script=script.parent.parent.name):
                p = run_hook(script, entries, tool_name)
                self.assertEqual(p.returncode, 0, p.stderr)  # hook always exits 0
                self.assertEqual(denies(p), should_deny, f"stdout={p.stdout!r}")

    def test_genuine_bug_report_fires(self) -> None:
        self.assert_outcome([user("the login page is broken, fix it"), assistant("Looking now.")], should_deny=True)

    def test_tool_result_trigger_words_do_not_fire(self) -> None:
        # Genuine user asked for a feature (no trigger); a later tool_result is
        # full of trigger words. Old hook matched the tool_result -> FP.
        self.assert_outcome(
            [user("add a CSV export button"), assistant("ok"),
             tool_result("Error: build failed; fix the broken regression traceback")],
            should_deny=False,
        )

    def test_system_reminder_pollution_does_not_fire(self) -> None:
        # The only trigger words are inside an injected system-reminder span.
        self.assert_outcome(
            [user("add a CSV export button <system-reminder>fix broken Error: traceback не работает regression</system-reminder>")],
            should_deny=False,
        )

    def test_task_notification_pollution_does_not_fire(self) -> None:
        self.assert_outcome(
            [user("rename the column to Total"),
             {"type": "user", "message": {"role": "user", "content": [
                 {"type": "text", "text": "<task-notification>review found a bug; fix broken Error:</task-notification>"}]}}],
            should_deny=False,
        )

    def test_bug_report_behind_many_tool_results_still_fires(self) -> None:
        # False-negative fix: the genuine bug report sits behind tool_results.
        entries = [user("the app crashes on startup, broken — fix it"), assistant("investigating")]
        entries += [tool_result(f"step {i} output, all fine") for i in range(8)]
        self.assert_outcome(entries, should_deny=True)

    def test_file_line_citation_counts_as_discipline_signal(self) -> None:
        # MAJOR regression: the module docstring (step 5) promises "a file:line
        # citation counts as a discipline signal" for the plain-language Bootstrap
        # flow, but BUGFIX_SIGNAL_REGEX had no file:line alternative -- a diligent
        # model naming the exact symptom location was DENIED despite engaging real
        # diagnostic discipline.
        self.assert_outcome(
            [user("the login page is broken, fix it"),
             assistant("Off-by-one at src/auth/login.c:88, fixing.")],
            should_deny=False,
        )

    def test_windows_backslash_file_line_citation_counts(self) -> None:
        self.assert_outcome(
            [user("the parser is broken, fix it"),
             assistant(r"Root cause is in src\parser\lexer.py:245, patching now.")],
            should_deny=False,
        )

    def test_url_host_port_does_not_count_as_file_line(self) -> None:
        # 2nd-round FP regression: a URL host:port has the same dot-then-colon-
        # then-digits shape as a file:line citation but is not one -- must not
        # count as discipline engaged.
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant("The request goes to api.example.com:443 and times out.")],
            should_deny=True,
        )

    def test_bare_host_port_without_subdomain_does_not_count_as_file_line(self) -> None:
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant("Connecting to example.com:8080 fails intermittently.")],
            should_deny=True,
        )

    def test_version_label_does_not_count_as_file_line(self) -> None:
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant("This only reproduces on v1.beta:2 of the client.")],
            should_deny=True,
        )

    def test_bare_numeric_ratio_does_not_count_as_file_line(self) -> None:
        # FP guard on the new file:line alternative: "3.5:1" has the same
        # dot-then-colon-then-digits shape as a file:line citation but is not
        # one -- a bare numeric ratio in prose must not count as discipline
        # engaged, or the guard would be silently weakened for any turn whose
        # assistant reply happens to mention a ratio/score.
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant("The failure ratio is about 3.5:1 across the last few runs.")],
            should_deny=True,
        )

    def test_discipline_engaged_allows(self) -> None:
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant("Capturing diagnostic data and stating my hypothesis before any edit.")],
            should_deny=False,
        )

    def test_assistant_override_marker_does_not_allow(self) -> None:
        self.assert_outcome(
            [user("fix this broken typo in the heading"),
             assistant("[skip-bugfix-discipline] this is a docs edit, not a bug fix.")],
            should_deny=True,
        )

    def test_genuine_user_override_marker_allows(self) -> None:
        self.assert_outcome(
            [user("fix this broken typo [skip-bugfix-discipline]"), assistant("Looking now.")],
            should_deny=False,
        )

    def test_no_genuine_user_message_allows(self) -> None:
        # All role=user entries are tool_results -> nothing genuine -> allow.
        self.assert_outcome([assistant("working"), tool_result("Error: fix broken")], should_deny=False)

    def test_codex_payload_bug_report_fires(self) -> None:
        # Real Codex transcript shape (payload/input_text) must be detected and fire.
        self.assert_outcome([codex_user("the parser is broken, fix it"), assistant("ok")], should_deny=True, tool_name="apply_patch")

    def test_codex_tool_output_is_not_a_user_message(self) -> None:
        # A Codex function_call_output full of trigger words is NOT a user message.
        codex_tool = {"type": "response_item", "payload": {"type": "function_call_output", "output": "Error: build broken; fix the regression"}}
        self.assert_outcome([codex_user("add a CSV export option"), assistant("ok"), codex_tool], should_deny=False, tool_name="apply_patch")

    def test_override_marker_in_tool_result_does_not_allow(self) -> None:
        # The marker echoed in tool output (e.g. a grep of a doc that documents
        # it) must NOT disable the guard — only genuine user text can.
        # 8+ tracked repo files literally contain the marker, so this is reachable.
        self.assert_outcome(
            [user("the service is broken, fix it"), assistant("looking"),
             tool_result("CLAUDE.md line: put `[skip-bugfix-discipline]` in your message acknowledging the override")],
            should_deny=True,
        )

    def test_discipline_signal_in_tool_result_does_not_allow(self) -> None:
        # "hypothesis"/"diagnostic" inside tool output is not the model engaging
        # discipline; the guard must still fire (symmetric to the override hole).
        self.assert_outcome(
            [user("login is broken, fix it"), assistant("checking the file"),
             tool_result("the file contents mention a hypothesis and diagnostic logging plan")],
            should_deny=True,
        )

    def test_top_level_tool_output_override_does_not_allow(self) -> None:
        # The override marker echoed in a top-level (non-user) tool-output entry
        # must NOT disable the guard — Codex found this bypass (the entry is not
        # is_user_message, but extract_text reads its top-level `output`).
        self.assert_outcome(
            [user("the service is broken, fix it"), assistant("looking"),
             top_level_tool_output("grep hit: put `[skip-bugfix-discipline]` in your message")],
            should_deny=True,
        )

    def test_claude_tool_use_input_override_does_not_allow(self) -> None:
        # The marker inside a tool_use input (e.g. editing a doc that documents
        # the marker) must NOT disable the guard — only genuine user text can.
        self.assert_outcome(
            [user("the parser is broken, fix it"),
             assistant_tool_use("Edit", {"file_path": "CLAUDE.md",
                                          "new_string": "put `[skip-bugfix-discipline]` in your message"})],
            should_deny=True,
        )

    def test_codex_function_call_agents_bugfix_allows(self) -> None:
        # A genuine /agents-bugfix invocation via a Codex function_call is the
        # model engaging discipline -> allow (Codex found this was a false-DENY).
        self.assert_outcome(
            [codex_user("the parser is broken, fix it"),
             codex_function_call("shell", '{"command": "cat .codex/skills/agents-bugfix/SKILL.md"}')],
            should_deny=False, tool_name="apply_patch",
        )

    def test_broad_signal_in_tool_input_does_not_allow(self) -> None:
        # A broad signal word ("diagnostic"/"hypothesis") inside a tool-call
        # INPUT (e.g. editing a file that contains it) is NOT the model engaging
        # discipline — only prose or an /agents-bugfix invocation counts. The
        # guard must still fire (Codex round-3 finding).
        self.assert_outcome(
            [user("the build is broken, fix it"),
             assistant_tool_use("Edit", {"file_path": "notes.md",
                                         "new_string": "TODO: add diagnostic logging and a hypothesis section"})],
            should_deny=True,
        )

    def test_broad_signal_in_codex_function_call_args_does_not_allow(self) -> None:
        # Same, Codex shape: "diagnostic" in function_call arguments is not discipline.
        self.assert_outcome(
            [codex_user("the build is broken, fix it"),
             codex_function_call("shell", '{"command": "echo diagnostic hypothesis > notes.md"}')],
            should_deny=True, tool_name="apply_patch",
        )


class TestBugfixExemptPaths(unittest.TestCase):
    """Doc/report/scratch/plan/task-memory Writes are never the CODE fix the
    guard targets, so bug vocabulary in the surrounding prompt must not block
    them. Proven on a real transcript (2026-06-10): the guard fired legitimately
    on a .reports/ memo write under a bug-fix-review prompt with no override
    marker in prose. The fix exempts those path segments; code paths stay guarded."""

    # Bug-triggers present, NO override marker, NO discipline signal -> the guard
    # WOULD deny a code edit here; only the path exemption may allow it.
    BUG_ENTRIES = [
        user("Review this bug-fix plan: fix the regression, it is broken, delete the dead path, STOP-bug."),
        assistant("Reviewing the plan now."),
    ]

    def _deny(self, script: Path, tool_input: dict, tool_name: str) -> bool:
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            for e in self.BUG_ENTRIES:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
            transcript = f.name
        envelope = {"transcript_path": transcript, "tool_name": tool_name, "tool_input": tool_input}
        p = subprocess.run([sys.executable, str(script)], input=json.dumps(envelope, ensure_ascii=False),
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        return denies(p)

    def assert_exempt(self, tool_input: dict, exempt: bool, tool_name: str = "Write") -> None:
        for script in HOOKS:
            with self.subTest(pack=script.parent.parent.name, ti=tool_input):
                self.assertEqual(self._deny(script, tool_input, tool_name), not exempt)

    def test_reports_exempt(self) -> None:
        self.assert_exempt({"file_path": ".reports/2026-06/memo.md", "content": "x"}, exempt=True)

    def test_scratch_exempt(self) -> None:
        self.assert_exempt({"file_path": ".scratch/note.md", "content": "x"}, exempt=True)

    def test_plans_exempt(self) -> None:
        self.assert_exempt({"file_path": ".plans/2026-06/p.md", "content": "x"}, exempt=True)

    def test_work_items_exempt(self) -> None:
        self.assert_exempt({"file_path": "work-items/bugs/x.md", "content": "x"}, exempt=True)

    def test_docs_exempt(self) -> None:
        self.assert_exempt({"file_path": "docs/guide.md", "content": "x"}, exempt=True)

    def test_skill_md_exempt(self) -> None:
        # Authoring a skill DEFINITION (SKILL.md) is prose/instructions, never the code fix this guard targets.
        self.assert_exempt({"file_path": "skills/my-skill/SKILL.md", "content": "x"}, exempt=True)

    def test_skill_md_absolute_skills_root_exempt(self) -> None:
        # The reported false-positive precedent: a new skill authored under the global skills root.
        self.assert_exempt(
            {"file_path": r"C:\Users\<you>\.claude\skills\vak-dissertation-review\SKILL.md", "content": "x"},
            exempt=True,
        )

    def test_skill_script_still_denies_no_hole(self) -> None:
        # A skill's SCRIPT is code and stays guarded -- the SKILL.md basename exemption must not over-reach.
        self.assert_exempt({"file_path": "skills/my-skill/scripts/run.py", "content": "x"}, exempt=False)

    def test_absolute_windows_reports_exempt(self) -> None:
        self.assert_exempt({"file_path": r"Z:\fixtures\demo\.reports\2026-06\m.md", "content": "x"}, exempt=True)

    def test_notebook_path_in_scratch_exempt(self) -> None:
        # NotebookEdit carries notebook_path, not file_path.
        self.assert_exempt({"notebook_path": ".scratch/x.ipynb"}, exempt=True, tool_name="NotebookEdit")

    def test_code_py_write_still_denies_no_hole(self) -> None:
        self.assert_exempt({"file_path": "src.claude/agents/foo.py", "content": "x"}, exempt=False)

    def test_code_ts_edit_still_denies_no_hole(self) -> None:
        self.assert_exempt({"file_path": "src/app.ts", "old_string": "a", "new_string": "b"}, exempt=False, tool_name="Edit")

    def test_mydocs_substring_is_not_exempt(self) -> None:
        # 'mydocs' is NOT the '/docs/' path segment -> the file stays guarded.
        self.assert_exempt({"file_path": "src/mydocs/x.py", "content": "x"}, exempt=False)

    def test_apply_patch_docs_only_is_exempt(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: docs/guide.md\n@@\n-old\n+new\n*** End Patch"},
                           exempt=True, tool_name="apply_patch")

    def test_apply_patch_markdown_report_outside_docs_is_exempt(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: bug-inbox/report.md\n@@\n-old\n+new\n*** End Patch"},
                           exempt=True, tool_name="apply_patch")

    def test_write_markdown_report_outside_docs_is_exempt(self) -> None:
        self.assert_exempt({"file_path": "bug-inbox/report.md", "content": "x"}, exempt=True)

    def test_apply_patch_work_item_only_is_exempt(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Add File: work-items/active/x/status.md\n+Status: active\n*** End Patch"},
                           exempt=True, tool_name="apply_patch")

    def test_apply_patch_patch_field_docs_only_is_exempt(self) -> None:
        self.assert_exempt({"patch": "*** Begin Patch\n*** Delete File: docs/old.md\n*** End Patch"},
                           exempt=True, tool_name="apply_patch")

    def test_apply_patch_mixed_docs_and_code_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: docs/guide.md\n@@\n-old\n+new\n*** Update File: src/app.py\n@@\n-old\n+new\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_mixed_markdown_report_and_code_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: bug-inbox/report.md\n@@\n-old\n+new\n*** Update File: src/app.py\n@@\n-old\n+new\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_declared_paths_share_write_edit_exemption(self) -> None:
        cases = (
            ("scratch JSON add", "*** Add File: .scratch/reviews/result.json\n+{}"),
            ("report update", "*** Update File: .reports/2026-06/result.csv\n@@\n-old\n+new"),
            ("plan delete", "*** Delete File: .plans/2026-06/state.yaml"),
            ("task-to-doc move", "*** Update File: work-items/active/x/tool.py\n*** Move to: docs/tool.py\n@@\n-old\n+new"),
            ("docs text add", "*** Add File: docs/data.txt\n+artifact"),
        )
        for label, body in cases:
            with self.subTest(case=label):
                self.assert_exempt({"patch": f"*** Begin Patch\n{body}\n*** End Patch"},
                                   exempt=True, tool_name="apply_patch")

    def test_write_code_under_docs_retains_existing_exemption(self) -> None:
        self.assert_exempt({"file_path": "docs/tool.py", "content": "x"}, exempt=True)

    def test_apply_patch_move_from_code_to_docs_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: src/app.py\n*** Move to: docs/app.md\n@@\n-old\n+new\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_move_from_docs_to_code_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: docs/guide.md\n*** Move to: src/app.py\n@@\n-old\n+new\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_traversal_out_of_docs_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: docs/../src/app.py\n@@\n-old\n+new\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_unframed_docs_header_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Update File: docs/guide.md\n@@\n-old\n+new"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_malformed_docs_body_still_denies(self) -> None:
        self.assert_exempt({"command": "*** Begin Patch\n*** Update File: docs/guide.md\nnot a patch hunk\n*** End Patch"},
                           exempt=False, tool_name="apply_patch")

    def test_apply_patch_ambiguous_carrier_still_denies(self) -> None:
        patch = "*** Begin Patch\n*** Delete File: docs/old.md\n*** End Patch"
        self.assert_exempt({"command": patch, "patch": patch}, exempt=False, tool_name="apply_patch")

    def test_write_traversal_out_of_docs_still_denies(self) -> None:
        self.assert_exempt({"file_path": "docs/../src/app.py", "content": "x"}, exempt=False)


if __name__ == "__main__":
    unittest.main()

class TestCompactSummaryIsNotAUserBugReport(unittest.TestCase):
    """The post-compaction continuation prompt drove `permissionDecision: deny` on
    unrelated edits (reproduced 2026-07-17 on a live session whose transcript carried
    21 such entries).

    It is the worst possible input to a trigger-phrase matcher, and the failure is
    self-amplifying: the harness quotes the prior session back -- file paths, error
    output, and an "Errors and fixes" section naming every defect touched -- so the
    MORE bug-fixing a session did, the more certainly the guard misfires afterwards.
    It also fires at the worst moment: right after compaction, on every edit, until
    the next human message.

    The fix must not swing the other way. Discarding the summary makes the detector
    walk back to the human's real pre-compaction message -- which IS still their last
    genuine request -- so a real bug report behind a summary must still fire. A guard
    that stops guarding is worse than one that occasionally over-fires."""

    SUMMARY = (
        "This session is being continued from a previous conversation that ran out of "
        "context. The summary below covers the earlier portion.\n"
        "Summary:\n4. Errors and fixes:\n - the assertion broke; Error: mismatch\n"
        "If you need details (like exact error messages), read the full transcript."
    )

    def assert_outcome(self, entries: list[dict], should_deny: bool) -> None:
        for script in HOOKS:
            with self.subTest(script=script.name):
                self.assertEqual(denies(run_hook(script, entries)), should_deny)

    def test_compact_summary_alone_does_not_fire(self) -> None:
        # THE reproduced false positive: the only trigger words are the harness's.
        self.assert_outcome(
            [compact_summary(self.SUMMARY), assistant("Resuming the batch.")],
            should_deny=False,
        )

    def test_real_bug_report_behind_a_compact_summary_still_fires(self) -> None:
        # The falsifier that keeps the fix honest: skipping the summary must reach the
        # human's real request, not disarm the guard.
        self.assert_outcome(
            [user("the auth timeout is broken, fix it"), assistant("ok"),
             compact_summary(self.SUMMARY), assistant("Resuming.")],
            should_deny=True,
        )

    def test_benign_request_behind_a_bug_laden_summary_does_not_fire(self) -> None:
        self.assert_outcome(
            [user("add a docstring to the parser"), assistant("ok"),
             compact_summary(self.SUMMARY), assistant("Resuming.")],
            should_deny=False,
        )

    def test_is_meta_entries_are_not_user_reports_either(self) -> None:
        # Same class, sibling flag: harness-authored user-role entries.
        entry = user("Error: broken traceback не работает")
        entry["isMeta"] = True
        self.assert_outcome([entry, assistant("Resuming.")], should_deny=False)
