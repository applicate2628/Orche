from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RESOLVER_PATH = ROOT / "scripts" / "resolve-agents-mode.py"
sys.path.insert(0, str(ROOT / "scripts"))
import production_installer as installer  # noqa: E402


def _load_resolver():
    spec = importlib.util.spec_from_file_location(
        "slice_b_external_dispatch_resolver", RESOLVER_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RESOLVER = _load_resolver()


def _install_dispatch_layout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pack: str,
    mode: str,
) -> tuple[Path, Path, Path, Path]:
    install_root = tmp_path / f"installed-{pack}-{mode}"
    install_root.mkdir()
    arguments = ["--force", "--no-hypothesis-hook"]
    if mode == "project":
        arguments.extend(["--target", str(install_root), "--allow-unsafe-target"])
        project_root = install_root
        home = tmp_path / f"clean-home-{pack}"
        home.mkdir()
    else:
        monkeypatch.setenv("USERPROFILE", str(install_root))
        monkeypatch.setenv("HOME", str(install_root))
        arguments.append("--global")
        project_root = tmp_path / f"clean-project-{pack}"
        project_root.mkdir()
        home = install_root

    assert installer.install(pack, arguments) == 0
    if pack == "codex":
        policy_root = install_root / ".agents" / "skills" / "lead"
    else:
        policy_root = install_root / ".claude" / "agents"
    resolver = policy_root / "scripts" / "resolve-agents-mode.py"
    return resolver, policy_root, project_root, home


def _run_installed_external_dispatch(
    resolver: Path,
    *,
    provider: str,
    task_class: str,
    role: str,
    project_root: Path,
    home: Path,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(resolver),
            "--provider",
            provider,
            "--project-root",
            str(project_root),
            "--home",
            str(home),
            "--resolve-external-dispatch",
            "--task-class",
            task_class,
            "--role",
            role,
            "--json",
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _make_runtime_directory_link(logical: Path, backing: Path, kind: str) -> None:
    logical.parent.mkdir(parents=True, exist_ok=True)
    if kind == "symlink":
        logical.symlink_to(backing, target_is_directory=True)
        return
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(logical), str(backing)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        pytest.skip(f"directory junction unavailable: {result.stdout}{result.stderr}")


def _canonical_sha(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def test_legacy_resolution_unchanged_and_auto_excludes_new_providers() -> None:
    schema_path = ROOT / "shared" / "agents-mode.schema.json"
    defaults_path = ROOT / "shared" / "agents-mode.defaults.yaml"
    presets_path = ROOT / "shared" / "agents-mode.presets.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    scalar = {record["name"]: record for record in schema["scalarKeys"]}

    assert schema["productionAutoProviders"] == ["codex", "claude"]
    assert schema["exampleOnlyProviders"] == []
    assert schema["explicitOnlyProviders"] == ["kimi", "grok"]
    assert scalar["externalProvider"]["allowed"] == [
        "auto",
        "codex",
        "claude",
        "kimi",
        "grok",
    ]
    assert _canonical_sha(schema["priorityProfiles"]) == (
        "435c3646a5ff9c36bc5b4483d1a04ae7fb8f8ffde51dc5795e2c2918d22f7956"
    )
    assert hashlib.sha256(presets_path.read_bytes()).hexdigest() == (
        "6eaaa91ce8c734241b455383b101a69b6c4295b8c36055f4e5506f4d3cc9d0ba"
    )
    array_lines = "\n".join(
        line
        for line in defaults_path.read_text(encoding="utf-8").splitlines()
        if ": [" in line
    ).encode()
    assert hashlib.sha256(array_lines).hexdigest() == (
        "b44947bc07123e967c5a165a255dd23308ddd025c183ecb88cb0ec5c1f21d735"
    )
    assert "kimi" not in json.dumps(schema["priorityProfiles"])
    assert "grok" not in json.dumps(schema["priorityProfiles"])
    assert set(RESOLVER.PROVIDER_DIRS) == {"codex", "claude"}
    assert RESOLVER.REMOVED_EXTERNAL_PROVIDERS == {"gemini", "qwen"}


@pytest.mark.parametrize(
    ("provider", "expected_status"),
    (
        ("kimi", "external-eligible"),
        ("grok", "unavailable"),
    ),
)
@pytest.mark.parametrize(
    ("task_class", "role"),
    (
        ("exploration", "analyst"),
        ("planning", "planner"),
        ("review", "qa-engineer"),
    ),
)
def test_external_dispatch_projects_provider_execution_disposition(
    provider: str,
    expected_status: str,
    task_class: str,
    role: str,
) -> None:
    decision = RESOLVER.resolve_external_dispatch(
        provider, task_class, role, repo_root=ROOT
    )
    expected_native_effort = "high"
    expected_loss = "none"

    assert decision == {
        "schemaVersion": 2,
        "status": expected_status,
        "stableId": None,
        "provider": provider,
        "taskClass": task_class,
        "role": role,
        "requiredModelTier": "balanced",
        "requiredEffort": "high",
        "mutationClass": "read-only",
        "nativeEffort": expected_native_effort,
        "effortMappingLoss": expected_loss,
        "finalAuthorizingRole": False,
        "executionAuthorized": False,
        "independentVerification": True,
        "fallback": "none",
    }


def test_kimi_engineering_admits_only_external_worker_taxonomy_roles() -> None:
    for role in ("backend-engineer", "platform-engineer"):
        admitted = RESOLVER.resolve_external_dispatch(
            "kimi", "engineering", role, repo_root=ROOT
        )
        assert admitted["status"] == "external-eligible"
        assert admitted["mutationClass"] == "bounded-write"
        assert admitted["executionAuthorized"] is False
        assert admitted["independentVerification"] is True
        assert admitted["fallback"] == "none"
    for role in ("worker", "knowledge-archivist", "qa-engineer", "external-worker"):
        denied = RESOLVER.resolve_external_dispatch(
            "kimi", "engineering", role, repo_root=ROOT
        )
        assert denied["status"] == "denied"
        assert denied["executionAuthorized"] is False
    grok = RESOLVER.resolve_external_dispatch(
        "grok", "engineering", "backend-engineer", repo_root=ROOT
    )
    assert grok["status"] == "denied"
    assert grok["executionAuthorized"] is False


def test_kimi_consultant_is_planning_only_in_source_and_installed_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = {
        "schemaVersion": 2,
        "status": "external-eligible",
        "stableId": None,
        "provider": "kimi",
        "taskClass": "planning",
        "role": "consultant",
        "requiredModelTier": "balanced",
        "requiredEffort": "high",
        "mutationClass": "read-only",
        "nativeEffort": "high",
        "effortMappingLoss": "none",
        "finalAuthorizingRole": False,
        "executionAuthorized": False,
        "independentVerification": True,
        "fallback": "none",
    }

    assert RESOLVER.resolve_external_dispatch(
        "kimi", "planning", "consultant", repo_root=ROOT
    ) == expected
    for task_class in ("exploration", "review"):
        denied = RESOLVER.resolve_external_dispatch(
            "kimi", task_class, "consultant", repo_root=ROOT
        )
        assert denied["status"] == "denied"
        assert denied["stableId"] == "E_KIMI_DISPATCH_DENIED"
        assert denied["executionAuthorized"] is False

    resolver, _policy_root, project_root, home = _install_dispatch_layout(
        tmp_path, monkeypatch, "codex", "project"
    )
    foreign = tmp_path / "foreign-consultant"
    foreign.mkdir()
    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="planning",
        role="consultant",
        project_root=project_root,
        home=home,
        cwd=foreign,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == expected


@pytest.mark.parametrize("provider", ("kimi", "grok"))
@pytest.mark.parametrize(
    ("task_class", "role"),
    (
        ("micro", "mechanical-scout"),
        ("mechanical-read", "mechanical-scout"),
        ("mechanical", "mechanical-worker"),
        ("critical-design", "architect"),
        ("critical-security", "security-reviewer"),
        ("recovery", "worker"),
        ("review", "worker"),
        ("unknown", "analyst"),
    ),
)
def test_external_dispatch_denies_every_unadmitted_task_or_role(
    provider: str, task_class: str, role: str
) -> None:
    decision = RESOLVER.resolve_external_dispatch(
        provider, task_class, role, repo_root=ROOT
    )
    assert decision["status"] == "denied"
    assert decision["stableId"] == f"E_{provider.upper()}_DISPATCH_DENIED"
    assert decision["executionAuthorized"] is False
    assert decision["fallback"] == "none"


def test_external_dispatch_denies_unsupported_provider_and_native_is_unchanged() -> None:
    denied = RESOLVER.resolve_external_dispatch(
        "codex", "exploration", "analyst", repo_root=ROOT
    )
    assert denied["status"] == "denied"
    assert denied["stableId"] == "E_EXTERNAL_DISPATCH_DENIED"
    assert denied["executionAuthorized"] is False

    assert RESOLVER.resolve_role_dispatch(
        "mechanical-read", "mechanical-scout", "enabled", repo_root=ROOT
    ) == {
        "schemaVersion": 1,
        "status": "native-required",
        "stableId": None,
        "taskClass": "mechanical-read",
        "role": "mechanical-scout",
        "requestedProfile": "luna-xhigh",
        "requestedModel": "gpt-6-luna",
        "requestedEffort": "xhigh",
        "sandbox": "read-only",
        "fallback": "none",
        "executionContract": json.loads(
            (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
        )["mechanicalExecutionContract"],
    }


@pytest.mark.parametrize(
    "mutation",
    ("duplicate", "unknown", "non-read-only", "outside-allowed"),
)
def test_advisory_task_classes_fail_closed_and_grok_remains_unavailable(
    tmp_path: Path, mutation: str
) -> None:
    policy_root = tmp_path / mutation
    shared = policy_root / "shared"
    shared.mkdir(parents=True)
    policy = json.loads(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
    )
    advisory = {
        "duplicate": ["planning", "planning"],
        "unknown": ["unknown"],
        "non-read-only": ["planning"],
        "outside-allowed": ["critical-design"],
    }[mutation]
    policy["providerRealizations"]["kimi"]["advisoryTaskClasses"] = advisory
    if mutation == "non-read-only":
        policy["taskClasses"]["planning"]["mutationClass"] = "workspace-write"
    shared.joinpath("role-routing-policy.v1.json").write_text(
        json.dumps(policy), encoding="utf-8"
    )
    shared.joinpath("external-role-taxonomy.v1.json").write_bytes(
        (ROOT / "shared" / "external-role-taxonomy.v1.json").read_bytes()
    )

    with pytest.raises(ValueError, match="kimi advisory task classes"):
        RESOLVER.load_role_policy(policy_root)
    denied = RESOLVER.resolve_external_dispatch(
        "kimi", "planning", "consultant", repo_root=policy_root
    )
    assert denied["status"] == "denied"
    assert denied["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert denied["executionAuthorized"] is False

    grok = RESOLVER.resolve_external_dispatch(
        "grok", "planning", "planner", repo_root=ROOT
    )
    assert grok["status"] == "unavailable"
    assert grok["executionAuthorized"] is False


def test_advisory_consultant_uses_skill_only_ranking_without_entering_native_roles() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)

    assert policy["providerRealizations"]["kimi"]["advisoryTaskClasses"] == [
        "planning"
    ]
    assert "advisoryTaskClasses" not in policy["providerRealizations"]["grok"]
    assert "consultant" not in policy["roles"]
    assert policy["skillOnlyRoles"]["consultant"]["defaultProfile"] == "frontier-high"
    assert {
        task
        for task, roles in policy["taskRoleEligibility"].items()
        if "consultant" in roles
    } == {"planning", "review", "critical-design"}
    luna = RESOLVER.resolve_role_dispatch(
        "mechanical-read", "mechanical-scout", "enabled", repo_root=ROOT
    )
    assert luna["status"] == "native-required"
    assert luna["requestedProfile"] == "luna-xhigh"
    assert luna["requestedModel"] == "gpt-6-luna"
    assert luna["requestedEffort"] == "xhigh"
    assert luna["fallback"] == "none"


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("executionDisposition", "unsupported"),
        ("availability", "unknown"),
    ),
)
def test_external_dispatch_fails_closed_on_invalid_execution_realization(
    tmp_path: Path, field: str, value: str
) -> None:
    policy_root = tmp_path / "policy-root"
    policy_path = policy_root / "shared" / "role-routing-policy.v1.json"
    policy_path.parent.mkdir(parents=True)
    policy = json.loads(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
    )
    policy["providerRealizations"]["kimi"][field] = value
    policy_path.write_text(json.dumps(policy), encoding="utf-8")

    decision = RESOLVER.resolve_external_dispatch(
        "kimi", "review", "qa-engineer", repo_root=policy_root
    )

    assert decision["status"] == "denied"
    assert decision["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert decision["executionAuthorized"] is False
    assert decision["independentVerification"] is False
    assert decision["fallback"] == "none"


def test_external_dispatch_normalizes_legacy_execution_disposition(
    tmp_path: Path,
) -> None:
    policy_root = tmp_path / "policy-root"
    shared_root = policy_root / "shared"
    shared_root.mkdir(parents=True)
    policy = json.loads(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
    )
    policy["providerRealizations"]["kimi"]["executionDisposition"] = (
        "explicit-read-only"
    )
    (shared_root / "role-routing-policy.v1.json").write_text(
        json.dumps(policy), encoding="utf-8"
    )
    (shared_root / "external-role-taxonomy.v1.json").write_bytes(
        (ROOT / "shared" / "external-role-taxonomy.v1.json").read_bytes()
    )

    canonical = RESOLVER.resolve_external_dispatch(
        "kimi", "engineering", "backend-engineer", repo_root=ROOT
    )
    legacy = RESOLVER.resolve_external_dispatch(
        "kimi", "engineering", "backend-engineer", repo_root=policy_root
    )

    assert legacy == canonical
    assert legacy["status"] == "external-eligible"
    assert legacy["mutationClass"] == "bounded-write"
    assert legacy["executionAuthorized"] is False
    loaded, _ = RESOLVER.load_role_policy(policy_root)
    assert (
        loaded["providerRealizations"]["kimi"]["executionDisposition"]
        == "explicit-wrapper"
    )


@pytest.mark.parametrize("invalid_disposition", ({}, []))
def test_role_policy_rejects_non_scalar_execution_disposition(
    tmp_path: Path, invalid_disposition: object
) -> None:
    policy_root = tmp_path / "policy-root"
    policy_path = policy_root / "shared" / "role-routing-policy.v1.json"
    policy_path.parent.mkdir(parents=True)
    policy = json.loads(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
    )
    policy["providerRealizations"]["kimi"]["executionDisposition"] = (
        invalid_disposition
    )
    policy_path.write_text(json.dumps(policy), encoding="utf-8")

    with pytest.raises(ValueError, match="^E_ROLE_POLICY_INVALID: kimi realization shape$"):
        RESOLVER.load_role_policy(policy_root)


@pytest.mark.parametrize("provider", ("kimi", "grok"))
@pytest.mark.parametrize("role", ("architecture-reviewer", "security-reviewer"))
def test_external_dispatch_rejects_policy_declared_final_authorizers(
    provider: str, role: str
) -> None:
    decision = RESOLVER.resolve_external_dispatch(
        provider, "review", role, repo_root=ROOT
    )

    assert decision["status"] == "denied"
    assert decision["stableId"] == f"E_{provider.upper()}_FINAL_OWNER_DENIED"
    assert decision["finalAuthorizingRole"] is True
    assert decision["executionAuthorized"] is False
    assert decision["fallback"] == "none"


@pytest.mark.parametrize(
    ("mode", "provider", "task_class", "role"),
    (
        ("project", "kimi", "exploration", "analyst"),
        ("global", "kimi", "exploration", "analyst"),
        ("project", "grok", "review", "qa-engineer"),
        ("global", "grok", "review", "qa-engineer"),
    ),
)
def test_installed_claude_external_dispatch_uses_its_own_policy_root_from_foreign_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    provider: str,
    task_class: str,
    role: str,
) -> None:
    resolver, policy_root, project_root, home = _install_dispatch_layout(
        tmp_path, monkeypatch, "claude", mode
    )
    assert resolver.read_bytes() == RESOLVER_PATH.read_bytes()
    assert resolver.parent.parent == policy_root
    assert (policy_root / "shared" / "role-routing-policy.v1.json").read_bytes() == (
        ROOT / "shared" / "role-routing-policy.v1.json"
    ).read_bytes()

    foreign = tmp_path / f"foreign-claude-{mode}-{provider}"
    foreign.joinpath("shared").mkdir(parents=True)
    foreign.joinpath("shared", "role-routing-policy.v1.json").write_text(
        '{"schemaVersion":0}\n', encoding="utf-8"
    )
    result = _run_installed_external_dispatch(
        resolver,
        provider=provider,
        task_class=task_class,
        role=role,
        project_root=project_root,
        home=home,
        cwd=foreign,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == RESOLVER.resolve_external_dispatch(
        provider, task_class, role, repo_root=ROOT
    )


@pytest.mark.parametrize("mode", ("project", "global"))
def test_installed_codex_external_dispatch_retains_policy_parity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    resolver, _policy_root, project_root, home = _install_dispatch_layout(
        tmp_path, monkeypatch, "codex", mode
    )
    foreign = tmp_path / f"foreign-codex-{mode}"
    foreign.mkdir()
    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="exploration",
        role="analyst",
        project_root=project_root,
        home=home,
        cwd=foreign,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout) == RESOLVER.resolve_external_dispatch(
        "kimi", "exploration", "analyst", repo_root=ROOT
    )


@pytest.mark.parametrize(
    "kind",
    ("ordinary", "symlink", "junction")
    if os.name == "nt"
    else ("ordinary", "symlink"),
)
def test_installed_global_codex_external_dispatch_accepts_declared_agents_root(
    tmp_path: Path,
    kind: str,
) -> None:
    home = tmp_path / f"home-{kind}"
    home.mkdir()
    project_root = tmp_path / f"project-{kind}"
    project_root.mkdir()
    logical_agents = home / ".agents"
    backing_agents = (
        logical_agents if kind == "ordinary" else tmp_path / f"backing-agents-{kind}"
    )
    policy_root = backing_agents / "skills" / "lead"
    scripts = policy_root / "scripts"
    shared = policy_root / "shared"
    scripts.mkdir(parents=True)
    shared.mkdir()
    scripts.joinpath("resolve-agents-mode.py").write_bytes(RESOLVER_PATH.read_bytes())
    scripts.joinpath("linked_runtime_subroots.py").write_bytes(
        (ROOT / "scripts" / "linked_runtime_subroots.py").read_bytes()
    )
    shared.joinpath("role-routing-policy.v1.json").write_bytes(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_bytes()
    )
    shared.joinpath("external-role-taxonomy.v1.json").write_bytes(
        (ROOT / "shared" / "external-role-taxonomy.v1.json").read_bytes()
    )
    if kind != "ordinary":
        redirect_agents = tmp_path / f"redirect-agents-{kind}"
        try:
            _make_runtime_directory_link(redirect_agents, backing_agents, kind)
            _make_runtime_directory_link(logical_agents, redirect_agents, kind)
        except OSError as exc:
            pytest.skip(f"directory {kind} unavailable: {exc}")
    resolver = logical_agents / "skills" / "lead" / "scripts" / "resolve-agents-mode.py"

    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="review",
        role="qa-engineer",
        project_root=project_root,
        home=home,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["status"] == "external-eligible"
    assert decision["stableId"] is None
    assert decision["executionAuthorized"] is False
    assert decision["fallback"] == "none"


def test_installed_external_dispatch_rejects_absent_anchor(
    tmp_path: Path,
) -> None:
    policy_root = tmp_path / "standalone" / "agents"
    scripts = policy_root / "scripts"
    scripts.mkdir(parents=True)
    resolver = scripts / "resolve-agents-mode.py"
    resolver.write_bytes(RESOLVER_PATH.read_bytes())
    shared = policy_root / "shared"
    shared.mkdir()
    shared.joinpath("role-routing-policy.v1.json").write_bytes(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_bytes()
    )
    project_root = tmp_path / "project"
    home = tmp_path / "home"
    project_root.mkdir()
    home.mkdir()

    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="exploration",
        role="analyst",
        project_root=project_root,
        home=home,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["status"] == "denied"
    assert decision["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert decision["fallback"] == "none"


def test_installed_claude_external_dispatch_rejects_ambiguous_anchor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolver, policy_root, project_root, home = _install_dispatch_layout(
        tmp_path, monkeypatch, "claude", "project"
    )
    # Equal project/home bases denote one selected authority, not ambiguity.
    assert RESOLVER._installed_external_policy_root(
        resolver, project_root, project_root
    ) == policy_root
    shared_anchor = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="exploration",
        role="analyst",
        project_root=project_root,
        home=project_root,
        cwd=tmp_path,
    )
    assert shared_anchor.returncode == 0, shared_anchor.stdout + shared_anchor.stderr
    assert json.loads(shared_anchor.stdout)["status"] == "external-eligible"

    # Distinct logical bases now select the same physical resolver package.
    home_agents = home / ".claude" / "agents"
    _make_runtime_directory_link(
        home_agents, policy_root, "junction" if os.name == "nt" else "symlink"
    )
    assert home.resolve() != project_root.resolve()
    assert (home_agents / "scripts" / resolver.name).resolve() == resolver.resolve()
    with pytest.raises(ValueError, match="installed external resolver layout is missing or ambiguous"):
        RESOLVER._installed_external_policy_root(resolver, project_root, home)
    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="exploration",
        role="analyst",
        project_root=project_root,
        home=home,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["status"] == "denied"
    assert decision["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert decision["executionAuthorized"] is False
    assert decision["fallback"] == "none"


@pytest.mark.parametrize(
    "mutation",
    ("missing-policy", "malformed-policy", "linked-policy", "linked-resolver"),
)
def test_installed_claude_external_dispatch_fails_closed_on_invalid_layout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    resolver, policy_root, project_root, home = _install_dispatch_layout(
        tmp_path, monkeypatch, "claude", "project"
    )
    policy = policy_root / "shared" / "role-routing-policy.v1.json"
    if mutation == "missing-policy":
        policy.unlink()
    elif mutation == "malformed-policy":
        policy.write_text('{"schemaVersion":0}\n', encoding="utf-8")
    elif mutation == "linked-policy":
        target = tmp_path / "linked-policy.json"
        policy.replace(target)
        try:
            policy.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"file symlink unavailable: {exc}")
    else:
        target = tmp_path / "linked-resolver.py"
        resolver.replace(target)
        try:
            resolver.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"file symlink unavailable: {exc}")

    result = _run_installed_external_dispatch(
        resolver,
        provider="kimi",
        task_class="exploration",
        role="analyst",
        project_root=project_root,
        home=home,
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["status"] == "denied"
    assert decision["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert decision["fallback"] == "none"
