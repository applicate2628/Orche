#!/usr/bin/env python3
"""Interactive root installer; production choices dispatch to Python owners."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from python_installer_bootstrap import ensure_supported_python
from installation.clients import CLIENTS as CLIENT_CATALOG, INSTALL_PARTIAL_EXIT
from installation.sdk_setup import SDK_PROVIDERS, setup_guidance, setup_environment, setup_copilot_runtime

ensure_supported_python(str(Path(__file__).resolve()))


def _run_production(name: str, forwarded: list[str]) -> int:
    # Bundled launchers disable bytecode; the Python child does not inherit -B.
    python = [sys.executable, "-B"] if sys.dont_write_bytecode else [sys.executable]
    return subprocess.run(
        [*python, str(ROOT / "scripts" / "install-client.py"), "--client", name, *forwarded],
        # Keep caller cwd: the existing installer owns project-root discovery.
    ).returncode


CLIENTS = tuple((name, spec["label"]) for name, spec in CLIENT_CATALOG.items())


def _show_clients() -> None:
    print("Orche — choose client integrations")
    for index, (name, label) in enumerate(CLIENTS, 1):
        detected = "command detected" if shutil.which(CLIENT_CATALOG[name].get("command", name)) else "command not detected"
        print(f"  [ ] {index}) {label} ({name}; {detected})")
    print("Detection is informational; installation does not log in or run models.")


def _has_menu_terminal() -> bool:
    try:
        stream = sys.stdin
        if stream is None or not stream.isatty():
            return False
        if sys.platform == "win32":
            # Windows isatty also accepts character devices such as NUL.
            # Query the actual input buffer without consuming any input.
            import ctypes
            import msvcrt
            from ctypes import wintypes

            console_input = ctypes.WinDLL("kernel32", use_last_error=True).GetNumberOfConsoleInputEvents
            console_input.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            console_input.restype = wintypes.BOOL
            count = wintypes.DWORD()
            return bool(console_input(msvcrt.get_osfhandle(stream.fileno()), ctypes.byref(count)))
        return True
    except (OSError, ValueError):
        # Closed streams or unavailable descriptors cannot host the menu.
        return False


def _menu_terminal_refusal() -> str:
    if _has_menu_terminal():
        return ""
    return "No interactive terminal: specify --clients with one or more names separated by spaces. To preview Codex, add --clients codex --dry-run. To list available clients, use --list-clients. Nothing applied."


def _run_selected(selected: tuple[str, ...], forwarded: list[str], *,
                  owned_skill_update: bool = False, run=None) -> int:
    run = _run_production if run is None else run
    dry_run = any(flag in forwarded for flag in ("--dry-run", "-DryRun"))
    collect_all = dry_run
    first_failure = 0
    partial = False
    for index, name in enumerate(selected):
        status = run(name, forwarded)
        if status == INSTALL_PARTIAL_EXIT:
            print(f"{name}: PARTIAL ({status})")
            partial = True
            continue  # The completed independent effects are not a provider failure.
        preview = dry_run
        if status == 0 and not dry_run:
            from production_installer import classify_client_arguments
            preview = classify_client_arguments(name, forwarded)[0] == "preview"
        label = ("PREVIEW COMPLETE" if preview else "COMPLETE") if status == 0 else "STOPPED"
        if not owned_skill_update or status or preview:
            print(f"{name}: {label} ({status})")
        if status:
            # Exit 2 can mean partial removal or invalid arguments. The
            # operation's own report establishes which; do not invent success.
            print("See the installer report above for the result and recovery steps.")
            if not collect_all and index + 1 < len(selected):
                collect_all = _selected_clients_intent(selected, forwarded).effect == "preview"
            if collect_all:
                # Independent previews report every selected client. Preserve the
                # first failure so a later success cannot authorize menu apply.
                first_failure = first_failure or status
                continue
            for pending in selected[index + 1:]:
                print(f"{pending}: NOT ATTEMPTED")
            return status  # Preserve the existing fail-fast operation order.
    return first_failure or (INSTALL_PARTIAL_EXIT if partial else 0)


def _argument_parser(*, prog: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Orche client selection; remaining flags go to the existing installer.",
        epilog="Use --global for your account, --dry-run for preview, or --uninstall for removal preview. "
               "Without --global or --target, the existing installer uses repository scope. "
               "For all lifecycle options: python scripts/install-client.py --client codex --help",
        allow_abbrev=False, prog=prog,
    )
    parser.add_argument("--clients", nargs="+", choices=[name for name, _ in CLIENTS])
    parser.add_argument("--list-clients", action="store_true")
    parser.add_argument("--sdk-setup", choices=tuple(SDK_PROVIDERS),
                        help="Preview official SDK setup; use --sdk-venv PATH --apply for the selected provider's setup. For Copilot, this checks for or installs the Python package, not the native CLI. No model is started.")
    parser.add_argument("--first-use-plan", action="store_true",
                        help="Describe the qualified Copilot SDK/runtime for the selected venv; never applies.")
    parser.add_argument("--sdk-python", help="Python executable in the selected worker environment; used only in guidance.")
    parser.add_argument("--sdk-venv", help="Selected isolated SDK environment; preview by default, --apply installs normally through pip.")
    parser.add_argument("--sdk-artifacts", help="Copilot exact local SDK setup for an existing isolated venv: a directory or JSON map of artifact names to absolute paths. Only installer-owned pins are used.")
    parser.add_argument("--sdk-runtime", action="store_true",
                        help="Separate Copilot runtime provisioning preview for an existing SDK environment; --apply authorizes only the official runtime utility.")
    return parser


def _selection(argv: list[str], *, prog: str | None = None):
    parser = _argument_parser(prog=prog)
    options, forwarded = parser.parse_known_args(argv)
    if options.first_use_plan:
        if (options.sdk_setup != "copilot" or not options.sdk_venv or options.sdk_python is not None
                or options.sdk_artifacts is not None or options.sdk_runtime
                or options.clients is not None or options.list_clients or forwarded):
            parser.error("--first-use-plan requires only --sdk-setup copilot --sdk-venv PATH; it cannot apply.")
        from installation.sdk_setup import copilot_first_use_plan
        try:
            return parser, options, forwarded, "sdk-plan", copilot_first_use_plan(options.sdk_venv)
        except ValueError as exc:
            parser.error(str(exc))
    if options.sdk_setup is not None:
        if options.clients is not None or options.list_clients or forwarded not in ([], ["--apply"]):
            parser.error("SDK setup cannot be combined with client installation/lifecycle options.")
        if options.sdk_venv is not None and options.sdk_python is not None:
            parser.error("Choose --sdk-venv for managed setup or --sdk-python for commands only, not both.")
        if forwarded and options.sdk_venv is None:
            parser.error("SDK --apply requires an explicit --sdk-venv directory.")
        if options.sdk_artifacts is not None and (
                options.sdk_setup != "copilot" or options.sdk_venv is None
                or not options.sdk_artifacts.strip() or any(c in options.sdk_artifacts for c in "\r\n\0")):
            parser.error("--sdk-artifacts requires Copilot and an explicit --sdk-venv directory.")
        if options.sdk_runtime:
            if (options.sdk_setup != "copilot" or options.sdk_venv is None
                    or options.sdk_artifacts is not None or not options.sdk_venv.strip()
                    or any(c in options.sdk_venv for c in "\r\n\0")):
                parser.error("--sdk-runtime is a separate Copilot operation with --sdk-venv, not SDK artifact installation.")
            return parser, options, forwarded, "sdk-runtime", ()
        return parser, options, forwarded, "sdk", ()
    if (options.sdk_python is not None or options.sdk_venv is not None
            or options.sdk_artifacts is not None or options.sdk_runtime):
        parser.error("SDK environment, artifact and runtime options require --sdk-setup.")
    if any(arg.partition("=")[0] == "--staged-codex-instructions" for arg in forwarded):
        if options.list_clients or options.clients != ["codex"]:
            parser.error("Staged Codex instructions require explicit --clients codex.")
        return parser, options, forwarded, "clients", ("codex",)
    if any(arg.partition("=")[0] in {"--reviewed-codex-documents",
           "--reviewed-codex-documents-selection"} for arg in forwarded):
        if options.list_clients or options.clients != ["codex"]:
            parser.error("Reviewed Codex documents require explicit --clients codex.")
        return parser, options, forwarded, "clients", ("codex",)
    if "--update-owned-lead" in forwarded:
        if options.list_clients or (options.clients is not None and set(options.clients) != {"codex"}):
            parser.error("An owned Lead update is a separate Codex-only installation.")
        return parser, options, forwarded, "clients", ("codex",)
    if any(arg.partition("=")[0] == "--update-owned-skill" for arg in forwarded):
        if options.list_clients or (options.clients is not None and set(options.clients) != {"codex"}):
            parser.error("An owned skill update is a separate Codex-only installation.")
        return parser, options, forwarded, "owned", ("codex",)
    if any(arg.partition("=")[0] == "--replace-current-claude-transport" for arg in forwarded):
        if options.list_clients or options.clients != ["claude"]:
            parser.error("A reviewed Claude transport selection requires explicit --clients claude.")
    if options.list_clients:
        return parser, options, forwarded, "list", ()
    if "--shared-hook-runtime" in forwarded:
        if options.clients is not None and set(options.clients) != {"codex"}:
            parser.error("Shared hook runtime is a Codex-only installation.")
        return parser, options, forwarded, "clients", ("codex",)
    selected = tuple(name for name, _ in CLIENTS if options.clients is None or name in options.clients)
    return parser, options, forwarded, ("menu" if options.clients is None else "clients"), selected


class BundleIntent(NamedTuple):
    effect: str
    status: int = 0
    error: str = ""
    output: str = ""


def bundle_intent(argv: list[str]) -> BundleIntent:
    """Classify before retention, without running a client, SDK, or interactive prompt."""
    errors = StringIO()
    try:
        with redirect_stdout(StringIO()), redirect_stderr(errors):
            parser, options, forwarded, mode, clients = _selection(argv, prog="install.py")
            if mode == "sdk":
                try:
                    if options.sdk_venv is None:
                        setup_guidance(options.sdk_setup, options.sdk_python)
                    else:
                        from installation.sdk_setup import environment_argument_outcome
                        early = environment_argument_outcome(options.sdk_setup, options.sdk_venv, apply=bool(forwarded))
                        if early is not None:
                            status, output, error = early
                            return BundleIntent("invalid", status, error, output) if status else BundleIntent("preview")
                except ValueError as exc:
                    parser.error(str(exc))
                return BundleIntent("may-apply" if forwarded else "preview")
            if mode == "sdk-runtime":
                return BundleIntent("may-apply" if forwarded else "preview")
            if mode in ("list", "sdk-plan"):
                return BundleIntent("preview")
    except SystemExit as exc:
        # argparse help exits successfully; the real installer presents it once.
        if not exc.code:
            return BundleIntent("preview")
        return BundleIntent("invalid", int(exc.code), errors.getvalue().rstrip("\n"))
    return _selected_clients_intent(clients, forwarded, menu=mode == "menu")


def _selected_clients_intent(
    clients: tuple[str, ...], forwarded: list[str], *, menu: bool = False
) -> BundleIntent:
    """Use the same provider argument effects for retention and dispatch."""
    from production_installer import classify_client_arguments

    errors = StringIO()
    try:
        with redirect_stdout(StringIO()), redirect_stderr(errors):
            intents = [classify_client_arguments(client, forwarded) for client in clients]
    except SystemExit as exc:
        if not exc.code:
            return BundleIntent("preview")
        return BundleIntent("invalid", int(exc.code), errors.getvalue().rstrip("\n"))
    valid = [intent for intent in intents if intent[0] != "invalid"]
    if not valid:
        return BundleIntent(*intents[0])
    if menu:
        if diagnostic := _menu_terminal_refusal():
            return BundleIntent("invalid", 2, diagnostic)
        # An interactive menu may apply after an initial lifecycle preview.
        dry = any(flag in forwarded for flag in ("--dry-run", "-DryRun"))
        return BundleIntent("preview" if dry else "may-apply")
    if all(intent[0] == "preview" for intent in valid):
        # No selected client can write. Let the dispatcher report each
        # provider's preview or refusal in its normal order.
        return BundleIntent("preview")
    for intent in intents:
        if intent[0] == "invalid":
            return BundleIntent(*intent)
    return BundleIntent("may-apply")


def bundle_selected_operation(argv: list[str]):
    """Bind only a valid mutating owned-skill request; all other entry paths stay ordinary."""
    _, _, forwarded, mode, selected = _selection(argv, prog="install.py")
    if mode != "owned":
        return None
    from production_installer import classify_client_arguments, install, parse_client_arguments
    if classify_client_arguments("codex", forwarded)[0] != "may-apply":
        return None

    def apply(qualified_factory):
        def run(name, flags):
            provider, options = parse_client_arguments(["--client", name, *flags], prog="install-client.py")
            return install(provider, options, selected_commit_journal_factory=qualified_factory)
        return _run_selected(selected, forwarded, owned_skill_update=True, run=run)
    return apply


def _review_selected_copilot_release(venv, selected_release, inputs,
                                     expected_plan_sha256, parent_window, language):
    """Private owner-review seam; a returned preview result is never consent.

    An independently authenticated installer owner must supply the selected
    release, qualified base and lock, and the expected immutable plan digest.
    This composes and presents those data only. It neither authenticates that
    owner nor upgrades a claimed evidence digest to verification. There is no
    CLI caller, setup execution, or path to the mutating bundle dispatcher.
    """
    from installation.sdk_setup import (
        CopilotFirstUseRelease, bind_copilot_first_use_inputs, copilot_first_use_plan,
    )
    from installation.copilot_setup_dialog import _Decision, _show_proposed_plan

    if type(selected_release) is not CopilotFirstUseRelease:
        return _Decision.UNAVAILABLE
    try:
        preview = copilot_first_use_plan(venv, selected_release=selected_release)
        plan = bind_copilot_first_use_inputs(preview, inputs)
    except ValueError:
        return _Decision.UNAVAILABLE
    return _show_proposed_plan(plan, expected_plan_sha256, parent_window, language)


def main(argv: list[str] | None = None) -> int:
    parser, options, forwarded, mode, selected = _selection(sys.argv[1:] if argv is None else argv)
    if mode == "sdk-plan":
        from dataclasses import asdict
        import json
        proposal = asdict(selected)
        proposal.pop("inputs")  # The CLI is still the original unqualified preview.
        print(json.dumps(proposal, ensure_ascii=True, indent=2))
        return 0
    if mode == "sdk-runtime":
        try:
            return setup_copilot_runtime(options.sdk_venv, apply=bool(forwarded))
        except ValueError as exc:
            parser.error(str(exc))
    if mode == "sdk":
        try:
            if options.sdk_venv is not None:
                if options.sdk_artifacts is not None:
                    return setup_environment(options.sdk_setup, options.sdk_venv, apply=bool(forwarded),
                                             artifacts=options.sdk_artifacts)
                return setup_environment(options.sdk_setup, options.sdk_venv, apply=bool(forwarded))
            print(setup_guidance(options.sdk_setup, options.sdk_python))
        except ValueError as exc:
            parser.error(str(exc))
        return 0
    if mode == "list":
        _show_clients()
        return 0
    if mode in ("owned", "clients"):
        return _run_selected(selected, forwarded, owned_skill_update=mode == "owned")
    if diagnostic := _menu_terminal_refusal():
        print(diagnostic, file=sys.stderr)
        return 2
    _show_clients()
    try:
        choice = input("Select numbers (e.g. 1,2), a = all, q/empty = cancel: ").strip().lower()
        if choice in ("", "q"):
            return 0
        tokens = choice.replace(",", " ").split()
        if choice in ("a", "all"):
            selected = tuple(name for name, _ in CLIENTS)
        elif tokens and all(token in {str(index) for index in range(1, len(CLIENTS) + 1)} for token in tokens):
            selected = tuple(name for index, (name, _) in enumerate(CLIENTS, 1) if str(index) in tokens)
        else:
            print("Invalid selection. Nothing applied.", file=sys.stderr)
            return 2
        print("Selected: " + ", ".join(selected))
        print("Preview from the existing installer:")
        dry_run = any(flag in forwarded for flag in ("--dry-run", "-DryRun"))
        preview = forwarded if dry_run else [*forwarded, "--dry-run"]
        status = _run_selected(selected, preview)
        if status or dry_run:
            return status
        if input("Apply this selection? [y/N]: ").strip().lower() not in ("y", "yes"):
            return 0
        if any(flag in forwarded for flag in ("--uninstall", "--materialize-legacy-skills")) and "--apply" not in forwarded:
            forwarded = [*forwarded, "--apply"]
        return _run_selected(selected, forwarded)
    except (EOFError, KeyboardInterrupt):
        print("Cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
