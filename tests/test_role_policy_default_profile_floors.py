from __future__ import annotations

import importlib.util
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
RESOLVER_PATH = ROOT / "scripts" / "resolve-agents-mode.py"
SKILL_ONLY_BY_TASK = {
    "exploration": {"product-analyst", "model-evaluation-specialist", "interoperability-engineer"},
    "planning": {"ux-designer", "consultant", "product-manager", "model-evaluation-specialist", "interoperability-engineer"},
    "critical-design": {"performance-engineer", "reliability-engineer", "consultant", "experimental-metrologist"},
    "engineering": {
        "technical-writer",
        "frontend-engineer",
        "qt-ui-engineer",
        "model-view-engineer",
        "data-engineer",
        "toolchain-engineer",
        "geometry-engineer",
        "graphics-engineer",
        "visualization-engineer",
    },
    "review": {
        "consultant",
        "performance-reviewer",
        "accessibility-reviewer",
        "ux-reviewer",
        "ui-test-engineer",
    },
}


def _load_resolver():
    spec = importlib.util.spec_from_file_location(
        "role_policy_default_profile_floor_resolver", RESOLVER_PATH
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RESOLVER = _load_resolver()


def test_reminder_does_not_claim_the_installed_resolver_is_absent() -> None:
    source = (
        ROOT / "src.codex" / "skills" / "lead" / "scripts" / "agents-mode-reminder.py"
    ).read_text(encoding="utf-8")

    assert "is NOT shipped to install targets" not in source


def test_installed_resolver_and_sibling_scalar_helper_keep_distinct_runtime_ownership() -> None:
    installer = (ROOT / "scripts" / "production_installer.py").read_text(encoding="utf-8")
    reminder = (
        ROOT / "src.codex" / "skills" / "lead" / "scripts" / "agents-mode-reminder.py"
    ).read_text(encoding="utf-8")

    assert '"resolve-agents-mode.py",' in installer
    assert "agents_mode_runtime.py" in reminder
    assert "owns the first-match read" in reminder
    assert "from agents_mode_runtime import resolve_scalar" in reminder


def test_role_migration_and_luna_docs_have_no_stale_create_only_contract() -> None:
    codex_readme = (ROOT / "src.codex" / "README.md").read_text(encoding="utf-8")
    root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
    install = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    migration_test = (ROOT / "tests" / "test_native_role_slice_a.py").read_text(
        encoding="utf-8"
    )

    # The root overview links to the operation owner instead of duplicating its policy.
    targets = re.findall(r"\[[^]]+\]\(([^)#]+)(?:#[^)]*)?\)", root_readme)
    assert "INSTALL.md" in targets
    assert (ROOT / "INSTALL.md").is_file()
    assert "prior working or currently-disabled stock" in codex_readme
    assert "incompatible owned profession instructions or logical names fail closed" in codex_readme
    assert "Factory payload hashes and approved stock-only migrations remain exact" in install
    assert "compatible user runtime tuning" in install
    for source in (codex_readme, root_readme, install):
        assert "E_LUNA_EXECUTION_CONTAINMENT_UNAVAILABLE" not in source
        assert "E_LUNA_WRITE_CONTAINMENT_UNAVAILABLE" not in source
    assert "native-required" in install
    assert "E_NATIVE_V2_DISABLED" in install
    assert "E_LUNA_UNAVAILABLE" in install
    assert "bounded-write `mechanical-worker`" not in codex_readme
    assert "only three hash-pinned old roles migrate" not in migration_test


def test_mechanical_defaults_meet_floors_and_ordinary_defaults_are_admissible() -> None:
    """Mechanical keeps ordinal floors; ordinary dispatch uses exact membership."""

    policy, _ = RESOLVER.load_role_policy(ROOT)
    role_catalog = {**policy["roles"], **policy["skillOnlyRoles"]}
    model_index = {value: index for index, value in enumerate(policy["modelTierOrder"])}
    effort_index = {value: index for index, value in enumerate(policy["effortOrder"])}

    for task_name, role_names in policy["taskRoleEligibility"].items():
        task = policy["taskClasses"][task_name]
        for role_name in role_names:
            profile_name = role_catalog[role_name]["defaultProfile"]
            if task_name in {"micro", "mechanical-read", "mechanical"}:
                profile = policy["profiles"][profile_name]
                assert model_index[profile["modelTier"]] >= model_index[task["requiredModelTier"]]
                assert effort_index[profile["effort"]] >= effort_index[task["requiredEffort"]]
            else:
                assert profile_name in task["admissibleProfiles"]


def test_loader_rejects_ordinary_default_outside_exact_task_membership(
    tmp_path: Path,
) -> None:
    """A role-allowed profile cannot authorize a task that omits it."""

    policy_path = tmp_path / "shared" / "role-routing-policy.v1.json"
    policy_path.parent.mkdir()
    policy = json.loads(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_text(encoding="utf-8")
    )
    assert "luna-high" in policy["roles"]["worker"]["allowedProfiles"]
    assert "luna-high" not in policy["taskClasses"]["recovery"]["admissibleProfiles"]
    policy["roles"]["worker"]["taskDefaultProfiles"]["recovery"] = "luna-high"
    policy_path.write_text(json.dumps(policy), encoding="utf-8")

    with pytest.raises(ValueError, match="role worker task default"):
        RESOLVER.load_role_policy(tmp_path)


def _unknown_astra_host() -> dict[str, object]:
    return {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
    }


def _scientific_scope() -> dict[str, object]:
    return {
        "authority": "parent-dispatcher-only",
        "allowedTools": ["functions.exec"],
        "changeSurface": ["approved numerical implementation"],
    }


def test_scientific_role_discovery_exposes_explicit_default_and_astra_range() -> None:
    description = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        _unknown_astra_host(),
        repo_root=ROOT,
    )

    assert description["status"] == "available"
    assert description["defaultProfile"] == "frontier-high"
    assert description["defaultInvocation"]["mode"] == "generic-explicit-profile"
    assert (description["defaultInvocation"]["model"], description["defaultInvocation"]["reasoningEffort"]) == ("gpt-6.2-sol", "high")
    assert description["defaultInvocation"]["omitAgentType"] is True
    assert description["explicitInvocation"] == {
        "mode": "generic-explicit-profile",
        "omitAgentType": True,
        "forkTurns": "none",
    }
    discovered = {
        (option["model"], option["effort"], option["hostCapability"])
        for option in description["options"]
    }
    assert {
        ("gpt-6.3-astra", effort, "capability-unknown")
        for effort in ("medium", "high", "xhigh", "max")
    } <= discovered
    assert {
        ("gpt-6.1-terra", "high", "capability-unknown"),
        ("gpt-6.2-sol", "high", "capability-unknown"),
        ("gpt-6.2-sol", "xhigh", "capability-unknown"),
        ("gpt-6.2-sol", "max", "capability-unknown"),
    } <= discovered
    assert all(option["useCriteria"] for option in description["options"])
    assert description["profession"]["skill"] == "$scientific-software-engineer"
    assert len(description["profession"]["skillSha256"]) == 64
    assert "$scientific-software-engineer" in description["profession"]["instructions"]


def test_ordinary_resolver_uses_generic_for_default_and_explicit_tuple() -> None:
    description = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        _unknown_astra_host(),
        repo_root=ROOT,
    )
    scope = _scientific_scope()

    default = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        caller_rationale="Use the accepted role default.",
        approved_execution_scope=scope,
    )
    explicit = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.3-astra",
        requested_effort="medium",
        caller_rationale="The contract is bounded, clear, and directly testable.", preference_deviation_reason="The bounded written requirements make the requested lower effort sufficient.",
        approved_execution_scope=scope,
        user_approved_launch=True,
    )

    assert default["invocation"]["mode"] == "generic-explicit-profile"
    assert (default["invocation"]["model"], default["invocation"]["reasoningEffort"]) == ("gpt-6.2-sol", "high")
    assert default["invocation"]["omitAgentType"] is True
    assert default["requestedModel"] is None
    assert default["resolvedEffort"] == "high"
    assert explicit["invocation"]["model"] == "gpt-6.3-astra"
    assert explicit["invocation"]["reasoningEffort"] == "medium"
    assert explicit["invocation"]["forkTurns"] == "none"
    assert "agentType" not in explicit["invocation"]
    assert explicit["approvedExecutionScope"] == scope
    assert explicit["profession"] == default["profession"]
    assert explicit["failurePolicy"] == {
        "hostRejection": "E_ORDINARY_NATIVE_SELECTION_REJECTED",
        "executionDrift": "E_ORDINARY_NATIVE_EXECUTION_DRIFT",
        "missingActualMetadata": "unspecified by runtime",
    }
    assert explicit["fallback"] == "none"


def test_analyst_exploration_uses_terra_default_and_keeps_current_medium_choice() -> None:
    host = {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
        "reportedModels": ["gpt-5.6-terra", "gpt-6.2-sol", "gpt-6.1-terra"],
        "reportedEfforts": ["medium", "high"],
        "reportedAgentTypes": ["analyst"],
    }
    description = RESOLVER.describe_ordinary_native_role_options(
        "analyst",
        "exploration",
        host,
        repo_root=ROOT,
    )
    scope = {
        "authority": "parent-dispatcher-only",
        "allowedTools": ["functions.exec"],
        "changeSurface": [],
    }

    assert description["status"] == "available"
    assert description["mutationClass"] == "read-only"
    assert description["defaultProfile"] == "terra-6.1-high"
    assert description["defaultModel"] == "gpt-6.1-terra"
    assert description["defaultEffort"] == "high"
    assert [
        (option["profile"], option["model"], option["effort"])
        for option in description["options"]
    ] == [
        ("terra-6.1-medium", "gpt-6.1-terra", "medium"),
        ("terra-6.1-high", "gpt-6.1-terra", "high"),
        ("frontier-medium", "gpt-6.2-sol", "medium"),
        ("frontier-high", "gpt-6.2-sol", "high"),
    ]

    default = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        caller_rationale="Use the existing analyst default for this bounded exploration.",
        approved_execution_scope=scope,
    )
    explicit = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.1-terra",
        requested_effort="medium",
        caller_rationale="Routine bounded classification favors moderate reasoning.", preference_deviation_reason="Moderate effort covers the deterministic classification oracle.",
        approved_execution_scope=scope,
    )

    assert default["resolvedProfile"] == "terra-6.1-high"
    assert default["resolvedModel"] == "gpt-6.1-terra"
    assert default["resolvedEffort"] == "high"
    assert default["invocation"]["mode"] == "generic-explicit-profile"
    assert default["invocation"]["omitAgentType"] is True
    assert explicit["status"] == "resolved"
    assert explicit["resolvedProfile"] == "terra-6.1-medium"
    assert explicit["resolvedModel"] == "gpt-6.1-terra"
    assert explicit["resolvedEffort"] == "medium"
    assert explicit["invocation"]["mode"] == "generic-explicit-profile"
    assert explicit["invocation"]["forkTurns"] == "none"
    assert "agentType" not in explicit["invocation"]
    assert explicit["failurePolicy"] == default["failurePolicy"]
    assert explicit["fallback"] == "none"
    retired = RESOLVER.resolve_ordinary_native_dispatch(
        description, requested_model="gpt-5.6-terra", requested_effort="medium",
        caller_rationale="A reported retired tuple is still not selectable.",
        approved_execution_scope=scope, user_approved_launch=True,
    )
    assert (retired["status"], retired["stableId"], retired["fallback"]) == (
        "denied", "E_ORDINARY_NATIVE_SELECTION_INVALID", "none",
    )


def test_ordinary_discovery_filters_reported_host_capabilities_and_max_needs_approval() -> None:
    description = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        {
            "explicitModelControl": True,
            "explicitReasoningEffortControl": True,
            "reportedModels": ["gpt-6.3-astra"],
            "reportedEfforts": ["low", "max"],
        },
        repo_root=ROOT,
    )
    assert [(option["effort"], option["hostCapability"]) for option in description["options"]] == [
        ("max", "capability-unknown"),
    ]

    denied = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.3-astra",
        requested_effort="max",
        caller_rationale="Maximum effort was requested.",
        approved_execution_scope=_scientific_scope(),
    )
    admitted = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.3-astra",
        requested_effort="max",
        caller_rationale="The user explicitly approved maximum effort.", preference_deviation_reason="This commissioning case requires a separately explained maximum-depth pass.",
        approved_execution_scope=_scientific_scope(),
        user_approved_max=True,
    )

    assert denied["status"] == "denied"
    assert denied["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
    assert admitted["status"] == "resolved"
    assert admitted["resolvedEffort"] == "max"


def test_every_ordinary_eligibility_edge_has_default_and_astra_options() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    role_catalog = {**policy["roles"], **policy["skillOnlyRoles"]}
    for task_name, role_names in policy["taskRoleEligibility"].items():
        if task_name in {"micro", "mechanical-read", "mechanical"}:
            continue
        task = policy["taskClasses"][task_name]
        for role_name in role_names:
            role = role_catalog[role_name]
            intersection = set(role["allowedProfiles"]) & set(task["admissibleProfiles"])
            assert role["defaultProfile"] in intersection
            assert any(
                policy["profiles"][profile]["codexModel"] == "gpt-6.3-astra"
                for profile in intersection
            ), (task_name, role_name)


def test_empty_post_filter_options_deny_every_eligible_ordinary_role() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    host = {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
        "reportedModels": ["host-model-not-present-in-policy"],
        "reportedEfforts": ["medium"],
    }

    for task_name, role_names in policy["taskRoleEligibility"].items():
        if task_name in {"micro", "mechanical-read", "mechanical"}:
            continue
        for role_name in role_names:
            description = RESOLVER.describe_ordinary_native_role_options(
                role_name,
                task_name,
                host,
                repo_root=ROOT,
            )
            assert description == {
                "schemaVersion": 1,
                "status": "denied",
                "stableId": "E_ORDINARY_NATIVE_SELECTION_INVALID",
                "taskClass": task_name,
                "role": role_name,
                "fallback": "none",
            }, (task_name, role_name)


def test_ordinary_native_cli_projects_explicit_host_controls_without_launching() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(RESOLVER_PATH),
            "--provider",
            "codex",
            "--repo-root",
            str(ROOT),
            "--ordinary-native-action",
            "resolve",
            "--task-class",
            "engineering",
            "--role",
            "scientific-software-engineer",
            "--host-controls",
            "explicit",
            "--requested-model",
            "gpt-6.3-astra",
            "--requested-effort",
            "xhigh",
            "--caller-rationale",
            "Demanding accepted implementation contract.",
            "--preference-deviation-reason", "The demanding proof needs Astra rather than the engineering default.",
            "--approved-scope-json",
            '{"authority":"parent-dispatcher-only","allowedTools":[]}',
            "--user-approved-launch",
            "--json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    decision = json.loads(result.stdout)
    assert decision["status"] == "resolved"
    assert decision["invocation"]["model"] == "gpt-6.3-astra"
    assert decision["invocation"]["reasoningEffort"] == "xhigh"
    assert "agentType" not in decision["invocation"]


def test_skill_only_catalog_resolves_default_and_explicit_choices_without_agent_type() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    expected_roles = set().union(*SKILL_ONLY_BY_TASK.values())
    assert set(policy["skillOnlyRoles"]) == expected_roles

    description = RESOLVER.describe_ordinary_native_role_options(
        "frontend-engineer",
        "engineering",
        _unknown_astra_host(),
        repo_root=ROOT,
    )
    default = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        caller_rationale="Use the policy default for this bounded UI implementation.",
        approved_execution_scope=_scientific_scope(),
        user_approved_launch=True,
    )
    explicit = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.3-astra",
        requested_effort="medium",
        caller_rationale="The accepted UI change is bounded and directly testable.", preference_deviation_reason="Bounded UI behavior makes the requested alternate pair a deliberate fit.",
        approved_execution_scope=_scientific_scope(),
        user_approved_launch=True,
    )

    assert description["roleKind"] == "skill-only"
    assert description["defaultProfile"] == "frontier-high"
    assert description["profession"]["skill"] == "$frontend-engineer"
    assert len(description["profession"]["skillSha256"]) == 64
    assert default["resolvedModel"] == "gpt-6.2-sol"
    assert default["resolvedEffort"] == "high"
    assert default["invocation"]["model"] == "gpt-6.2-sol"
    assert default["invocation"]["reasoningEffort"] == "high"
    assert default["invocation"]["forkTurns"] == "none"
    assert "agentType" not in default["invocation"]
    assert explicit["resolvedModel"] == "gpt-6.3-astra"
    assert explicit["resolvedEffort"] == "medium"
    assert "agentType" not in explicit["invocation"]
    assert explicit["profession"] == default["profession"]


def test_fallback_default_emits_omitted_policy_tuple_without_named_agent_type() -> None:
    host = {**_unknown_astra_host(), "reportedAgentTypes": ["worker"]}
    description = RESOLVER.describe_ordinary_native_role_options(
        "default", "recovery", host, repo_root=ROOT,
    )
    decision = RESOLVER.resolve_ordinary_native_dispatch(
        description, caller_rationale="Use the policy-owned recovery tuple.",
        approved_execution_scope=_scientific_scope(),
    )
    assert description["defaultInvocation"]["mode"] == "generic-explicit-profile"
    assert description["defaultAgentTypeCapability"] == "not-applicable"
    assert description["hostObservation"] == host
    assert decision["status"] == "resolved"
    assert decision["requestedModel"] is None and decision["requestedEffort"] is None
    assert decision["resolvedModel"] == "gpt-6.2-sol"
    assert decision["resolvedEffort"] == "xhigh"
    assert decision["invocation"] == {
        "mode": "generic-explicit-profile", "forkTurns": "none", "omitAgentType": True,
        "model": "gpt-6.2-sol", "reasoningEffort": "xhigh",
        "professionSkill": None,
        "promptPreamble": description["profession"]["instructions"],
    }
    assert decision["profession"] == description["profession"]
    assert decision["approvedExecutionScope"] == _scientific_scope()
    assert decision["fallback"] == "none"
    assert RESOLVER.resolve_role_dispatch(
        "recovery", "default", "enabled", repo_root=ROOT,
    )["status"] == "denied"


@pytest.mark.parametrize("missing", ("model-control", "effort-control", "default-option"))
def test_generic_fallback_default_refuses_missing_required_controls_or_policy_option(missing: str) -> None:
    host = _unknown_astra_host()
    if missing == "model-control":
        host["explicitModelControl"] = False
    elif missing == "effort-control":
        host["explicitReasoningEffortControl"] = False
    description = RESOLVER.describe_ordinary_native_role_options(
        "default", "recovery", host, repo_root=ROOT,
    )
    if missing == "default-option":
        description["options"] = [
            option for option in description["options"]
            if option["profile"] != description["defaultProfile"]
        ]
    decision = RESOLVER.resolve_ordinary_native_dispatch(
        description, caller_rationale="A generic default must retain its explicit tuple.",
        approved_execution_scope=_scientific_scope(),
    )
    assert decision["status"] == "denied"
    assert decision["stableId"] == (
        "E_ORDINARY_NATIVE_SELECTION_INVALID" if missing == "default-option"
        else "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE"
    )
    assert decision["fallback"] == "none"


@pytest.mark.parametrize("bindings", (
    "", 'model = "gpt-6.2-sol"\n', 'model_reasoning_effort = "xhigh"\n',
    'model = "gpt-6.2-sol"\nmodel_reasoning_effort = "xhigh"\n',
    'model = ""\nmodel_reasoning_effort = ""\n',
))
def test_fallback_loader_rejects_empty_or_partial_controls_and_accepts_complete_tuple(
    tmp_path: Path, bindings: str,
) -> None:
    policy = tmp_path / "shared/role-routing-policy.v1.json"
    policy.parent.mkdir()
    policy.write_bytes((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
    agents = tmp_path / "src.codex/agents"
    agents.mkdir(parents=True)
    source = (ROOT / "src.codex/agents/default.toml").read_text(encoding="utf-8")
    unbound = "".join(line for line in source.splitlines(keepends=True)
                      if not line.startswith(("model =", "model_reasoning_effort =")))
    payload = (bindings + unbound).encode("utf-8")
    (agents / "default.toml").write_bytes(payload)
    manifest = json.loads((ROOT / "src.codex/agents/orchestrarium-role-manifest.json").read_bytes())
    manifest["roles"]["default"]["sha256"] = hashlib.sha256(payload).hexdigest()
    (agents / "orchestrarium-role-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = RESOLVER.describe_ordinary_native_role_options(
        "default", "recovery", _unknown_astra_host(), repo_root=tmp_path,
    )
    if '""' in bindings:
        assert result["status"] == "denied"
        assert result["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
    else:
        assert result["status"] == "available"
        selected = RESOLVER.resolve_ordinary_native_dispatch(result, caller_rationale="Test carrier controls", approved_execution_scope=_scientific_scope())
        assert selected["status"] == ("denied" if bindings and bindings.count("\n") == 1 else "resolved")


def test_every_skill_only_role_is_task_eligible_and_uses_current_skill_metadata() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    manifest = json.loads(
        (ROOT / "src.codex" / "agents" / "orchestrarium-role-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    for task_name, expected_roles in SKILL_ONLY_BY_TASK.items():
        assert expected_roles <= set(policy["taskRoleEligibility"][task_name])
        for role_name in expected_roles:
            description = RESOLVER.describe_ordinary_native_role_options(
                role_name,
                task_name,
                _unknown_astra_host(),
                repo_root=ROOT,
            )
            assert description["status"] == "available"
            assert description["roleKind"] == "skill-only"
            assert description["profession"]["skill"] == f"${role_name}"
            assert len(description["profession"]["skillSha256"]) == 64
            assert description["defaultProfile"] in {
                option["profile"] for option in description["options"]
            }
            assert role_name not in manifest["roles"]
            assert not (ROOT / "src.codex" / "agents" / f"{role_name}.toml").exists()


@pytest.mark.parametrize("role_name,task_names,reference_role", (
    ("model-evaluation-specialist", {"exploration", "planning"}, "planner"),
    ("interoperability-engineer", {"exploration", "planning"}, "planner"),
    ("experimental-metrologist", {"critical-design"}, "computational-scientist"),
    ("technical-writer", {"engineering"}, "frontend-engineer"),
))
def test_new_specialist_scope_and_profile_intersection(role_name, task_names, reference_role) -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    reference = {**policy["roles"], **policy["skillOnlyRoles"]}[reference_role]
    role = policy["skillOnlyRoles"][role_name]
    assert role == {key: reference[key] for key in ("defaultProfile", "allowedProfiles")}
    assert role_name not in policy["finalAuthorizingRoles"]
    taxonomy = json.loads((ROOT / "shared/external-role-taxonomy.v1.json").read_bytes())
    assert taxonomy["roles"][role_name] == "none"
    assert {name for name, roles in policy["taskRoleEligibility"].items() if role_name in roles} == task_names
    host = _unknown_astra_host()
    for task in policy["taskClasses"]:
        description = RESOLVER.describe_ordinary_native_role_options(
            role_name, task, host, repo_root=ROOT,
        )
        if task not in task_names:
            assert description["status"] == "denied"
            assert description["fallback"] == "none"
            continue
        expected_profiles = set(role["allowedProfiles"]) & set(policy["taskClasses"][task]["admissibleProfiles"])
        assert description["status"] == "available"
        assert {option["profile"] for option in description["options"]} == expected_profiles
        assert description["roleKind"] == "skill-only"
        assert description["profession"]["skillSha256"] == hashlib.sha256(
            (ROOT / "src.codex" / "skills" / role_name / "SKILL.md").read_bytes()
        ).hexdigest()
        for provider in ("kimi", "grok"):
            denied = RESOLVER.resolve_external_dispatch(provider, task, role_name, repo_root=ROOT)
            assert denied["status"] == "denied"
            assert denied["executionAuthorized"] is False
        assert ("astra-max" in expected_profiles) == (task != "exploration")
        if task == "exploration":
            max_denied = RESOLVER.resolve_ordinary_native_dispatch(
                description, requested_model=policy["profiles"]["astra-max"]["codexModel"],
                requested_effort="max", user_approved_launch=True,
                caller_rationale="Synthetic negative check of the exploration profile boundary.",
                approved_execution_scope={"authority": "parent-dispatcher-only", "allowedTools": [],
                                          "changeSurface": ["one bounded read-only artifact"]},
            )
            assert max_denied["status"] == "denied"
            assert max_denied["fallback"] == "none"
        default_option = next(option for option in description["options"]
                              if option["profile"] == role["defaultProfile"])
        result = RESOLVER.resolve_ordinary_native_dispatch(
            description,
            requested_model=default_option["model"],
            requested_effort=default_option["effort"],
            caller_rationale="Verify the declared specialist's explicit default pair offline.",
            approved_execution_scope={"authority": "parent-dispatcher-only", "allowedTools": [],
                                      "changeSurface": ["one bounded specialist artifact"]},
        )
        assert result["status"] == "resolved"
        assert result["invocation"]["professionSkill"] == "$" + role_name
        assert result["invocation"]["omitAgentType"] is True
        assert result["fallback"] == "none"


def test_product_manager_planning_uses_only_the_existing_skill_only_route(
    tmp_path: Path,
) -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    role_manifest = json.loads(
        (ROOT / "src.codex" / "agents" / "orchestrarium-role-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert policy["skillOnlyRoles"]["product-manager"] == {
        "defaultProfile": "frontier-high",
        "allowedProfiles": [
            "terra-6.1-high",
            "terra-6.1-xhigh",
            "frontier-medium",
            "frontier-high",
            "frontier-xhigh",
            "apex-max",
            "astra-medium",
            "astra-high",
            "astra-xhigh",
            "astra-max",
            "terra-6.1-max",
        ],
    }
    assert policy["taskRoleEligibility"]["planning"].count("product-manager") == 1
    assert {
        task_name
        for task_name, roles in policy["taskRoleEligibility"].items()
        if "product-manager" in roles
    } == {"planning"}
    assert "product-manager" not in policy["roles"]
    assert len(role_manifest["roles"]) == 18
    assert "product-manager" not in role_manifest["roles"]
    assert role_manifest["policySha256"] == hashlib.sha256(
        (ROOT / "shared" / "role-routing-policy.v1.json").read_bytes()
    ).hexdigest()

    host = {
        **_unknown_astra_host(),
        "reportedModels": ["gpt-6.2-sol"],
        "reportedEfforts": ["high"],
        "reportedAgentTypes": [],
    }
    description = RESOLVER.describe_ordinary_native_role_options(
        "product-manager", "planning", host, repo_root=ROOT
    )
    assert description["status"] == "available"
    assert description["roleKind"] == "skill-only"
    assert description["defaultProfile"] == "frontier-high"
    assert [option["profile"] for option in description["options"]] == [
        "frontier-high"
    ]
    assert description["profession"]["skill"] == "$product-manager"
    assert description["profession"]["skillSha256"] == hashlib.sha256(
        (ROOT / "src.codex" / "skills" / "product-manager" / "SKILL.md").read_bytes()
    ).hexdigest()

    selected = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6.2-sol",
        requested_effort="high",
        caller_rationale="Bounded product-priority decision with an explicit recommendation artifact.",
        approved_execution_scope={
            "authority": "parent-dispatcher-only",
            "allowedTools": [],
            "changeSurface": ["one bounded planning recommendation"],
        },
    )
    assert selected["status"] == "resolved"
    assert selected["resolvedProfile"] == "frontier-high"
    assert selected["invocation"] == {
        "mode": "generic-explicit-profile",
        "omitAgentType": True,
        "forkTurns": "none",
        "model": "gpt-6.2-sol",
        "reasoningEffort": "high",
        "professionSkill": "$product-manager",
        "promptPreamble": description["profession"]["instructions"],
    }
    assert selected["fallback"] == "none"

    no_controls = RESOLVER.describe_ordinary_native_role_options(
        "product-manager",
        "planning",
        {
            "explicitModelControl": False,
            "explicitReasoningEffortControl": False,
        },
        repo_root=ROOT,
    )
    controls_denied = RESOLVER.resolve_ordinary_native_dispatch(
        no_controls,
        caller_rationale="Bounded product-priority decision.",
        approved_execution_scope={"changeSurface": ["planning"]},
    )
    assert controls_denied["status"] == "denied"
    assert controls_denied["stableId"] == "E_ORDINARY_NATIVE_CONTROLS_UNAVAILABLE"
    assert controls_denied["fallback"] == "none"

    for task_class in ("exploration", "engineering"):
        denied = RESOLVER.describe_ordinary_native_role_options(
            "product-manager", task_class, _unknown_astra_host(), repo_root=ROOT
        )
        assert denied["status"] == "denied"
        assert denied["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
        assert denied["fallback"] == "none"

    luna = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        requested_model="gpt-6-luna",
        requested_effort="high",
        caller_rationale="Bounded product-priority decision.",
        approved_execution_scope={"changeSurface": ["planning"]},
    )
    assert luna["status"] == "denied"
    assert luna["fallback"] == "none"

    unfiltered = RESOLVER.describe_ordinary_native_role_options(
        "product-manager", "planning", _unknown_astra_host(), repo_root=ROOT
    )
    max_profile = next(
        option for option in unfiltered["options"] if option["profile"] == "apex-max"
    )
    max_denied = RESOLVER.resolve_ordinary_native_dispatch(
        unfiltered,
        requested_model=max_profile["model"],
        requested_effort=max_profile["effort"],
        caller_rationale="Bounded product-priority decision.",
        approved_execution_scope={"changeSurface": ["planning"]},
    )
    assert max_denied["status"] == "denied"
    assert max_denied["fallback"] == "none"

    for provider in ("kimi", "grok"):
        for role in ("product-manager", "lead"):
            external = RESOLVER.resolve_external_dispatch(
                provider, "planning", role, repo_root=ROOT
            )
            assert external["status"] == "denied"
            assert external["stableId"] == f"E_{provider.upper()}_DISPATCH_DENIED"
            assert external["executionAuthorized"] is False
            assert external["independentVerification"] is True
            assert external["fallback"] == "none"

    for provider, task_class, role, expected_status in (
        ("kimi", "planning", "planner", "external-eligible"),
        ("kimi", "review", "qa-engineer", "external-eligible"),
        ("kimi", "engineering", "backend-engineer", "external-eligible"),
        ("grok", "exploration", "analyst", "unavailable"),
        ("grok", "review", "qa-engineer", "unavailable"),
    ):
        neighbor = RESOLVER.resolve_external_dispatch(
            provider, task_class, role, repo_root=ROOT
        )
        assert neighbor["status"] == expected_status
        assert neighbor["executionAuthorized"] is False
        assert neighbor["fallback"] == "none"

    consultant = RESOLVER.resolve_external_dispatch(
        "kimi", "planning", "consultant", repo_root=ROOT
    )
    assert consultant["status"] == "external-eligible"
    assert consultant["executionAuthorized"] is False
    assert consultant["fallback"] == "none"
    consultant_other_task = RESOLVER.resolve_external_dispatch(
        "kimi", "exploration", "consultant", repo_root=ROOT
    )
    assert consultant_other_task["status"] == "denied"
    assert consultant_other_task["stableId"] == "E_KIMI_DISPATCH_DENIED"

    bounded_nonworker = RESOLVER.resolve_external_dispatch(
        "kimi", "engineering", "worker", repo_root=ROOT
    )
    assert bounded_nonworker["status"] == "denied"
    assert bounded_nonworker["stableId"] == "E_KIMI_DISPATCH_DENIED"
    assert bounded_nonworker["executionAuthorized"] is False
    assert bounded_nonworker["fallback"] == "none"

    final_owner = RESOLVER.resolve_external_dispatch(
        "kimi", "review", "security-reviewer", repo_root=ROOT
    )
    assert final_owner["status"] == "denied"
    assert final_owner["stableId"] == "E_KIMI_FINAL_OWNER_DENIED"
    assert final_owner["finalAuthorizingRole"] is True
    assert final_owner["executionAuthorized"] is False
    assert final_owner["fallback"] == "none"

    taxonomy_bytes = (
        ROOT / "shared" / "external-role-taxonomy.v1.json"
    ).read_bytes()
    for fixture_name, role_name in (
        ("taxonomy-none", "knowledge-archivist"),
        ("taxonomy-missing", "worker"),
    ):
        fixture_root = tmp_path / fixture_name
        shared = fixture_root / "shared"
        shared.mkdir(parents=True)
        fixture_policy = json.loads(
            (ROOT / "shared" / "role-routing-policy.v1.json").read_text(
                encoding="utf-8"
            )
        )
        fixture_policy["taskRoleEligibility"]["planning"].append(role_name)
        fixture_taxonomy = json.loads(taxonomy_bytes)
        if fixture_name == "taxonomy-none":
            assert fixture_taxonomy["roles"][role_name] == "none"
        else:
            assert role_name not in fixture_taxonomy["roles"]
        (shared / "role-routing-policy.v1.json").write_text(
            json.dumps(fixture_policy), encoding="utf-8"
        )
        (shared / "external-role-taxonomy.v1.json").write_bytes(taxonomy_bytes)
        for provider in ("kimi", "grok"):
            denied = RESOLVER.resolve_external_dispatch(
                provider, "planning", role_name, repo_root=fixture_root
            )
            assert denied["status"] == "denied"
            assert denied["stableId"] == f"E_{provider.upper()}_DISPATCH_DENIED"
            assert denied["executionAuthorized"] is False
            assert denied["fallback"] == "none"


def test_knowledge_archivist_uses_terra_high_default() -> None:
    description = RESOLVER.describe_ordinary_native_role_options(
        "knowledge-archivist",
        "engineering",
        {
            **_unknown_astra_host(),
            "reportedAgentTypes": ["knowledge-archivist"],
        },
        repo_root=ROOT,
    )
    decision = RESOLVER.resolve_ordinary_native_dispatch(
        description,
        caller_rationale="Use the existing archivist default for bounded lifecycle mutation.",
        approved_execution_scope=_scientific_scope(),
    )

    assert description["defaultProfile"] == "terra-6.1-high"
    assert description["defaultAgentTypeCapability"] == "not-applicable"
    assert decision["status"] == "resolved"
    assert decision["resolvedModel"] == "gpt-6.1-terra"
    assert decision["resolvedEffort"] == "high"
    assert decision["invocation"]["omitAgentType"] is True


def test_factory_defaults_use_approved_models_and_exclude_legacy_terra() -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    roles = {**policy["roles"], **policy["skillOnlyRoles"]}
    sol_defaults = {
        "explorer", "analyst", "planner", "backend-engineer", "qa-engineer",
        "knowledge-archivist", "product-analyst", "ux-designer",
        "frontend-engineer", "qt-ui-engineer", "model-view-engineer",
        "data-engineer", "graphics-engineer", "visualization-engineer",
        "accessibility-reviewer", "ux-reviewer", "ui-test-engineer",
    }
    assert len(sol_defaults) == 17
    for name in sol_defaults:
        role = roles[name]
        profile = policy["profiles"][role["defaultProfile"]]
        assert profile["codexModel"] == ("gpt-6.1-terra" if name in {"explorer", "analyst", "planner", "qa-engineer", "knowledge-archivist"} else "gpt-6.2-sol"), name
        assert profile["effort"] == "high", name
    assert all(
        profile["codexModel"] != "gpt-5.6-terra"
        for profile in policy["profiles"].values()
    )
    assert all("balanced-high" not in role["allowedProfiles"] for role in roles.values())


def test_generic_default_does_not_require_named_agent_type() -> None:
    unknown = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        _unknown_astra_host(),
        repo_root=ROOT,
    )
    reported = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        {**_unknown_astra_host(), "reportedAgentTypes": ["scientific-software-engineer"]},
        repo_root=ROOT,
    )
    absent = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer",
        "engineering",
        {**_unknown_astra_host(), "reportedAgentTypes": ["worker"]},
        repo_root=ROOT,
    )

    unknown_result = RESOLVER.resolve_ordinary_native_dispatch(
        unknown,
        caller_rationale="The host did not enumerate agent types.",
        approved_execution_scope=_scientific_scope(),
    )
    reported_result = RESOLVER.resolve_ordinary_native_dispatch(
        reported,
        caller_rationale="The host reported this named role.",
        approved_execution_scope=_scientific_scope(),
    )
    absent_result = RESOLVER.resolve_ordinary_native_dispatch(
        absent,
        caller_rationale="The host enumerated a list without this role.",
        approved_execution_scope=_scientific_scope(),
    )

    assert unknown["defaultAgentTypeCapability"] == "not-applicable"
    assert reported["defaultAgentTypeCapability"] == "not-applicable"
    assert absent["defaultAgentTypeCapability"] == "not-applicable"
    assert unknown_result["status"] == "resolved"
    assert unknown_result["hostCapability"] == "capability-unknown"
    assert reported_result["hostCapability"] == "capability-unknown"
    assert absent_result["status"] == "resolved"
    assert absent_result["invocation"]["omitAgentType"] is True
    assert absent_result["fallback"] == "none"


def test_ordinary_native_cli_accepts_reported_agent_types() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(RESOLVER_PATH),
            "--provider",
            "codex",
            "--repo-root",
            str(ROOT),
            "--ordinary-native-action",
            "describe",
            "--task-class",
            "engineering",
            "--role",
            "scientific-software-engineer",
            "--host-controls",
            "explicit",
            "--reported-agent-type",
            "scientific-software-engineer",
            "--json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["defaultAgentTypeCapability"] == "not-applicable"


def test_invalid_task_shape_is_typed_denial_for_native_and_skill_only_roles() -> None:
    for role_name in ("scientific-software-engineer", "frontend-engineer"):
        decision = RESOLVER.describe_ordinary_native_role_options(
            role_name,
            [],
            _unknown_astra_host(),
            repo_root=ROOT,
        )
        assert decision["status"] == "denied"
        assert decision["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
        assert decision["fallback"] == "none"


@pytest.mark.parametrize("role,task", (
    ("architecture-reviewer", "review"),
    ("architecture-reviewer", "critical-design"),
    ("security-reviewer", "review"),
    ("security-reviewer", "critical-security"),
))
def test_reviewer_keeps_current_tuple_and_refuses_historical_model(
    role: str, task: str,
) -> None:
    host = {
        **_unknown_astra_host(),
        "reportedModels": ["gpt-5.6-sol", "gpt-6.2-sol"],
        "reportedEfforts": ["xhigh"],
        "reportedAgentTypes": [role],
    }
    description = RESOLVER.describe_ordinary_native_role_options(
        role, task, host, repo_root=ROOT,
    )
    assert description["status"] == "available"
    assert description["defaultProfile"] == "frontier-xhigh"
    assert description["defaultModel"] == "gpt-6.2-sol"
    assert description["defaultEffort"] == "xhigh"
    option = next(option for option in description["options"]
                  if option["profile"] == "frontier-xhigh")
    assert (option["modelTier"], option["model"], option["effort"],
            option["hostCapability"]) == (
        "frontier", "gpt-6.2-sol", "xhigh", "capability-unknown",
    )
    scope = {"authority": "parent-dispatcher-only", "changeSurface": []}
    default = RESOLVER.resolve_ordinary_native_dispatch(
        description, caller_rationale="Preserve the existing reviewer default.",
        approved_execution_scope=scope,
    )
    current = RESOLVER.resolve_ordinary_native_dispatch(
        description, requested_model="gpt-6.2-sol", requested_effort="xhigh",
        caller_rationale="Explicit current read-only reviewer profile.",
        approved_execution_scope=scope,
    )
    assert current["status"] == "resolved"
    assert current["invocation"]["mode"] == "generic-explicit-profile"
    assert current["invocation"]["model"] == "gpt-6.2-sol"
    assert current["invocation"]["reasoningEffort"] == "xhigh"
    assert current["invocation"]["forkTurns"] == "none"
    assert "agentType" not in current["invocation"]
    assert current["profession"] == default["profession"]
    assert current["failurePolicy"] == default["failurePolicy"]
    assert current["fallback"] == "none"
    explicit = RESOLVER.resolve_ordinary_native_dispatch(
        description, requested_model="gpt-5.6-sol", requested_effort="xhigh",
        caller_rationale="Refuse the retired historical reviewer despite a host report.",
        approved_execution_scope=scope,
    )
    assert default["invocation"]["mode"] == "generic-explicit-profile"
    assert default["invocation"]["omitAgentType"] is True
    assert default["resolvedModel"] == "gpt-6.2-sol"
    assert default["resolvedProfile"] == "frontier-xhigh"
    assert (explicit["status"], explicit["stableId"], explicit["fallback"]) == (
        "denied", "E_ORDINARY_NATIVE_SELECTION_INVALID", "none",
    )


def test_historical_review_profile_does_not_expand_roles_tasks_or_efforts() -> None:
    scope = {"authority": "parent-dispatcher-only", "changeSurface": []}
    cases = (
        ("qa-engineer", "review", "xhigh"),
        ("architect", "critical-design", "xhigh"),
        ("security-engineer", "critical-security", "xhigh"),
        ("architecture-reviewer", "engineering", "xhigh"),
        ("architecture-reviewer", "review", "high"),
        ("architecture-reviewer", "review", "max"),
    )
    for role, task, effort in cases:
        description = RESOLVER.describe_ordinary_native_role_options(
            role, task, _unknown_astra_host(), repo_root=ROOT,
        )
        decision = RESOLVER.resolve_ordinary_native_dispatch(
            description, requested_model="gpt-5.6-sol", requested_effort=effort,
            caller_rationale="Probe outside the exact admitted intersection.",
            approved_execution_scope=scope, user_approved_max=True,
        )
        assert decision["status"] == "denied", (role, task, effort)
        assert decision["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
        assert decision["fallback"] == "none"


def test_current_reviewer_profile_keeps_policy_manifest_binding(
    tmp_path: Path,
) -> None:
    policy = tmp_path / "shared/role-routing-policy.v1.json"
    policy.parent.mkdir()
    policy.write_bytes((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
    agents = tmp_path / "src.codex/agents"
    agents.mkdir(parents=True)
    for name in ("architecture-reviewer.toml", "orchestrarium-role-manifest.json"):
        (agents / name).write_bytes((ROOT / "src.codex/agents" / name).read_bytes())
    host = {**_unknown_astra_host(),
            "reportedModels": ["gpt-6.2-sol"], "reportedEfforts": ["xhigh"]}
    coherent = RESOLVER.describe_ordinary_native_role_options(
        "architecture-reviewer", "review", host, repo_root=tmp_path,
    )
    assert coherent["status"] == "available"
    assert [option["profile"] for option in coherent["options"]] == ["frontier-xhigh"]
    manifest_path = agents / "orchestrarium-role-manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["policySha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    stale = RESOLVER.describe_ordinary_native_role_options(
        "architecture-reviewer", "review", host, repo_root=tmp_path,
    )
    assert stale["status"] == "denied"
    assert stale["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
    assert stale["fallback"] == "none"


def _supervised_luna_host() -> dict:
    """Full synthetic catalog matching the current host's disclosed controls."""
    return {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
        "reportedModels": [
            "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6.3-astra", "gpt-6-sol", "gpt-6-luna", "gpt-5.6-sol",
        ],
        "reportedEfforts": ["low", "medium", "high", "xhigh", "max", "ultra"],
        "reportedAgentTypes": [
            "algorithm-scientist", "analyst", "architect", "architecture-reviewer",
            "backend-engineer", "computational-scientist", "default", "explorer",
            "knowledge-archivist", "mechanical-scout", "mechanical-worker", "planner",
            "platform-engineer", "qa-engineer", "scientific-software-engineer",
            "security-engineer", "security-reviewer", "worker",
        ],
    }


def test_explicit_native_algorithm_evidence_review_preserves_route_boundaries() -> None:
    host = {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
        "reportedModelEfforts": {
            "gpt-6.2-sol": ["high", "xhigh", "max"],
            "gpt-6.1-terra": ["high", "xhigh", "max"],
            "gpt-6.3-astra": ["medium", "high", "xhigh", "max"],
            "gpt-6-luna": ["high", "xhigh"],
        },
    }
    policy, _ = RESOLVER.load_role_policy(ROOT)
    # The independently required generic reviews and the already admitted
    # algorithm formulation route remain distinct from domain review.
    for role, task in (("qa-engineer", "review"), ("architecture-reviewer", "review"),
                       ("algorithm-scientist", "critical-design")):
        existing = RESOLVER.describe_ordinary_native_role_options(
            role, task, host, repo_root=ROOT)
        assert existing["status"] == "available", (role, task)
        assert existing["role"] == role and existing["taskClass"] == task
    checkpoint = RESOLVER._critical_checkpoint_selection({
        "checkpoint": "delivery", "artifactSha256": "a" * 64,
        "risks": ["shared-contract"], "materialDissent": False})
    assert checkpoint["role"] == "architecture-reviewer"
    assert checkpoint["assignment"] == "independent-review"

    # A declared algorithm profession is local to the native review route;
    # no generic role, alias, producer task or external role is newly admitted.
    for role, task in (("worker", "review"), ("algorithmist", "review"),
                       ("algorithm-scientist", "engineering"),
                       ("algorithm-scientist", "planning")):
        denied = RESOLVER.describe_ordinary_native_role_options(
            role, task, host, repo_root=ROOT)
        assert denied["status"] == "denied" and denied["fallback"] == "none"
    assert "algorithm-scientist" not in policy["taskRoleEligibility"]["review"]
    for provider in ("kimi", "grok"):
        external = RESOLVER.resolve_external_dispatch(
            provider, "review", "algorithm-scientist", repo_root=ROOT)
        assert external["status"] == "denied"
        assert external["executionAuthorized"] is False and external["fallback"] == "none"

    described = RESOLVER.describe_ordinary_native_role_options(
        "algorithm-scientist", "review", host, repo_root=ROOT)
    assert described["status"] == "available", described
    assert (described["taskClass"], described["role"], described["roleKind"],
            described["mutationClass"]) == ("review", "algorithm-scientist", "native", "read-only")
    assert described["profession"]["skill"] == "$algorithm-scientist"
    assert described["defaultProfile"] == "astra-high"
    # Selection is not execution. This synthetic scope is only fixture input.
    scope = {"readOnly": True, "purpose": "independent algorithm evidence fixture"}
    decision = RESOLVER.resolve_ordinary_native_dispatch(
        described, caller_rationale="Explicit bounded algorithm domain review.",
        approved_execution_scope=scope)
    assert decision["status"] == "resolved"
    assert decision["invocation"]["professionSkill"] == "$algorithm-scientist"
    assert decision["approvedExecutionScope"] == scope and decision["fallback"] == "none"
    for args in ({"approved_execution_scope": {}},
                 {"approved_execution_scope": scope, "requested_model": "gpt-6-luna",
                  "requested_effort": "high"}):
        denied = RESOLVER.resolve_ordinary_native_dispatch(
            described, caller_rationale="Ineligible scope or profile fixture.", **args)
        assert denied["status"] == "denied" and denied["fallback"] == "none"
        assert "invocation" not in denied


@pytest.mark.parametrize("invalid", ("value", "skill-only", "not-domain", "duplicate"))
def test_loader_rejects_native_review_metadata_outside_native_read_only_role(
        tmp_path: Path, invalid: str) -> None:
    policy = json.loads((ROOT / "shared/role-routing-policy.v1.json").read_bytes())
    algorithm = policy["roles"]["algorithm-scientist"]
    if invalid == "value":
        algorithm["nativeReviewEligible"] = "true"
    elif invalid == "skill-only":
        policy["skillOnlyRoles"]["consultant"]["nativeReviewEligible"] = True
    elif invalid == "not-domain":
        policy["roles"]["backend-engineer"]["nativeReviewEligible"] = True
    else:
        algorithm["nativeReviewEligible"] = True
        policy["taskRoleEligibility"]["review"].append("algorithm-scientist")
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "role-routing-policy.v1.json").write_text(json.dumps(policy), encoding="utf-8")
    with pytest.raises(ValueError, match="E_ROLE_POLICY_INVALID: native review"):
        RESOLVER.load_role_policy(tmp_path)


def test_explicit_native_scientific_conformance_review_preserves_route() -> None:
    host = {
        "explicitModelControl": True,
        "explicitReasoningEffortControl": True,
        "reportedModelEfforts": {
            "gpt-6.2-sol": ["high", "xhigh", "max"],
            "gpt-6.3-astra": ["medium", "high", "xhigh", "max"],
            "gpt-6-luna": ["high", "xhigh"],
        },
    }
    policy, _ = RESOLVER.load_role_policy(ROOT)
    role = "computational-scientist"
    # The existing scientific formulation role stays selectable; the conformance
    # assignment is a separate explicit review of accepted model evidence.
    modeling = RESOLVER.describe_ordinary_native_role_options(
        role, "critical-design", host, repo_root=ROOT)
    assert modeling["status"] == "available"
    assert modeling["taskClass"] == "critical-design"
    assert "scientific-conformance-review" in (
        ROOT / "src.codex/skills/computational-scientist/SKILL.md"
    ).read_text(encoding="utf-8")
    assert role not in policy["taskRoleEligibility"]["review"]
    wrong = RESOLVER.describe_ordinary_native_role_options(
        role, "engineering", host, repo_root=ROOT)
    assert wrong["status"] == "denied" and wrong["fallback"] == "none"
    for provider in ("kimi", "grok"):
        external = RESOLVER.resolve_external_dispatch(provider, "review", role, repo_root=ROOT)
        assert external["status"] == "denied"
        assert external["executionAuthorized"] is False and external["fallback"] == "none"

    described = RESOLVER.describe_ordinary_native_role_options(
        role, "review", host, repo_root=ROOT)
    assert described["status"] == "available", described
    assert (described["taskClass"], described["role"], described["roleKind"],
            described["mutationClass"]) == ("review", role, "native", "read-only")
    assert described["profession"]["skill"] == "$computational-scientist"
    assert described["defaultProfile"] == "astra-high"
    # Only a synthetic selection fixture; no runtime execution or authority.
    scope = {"readOnly": True, "purpose": "independent scientific conformance fixture"}
    decision = RESOLVER.resolve_ordinary_native_dispatch(
        described, caller_rationale="Explicit independent scientific-conformance review.",
        approved_execution_scope=scope)
    assert decision["status"] == "resolved"
    assert decision["invocation"]["professionSkill"] == "$computational-scientist"
    assert decision["approvedExecutionScope"] == scope and decision["fallback"] == "none"
    for args in ({"approved_execution_scope": {}},
                 {"approved_execution_scope": scope, "requested_model": "gpt-6-luna",
                  "requested_effort": "high"}):
        refused = RESOLVER.resolve_ordinary_native_dispatch(
            described, caller_rationale="Ineligible scientific review scope/profile fixture.",
            **args)
        assert refused["status"] == "denied" and refused["fallback"] == "none"
        assert "invocation" not in refused


@pytest.mark.parametrize("task", ("exploration", "engineering"))
@pytest.mark.parametrize("effort", ("high", "xhigh"))
def test_supervised_luna_producers_use_ordinary_explicit_route_keep_defaults(
    task: str, effort: str,
) -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    host = _supervised_luna_host()
    scope = {"authority": "parent-dispatcher-only", "purpose": "supervised producer pilot"}
    luna_profile = f"luna-{effort}"
    task_profiles = policy["taskClasses"][task]["admissibleProfiles"]
    eligible_roles = policy["taskRoleEligibility"][task]
    assert luna_profile in task_profiles
    excluded = (
        {"model-evaluation-specialist", "interoperability-engineer"}
        if task == "exploration" else set()
    )
    witnesses = (
        {
            "explorer": (True, "terra-6.1-high"),
            "analyst": (True, "terra-6.1-high"),
            "product-analyst": (True, "frontier-high"),
            "model-evaluation-specialist": (False, "terra-6.1-high"),
            "interoperability-engineer": (False, "terra-6.1-high"),
        }
        if task == "exploration" else {"technical-writer": (True, "frontier-high")}
    )
    assert set(witnesses) <= set(eligible_roles)
    for role in eligible_roles:
        expected_profile = policy["roles"].get(role, policy["skillOnlyRoles"].get(role))
        luna_admitted = (
            luna_profile in task_profiles and luna_profile in expected_profile["allowedProfiles"]
        )
        selected_profile = expected_profile.get("taskDefaultProfiles", {}).get(
            task, expected_profile["defaultProfile"],
        )
        # Existing supervised producers remain positive witnesses; task eligibility
        # alone is not permission to select a profile outside the role contract.
        assert luna_admitted == (role not in excluded), role
        if role in witnesses:
            assert (luna_admitted, selected_profile) == witnesses[role], role
        description = RESOLVER.describe_ordinary_native_role_options(
            role, task, host, repo_root=ROOT,
        )
        assert description["status"] == "available", role
        assert description["hostObservation"] == host
        options = [option for option in description["options"] if option["profile"] == luna_profile]
        assert bool(options) == luna_admitted, role
        default = RESOLVER.resolve_ordinary_native_dispatch(
            description, caller_rationale="Preserve the existing omitted default.",
            approved_execution_scope=scope,
        )
        selection = {
            "requested_model": "gpt-6-luna",
            "requested_effort": effort,
            "caller_rationale": "Accepted bounded contract; supervise time to verified result.",
            "preference_deviation_reason": "Use the bounded Luna pilot rather than the profession default; the test oracle is explicit.",
            "approved_execution_scope": scope,
        }
        explicit = RESOLVER.resolve_ordinary_native_dispatch(description, **selection)
        assert default["status"] == "resolved", role
        assert default["resolvedProfile"] == selected_profile, role
        assert (default["resolvedModel"], default["resolvedEffort"]) == (policy["profiles"][selected_profile]["codexModel"], policy["profiles"][selected_profile]["effort"]), role
        assert default["profession"] == description["profession"]
        assert default["approvedExecutionScope"] == scope
        assert default["fallback"] == "none"
        assert default["invocation"]["forkTurns"] == "none"
        assert default["invocation"]["omitAgentType"] is True
        assert "agentType" not in default["invocation"]
        if not luna_admitted:
            approved = RESOLVER.resolve_ordinary_native_dispatch(
                description, **selection, user_approved_launch=True,
            )
            for denied in (explicit, approved):
                assert denied["status"] == "denied", role
                assert denied["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
                assert denied["fallback"] == "none"
                assert "invocation" not in denied
            continue
        assert any(option["useCriteria"] for option in options), role
        assert explicit["status"] == "resolved", role
        assert explicit["resolvedProfile"] == luna_profile
        assert explicit["invocation"]["mode"] == "generic-explicit-profile"
        assert explicit["invocation"]["model"] == "gpt-6-luna"
        assert explicit["invocation"]["reasoningEffort"] == effort
        assert explicit["invocation"]["forkTurns"] == "none"
        assert "agentType" not in explicit["invocation"]
        assert explicit["profession"] == default["profession"] == description["profession"]
        assert explicit["approvedExecutionScope"] == scope
        assert explicit["failurePolicy"] == default["failurePolicy"]
        assert explicit["fallback"] == "none"


@pytest.mark.parametrize("effort", ("high", "xhigh"))
def test_supervised_luna_does_not_admit_protected_tasks(effort: str) -> None:
    policy, _ = RESOLVER.load_role_policy(ROOT)
    scope = {"authority": "parent-dispatcher-only", "purpose": "protected task probe"}
    for task in ("planning", "review", "critical-design", "critical-security", "recovery"):
        assert f"luna-{effort}" not in policy["taskClasses"][task]["admissibleProfiles"]
        for role in policy["taskRoleEligibility"][task]:
            description = RESOLVER.describe_ordinary_native_role_options(
                role, task, _supervised_luna_host(), repo_root=ROOT,
            )
            decision = RESOLVER.resolve_ordinary_native_dispatch(
                description, requested_model="gpt-6-luna", requested_effort=effort,
                caller_rationale="Confirm the producer pilot cannot cross protected gates.",
                approved_execution_scope=scope,
            )
            assert decision["status"] == "denied", (task, role)
            assert decision["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
            assert decision["fallback"] == "none"


def test_supervised_luna_does_not_admit_other_efforts() -> None:
    scope = {"authority": "parent-dispatcher-only", "purpose": "unsupported effort probe"}
    for effort in ("low", "medium", "ultra"):
        description = RESOLVER.describe_ordinary_native_role_options(
            "backend-engineer", "engineering", _supervised_luna_host(), repo_root=ROOT,
        )
        decision = RESOLVER.resolve_ordinary_native_dispatch(
            description, requested_model="gpt-6-luna", requested_effort=effort,
            caller_rationale="Below-minimum and unsupported ordinary Luna efforts remain denied.",
            approved_execution_scope=scope, user_approved_max=True,
        )
        assert decision["status"] == "denied", effort
        assert decision["fallback"] == "none"


@pytest.mark.parametrize("drift", ("malformed-policy", "mixed-manifest", "custom-role", "owned-instructions"))
def test_supervised_luna_keeps_input_pairing_and_preserves_refused_bytes(
    tmp_path: Path, drift: str,
) -> None:
    paths = (
        "shared/role-routing-policy.v1.json",
        "src.codex/agents/orchestrarium-role-manifest.json",
        "src.codex/agents/backend-engineer.toml",
    )
    for name in paths:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    coherent = RESOLVER.describe_ordinary_native_role_options(
        "backend-engineer", "engineering", _supervised_luna_host(), repo_root=tmp_path,
    )
    assert coherent["status"] == "available"
    assert any(option["profile"] == "luna-high" for option in coherent["options"])
    if drift == "malformed-policy":
        (tmp_path / paths[0]).write_bytes(b"{}\n")
    elif drift == "mixed-manifest":
        path = tmp_path / paths[1]
        manifest = json.loads(path.read_bytes())
        manifest["policySha256"] = "0" * 64
        path.write_text(json.dumps(manifest), encoding="utf-8")
    elif drift == "custom-role":
        path = tmp_path / paths[2]
        path.write_bytes(path.read_bytes() + b"# user-owned customization\n")
    else:
        path = tmp_path / paths[2]
        payload = path.read_bytes()
        marker = b'developer_instructions = """'
        assert marker in payload
        path.write_bytes(payload.replace(marker, marker + b"Changed owned instructions. ", 1))
    before = {name: (tmp_path / name).read_bytes() for name in paths}
    refused = RESOLVER.describe_ordinary_native_role_options(
        "backend-engineer", "engineering", _supervised_luna_host(), repo_root=tmp_path,
    )
    assert refused["status"] == ("available" if drift == "custom-role" else "denied")
    if drift != "custom-role":
        assert refused["stableId"] == "E_ORDINARY_NATIVE_SELECTION_INVALID"
    assert refused["fallback"] == "none"
    assert {name: (tmp_path / name).read_bytes() for name in paths} == before



@pytest.mark.parametrize("model,effort,requires_approval", [
    ("gpt-6.3-astra", "high", False), ("gpt-6.3-astra", "max", True),
    ("gpt-6.1-terra", "max", True), ("gpt-6-luna", "max", True),
    ("gpt-6.2-sol", "max", True),
])
def test_individual_launch_projection_uses_one_effective_tuple_guard(model, effort, requires_approval):
    description = RESOLVER.describe_ordinary_native_role_options(
        "scientific-software-engineer", "engineering", _unknown_astra_host(), repo_root=ROOT)
    inputs = dict(requested_model=model, requested_effort=effort,
                  caller_rationale="Synthetic exact-launch receiving projection, not a genuine user grant.", preference_deviation_reason="Exercise each separately authorized alternate without changing the default.",
                  approved_execution_scope=_scientific_scope())
    # Both projections satisfy Max. Neither is needed for in-scope Astra High.
    for flags in ({}, {"user_approved_launch": True}, {"user_approved_max": True}):
        selected = RESOLVER.resolve_ordinary_native_dispatch(description, **flags, **inputs)
        if requires_approval and not flags:
            assert selected["status"] == "denied"
            assert selected["configurationDiagnostic"]["reason"] == "individual-launch-approval-required"
            assert selected["fallback"] == "none" and "invocation" not in selected
            continue
        assert selected["status"] == "resolved", selected
        assert (selected["invocation"]["model"], selected["invocation"]["reasoningEffort"]) == (model, effort)
        assert selected["approvedExecutionScope"] == inputs["approved_execution_scope"]
        assert selected["astraTaskAuthorization"] is None


def test_sol_default_preserves_current_terra_medium_choice():
    host = {"explicitModelControl": True, "explicitReasoningEffortControl": True,
            "reportedModels": ["gpt-6.1-terra", "gpt-6.2-sol", "gpt-5.6-terra"],
            "reportedEfforts": ["low", "medium", "high", "xhigh", "max", "ultra"]}
    description = RESOLVER.describe_ordinary_native_role_options("backend-engineer", "engineering", host, repo_root=ROOT)
    assert description["defaultModel"] == "gpt-6.2-sol"
    assert all(option["effort"] != "low" for option in description["options"])
    decision = RESOLVER.resolve_ordinary_native_dispatch(description,
        requested_model="gpt-6.1-terra", requested_effort="medium",
        caller_rationale="Actual task fit and whole verified-result economics, not the host default.", preference_deviation_reason="Terra Medium is sufficient for this bounded variant rather than the stronger default.",
        approved_execution_scope=_scientific_scope())
    assert decision["status"] == "resolved", decision
    assert decision["resolvedProfile"] == "terra-6.1-medium"
    assert decision["invocation"]["model"] == "gpt-6.1-terra"
    assert decision["invocation"]["reasoningEffort"] == "medium"
    assert description["defaultEffort"] == "high"
    assert all(option["model"] != "gpt-5.6-terra" for option in description["options"])


@pytest.mark.parametrize("model,effort", [("gpt-6.1-terra", "low"), ("gpt-6-luna", "medium"), ("gpt-6.3-astra", "low"), ("gpt-6.2-astra", "low")])
def test_raw_description_and_explicit_low_cannot_use_approval_to_lower_minimum(model, effort):
    original = RESOLVER.describe_ordinary_native_role_options("backend-engineer", "engineering", _unknown_astra_host(), repo_root=ROOT)
    # JSON/plain description compatibility is not runtime/authority attestation.
    raw = json.loads(json.dumps(original))
    raw.update(defaultModel=model, defaultEffort=effort)
    denied = RESOLVER.resolve_ordinary_native_dispatch(raw,
        caller_rationale="Synthetic raw-description floor falsifier.",
        approved_execution_scope=_scientific_scope(), user_approved_launch=True)
    assert denied["status"] == "denied", denied
    explicit = RESOLVER.resolve_ordinary_native_dispatch(original,
        requested_model=model, requested_effort=effort,
        caller_rationale="An approval projection cannot lower the admitted minimum.",
        approved_execution_scope=_scientific_scope(), user_approved_launch=True)
    assert explicit["status"] == "denied", explicit


@pytest.mark.parametrize("role,task", [("backend-engineer", "engineering"), ("planner", "planning"), ("qa-engineer", "review")])
def test_public_role_option_order_is_advisory_and_retains_scientific_choice(role, task):
    description = RESOLVER.describe_ordinary_native_role_options(role, task, _unknown_astra_host(), repo_root=ROOT)
    assert description["status"] == "available"
    options = description["options"]
    positions = {option["profile"]: index for index, option in enumerate(options)}
    for current in ("terra-6.1-high", "terra-6.1-xhigh"):
        assert all(positions[current] < index for index, option in enumerate(options) if option["model"] == "gpt-6.3-astra")
    agreement = [index for index, option in enumerate(options) if option["model"] == "gpt-6.3-astra" or option["effort"] == "max"]
    ordinary = [index for index, option in enumerate(options) if option["model"] != "gpt-6.3-astra" and option["effort"] != "max"]
    assert max(ordinary) < min(agreement)
    science = RESOLVER.resolve_ordinary_native_dispatch(description,
        requested_model="gpt-6.2-sol", requested_effort="high",
        caller_rationale="The actual scientific/complex-code commission fits primary Sol despite advisory presentation order.", preference_deviation_reason="Use Sol for the scoped code review rather than the recommended scientific pair.",
        approved_execution_scope=_scientific_scope())
    assert science["status"] == "resolved", science
    assert science["resolvedModel"] == "gpt-6.2-sol"
