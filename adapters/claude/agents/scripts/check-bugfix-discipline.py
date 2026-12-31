#!/usr/bin/env python3
"""Bugfix-discipline guard for the PreToolUse hook.

Catches the case where the model is about to make a code-mutating tool call
(Edit/Write/NotebookEdit on Claude, apply_patch on Codex) in response to a
bug report, but did NOT first invoke /agents-bugfix (or its underlying
diagnostic-first discipline). The intent: the bugfix skill already encodes
"capture diagnostic data → form hypothesis → verify → then edit"; this hook
is the safety net for sessions where the model skipped that skill and went
straight to editing.

Decision algorithm (fail-open everywhere on internal error):

  1. Read PreToolUse JSON envelope from stdin. Extract transcript_path.
  2. If no transcript_path or file missing → exit 0 (cannot determine, allow).
  3. Parse the recent transcript JSONL. Find the last GENUINE user-typed
     message — skipping tool_result entries and harness injections
     (system-reminder / task-notification), which are recorded under role=user
     in Claude Code — and treat everything after it as the "current turn".
     Handles both Claude (`message.content`) and Codex (`payload`/`input_text`)
     transcript shapes.
  4. Examine the genuine user message plus the assistant's PROSE this turn:
      - If the override marker appears in the genuine user message
        → exit 0 (allow). Assistant prose, tool output and tool-call input cannot grant it,
       because file content the model edits/reads can contain the literal
       marker (it is present in several tracked repo files).
     - If the user message contains no bug-trigger phrase → exit 0 (allow).
  5. Bug-trigger present. The turn counts as engaging discipline iff either:
     - a broad discipline signal (a stated "hypothesis", "diagnostic",
       "VERIFIED:", "reproducing", a file:line citation, ...) appears in the
       assistant's PROSE; or
     - an /agents-bugfix invocation appears in the model's tool CALLS (Claude
       tool_use / Codex function_call name+arguments), matched narrowly.
     Tool OUTPUT and broad words inside arbitrary tool-call INPUT never count
     (they are file content / command output, not the model engaging).
  6. If discipline engaged → exit 0 (allow).
  7. Otherwise → emit a structured deny payload telling the model exactly what
     to do (invoke /agents-bugfix, capture diagnostics and state the hypothesis
      in the conversation; only the genuine user can supply the optional opt-out).

The hook is bypassable in principle — the model can fake any signal — but
it catches the common omission of "saw bug report, went straight to Edit"
which is the failure mode this exists to prevent.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from hook_common import (
    acquire_tool_input,
    CURRENT_TURN_BYTE_CAP,
    STATUS_FOUND,
    extract_assistant_prose,
    extract_model_tool_calls,
    extract_user_typed_text,
    parse_envelope,
    read_stdin_utf8,
    scan_current_turn_boundary,
)

# Bug-trigger and change-request phrases — English + Russian + universal markers.
#
# Design choice (user explicit, 2026-05-17): trigger BROADLY. The common harm
# case is "user says исправь/пофикси/поменяй, model jumps to first hypothesis
# and edits without diagnostics". Catching that requires the trigger list to
# include routine change-request verbs, not only obvious bug-indicators. The
# cost is false positives on legitimate non-bug change requests ("fix typo",
# "change wording") — those are handled by the [skip-bugfix-discipline]
# override marker described in the deny message. Friction is by design.
#
# Two tiers organized in the regex below:
#   Tier 1 (strong) — almost always a bug-report: broken, не работает,
#     regression, traceback, error:, hook (failed), падает, вешает, etc.
#   Tier 2 (weak)   — change-request verbs that often signal "fix the
#     behavior" but sometimes are routine: fix, change, repair, исправь,
#     пофикси, поменяй, почини, edit.
# Both tiers trigger the guard equally; the override marker is the escape.
BUG_TRIGGER_REGEX = re.compile(
    r"(?ix)"  # case-insensitive, verbose
    r"\b("
    # Tier 1 — strong (bug-indicating) signals
    r"broken|"
    r"doesn['’]?t\s+work|not\s+working|stopped\s+working|"
    r"regression|"
    r"traceback|"
    r"exit\s+code\s+[1-9]|"
    r"hook\s+\(failed\)|"
    r"crash(?:ed|es|ing)?|"
    r"не\s+работает|"
    r"сломан|сломалось|сломалась|"
    r"падает|падают|вешает|глючит|"
    r"бажит|багует|"
    r"крашится|крашит|"
    # Tier 2 — weak (change-request) signals
    r"fix|change|repair|edit|"
    r"исправь|исправить|"
    r"пофикси|пофиксить|пофиксь|"
    r"поменяй|поменять|"
    r"почини|починить|"
    r"переделай|переделать|"
    r"подправь|подправить"
    r")\b"
    r"|"
    r"(?:^|\W)Error\s*:|"  # 'Error:' pattern
    r"(?:^|\W)PreToolUse\s+hook"  # exact symptom format from prior session
)

# Override marker — explicit way to say "this is not a bug-fix; skip the check".
# Use bracketed token unlikely to appear by accident.
OVERRIDE_MARKER_REGEX = re.compile(
    r"\[skip-bugfix-discipline\]|\[not-a-bugfix\]",
    re.IGNORECASE,
)

# Credible source/doc/config file extensions for a BARE (no path separator)
# file:line citation -- see BUGFIX_SIGNAL_REGEX below. Kept narrow and
# alphabetic-only so an arbitrary alphabetic token (a URL's host label, a
# "vX.Y"-style version tag) cannot masquerade as a real extension.
_SRC_FILE_EXT = (
    r"py|pyi|js|mjs|cjs|jsx|ts|tsx|go|rs|c|h|cc|cxx|cpp|hpp|hh|java|kt|kts|"
    r"rb|php|cs|swift|sh|bash|ps1|psm1|sql|md|rst|txt|json|ya?ml|toml|ini|"
    r"cfg|xml|html?|css|scss|less|vue|svelte|lua|pl|pm|scala|clj|cljs|ex|"
    r"exs|erl|hs|dart|proto"
)

# Bugfix-discipline signals in the current turn — any of these present means
# the model engaged with the diagnostic flow. Includes a file:line citation
# (e.g. "foo.c:88", "src/auth/login.py:123") because the plain-language Bootstrap
# flow explicitly counts "a file:line citation" as a discipline signal (see the
# module docstring, step 5) -- a diligent model that names the exact symptom
# location without invoking /agents-bugfix or using the other keyword vocabulary
# was previously DENIED despite having engaged real diagnostic discipline.
BUGFIX_SIGNAL_PATTERN = (
    r"(?ix)"
    r"agents-bugfix|"
    r"/agents-bugfix\b|"
    r"diagnostic|"
    r"hypothesis|"
    r"reproducing|"
    r"\brepro\b|"
    r"VERIFIED\s*:|"
    r"ASSUMPTION\s*\(UNVERIFIED\)|"
    r"Pre-fix\s+diagnostic\s+gate|"
    r"Bootstrap|"
    # file:line citation. Two shapes, both required to reject a URL host:port
    # or a "vX.Y:Z"-style label while still catching a real source-file
    # citation (review-found FP: a looser single-shape pattern also matched
    # "api.example.com:443" and "v1.beta:2" as if they were file:line citations):
    #   (a) PATH-QUALIFIED: a '/' or '\' path separator appears before the
    #       extension -- any letter-led extension counts, because a real path
    #       separator is strong evidence of a file reference (a bare
    #       domain:port never has a separator before its colon).
    r"[\w.\\/-]*[\\/][\w.\\/-]*\.[A-Za-z]\w{0,15}:\d+|"
    #   (b) BARE basename: no path separator at all -- the extension must be
    #       one of the credible extensions above, not an arbitrary alphabetic
    #       token.
    r"\b[\w-]+\.(?:" + _SRC_FILE_EXT + r")\b:\d+"
)
BUGFIX_SIGNAL_REGEX = re.compile(BUGFIX_SIGNAL_PATTERN)

# Narrow: an actual /agents-bugfix INVOCATION counts as discipline even with no
# prose. Kept separate from BUGFIX_SIGNAL_REGEX and matched ONLY against the
# model's tool calls, so the broad prose words above (diagnostic/hypothesis/...)
# cannot be satisfied merely by appearing inside arbitrary tool-call input
# (e.g. a file the model is editing that happens to contain them).
BUGFIX_INVOCATION_REGEX = re.compile(r"agents-bugfix", re.IGNORECASE)

# Path SEGMENTS whose Writes/Edits are never the CODE fix this guard targets:
# report logs, scratch, plan snapshots, task memory, and docs. A Write to one of
# these under a bug-vocabulary prompt (reviewing a bug-fix plan, or a headless
# run logging a report without emitting the prose override marker) is a false
# positive. Matched as a path SEGMENT (bounded by '/') so a code file merely
# named like "...docs" does not slip through. Proven on a real transcript: the
# guard fired legitimately on a .reports/ memo write under a bug-vocab review
# prompt with no marker in prose -- a real FP, not a self-trigger loop.
EXEMPT_PATH_SEGMENTS = ("/.reports/", "/.scratch/", "/.plans/", "/work-items/", "/docs/")


def _exempt_path(raw: str) -> bool:
    norm = "/" + raw.replace("\\", "/").strip("/")
    if any(part in (".", "..") for part in norm.split("/")):
        return False
    if norm.rsplit("/", 1)[-1].lower().endswith(".md"):
        return True
    return any(seg in norm for seg in EXEMPT_PATH_SEGMENTS)


def _is_repository_exclusion(raw_cwd: object, targets: tuple[str, ...]) -> bool:
    """Recognize only the repository's own local ignore file, not Git metadata generally."""
    if not isinstance(raw_cwd, str) or not targets:
        return False
    base = Path(raw_cwd)
    paths = tuple(Path(raw) for raw in targets)
    if not base.is_absolute() or any(
        path.parts[-2:] != ("info", "exclude") or ".." in path.parts
        or (path.drive and not path.is_absolute())
        for path in paths
    ):
        return False
    try:
        # Use only absolute entries in the hook's configured executable path,
        # not implicit search in the project or Python's current directory.
        git_name = "git.exe" if os.name == "nt" else "git"
        executable = next(
            (found for entry in os.get_exec_path() if Path(entry).is_absolute()
             if (found := shutil.which(str(Path(entry) / git_name)))),
            None,
        )
        if executable is None:
            return False
        # Discover execution-local metadata; repository-routing variables do not
        # establish where the edit tool will resolve its path.
        git = subprocess.run(
            [executable, "rev-parse", "--is-inside-work-tree", "--path-format=absolute",
             "--git-path", "info/exclude"], cwd=base,
            env={key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            timeout=2, check=False, encoding="utf-8",
        )
        lines = git.stdout.splitlines()
        if git.returncode or len(lines) != 2 or lines[0] != "true":
            return False
        local = Path(lines[1])
        if not local.is_absolute() or local.is_symlink() or not local.is_file():
            return False
        local_path = local.resolve(strict=True)
        return all(
            not (target := base / path).is_symlink()
            and target.resolve(strict=True) == local_path and target.samefile(local)
            for path in paths
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return False


def _exempt_write_target(envelope: dict) -> bool:
    """Exempt only known non-code targets, including every target in a patch."""
    tool_input = envelope.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    acquired = acquire_tool_input(envelope.get("tool_name"), tool_input)
    if acquired.operation == "apply_patch":
        if not acquired.resolved:
            return False
        remaining = tuple(target for target in acquired.targets if not _exempt_path(target))
        return not remaining or _is_repository_exclusion(envelope.get("cwd"), remaining)
    if acquired.operation not in {"edit", "write", "notebookedit"}:
        return False
    raw = tool_input.get("file_path") or tool_input.get("notebook_path") or tool_input.get("path") or ""
    if not isinstance(raw, str) or not raw:
        return False
    if _exempt_path(raw):
        return True
    fields = [key for key in ("file_path", "notebook_path", "path") if key in tool_input]
    return (
        len(fields) == len(acquired.targets) == 1
        and tool_input[fields[0]] == acquired.targets[0]
        and _is_repository_exclusion(envelope.get("cwd"), acquired.targets)
    )


def main() -> int:
    try:
        envelope = parse_envelope(read_stdin_utf8())
    except Exception:
        return 0  # malformed envelope -> fail open

    # Subagent tool calls carry `agent_id` in the envelope and run with
    # `transcript_path` pointing at the MAIN session transcript (confirmed by
    # captured envelopes). This guard would then key on the MAIN conversation's
    # last genuine user message — a possibly stale or unrelated trigger, not the
    # subagent's scoped task — and the subagent cannot inject the
    # [skip-bugfix-discipline] override into that main transcript (it writes to
    # its own isolated context). The dispatching main conversation owns the
    # diagnostic discipline at the dispatch decision; re-gating the subagent here
    # is an un-overridable false positive that blocks every subagent edit. Skip.
    if envelope.get("agent_id"):
        return 0

    # Doc/report/scratch/plan/task-memory writes are never the CODE fix this
    # guard exists to catch. A Write/Edit to .reports/ .scratch/ .plans/
    # work-items/ docs/ must not be blocked just because the surrounding prompt
    # carries bug vocabulary (reviewing a bug-fix plan; a headless run logging a
    # report without the prose marker). Proven on a real transcript as the actual
    # false-positive cause -- a legitimate-by-design fire, not a self-trigger loop.
    if _exempt_write_target(envelope):
        return 0

    transcript_path = envelope.get("transcript_path") or ""
    if not transcript_path:
        return 0

    last_user_entry, after_user_entries, current_turn_status = scan_current_turn_boundary(
        transcript_path, byte_cap=CURRENT_TURN_BYTE_CAP
    )
    if current_turn_status != STATUS_FOUND or last_user_entry is None:
        return 0
    user_text = extract_user_typed_text(last_user_entry)

    # Only acquired genuine user text can grant the override. Assistant prose
    # supplies diagnostic signals, never user authority; tool input/output and
    # file content supply neither. extract_assistant_prose returns text blocks only.
    prose_haystack = "\n".join(
        t for t in (extract_assistant_prose(e) for e in after_user_entries) if t
    )
    if OVERRIDE_MARKER_REGEX.search(user_text):
        return 0  # explicit override; allow

    if not BUG_TRIGGER_REGEX.search(user_text):
        return 0  # not bug context; allow

    if BUGFIX_SIGNAL_REGEX.search(prose_haystack):
        return 0  # discipline stated in the model's prose; allow

    # An actual /agents-bugfix INVOCATION also counts as discipline — matched by
    # the narrow BUGFIX_INVOCATION_REGEX against the model's tool CALLS only
    # (Claude tool_use name/input, Codex function_call name/arguments), so a
    # broad word inside arbitrary tool-call input does not satisfy this gate.
    tool_call_haystack = "\n".join(
        t for t in (extract_model_tool_calls(e) for e in after_user_entries) if t
    )
    if BUGFIX_INVOCATION_REGEX.search(tool_call_haystack):
        return 0  # discipline engaged via an /agents-bugfix invocation; allow

    # Deny.
    tool_name = envelope.get("tool_name", "<unknown>")
    reason = (
        f"Bugfix-discipline guard: about to invoke `{tool_name}` in a session "
        f"where the most recent user message contains a bug-report signal "
        f"(e.g. 'broken', 'не работает', 'error:', 'fix this', traceback, "
        f"or similar), but this hook did not observe a supported diagnostic "
        f"report or diagnostic skill invocation in the selected transcript "
        f"turn. This does not mean that no probe has run.\n\n"
        f"Pick one before retrying:\n\n"
        f"  (a) Invoke /agents-bugfix to apply the diagnostic-first flow. "
        f"This is the canonical path.\n\n"
        f"  (b) Complete the real diagnosis: inspect the relevant input, run "
        f"a discriminating check, and state its observed result and tested "
        f"explanation in an ordinary assistant message within the current "
        f"turn before retrying the same edit. Cite the actual repository-relative "
        f"path and line of the evidence in path:line form, in any language. "
        f"A tool result or a report file is not that assistant message. For an "
        f"automatic continuation, ensure the diagnostic report is visible in "
        f"the turn receiving the edit; if it is not, diagnose the reporting "
        f"boundary rather than changing the operation or retrying blindly.\n\n"
        f"  (c) Only a genuine user message containing `[skip-bugfix-discipline]` "
        f"can opt out for that turn; assistant text cannot grant it on the user's "
        f"behalf. Otherwise complete (a) or (b), then retry without an extra "
        f"permission question."
    )

    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    print(json.dumps(payload))
    return 0

if __name__ == "__main__":
    sys.exit(main())
