"""Wire scripts/validate-agents-spine.py into the standard test gate.

The spine validator guards `shared/AGENTS.shared.md` (the always-loaded governance
file merged into every installed AGENTS.md) against dropping manifest "protection tokens" that the
spine cut promised to keep. It shipped as a manual CLI with NO caller anywhere in
the repo (full-repo-review finding: the "fails-closed / enforces" claim was only
true if a human remembered to run it). This test makes it run on every
`pytest tests/`, so a future governance edit that drops a protection token, breaks
a reference pointer or orphans a discipline card fails the
suite — turning the manual CLI into an actually-enforced gate.

Scope note (honest): the manifest is a token-presence / deletion detector plus a
pointer/parity check, with informational size unless a local budget is explicitly
selected. It proves the pinned vocabulary still appears; it does NOT prove each rule still BINDS (a MUST reworded to
"optional" while keeping the pinned token would still pass). See RELEASE_NOTES for
the precise guarantee wording.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from _module_loading_support import load_module

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = REPO_ROOT / "scripts" / "validate-agents-spine.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(VALIDATOR), *args],
        capture_output=True, text=True, encoding="utf-8",
    )


def test_validator_script_exists() -> None:
    assert VALIDATOR.is_file(), f"spine validator missing: {VALIDATOR}"


def test_spine_validator_passes_on_current_spine() -> None:
    # The actual gate: runs the real validator against the real spine on every
    # test run. Fails the suite if any protection token leaves the
    # spine, a reference pointer dies, or a discipline card is orphaned.
    p = _run()
    assert p.returncode == 0, f"spine validator FAILED:\n{p.stdout}\n{p.stderr}"
    assert "RESULT: PASS" in p.stdout, p.stdout
    assert "INFO: spine size" in p.stdout, p.stdout
    assert "no local size budget selected" in p.stdout, p.stdout
    assert "PASS: spine size" not in p.stdout, p.stdout


def test_spine_validator_fails_on_tiny_size_cap() -> None:
    # Prove the failure path actually fires (the validator is not a no-op that
    # always passes): an absurdly low size cap must make it FAIL with non-zero exit.
    p = _run("--size-cap", "1000")
    assert p.returncode == 1, f"expected size-cap failure, got rc=0:\n{p.stdout}"
    assert "FAIL: spine size" in p.stdout, p.stdout


def test_remote_execution_is_shared_before_role_selection() -> None:
    shared = REPO_ROOT / "shared"
    spine = (shared / "AGENTS.shared.md").read_text(encoding="utf-8")
    heading = "## Remote execution\n"
    assert spine.count(heading) == 1
    intro, roles, _ = spine.partition("## Role index\n")
    assert roles and heading in intro
    rule = intro.partition(heading)[2].partition("\n## ")[0]
    capsule = (shared / "external-prompt-governance.md").read_text(encoding="utf-8")
    assert capsule.count(rule.strip()) == 1
    for step in (
        "The transport provides access",
        "open a terminal there",
        "verify the host name, session, shell, execution environment, working directory and authorized scope",
        "before queuing or dispatching task work",
        "run commands in the target shell, resolving paths and tools there",
        "reconnect and reopen the target terminal",
        "Repeat the checks before resuming",
        "Check actual effects before retrying",
    ):
        _, found, rule = rule.partition(step)
        assert found, step
    guide = (shared / "references/subagent-operating-model.md").read_text(encoding="utf-8")
    assert "(../AGENTS.shared.md#remote-execution)" in guide


def test_material_invariant_has_one_owner_and_reaches_external_workers():
    title = "- **Responsibility-Driven Engineering:"
    spine = (REPO_ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    capsule = (REPO_ROOT / "shared/external-prompt-governance.md").read_text(encoding="utf-8")
    assert spine.count(title) == capsule.count(title) == 1
    rule = next(line for line in spine.splitlines() if line.startswith(title))
    assert rule in capsule.splitlines()
    assert "what observation would falsify it" in rule
    assert "Do not add a parallel gate" in rule


def test_invariant_acceptance_pins_loss_of_consumer_and_failure_scope(tmp_path):
    spine = (REPO_ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    for count, phrase in enumerate((
        "affected consumer boundary",
        "when it applies and what observation would falsify it",
        "including permitted intermediate states",
        "observe its effects during failure",
        "refusal, failure, interruption and mechanism replacement",
        "successful recovery does not establish that the guarantee held during failure",
    )):
        assert spine.count(phrase) == 1
        altered = tmp_path / f"spine-{count}.md"
        altered.write_text(spine.replace(phrase, "", 1), encoding="utf-8")
        result = _run("--spine", str(altered))
        assert result.returncode == 1
        assert phrase in result.stdout


def test_manifest_pins_repository_orientation_teeth() -> None:
    validator_source = VALIDATOR.read_text(encoding="utf-8")
    for token in (
        "Repository orientation",
        "Names, counts, recency, and layout are not liveness evidence",
        "missing/conflicting status blocks side effects",
    ):
        assert token in validator_source, f"validator manifest does not pin {token!r}"


def test_spine_uses_single_current_owners_for_consolidated_rules() -> None:
    """The whole-spine consolidation must not regrow retired duplicate cards."""
    spine = (REPO_ROOT / "shared" / "AGENTS.shared.md").read_text(encoding="utf-8")
    validator_source = VALIDATOR.read_text(encoding="utf-8")

    for card in (
        "Verification-and-evidence core",
        "No logic duplication / no fix layering",
        "General-case over local symptoms",
        "Resource lifecycle hygiene",
    ):
        assert f"**{card}" in spine, f"missing consolidated owner {card!r}"

    for retired_card in (
        "Provider-contract evidence discipline",
        "Canonical-source maintenance discipline",
        "Markdown formula rendering format",
        "Formula scope and assumptions discipline",
        "Results-table provenance discipline",
    ):
        assert f"**{retired_card}" not in spine
        assert retired_card not in validator_source


if __name__ == "__main__":
    import unittest
    # allow `python tests/test_agents_spine_validator.py` as a quick manual run
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")


def test_proactive_discovery_stays_with_reuse_owner_and_keeps_permission_boundary(tmp_path):
    spine = (REPO_ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    cards = [line for line in spine.splitlines() if line.startswith("- **Reuse before hand-rolling:**")]
    assert len(cards) == 1
    for phrase in ("Proactively discover applicable ready-made solutions",
                   "libraries, tools, skills and Model Context Protocol (MCP) integrations",
                   "propose installation or connection",
                   "Discovery grants no installation, paid-execution or model-quota authority"):
        assert phrase in cards[0]
    # Existing deletion detection must catch removal of the new duty or its boundary.
    for index, phrase in enumerate(("Proactively discover applicable ready-made solutions",
                                   "Discovery grants no installation, paid-execution or model-quota authority")):
        changed = tmp_path / f"missing-discovery-{index}.md"
        changed.write_text(spine.replace(phrase, "", 1), encoding="utf-8")
        result = _run("--spine", str(changed))
        assert result.returncode == 1
        assert phrase in result.stdout


def test_standalone_prefix_keeps_publication_and_engineering_controls(tmp_path: Path) -> None:
    """A full-file token pass can hide a binding rule beyond the project byte limit."""
    installer = load_module(REPO_ROOT / "scripts/production_installer.py", "spine_installer")
    target = tmp_path / "AGENTS.md"
    document = installer._prepare_codex_agents(
        REPO_ROOT, REPO_ROOT / "src.codex", target,
        project_scope=True, prefer_global=False, preimages={target: None},
    ).after
    assert not target.exists()
    prefix = document[:32 * 1024]
    shared = (REPO_ROOT / "shared/AGENTS.shared.md").read_bytes().splitlines()
    for start in (
        b"- Human review before",
        b"- Only `$security-reviewer`",
        b"Working definitions",
        b"- **Scale at the owner:",
        b"- **Responsibility-Driven Engineering:",
    ):
        rule, = [line for line in shared if line.startswith(start)]
        assert rule in prefix, f"Truncated or missing rule: {start!r}"
    assert b"staged-change leak check" in prefix
    assert b"missing or revoked consent, a different destination or an unreviewed delta" in prefix
    assert b"Without that approval, publication is `BLOCKED`" in prefix


def _dispatcher() -> str:
    import pytest

    if not (binary := os.environ.get("ORCHE_TEST_DISPATCHER")):
        pytest.skip("requires the source-built native dispatcher")
    assert Path(binary).is_absolute() and Path(binary).is_file()
    return binary


def test_native_instructions_keep_one_review_owner_and_reject_damaged_sources() -> None:
    binary = _dispatcher()
    inputs = {key: (REPO_ROOT / path).read_text(encoding="utf-8") for key, path in (
        ("shared", "shared/AGENTS.shared.md"), ("codex", "src.codex/AGENTS.codex.md"),
        ("claude", "adapters/claude/CLAUDE.md"),
    )}

    def project(**edits):
        return subprocess.run([binary, "project-instructions"], input=json.dumps(inputs | edits).encode(),
                              capture_output=True, timeout=10)

    # A shared change reaches both clients once without changing native routing.
    original = json.loads(project().stdout)
    # Typed text must never silently become raw lookup or a managed route.
    passive = inputs | {"retrieval_only": True, "codex_text": True}
    for route, edits in (
        ([], {}), (["codex", "publication"], {}), (["claude", "review"], {}),
        (["codex", "review"], {"retrieval_only": False}),
        (["codex", "dispatch"], {"shared": inputs["shared"].replace(
            "## Role index", "## Role index\n`skill:example`")}),
        (["codex", "dispatch"], {"shared": inputs["shared"].replace(
            "## Role index", "## Role index\n$unexpected")}),
    ):
        result = subprocess.run([binary, "project-instructions", *route],
                                input=json.dumps(passive | edits).encode(), capture_output=True, timeout=10)
        assert result.returncode == 2 and not result.stdout and b"delivery" in result.stderr
    # A legacy caller knows nothing about diagnostic-only selection.
    for client in ("codex", "claude"):
        for action in original["retrieval_only"]:
            result = subprocess.run([binary, "project-instructions", client, action],
                                    input=json.dumps(inputs).encode(), capture_output=True, timeout=10)
            assert result.returncode == 2 and not result.stdout and b"source retrieval only" in result.stderr
    changed = inputs["shared"].replace("Settle phases;", "Review fixture. Settle phases;")
    response = project(shared=changed)
    assert response.returncode == 0, response.stderr
    updated = json.loads(response.stdout)
    for client, marker in (("codex", "Never spawn `$lead`."), ("claude", "Lead is never spawned as a subagent")):
        assert original[client] == updated[client]
        assert marker in updated[client]["entry"]
        text = updated["shared"]["entry"] + updated[client]["entry"]
        assert text.count("Review fixture.") == text.count("REVISE stays in-role") == 1
    codex = inputs["codex"]
    heading_end = codex.index("\n", codex.index("## Bootstrap "))
    empty_bootstrap = codex[:heading_end] + "\n\n" + codex[codex.index("### Codex hook requirements"):]

    def label_only(key, anchor):
        source = inputs[key]
        start = source.index(anchor)
        end = source.index("\n", start)
        return {key: source[:start] + anchor + source[end:]}

    for damaged in (
        {"rule_profile": None},
        label_only("shared", "- **Resource lifecycle hygiene:**"),
        label_only("shared", "- `quick-fix`:"),
        label_only("codex", "Hook authors must expect"),
        {"codex": empty_bootstrap},
        {"codex": codex[:heading_end] + " <!--\nreview -->" + empty_bootstrap[heading_end:]},
        {"codex": empty_bootstrap.replace(
            "### Codex hook requirements", "#### Before launch\n\n### Codex hook requirements")},
        {"codex": empty_bootstrap.replace(
            "### Codex hook requirements", "<!-- Instructions pending\nreview -->\n### Codex hook requirements")},
        {"codex": empty_bootstrap.replace(
            "### Codex hook requirements", "#### Before <!-- internal --> launch\n### Codex hook requirements")},
        {"shared": inputs["shared"].replace("### Scope and ownership discipline", "### Missing scope")},
        {"shared": inputs["shared"] + "\n- **Repository orientation; duplicate"},
        {"shared": inputs["shared"].replace("### Behavior and contract discipline", "### Missing contract")},
        {"claude": inputs["claude"].replace("@AGENTS.md", "@AGENTS.mdX")},
        {"codex": inputs["codex"] + "\n## Template routing\n"},
        {"shared": inputs["shared"].replace("or an unreviewed delta", "or a change")},
        {"shared": inputs["shared"].replace("## Core delegation principles", "## Unknown")},
        {"codex": inputs["codex"] + "PASS advances; REVISE stays in-role"},
        {"shared": inputs["shared"].replace("# Shared Governance", "# Shared Governance\n" + "ж" * 4096)},
    ):
        result = project(**damaged)
        assert result.returncode == 2 and not result.stdout


def test_projection_reproduces_all_spans_and_refuses_drift(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    from production_installer import _render_claude_document

    command = [sys.executable, "-B", str(VALIDATOR), "--native-projection", _dispatcher()]

    def invoke(*args, **environment):
        return subprocess.run([*command, *args], capture_output=True, timeout=45,
                              env={**os.environ, **environment})

    first = invoke("--emit-projection")
    assert first.returncode == 0, first.stderr
    second = invoke("--emit-projection", CODEX_HOME=str(tmp_path), CLAUDE_CONFIG_DIR=str(tmp_path))
    assert second.returncode == 0 and first.stdout == second.stdout
    bundle = json.loads(first.stdout)
    docs = bundle["documents"]
    assert bundle["version"] == 4 and set(docs) == {"AGENTS.md", ".claude/CLAUDE.md"}
    assert "@AGENTS.md" not in docs[".claude/CLAUDE.md"]
    assert docs[".claude/CLAUDE.md"].count(bundle["inventory"]["shared"]["entry"]) == 1
    for name in docs:
        assert docs[name].count("REVISE stays in-role") == 1
        assert docs[name].count("Human review before `git push`") == 1
    procedures = {}
    for key, part in bundle["inventory"].items():
        source = (REPO_ROOT / part["source"]).read_text(encoding="utf-8").encode()
        offset = 0
        for span in part["spans"]:
            assert span["start"] == offset < span["end"]
            segment = source[offset:span["end"]].decode()
            assert segment.startswith(span["anchor"])
            if span["trigger"]:
                assert span["procedure"] == segment
                procedures[f"{key}:{span['trigger']}"] = source[offset:span["end"]]
                assert f"[{key}:{span['trigger']}]" in part["entry"]
            else:
                assert segment in part["entry"]
            offset = span["end"]
        assert offset == len(source)
    lookup = invoke("--procedure", "shared:commit, publication or PR delivery")
    assert lookup.returncode == 0 and b"Version 4" in lookup.stdout and b"## Template routing" not in lookup.stdout
    assert invoke("--procedure", "").returncode == 1

    saved = tmp_path / "candidate.json"
    saved.write_bytes(first.stdout)
    assert invoke("--check-projection", saved).returncode == 0

    def deliver(client, action, *extra):
        return invoke("--check-projection", saved, "--for-action", client, action, *extra)

    publication_key = "shared:commit, publication or PR delivery"
    # Freeze order by obligation, independently of the dispatcher's generated keys.
    anchors = {key + ":" + s["trigger"]: s["anchor"]
               for key, part in bundle["inventory"].items() for s in part["spans"] if s["trigger"]}
    source = (REPO_ROOT / "shared/AGENTS.shared.md").read_text(encoding="utf-8")
    engineering = source[source.index("## Engineering hygiene"):source.index("### Verification and decision discipline")]
    scope, repo = "### Scope and ownership discipline", "- **Repository orientation;"
    contract = "### Behavior and contract discipline"
    roles, assistance = "## Role index", "### Assistance and owner-equivalent execution"
    economy = "**Task-first dispatch economics"
    files, resources = "### Operational and environment safety", "- **Resource lifecycle hygiene:"
    tests, evidence = "- **Regression hygiene:", "- **Evidence-based completion:"
    bootstrap = "## Bootstrap "
    expected_routes = {
        "publication": (["- Report verified upstream history"], [bootstrap]),
        "review": (["- `quick-fix`:", tests, evidence], ["Hook authors must expect"]),
        "resume": (["- `quick-fix`:", "## Artifact persistence", resources], [bootstrap, "## Recovery rule"]),
        "engineering": (["## Engineering hygiene", scope, repo, contract], [bootstrap]),
        "diagnosis": ([repo, contract, evidence], [bootstrap]),
        "testing": ([tests, evidence], [bootstrap]),
        "cleanup": ([scope, "## Artifact persistence", files, resources], [bootstrap]),
        "dispatch": ([roles, "- `quick-fix`:", assistance, economy, "- Use needed stages only", resources],
                     ["## Default delegation entry point"]),
        "provider": (["- `quick-fix`:", assistance, economy], ["`$external-worker` and `$external-reviewer`"]),
        "project": ([repo, files, "### Repo-local concretization"], [bootstrap, "## Project bootstrap"]),
    }
    assert set(bundle["retrieval_only"]) == set(expected_routes) - {"publication", "review", "resume"}
    for client, routes in bundle["routes"].items():
        assert routes.keys() == expected_routes.keys()
        assert {key for keys in routes.values() for key in keys} == {
            key for key in procedures if key.startswith(("shared:", client + ":"))}
        for action, (shared, codex) in expected_routes.items():
            overlay = codex if client == "codex" else (["`externalProvider:"] if action == "provider" else [])
            assert [anchors[k] for k in routes[action]] == shared + overlay
        spans = [procedures[k] for k in routes["engineering"] if k.startswith("shared:")]
        assert b"".join(spans) == engineering.encode()
        for action in ("provider", "dispatch"):
            result = deliver(client, action, "--deliver-action", f"--{client}-budget", "65536")
            assert result.returncode == 0
            assert result.stdout == b"\n\n".join(procedures[k] for k in routes[action])
            for rule in (b"External-worker excludes review", b"no inferred fallback", b"file-based prompt"):
                assert rule in result.stdout
    refused = deliver("codex", "engineering", "--deliver-action")
    assert refused.returncode == 1 and not refused.stdout and b"exceeds budget" in refused.stderr
    for client in ("codex", "claude"):
        entry = docs["AGENTS.md" if client == "codex" else ".claude/CLAUDE.md"].encode()
        for action, count in (("publication", 1), ("review", 3), ("resume", 3)):
            response = deliver(client, action)
            assert response.returncode == 0, response.stderr
            keys = json.loads(response.stdout)
            assert keys == bundle["routes"][client][action]
            assert len([k for k in keys if k.startswith("shared:")]) == count
            assert len([k for k in keys if k.startswith("codex:")]) == (
                (2 if action == "resume" else 1) if client == "codex" else 0)
            assert (publication_key in keys) == (action == "publication")
            assert len(set(keys)) == len(keys)
            expected = b"\n\n".join(procedures[key] for key in keys)
            exact = len(entry) + len(expected)
            options = ("--deliver-action", f"--{client}-budget")
            complete = deliver(client, action, *options, str(exact))
            assert complete.returncode == 0 and complete.stdout == expected
            if action == "review":
                short = deliver(client, action, *options, str(exact - 1))
                assert short.returncode == 1 and not short.stdout and b"exceeds budget by 1 " in short.stderr
    selected = ("--procedure", publication_key)
    for rejected in (deliver("unknown", "review"), deliver("codex", "unknown"),
                     invoke("--for-action", "codex", "review"),
                     invoke("--check-projection", saved, "--deliver-action"),
                     invoke("--for-action", "codex", "review", "--deliver-action"),
                     deliver("claude", "publication", "--deliver-action", *selected),
                     deliver("codex", "unknown", "--deliver-action"),
                     deliver("codex", "resume", *selected),
                     deliver("codex", "publication", *selected, "--codex-budget", "16000")):
        assert rejected.returncode and not rejected.stdout
    for original, edit, hint in (
        (b"Version 4", b"Version 9", b"shared/AGENTS.shared.md"),
        (b"BEGIN ORCHESTRARIUM CODEX PACK", b"changed managed marker", b"AGENTS.md"),
    ):
        assert original in first.stdout
        saved.write_bytes(first.stdout.replace(original, edit, 1))
        result = invoke("--check-projection", saved)
        assert result.returncode == 1 and hint in result.stderr and not result.stdout
        refused = deliver("codex", "publication", *selected)
        assert refused.returncode and not refused.stdout
        refused = deliver("claude", "publication", "--deliver-action")
        assert refused.returncode == 1 and hint in refused.stderr and not refused.stdout
    saved.unlink()
    missing = deliver("claude", "publication", *selected)
    assert missing.returncode and not missing.stdout
    saved.write_bytes(first.stdout)
    assert deliver("claude", "publication", *selected).stdout == lookup.stdout

    directory = tmp_path / ".claude"
    directory.mkdir()
    adapter, layer = directory / "CLAUDE.md", directory / "AGENTS.md"
    adapter.write_bytes(b"private client\r\n@AGENTS.md\r```text\n@AGENTS.md\n```\n")
    layer.write_bytes(b"private shared\r\n`@AGENTS.md`\r\n")
    prior = {f: f.read_bytes() for f in (adapter, layer)}
    clean = len(docs[".claude/CLAUDE.md"].encode())

    def measured_bytes():
        result = invoke("--project", tmp_path, "--emit-projection")
        assert result.returncode == 0 and result.stdout == first.stdout
        assert b"private" not in result.stderr
        return int(result.stderr.split(b"Candidate claude: ")[1].split()[0])

    total = measured_bytes()
    assert total > clean
    # Preview can add both managed blocks. Delivery must observe them on disk,
    # even when requesting the only procedure by its individual key.
    def check_claude(accepted):
        for mode in (("--deliver-action",), selected):
            result = deliver("claude", "publication", *mode, "--project", tmp_path)
            assert result.returncode == (0 if accepted else 1)
            assert result.stdout == (lookup.stdout if accepted else b"")
            assert b"private" not in result.stderr

    check_claude(False)
    assert all(f.read_bytes() == old for f, old in prior.items())
    inventory = bundle["inventory"]
    adapter.write_bytes(_render_claude_document(
        prior[adapter].decode(), inventory["claude"]["entry"].removeprefix("@AGENTS.md\n"), claude=True).encode())
    check_claude(False)
    layer.write_bytes(_render_claude_document(
        prior[layer].decode(), inventory["shared"]["entry"], claude=False).encode())
    prior = {f: f.read_bytes() for f in (adapter, layer)}
    assert measured_bytes() == total
    check_claude(True)
    extra = tmp_path / "CLAUDE.md"
    extra.write_bytes(b"private project policy")
    check_claude(False)
    extra.unlink()
    for path in (adapter, layer):
        changed = prior[path].replace(b"MANAGED -->\n", b"MANAGED -->\nX", 1)
        assert changed != prior[path]
        path.write_bytes(changed)
        check_claude(False)
        assert path.read_bytes() == changed
        path.write_bytes(prior[path])
    included = deliver("claude", "publication", "--deliver-action", "--project", tmp_path,
                       "--claude-budget", str(total + len(lookup.stdout)))
    assert included.returncode == 0 and included.stdout == lookup.stdout
    assert b"private" not in included.stderr
    layer.write_bytes(prior[layer] + b"more\r\n")
    assert measured_bytes() == total + 6
    layer.write_bytes(prior[layer])
    refused = invoke("--project", tmp_path, "--emit-projection", "--claude-budget", str(total - 1))
    assert refused.returncode and not refused.stdout and b"exceeds budget" in refused.stderr
    assert b"private" not in refused.stderr
    assert all(f.read_bytes() == old for f, old in prior.items())
    adapter.write_bytes(prior[adapter] + b"@AGENTS.md\n")
    refused = invoke("--project", tmp_path, "--emit-projection")
    assert refused.returncode and not refused.stdout and b"private" not in refused.stderr
    adapter.write_bytes(prior[adapter])
    layer.unlink()
    check_claude(False)
    adapter.write_bytes(docs[".claude/CLAUDE.md"].encode())
    check_claude(True)
    adapter.unlink()

    # A successful proposal for a missing file is not a project delivery.
    for client, name in (("claude", ".claude/CLAUDE.md"), ("codex", "AGENTS.md")):
        path = tmp_path / name
        assert not path.exists()
        for entry in (None, b"  "):
            if entry is not None:
                path.write_bytes(entry)
            result = deliver(client, "publication", "--deliver-action", "--project", tmp_path)
            assert result.returncode == 1 and not result.stdout
        path.unlink()

    local = tmp_path / "AGENTS.md"
    local.write_bytes(b"# Private user instruction\nprivate\r\n")
    retained = invoke("--project", tmp_path, "--emit-projection")
    assert retained.returncode == 0 and retained.stdout == first.stdout
    assert local.read_bytes() == b"# Private user instruction\nprivate\r\n"
    for before in (b"# Shared Governance\nprivate", b"private" * 5000):
        local.write_bytes(before)
        result = invoke("--project", tmp_path, "--emit-projection")
        assert result.returncode == 1 and not result.stdout and local.read_bytes() == before
        assert b"Traceback" not in result.stderr and b"private" not in result.stderr


def test_codex_chain_checks_selected_files_without_exposing_text(tmp_path: Path) -> None:
    home = tmp_path / "home"
    project = tmp_path / "project"
    child = project / "packages" / "app"
    home.mkdir()
    child.mkdir(parents=True)
    command = [sys.executable, "-B", str(VALIDATOR), "--native-projection", _dispatcher(),
               "--project", project, "--codex-home", home, "--codex-cwd", child, "--emit-projection"]

    def check(*extra):
        result = subprocess.run([*command, *extra], capture_output=True, timeout=45)
        assert b"zyRULE7" not in result.stdout + result.stderr
        return result

    baseline = check()
    assert baseline.returncode == 0, baseline.stderr
    size = len(json.loads(baseline.stdout)["documents"]["AGENTS.md"].encode())
    (home / "AGENTS.md").write_bytes(b"zyRULE7" * 4800)
    (home / "AGENTS.override.md").write_bytes(b"\x1c")
    assert check().returncode == 0
    (home / "AGENTS.override.md").write_bytes(b" \t\n\xc2\xa0")
    over = check()
    assert over.returncode == 1 and not over.stdout and b"combined-instructions-over-budget" in over.stderr
    (home / "AGENTS.override.md").write_bytes(b"zyRULE7")
    (child.parent / "AGENTS.md").write_bytes("Я".encode())
    (child / "AGENTS.md").write_bytes(b"zyRULE7" * 4800)
    (child / "AGENTS.override.md").write_bytes(b"ok")
    exact = size + 7 + 2 + 2
    selected = check("--codex-budget", str(exact))
    assert selected.returncode == 0 and selected.stdout == baseline.stdout
    assert check("--codex-budget", str(exact - 1)).returncode == 1
    (child / "AGENTS.override.md").write_bytes(b"")
    assert check("--codex-budget", str(exact - 2)).returncode == 0
    for override in (b"", b" \n", b"zyRULE7"):
        (project / "AGENTS.override.md").write_bytes(override)
        hidden = check()
        assert hidden.returncode == 1 and not hidden.stdout
        assert b"project-override-hides-proposal" in hidden.stderr
    assert not (project / "AGENTS.md").exists()


def test_codex_delivery_checks_actual_managed_bytes_and_local_limits(tmp_path: Path) -> None:
    project, home = tmp_path / "project", tmp_path / "home"
    child = project / "nested"
    child.mkdir(parents=True)
    home.mkdir()
    command = [sys.executable, "-B", VALIDATOR, "--native-projection", _dispatcher()]
    reference = tmp_path / "reference.json"
    reference.write_bytes(subprocess.check_output([*command, "--emit-projection"]))
    bundle = json.loads(reference.read_bytes())
    entry = bundle["documents"]["AGENTS.md"].encode()
    target = project / "AGENTS.md"
    command.extend(["--project", project, "--codex-home", home, "--codex-cwd", child,
                    "--check-projection", reference, "--for-action", "codex", "publication"])

    def check(accepted=False, *extra, omit=None):
        key = bundle["routes"]["codex"]["publication"][0]
        args = command.copy()
        if omit:
            index = args.index(omit)
            del args[index:index + 2]
        for mode in (("--deliver-action",), ("--procedure", key)):
            result = subprocess.run([*args, *mode, *extra], capture_output=True, timeout=45)
            assert b"private fixture" not in result.stdout + result.stderr
            assert result.returncode == (0 if accepted else 1)
            assert bool(result.stdout) == accepted

    marker = project / ".git"
    marker.mkdir()
    check()

    changed = entry.replace(b"Shared Governance", b"Shared GovernancX", 1)
    assert changed != entry and len(changed) == len(entry)
    for content in (changed, b"private fixture", entry + entry):
        target.write_bytes(content)
        check()
        assert target.read_bytes() == content
    target.write_bytes(entry + b"\nprivate fixture\n")
    marker.rmdir()
    check()  # Without a marker, Codex starts at the nested working directory.
    index = command.index("--codex-cwd") + 1
    command[index] = project
    outer = tmp_path / ".git"
    outer.mkdir()
    check()  # A parent checkout can exhaust the budget before the entry.
    marker.mkdir()
    check(True)
    command[index] = child
    check(True)
    nested = child / ".git"
    nested.write_bytes(b"gitdir: private fixture")
    check()
    check(omit="--codex-cwd")
    nested.unlink()
    check(False, "--codex-budget", "65536")
    cfg = home / "config.toml"
    cfg.write_bytes(b"project_root_markers = []\n")
    check()
    check(omit="--codex-home")
    for value in ("1024", "false", '"private fixture"', "["):
        cfg.write_text(f"project_doc_max_bytes = {value}\n", encoding="utf-8")
        check()
    cfg.write_bytes(b'project_root_markers = [".git"]\nproject_doc_max_bytes = 65536\n')
    local = child / ".codex/config.toml"
    local.parent.mkdir()
    local.write_bytes(b'project_root_markers = ["private fixture"]\n')
    check()
    local.write_bytes(b"project_doc_max_bytes = 1024\n")
    check()
    local.unlink()
    check(True)
    extra = child / "NOTES.md"
    extra.write_bytes(b"private fixture" * 1024)
    for config in (local, cfg):
        config.write_bytes(b'project_doc_fallback_filenames = ["NOTES.md"]\n')
        check()  # No bounded instruction file in the working directory.
        preferred = child / "AGENTS.md"
        preferred.write_bytes(b"local instructions")
        check(True)
        preferred.unlink()
        config.write_bytes(b'project_doc_fallback_filenames = "private fixture"\n')
        check()
        config.write_bytes(b"project_doc_fallback_filenames = []\n")
        check(True)


def test_codex_refuses_linked_home_before_reading_its_settings(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import pytest

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import production_installer

    validator = load_module(VALIDATOR, "linked_home")
    home = tmp_path / "alias" / "home"
    home.mkdir(parents=True)
    args = SimpleNamespace(project=tmp_path, codex_home=home, codex_cwd=None,
                           for_action=["codex", "publication"], deliver_action=True, codex_budget=None)
    monkeypatch.setattr(production_installer, "_contains_reparse", lambda path: path == home)
    read = validator._project_preimages

    def checked(directory, documents):
        assert directory != home
        return read(directory, documents)

    monkeypatch.setattr(validator, "_project_preimages", checked)
    with pytest.raises(ValueError, match="ambiguous instruction directory"):
        validator._check_codex_chain(args, 1, report=False)


def test_automatic_delivery_blocks_before_handoff(tmp_path: Path, monkeypatch, capsysbinary) -> None:
    import hashlib
    import io

    binary = _dispatcher()
    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import provider_prompt

    validator = load_module(VALIDATOR, "automatic_spine")
    source = ["--native-projection", binary]
    data = subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"])
    reference = tmp_path / "reference.json"
    reference.write_bytes(data)
    command = [*source, "--check-projection", str(reference), "--for-action"]
    native = subprocess.run
    task = "$qa-engineer Read only. Не публиковать.".encode()
    calls = []
    damage = None

    def intercept(argv, **kwargs):
        if argv[1] == "check-codex-chain":
            assert b"private-" not in kwargs["input"]
            return native(argv, **kwargs)
        if argv[1] == "project-instructions":
            result = native(argv, **kwargs)
            if damage:
                body = json.loads(result.stdout)
                body["delivery"] = damage(body["delivery"])
                result.stdout = json.dumps(body).encode()
            return result
        raise AssertionError("unexpected subprocess during action delivery")

    def interrupted(client, argv, runner, *, prevalidated, **kwargs):
        control = prevalidated.control
        body = provider_prompt.prompt_bytes(control, external=True)
        calls.append((client, argv, body))
        raise KeyboardInterrupt

    monkeypatch.setattr(provider_prompt, "_launch_with_runner", interrupted)

    project = tmp_path / "project"
    child = project / "nested"
    child.mkdir(parents=True)
    (project / ".claude").mkdir()
    (project / ".git").mkdir()
    for path, document in json.loads(data)["documents"].items():
        (project / path).write_bytes(document.encode())

    home = tmp_path / "home"
    home.mkdir()
    scoped = ["--project", str(project), "--codex-cwd", str(child), "--codex-home", str(home)]
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.chdir(child)
    project_only = scoped[:2]

    monkeypatch.setattr(subprocess, "run", intercept)
    for client in ("codex", "claude"):
        receipt = tmp_path / (client + ".receipt")
        options = ["--launch-action", "test", "--terminal-receipt", str(receipt)]
        request = [*command, client, "publication"]
        expected = native([sys.executable, "-B", VALIDATOR, *request, "--deliver-action"],
                          capture_output=True, check=True).stdout
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
        # A source-only comparison does not attest to the client's entry.
        assert validator.main([*request, *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls and not receipt.exists()
        request = [*(scoped if client == "codex" else project_only), *request]
        # Small source routes fit the budget. That must never admit a provider launch.
        assert validator.main([*request[:-1], "project", *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls and not receipt.exists()
        if client == "claude":
            expected = (project / ".claude/CLAUDE.md").read_bytes() + b"\n\n" + expected
            assert validator.main([*request, "--claude-budget", str(len(expected) - 1), *options]) == 1
            assert sys.stdin.buffer.tell() == 0 and not calls and not receipt.exists()
            extra = child / "CLAUDE.md"
            extra.write_bytes(b"private fixture")
            assert validator.main([*request, *options]) == 1
            assert sys.stdin.buffer.tell() == 0 and not calls and not receipt.exists()
            extra.unlink()
        assert validator.main([*request, *options]) == 130
        actual, argv, body = calls.pop()
        assert actual == client and argv == options[1:]
        result = provider_prompt.parse_provider_result(receipt.read_text(encoding="utf-8"))
        assert result["provider"] == client and result["exitCode"] == 130 and result["cancelled"]
        assert result["cleanupStatus"] == "complete" and not result["authorizing"]
        assert result["status"] == "blocked" and not result["resultText"]
        options[-1] = str(tmp_path / "unused.receipt")
        assert body == expected + b"\n\n" + task and task.decode() not in argv
        # The wrapper snapshot is not yet the bytes received by the client.
        framed = provider_prompt.assemble_external_prompt(body)
        check = [*request, "--check-launch-input"]
        capsysbinary.readouterr()
        for observed, status in ((body, 1), (framed, 0), (framed + b"\n", 1)):
            monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
            digest = hashlib.sha256(observed).hexdigest()
            assert validator.main([*check, digest]) == status
            out, err = capsysbinary.readouterr()
            assert not out and task not in err and digest.encode() not in err
            assert not calls and not Path(options[-1]).exists()
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
        assert validator.main([*request[:-1], "project", "--check-launch-input", digest]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
        for flag in ("--prompt-file", "-PromptFile", "--sdk-review-binding", "--sdk-task-binding"):
            monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
            assert validator.main([*request, *options, flag, "other"]) == 1
            assert not calls

    for flags in ([], ["-p", "--input-format", "stream-json", "--input-format", "text"]):
        profile = ["--", "--model", "opus", "--effort", "high", *flags]
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
        assert validator.main([*project_only, *command, "claude", "publication", *options, *profile]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
        assert provider_prompt.launch("claude", [*options[1:], *profile], stdin_snapshot=task) == 1
        assert not calls
    request = [*scoped, *command, "codex", "publication"]
    for damage in (lambda keys: keys[:1], lambda keys: keys[::-1], lambda keys: keys * 2):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
        assert validator.main([*request, *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
    damage = None
    for action in ("review", "resume"):
        assert validator.main([*scoped, *command, "codex", action, *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
        # A diagnostic size override cannot qualify a real managed launch.
        assert validator.main([*scoped, *command, "codex", action, "--codex-budget", "65536", *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
    stale = json.loads(data)
    stale["routes"]["codex"]["publication"].pop()
    changed = (json.dumps(stale, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    scope = json.loads(data)
    scope["retrieval_only"].remove("provider")
    widened = (json.dumps(scope, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    for fixture in (changed, widened, None):
        if fixture:
            reference.write_bytes(fixture)
        else:
            reference.unlink()
        assert validator.main([*request, *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls and not Path(options[-1]).exists()

    class RevokedInput(io.BytesIO):
        def read(self, size):
            reference.unlink()
            return super().read(size)

    # A successful preflight before a blocking read cannot qualify stale
    # procedures for either transport.
    for args, payload, code in (
        ([*request, *options], task, 1),
        ([*command, "claude", "publication", "--prompt-hook"], b'{"hook_event_name":"UserPromptSubmit"}', 2),
    ):
        reference.write_bytes(data)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(RevokedInput(payload)))
        capsysbinary.readouterr()
        assert validator.main(args) == code
        assert not reference.exists() and not calls and not capsysbinary.readouterr().out

    reference.write_bytes(data)
    request = [*command, "codex", "publication"]
    for cwd, actual in ((tmp_path, home), (project, home), (child, tmp_path)):
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("CODEX_HOME", str(actual))
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(task)))
        assert validator.main([*scoped, *request, *options]) == 1
        assert sys.stdin.buffer.tell() == 0 and not calls
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.chdir(child)

    class NewRoot(io.BytesIO):
        def read(self, size):
            (child / ".git").mkdir()
            return super().read(size)

    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(NewRoot(task)))
    capsysbinary.readouterr()
    assert validator.main([*scoped, *request, *options]) == 1
    assert not calls and not capsysbinary.readouterr().out
    (child / ".git").rmdir()  # Created during the blocking read above.

    class ReplacedLayer(io.BytesIO):
        def read(self, size):
            layer.write_bytes(b"X" + layer.read_bytes()[1:])
            return super().read(size)

    # Start a real binding before replacing a layer during the submit read.
    run = tmp_path / "hook-run"
    run.mkdir()
    hook_scope = ["--project", str(project), "--hook-run-dir", str(run),
                  *command, "claude", "publication"]
    session = dict(session_id="test-run", cwd=str(child))
    startup = json.dumps(dict(session, hook_event_name="SessionStart", source="startup")).encode()
    interrupted = tmp_path / "interrupted"
    interrupted.mkdir()
    scope = [str(interrupted) if value == str(run) else value for value in hook_scope]
    original = validator._prompt_hook

    def stop_after_binding(*args):
        original(*args)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(validator, "_prompt_hook", stop_after_binding)
        patch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(startup)))
        assert validator.main([*scope, "--session-start-hook"]) == 2
    assert (interrupted / "orche-start.sha256").stat().st_size == 64
    submit = json.dumps(dict(session, hook_event_name="UserPromptSubmit")).encode()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(submit)))
    capsysbinary.readouterr()
    assert validator.main([*scope, "--prompt-hook"]) == 2
    assert not capsysbinary.readouterr().out

    # An existing marker can return access denied instead of file exists.
    # Failure to create the restart record must not leave a usable binding,
    # even if the same session retries and the original bytes are restored.
    failed = tmp_path / "no-space"
    failed.mkdir()
    scope = [str(failed) if value == str(run) else value for value in hook_scope]
    marker = failed / "orche-start.sha256"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(startup)))
    assert validator.main([*scope, "--session-start-hook"]) == 0
    saved = marker.read_bytes()
    original_open = Path.open

    def no_space(path, *args, **kwargs):
        if path == marker and args == ("xb",):
            raise PermissionError("existing marker cannot be opened for writing")
        if path == failed / "orche-restarted":
            raise OSError("no space for a new file")
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", no_space)
        patch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(startup)))
        assert validator.main([*scope, "--session-start-hook"]) == 2
    for restore in (False, True):
        if restore:
            marker.write_bytes(saved)
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(submit)))
        capsysbinary.readouterr()
        assert validator.main([*scope, "--prompt-hook"]) == 2
        assert not capsysbinary.readouterr().out

    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(startup)))
    assert validator.main([*hook_scope, "--session-start-hook"]) == 0
    for layer, args, payload, code in (
        (child / "AGENTS.override.md", [*scoped[2:], *request, *options], task, 1),
        (home / "config.toml", [*scoped[2:], *request, *options], task, 1),
        (project / ".claude/CLAUDE.md", [*hook_scope[2:], "--prompt-hook"],
         json.dumps(dict(session, hook_event_name="UserPromptSubmit")).encode(), 2),
    ):
        if not layer.exists():
            layer.write_bytes(b"private-A = 1" if layer.name == "config.toml" else b"private-A")
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(ReplacedLayer(payload)))
        capsysbinary.readouterr()
        assert validator.main(["--project", str(project), *args]) == code
        output = capsysbinary.readouterr()
        assert layer.read_bytes().startswith(b"X") and not calls
        assert not output.out and b"private-" not in output.err
    assert not (tmp_path / "unused.receipt").exists()


@pytest.mark.parametrize("client", ["codex", "claude"])
def test_managed_delivery_rechecks_after_capture(tmp_path, monkeypatch, capsysbinary, client):
    import io

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import provider_prompt as owner

    validator = load_module(VALIDATOR, "spine_capture")
    source = ["--native-projection", _dispatcher()]
    data = subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"])
    reference = tmp_path / "reference.json"
    reference.write_bytes(data)
    project, home = tmp_path / "project", tmp_path / "home"
    home.mkdir()
    (project / ".claude").mkdir(parents=True)
    (project / ".git").mkdir()
    for path, text in json.loads(data)["documents"].items():
        (project / path).write_bytes(text.encode())
    monkeypatch.chdir(project)
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setenv(client.upper() + "_PROMPTS_DIR", str(tmp_path / "captures"))
    scope = ["--codex-home", str(home), "--codex-cwd", str(project)] if client == "codex" else []
    args = [*source, "--project", str(project), *scope, "--check-projection", str(reference),
            "--for-action", client, "publication", "--launch-action", "test", "--terminal-receipt"]
    executable = Path(sys.executable).resolve()
    monkeypatch.setattr(owner, "resolve_provider_command", lambda _: owner.ResolvedProviderCommand(
        (str(executable), "--version"), executable, "explicit-absolute-binding"))
    monkeypatch.setattr(owner, "resolve_provider_auth_configuration", lambda _: owner.ProviderAuthConfiguration(
        "codex-api-key" if client == "codex" else "claude-bedrock", {}, (), "environment-exact"))
    monkeypatch.setattr(owner, "require_codex_hook_trust", lambda *a, **kw: 0)
    initialize = owner.RunCaptureLifecycle.initialize
    started = []

    def change_during_setup(lifecycle, body):
        initialize(lifecycle, body)
        reference.unlink()

    def intercept(*a, **kw):
        started.append((client, a[3].get("PYTHONDONTWRITEBYTECODE")))
        raise KeyboardInterrupt

    monkeypatch.setattr(owner, "run_provider_process", intercept)
    monkeypatch.setattr(owner.RunCaptureLifecycle, "initialize", change_during_setup)
    receipt = tmp_path / "blocked.receipt"
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"private task")))
    capsysbinary.readouterr()
    code = validator.main([*args, str(receipt)])
    assert not reference.exists() and not started
    output = capsysbinary.readouterr()
    assert code == 1 and output.out == receipt.read_bytes() and b"private task" not in output.out + output.err
    result = owner.parse_provider_result(output.out.decode())
    assert result["status"] == "blocked" and not result["authorizing"] and result["cleanupStatus"] == "complete"
    assert b"E_EXTERNAL_PROVIDER_OUTPUT_SCAN_UNAVAILABLE" not in output.out
    reference.write_bytes(data)
    monkeypatch.setattr(owner.RunCaptureLifecycle, "initialize", initialize)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"private task")))
    assert validator.main([*args, str(tmp_path / "fresh.receipt")]) == 130
    assert started == [(client, "1")]


@pytest.mark.skipif(os.name != "nt", reason="native Windows launch")
def test_managed_claude_operator_scope_is_exact_and_per_call(tmp_path, monkeypatch, capsysbinary):
    import hashlib
    import io
    from dataclasses import replace

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import provider_prompt as owner

    validator = load_module(VALIDATOR, "spine_operator")
    source = ["--native-projection", _dispatcher()]
    data = subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"])
    reference = tmp_path / "reference.json"
    reference.write_bytes(data)
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    (project / ".git").mkdir()
    for path, text in json.loads(data)["documents"].items():
        (project / path).write_bytes(text.encode())
    monkeypatch.chdir(project)
    monkeypatch.setenv("CLAUDE_PROMPTS_DIR", str(tmp_path / "captures"))
    executable = Path(sys.executable).resolve()
    monkeypatch.setattr(owner, "resolve_provider_command", lambda _: owner.ResolvedProviderCommand(
        (str(executable),), executable, "explicit-absolute-binding"))
    monkeypatch.setattr(owner, "resolve_provider_auth_configuration", lambda _: owner.ProviderAuthConfiguration(
        "claude-bedrock", {}, (), "environment-exact"))
    flags = ["-p", "--output-format", "text", "--tools", "", "--model", "sonnet", "--effort", "high"]
    parser = owner.accept_windows_parser_contract(
        family="msvcrt-v1", domain="wide-utf16-v1", codec="msvcrt-v1",
        basis="inert test image", origin="accepted-operator")
    image = owner.ExecutableBindingV1(str(executable), executable.stat().st_size,
                                      hashlib.sha256(executable.read_bytes()).hexdigest())
    checks, started = [], []
    scope = owner.ClaudeWindowsLaunch(parser, image, (*flags, "--setting-sources", "user"),
                                      lambda: checks.append(True))

    def intercept(*a, **kw):
        started.append((tuple(a[2]), kw["expected_executable_binding"], a[5]))
        raise KeyboardInterrupt

    monkeypatch.setattr(owner, "run_provider_process", intercept)

    def invoke(label, binding):
        receipt = tmp_path / (label + ".receipt")
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"synthetic task")))
        capsysbinary.readouterr()
        code = validator.main([*source, "--project", str(project), "--check-projection", str(reference),
                               "--for-action", "claude", "resume", "--launch-action", "test",
                               "--terminal-receipt", str(receipt), "--", *flags], claude_windows=binding)
        output = capsysbinary.readouterr()
        if label == "unreadable":
            assert not receipt.exists() and not output.out and b"private settings" not in output.err
        elif code != 130:
            assert code == 1 and receipt.read_bytes() == output.out
            result = owner.parse_provider_result(output.out.decode())
            assert result["status"] == "blocked" and not result["authorizing"]
            reason = {
                "other-image": "E_PSV1_EXECUTABLE_UNRESOLVED",
                "other-profile": "E_EXTERNAL_LAUNCH_FLAGS_UNSAFE",
                "unsealed": "E_PSV1_ARGV_ATTESTATION",
                "late-change": "E_EXTERNAL_PROMPT_INVALID",
                "ordinary": "E_PSV1_ARGV_CODEC_UNSUPPORTED",
            }[label]
            assert result["note"] == result["primaryOutcome"]["note"] == reason
            assert result["token"] == "UNVERIFIED:" + reason
        return code

    def unreadable():
        raise RuntimeError("private settings")

    assert invoke("unreadable", replace(scope, recheck_settings=unreadable)) == 1
    assert invoke("other-image", replace(scope, executable=replace(image, sha256="0" * 64))) == 1
    assert invoke("other-profile", replace(scope, arguments=tuple(flags))) == 1
    unsealed = replace(parser, _seal=object())
    assert invoke("unsealed", replace(scope, parser=unsealed)) == 1

    def changed_settings():
        if checks:
            raise ValueError("settings changed after input")
        checks.append(True)

    checks.clear()
    assert invoke("late-change", replace(scope, recheck_settings=changed_settings)) == 1
    assert not started
    checks.clear()
    assert invoke("bound", scope) == 130
    assert len(checks) >= 2 and len(started) == 1
    assert started[0][:2] == (scope.arguments, image)
    assert started[0][2].count(b"synthetic task") == 1
    assert invoke("ordinary", None) == 1
    assert len(started) == 1


def test_rule_profile_extends_only_selected_routes_and_pins_switches(tmp_path, monkeypatch, capsysbinary):
    import io

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    validator = load_module(VALIDATOR, "rule_profile")
    source = ["--native-projection", _dispatcher()]
    path, reference = tmp_path / "input.json", tmp_path / "reviewed.json"
    options = ["--rule-profile", str(path)]
    checked = ["--check-projection", str(reference), "--for-action", "claude", "review"]

    def invoke(*args, status=0):
        assert validator.main([*source, *args]) == status
        output = capsysbinary.readouterr().out
        assert not status or not output
        return output

    switch = dict(id="detail", selected="short", choices=[
        dict(id="short", text="One line."), dict(id="full", text="All details.")])
    tests = dict(id="tests", selected="yes", choices=[dict(id="yes", text="List tests.")])
    attached = dict(id="user.summary", title="Итог", enabled=True, text="Report.",
                    scope=dict(kind="procedure", id="shared.regression"), options=[switch, tests])
    local = dict(id="user.note", title="Note", enabled=True, text="Local note.", options=[],
                 scope=dict(kind="routes", clients=["claude"], actions=["review"]))
    profile = dict(version=1, rules=[attached, local])

    def save():
        path.write_text(json.dumps(profile), encoding="utf-8")

    save()
    base = json.loads(invoke("--emit-projection"))
    preview = json.loads(invoke(*options, "--list-rules"))
    data = invoke(*options, "--emit-projection")
    bundle = json.loads(data)
    reference.write_bytes(data)
    assert bundle["version"] == 5 and bundle["documents"] == base["documents"]
    assert preview == {k: bundle[k] for k in ("rule_catalog", "routes", "retrieval_only")}
    catalog = preview["rule_catalog"]
    assert catalog["profile"] == profile and len(catalog["required"]) == 23
    assert preview["retrieval_only"] == base["retrieval_only"]
    for client, routes in base["routes"].items():
        for action, keys in routes.items():
            expected = keys.copy()
            if catalog["required"]["shared.regression"] in keys:
                expected.append("user.summary")
            if (client, action) == ("claude", "review"):
                expected.append("user.note")
            assert bundle["routes"][client][action] == expected
    body = invoke(*options, *checked, "--deliver-action")
    assert body.endswith(b"\n\nReport.\nOne line.\nList tests.\n\nLocal note.") and b"All details." not in body
    total = len(bundle["documents"][".claude/CLAUDE.md"].encode()) + len(body)
    invoke(*options, *checked, "--deliver-action", "--claude-budget", str(total - 1), status=1)
    invoke(*checked, "--deliver-action", status=1)
    # Inactive text is reviewed too, even when the delivered bytes would be identical.
    switch["choices"][1]["text"] = "Changed while inactive."
    save()
    invoke(*options, *checked, "--deliver-action", status=1)
    switch["choices"][1]["text"] = "All details."
    switch["selected"], tests["selected"], local["enabled"] = "full", None, False
    save()
    invoke(*options, *checked, "--deliver-action", status=1)
    reference.write_bytes(invoke(*options, "--emit-projection"))
    assert invoke(*options, *checked, "--procedure", "user.summary") == b"Report.\nAll details."
    invoke(*options, *checked, "--procedure", "user.note", status=1)
    invoke(*options, *checked[:-2], "codex", "dispatch", "--procedure", "user.summary", status=1)

    # A replacement profile and matching new reference during the task read
    # cannot change the selection under an already admitted launch.
    import provider_prompt
    monkeypatch.setattr(provider_prompt, "launch", lambda *a, **k: pytest.fail("unexpected client"))
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude/CLAUDE.md").write_bytes(bundle["documents"][".claude/CLAUDE.md"].encode())
    monkeypatch.chdir(project)
    receipt = tmp_path / "result"
    launch = [*options, *checked, "--project", str(project), "--launch-action", "test",
              "--terminal-receipt", str(receipt)]
    previous = reference.read_bytes()
    reference.write_bytes(data)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"private task")))
    invoke(*launch, status=1)
    assert sys.stdin.buffer.tell() == 0 and not receipt.exists()
    reference.write_bytes(previous)

    class Replace(io.BytesIO):
        def read(self, limit):
            switch["selected"], tests["selected"], local["enabled"] = "short", "yes", True
            save()
            reference.write_bytes(data)
            return super().read(limit)

    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(Replace(b"private task")))
    invoke(*launch, status=1)
    assert sys.stdin.buffer.tell() and not receipt.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows native metadata")
@pytest.mark.parametrize("case, attributes, tag", [
    ("profile", 0x1020, 0), ("profile", 0x400020, 0), ("profile", 0x80420, 0x9000601A),
    ("install", 0x1020, 0), ("launch", 0x400020, 0), ("settings", 0x80420, 0x9000601A),
    ("document", 0x1020, 0), ("receipt", 0x400020, 0),
])
def test_remote_rule_inputs_refused_before_data_open(tmp_path, monkeypatch, case, attributes, tag):
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import production_installer as installer

    validator = load_module(VALIDATOR, "remote_rule_input")
    from installation import ownership

    path = tmp_path / (ownership.RECEIPT_NAME if case == "receipt" else "input.json")
    path.write_bytes(b'{"version":1,"rules":[]}')
    node = installer._WindowsBoundNode
    enter, ordinary_open = node.__enter__, Path.open
    inspected = []

    def guarded_open(candidate, *args, **kwargs):
        assert candidate != path, "opened unverified input by name"
        return ordinary_open(candidate, *args, **kwargs)

    def inspect(bound):
        if bound.path == path:
            assert bound.purpose == "readonly-metadata", "data handle opened before refusal"
            inspected.append(bound.path)
        return enter(bound)

    monkeypatch.setattr(node, "__enter__", inspect)
    monkeypatch.setattr(node, "attribute_tag_from_handle", staticmethod(lambda _: (attributes, tag)))
    monkeypatch.setattr(Path, "open", guarded_open)
    if case == "profile":
        with pytest.raises(ValueError):
            validator._rule_profile(path)
    elif case == "document":
        with pytest.raises(ValueError):
            validator._project_preimages(tmp_path, {path.name: ""})
    elif case == "receipt":
        with pytest.raises(ValueError):
            validator._staged_receipts(tmp_path, tmp_path, "", "")
    elif case == "install":
        with pytest.raises(ValueError):
            validator.staged_install_documents(REPO_ROOT, Path(_dispatcher()), path)
    elif case == "settings":
        run = tmp_path / "run"
        run.mkdir()
        monkeypatch.setattr(validator, "_hook_directory", lambda _: (run, None))
        with pytest.raises(ValueError):
            validator._check_hook_settings(SimpleNamespace(check_hook_settings=path, project=run))
    else:
        assert validator.main(["--native-projection", _dispatcher(), "--check-projection", str(path)]) == 1
    assert inspected == [path]


def test_invalid_rule_profiles_never_release_text(tmp_path, monkeypatch, capsysbinary):
    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    validator = load_module(VALIDATOR, "invalid_profiles")
    path = tmp_path / "profile.json"
    args = ["--native-projection", _dispatcher(), "--rule-profile", str(path)]
    choice = dict(id="on", text="Show observations.")
    setting = dict(id="details", selected=None, choices=[choice])
    scope = dict(kind="routes", clients=["codex"], actions=["testing"])
    rule = dict(id="user.check", title="Check", scope=scope, enabled=False, text="Report.", options=[setting])
    for edits in (
        dict(id="shared.regression"), dict(enabled="false"), dict(text="$lead"), dict(allow=True),
        dict(scope=dict(kind="procedure", id="user.check")), dict(scope=scope | dict(actions=["missing"])),
        dict(scope=scope | dict(clients=[])), dict(scope=scope | dict(clients=["codex", "codex"])),
        dict(options=[setting, setting]), dict(options=[setting | dict(selected="maybe")]),
        dict(options=[setting | dict(choices=[choice, choice])]), dict(options=[dict(id="x", choices=[choice])]),
    ):
        path.write_text(json.dumps(dict(version=1, rules=[rule | edits])))
        assert validator.main([*args, "--emit-projection"]) == 1 and not capsysbinary.readouterr().out
    for raw in ('{"version":1,"rules":[],"rules":[]}', json.dumps(dict(version=1, rules=[rule, rule])),
                '{"version":1,"rules":[]}'.ljust(1_048_577) + "trailing"):
        path.write_text(raw)
        assert validator.main([*args, "--list-rules"]) == 1 and not capsysbinary.readouterr().out


def test_staged_install_requires_current_reference_and_empty_scope(tmp_path, monkeypatch):
    import hashlib

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import production_installer as installer

    dispatcher = Path(_dispatcher())
    validator = load_module(VALIDATOR, "install_projection")
    home = tmp_path / "home"
    home.mkdir()
    codex = home / ".codex"
    project = tmp_path / "project"
    project.mkdir()
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(home))
    monkeypatch.setenv("CODEX_HOME", str(codex))
    reference = tmp_path / "reference.json"
    reference.write_bytes(subprocess.check_output(
        [sys.executable, "-B", VALIDATOR, "--native-projection", dispatcher, "--emit-projection"]))
    root = VALIDATOR.parent.parent
    pair = validator.staged_install_documents(root, dispatcher, reference)
    assert hashlib.sha256(pair[0].encode()).hexdigest() in pair[1]
    reference.write_bytes(reference.read_bytes() + b" ")
    with pytest.raises(ValueError, match="stale staged"):
        validator.staged_install_documents(root, dispatcher, reference)
    codex.mkdir()
    # A normal direct installation may ignore a blank override. Staged
    # source admission forbids even a zero-byte sibling on either layer.
    for folder in (codex, project):
        override = folder / "AGENTS.override.md"
        override.touch()
        with pytest.raises(ValueError, match="overrides"):
            installer._check_staged_codex_scope(codex, project)
        override.unlink()
    args = ["--staged-codex-instructions", str(dispatcher), str(reference)]
    assert installer.install("codex", ["--global", *args, "--no-hypothesis-hook"]) == 2
    assert installer.install("claude", ["--global", *args]) == 2
    original = codex / "AGENTS.md"
    original.write_bytes(b"Existing profile.\n")
    with monkeypatch.context() as patch:
        load = installer._load_module_from_path

        def no_install(name, path):
            if path.name == "validate-agents-spine.py":
                pytest.fail("existing profiles must be refused before running the dispatcher")
            return load(name, path)

        patch.setattr(installer, "_load_module_from_path", no_install)
        assert installer.install("codex", ["--global", *args]) != 0
        existing = project / "AGENTS.md"
        existing.write_bytes(b"Project rules.\n")
        assert installer.install("codex", ["--target", str(project), "--allow-unsafe-target", *args]) != 0
        assert existing.read_bytes() == b"Project rules.\n"
    assert original.read_bytes() == b"Existing profile.\n"


def test_managed_stages_bind_the_task_to_the_reviewed_route(tmp_path, monkeypatch, capsysbinary):
    import io

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    import provider_prompt

    validator = load_module(VALIDATOR, "managed_stages")
    source = ["--native-projection", _dispatcher()]
    data = subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"])
    reference = tmp_path / "reference.json"
    reference.write_bytes(data)
    bundle = json.loads(data)
    project = tmp_path / "project"
    project.mkdir()
    (project / ".git").mkdir()
    (project / "AGENTS.md").write_bytes(bundle["documents"]["AGENTS.md"].encode())
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("CODEX_HOME", str(home))
    calls = []

    def launch(provider, argv, **kwargs):
        assert provider == "codex" and "task" not in argv
        assert kwargs["stdin_snapshot"] == b"task"
        assert kwargs["codex_stages"].recheck is kwargs["recheck_snapshot"]
        expected = [project / "AGENTS.md"]
        if (home / "AGENTS.md").exists():
            expected.insert(0, home / "AGENTS.md")
        assert kwargs["codex_stages"].sources == tuple(expected)
        calls.append(kwargs["codex_stages"].frames)
        return 130

    monkeypatch.setattr(provider_prompt, "launch", launch)
    frames = []
    wire_sizes = []

    class Peer(io.BytesIO):
        def readline(self, size):
            line = capsysbinary.readouterr().out
            assert line and len(line) + 1 == size
            wire_sizes.append(len(line))
            frames.append(json.loads(line))
            return line

    def exchange(action, tail, *options):
        frames.clear()
        wire_sizes.clear()
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(Peer(tail)))
        return validator.main([*source, "--check-projection", str(reference),
                               "--project", str(project), "--codex-home", str(home),
                               "--for-action", "codex", action, "--staged-launch", *options,
                               "--launch-action", "test", "--terminal-receipt", str(tmp_path / "receipt")])

    for action in ("review", "resume"):
        assert exchange(action, b'{"task":"task"}') == 130
        assert [f["key"] for f in frames] == bundle["routes"]["codex"][action]
        assert calls.pop() == tuple(f["codex_text"] for f in frames)
        entry_size = (project / "AGENTS.md").stat().st_size
        task = b'{"task":"task"}'
        peak = entry_size + max(wire_sizes)
        total = entry_size + sum(wire_sizes) + len(task)
        assert exchange(action, task, "--codex-budget", str(peak - 1)) == 1
        assert not frames and not calls
        with monkeypatch.context() as limits:
            limits.setattr(provider_prompt, "PROMPT_SNAPSHOT_MAX_BYTES", total)
            assert exchange(action, task, "--codex-budget", str(peak)) == 130
            assert calls.pop() == tuple(f["codex_text"] for f in frames)
            limits.setattr(provider_prompt, "PROMPT_SNAPSHOT_MAX_BYTES", total - 1)
            assert exchange(action, task) == 1
            assert not calls
            limits.setattr(provider_prompt, "PROMPT_SNAPSHOT_MAX_BYTES", total - len(task))
            assert exchange(action, task) == 1
            assert not frames and not calls
    import hashlib

    local = home / "AGENTS.md"
    local.write_bytes(b"Local review guard.\r\n")
    pin = hashlib.sha256(local.read_bytes()).hexdigest()
    task = b'{"task":"task"}'
    assert exchange("review", task) == 1
    assert not frames and not calls
    assert exchange("review", task, "--codex-global-sha256", pin) == 130
    assert calls.pop() == tuple(f["codex_text"] for f in frames)
    override = home / "AGENTS.override.md"
    override.write_bytes(local.read_bytes())
    assert exchange("review", task, "--codex-global-sha256", pin) == 1
    assert not frames and not calls
    override.unlink()
    # A separator-only base is a source to Codex even though str.strip removes it.
    local.write_bytes(bytes([28]))
    assert exchange("resume", task) == 1
    assert not frames and not calls
    separator_pin = hashlib.sha256(local.read_bytes()).hexdigest()
    assert exchange("resume", task, "--codex-global-sha256", separator_pin) == 130
    assert calls.pop() == tuple(f["codex_text"] for f in frames)
    local.write_bytes(b"Local review guard.\n")
    assert exchange("review", task, "--codex-global-sha256", pin) == 1
    assert not frames and not calls
    local.unlink()
    assert exchange("review", task, "--codex-global-sha256", pin) == 1
    assert not frames and not calls
    for body in (b"", b'{"task":"x","task":"task"}', b'{"task":"task"}{}'):
        assert exchange("review", body) == 1
        assert not calls
    for action in ("project", "publication"):
        with pytest.raises(SystemExit):
            exchange(action, b'{"task":"task"}')
        assert not frames and not calls

    # A dedicated managed profile carries the entry once, ahead of its
    # project binding. A pin alone cannot turn a changed pair into policy.
    original = project / "AGENTS.md"
    base, notice = validator._staged_codex_pair(bundle)
    local.write_bytes(base.encode())
    original.write_bytes(notice.encode())
    pin = hashlib.sha256(local.read_bytes()).hexdigest()
    from installation import ownership, configuration
    from production_installer import _claude_document_context

    def record(scope, key, text):
        digest = configuration.block_digest(text, "codex", _claude_document_context)
        claim = dict(kind="block", blockKind="codex", sha256=digest)
        handlers = [dict(event=event, marker="sample", context={}, handler=dict(type="command", command="sample"))
                    for event in ("SessionStart", "UserPromptSubmit", "Stop")]
        hooks = dict(kind="hooks", agentAdded=False, handlers=handlers)
        return ownership.encode_record({}, "codex", scope, configs={key: claim, ".codex/hooks.json": hooks})

    global_receipt = home / ownership.RECEIPT_NAME
    project_receipt = project / ".codex" / ownership.RECEIPT_NAME
    project_receipt.parent.mkdir()
    project_receipt.write_bytes(record("project", "AGENTS.md", notice))
    assert exchange("review", task, "--codex-global-sha256", pin) == 1
    assert not frames and not calls
    global_receipt.write_bytes(record("global", ".codex/AGENTS.md", base))
    for invalid in (global_receipt.read_bytes(), record("project", "AGENTS.md", base)):
        project_receipt.write_bytes(invalid)
        assert exchange("resume", task, "--codex-global-sha256", pin) == 1
        assert not frames and not calls
    project_receipt.write_bytes(record("project", "AGENTS.md", notice))

    original_read = Peer.readline

    def swap_receipt(self, size):
        echo = original_read(self, size)
        replacement = tmp_path / "replacement"
        replacement.write_bytes(project_receipt.read_bytes())
        replacement.replace(project_receipt)
        return echo

    with monkeypatch.context() as peer:
        peer.setattr(Peer, "readline", swap_receipt)
        assert exchange("review", task, "--codex-global-sha256", pin) == 1
        assert len(frames) == 1 and not calls

    for action in ("review", "resume"):
        assert exchange(action, task, "--codex-global-sha256", pin) == 130
        assert calls.pop() == tuple(f["codex_text"] for f in frames)
        size = len(base.encode()) + len(notice.encode()) + max(wire_sizes)
        assert size <= 32768
        assert exchange(action, task, "--codex-global-sha256", pin, "--codex-budget", str(size - 1)) == 1
        assert not calls and not frames
    assert exchange("review", task) == 1
    assert not calls and not frames
    local.write_bytes(base.replace("Stop", "Skip", 1).encode())
    changed = hashlib.sha256(local.read_bytes()).hexdigest()
    assert changed != pin
    assert exchange("review", task, "--codex-global-sha256", changed) == 1
    assert not calls and not frames
    local.unlink()
    assert exchange("resume", task) == 1
    assert not calls and not frames
    original.write_bytes(bundle["documents"]["AGENTS.md"].encode())

    # Losing the final acknowledgement cannot release a task. A new
    # exchange must reject even a byte-exact echo of an earlier challenge.
    old_frames = []
    def interrupted(self, size):
        line = capsysbinary.readouterr().out
        old_frames.append(line)
        return line if len(old_frames) < 4 else b""

    with monkeypatch.context() as peer:
        peer.setattr(Peer, "readline", interrupted)
        assert exchange("review", task) == 1
        assert len(old_frames) == 4 and not calls
        peer.setattr(Peer, "readline", lambda self, size: old_frames[0])
        assert exchange("review", task) == 1
        assert not calls and capsysbinary.readouterr().out != old_frames[0]
    assert exchange("review", task) == 130
    assert len(calls) == 1


def test_staged_recheck_cancellation_reaps_blocked_dispatcher(tmp_path, monkeypatch):
    import time

    validator = load_module(VALIDATOR, "cancelled_projection")
    started = tmp_path / "started"
    command = [sys.executable, "-I", "-B", "-c",
               "import pathlib, sys, time; pathlib.Path(sys.argv[1]).touch(); time.sleep(30)", str(started)]
    processes = []
    popen = subprocess.Popen

    def track(*args, **kwargs):
        child = popen(*args, **kwargs)
        processes.append(child)
        return child

    def guard():
        if started.exists():
            raise InterruptedError("cancel")

    monkeypatch.setattr(validator.subprocess, "Popen", track)
    before = time.monotonic()
    with pytest.raises(InterruptedError, match="cancel"):
        validator._run_projection(command, b"x" * 1024 * 1024, guard)
    assert len(processes) == 1 and processes[0].poll() is not None
    assert time.monotonic() - before < 5
    retry = [sys.executable, "-I", "-B", "-c", "print('ok')"]
    assert validator._run_projection(retry, b"", lambda: None).stdout.strip() == b"ok"


def test_staged_codex_retrieval_requires_fresh_complete_readback(tmp_path, monkeypatch, capsysbinary):
    import io

    monkeypatch.syspath_prepend(str(VALIDATOR.parent))
    validator = load_module(VALIDATOR, "staged_spine")
    source = ["--native-projection", _dispatcher()]
    data = subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"])
    reference = tmp_path / "reference.json"
    reference.write_bytes(data)
    bundle = json.loads(data)
    procedures = {key + ":" + span["trigger"]: span["procedure"]
                  for key, part in bundle["inventory"].items()
                  for span in part["spans"] if span["trigger"]}

    def exchange(action, reply=lambda frames: frames[-1], *, tail=b"", budget=32768, mode="--stage-action"):
        frames = []

        class Receiver(io.BytesIO):
            def readline(self, limit):
                frame = capsysbinary.readouterr().out
                assert frame.endswith(b"\n") and frame.count(b"\n") == 1
                assert limit == len(frame) + 1
                frames.append(frame)
                return reply(frames)[:limit]

        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(Receiver(tail)))
        status = validator.main([*source, "--check-projection", str(reference), "--for-action",
                                 "codex", action, mode, "--codex-budget", str(budget)])
        assert not capsysbinary.readouterr().out
        return status, frames

    for action in ("engineering", "diagnosis", "cleanup", "dispatch", "provider",
                   "resume", "testing", "project", "review"):
        status, frames = exchange(action)
        keys = bundle["routes"]["codex"][action]
        assert status == 0 and len(frames) == len(keys)
        assert len({json.loads(frame)["nonce"] for frame in frames}) == len(keys)
        for index, (key, frame) in enumerate(zip(keys, frames), 1):
            item = json.loads(frame)
            assert len(item.pop("nonce")) == 32
            assert item == dict(client="codex", action=action, index=index, count=len(keys),
                                key=key, procedure=procedures[key])
        peak = len(bundle["documents"]["AGENTS.md"].encode()) + max(map(len, frames))
        assert peak <= 32768 and exchange(action, budget=peak - 1) == (1, [])
        assert exchange(action, tail=b"extra")[0] == 1
        mode = "--stage-codex-text"
        status, typed = exchange(action, mode=mode)
        assert status == 0 and len(typed) == len(keys)
        for raw, line in zip(frames, typed):
            expected, item = json.loads(raw), json.loads(line)
            assert item.pop("nonce") != expected.pop("nonce")
            text = item.pop("codex_text")
            assert "$" not in text.replace("$HOME/", "")
            assert text.replace("`skill:", "`$") == expected.pop("procedure")
            assert item == expected
        peak = len(bundle["documents"]["AGENTS.md"].encode()) + max(map(len, typed))
        assert peak <= 32768 and exchange(action, mode=mode, budget=peak - 1) == (1, [])
        if action == "dispatch":
            assert b"`skill:qa-engineer`" in typed[0] and b"$HOME/" in typed[-1]
            assert exchange(action, lambda rows: rows[-1].replace(b"skill:", b"$"), mode=mode)[0] == 1

    def interrupt(_):
        raise KeyboardInterrupt

    def revoke(received):
        reference.unlink()
        return received[-1]

    for reply, code, count in (
        (lambda rows: b"", 1, 1),
        (lambda rows: rows[-1][:-1], 1, 1),
        (lambda rows: rows[-1].replace(b"quick-fix", b"quick-xxx"), 1, 1),
        (lambda rows: rows[-1][:-1] + b"x" * 100000, 1, 1),
        (lambda rows: frames[0], 1, 1),  # earlier run, same action
        (lambda rows: rows[0], 1, 2),  # replay of the previous stage
        (interrupt, 130, 1),
        (revoke, 1, 1),
    ):
        status, partial = exchange("review", reply)
        assert status == code and len(partial) == count
    assert exchange("review") == (1, [])
    reference.write_bytes(data)
    assert exchange("review")[0] == 0

    # A missing last optional frame must also invalidate an otherwise complete exchange.
    rule = dict(id="user.outcome", title="Outcome", enabled=True, text="Report.",
                scope=dict(kind="procedure", id="shared.regression"),
                options=[dict(id="detail", selected="short", choices=[dict(id="short", text="Briefly.")])])
    path = tmp_path / "options.json"
    path.write_text(json.dumps(dict(version=1, rules=[rule])))
    source.extend(["--rule-profile", str(path)])
    reference.write_bytes(subprocess.check_output([sys.executable, "-B", VALIDATOR, *source, "--emit-projection"]))
    mode = "--stage-codex-text"
    status, frames = exchange("review", mode=mode)
    assert status == 0 and len(frames) == len(bundle["routes"]["codex"]["review"]) + 1
    assert json.loads(frames[-1])["codex_text"] == "Report.\nBriefly."
    assert exchange("review", lambda rows: b"" if len(rows) == len(frames) else rows[-1], mode=mode)[0] == 1


def test_isolated_claude_settings_require_both_exact_hooks_before_launch(tmp_path: Path) -> None:
    import hashlib

    cmd = [sys.executable, "-B", VALIDATOR, "--native-projection", _dispatcher()]
    reference = tmp_path / "candidate.json"
    reference.write_bytes(subprocess.check_output([*cmd, "--emit-projection"]))
    project = tmp_path / "private project"
    work = project / "nested"
    work.mkdir(parents=True)
    entry = project / ".claude/CLAUDE.md"
    entry.parent.mkdir()
    entry.write_bytes(json.loads(reference.read_bytes())["documents"][".claude/CLAUDE.md"].encode())
    run = tmp_path / "run"
    run.mkdir()
    args = [*cmd, "--project", project, "--check-projection", reference,
            "--for-action", "claude", "publication", "--hook-run-dir", run]
    settings = tmp_path / "settings.json"

    def registration(flag):
        command = " ".join('"' + str(arg).replace("\\", "/") + '"' for arg in [*args, flag])
        return [{"hooks": [{"type": "command", "command": command, "timeout": 25}]}]

    def check(*extra):
        return subprocess.run([*args, "--check-hook-settings", settings, *extra], cwd=work, input=b"",
                              capture_output=True, timeout=45)

    start = registration("--session-start-hook")
    submit = registration("--prompt-hook")
    pair = {"SessionStart": start, "UserPromptSubmit": submit}
    valid = json.dumps({"hooks": pair}).encode()
    assert check().returncode == 2
    for broken in (
        b"{", b'{"hooks": {},' + valid[1:],
        json.dumps({"hooks": pair, "disableAllHooks": True}).encode(),
        *(json.dumps({"hooks": hooks}).encode() for hooks in (
            {"SessionStart": start}, {"UserPromptSubmit": submit},
            dict(pair, SessionStart=submit), dict(pair, UserPromptSubmit=submit * 2),
            dict(pair, SessionStart=[dict(start[0], matcher="resume")]),
        )),
        valid.replace(b"publication", b"review"), valid.replace(b"candidate.json", b"other.json"),
        valid.replace(b'"timeout": 25', b'"timeout": 25, "async": true'),
        valid.replace(b'"timeout": 25', b'"timeout": 25.0', 1),
    ):
        settings.write_bytes(broken)
        result = check()
        assert result.returncode == 2 and not result.stdout and b"private project" not in result.stderr
    settings.write_bytes(valid)
    for source in (tmp_path / "CLAUDE.md", tmp_path / ".claude/rules", tmp_path / ".claude/CLAUDE.md",
                   project / "CLAUDE.md", project / "CLAUDE.local.md", work / "CLAUDE.md",
                   work / "CLAUDE.local.md", work / ".claude/CLAUDE.md", entry.parent / "rules",
                   work / ".claude/rules", entry.parent / "settings.json", work / ".claude/settings.local.json"):
        source.parent.mkdir(exist_ok=True)
        if source.name == "rules":
            source.mkdir()
        else:
            source.write_bytes(b'{"disableAllHooks":true}')
        refused = check()
        assert refused.returncode == 2 and not refused.stdout and b"private project" not in refused.stderr
        if source.name == "rules":
            source.rmdir()
        else:
            assert source.read_bytes() == b'{"disableAllHooks":true}'
            source.unlink()
    result = check()
    assert result.returncode == 0 and result.stdout.splitlines() == [hashlib.sha256(valid).hexdigest().encode()]
    for option, value in (("--codex-budget", "65536"), ("--claude-budget", "65536"),
                          ("--size-cap", "65536"), ("--codex-home", tmp_path), ("--codex-cwd", work)):
        refused = check(option, value)
        assert refused.returncode == 2 and not refused.stdout
    assert not list(run.iterdir()) and settings.read_bytes() == valid
    (run / "orche-start.sha256").write_bytes(b"previous")
    assert check().returncode == 2
    assert (run / "orche-start.sha256").read_bytes() == b"previous"
    (run / "orche-start.sha256").unlink()
    entry.write_bytes(b"drift")
    assert check().returncode == 2


def test_prompt_hook_uses_verified_command_scope_and_blocks_missing_reference(tmp_path: Path) -> None:
    cmd = [sys.executable, "-B", VALIDATOR, "--native-projection", _dispatcher()]
    reference = tmp_path / "candidate.json"
    reference.write_bytes(subprocess.check_output([*cmd, "--emit-projection"]))
    args = [*cmd, "--check-projection", reference, "--for-action", "claude", "publication"]
    expected = subprocess.check_output([*args, "--deliver-action"])
    event = b'{"hook_event_name":"UserPromptSubmit","prompt":"private","action":"resume","client":"codex"}'

    project = tmp_path / "project"
    project.mkdir()

    def hook(payload, mode="--prompt-hook"):
        return subprocess.run([*args, mode], input=payload, capture_output=True, timeout=45, cwd=project)

    result = hook(event)
    assert result.returncode == 0 and b"private" not in result.stderr
    assert json.loads(result.stdout) == {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "additionalContext": expected.decode()}}
    session = dict(cwd=str(project), session_id="first")
    scoped = json.dumps(dict(json.loads(event), **session)).encode()
    assert hook(scoped).returncode == 2
    startup = dict(session, hook_event_name="SessionStart", source="startup")
    start = json.dumps(startup).encode()
    run = tmp_path / "run"
    run.mkdir()
    args.extend(["--project", str(project), "--hook-run-dir", str(run)])
    directory = project / ".claude"
    directory.mkdir()
    assert hook(start, "--session-start-hook").returncode == 2
    assert hook(scoped).returncode == 2
    entry = directory / "CLAUDE.md"
    entry.write_bytes(json.loads(reference.read_bytes())["documents"][".claude/CLAUDE.md"].encode())
    # The client could still have no entry cached after restoration.
    assert hook(scoped).returncode == 2
    assert (run / "orche-start.sha256").read_bytes() == b""
    assert hook(start, "--session-start-hook").returncode == 2
    assert hook(scoped).returncode == 2
    run.rename(tmp_path / "failed")
    run.mkdir()
    assert hook(json.dumps(dict(startup, source="resume")).encode(), "--session-start-hook").returncode == 2
    run.rename(tmp_path / "resumed")
    run.mkdir()
    settings = directory / "settings.local.json"
    settings.write_bytes(b"{}")
    assert hook(start, "--session-start-hook").returncode == 2
    settings.unlink()
    assert hook(scoped).returncode == 2
    run.rename(tmp_path / "settings")
    run.mkdir()
    bound = hook(start, "--session-start-hook")
    assert bound.returncode == 0 and not bound.stdout
    settings.write_bytes(b"{}")
    refused = hook(scoped)
    assert refused.returncode == 2 and not refused.stdout
    settings.unlink()
    extra_entry = project / "CLAUDE.local.md"
    extra_entry.write_bytes(b"private")
    assert hook(scoped).returncode == 2
    extra_entry.unlink()
    assert hook(json.dumps(dict(json.loads(scoped), session_id="second")).encode()).returncode == 2
    assert hook(scoped).stdout == result.stdout
    assert hook(event).returncode == 2
    assert hook(json.dumps(dict(json.loads(scoped), cwd=str(tmp_path))).encode()).returncode == 2
    for duplicate in (b'"cwd":"other"', b'"hook_event_name":"SessionStart"'):
        assert hook(b"{" + duplicate + b"," + scoped[1:]).returncode == 2
    extra = directory / "AGENTS.md"
    extra.write_bytes(b"private")
    assert hook(scoped).returncode == 2
    extra.unlink()
    marker, = run.iterdir()
    initial = marker.read_bytes()
    marker.write_bytes(b"0" * 64)
    assert hook(scoped).returncode == 2
    marker.write_bytes(initial)
    # A restored marker cannot stand in for startup in a replacement
    # directory, even when the project, session and bundle are unchanged.
    moved = run.rename(tmp_path / "moved")
    run.mkdir()
    marker.write_bytes(initial)
    for candidate in (run, moved):
        args[-1] = str(candidate)
        refused = hook(scoped)
        assert refused.returncode == 2 and not refused.stdout
        assert (candidate / marker.name).read_bytes() == initial
    dirty = tmp_path / "dirty"
    dirty.mkdir()
    args[-1] = str(dirty)
    stale = dirty / "leftover"
    stale.write_bytes(b"private")
    refused = hook(start, "--session-start-hook")
    assert refused.returncode == 2 and not refused.stdout and list(dirty.iterdir()) == [stale]
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    args[-1] = str(fresh)
    assert hook(start, "--session-start-hook").returncode == 0
    assert hook(scoped).stdout == result.stdout
    assert hook(start, "--session-start-hook").returncode == 2
    assert hook(scoped).returncode == 2
    del args[-4:]
    # A complete source projection can still be cut by the receiving
    # client. A hook must refuse unqualified routes even with a valid file.
    for client, action in (("claude", "review"), ("claude", "resume"), ("codex", "publication")):
        refused = subprocess.run([*args[:-2], client, action, "--prompt-hook"], input=event,
                                 capture_output=True, timeout=45)
        assert refused.returncode == 2 and not refused.stdout
    for bad in (b"private", b'{"hook_event_name":"SessionStart"}', event + b" " * (1024 * 1024)):
        refused = hook(bad)
        assert refused.returncode == 2 and not refused.stdout and b"private" not in refused.stderr
    reference.unlink()
    refused = hook(event)
    assert refused.returncode == 2 and not refused.stdout


def test_hook_preflight_error_is_blocking(monkeypatch, capsys) -> None:
    validator = load_module(VALIDATOR, "hook_error")

    def unavailable(*args):
        raise failure

    monkeypatch.setattr(validator, "validate", unavailable)
    for failure in (OSError("private fixture"), KeyboardInterrupt()):
        assert validator.main(["--native-projection", "dispatcher", "--check-projection", "ref",
                               "--for-action", "claude", "publication", "--prompt-hook"]) == 2
        output = capsys.readouterr()
        assert not output.out and "Blocked" in output.err and "private" not in output.err
