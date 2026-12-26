"""Contract: captured background probes must not allocate a Windows console.

New captured subprocess sites in production code must pass creationflags
(CREATE_NO_WINDOW on Windows) or be added to the explicit legacy allowlist
below with a reason. The allowlist only shrinks: entries that no longer
match a site fail the test so fixed sites are removed from it.
"""
import ast
import collections
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]

# Legacy captured sites not yet quieted (2026-12-26). Mirrored hook scripts
# appear once per copy. Fixing a site means deleting its entry here.
LEGACY_UNQUIET_CAPTURED = {
    ("adapters/claude/agents/scripts/qualifier.py", "call"): 1,
    ("adapters/claude/agents/scripts/qualifier.py", "qualify"): 1,
    ("adapters/claude/agents/scripts/receiver_transport.py", "_owner_push_endpoint"): 1,
    ("adapters/claude/agents/scripts/receiver_transport.py", "_repository_config_paths"): 1,
    ("adapters/claude/agents/scripts/receiver_transport.py", "prepare_portable_batch"): 1,
    ("adapters/claude/agents/scripts/receiver_transport.py", "run_target"): 1,
    ("scripts/bash_runtime.py", "validation_cwd"): 1,
    ("scripts/check-agent-run-ledger-contract.py", "check_legacy_migration_contract"): 2,
    ("scripts/check-agent-run-ledger-contract.py", "check_recovery_fixture_and_runtime"): 2,
    ("scripts/check-agent-run-ledger-contract.py", "run_validator_case"): 1,
    ("scripts/distribution/build.py", "_verify_supplier_transport"): 1,
    ("scripts/extract-provider-branch.py", "git"): 1,
    ("scripts/extract-provider-branch.py", "show"): 1,
    ("scripts/installation/sdk_setup.py", "_missing_copilot_wheels"): 1,
    ("scripts/sync-universal-hooks.py", "_git"): 1,
    ("scripts/universal-hooks/scripts/qualifier.py", "call"): 1,
    ("scripts/universal-hooks/scripts/qualifier.py", "qualify"): 1,
    ("scripts/universal-hooks/scripts/receiver_transport.py", "_owner_push_endpoint"): 1,
    ("scripts/universal-hooks/scripts/receiver_transport.py", "_repository_config_paths"): 1,
    ("scripts/universal-hooks/scripts/receiver_transport.py", "prepare_portable_batch"): 1,
    ("scripts/universal-hooks/scripts/receiver_transport.py", "run_target"): 1,
    ("scripts/validate-agents-mode-contract.py", "validate_generated_docs_sync"): 1,
    ("scripts/validate-agents-mode-installers.py", "run_global_installer"): 1,
    ("scripts/validate-agents-mode-installers.py", "run_installer"): 1,
    ("scripts/validate-agents-mode-installers.py", "validate_shared_preference_resolution"): 1,
    ("src.codex/skills/lead/scripts/qualifier.py", "call"): 1,
    ("src.codex/skills/lead/scripts/qualifier.py", "qualify"): 1,
    ("src.codex/skills/lead/scripts/receiver_transport.py", "_owner_push_endpoint"): 1,
    ("src.codex/skills/lead/scripts/receiver_transport.py", "_repository_config_paths"): 1,
    ("src.codex/skills/lead/scripts/receiver_transport.py", "prepare_portable_batch"): 1,
    ("src.codex/skills/lead/scripts/receiver_transport.py", "run_target"): 1,
    ("src.codex/skills/manual-repo-transfer/scripts/repo_transfer.py", "_run_posix_git_process"): 1,
}

EXCLUDED_PREFIXES = ("tests/", "baseline/", "scripts/baseline/", "native/")


class _SiteVisitor(ast.NodeVisitor):
    def __init__(self, path):
        self.path = path
        self.stack = []
        self.unquiet = collections.Counter()

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and func.attr in ("run", "Popen", "check_output", "check_call", "call")
            and isinstance(func.value, ast.Name)
            and func.value.id == "subprocess"
        ):
            keywords = {keyword.arg for keyword in node.keywords if keyword.arg}
            captured = bool(keywords & {"capture_output", "stdout", "stderr"})
            flagged = "creationflags" in keywords or any(
                keyword.arg is None for keyword in node.keywords
            )
            if captured and not flagged:
                owner = self.stack[-1] if self.stack else "<module>"
                self.unquiet[(self.path, owner)] += 1
        self.generic_visit(node)


def _production_python_files():
    try:
        listing = subprocess.check_output(
            ["git", "ls-files", "*.py"], cwd=ROOT, text=True, timeout=30
        ).splitlines()
    except (OSError, subprocess.SubprocessError):
        listing = [
            path.relative_to(ROOT).as_posix()
            for path in ROOT.rglob("*.py")
            if ".git" not in path.parts
        ]
    return [
        path
        for path in listing
        if not path.startswith(EXCLUDED_PREFIXES) and "/tests/" not in path
    ]


def test_captured_background_probes_do_not_allocate_windows_console():
    unquiet = collections.Counter()
    for relative in _production_python_files():
        tree = ast.parse((ROOT / relative).read_bytes())
        visitor = _SiteVisitor(relative)
        visitor.visit(tree)
        unquiet.update(visitor.unquiet)
    assert dict(unquiet) == LEGACY_UNQUIET_CAPTURED, (
        "Captured subprocess sites without creationflags changed. "
        "Quiet new sites with CREATE_NO_WINDOW on Windows; remove fixed "
        f"sites from LEGACY_UNQUIET_CAPTURED. Found: {dict(sorted(unquiet.items()))}"
    )
