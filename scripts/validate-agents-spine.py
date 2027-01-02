#!/usr/bin/env python3
"""Validate spine integrity and report size, with an optional local budget.

Size is informational unless a selected local budget is supplied through
--size-cap or validate(size_cap). That budget compares the larger of decoded
code points and re-encoded UTF-8 bytes; it is not a loader or model-quality
limit. Required protections remain in the canonical shared governance spine.

--rendered measures clean project documents from the selected source tree.
--codex-budget and --claude-budget each enable a check for that client alone.
--project DIR includes retained project rules in the proposed UTF-8 byte
counts without writing. It reports both clients unless a budget selects one.
With --native-projection and --project the Codex check also observes the
project override and any explicitly selected home and descendant layers.
It does not establish what a running client loaded.

This validator fails closed if:
  (a) a requested render fails or an explicitly selected budget is exceeded, OR
  (b) any required protection token is missing from the spine -- i.e. a cut
      silently dropped a rule's operational teeth (banned-phrase list, trigger,
      gate name, required probe, safety clause, status label), OR
  (c) a named reference pointer is dead or a present extract card is orphaned.
Missing files and read/decode failures retain their failed/nonzero outcomes.

"A reference link is not enforcement" (Codex design pass): the manifest pins the
TEACHABLE TEETH that must remain in the always-loaded spine, not merely exist in
some reference. Run before AND after every cut; build the baseline from the
uncut file so the manifest is captured while everything is still present.

The manifest is intentionally conservative: it pins exact substrings that the
governance file currently contains. If a future edit legitimately rewords a
pinned phrase, update the manifest in the SAME change and say why -- the failure
is the signal that an enforceable rule's wording moved.

Exit 0 = PASS, 1 = FAIL. A blocked client hook returns 2. An admitted
--launch-action preserves the managed wrapper's exit status.
"""

from __future__ import annotations

import argparse
from typing import TYPE_CHECKING
import hashlib
import json
import os
import subprocess
import re
import secrets
import stat
import sys
import tomllib
from collections import defaultdict
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

# The extract lists only current spine cards, so parity needs no compatibility
# exception for retired or folded names.
MERGED_INTO_SPINE: frozenset[str] = frozenset()

# --- lose-nothing manifest -------------------------------------------------
# Each entry is an exact substring that MUST remain in the spine. Grouped by
# protection class for diagnosis. Keep groups in sync with the disciplines whose
# "prose is the teeth" (Codex design pass SPLIT_LINE table).

BANNED_REASONING_PHRASES = [
    "most likely means",
    "presumably",
    "I believe it refers to",
    "this should map to",
    "based on training data",
    "extrapolating from",
    "in general X means Y",
    "while I'm here let me also",
    "since we're touching this anyway",
]

BANNED_CORRECTNESS_DRIVERS = [
    "should be fine",
    "I think",
    "this pattern usually works",
    # Backtick-delimited on purpose: the bare forms "likely", "in general",
    # "probably", and "should work" also occur in OTHER spine cards ("most
    # likely means" / "in general X means Y" in the banned-reasoning list;
    # "other modes probably do not hit it" in the General-case card;
    # '"should work" and stale results' in Evidence-based completion), so a
    # bare-token pin is satisfied by those and does NOT protect the standalone
    # correctness-driver occurrence in the Evidence-citation card. The
    # backtick form is unique to that card.
    "`likely`",
    "`in general`",
    "`probably`",
    "`should work`",
]

BUG_TRIGGER_SIGNALS = [
    "does not work",
    "не работает",
    # Anchored on the Pre-fix diagnostic gate's own trigger enumeration: bare
    # "regression" occurs in 4 other spine lines (Regression hygiene,
    # Indirect-regression discipline, Guard precondition discipline,
    # Race-window assertion discipline), so a bare pin cannot protect the
    # gate's trigger list. This exact phrase is unique to the Pre-fix card.
    'error, regression, "does not work"',
    "runtime failure",
]

REQUIRED_STATUS_LABELS = [
    "ASSUMPTION (UNVERIFIED)",
    "WORKAROUND",
    "PASS",
    "REVISE",
    "BLOCKED",
]

GATE_AND_DISCIPLINE_NAMES = [
    "Pre-fix diagnostic gate",
    "Hypothesis disclosure discipline",
    "Evidence-citation discipline",
    "Active-availability probe discipline",
    "Ambiguity resolution discipline",
    "Visual artifact verification discipline",
    "Completion reconciliation discipline",
    "Wire-shape verification",
    "State-synchronization ownership",
    "Mechanism inventory before new paths",
    "General-case over local symptoms",
    "Reuse before hand-rolling",
    "All-return-paths discipline",
    "Guard precondition discipline",
    "End-to-end channel verification",
    "Polling anchor discipline",
    "Race-window assertion discipline",
    "Destructive-default polarity discipline",
    "Directory-level entity separation",
]

NO_KOSTYL_TEETH = [
    "kostyl",
    "root-cause naming",
    "symptom-only suppression",
    "Fix means correct logic",
]

REQUIRED_PROBES = [
    "command -v",
    "Get-Command",
    "Test-Path",
    "curl -I",
    "netstat",
    "Test-NetConnection",
]

SAFETY_CLAUSES = [
    "human review before",          # ... git push / release / publication
    "security-reviewer",            # publication-safety exception owner
    "internal relay",               # external provider must launch directly, not via internal relay
    "file-based prompt",            # external dispatch prompt delivery
    "smallest safe reversible",     # engineering-hygiene ordering
]

# Fine-grained enforceable specifics that the review loop (2026-05-29) caught
# missing from the spine after the first cut — pinned so the same teeth can
# never silently leave the spine into an on-demand extract again.
REVIEW_RESTORED_TEETH = [
    "external-brigade",                                               # bounded parallel helper fan-out permission
    "AskUserQuestion",                                               # pre-fix gate verification mechanism
    "no other work depends on them",                                 # git reset --hard recovery guard (destructive)
    "do not let UI animation or reconciliation depend on mutations", # state-sync observability teeth
    "they are not roles and do not own delivery",                    # common-skills scope clause
    "any role or the main conversation",                             # common-skills caller scope
    "also invocable inline",                                         # delegate-style common-skill fallback
]

RESPONSIBILITY_DRIVEN_ENGINEERING_TEETH = [
    "Before selecting or changing a mechanism for material behavior, state the verifiable invariant",
    "which owner enforces it, which consumers rely on it, when it applies and what observation would falsify it",
    "ordinary operation, refusal, failure, interruption and replacement, including permitted intermediate states",
    "the original case, affected adjacent paths and negative cases",
    "For a guarantee that must hold during failure, observe its effects during failure",
    "Later recovery verifies only the recovery postcondition",
]

GENERAL_CASE_TEETH = [
    "General-case over local symptoms",
    "correct concept/abstraction level",
    "owner-level general case",
    "explicit user-approved boundary",
    "broader cases left untouched",
    "preserved/generalized invariant",
    "correctness over development speed",
    "other modes probably do not hit it",
    "generalize later",
    "affected consumer boundary",
    "refusal, failure, interruption and mechanism replacement",
    "successful recovery does not establish that the guarantee held during failure",
]

TEXTUAL_REVISION_TEETH = [
    "one coherent current truth",
    "clarification that changes a live textual artifact's meaning supersedes its prior wording",
    "genuinely cumulative and non-conflicting",
]

REUSE_BEFORE_HAND_ROLLING_TEETH = [
    "Proactively discover applicable ready-made solutions",
    "Discovery grants no installation, paid-execution or model-quota authority",
    "Reuse before hand-rolling",
    "from scratch",
    "repo-standard mechanism",
    "mature optimized library/tool",
    "current viable packages",
    "stack choice",
    "development speed/convenience",
    "runtime speed",
    "user explicitly asks",
    "record rejected options",
]

# Per-card teeth for high-value disciplines whose only manifest pin was the
# bold card NAME (the discipline-parity check requires just "**{name}"), so a
# card could be reduced to its name plus one vague sentence with all checks
# green. Same pattern as GENERAL_CASE_TEETH: exact substrings of the card body.
WIRE_SHAPE_TEETH = [
    "read the producer's actual serialization rules",
    "inspect one real sample",
    "Go structs without tags serialize PascalCase",
    "Read the producer once, then write the consumer",
]

DESTRUCTIVE_POLARITY_TEETH = [
    "encode destructive intent as the positive case",
    "zero/absent value is the safe path",
    "Inverted-polarity names",
]

GUARD_PRECONDITION_TEETH = [
    "check input assumptions",
    "missing, zero, empty, parse-fallback and both-sides-equal-by-default inputs",
    "Accept observed contract-valid input",
    "otherwise fail closed",
    "synthetically-degraded inputs",
    "never silently weaken the invariant",
]

EVIDENCE_COMPLETION_TEETH = [
    "no done-claim without fresh execution evidence",
    "implemented, not yet verified",
    "exit-code-zero from async work is not success evidence",
    "weaker-than-requested verification is a defect",
    "NOT-clean (fail-closed)",
]

REPOSITORY_ORIENTATION_TEETH = [
    "Repository orientation",
    "Names, counts, recency, and layout are not liveness evidence",
    "missing/conflicting status blocks side effects",
]

PERFORMANCE_PROFILE_TEETH = [
    "For a reported runtime-performance symptom, the FIRST mandatory action is to live-profile its reported scenario (not a proxy)",
    "Unprofiled code/stale-report findings, even hedged, are advisory hypotheses",
    "Usage redesign needs that profile plus domain/usage evidence code alone lacks",
]

MANIFEST: dict[str, list[str]] = {
    "banned reasoning phrases": BANNED_REASONING_PHRASES,
    "banned correctness drivers": BANNED_CORRECTNESS_DRIVERS,
    "bug-trigger signals": BUG_TRIGGER_SIGNALS,
    "required status labels": REQUIRED_STATUS_LABELS,
    "gate / discipline names": GATE_AND_DISCIPLINE_NAMES,
    "no-kostyl teeth": NO_KOSTYL_TEETH,
    "required availability probes": REQUIRED_PROBES,
    "safety clauses": SAFETY_CLAUSES,
    "review-restored teeth": REVIEW_RESTORED_TEETH,
    "responsibility-driven engineering teeth": RESPONSIBILITY_DRIVEN_ENGINEERING_TEETH,
    "general-case teeth": GENERAL_CASE_TEETH,
    "textual-revision teeth": TEXTUAL_REVISION_TEETH,
    "reuse-before-hand-rolling teeth": REUSE_BEFORE_HAND_ROLLING_TEETH,
    "wire-shape teeth": WIRE_SHAPE_TEETH,
    "destructive-polarity teeth": DESTRUCTIVE_POLARITY_TEETH,
    "guard-precondition teeth": GUARD_PRECONDITION_TEETH,
    "evidence-completion teeth": EVIDENCE_COMPLETION_TEETH,
    "repository-orientation teeth": REPOSITORY_ORIENTATION_TEETH,
    "performance-profile teeth": PERFORMANCE_PROFILE_TEETH,
}


def validate(spine_path: Path, size_cap: int | None = None) -> tuple[bool, list[str]]:
    """Return integrity verdict/messages, also enforcing any selected budget."""
    messages: list[str] = []
    ok = True

    if not spine_path.is_file():
        return False, [f"FAIL: spine file not found: {spine_path}"]

    text = spine_path.read_text(encoding="utf-8")
    chars = len(text)
    utf8_bytes = len(text.encode("utf-8"))
    # Retain the existing explicit-budget metric; this is not loader raw bytes.
    size = max(chars, utf8_bytes)

    if size_cap is None:
        messages.append(
            f"INFO: spine size {size} (code points {chars}, UTF-8 bytes {utf8_bytes}; no local size budget selected)"
        )
    elif size <= size_cap:
        messages.append(
            f"PASS: spine size {size} <= {size_cap} (code points {chars}, UTF-8 bytes {utf8_bytes})"
        )
    else:
        ok = False
        messages.append(
            f"FAIL: spine size {size} > {size_cap} (code points {chars}, UTF-8 bytes {utf8_bytes}; shed {size - size_cap} more)"
        )

    total_missing = 0
    for group, tokens in MANIFEST.items():
        missing = [t for t in tokens if t not in text]
        if missing:
            ok = False
            total_missing += len(missing)
            messages.append(f"FAIL: missing {len(missing)}/{len(tokens)} [{group}]:")
            for t in missing:
                messages.append(f"         - {t!r}")
        else:
            messages.append(f"PASS: all {len(tokens)} present [{group}]")

    # Pointer-resolution check: every shared/references/...md path named in the
    # spine must exist on disk (catches a moved/renamed extract leaving a dead
    # pointer). repo_root is the directory that contains shared/. NOTE: this
    # resolves against the SOURCE repo only — installed targets ship no
    # shared/references/, which is why the spine's line-4 disclaimer must
    # honestly cover every such pointer as maintainer-reference-only.
    repo_root = spine_path.resolve().parent.parent
    pointers = sorted(set(re.findall(r"shared/references/[A-Za-z0-9_./-]+\.md", text)))
    dead = [p for p in pointers if not (repo_root / p).is_file()]
    if dead:
        ok = False
        messages.append(f"FAIL: {len(dead)}/{len(pointers)} spine reference pointer(s) resolve to no file:")
        for p in dead:
            messages.append(f"         - {p}")
    elif pointers:
        messages.append(f"PASS: all {len(pointers)} spine reference pointers resolve")

    # Discipline-parity check: every bold rule-lead in the verification extract
    # must still have a card (its bold name) in the spine, so an edit cannot drop
    # a rule from the always-loaded spine while leaving it in the on-demand
    # extract. Deliberate merges are listed in MERGED_INTO_SPINE.
    extract = spine_path.parent / "references" / "spine" / "verification-and-decision-discipline.md"
    if extract.is_file():
        ext_text = extract.read_text(encoding="utf-8")
        names = re.findall(r"(?m)^- \*\*([^*]+?):\*\*", ext_text)
        orphaned = [n for n in names if n not in MERGED_INTO_SPINE and f"**{n}" not in text]
        if orphaned:
            ok = False
            messages.append(f"FAIL: {len(orphaned)} extract discipline(s) have no spine card:")
            for n in orphaned:
                messages.append(f"         - {n}")
        elif names:
            messages.append(
                f"PASS: all {len(names)} verification disciplines have a spine card"
                f" ({len(MERGED_INTO_SPINE)} folded)"
            )

    pinned = sum(len(v) for v in MANIFEST.values())
    messages.append(
        f"\nManifest: {pinned - total_missing}/{pinned} protection tokens present in spine."
    )
    return ok, messages


def _project_preimages(project: Path, documents: dict[str, str]) -> dict[Path, str | None]:
    """Observe only ordinary files at the client's project document paths."""
    from production_installer import _is_reparse_metadata, _preflight_native_regular_file

    folders = {(project / path).parent for path in documents}
    for folder in (project, *sorted(folders - {project})):
        try:
            info = folder.lstat()
        except FileNotFoundError:
            if folder == project:
                raise ValueError("E_PROJECT_NOT_FOUND") from None
            continue
        if not stat.S_ISDIR(info.st_mode) or _is_reparse_metadata(info):
            raise ValueError("E_PROJECT_DOCUMENT_DIRECTORY")

    inputs = {}
    for path in documents:
        raw = _preflight_native_regular_file(project / path, Path(path))
        inputs[project / path] = None if raw is None else raw.decode("utf-8")
    return inputs


def _project_sizes(spine: Path, client: str, project: Path | None) -> dict[str, int]:
    """Use installer proposals with explicit preimages and no global lookup."""
    from installation.clients import get_client
    from production_installer import _InstallFailure, _prepare_claude_docs, _prepare_codex_agents

    root = spine.parent.parent
    if spine != root / "shared" / "AGENTS.shared.md":
        raise ValueError("rendering requires shared/AGENTS.shared.md in a source tree")
    spec = get_client(client)
    source = root / spec["source_root"]
    paths = spec["documents"]["project"]
    base = root if project is None else project
    preimages = {base / path: None for path in paths} if project is None else _project_preimages(project, paths)
    try:
        if client == "codex":
            documents = (_prepare_codex_agents(
                root, source, base / "AGENTS.md", project_scope=True, prefer_global=False,
                preimages=preimages),)
        elif client == "claude":
            documents = _prepare_claude_docs(
                root, source, base / ".claude/CLAUDE.md", project_scope=True, preimages=preimages)
        else:
            raise ValueError(f"No instruction render for {client}")
    except _InstallFailure as error:
        raise ValueError(error.stable_id) from None
    return {doc.path: len(doc.after) for doc in documents}


def _claude_candidate(inventory: dict, client: str | None = None, shared: str | None = None,
                      *, require_current: bool = False) -> str:
    """Resolve the authored import once, even for sessions below the project root."""
    from production_installer import _claude_document_context, _render_claude_document

    entry = inventory["claude"]["entry"].removeprefix("@AGENTS.md\n")
    document = _render_claude_document(client, entry, claude=True)
    layer = _render_claude_document(shared, inventory["shared"]["entry"], claude=False)

    if require_current and (document != client or layer != shared):
        raise ValueError("missing or changed Claude instructions")

    def imports(text: str) -> list[int]:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        visible, _ = _claude_document_context(normalized)
        return [i for i, line in enumerate(visible.split("\n")) if line == "@AGENTS.md"]

    anchors = imports(document)
    if len(anchors) != 1 or imports(layer):
        raise ValueError("ambiguous Claude import")
    # Use the installer's Markdown view for selection only. Count retained
    # CR, LF and CRLF verbatim, including literal imports in code examples.
    lines = re.split(r"(?<=\n)|(?<=\r)(?!\n)", document)
    lines[anchors[0]] = layer + "\n"
    return "".join(lines)


def _read_control_input(path: Path, limit: int) -> bytes:
    """Only ordinary local inputs can steer instruction projection or delivery."""
    from production_installer import _contains_reparse, _held_local_input

    path = path.absolute()
    if ".." in path.parts or _contains_reparse(path):
        raise ValueError("expected an ordinary local control file")
    with _held_local_input(path, path.lstat(), limit) as (raw, _):
        return raw


def _rule_profile(path: Path | None) -> dict:
    """Read an explicit operator input only. There is no project or home discovery."""
    from sdk_execution.contracts import strict_json

    if path is None:
        return {"version": 1, "rules": []}
    raw = _read_control_input(path, 1_048_576)
    profile = strict_json(raw.decode("utf-8"))
    if not isinstance(profile, dict):
        raise ValueError("expected a rule profile object")
    return profile


def _run_projection(command, data: bytes, guard: Callable[[], None] | None):
    if guard is None:
        return subprocess.run(command, input=data, capture_output=True, timeout=20)

    # On Windows even writing stdin can block. Keep cancellation and the
    # dialogue deadline observable until both the child and its pipes settle.
    import time
    from concurrent.futures import ThreadPoolExecutor, wait

    guard()
    deadline = time.monotonic() + 20
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child, ThreadPoolExecutor(max_workers=1) as worker:
        try:
            transfer = worker.submit(child.communicate, data)
            while not transfer.done():
                guard()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, 20)
                wait([transfer], timeout=min(0.05, remaining))
            out, err = transfer.result()
            guard()
            return subprocess.CompletedProcess(command, child.returncode, out, err)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()


def _project_instructions(root: Path, native: Path, route: list[str] | None = None, *,
                          retrieval_only: bool = False, codex_text: bool = False,
                          profile: dict | None = None, guard: Callable[[], None] | None = None,
                          ) -> tuple[dict, list[str] | None, dict[str, str] | None]:
    """Only send authored policy and explicit rule data, never observed client layers."""
    from production_installer import (
        _codex_instruction_pack, _render_codex_document,
    )

    paths = {"shared": "shared/AGENTS.shared.md", "codex": "src.codex/AGENTS.codex.md",
             "claude": "adapters/claude/CLAUDE.md"}
    sources = {key: (root / name).read_text(encoding="utf-8") for key, name in paths.items()}
    if route and retrieval_only:
        sources["retrieval_only"] = True
    if codex_text:
        sources["codex_text"] = True
    if profile is not None:
        sources["rule_profile"] = profile
    result = _run_projection(
        [str(native.resolve(strict=True)), "project-instructions", *(route or ())],
        json.dumps(sources, ensure_ascii=False).encode(), guard,
    )
    if result.returncode or result.stderr:
        raise ValueError("native instruction projection refused")
    inventory = json.loads(result.stdout)
    routes = inventory.pop("routes")
    restricted = inventory.pop("retrieval_only")
    if route and not retrieval_only and route[1] in restricted:
        raise ValueError("source retrieval only")
    delivery = inventory.pop("delivery") if route else None
    if route and (not isinstance(delivery, list) or not delivery or len(set(delivery)) != len(delivery)):
        raise ValueError("empty instruction delivery")
    if route and delivery != routes[route[0]][route[1]]:
        raise ValueError("incomplete or mismatched instruction delivery")
    rendered = inventory.pop("codex_text") if codex_text else None
    catalog = inventory.pop("rule_catalog") if profile is not None else None
    if profile is not None and (not isinstance(catalog, dict) or catalog["profile"] != profile):
        raise ValueError("unbound rule profile")
    for key, name in paths.items():
        inventory[key]["source"] = name
    shared, codex = inventory["shared"]["entry"], inventory["codex"]["entry"]
    pack, _ = _codex_instruction_pack(root, root / "AGENTS.md", shared, codex, prefer_global=False)
    targets = {
        "AGENTS.md": _render_codex_document(None, pack),
        ".claude/CLAUDE.md": _claude_candidate(inventory),
    }
    bundle = {"version": 4, "routes": routes, "retrieval_only": restricted,
              "inventory": inventory, "documents": targets}
    if catalog is not None:
        bundle.update(version=5, rule_catalog=catalog)
    return bundle, delivery, rendered


def _projection_bytes(bundle: dict) -> bytes:
    return (json.dumps(bundle, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def _staged_codex_pair(bundle: dict) -> tuple[str, str]:
    """One projected entry, with a project binding that cannot stand alone."""
    from production_installer import CODEX_BEGIN, CODEX_END

    entry = bundle["documents"]["AGENTS.md"]
    prefix = CODEX_BEGIN + "\n"
    if bundle["version"] != 4 or not entry.startswith(prefix) or not entry.endswith(CODEX_END + "\n"):
        raise ValueError("expected an unmodified stock projection")
    notice = ("Managed Codex review or resume only. Stop without the matching global and project "
              "instructions, verified staged delivery and all required procedures. No direct use.\n")
    base = prefix + notice + entry[len(prefix):]
    project = (prefix + notice + "Global entry SHA-256: " + hashlib.sha256(base.encode()).hexdigest()
               + "\n" + CODEX_END + "\n")
    if len(base.encode()) + len(project.encode()) > 16 * 1024:
        raise ValueError("managed entries exceed the combined design budget")
    return base, project


def staged_install_documents(root: Path, dispatcher: Path, reference: Path) -> tuple[str, str]:
    """Installer preflight only. Admission and actual chain budgets stay with launch."""
    if not validate(root / "shared/AGENTS.shared.md")[0]:
        raise ValueError("invalid governance spine")
    bundle, _, _ = _project_instructions(root, dispatcher)
    encoded = _projection_bytes(bundle)
    if _read_control_input(reference, len(encoded) + 1) != encoded:
        raise ValueError("stale staged instruction reference")
    return _staged_codex_pair(bundle)


# A larger diagnostic projection never lifts the client delivery ceiling.
_CODEX_INSTRUCTION_LIMIT = 32 * 1024


def _staged_receipts(home: Path, project: Path, base: str, notice: str) -> tuple[dict[Path, tuple], dict[str, tuple[str, ...]]]:
    """Observe both installed claims. A launch pin alone only identifies text."""
    from installation import configuration, ownership
    from production_installer import _InstallTransaction, _claude_document_context, _held_local_metadata

    reader = _InstallTransaction([], enabled=False)
    observed = {}
    events = {}
    for scope, folder, key, document in (
        ("global", home, ".codex/AGENTS.md", base),
        ("project", project / ".codex", "AGENTS.md", notice),
    ):
        path = folder / ownership.RECEIPT_NAME
        parents = reader._capture_readonly_parents(path, (), ordinary_only=True)
        with _held_local_metadata(path) as local:
            node = reader._capture_node(path, metadata_only=True)
            if node.kind != "file" or (local is not None and local[0] != node.native_proof):
                raise ValueError("expected ordinary staged Codex receipt")
            with reader._copy_reference(path, node) as (fd, _):
                info = os.fstat(fd)
                if info.st_nlink != 1 or info.st_size > ownership.MAX_BYTES:
                    raise ValueError("invalid staged Codex receipt storage")
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    raw = stream.read(ownership.MAX_BYTES + 1)
                if (len(raw) != info.st_size or os.fstat(fd).st_nlink != 1
                        or reader._capture_node(path, metadata_only=True) != node):
                    raise ValueError("staged Codex receipt changed during read")
        reader._assert_readonly_parents(parents)
        record = ownership.decode_record(raw, "codex", scope)
        digest = configuration.block_digest(document, "codex", _claude_document_context)
        if digest is None or record.get("configs", {}).get(key) != dict(
                kind="block", blockKind="codex", sha256=digest):
            raise ValueError(f"missing or changed {scope} Codex block claim")
        hooks = record["configs"].get(".codex/hooks.json", {})
        if hooks.get("kind") != "hooks":
            raise ValueError(f"missing {scope} Codex hook claims")
        events["user" if scope == "global" else "project"] = tuple(h["event"] for h in hooks["handlers"])
        observed[path] = (parents, node, hashlib.sha256(raw).digest())
    return observed, events


def _codex_budget(args) -> int:
    return _CODEX_INSTRUCTION_LIMIT if args.codex_budget is None else args.codex_budget


def _managed_input(args) -> bool:
    """Use the same route, project binding and budgets for launch and input comparison."""
    return args.launch_action is not None or args.check_launch_input is not None


def _delivers_action_text(args) -> bool:
    """A single action-bound lookup releases procedure text just like the full set."""
    return bool(args.for_action and (args.deliver_action or args.procedure is not None))


def _git_marker(directory: Path) -> bool:
    """Observe only the marker type, including a worktree's regular file."""
    from production_installer import _is_reparse_metadata

    try:
        info = (directory / ".git").lstat()
    except FileNotFoundError:
        return False
    if _is_reparse_metadata(info) or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise ValueError("ambiguous project marker")
    return True


def _codex_nonblank(value: str | None) -> bool:
    # Rust treats four ASCII separators as content even though Python strips them.
    return bool(value and (value.strip() or any("\x1c" <= c <= "\x1f" for c in value)))


def _check_codex_chain(args, proposal_size: int, *, report: bool, guard=None) -> tuple[dict[Path, str | None], int]:
    """Observe explicit layers only. Client-specific framing is not a file."""
    from production_installer import _contains_reparse
    observed = {}

    def layer(directory: Path, *, proposal=None):
        if _contains_reparse(directory):
            raise ValueError("ambiguous instruction directory")
        paths = ["AGENTS.override.md"]
        if proposal is None:
            paths.append("AGENTS.md")
        try:
            inputs = _project_preimages(directory, {name: name for name in paths})
            observed.update(inputs)
        except (ValueError, OSError):
            print("FAIL: Codex layer requires readable regular UTF-8 files without links", file=sys.stderr)
            raise

        def size(name):
            value = inputs[directory / name]
            if value is None:
                return None
            return len(value.encode()) if _codex_nonblank(value) else 0

        return {
            "base": (size("AGENTS.md") or 0) if proposal is None else proposal,
            "replacement": size("AGENTS.override.md"),
        }

    project = args.project.absolute()
    home = args.codex_home.absolute() if args.codex_home else None
    cwd = args.codex_cwd.absolute() if args.codex_cwd else project
    if ".." in cwd.parts or ".." in project.parts or (home and ".." in home.parts):
        raise ValueError("ambiguous instruction path")
    tail = cwd.relative_to(project)
    folders = [project.joinpath(*tail.parts[:i]) for i in range(1, len(tail.parts) + 1)]
    if home == project or home in folders:
        raise ValueError("duplicate instruction directory")
    request = {
        "global": layer(home) if home else {"base": 0, "replacement": None},
        "project": layer(project, proposal=proposal_size),
        "descendants": [layer(directory) for directory in folders],
    }
    budget = _codex_budget(args)
    if (args.for_action and args.for_action[0] == "codex"
            and (_delivers_action_text(args) or args.stage_action or _managed_input(args))):
        # A file can tighten the conservative chain estimate, never raise it.
        # Recheck even absent inputs after a blocking task or frame read.
        if _delivers_action_text(args) and (home is None or args.codex_cwd is None):
            raise ValueError("project delivery requires --codex-home and --codex-cwd")
        if budget > _CODEX_INSTRUCTION_LIMIT:
            raise ValueError("project delivery cannot raise the Codex budget")
        sources = [(directory, ".codex/config.toml") for directory in [project, *folders]]
        if home:
            sources.append((home, "config.toml"))
        for directory, name in sources:
            config = _project_preimages(directory, {name: ""})
            observed.update(config)
            raw = config[directory / name]
            if raw is None:
                continue
            settings = tomllib.loads(raw)
            if settings.get("project_root_markers", [".git"]) != [".git"]:
                raise ValueError("unverified Codex project root markers")
            fallbacks = settings.get("project_doc_fallback_filenames", [])
            if not isinstance(fallbacks, list) or any(not isinstance(s, str) for s in fallbacks):
                raise ValueError("invalid Codex fallback filenames")
            if folders and fallbacks:
                request["fallback_configured"] = True
            limit = settings.get("project_doc_max_bytes", _CODEX_INSTRUCTION_LIMIT)
            if type(limit) is not int or limit <= 0:
                raise ValueError("invalid Codex instruction limit")
            budget = min(budget, limit)
        if folders:
            request["delivery_roots"] = [_git_marker(path) for path in [project, *folders]]
        elif not _git_marker(project) and any(_git_marker(parent) for parent in project.parents):
            # Even cwd == project can inherit an unmeasured ancestor entry.
            raise ValueError("Codex project is below the selected repository root")
    request["budget"] = budget
    result = _run_projection(
        [str(args.native_projection.resolve(strict=True)), "check-codex-chain"],
        json.dumps(request).encode(), guard,
    )
    if result.returncode or result.stderr or not result.stdout.strip().isdigit():
        reason = result.stderr.strip()
        if reason in (b"project-override-hides-proposal", b"combined-instructions-over-budget",
                      b"project-root-mismatch", b"unmeasured-project-fallback"):
            print(f"FAIL: {reason.decode()}", file=sys.stderr)
        raise ValueError("Codex chain refused")
    if report:
        print(f"Selected Codex files: {int(result.stdout)} bytes, excluding client framing", file=sys.stderr)
    return observed, int(result.stdout)


def _hook_directory(args) -> tuple[Path, os.stat_result]:
    """The launching owner supplies an isolated directory outside the project."""
    from production_installer import _contains_reparse

    directory = args.hook_run_dir
    if (args.project is None or directory is None or not directory.is_absolute()
            or ".." in directory.parts or directory.is_relative_to(args.project.absolute())
            or _contains_reparse(directory)):
        raise ValueError("unbound hook directory")
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise ValueError("missing hook directory identity")
    return directory, info


def _check_claude_sources(project: Path, cwd: Path, *, isolated: bool) -> None:
    """Only the expanded project entry has been accounted for."""
    from production_installer import _is_reparse_metadata

    def refuse_extra(path: Path) -> None:
        try:
            path.lstat()
        except FileNotFoundError:
            return
        raise ValueError("additional Claude project source")

    # Claude also inherits instructions above a Git root. Check presence
    # only, without reading another project's instructions or following links.
    for current in (cwd, *cwd.parents):
        refuse_extra(current / "CLAUDE.md")
        refuse_extra(current / "CLAUDE.local.md")
        folder = current / ".claude"
        try:
            info = folder.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(info.st_mode) or _is_reparse_metadata(info):
            raise ValueError("ambiguous Claude settings directory")
        if current != project:
            refuse_extra(folder / "CLAUDE.md")
        refuse_extra(folder / "CLAUDE.local.md")
        refuse_extra(folder / "rules")
        if isolated and current.is_relative_to(project):
            refuse_extra(folder / "settings.json")
            refuse_extra(folder / "settings.local.json")


@contextmanager
def _reserve_startup(args):
    """Consume a fresh run before validation, even if the client ignores a failed start."""
    if args.hook != "SessionStart":
        yield None
        return
    directory, original = _hook_directory(args)
    marker = directory / "orche-start.sha256"
    if any(directory.iterdir()) and not marker.exists():
        raise ValueError("fresh directory required")

    def revoke() -> None:
        _, current = _hook_directory(args)
        if not os.path.samestat(original, current):
            raise ValueError("startup directory replaced")
        try:
            with (directory / "orche-restarted").open("xb"):
                pass
        except FileExistsError:
            return
        except OSError:
            # No space for a second file. Retain the old record under an
            # inert name in the same private directory, never truncate it.
            from production_installer import _is_reparse_metadata

            info = marker.lstat()
            if not stat.S_ISREG(info.st_mode) or _is_reparse_metadata(info):
                raise ValueError("invalid startup record") from None
            marker.rename(directory / ("orche-revoked-" + secrets.token_hex(16)))

    try:
        stream = marker.open("xb")
    except OSError:
        # Windows can deny exclusive creation before reporting a collision.
        if marker.exists():
            revoke()
        raise

    def unchanged() -> bool:
        _, current = _hook_directory(args)
        return os.path.samestat(original, current) and os.path.samestat(reservation, marker.lstat())

    def bind(fingerprint: str) -> None:
        if not unchanged() or list(directory.iterdir()) != [marker]:
            raise ValueError("startup reservation changed")
        stream.write(fingerprint.encode("ascii"))

    reservation = None
    try:
        with stream:
            reservation = os.fstat(stream.fileno())
            yield bind
    except BaseException:
        # Close may flush a complete fingerprint even on interruption.
        if reservation is not None and unchanged():
            revoke()
        raise


def _hook_binding(args, event: dict, encoded: bytes) -> tuple[Path, str]:
    """Bind one fresh Claude process to its startup projection."""
    directory, info = _hook_directory(args)
    cwd = Path.cwd()
    session = event.get("session_id")
    if (not isinstance(event.get("cwd"), str) or Path(event["cwd"]) != cwd
            or not isinstance(session, str) or not session.strip()):
        raise ValueError("unbound hook session")
    # A renamed directory or a new one at the same path needs its own startup.
    scope = json.dumps([str(args.project.absolute()), str(cwd), session, args.for_action,
                        str(directory), info.st_dev, info.st_ino]).encode()
    fingerprint = hashlib.sha256(scope + b"\n" + encoded).hexdigest()
    return directory / "orche-start.sha256", fingerprint


def _check_hook_settings(args) -> str:
    """Recognize the isolated probe's exact pair, without running either command."""
    from sdk_execution.contracts import json_text, strict_json

    run, _ = _hook_directory(args)
    path = args.check_hook_settings
    if not path.is_absolute() or path.is_relative_to(args.project) or any(run.iterdir()):
        raise ValueError("expected private settings and a fresh hook directory")
    raw = _read_control_input(path, 65536)
    settings = strict_json(raw.decode("utf-8"), max_bytes=65536)
    # Match a single launcher spelling. Do not tokenize or evaluate shell input.
    paths = [Path(sys.executable), Path(__file__).resolve(), args.native_projection,
             args.project, args.check_projection, run]
    if any(not p.is_absolute() or ".." in p.parts or not re.fullmatch(r"[\w .:/()+-]+", p.as_posix())
           for p in paths):
        raise ValueError("unsupported probe path")
    python, script, binary, project, reference, directory = [p.as_posix() for p in paths]
    argv = [python, "-B", script, "--native-projection", binary, "--project", project,
            "--check-projection", reference, "--for-action", *args.for_action, "--hook-run-dir", directory]
    expected = {}
    for event, flag in (("SessionStart", "--session-start-hook"), ("UserPromptSubmit", "--prompt-hook")):
        command = " ".join(f'"{arg}"' for arg in [*argv, flag])
        expected[event] = [{"hooks": [{"type": "command", "command": command, "timeout": 25}]}]
    # Python dict equality would accept a float for the integer timeout.
    if json_text(settings) != json_text({"hooks": expected}):
        raise ValueError("missing or mismatched paired hooks")
    return hashlib.sha256(raw).hexdigest()


def _prompt_hook(args, selected: bytes, encoded: bytes, recheck: Callable[[], None],
                 bind: Callable[[str], None] | None) -> None:
    from sdk_execution.contracts import strict_json

    # Qualify the transport separately from source/entry budgets. Claude
    # 2.1.310 forwarded only part of the larger review and resume sets.
    # This is the tested publication payload size, not a vendor limit.
    if args.for_action != ["claude", "publication"] or not 0 < len(selected) <= 3144:
        raise ValueError("unqualified hook delivery")
    if args.check_hook_settings:
        recheck()
        print(_check_hook_settings(args))
        return
    # The trusted command fixes the action and client. No routing from prompt
    # text, working directory, tool input or any other event field.
    limit = 1024 * 1024
    payload = sys.stdin.buffer.read(limit + 1)
    event = strict_json(payload.decode("utf-8")) if len(payload) <= limit else None
    if not isinstance(event, dict) or event.get("hook_event_name") != args.hook:
        raise ValueError("wrong hook event")
    # Rebuilding the projection may block. Check the run record afterwards.
    recheck()
    if args.project is None:
        # Preserve the context-free source diagnostic only.
        if args.hook != "UserPromptSubmit" or "session_id" in event or "cwd" in event:
            raise ValueError("client event requires an explicit project")
    else:
        marker, fingerprint = _hook_binding(args, event, encoded)
        if args.hook == "SessionStart":
            if event.get("source") != "startup" or bind is None:
                raise ValueError("fresh session required")
            bind(fingerprint)
            return
        # Restoring a file does not repair instructions cached at startup.
        inputs = _project_preimages(marker.parent, {marker.name: ""})
        if inputs[marker] != fingerprint or list(marker.parent.iterdir()) != [marker]:
            raise ValueError("missing or changed startup binding")
    context = {"hookEventName": "UserPromptSubmit", "additionalContext": selected.decode()}
    sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": context}).encode())


def _read_action_snapshot(selected: bytes, recheck: Callable[[], None]) -> bytes:
    from provider_prompt import PROMPT_SNAPSHOT_MAX_BYTES

    prefix = selected + b"\n\n"
    limit = PROMPT_SNAPSHOT_MAX_BYTES - len(prefix)
    if limit <= 0 or sys.stdin.isatty():
        raise ValueError("missing task input")
    task = sys.stdin.buffer.read(limit + 1)
    if len(task) > limit or not task.decode("utf-8").strip():
        raise ValueError("invalid task input")
    recheck()
    return prefix + task


if TYPE_CHECKING:
    from provider_prompt import ClaudeWindowsLaunch


def _launch_action(client: str, options: list[str], selected: bytes, recheck: Callable[[], None],
                   *, claude_windows: ClaudeWindowsLaunch | None = None) -> int:
    """Hand off only to the existing source wrapper, with no alternate prompt source."""
    from provider_prompt import ClaudeWindowsLaunch, launch, parse_control, validate_snapshot_control

    control = parse_control(options, provider=client)
    validate_snapshot_control(client, control)
    if not control.topic or not control.terminal_receipt:
        raise ValueError("expected managed CLI options and a task on stdin")
    snapshot = _read_action_snapshot(selected, recheck)
    if claude_windows is not None:
        if type(claude_windows) is not ClaudeWindowsLaunch:
            raise ValueError("invalid Claude operator binding")
        try:
            claude_windows.recheck_settings()
        except Exception:
            raise ValueError("Claude settings unavailable") from None
    # Enter the same launch owner as invoke-{client}-prompt.py. A second
    # Python process could be killed by its parent on Ctrl+C before the
    # reserved terminal receipt is committed.
    return launch(client, options, runtime_namespace=Path(__file__).resolve().parent,
                  stdin_snapshot=snapshot, recheck_snapshot=recheck, claude_windows=claude_windows)


def _stage_action(frames: tuple[bytes, ...], recheck: Callable[[], None], *, task_follows=False) -> None:
    """Check exact readback on a local pipe. No inference, receipt or action authority."""
    if sys.stdin.isatty() or sys.stdout.isatty():
        raise ValueError("staged delivery requires a receiver")
    for index, frame in enumerate(frames, 1):
        sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
        if sys.stdin.buffer.readline(len(frame) + 1) != frame:
            raise ValueError("missing or changed stage readback")
        if index == len(frames) and not task_follows and sys.stdin.buffer.read(1):
            raise ValueError("unexpected trailing stage readback")
        recheck()


def _checked_projection(args, root: Path, *, report: bool, nonces: dict[str, str], guard=None) -> tuple[
    bytes, list[str] | None, bytes | tuple[bytes, ...], dict[Path, object], int, dict[str, tuple[str, ...]] | None
]:
    from production_installer import CODEX_BEGIN, CODEX_END, _render_codex_document

    # A caller may measure larger documents offline, never raise the
    # instruction limit for a managed Codex handoff.
    if (_managed_input(args) and args.for_action[0] == "codex"
            and _codex_budget(args) > _CODEX_INSTRUCTION_LIMIT):
        raise ValueError("managed launch cannot raise the Codex budget")

    # Never opt a real client or a hook into diagnostic routes.
    profile = _rule_profile(args.rule_profile) if args.rule_profile or args.list_rules else None
    bundle, delivery, rendered = _project_instructions(
        root, args.native_projection, args.for_action,
        retrieval_only=not _managed_input(args) and not (args.hook or args.check_hook_settings),
        codex_text=args.stage_action == "codex_text" and not args.staged_launch,
        profile=profile, guard=guard,
    )
    if args.staged_launch:
        # Admission above always uses the ordinary managed Rust route.
        # The text renderer has no launch authority, even for the same keys.
        reference, keys, rendered = _project_instructions(
            root, args.native_projection, args.for_action,
            retrieval_only=True, codex_text=True, profile=profile, guard=guard,
        )
        if reference != bundle or keys != delivery:
            raise ValueError("unbound staged rendering")
    procedures = {key + ":" + span["trigger"]: span["procedure"]
                  for key, part in bundle["inventory"].items()
                  for span in part["spans"] if span["trigger"]}
    if "rule_catalog" in bundle:
        extra = bundle["rule_catalog"]["effective"]
        if not isinstance(extra, dict) or any(not key.startswith("user.") for key in extra):
            raise ValueError("invalid supplemental rule keys")
        procedures.update(extra)
    if delivery is not None and any(not procedures.get(key, "").strip() for key in delivery):
        raise ValueError("unknown or empty delivery procedure")
    selected: bytes | tuple[bytes, ...] = b""
    if args.stage_action:
        if args.stage_action == "codex_text":
            # Only a reversible transport spelling may differ from the reviewed
            # bytes. Never fall back to sending raw invocations as typed input.
            if not isinstance(rendered, dict) or set(rendered) != set(delivery) or any(
                not isinstance(body, str) or "$" in body.replace("$HOME/", "")
                or body.replace("`skill:", "`$") != procedures[key]
                for key, body in rendered.items()
            ):
                raise ValueError("invalid Codex reference text")
            procedures = rendered
        # Keep challenges private until their turn, and stable only across
        # rechecks of this run. Never take selectors from the receiving pipe.
        selected = tuple(
            (json.dumps({
                "client": args.for_action[0], "action": args.for_action[1],
                "index": index, "count": len(delivery), "key": key, args.stage_action: procedures[key],
                "nonce": nonces[key],
            }, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
            for index, key in enumerate(delivery, 1)
        )
    elif args.deliver_action or args.hook or args.check_hook_settings or _managed_input(args):
        # The dispatcher owns membership and order. Preserve each complete
        # source span, including its own trailing whitespace.
        selected = b"\n\n".join(procedures[key].encode() for key in delivery)
    elif args.procedure is not None:
        if args.procedure not in procedures or (delivery is not None and args.procedure not in delivery):
            raise ValueError("unknown or unrelated procedure")
        selected = procedures[args.procedure].encode()
    docs = bundle["documents"]
    sizes = {name: len(body.encode()) for name, body in docs.items()}
    if max(sizes["AGENTS.md"], sizes[".claude/CLAUDE.md"]) > 16 * 1024:
        raise ValueError("clean projection exceeds the 16 KiB design budget")
    existing = {}
    staged_global = None
    hook_events = None  # A pinned personal document is not an installed pair.
    if args.project is not None:
        from production_installer import _contains_reparse

        if ".." in args.project.parts or _contains_reparse(args.project.absolute()):
            raise ValueError("ambiguous project path")
        # Measure both original layers locally. Never emit retained project text.
        existing = _project_preimages(args.project, {**docs, ".claude/AGENTS.md": ""})
        codex_entry = existing[args.project / "AGENTS.md"]
        project_pack = docs["AGENTS.md"]
        if args.staged_launch and codex_entry != project_pack:
            # A short project notice never establishes that the native home
            # supplies the current entry. Check the actual layer below.
            staged_global, project_pack = _staged_codex_pair(bundle)
        claude_entry = existing[args.project / ".claude/CLAUDE.md"]
        shared_entry = existing[args.project / ".claude/AGENTS.md"]
        # The clean Claude projection has already expanded the import.
        # It is not an installer template with a second editable shared file.
        expanded = claude_entry == docs[".claude/CLAUDE.md"] and shared_entry is None
        # Proposed sizes may include a file the client cannot actually load.
        delivering = _delivers_action_text(args)
        if delivering:
            entry = codex_entry if args.for_action[0] == "codex" else claude_entry
            if not entry or not entry.strip():
                raise ValueError("missing project entry for action delivery")
            if args.for_action[0] == "claude":
                root, cwd = args.project.absolute(), Path.cwd()
                # From outside a project only its root and ancestors are in scope.
                _check_claude_sources(root, cwd if cwd.is_relative_to(root) else root, isolated=False)
        if args.stage_action or args.hook or args.check_hook_settings or _managed_input(args):
            cwd = Path.cwd()
            if not cwd.is_relative_to(args.project.absolute()) or _contains_reparse(cwd):
                raise ValueError("unbound project directory")
            if args.for_action[0] == "codex":
                home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
                if (cwd != (args.codex_cwd or args.project).absolute() or args.codex_home is None
                        or args.codex_home.absolute() != home.absolute() or codex_entry != project_pack):
                    raise ValueError("unbound Codex instruction chain")
            elif not expanded:
                raise ValueError("missing or changed project entry")
            else:
                _check_claude_sources(args.project.absolute(), cwd, isolated=not _managed_input(args))
        codex = _render_codex_document(codex_entry, project_pack)
        if delivering and args.for_action[0] == "codex":
            # Rendering can repair a damaged block for measurement. The client
            # still reads the original file, including any retained local rules.
            if codex != codex_entry or codex.count(CODEX_BEGIN) != 1 or codex.count(CODEX_END) != 1:
                raise ValueError("missing, duplicate or changed Codex instructions")
        claude = claude_entry if expanded else _claude_candidate(
            bundle["inventory"], claude_entry, shared_entry,
            require_current=delivering and args.for_action[0] == "claude")
        sizes = {"AGENTS.md": len(codex.encode()), ".claude/CLAUDE.md": len(claude.encode())}
    # Count the exact bytes to be released, including any separators.
    # A list of keys alone never counts as having read the procedures.
    if delivery is not None and selected:
        entry = "AGENTS.md" if args.for_action[0] == "codex" else ".claude/CLAUDE.md"
        # Separate retrievals must each fit, including the entire wire frame.
        sizes[entry] += max(map(len, selected)) if isinstance(selected, tuple) else len(selected)
        if _managed_input(args) and args.for_action[0] == "claude":
            # The fixed --setting-sources user profile omits the project
            # entry. Carry the verified expansion once in the same snapshot.
            selected = docs[entry].encode() + b"\n\n" + selected
            sizes[entry] = len(selected)
    for client, total, budget in (
        ("codex", sizes["AGENTS.md"], _codex_budget(args)),
        ("claude", sizes[".claude/CLAUDE.md"], args.claude_budget),
    ):
        if report:
            print(f"Candidate {client}: {total} UTF-8 bytes", file=sys.stderr)
        if budget is not None and total > budget:
            print(f"FAIL: {client} proposal exceeds budget by {total - budget} bytes", file=sys.stderr)
            raise ValueError("over budget")
    staged_bytes = 0
    if args.project is not None:
        layers, peak = _check_codex_chain(args, sizes["AGENTS.md"], report=report, guard=guard)
        existing.update(layers)
        if args.staged_launch:
            # Never accept an incidental second source. Only a separately
            # reviewed, byte-pinned global base may precede the project entry.
            home = args.codex_home.absolute()
            base = layers[home / "AGENTS.md"]
            if staged_global is not None and base != staged_global:
                raise ValueError("missing or changed staged global entry")
            pin = args.codex_global_sha256
            if layers[home / "AGENTS.override.md"] is not None:
                raise ValueError("unsupported global Codex override")
            if pin is not None:
                if not _codex_nonblank(base) or hashlib.sha256(base.encode()).hexdigest() != pin:
                    raise ValueError("missing or changed reviewed global Codex instructions")
            elif _codex_nonblank(base):
                raise ValueError("unreviewed global Codex instructions")
            if staged_global is not None:
                claims, hook_events = _staged_receipts(home, args.project.absolute(), staged_global, project_pack)
                existing.update(claims)
            # Rust already counted the largest wire frame with all selected
            # instruction layers. Count those layers once across the exchange.
            lengths = [len(frame) for frame in selected]
            staged_bytes = peak - max(lengths) + sum(lengths)
            if report:
                print(f"Staged Codex layers and frames: {staged_bytes} bytes before task", file=sys.stderr)
    # Canonical bytes, including all deferred text, import, fences and source map.
    if args.list_rules:
        bundle = {key: bundle[key] for key in ("rule_catalog", "routes", "retrieval_only")}
    encoded = _projection_bytes(bundle)
    if args.check_projection:
        # Allow inspection of expanded edits up to twice the current bundle.
        actual = _read_control_input(args.check_projection, 2 * len(encoded))
        if actual != encoded:
            try:
                other = json.loads(actual)
                for key, part in bundle["inventory"].items():
                    if part != other["inventory"][key]:
                        raise ValueError(f"drift in {part['source']}: recheck routing and both consumers")
                for name, body in docs.items():
                    if body != other["documents"][name]:
                        raise ValueError(f"drift in {name}: recheck renderer and source inventory")
            except (KeyError, TypeError, json.JSONDecodeError, UnicodeError):
                pass
            raise ValueError("noncanonical projection or unknown inventory")
    # Include local inputs only in the in-memory comparison across the
    # blocking read. Equal budgets do not imply equal instructions.
    return encoded, delivery, selected, existing, staged_bytes, hook_events


def _launch_staged(args, frames, recheck, staged_bytes, hook_events):
    """Explicit opt-in. The readback peer supplies one framed task after the final echo."""
    from provider_prompt import PROMPT_SNAPSHOT_MAX_BYTES, launch, parse_control, validate_snapshot_control
    from process_supervision.codex_stages import CodexStages
    from sdk_execution.contracts import strict_json

    control = parse_control(args.launch_action, provider="codex")
    validate_snapshot_control("codex", control)
    if not control.topic or not control.terminal_receipt:
        raise ValueError("managed staged launch requires a topic and receipt")
    remaining = PROMPT_SNAPSHOT_MAX_BYTES - staged_bytes
    if remaining <= 0:
        raise ValueError("oversized procedure set")
    _stage_action(frames, recheck, task_follows=True)
    raw = sys.stdin.buffer.read(remaining + 1)
    if len(raw) > remaining:
        raise ValueError("oversized staged task")
    envelope = strict_json(raw.decode(), max_bytes=remaining)
    if (type(envelope) is not dict or set(envelope) != {"task"}
            or type(envelope["task"]) is not str or not envelope["task"].strip()):
        raise ValueError("expected one staged task")
    recheck()
    stages = CodexStages(tuple(json.loads(frame)["codex_text"] for frame in frames),
                         args.project.absolute() / "AGENTS.md", recheck, hook_events=hook_events,
                         global_entry=(args.codex_home.absolute() / "AGENTS.md"
                                       if args.codex_global_sha256 is not None else None))
    return launch("codex", args.launch_action, runtime_namespace=Path(__file__).resolve().parent,
                  stdin_snapshot=envelope["task"].encode(), recheck_snapshot=recheck,
                  codex_stages=stages)


def _validate_projection(args, root: Path, *, bind: Callable[[str], None] | None = None,
                         claude_windows: ClaudeWindowsLaunch | None = None) -> int:
    nonces = defaultdict(lambda: secrets.token_hex(16))
    checked = _checked_projection(args, root, report=True, nonces=nonces)
    encoded, delivery, selected, _, staged_bytes, hook_events = checked

    def recheck(guard=None) -> None:
        if guard is not None:
            guard()
        # Standard input can block across a policy update. Repeat the same
        # checks after reading it, including when both source and reference
        # have been replaced with a newer, internally consistent pair.
        ok, _ = validate(args.spine, args.size_cap)
        if not ok or _checked_projection(args, root, report=False, nonces=nonces, guard=guard) != checked:
            raise ValueError("instruction projection changed during input")

    if isinstance(selected, tuple):
        try:
            if args.launch_action is not None:
                return _launch_staged(args, selected, recheck, staged_bytes, hook_events)
            _stage_action(selected, recheck)
        except KeyboardInterrupt:
            print("Interrupted: incomplete stage readback", file=sys.stderr)
            return 130
    elif args.hook or args.check_hook_settings:
        _prompt_hook(args, selected, encoded, recheck, bind)
    elif args.check_launch_input is not None:
        from provider_prompt import assemble_external_prompt

        body = assemble_external_prompt(_read_action_snapshot(selected, recheck))
        if hashlib.sha256(body).hexdigest() != args.check_launch_input:
            print("FAIL: managed client input mismatch", file=sys.stderr)
            return 1
        print(f"Matched {len(body)} managed input bytes (offline comparison only)", file=sys.stderr)
    elif args.launch_action is not None:
        return _launch_action(args.for_action[0], args.launch_action, selected, recheck,
                              claude_windows=claude_windows)
    elif args.deliver_action or args.procedure is not None:
        sys.stdout.buffer.write(selected)
    elif delivery is not None:
        sys.stdout.buffer.write(json.dumps(delivery).encode())
    elif args.emit_projection or args.list_rules:
        sys.stdout.buffer.write(encoded)
    return 0


def main(argv: list[str] | None = None, *, claude_windows: ClaudeWindowsLaunch | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    repo_root = Path(__file__).resolve().parent.parent
    parser.add_argument(
        "--spine",
        type=Path,
        default=repo_root / "shared" / "AGENTS.shared.md",
        help="Path to the spine file (default: shared/AGENTS.shared.md).",
    )
    parser.add_argument(
        "--size-cap",
        type=int,
        default=None,
        help="Selected local size budget for max(code points, UTF-8 bytes); omitted: informational size only.",
    )
    parser.add_argument("--rendered", action="store_true",
                        help="Report both project layouts, including managed markers.")
    parser.add_argument("--project", type=Path, metavar="DIR",
                        help="Include retained rules from an existing project without writing.")
    parser.add_argument("--codex-budget", type=int,
                        help="Check proposed Codex files against this byte budget, including selected layers.")
    parser.add_argument("--claude-budget", type=int,
                        help="Check CLAUDE.md plus its imported AGENTS.md against this byte budget.")
    parser.add_argument("--codex-home", type=Path, metavar="DIR",
                        help="Count instructions from this Codex home. Required for explicit project delivery.")
    parser.add_argument("--codex-cwd", type=Path, metavar="DIR",
                        help="Count layers through this working directory. Required for explicit project delivery.")
    parser.add_argument("--native-projection", type=Path, metavar="BINARY",
                        help="Check both candidate layouts with an explicit source-built dispatcher. No install.")
    parser.add_argument("--rule-profile", type=Path, metavar="FILE",
                        help="Explicit additive rules and switch selections. Review the version 5 projection.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--emit-projection", action="store_true", help="Emit the clean source bundle as UTF-8 JSON.")
    mode.add_argument("--check-projection", type=Path, metavar="FILE", help="Reject drift from current sources.")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--list-rules", action="store_true",
                        help="Preview required IDs, extra rules, choices and effective routes as JSON.")
    output.add_argument("--procedure", metavar="SOURCE:ACTION", help="Read one procedure from the current projection.")
    output.add_argument("--deliver-action", action="store_true",
                        help="Emit all verified --for-action procedures in order, separated by two LF bytes.")
    output.add_argument("--stage-action", action="store_const", const="procedure",
                        help="Check staged Codex retrieval except publication. Echo each JSON line on stdin, then EOF.")
    output.add_argument("--stage-codex-text", dest="stage_action", action="store_const", const="codex_text",
                        help="Use the same readback with passive skill references for Codex text probes.")
    output.add_argument("--prompt-hook", action="store_const", dest="hook", const="UserPromptSubmit",
                        help="Serve UserPromptSubmit on stdin. Block on any projection failure.")
    output.add_argument("--session-start-hook", action="store_const", dest="hook", const="SessionStart",
                        help="Bind a fresh Claude startup to its verified project and projection.")
    output.add_argument("--check-hook-settings", type=Path, metavar="FILE",
                        help="Check the isolated Claude publication hook pair and emit the file SHA-256.")
    parser.add_argument("--hook-run-dir", type=Path, metavar="DIR",
                        help="Private directory supplied by the caller for this process only.")
    parser.add_argument("--codex-global-sha256", metavar="HEX",
                        help="Bind staged launch to the reviewed global AGENTS.md bytes.")
    parser.add_argument("--staged-launch", action="store_true",
                        help="Require staged readback and a JSON task before managed Codex review or resume.")
    output.add_argument("--check-launch-input", metavar="SHA256",
                        help="Compare observed plain CLI input to the governed task from stdin without launching.")
    output.add_argument("--launch-action", nargs=argparse.REMAINDER, metavar="WRAPPER_OPTION",
                        help="Run the managed CLI with verified procedures and a task from stdin. Must be last.")
    parser.add_argument("--for-action", nargs=2, metavar=("CLIENT", "ACTION"),
                        help="List required procedure keys only after verifying --check-projection.")
    # An optional REMAINDER stops at "--". The wrapper needs that separator
    # to distinguish its own controls from the provider profile.
    argv = sys.argv[1:] if argv is None else argv
    separator = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:separator])
    if claude_windows is not None and (
        not args.native_projection or not args.check_projection or not args.project
        or args.launch_action is None or args.for_action not in (["claude", "review"], ["claude", "resume"])
    ):
        parser.error("operator binding requires a managed Claude action")
    if separator < len(argv):
        if args.launch_action is None:
            parser.error("-- requires --launch-action")
        args.launch_action.extend(argv[separator:])
    if args.check_launch_input is not None and (
        not args.project or not args.for_action or not re.fullmatch(r"[0-9a-f]{64}", args.check_launch_input)
    ):
        parser.error("--check-launch-input requires --project, --for-action and a lowercase SHA-256")
    if args.codex_global_sha256 is not None and not args.staged_launch:
        parser.error("--codex-global-sha256 requires --staged-launch")
    if args.staged_launch:
        if (args.launch_action is None or not args.project or not args.check_projection
                or args.for_action not in (["codex", "review"], ["codex", "resume"])):
            parser.error("--staged-launch requires managed project Codex review or resume")
        args.stage_action = "codex_text"
    if args.stage_action:
        if not args.for_action or args.for_action[0] != "codex" or args.for_action[1] == "publication":
            parser.error("staged retrieval requires a non-publication Codex route")
        if _codex_budget(args) > _CODEX_INSTRUCTION_LIMIT:
            parser.error("staged retrieval cannot raise the Codex budget")
    # The two registered commands run with default budgets and instruction layers.
    if args.check_hook_settings and any(value is not None for value in (
        args.size_cap, args.codex_budget, args.claude_budget, args.codex_home, args.codex_cwd,
    )):
        parser.error("--check-hook-settings requires default budgets and instruction layers")
    hook_mode = args.hook or args.check_hook_settings
    if args.list_rules and (not args.native_projection or args.emit_projection or args.check_projection
                            or args.for_action):
        parser.error("--list-rules is a standalone native preview")
    if args.rule_profile and (hook_mode or not (args.list_rules or args.emit_projection or args.check_projection)):
        parser.error("--rule-profile requires preview, emission or a checked non-hook projection")
    if args.hook_run_dir is not None and not (hook_mode and args.project):
        parser.error("--hook-run-dir requires a project and a hook")
    if (args.deliver_action or hook_mode or args.launch_action is not None) and not args.for_action:
        parser.error("action delivery requires --for-action and --check-projection")
    if args.procedure is not None and (args.emit_projection or (args.check_projection and not args.for_action)):
        parser.error("use --procedure alone or with --check-projection and --for-action")
    if args.for_action and not args.check_projection:
        parser.error("--for-action requires --check-projection")
    if (args.codex_home or args.codex_cwd) and not (args.project and args.native_projection):
        parser.error("Codex chain checks require --project and --native-projection")
    if (args.emit_projection or args.check_projection or args.procedure is not None) and not args.native_projection:
        parser.error("projection actions require --native-projection")
    if args.native_projection and (args.rendered or args.spine != repo_root / "shared/AGENTS.shared.md"):
        parser.error("use current sources and separate full rendering from candidate projections")

    if hook_mode:
        # Clients can treat a generic exit 1 as advisory. Include preflight,
        # imports and protocol errors in the blocking boundary.
        try:
            with _reserve_startup(args) as bind:
                ok, _ = validate(args.spine, args.size_cap)
                if ok:
                    return _validate_projection(args, repo_root, bind=bind)
        except (Exception, KeyboardInterrupt):
            pass
        print("Blocked: mandatory Orche procedures unavailable", file=sys.stderr)
        return 2

    ok, messages = validate(args.spine, args.size_cap)
    if args.native_projection:
        from production_installer import _InstallFailure
        if not ok:
            print("\n".join(messages), file=sys.stderr)
            return 1
        if args.launch_action is not None and args.project is None:
            print("FAIL: managed launch requires --project to verify the client entry", file=sys.stderr)
            return 1
        try:
            return _validate_projection(args, repo_root, claude_windows=claude_windows)
        except _InstallFailure as error:
            print(f"FAIL: {error.stable_id}", file=sys.stderr)
            return 1
        except (OSError, ValueError, subprocess.TimeoutExpired, KeyError, TypeError, RecursionError) as error:
            # Only source diagnostics may include detail. Never relay project text or interpreter errors.
            public = (type(error) is ValueError and args.project is None and args.launch_action is None
                      and args.rule_profile is None)
            detail = str(error) if public else type(error).__name__
            print(f"FAIL: instruction projection: {detail}", file=sys.stderr)
            return 1

    report_both = args.rendered or (
        args.project is not None and args.codex_budget is None and args.claude_budget is None)
    if args.project is not None:
        messages.append("INFO: Proposed project documents only. Overrides and effective client loading are unchecked.")
    for client, label, budget in (
        ("codex", "Codex standalone", args.codex_budget),
        ("claude", "Claude with import", args.claude_budget),
    ):
        if not report_both and budget is None:
            continue
        try:
            sizes = _project_sizes(args.spine, client, args.project)
        except (OSError, ValueError) as error:
            reason = str(error)
            if args.project is not None:
                # Do not echo private paths, user text or undecodable bytes.
                code = re.match(r"E_[A-Z0-9_]+", reason)
                reason = code.group() if code else type(error).__name__
            messages.append(f"FAIL: {label} render failed: {reason}")
            ok = False
            continue
        total = sum(sizes.values())
        parts = " + ".join(f"{path}={size}" for path, size in sizes.items())
        layout = "clean" if args.project is None else "selected"
        detail = f"{label} {layout} project {total} UTF-8 bytes ({parts})"
        if budget is None:
            messages.append(f"INFO: {detail}")
        elif total <= budget:
            messages.append(f"PASS: {detail}, budget {budget}")
        else:
            messages.append(f"FAIL: {detail}, budget {budget}, over by {total - budget} bytes")
            ok = False
    print(f"=== AGENTS.md spine validation ({args.spine}) ===")
    for m in messages:
        print(m)
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
