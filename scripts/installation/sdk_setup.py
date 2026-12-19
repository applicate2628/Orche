"""Official agent SDK setup proposals and explicit isolated installation.

This catalog is separate from qualified native host integrations in clients.py.
Official packages own their dependencies and runtimes. Orchestrarium does not
rewrite their metadata, remove dependencies, or redistribute their binaries.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import ntpath
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Mapping

# Ordered for the selected Antigravity-first agent SDK direction, not host routing.
SDK_PROVIDERS = {
    "antigravity": {
        "label": "Google Antigravity",
        "package": "google-antigravity",
        "source": "https://antigravity.google/docs/sdk/overview",
        "runtime": "The official platform wheel includes a compiled agent runtime.",
        "auth": "Programmatic workers use supported Google API or cloud credentials; a native Antigravity Lead is a separate session.",
    },
    "codex": {
        "label": "OpenAI Codex",
        "package": "openai-codex",
        "source": "https://github.com/openai/codex/tree/main/sdk/python",
        "runtime": "The official SDK declares openai-codex-cli-bin; normal pip installation also installs its CLI dependency.",
        "auth": "Use the admitted Codex account/API binding. Installing a package does not authorize a model call.",
    },
    "claude": {
        "label": "Claude Agent SDK",
        "package": "claude-agent-sdk",
        "source": "https://code.claude.com/docs/en/agent-sdk/quickstart",
        "runtime": "Official platform wheels normally include a Claude Code binary; source installs can require a separate native installation.",
        "auth": "Programmatic workers use authorized Anthropic API or supported cloud-provider credentials, not a wrapped Claude subscription session.",
    },
    "copilot": {
        "label": "GitHub Copilot",
        "package": "microsoft-copilot-sdk",
        "source": "https://github.com/microsoft/copilot-sdk/blob/main/python/README.md",
        "runtime": "Published wheels pin the runtime version; the SDK downloads and stages the matching runtime on first managed use unless explicitly configured otherwise. COPILOT_SKIP_CLI_DOWNLOAD=1 disables automatic download; COPILOT_CLI_PATH selects an existing binary. This setup does not run the runtime downloader or start Copilot. Review runtime acquisition before any first use.",
        "auth": "Use the provider-supported authentication and the separately authorized quota. VS Code Copilot as a native Lead is a different integration.",
    },
    "kimi": {
        "label": "Kimi Agent SDK",
        "package": "kimi-agent-sdk",
        "source": "https://github.com/MoonshotAI/kimi-agent-sdk",
        "runtime": "The current official Python SDK depends on the legacy kimi-cli package and its runtime; this does not establish compatibility with the newer Kimi Code CLI.",
        "auth": "Use the officially supported Kimi authentication and separately authorized quota; availability does not wire this SDK into the existing Orchestrarium adapter.",
    },
    "grok": {
        "label": "Grok Build",
        "package": None,
        "source": "https://docs.x.ai/build/cli/headless-scripting",
    },
}


# First-use proposals are data, not shell commands or authority to provision.
# References for the qualified release: PyPI microsoft-copilot-sdk/2.0.1;
# microsoft/copilot-sdk tag v2.0.1 nodejs/package.json and
# python/scripts/inject-cli-version.mjs; github/copilot-cli v1.0.114 assets.
@dataclass(frozen=True)
class FirstUseArtifact:
    name: str
    sha256: str
    source: str


_COPILOT_SETUP_WHEEL = FirstUseArtifact(
    "microsoft_copilot_sdk-2.0.1-py3-none-any.whl",
    "beb3a37d64947700b39761187409cf2104e711328db517e3d070837da89e6a77",
    "https://pypi.org/project/microsoft-copilot-sdk/2.0.1/",
)
_COPILOT_SETUP_RUNTIME = FirstUseArtifact(
    "github-copilot-1.0.114-win32-x64.tgz",
    "c0da836b0f7ea6a3baebead85e70092e5112dccc5c63f92398e536ba3ca8ca0a",
    "https://github.com/github/copilot-cli/releases/tag/v1.0.114",
)


@dataclass(frozen=True)
class CopilotSetupAssetPin:
    name: str
    size: int
    sha256: str


# Exact byte counts from the pinned release asset and PyPI file metadata.
_COPILOT_REQUIRED_SETUP_PINS = (
    CopilotSetupAssetPin(_COPILOT_SETUP_WHEEL.name, 1_119_194, _COPILOT_SETUP_WHEEL.sha256),
    CopilotSetupAssetPin(_COPILOT_SETUP_RUNTIME.name, 101_076_969, _COPILOT_SETUP_RUNTIME.sha256),
)


class CopilotSetupAssetError(ValueError):
    """Closed diagnostic for a staged archive validation refusal."""


def _setup_archive_state(descriptor: int):
    information = os.fstat(descriptor)
    if (not stat.S_ISREG(information.st_mode) or information.st_nlink != 1
            or not information.st_ino
            or getattr(information, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise CopilotSetupAssetError("copilot_setup_archive_not_ordinary")
    return (information.st_dev, information.st_ino, information.st_size,
            information.st_mtime_ns, information.st_ctime_ns)


def validate_copilot_setup_assets(
    approved: tuple[CopilotSetupAssetPin, ...], opened: Mapping[str, int],
) -> None:
    """Check bytes of exactly the selected archives; this function never authorizes setup.

    The retained installer must provide the complete inventory of its held local
    staging directory, opened by ordinary leaf name without following links. It
    must already have qualified the Python dependency closure for the selected
    interpreter, checked official source metadata and obtained approval for the
    exact pins. This checks those pins, not source provenance, dependencies,
    local volume identity or authorization. Keep the same exclusive custody
    through consumption; do not use success to trust a later pathname reopen.
    Pass dedicated, already-open read-only binary descriptors. The caller retains
    them exclusively; they stay open and their original offsets are restored.
    No code or archive member is executed.
    """
    if type(approved) is not tuple or not all(type(pin) is CopilotSetupAssetPin for pin in approved):
        raise CopilotSetupAssetError("copilot_setup_archive_schema")
    names = set()
    distributions = set()
    for pin in approved:
        if (type(pin.name) is not str or type(pin.size) is not int or pin.size <= 0
                or type(pin.sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", pin.sha256) is None):
            raise CopilotSetupAssetError("copilot_setup_archive_schema")
        # The one non-wheel entry must be the exact qualified runtime. No staged
        # sdist, directory, case alias, alternate stream or arbitrary archive.
        if (pin.name != _COPILOT_SETUP_RUNTIME.name
                and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+!-]*-[A-Za-z0-9_.+-]+"
                                 r"-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+\.whl", pin.name) is None):
            raise CopilotSetupAssetError("copilot_setup_archive_name")
        folded = pin.name.casefold()
        if folded in names:
            raise CopilotSetupAssetError("copilot_setup_archive_name")
        names.add(folded)
        if pin.name.endswith(".whl"):
            distribution = re.sub(r"[_.]+", "-", folded.partition("-")[0])
            if distribution in distributions:
                raise CopilotSetupAssetError("copilot_setup_archive_distribution")
            distributions.add(distribution)
    if not all(required in approved for required in _COPILOT_REQUIRED_SETUP_PINS):
        raise CopilotSetupAssetError("copilot_setup_archive_required_pin")
    descriptors = dict(opened)
    if descriptors.keys() != {pin.name for pin in approved}:
        raise CopilotSetupAssetError("copilot_setup_archive_set")
    if any(type(fd) is not int or fd < 0 for fd in descriptors.values()):
        raise CopilotSetupAssetError("copilot_setup_archive_descriptor")
    try:
        states = {name: _setup_archive_state(fd) for name, fd in descriptors.items()}
        if len({state[:2] for state in states.values()}) != len(approved):
            raise CopilotSetupAssetError("copilot_setup_archive_alias")
        for pin in approved:
            descriptor = descriptors[pin.name]
            if states[pin.name][2] != pin.size:
                raise CopilotSetupAssetError("copilot_setup_archive_size")
            original = os.lseek(descriptor, 0, os.SEEK_CUR)
            digest = hashlib.sha256()
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                remaining = pin.size
                while remaining:
                    block = os.read(descriptor, min(remaining, 1_048_576))
                    if not block or len(block) > remaining:
                        raise CopilotSetupAssetError("copilot_setup_archive_size")
                    digest.update(block)
                    remaining -= len(block)
                if os.read(descriptor, 1):
                    raise CopilotSetupAssetError("copilot_setup_archive_size")
            finally:
                os.lseek(descriptor, original, os.SEEK_SET)
            if digest.hexdigest() != pin.sha256:
                raise CopilotSetupAssetError("copilot_setup_archive_digest")
        if any(_setup_archive_state(fd) != states[name] for name, fd in descriptors.items()):
            raise CopilotSetupAssetError("copilot_setup_archive_changed")
    except CopilotSetupAssetError:
        raise
    except (OSError, ValueError):
        raise CopilotSetupAssetError("copilot_setup_archive_unreadable") from None


@dataclass(frozen=True)
class CopilotFirstUsePlan:
    targetHost: str
    venv: str
    interpreter: str
    cache: str
    wheel: FirstUseArtifact
    runtime: FirstUseArtifact
    status: str = field(default="PREVIEW_ONLY", init=False)
    authorizesExecution: bool = field(default=False, init=False)
    scope: str = field(default=(
        "Proposed only: the Copilot SDK and its Python dependencies in the selected "
        "isolated venv, and the matching native runtime in its private cache. "
        "No authentication, model, MCP, or change to an explicit CLI path. "
        "Applying requires a separate trusted user action; this command cannot apply."
    ), init=False)


def copilot_first_use_plan(directory: str) -> CopilotFirstUsePlan:
    """Print-ready proposal for the qualified Windows x64 setup, without probing or changes.

    The caller is the target installer. These are proposed locations for an
    x64 target environment, not evidence that the venv or any files exist.
    The future provisioner must requalify that environment before any write.
    """
    import platform
    import socket
    from pathlib import PureWindowsPath

    if "COPILOT_CLI_PATH" in os.environ:
        raise ValueError("An explicit Copilot CLI selection cannot be replaced by managed setup.")
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("Managed Copilot runtime proposal is qualified only for Windows x64.")
    if not directory or not directory.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in directory):
        raise ValueError("Select an absolute local venv directory.")
    path = PureWindowsPath(directory)
    if (not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isascii()
            or not path.drive[0].isalpha() or len(path.parts) < 2
            or any(part in (".", "..") or part != part.rstrip(". ")
                   or any(c in '<>:"|?*' for c in part) or (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
                                                          else PureWindowsPath(part).is_reserved())
                   for part in path.parts[1:])):
        raise ValueError("Select an unambiguous local venv directory, not a share or device path.")
    return CopilotFirstUsePlan(
        targetHost=socket.gethostname(), venv=str(path), interpreter=str(path / "Scripts" / "python.exe"),
        cache=str(path / ".orche" / "runtime" / "1.0.114" / "prebuilds" / "win32-x64"),
        wheel=_COPILOT_SETUP_WHEEL,
        runtime=_COPILOT_SETUP_RUNTIME,
    )


@dataclass(frozen=True)
class CopilotFirstUsePreview:
    """Plain text for an installer-owned, dismiss-only preview."""

    title: str
    body: str
    dismiss_label: str = field(default="Close", init=False)


def render_copilot_first_use_preview(plan: CopilotFirstUsePlan) -> CopilotFirstUsePreview | None:
    """Project the local preview into plain text; no consent or UI is created."""
    if (type(plan) is not CopilotFirstUsePlan or plan.status != "PREVIEW_ONLY"
            or plan.authorizesExecution is not False):
        return None
    artifacts = (plan.wheel, plan.runtime)
    if any(type(artifact) is not FirstUseArtifact for artifact in artifacts):
        return None
    fields = (plan.targetHost, plan.venv, plan.interpreter, plan.cache,
              *(value for artifact in artifacts for value in (artifact.name, artifact.source, artifact.sha256)))
    if any(type(value) is not str or not value.strip() or len(value) > 512 or not value.isprintable()
           for value in fields):
        return None
    if any(len(artifact.sha256) != 64 or any(ch not in "0123456789abcdef" for ch in artifact.sha256)
           for artifact in artifacts):
        return None
    lines = [
        "Preview only. Closing this preview does not approve installation.",
        "",
        f"Target computer: {plan.targetHost}",
        f"Proposed Python environment: {plan.venv}",
        f"Proposed worker Python: {plan.interpreter}",
        f"Proposed private runtime cache: {plan.cache}",
    ]
    for label, artifact in zip(("Python SDK wheel", "Matching Windows x64 runtime"), artifacts, strict=True):
        lines.extend(("", f"{label}: {artifact.name}",
                      f"Source: {artifact.source}", f"SHA-256: {artifact.sha256}"))
    lines.extend(("", "This preview does not pin the Python dependency set.",
                  "It does not change authentication, run a model, or enable MCP."))
    return CopilotFirstUsePreview("Orche: Copilot setup preview", "\n".join(lines))


def _command(arguments: list[str], *, windows: bool) -> str:
    if windows:
        return "& " + " ".join("'" + value.replace("'", "''") + "'" for value in arguments)
    return shlex.join(arguments)


def setup_guidance(provider: str, python: str | None, *, windows: bool | None = None) -> str:
    """Render commands only; no environment inspection, download or execution."""
    spec = SDK_PROVIDERS[provider]
    lines = [
        f"Official agent SDK setup: {spec['label']}",
        "Information only: nothing installed, configured, authenticated or launched.",
        "Native Lead integration and programmatic worker setup are separate.",
    ]
    if spec["package"] is None:
        lines.append("No official agent SDK installation recipe has been verified here for this provider.")
        lines.append("No ordinary API client or CLI is substituted for an agent SDK.")
        lines.append("The vendor documents Grok Build through Agent Client Protocol (ACP), a separate CLI integration, not a verified Grok Python agent SDK package.")
        lines.append("Official integration documentation: " + spec["source"])
        return "\n".join(lines)
    if not python or not python.strip() or any(character in python for character in "\r\n\0"):
        raise ValueError("Specify --sdk-python with the Python executable of the selected worker environment.")
    windows = os.name == "nt" if windows is None else windows
    lines.extend([
        "Select a dedicated environment for the worker; do not assume the installer or global Python is that environment.",
        "These commands do not select/register that environment in a worker launcher.",
        "Launch the repository SDK entrypoint with that same selected Python; its process owner uses the same interpreter for workers. Do not inject another environment through PYTHONPATH.",
        "The base installer Python is separate from the selected provider worker environment.",
        "Official package contents: " + spec["runtime"],
        "Official instructions: " + spec["source"],
        "If the official package is missing, run only after reviewing the package and runtime installation:",
        _command([python, "-m", "pip", "install", spec["package"]], windows=windows),
        _command([python, "-m", "pip", "check"], windows=windows),
        "pip resolves published Python/dependency compatibility, not Orchestrarium adapter compatibility.",
        "Record the installed version and verify the selected adapter before model use; this proposal does not claim a new adapter is implemented.",
        spec["auth"],
    ])
    return "\n".join(lines)


def environment_python(directory: Path) -> Path:
    """Return the platform venv interpreter, without PATH/global fallback."""
    return directory / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


# A selected venv's CPython does not set sys.prefix to the venv under -S
# before 3.14. Bind the interpreter directory and pyvenv.cfg instead, and
# compute only this venv's local metadata roots using its explicit scheme.
_PACKAGE_PRESENT = 0
_PACKAGE_ABSENT = 10
_PACKAGE_UNKNOWN = 2
_PRESENCE_PROBE = r"""
from email.parser import Parser
from pathlib import Path
import re
import stat
import sys
import sysconfig

def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()

def local_mode(path):
    details = path.lstat()
    if getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return 0
    return details.st_mode

def probe():
    root = Path(sys.argv[1]).resolve(strict=True)
    want = normalize(sys.argv[2])
    paths = sysconfig.get_paths("venv", vars={"base": str(root), "platbase": str(root)})
    scripts = Path(paths["scripts"]).resolve(strict=True)
    if not scripts.is_relative_to(root) or not Path(sys.executable).parent.samefile(scripts):
        return 2
    cfg = root / "pyvenv.cfg"
    if cfg.is_symlink() or not cfg.is_file():
        return 2
    entries = [value.strip().lower()
               for line in cfg.read_text(encoding="utf-8").splitlines()
               for key, separator, value in (line.partition("="),)
               if separator and key.strip().lower() == "include-system-site-packages"]
    if entries != ["false"]:
        return 2
    sites = set()
    matches = []
    for key in ("purelib", "platlib"):
        path = Path(paths[key]).resolve()
        if not path.is_relative_to(root):
            return 2
        if path in sites:
            continue
        sites.add(path)
        try:
            entries = list(path.iterdir())
        except FileNotFoundError:
            continue
        for entry in entries:
            suffix = entry.suffix.lower()
            if suffix not in {".dist-info", ".egg-info"} or (
                    normalize(entry.stem.partition("-")[0]) != want and normalize(entry.stem) != want):
                continue
            mode = local_mode(entry)
            if stat.S_ISDIR(mode):
                leaf = entry / ("METADATA" if suffix == ".dist-info" else "PKG-INFO")
            elif suffix == ".egg-info" and stat.S_ISREG(mode):
                leaf = entry
            else:
                return 2
            if not stat.S_ISREG(local_mode(leaf)):
                return 2
            matches.append(leaf)
    if not matches:
        return 10
    if len(matches) != 1:
        return 2
    # Read only the checked leaf: distribution metadata fallback may probe
    # additional paths and follow a link even under an ordinary directory.
    info = Parser().parsestr(matches[0].read_text(encoding="utf-8"), headersonly=True)
    names, versions = info.get_all("Name") or [], info.get_all("Version") or []
    return 0 if (len(names) == len(versions) == 1 and normalize(names[0]) == want
                 and versions[0].strip()) else 2

try:
    result = probe()
except (OSError, RuntimeError, TypeError, ValueError, KeyError):
    result = 2
raise SystemExit(result)
"""


def environment_argument_outcome(provider: str, directory: str, *, apply: bool):
    """Return an immediate (status, stdout, stderr) outcome, without inspecting a venv."""
    if SDK_PROVIDERS[provider]["package"] is None:
        message = "No verified agent SDK package to install; nothing applied." if apply else ""
        return (2 if apply else 0), setup_guidance(provider, None), message
    if not directory or not directory.strip() or any(c in directory for c in "\r\n\0"):
        raise ValueError("Specify --sdk-venv with the selected environment directory.")
    return None


def setup_environment(provider: str, directory: str, *, apply: bool = False) -> int:
    """Preview or apply an explicitly selected official package installation.

    An existing venv is an explicit user selection, not an Orchestrarium-owned
    installation. Its unrelated contents are retained; never upgrade an existing SDK.
    No worker, authentication or model call is started here.
    """
    spec = SDK_PROVIDERS[provider]
    early = environment_argument_outcome(provider, directory, apply=apply)
    if early is not None:
        status, output, error = early
        print(output)
        if error:
            print(error, file=sys.stderr)
        return status
    target = Path(directory).expanduser().absolute()
    python = environment_python(target)
    existing = target.exists()
    if existing and (not target.is_dir() or not (target / "pyvenv.cfg").is_file() or not python.is_file()):
        raise ValueError("Selected existing directory is not a complete Python venv; it was not modified. Repair it explicitly or select a new environment directory.")
    print(setup_guidance(provider, str(python)), flush=True)
    print("Base Python for a new environment: " + sys.executable, flush=True)
    print("This uses the current installer Python, not an automatic Python upgrade.", flush=True)
    print("The selected venv is reused; an existing SDK is never upgraded." if existing
          else "A new isolated Python venv will be created at: " + str(target), flush=True)
    create = [sys.executable, "-I", "-m", "venv", str(target)]
    probe = [str(python), "-I", "-S", "-B", "-c", _PRESENCE_PROBE, str(target), spec["package"]]
    install = [str(python), "-I", "-m", "pip", "--isolated", "install", "--no-cache-dir",
               "--disable-pip-version-check", "--index-url", "https://pypi.org/simple", spec["package"]]
    check = [str(python), "-I", "-m", "pip", "--isolated", "check"]
    print("Selected operation plan:", flush=True)
    if not existing:
        print(_command(create, windows=os.name == "nt"), flush=True)
    print("Check official package metadata in the selected venv without importing the provider.", flush=True)
    print("Only if missing:", flush=True)
    for command in (install, check):
        print(_command(command, windows=os.name == "nt"), flush=True)
    if not apply:
        print("Preview only. Add --apply to check presence and install only if absent.", flush=True)
        return 0
    temporary = None
    success = False
    environment = {name: value for name, value in os.environ.items()
                   if not name.upper().startswith("PIP_")
                   and name.upper() not in {"PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "VIRTUAL_ENV"}}
    environment["PIP_CONFIG_FILE"] = os.devnull

    def status(command):
        return subprocess.run(command, env=environment, check=False).returncode

    def prepare_temporary():
        target.parent.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix=".sdk-setup-", dir=target.parent))
        environment.update(TEMP=str(directory), TMP=str(directory), TMPDIR=str(directory))
        return directory

    def report_failure(result):
        print(f"SDK setup stopped with exit {result}; the selected environment is retained. "
              "Retry a complete venv, or explicitly repair/select a new directory after partial creation.",
              file=sys.stderr)
        return result

    try:
        if not existing:
            temporary = prepare_temporary()
            if (result := status(create)):
                return report_failure(result)
        presence = status(probe)
        if presence == _PACKAGE_PRESENT:
            success = True
            print("Official package metadata present; no installation or upgrade performed.", flush=True)
            print("No worker, authentication or model call was started; adapter compatibility is a separate check.", flush=True)
            return 0
        if presence != _PACKAGE_ABSENT:
            print("SDK presence could not be established in the selected venv; no package changes were made.",
                  file=sys.stderr)
            return report_failure(presence)
        if temporary is None:
            temporary = prepare_temporary()
        for command in (install, check):
            if (result := status(command)):
                return report_failure(result)
        if status(probe) != _PACKAGE_PRESENT:
            print("Official package metadata could not be verified after pip completed.", file=sys.stderr)
            return report_failure(_PACKAGE_UNKNOWN)
        success = True
        print("Official SDK installation and pip check completed. Selected worker Python: " + str(python), flush=True)
        print("No worker, authentication or model call was started; adapter compatibility is a separate check.", flush=True)
        return 0
    except OSError as exc:
        print(f"SDK setup could not execute: {exc}. Selected environment retained.", file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            if success:
                try:
                    shutil.rmtree(temporary)
                except OSError as exc:
                    print(f"SDK installation succeeded, but temporary cleanup needs attention: {temporary}: {exc}", file=sys.stderr)
            else:
                print("Setup temporary diagnostics retained at: " + str(temporary), file=sys.stderr)
