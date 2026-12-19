"""Fixed package inputs and canonical private stage; no installer/profile invocation."""
import os
import shutil
from pathlib import Path

import pytest

from test_selected_lead_role_projection import KEY, MANIFEST, POLICY, observed, pair, sha, supplier, tree, wire
from test_global_nonlead_receipt import ROOT, _installer

SLOT = Path("shared/selected-lead-role-projection")
NAMES = ("selected-lead-role-projections.v1.json", "role-routing-policy.v1.json", "orchestrarium-role-manifest.json")


@pytest.fixture(scope="module")
def impl():
    return _installer()


def seed_supplier(root, record, next_pair):
    slot = root / SLOT
    slot.mkdir(parents=True)
    for name, payload in zip(NAMES, (record, *next_pair)):
        (slot / name).write_bytes(payload)
    return slot


def test_no_data_stops_at_stock_and_partial_declared_package_refuses(impl, tmp_path):
    read = impl._InstallTransaction([], enabled=False)
    assert impl._bind_selected_lead_role_supplier(tmp_path, read) is None
    slot = tmp_path / SLOT
    slot.mkdir(parents=True)
    (slot / NAMES[0]).write_bytes(b"{}")
    with pytest.raises(impl._InstallFailure) as stopped:
        impl._bind_selected_lead_role_supplier(tmp_path, read)
    assert stopped.value.stable_id == "E_CANONICAL_LEAD_ROLE_PROJECTION_INVALID"


@pytest.mark.parametrize("fault", ["new-table-identity", "new-pair-bytes", "foreign-member", "new-hardlink"])
def test_frozen_package_members_do_not_rebind(impl, tmp_path, fault):
    slot = seed_supplier(tmp_path, b"{}", pair("next"))
    read = impl._InstallTransaction([], enabled=False)
    bound = impl._bind_selected_lead_role_supplier(tmp_path, read)
    assert bound.record == b"{}" and bound.pair == pair("next")
    if fault == "new-table-identity":
        unrelated = slot / "replacement"
        unrelated.write_bytes(b"{}")
        unrelated.replace(slot / NAMES[0])
    elif fault == "new-pair-bytes":
        (slot / NAMES[1]).write_bytes(b"changed bytes")
    elif fault == "foreign-member":
        (slot / "foreign.json").write_bytes(b"untouched")
    else:
        os.link(slot / NAMES[1], tmp_path / "fixture-owned-alias.json")
    with pytest.raises(impl._InstallFailure) as stopped:
        bound.assert_current()
    assert stopped.value.stable_id == "E_CANONICAL_LEAD_ROLE_PROJECTION_INVALID"


def test_stock_and_legacy_share_canonical_stage_but_only_exact_legacy_projects(impl, tmp_path):
    read = impl._InstallTransaction([], enabled=False)
    source = ROOT / "src.codex/skills/lead"
    helper = tmp_path / "not-an-installed-profile" / "scripts"
    stock = impl._stage_canonical_lead_tree(ROOT, source, helper)
    planned = None
    try:
        old_pair, authored = pair("old"), pair("projected")
        prior = tree(old_pair, b"old resolver")
        expected = tuple((p, sha(authored[0]) if p == POLICY else sha(authored[1]) if p == MANIFEST else h)
                         for p, h in stock.manifest)
        record = wire(supplier(impl, (prior, expected)))
        seed_supplier(tmp_path, record, authored)
        bound = impl._bind_selected_lead_role_supplier(tmp_path, read)
        codec = impl._provider_ownership_module(ROOT)
        kwargs = {"codec": codec, "key": KEY, "receipt_key": ".agents/skills/" + impl._LEAD_RECEIPT_NAME}
        old_args = observed(impl, codec, prior, old_pair)
        stock_args = observed(impl, codec, stock.manifest,
                              tuple((stock.path / p).read_bytes() for p in (POLICY, MANIFEST)))
        def choose(manifest, data=old_args):
            return impl._select_declared_lead_role_projection(bound, stock_manifest=manifest, **kwargs, **data)
        assert choose(stock.manifest, stock_args) is None
        assert choose(stock.manifest, dict(stock_args, provider_receipt=None)) is None
        with pytest.raises(impl._InstallFailure) as stopped:
            choose(stock.manifest, dict(old_args, provider_receipt=None))
        assert stopped.value.stable_id == "E_CANONICAL_LEAD_ROLE_PROJECTION_INVALID"
        with pytest.raises(impl._InstallFailure):
            unknown = tree(old_pair, b"a different retired resolver, not admitted")
            choose(stock.manifest, observed(impl, codec, unknown, old_pair))
        planned = impl._stage_canonical_lead_tree(ROOT, source, helper, select_role_projection=choose)
        assert planned.manifest == expected and planned.digest == impl._tree_manifest_sha256(expected)
        assert [p for (p, a), (_, b) in zip(stock.manifest, planned.manifest) if a != b] == sorted((POLICY, MANIFEST))
        assert tuple((planned.path / p).read_bytes() for p in (POLICY, MANIFEST)) == authored
        assert dict(stock.manifest)[POLICY] != dict(planned.manifest)[POLICY]
        no_op = choose(stock.manifest, observed(impl, codec, expected, authored))
        assert no_op.already_current and no_op.projected_tree_sha256 == planned.digest
        assert not helper.parent.exists()
    finally:
        if planned is not None:
            shutil.rmtree(planned.path)
        shutil.rmtree(stock.path)
