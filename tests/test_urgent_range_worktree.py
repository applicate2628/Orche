import json, os, pathlib, shutil, subprocess, sys
import pytest
from test_native_git_push_gate import module, _run_owned_git_job

@pytest.mark.skipif(os.name != "nt", reason="Windows native callback case")
def test_linked_worktree_four_clean_commits(tmp_path, monkeypatch):
    owner=module()
    git=str(pathlib.Path(shutil.which("git")).resolve(strict=True))
    def call(*args, cwd=None):
        return subprocess.check_output([git, *map(str,args)],cwd=cwd,stderr=subprocess.PIPE,timeout=20).decode().strip()
    synthetic_home=tmp_path/"home"
    synthetic_home.mkdir()
    monkeypatch.setenv("USERPROFILE",str(synthetic_home))
    origin=tmp_path/"receiver.git"
    common=tmp_path/"common"
    work=tmp_path/"linked"
    call("init","-q","--bare",origin)
    call("init","-q",common)
    tree=call("write-tree",cwd=common)
    def commit(cwd,subject,parent=None):
        return call("-c","user.name=Synthetic","-c","user.email=synthetic@example.invalid","commit-tree",tree,*(() if parent is None else ("-p",parent)),"-m",subject,cwd=cwd)
    old=commit(common,"Published fixture base")
    call("update-ref","refs/heads/base",old,cwd=common)
    call("fetch","--no-tags",common,f"{old}:refs/heads/main",cwd=origin)
    call("worktree","add","--detach",work,old,cwd=common)
    call("remote","add","origin",origin,cwd=work)
    call("config","protocol.allow","never",cwd=work)
    call("config","protocol.file.allow","always",cwd=work)
    tip=old
    for i in range(4):
        tip=commit(work,f"Ordinary synthetic change {i+1}",tip)
    call("update-ref","HEAD",tip,cwd=work)
    argv=(git,"-C",str(work),*owner.native_git_config_arguments(),"-c","color.ui=false","push","--porcelain","origin",tip+":refs/heads/main")
    code,out,err,closure=_run_owned_git_job(argv,work)
    assert closure.complete and code==0, (code,out,err)
    assert call("rev-parse","refs/heads/main",cwd=origin)==tip
    print("LINKED_WORKTREE_FOUR_COMMITS_PASS")


from unittest import mock
import pytest
from test_native_git_push_gate import module

def test_native_capture_refuses_with_public_step_only():
    owner=module()
    payload=owner.NativePushInput("origin","https://example.invalid/repo",b"")
    with mock.patch.object(owner,"_capture_source_closure",side_effect=ValueError("private fixture text")), mock.patch.object(owner,"_run_snapshot_child") as child:
        with pytest.raises(owner.PrRouteDenied) as caught:
            owner._run_authoritative_scan(payload,"unused","unused")
    child.assert_not_called()
    assert caught.value.failure_id=="PGG-SCAN-PROVENANCE"
    assert owner._format_scanner_refusal(caught.value)==" Capture step: scanner-source. The scanner child for this scan was not launched."



from test_native_git_push_gate import native_repository

def test_native_cleanup_diagnostic_preserves_primary(native_repository, tmp_path, monkeypatch):
    owner=module()
    home=tmp_path/"empty-home"
    home.mkdir()
    monkeypatch.setenv("USERPROFILE",str(home))
    git=str(pathlib.Path(shutil.which("git")).resolve(strict=True))
    tip=subprocess.check_output([git,"-C",str(native_repository),"rev-parse","HEAD"],text=True).strip()
    wire=f"refs/heads/local {tip} refs/heads/main {'0'*40}\n".encode("ascii")
    native=owner.NativePushInput("origin","https://example.invalid/repo",wire)
    release=owner._release_captured_review_modules
    def fail_after_release(modules):
        release(modules)
        raise OSError("private cleanup fixture text")
    with mock.patch.object(owner,"_release_captured_review_modules",side_effect=fail_after_release), \
         mock.patch.object(owner,"_closure_payload",wraps=owner._closure_payload) as marshal:
        with pytest.raises(owner.PrRouteDenied) as cleanup:
            owner._run_authoritative_scan(native,str(native_repository),git)
        assert cleanup.value.failure_id=="PGG-SCAN-PROVENANCE"
        assert owner._format_scanner_refusal(cleanup.value)==" Capture step: scan-finalization."
        marshal.assert_called_once()
        primary=owner.PrRouteDenied("PGG-SCAN-EXECUTION")
        with mock.patch.object(owner,"_capture_review_inputs",side_effect=primary):
            with pytest.raises(owner.PrRouteDenied) as caught:
                owner._run_authoritative_scan(native,str(native_repository),git)
        assert caught.value is primary
        assert owner._format_scanner_refusal(caught.value)==""
