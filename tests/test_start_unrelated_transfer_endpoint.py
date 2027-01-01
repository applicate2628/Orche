"""Ordinary start is independent of a proven disjoint transfer endpoint defect."""
from unittest.mock import patch

import pytest

from test_legacy_obligation_migration import (
    load_validator, run_transfer, successor_status, transfer_fixture,
    without_transfer_relations,
)


def _setup(tmp_path):
    fixture = transfer_fixture(tmp_path)
    module, root = fixture["lifecycle"], fixture["root"]
    receipt = run_transfer(fixture)
    validator = load_validator()
    assert validator.validate_obligation_transfer_ownership(root) == []
    slug = "independent-start"
    candidate = module.create_candidate(root, slug,
        b"Task: Independent observation.\nNext action: Start.\nupdated: 2026-08-18T00:04:00Z\n")
    proposal = without_transfer_relations(successor_status(fixture["slug"], fixture["operationId"])
        ).replace(b"Resolve the inherited obligation.", b"Independent observation.")
    assert module._validate_started_transfer_relation(candidate.read_bytes(), proposal) is None
    module._validate_active_status_bytes(proposal)
    successor = root / "work-items" / "backlog" / (fixture["successorSlug"] + ".md")
    archive = root.joinpath(*receipt["archivePath"].split("/"))
    retained = {p: p.read_bytes() for p in (archive / "lifecycle-transition-receipt.json", archive / "agent-runs.jsonl")}
    assert receipt["requestSuccessorSlug"] == fixture["successorSlug"] != slug
    return fixture, module, root, validator, slug, candidate, proposal, successor, retained


def test_unrelated_ordinary_start_preserves_transfer_endpoint_diagnostic(tmp_path):
    fixture, module, root, validator, slug, candidate, proposal, successor, retained = _setup(tmp_path)
    # Exact saved RED fixture: prior archive and receipt are actual stock
    # settled inputs. Only the different endpoint loses both relation fields.
    successor_data = without_transfer_relations(successor.read_bytes())
    successor.write_bytes(successor_data)
    module.refresh_readme(root)
    errors = validator.validate_obligation_transfer_ownership(root)
    assert len(errors) == 1
    assert errors[0].startswith("WI-OBLIGATION-TRANSFER-OWNER:")
    assert "current owner relation differs" in errors[0]

    # The affected endpoint and full validator must remain strict.
    with pytest.raises(module.LifecycleError) as refused:
        module.start_item(root, fixture["successorSlug"], without_transfer_relations(
            successor_status(fixture["slug"], fixture["operationId"])))
    assert refused.value.failure_id == "WI-OBLIGATION-TRANSFER-OWNER"
    assert successor.read_bytes() == successor_data
    candidate_before = candidate.read_bytes()
    assert module.resolve_category(root, "work-item:" + slug) == candidate

    observations = []
    active = module.start_item(root, slug, proposal, observations_out=observations)
    assert active == root / "work-items" / "active" / slug
    assert (active / "admission.md").read_bytes() == candidate_before
    assert (active / "status.md").read_bytes() == proposal
    assert not candidate.exists()
    assert successor.read_bytes() == successor_data
    assert all(p.read_bytes() == data for p, data in retained.items())
    assert validator.validate_obligation_transfer_ownership(root) == errors
    assert len(observations) == 1 and observations[0].startswith(errors[0])
    assert fixture["successorSlug"] in observations[0] and fixture["operationId"] in observations[0]
    assert "full audit remains strict" in observations[0]


@pytest.mark.parametrize("mode", ["partial", "missing", "changed"])
def test_unrelated_start_cannot_ignore_unknown_or_changed_transfer_endpoint(tmp_path, mode):
    fixture, module, root, validator, slug, candidate, proposal, successor, retained = _setup(tmp_path)
    original = successor.read_bytes()
    candidate_before = candidate.read_bytes()
    observations = []
    if mode == "partial":
        changed = b"".join(line for line in original.splitlines(keepends=True)
                           if not line.startswith(b"Obligation-transfer:"))
        successor.write_bytes(changed)
    elif mode == "missing":
        changed = None
        successor.unlink()
    else:
        successor.write_bytes(without_transfer_relations(original))
        changed = successor.read_bytes().replace(b"Task:", b"task:", 1)
        assert changed != successor.read_bytes() and len(changed) == successor.stat().st_size

    prior_preflight = module._preflight_readme
    def after_preflight(*args, **kwargs):
        result = prior_preflight(*args, **kwargs)
        # The actual scoped owner has already captured its warning endpoint.
        successor.write_bytes(changed)
        return result

    from contextlib import nullcontext
    fault = patch.object(module, "_preflight_readme", after_preflight) if mode == "changed" else nullcontext()
    with fault, pytest.raises(module.LifecycleError) as refused:
        module.start_item(root, slug, proposal, observations_out=observations)
    if mode in ("partial", "missing"):
        assert refused.value.failure_id == "WI-OBLIGATION-TRANSFER-OWNER"
    assert not observations and candidate.read_bytes() == candidate_before
    assert not (root / "work-items" / "active" / slug).exists()
    if changed is None:
        assert not successor.exists()
    else:
        assert successor.read_bytes() == changed
    assert all(p.read_bytes() == data for p, data in retained.items())

def test_captured_transfer_relation_does_not_depend_on_new_name_probe(tmp_path):
    fixture, module, root, validator, slug, candidate, proposal, successor, retained = _setup(tmp_path)
    original = successor.read_bytes()
    expected = (fixture["slug"], fixture["operationId"])
    errors = []
    assert validator._transfer_status_relation(successor, errors) == expected
    assert not errors

    # A parser-only name observation is deliberately unavailable in this
    # benign fixture. The real owner already captured the complete bytes;
    # stock physical capture/verification outside the parser is unchanged.
    relation_reader = validator._transfer_status_relation
    path_type = type(successor)
    is_file = path_type.is_file
    captured = []

    def unavailable_name(path, *args, **kwargs):
        if path == successor or path == successor / "status.md":
            return False
        return is_file(path, *args, **kwargs)

    def read_relation(item, errors, **kwargs):
        if item != successor or kwargs.get("selected_status_bytes") is None:
            return relation_reader(item, errors, **kwargs)
        assert kwargs["selected_status_bytes"] == original
        captured.append(item)
        with patch.object(path_type, "is_file", unavailable_name):
            return relation_reader(item, errors, **kwargs)

    observations = []
    with patch.object(validator, "_transfer_status_relation", read_relation):
        errors = validator.validate_obligation_transfer_ownership(
            root, _ordinary_start_backlog=candidate,
            _disjoint_endpoint_observations_out=observations)
    assert captured == [successor]
    assert errors == []
    assert observations == [], "complete relation was incorrectly observed as absent"
    assert successor.read_bytes() == original
    assert candidate.is_file()
    assert all(p.read_bytes() == data for p, data in retained.items())
