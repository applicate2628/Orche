"""Typed internal receiver owner entry exercised with inert Windows packages."""
import os
import shutil

import pytest

from scripts.distribution import build
from test_received_candidate_data_retention import fixture


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows native receiving owner")


def handoff(identity, pin, intent="fresh"):
    return build.ReceiverHandoff(identity, pin, "test", intent)


def test_fresh_owner_entry_retains_exact_data_only(tmp_path):
    store, releases, identity, pin, seal, staged = fixture(tmp_path, stage=False)
    result = build.receive_candidate_data(store, releases, handoff(identity, pin))
    assert result.candidate_id == identity and result.seal_sha256 == pin
    assert result.attempt_id == "test" and result.status == "retained-data-verified"
    assert result.activation == "not-attempted"
    assert result.retained == releases / identity
    assert build.payload_seal(result.retained) == seal == build.payload_seal(staged)
    assert (releases / "older-release/keep").read_bytes() == b"old release remains"


def test_invalid_request_or_occupied_release_has_no_stage_effect(tmp_path):
    store, releases, identity, pin, _, staged = fixture(tmp_path, stage=False)
    for bad in ({"candidate_id": identity}, handoff(identity, pin, "other"), handoff(identity, "bad")):
        with pytest.raises(ValueError):
            build.receive_candidate_data(store, releases, bad)
        assert not staged.parent.exists()
    occupied = releases / identity
    occupied.mkdir()
    (occupied / "foreign").write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        build.receive_candidate_data(store, releases, handoff(identity, pin))
    assert not staged.parent.exists()
    assert (occupied / "foreign").read_bytes() == b"preserve"


def test_recover_exact_completed_stage_without_recopy(tmp_path, monkeypatch):
    store, releases, identity, pin, seal, staged = fixture(tmp_path, stage=False)
    original = build.stage_received_candidate_data
    def lost_stage_reply(*args, **kwargs):
        original(*args, **kwargs)
        raise OSError("stage response lost")
    monkeypatch.setattr(build, "stage_received_candidate_data", lost_stage_reply)
    with pytest.raises(OSError, match="stage response lost"):
        build.receive_candidate_data(store, releases, handoff(identity, pin))
    assert build.payload_seal(staged) == seal and not (releases / identity).exists()
    monkeypatch.setattr(build, "stage_received_candidate_data",
                        lambda *a, **k: pytest.fail("recovery must not stage again"))
    recovered = build.receive_candidate_data(store, releases, handoff(identity, pin, "recover"))
    assert build.payload_seal(recovered.retained) == seal


@pytest.mark.parametrize("record_written", [False, True])
def test_unknown_promotion_is_preserved_without_repeating_effect(tmp_path, monkeypatch, record_written):
    store, releases, identity, pin, seal, staged = fixture(tmp_path, stage=False)
    original = build._write_candidate_record
    def interrupted(path, record):
        if record_written:
            original(path, record)
        raise OSError("promotion record interrupted")
    monkeypatch.setattr(build, "_write_candidate_record", interrupted)
    with pytest.raises(OSError, match="promotion record interrupted"):
        build.receive_candidate_data(store, releases, handoff(identity, pin))
    pending = [p for p in releases.iterdir() if p.name != "older-release"]
    assert len(pending) == 1 and build.payload_seal(pending[0]) == seal
    assert not (releases / identity).exists()
    monkeypatch.setattr(build, "_write_candidate_record", original)
    monkeypatch.setattr(build, "build", lambda *a, **k: pytest.fail("uncertain promotion must not reassemble"))
    monkeypatch.setattr(build, "stage_received_candidate_data",
                        lambda *a, **k: pytest.fail("uncertain promotion must not stage again"))
    with pytest.raises((ValueError, OSError)):
        build.receive_candidate_data(store, releases, handoff(identity, pin, "recover"))
    assert build.payload_seal(pending[0]) == seal and build.payload_seal(staged) == seal


def test_recover_lost_promotion_reply_is_read_only(tmp_path, monkeypatch):
    store, releases, identity, pin, seal, staged = fixture(tmp_path, stage=False)
    original = build._ReceiverPendingBinding.promote
    def lost_reply(pending):
        original(pending)
        raise OSError("promotion response lost")
    monkeypatch.setattr(build._ReceiverPendingBinding, "promote", lost_reply)
    with pytest.raises(OSError, match="promotion response lost"):
        build.receive_candidate_data(store, releases, handoff(identity, pin))
    assert build.payload_seal(releases / identity) == seal
    monkeypatch.setattr(build, "build", lambda *a, **k: pytest.fail("receipt readback must not assemble"))
    monkeypatch.setattr(build, "stage_received_candidate_data",
                        lambda *a, **k: pytest.fail("receipt readback must not stage"))
    assert build.receive_candidate_data(store, releases, handoff(identity, pin, "recover")).retained == releases / identity


def test_recover_never_confers_authority_on_equal_foreign_release_or_partial_stage(tmp_path):
    store, releases, identity, pin, seal, staged = fixture(tmp_path)
    foreign = releases / identity
    shutil.copytree(staged, foreign)
    assert build.payload_seal(foreign) == seal
    # No promotion record: even an equal payload cannot prove the owner attempt.
    with pytest.raises(FileExistsError):
        build.receive_candidate_data(store, releases, handoff(identity, pin, "recover"))
    foreign.rename(releases / "preserved-foreign")
    (staged / "app/install.py").write_bytes(b"interrupted stage")
    with pytest.raises(ValueError):
        build.receive_candidate_data(store, releases, handoff(identity, pin, "recover"))
    assert build.payload_seal(releases / "preserved-foreign") == seal
    assert (staged / "app/install.py").read_bytes() == b"interrupted stage"
    assert not (releases / identity).exists()


def unavailable_path(monkeypatch, path):
    original = os.lstat
    expected = os.path.normcase(os.fspath(path))
    def unavailable(value, *args, **kwargs):
        if os.path.normcase(os.fspath(value)) == expected:
            raise OSError("receiver observation unavailable")
        return original(value, *args, **kwargs)
    monkeypatch.setattr(os, "lstat", unavailable)


@pytest.mark.parametrize("intent", ["fresh", "recover"])
@pytest.mark.parametrize("coordinate", ["destination", "pending", "receipt"])
def test_unknown_coordinate_cannot_authorize_an_effect(tmp_path, monkeypatch, intent, coordinate):
    store, releases, identity, pin, seal, staged = fixture(tmp_path, stage=intent == "recover")
    selected = build._receiver_promotion_coordinates(store, releases, identity, pin, "test")
    with monkeypatch.context() as scoped:
        unavailable_path(scoped, getattr(selected, coordinate))
        scoped.setattr(build, "stage_received_candidate_data",
                       lambda *a, **k: pytest.fail("unknown coordinate must not authorize staging"))
        scoped.setattr(build, "build",
                       lambda *a, **k: pytest.fail("unknown coordinate must not authorize assembly"))
        with pytest.raises(OSError, match="receiver observation unavailable"):
            build.receive_candidate_data(store, releases, handoff(identity, pin, intent))
    assert not any(path.exists() for path in (selected.destination, selected.pending, selected.receipt))
    if intent == "recover":
        assert build.payload_seal(staged) == seal
    else:
        assert not staged.parent.exists()
    assert (releases / "older-release/keep").read_bytes() == b"old release remains"


def test_unknown_stage_attempt_cannot_authorize_copy(tmp_path, monkeypatch):
    store, releases, identity, pin, _, staged = fixture(tmp_path, stage=False)
    with monkeypatch.context() as scoped:
        unavailable_path(scoped, staged.parent)
        scoped.setattr(build.shutil, "copytree",
                       lambda *a, **k: pytest.fail("unknown attempt must not authorize copy"))
        with pytest.raises(OSError, match="receiver observation unavailable"):
            build.stage_received_candidate_data(store, identity, pin, attempt_id="test")
    assert not staged.parent.exists()


def test_unknown_pending_observation_cannot_confirm_final_readback(tmp_path, monkeypatch):
    store, releases, identity, pin, seal, _ = fixture(tmp_path, stage=False)
    result = build.receive_candidate_data(store, releases, handoff(identity, pin))
    selected = build._receiver_promotion_coordinates(store, releases, identity, pin, "test")
    with monkeypatch.context() as scoped:
        unavailable_path(scoped, selected.pending)
        scoped.setattr(build, "build", lambda *a, **k: pytest.fail("readback must not assemble"))
        scoped.setattr(build, "stage_received_candidate_data",
                       lambda *a, **k: pytest.fail("readback must not stage"))
        with pytest.raises(OSError, match="receiver observation unavailable"):
            build.receive_candidate_data(store, releases, handoff(identity, pin, "recover"))
    assert build.payload_seal(result.retained) == seal
