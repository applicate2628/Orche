"""Effective model-launch invariants; caller assertions are not user consent.

Provider/profile/role/host admission and genuine one-attempt receiving remain
with their actual owners. This module has no runtime or filesystem dependency.
"""
from __future__ import annotations


import re


# Compatibility admission for callers without a bound native role policy. A host
# report does not extend this catalogue or confer a launch grant.
CURRENT_CODEX_FAMILY_MODELS = frozenset({
    "gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.3-astra",
})
_CODEX_REVISION = re.compile(r"gpt-([1-9][0-9]*(?:\.(?:0|[1-9][0-9]*))*)-(astra|sol|terra|luna)")


def _codex_revision(model: str) -> tuple[str, tuple[int, ...]] | None:
    match = _CODEX_REVISION.fullmatch(model)
    if match is None:
        return None
    parts = [int(part) for part in match[1].split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return match[2], tuple(parts)


def newest_unadmitted_successor(model: str, reported_models, native_models: frozenset[str]) -> str | None:
    """Detect a newer same-family observed name without extending catalogue admission."""
    baseline = _codex_revision(model)
    if baseline is None:
        return None
    newest = None
    for candidate in reported_models:
        if candidate in native_models:
            continue
        try:
            revision = _codex_revision(candidate)
        except ValueError:
            # A malformed or unrepresentably long reported version is not a revision.
            continue
        if revision is not None and revision[0] == baseline[0] and revision[1] > baseline[1]:
            newest = candidate
            baseline = revision
    return newest


def native_codex_model_lineages(upgrades: dict[str, str]) -> dict[str, tuple[str, ...]]:
    """Compile one authored, rooted successor chain per affected Codex family."""
    family_nodes: dict[str, set[str]] = {}
    predecessors: dict[str, str] = {}
    for old, new in upgrades.items():
        a, b = _codex_revision(old), _codex_revision(new)
        if a is None or b is None or a[0] != b[0] or not a[1] < b[1]:
            raise ValueError("invalid Codex successor edge")
        if new in predecessors:
            raise ValueError("ambiguous Codex successor predecessor")
        predecessors[new] = old
        family_nodes.setdefault(a[0], set()).update((old, new))

    lineages = {model: (model,) for model in CURRENT_CODEX_FAMILY_MODELS}
    for nodes in family_nodes.values():
        roots = nodes - predecessors.keys()
        if len(roots) != 1 or not roots <= CURRENT_CODEX_FAMILY_MODELS:
            raise ValueError("Codex successor chain requires one admitted root")
        chain = [next(iter(roots))]
        while chain[-1] in upgrades:
            chain.append(upgrades[chain[-1]])
        lineage = tuple(chain)
        lineages.update((model, lineage) for model in lineage)
    return lineages

class NewerExternalSolNotAdmitted(ValueError):
    def __init__(self, observed_model: str):
        self.observed_model = observed_model
        super().__init__("newer-model-not-admitted")


def latest_external_sol(effort: str, reported: dict[str, list[str]] | None = None) -> str:
    """Select by numeric generation within the external catalogue; a host report cannot admit a model.

    Omitting the report produces a compatibility preference, not an availability claim.
    """
    if effort not in {"high", "xhigh"}:
        raise ValueError("unsupported external Sol family profile")
    catalogue = [
        (revision[1], model) for model in CURRENT_CODEX_FAMILY_MODELS
        if (revision := _codex_revision(model)) is not None and revision[0] == "sol"
    ]
    candidates = [(revision, model) for revision, model in catalogue
                  if reported is None or effort in reported.get(model, ())]
    if reported is not None and catalogue:
        successor = newest_unadmitted_successor(
            max(candidates or catalogue)[1],
            (item for item, efforts in reported.items() if effort in efforts),
            CURRENT_CODEX_FAMILY_MODELS,
        )
        if successor is not None:
            raise NewerExternalSolNotAdmitted(successor)
    if not candidates:
        raise ValueError("no admitted external Sol model at the requested effort")
    return max(candidates)[1]


def launch_requirements(provider: str, model: str, effort: str, *,
                        native_models: frozenset[str] | None = None) -> tuple[str | None, bool]:
    """Return a forbidden-choice reason and whether individual agreement is needed."""
    if not all(type(value) is str and value for value in (provider, model, effort)):
        return "effective-choice-incomplete", False
    family = None
    if provider == "codex" and model.lower().startswith("gpt-"):
        catalogue = CURRENT_CODEX_FAMILY_MODELS if native_models is None else native_models
        revision = _codex_revision(model) if model in catalogue else None
        if revision is None:
            return "model-generation-not-admitted", False
        family = revision[0]
    if effort == "low":
        return "low-not-admitted", False
    if effort == "ultra":
        return "automatic-delegation-effort-not-admitted", False
    if family is None:
        # Only an admitted catalogue can establish family. A selector on its
        # own (including a registry-qualified one) can require a hold, never
        # transfer a grant. A later SDK profile readback is not preflight.
        claim = _CODEX_REVISION.fullmatch(model.rsplit("/", 1)[-1].lower())
        if claim is not None and claim[2] == "astra":
            return "astra-family-binding-required", False
    if family == "astra" and effort not in {"medium", "high", "xhigh", "max"}:
        return "astra-effort-not-admitted", False
    if family == "luna" and effort not in {"high", "xhigh", "max"}:
        return "luna-minimum-high", False
    if family == "terra" and effort not in {"medium", "high", "xhigh", "max"}:
        return "terra-minimum-medium", False
    return None, effort == "max"


def qualify_launch(provider: str, model: str, effort: str, *,
                   user_approved_launch: bool = False,
                   user_approved_max: bool = False,
                   task_class: str | None = None,
                   astra_task_authorization: dict | None = None,
                   native_models: frozenset[str] | None = None) -> str | None:
    """Qualify the table rule only; a True assertion never creates a human grant."""
    reason, needs_agreement = launch_requirements(provider, model, effort, native_models=native_models)
    if reason is not None:
        return reason
    if needs_agreement and not (
        user_approved_launch is True or (effort == "max" and user_approved_max is True)
    ):
        return "individual-launch-approval-required"
    # Optional legacy evidence is never required merely to choose an ordinary
    # model, and its presence never creates authority. Honor the actual model
    # and task boundary when provided; a separate effort approval is not a
    # substitute for renewed scope. Other permissions remain caller-owned.
    if provider == "codex" and model.endswith("-astra") and astra_task_authorization is not None:
        grant = astra_task_authorization
        if not (
            type(grant) is dict
            and type(task_class) is str
            and task_class in {"critical-design", "critical-security", "review"}
            and type(granted_model := grant.get("model", "gpt-6.2-astra")) is str
            and granted_model == model
            and grant.get("taskClass") == task_class
            and all(type(grant.get(key)) is str and grant[key].strip()
                    for key in ("scope", "approvalReference"))
        ):
            return "astra-task-authorization-mismatch"
    return None
