"""Official agent SDK setup proposals and explicit isolated installation.

This catalog is separate from qualified native host integrations in clients.py.
Official packages own their dependencies and runtimes. Orchestrarium does not
rewrite their metadata, remove dependencies, or redistribute their binaries.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
import ntpath
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from typing import Mapping
from urllib.parse import quote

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
        "integration": "The vendor documents Grok Build through Agent Client Protocol (ACP), a separate CLI integration, not a verified Grok Python agent SDK package.",
    },
    "minimax": {
        "label": "MiniMax Code",
        "package": None,
        "source": "https://github.com/MiniMax-AI/minimax-code/blob/da22f11c55d4748155d7162c1030414228a00565/README.md",
        "integration": "The vendor documents MiniMax Code through Agent Client Protocol (ACP), mcode acp. Orche's ACP adapter is source-only; production acquisition remains held. The vendor's separate Python agent SDK is not qualified by the ACP fixtures.",
    },
    "mimo": {
        "label": "MiMoCode",
        "package": None,
        "source": "https://github.com/XiaomiMiMo/MiMo-Code/blob/e37f2c2d01460df19b31d67b8116d6c66fe33db8/packages/cli/src/cli/cmd/acp.ts",
        "integration": "The vendor documents MiMoCode through Agent Client Protocol (ACP), mimo acp. Orche's ACP adapter is source-only; production acquisition remains held. The public ACP Python client is not a MiMo-branded Python agent SDK.",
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
    size: int


@dataclass(frozen=True)
class CopilotFirstUseRelease:
    """A selected SDK wheel and its declared matching Windows runtime, as review data."""

    wheel: FirstUseArtifact
    runtime: FirstUseArtifact


_COPILOT_SETUP_WHEEL = FirstUseArtifact(
    "microsoft_copilot_sdk-2.0.1-py3-none-any.whl",
    "beb3a37d64947700b39761187409cf2104e711328db517e3d070837da89e6a77",
    "https://pypi.org/project/microsoft-copilot-sdk/2.0.1/",
    1_119_194,
)
_COPILOT_SETUP_RUNTIME = FirstUseArtifact(
    "github-copilot-1.0.114-win32-x64.tgz",
    "c0da836b0f7ea6a3baebead85e70092e5112dccc5c63f92398e536ba3ca8ca0a",
    "https://github.com/github/copilot-cli/releases/tag/v1.0.114",
    101_076_969,
)


@dataclass(frozen=True)
class CopilotSetupAssetPin:
    name: str
    size: int
    sha256: str


def _artifact_pin(artifact: FirstUseArtifact) -> CopilotSetupAssetPin:
    return CopilotSetupAssetPin(artifact.name, artifact.size, artifact.sha256)


# Historical source-qualified preview and archive-verifier pins. They are not
# an upper version limit or a claim about newer runtime compatibility.
_COPILOT_REQUIRED_SETUP_PINS = tuple(map(_artifact_pin, (_COPILOT_SETUP_WHEEL, _COPILOT_SETUP_RUNTIME)))


def _selected_release_version(release: CopilotFirstUseRelease) -> str:
    if type(release) is not CopilotFirstUseRelease:
        raise ValueError("Expected an exact Copilot release descriptor.")
    for artifact in (release.wheel, release.runtime):
        if (type(artifact) is not FirstUseArtifact or type(artifact.name) is not str
                or type(artifact.source) is not str or type(artifact.size) is not int or artifact.size <= 0
                or type(artifact.sha256) is not str or re.fullmatch(r"[0-9a-f]{64}", artifact.sha256) is None):
            raise ValueError("Expected exact release artifact pins.")
    sdk = re.fullmatch(r"microsoft_copilot_sdk-([0-9]+(?:\.[0-9]+)+(?:a[0-9]+|b[0-9]+|rc[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?)-py3-none-any\.whl",
                       release.wheel.name)
    cli = re.fullmatch(r"github-copilot-([0-9]+\.[0-9]+\.[0-9]+)-win32-x64\.tgz", release.runtime.name)
    if (not sdk or not cli
            or release.wheel.source != f"https://pypi.org/project/microsoft-copilot-sdk/{sdk[1]}/"
            or release.runtime.source != f"https://github.com/github/copilot-cli/releases/tag/v{cli[1]}"):
        raise ValueError("Expected one exact SDK release and its selected Windows x64 runtime.")
    return cli[1]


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


def _check_copilot_setup_pin_composition(approved: tuple[CopilotSetupAssetPin, ...],
                                         required_pins: tuple[CopilotSetupAssetPin, ...]) -> None:
    """Data-only structure check against an exact independently selected pair."""
    runtime_name = required_pins[1].name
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
        if (pin.name != runtime_name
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
    if not all(required in approved for required in required_pins):
        raise CopilotSetupAssetError("copilot_setup_archive_required_pin")


def _validate_copilot_setup_pins(approved: tuple[CopilotSetupAssetPin, ...]) -> None:
    # The byte verifier does not accept an alternate caller-selected release.
    _check_copilot_setup_pin_composition(approved, _COPILOT_REQUIRED_SETUP_PINS)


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
    _validate_copilot_setup_pins(approved)
    _check_copilot_setup_asset_bytes(approved, opened)


def _check_copilot_setup_asset_bytes(approved, opened):
    """Check only bytes for a source-owner-selected inventory."""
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
class CopilotFirstUseInputs:
    """Exact inputs supplied by the future installer owner after independent verification."""

    basePython: str
    basePythonSha256: str
    baseRuntimeEvidenceSha256: str
    baseBootstrapWheelSha256: str
    pythonVersion: tuple[int, int, int]
    pythonAbi: str
    pythonPlatform: str
    staging: str
    closureEvidenceSha256: str
    assets: tuple[tuple[CopilotSetupAssetPin, str], ...]


@dataclass(frozen=True)
class CopilotFirstUsePlan:
    targetHost: str
    venv: str
    interpreter: str
    cache: str
    wheel: FirstUseArtifact
    runtime: FirstUseArtifact
    inputs: CopilotFirstUseInputs | None = field(default=None, kw_only=True)
    status: str = field(default="PREVIEW_ONLY", init=False)
    authorizesExecution: bool = field(default=False, init=False)
    scope: str = field(default=(
        "Proposed only: the Copilot SDK and its Python dependencies in the selected "
        "isolated venv, and the matching native runtime in its private cache. "
        "No authentication, model, MCP, or change to an explicit CLI path. "
        "Applying requires a separate trusted user action; this command cannot apply."
    ), init=False)


def _copilot_first_use_path(directory: str) -> PureWindowsPath:
    """Validate spelling only; no claim of fixed volume or no-follow custody."""
    if (type(directory) is not str or not directory.strip()
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in directory)):
        raise ValueError("Select an absolute local venv directory.")
    path = PureWindowsPath(directory)
    if (not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isascii()
            or not path.drive[0].isalpha() or len(path.parts) < 2
            or any(part in (".", "..") or part != part.rstrip(". ")
                   or any(c in '<>:"|?*' for c in part) or (ntpath.isreserved(part) if hasattr(ntpath, "isreserved")
                                                          else PureWindowsPath(part).is_reserved())
                   for part in path.parts[1:])):
        raise ValueError("Select an unambiguous local venv directory, not a share or device path.")
    return path


def _copilot_first_use_locations(venv: PureWindowsPath, runtime_version: str | None = None) -> tuple[str, str]:
    if runtime_version is None:
        runtime_version = _selected_release_version(CopilotFirstUseRelease(_COPILOT_SETUP_WHEEL, _COPILOT_SETUP_RUNTIME))
    return (str(venv / "Scripts" / "python.exe"),
            str(venv / ".orche" / "runtime" / runtime_version / "prebuilds" / "win32-x64"))


def copilot_first_use_plan(directory: str, *, selected_release: CopilotFirstUseRelease | None = None) -> CopilotFirstUsePlan:
    """Unqualified local preview; no file reads, process or consent.

    The owner may supply an independently selected exact release as data. This
    function cannot verify the SDK-to-runtime relationship, dependency closure,
    source provenance or installer authority. The public CLI uses the historical
    preview pair, not a caller-provided release.
    """
    import platform
    import socket

    if "COPILOT_CLI_PATH" in os.environ:
        raise ValueError("COPILOT_CLI_PATH is set, so the managed first-use plan is unavailable. This preview did not install or replace the CLI.")
    if platform.system() != "Windows" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("Managed Copilot runtime proposal is qualified only for Windows x64.")
    path = _copilot_first_use_path(directory)
    release = (CopilotFirstUseRelease(_COPILOT_SETUP_WHEEL, _COPILOT_SETUP_RUNTIME)
               if selected_release is None else selected_release)
    python, cache = _copilot_first_use_locations(path, _selected_release_version(release))
    return CopilotFirstUsePlan(targetHost=socket.gethostname(), venv=str(path), interpreter=python,
                               cache=cache, wheel=release.wheel, runtime=release.runtime)


@dataclass(frozen=True)
class CopilotFirstUsePreview:
    """Plain text for an installer-owned, dismiss-only preview."""

    title: str
    body: str
    dismiss_label: str = field(default="Close", init=False)


def _checked_copilot_first_use_inputs(plan: CopilotFirstUsePlan, inputs: CopilotFirstUseInputs):
    if (type(plan) is not CopilotFirstUsePlan or plan.status != "PREVIEW_ONLY"
            or plan.authorizesExecution is not False or type(inputs) is not CopilotFirstUseInputs):
        raise ValueError("Expected a Copilot preview and exact installer inputs, not approval.")
    runtime_version = _selected_release_version(CopilotFirstUseRelease(plan.wheel, plan.runtime))
    if type(plan.targetHost) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", plan.targetHost):
        raise ValueError("Copilot target host is not a plain host name.")
    paths = (plan.venv, inputs.staging, inputs.basePython)
    if any(type(value) is not str or len(value) > 512 or not value.isprintable() for value in paths):
        raise ValueError("Expected exact printable first-use paths.")
    venv, stage, base = map(_copilot_first_use_path, paths)
    selected_python, selected_cache = _copilot_first_use_locations(venv, runtime_version)
    if (str(venv) != plan.venv or str(stage) != inputs.staging or str(base) != inputs.basePython
            or selected_python != plan.interpreter or selected_cache != plan.cache
            or venv.is_relative_to(stage) or stage.is_relative_to(venv)
            or base.is_relative_to(venv) or venv.is_relative_to(base)
            or base.is_relative_to(stage) or stage.is_relative_to(base)
            or base.suffix.lower() != ".exe"):
        raise ValueError("Copilot first-use inputs do not match distinct setup locations.")
    if (type(inputs.pythonVersion) is not tuple or len(inputs.pythonVersion) != 3
            or any(type(value) is not int or not 0 <= value <= 999 for value in inputs.pythonVersion)
            or inputs.pythonVersion[0] != 3 or inputs.pythonVersion[1] < 11
            or inputs.pythonAbi != f"cp3{inputs.pythonVersion[1]}"
            or inputs.pythonPlatform != "win_amd64"):
        raise ValueError("Expected one exact supported CPython tuple with a standard Windows x64 ABI.")
    if any(type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None
           for value in (inputs.basePythonSha256, inputs.baseRuntimeEvidenceSha256,
                         inputs.baseBootstrapWheelSha256, inputs.closureEvidenceSha256)):
        raise ValueError("Expected exact Python binary, base inventory, bootstrap wheel and dependency evidence digests.")
    if (type(inputs.assets) is not tuple or not 3 <= len(inputs.assets) <= 32
            or any(type(row) is not tuple or len(row) != 2 or type(row[1]) is not str
                   for row in inputs.assets)):
        raise ValueError("Expected a bounded wheel closure and one exact runtime archive.")
    _check_copilot_setup_pin_composition(tuple(pin for pin, _ in inputs.assets),
                                         (_artifact_pin(plan.wheel), _artifact_pin(plan.runtime)))
    for pin, source in inputs.assets:
        if pin.name == plan.runtime.name:
            correct = source == plan.runtime.source.replace("/tag/", "/download/") + "/" + pin.name
        else:
            correct = re.fullmatch(
                r"https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{60}/"
                + re.escape(quote(pin.name, safe="-_.")), source
            ) is not None
        if not correct:
            raise ValueError("Expected the exact official archive origin, not a user-supplied mirror.")
    return replace(inputs, assets=tuple(sorted(inputs.assets, key=lambda row: row[0].name)))


def bind_copilot_first_use_inputs(plan: CopilotFirstUsePlan, inputs: CopilotFirstUseInputs) -> CopilotFirstUsePlan:
    """Normalize an owner-supplied exact input record for review, not enactment.

    This only checks composition and source URL shape. The future retained
    installer must establish closure completeness, artifact provenance, target
    and interpreter identity, and consent separately. The public CLI does not
    call this until there is an actual owner for those checks.
    """
    if type(plan) is not CopilotFirstUsePlan or plan.inputs is not None:
        raise ValueError("Bind inputs only to a fresh unqualified preview.")
    return replace(plan, inputs=_checked_copilot_first_use_inputs(plan, inputs))


def _copilot_first_use_writes(plan, inputs):
    return (f"Stage approved archives and temporary files: {inputs.staging}",
            f"Create a new isolated venv and install the exact wheels: {plan.venv}",
            f"Materialize the matching runtime: {plan.cache}")


def _copilot_first_use_digest(plan, inputs):
    record = {"schema": "copilot-first-use-preflight-v3", "preview": asdict(replace(plan, inputs=inputs)),
              "intended_writes": _copilot_first_use_writes(plan, inputs)}
    data = json.dumps(record, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def copilot_first_use_binding(plan: CopilotFirstUsePlan) -> str | None:
    """Data binding for exact inputs only. A matching digest grants no authority."""
    if type(plan) is not CopilotFirstUsePlan or plan.inputs is None:
        return None
    return _copilot_first_use_digest(plan, _checked_copilot_first_use_inputs(plan, plan.inputs))


_COPILOT_PREVIEW_RU = {
    "Preview only. Closing this preview does not approve installation.": "Только предпросмотр. Закрытие окна не означает согласия на установку.",
    "Target computer": "Целевой компьютер",
    "Base interpreter": "Базовый интерпретатор",
    "Base interpreter SHA-256": "SHA-256 базового интерпретатора",
    "Base runtime inventory and notices SHA-256": "SHA-256 состава и уведомлений базовой среды",
    "Selected bundled bootstrap wheel SHA-256": "SHA-256 выбранного входящего пакета wheel для начальной установки",
    "Selected existing base remains unchanged.": "Выбранная существующая базовая среда останется без изменений.",
    "Worker interpreter": "Интерпретатор рабочего процесса",
    "Closure evidence SHA-256": "SHA-256 сведений о комплекте зависимостей",
    "Exact plan SHA-256": "SHA-256 этого плана",
    "Intended writes:": "Планируемые изменения:",
    "Stage approved archives and temporary files": "Подготовить одобренные архивы и временные файлы",
    "Create a new isolated venv and install the exact wheels": "Создать изолированное окружение и установить указанные пакеты wheel",
    "Materialize the matching runtime": "Разместить совместимую исполняемую среду",
    "Archive": "Архив",
    "Source": "Источник",
    "Bytes": "Размер в байтах",
    "No model, login, MCP, or explicit CLI changes.": "Запуска модели, входа в аккаунт и изменений настроек MCP или командной строки не будет.",
    "This data is not consent and does not start setup.": "Эти сведения не означают согласия и не запускают установку.",
    "Proposed Python environment": "Предлагаемое окружение Python",
    "Proposed worker Python": "Предлагаемый интерпретатор рабочего процесса",
    "Proposed private runtime cache": "Предлагаемый локальный кеш исполняемой среды",
    "Python SDK wheel": "Пакет wheel для Python SDK",
    "Matching Windows x64 runtime": "Совместимая исполняемая среда для Windows x64",
    "This preview does not pin the Python dependency set.": "Этот предварительный план не фиксирует набор зависимостей Python.",
    "It does not change authentication, run a model, or enable MCP.": "Он не меняет параметры входа, не запускает модель и не включает MCP.",
}


def _render_bound_copilot_first_use(plan: CopilotFirstUsePlan, tr) -> CopilotFirstUsePreview | None:
    try:
        inputs = _checked_copilot_first_use_inputs(plan, plan.inputs)
    except ValueError:
        return None
    py = ".".join(map(str, inputs.pythonVersion))
    # The binding owns the canonical write lines. Translate only the label;
    # preserve their order and the complete target value, including any colons.
    writes = []
    for write in _copilot_first_use_writes(plan, inputs):
        label, separator, target = write.partition(": ")
        writes.append(tr(label) + separator + target)
    lines = [
        tr("Preview only. Closing this preview does not approve installation."),
        "",
        f"{tr('Target computer')}: {plan.targetHost}",
        f"{tr('Base interpreter')}: {inputs.basePython}",
        f"{tr('Base interpreter SHA-256')}: {inputs.basePythonSha256}",
        f"{tr('Base runtime inventory and notices SHA-256')}: {inputs.baseRuntimeEvidenceSha256}",
        f"{tr('Selected bundled bootstrap wheel SHA-256')}: {inputs.baseBootstrapWheelSha256}",
        tr("Selected existing base remains unchanged."),
        f"CPython {py}; {inputs.pythonAbi}; {inputs.pythonPlatform}",
        f"{tr('Worker interpreter')}: {plan.interpreter}",
        f"{tr('Closure evidence SHA-256')}: {inputs.closureEvidenceSha256}",
        f"{tr('Exact plan SHA-256')}: {_copilot_first_use_digest(plan, inputs)}",
        "",
        tr("Intended writes:"), *writes,
    ]
    for pin, source in inputs.assets:
        lines.extend(("", f"{tr('Archive')}: {pin.name}", f"{tr('Source')}: {source}",
                      f"{tr('Bytes')}: {pin.size}", f"SHA-256: {pin.sha256}"))
    lines.extend(("", tr("No model, login, MCP, or explicit CLI changes."),
                  tr("This data is not consent and does not start setup.")))
    return CopilotFirstUsePreview("Orche: Copilot setup preview", "\n".join(lines))


def render_copilot_first_use_preview(
    plan: CopilotFirstUsePlan, *, detail_language: str = "en",
) -> CopilotFirstUsePreview | None:
    """Project the local preview into plain text; no consent or UI is created."""
    if (type(plan) is not CopilotFirstUsePlan or plan.status != "PREVIEW_ONLY"
            or plan.authorizesExecution is not False):
        return None
    if type(detail_language) is not str or detail_language not in ("en", "ru"):
        return None

    def tr(label: str) -> str:
        return _COPILOT_PREVIEW_RU.get(label, label) if detail_language == "ru" else label

    if plan.inputs is not None:
        return _render_bound_copilot_first_use(plan, tr)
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
        tr("Preview only. Closing this preview does not approve installation."),
        "",
        f"{tr('Target computer')}: {plan.targetHost}",
        f"{tr('Proposed Python environment')}: {plan.venv}",
        f"{tr('Proposed worker Python')}: {plan.interpreter}",
        f"{tr('Proposed private runtime cache')}: {plan.cache}",
    ]
    for label, artifact in zip(("Python SDK wheel", "Matching Windows x64 runtime"), artifacts, strict=True):
        lines.extend(("", f"{tr(label)}: {artifact.name}",
                      f"{tr('Source')}: {artifact.source}", f"SHA-256: {artifact.sha256}"))
    lines.extend(("", tr("This preview does not pin the Python dependency set."),
                  tr("It does not change authentication, run a model, or enable MCP.")))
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
        lines.append(spec["integration"])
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
import ast
import json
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
    for key in ("purelib", "platlib"):
        path = Path(paths[key]).resolve()
        if not path.is_relative_to(root):
            return 2
        sites.add(path)

    def version_for(want):
        matches = []
        for path in sites:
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
                    raise ValueError("ambiguous metadata entry")
                if not stat.S_ISREG(local_mode(leaf)):
                    raise ValueError("nonordinary metadata leaf")
                matches.append(leaf)
        if not matches:
            return None
        if len(matches) != 1:
            raise ValueError("ambiguous installed distribution")
        # Read only the checked leaf, not a provider or site startup hook.
        info = Parser().parsestr(matches[0].read_text(encoding="utf-8"), headersonly=True)
        names, versions = info.get_all("Name") or [], info.get_all("Version") or []
        if len(names) != 1 or len(versions) != 1 or normalize(names[0]) != want or not versions[0].strip():
            raise ValueError("invalid installed distribution metadata")
        return versions[0].strip()

    if sys.argv[2] == "--copilot-runtime-eligibility":
        selected = json.loads(sys.argv[3])
        if (sys.platform != "win32" or sys.implementation.name != "cpython"
                or tuple(sys.version_info[:2]) < tuple(selected["pythonMinimum"])
                or sys.version_info.releaselevel != "final"
                or sysconfig.get_platform().replace("-", "_") != selected["platform"]
                or version_for("microsoft-copilot-sdk") != selected["sdkVersion"]
                or any(version_for(normalize(name)) is None for name in selected["requiredDistributions"])):
            return 2
        # A runtime-only invocation uses the installed SDK's documented
        # utility, not the offline lock's exact dependency wheel versions.
        # Check its declared runtime pin without importing provider code.
        packages = [path / "copilot" for path in sites if (path / "copilot").exists()]
        if len(packages) != 1 or not stat.S_ISDIR(local_mode(packages[0])):
            return 2
        package = packages[0]
        if any(not stat.S_ISREG(local_mode(package / name))
               for name in ("_cli_version.py", "__main__.py", "_cli_download.py")):
            return 2
        tree = ast.parse((package / "_cli_version.py").read_text(encoding="utf-8"))
        pins = [node.value for node in tree.body
                if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
                and node.target.id == "CLI_VERSION"]
        return 0 if len(pins) == 1 and ast.literal_eval(pins[0]) == selected["runtimeVersion"] else 2

    if sys.argv[2] != "--copilot-local-lock":
        return 0 if version_for(normalize(sys.argv[2])) is not None else 10
    lock = json.loads(sys.argv[3])
    target = lock["target"]
    actual = list(sys.version_info[:3])
    if (sys.platform != "win32" or sys.implementation.name != "cpython"
            or actual != target["version"] or sys.version_info.releaselevel != "final"
            or target["abi"] != f"cp{actual[0]}{actual[1]}"
            or sysconfig.get_platform().replace("-", "_") != target["platform"]
            or sysconfig.get_config_var("Py_GIL_DISABLED") not in (None, 0)
            or sysconfig.get_config_var("Py_DEBUG") not in (None, 0)):
        return 2
    missing = []
    for project, wanted in lock["versions"].items():
        installed = version_for(normalize(project))
        if installed is None:
            missing.append(project)
        elif installed != wanted:
            return 2  # Never replace an existing distribution in the selected venv.
    print(json.dumps(missing))
    return 0

try:
    result = probe()
except (OSError, RuntimeError, TypeError, ValueError, KeyError, SyntaxError):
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


def _read_owned_copilot_local_lock():
    """Read installer-owned metadata selection; a local artifact path is not a pin."""
    source = Path(__file__).with_name("copilot-locks") / "windows-x64.json"
    return json.loads(source.read_text(encoding="utf-8"))


def _owned_copilot_release(lock):
    if lock["schema"] != "orche.copilot-local-install-lock.v1":
        raise ValueError("Unknown installer-owned Copilot lock.")
    wheels, runtime = lock["wheels"], lock["runtime"]
    sdk, = [row for row in wheels if row["project"] == "microsoft-copilot-sdk"]
    release = CopilotFirstUseRelease(
        FirstUseArtifact(sdk["name"], sdk["sha256"],
                         f"https://pypi.org/project/microsoft-copilot-sdk/{lock['sdkVersion']}/", sdk["size"]),
        FirstUseArtifact(runtime["name"], runtime["sha256"],
                         f"https://github.com/github/copilot-cli/releases/tag/v{lock['runtimeVersion']}", runtime["size"]),
    )
    _selected_release_version(release)
    return release


def _local_copilot_lock_data(lock):
    release = _owned_copilot_release(lock)
    wheels, runtime = lock["wheels"], lock["runtime"]
    pins = tuple(CopilotSetupAssetPin(row["name"], row["size"], row["sha256"])
                 for row in wheels + [runtime])
    _check_copilot_setup_pin_composition(pins, (_artifact_pin(release.wheel), _artifact_pin(release.runtime)))
    versions = {row["project"]: row["version"] for row in wheels}
    if len(versions) != len(wheels) or versions["microsoft-copilot-sdk"] != lock["sdkVersion"]:
        raise ValueError("Ambiguous source-owned Copilot wheel closure.")
    return wheels, runtime, pins, {"target": lock["target"], "versions": versions}


def _local_copilot_wheel_selection(artifact_source, data, missing):
    """Locations only; verify just the source-owned bytes actually needed."""
    wheels, runtime, pins, _ = data
    expected = {row["name"] for row in wheels}
    needed = {row["name"] for row in wheels if row["project"] in missing}
    if type(artifact_source) is not str or not artifact_source.strip() or any(c in artifact_source for c in "\r\n\0"):
        raise ValueError("Specify a local directory or a JSON name-to-path inventory.")
    location = Path(artifact_source).expanduser().absolute()
    if location.is_dir():
        artifacts = {name: location / name for name in needed}
        if (location / runtime["name"]).is_file():
            artifacts[runtime["name"]] = location / runtime["name"]
    elif not location.exists() and not needed:
        # Already-matching selected venv: no wheel or runtime is needed.
        artifacts = {}
    else:
        # This file contains only names and paths, not release data or pins.
        artifacts = json.loads(location.read_text(encoding="utf-8"))
    if (type(artifacts) is not dict or not needed <= set(artifacts)
            or not set(artifacts) <= expected | {runtime["name"]}):
        raise ValueError("Select the missing exact local SDK wheels; no substitute or extra artifact.")
    paths = {name: Path(artifacts[name]) for name in needed}
    if any(not path.is_absolute() or path.name != name for name, path in paths.items()):
        raise ValueError("Local Copilot assets require exact absolute file locations.")
    with ExitStack() as opened:
        descriptors = {name: opened.enter_context(paths[name].open("rb")).fileno() for name in needed}
        _check_copilot_setup_asset_bytes(tuple(pin for pin in pins if pin.name in needed), descriptors)
    runtime_checked = False
    if runtime["name"] in artifacts:
        try:
            path = Path(artifacts[runtime["name"]])
            if (not path.is_absolute() or path.name != runtime["name"]
                    or any(c in str(path) for c in "\r\n\0")):
                raise ValueError("Invalid optional runtime archive location.")
            with path.open("rb") as stream:
                _check_copilot_setup_asset_bytes(tuple(pin for pin in pins if pin.name == runtime["name"]),
                                                 {runtime["name"]: stream.fileno()})
            paths[runtime["name"]] = path
            runtime_checked = True
        except (OSError, TypeError, ValueError):
            print("Local runtime archive was not verified; SDK-only setup is independent.", file=sys.stderr)
    return paths, runtime_checked


def _missing_copilot_wheels(python, target, locked, environment):
    probe = [str(python), "-I", "-S", "-B", "-c", _PRESENCE_PROBE,
             str(target), "--copilot-local-lock", json.dumps(locked)]
    result = subprocess.run(probe, env=environment, check=False, capture_output=True, text=True)
    if result.returncode:
        return None
    try:
        names = json.loads(result.stdout)
        if (type(names) is not list or not all(type(name) is str for name in names)
                or len(names) != len(set(names)) or not set(names) <= set(locked["versions"])):
            return None
        return set(names)
    except (TypeError, ValueError):
        return None


def setup_environment(provider: str, directory: str, *, apply: bool = False,
                      artifacts: str | None = None) -> int:
    """Preview or apply an explicitly selected official package installation.

    An existing venv is an explicit user selection, not an Orchestrarium-owned
    installation. Its unrelated contents are retained; never upgrade an existing SDK.
    The local-artifact option uses installer-owned pins for an existing
    isolated venv. It does not accept a caller-supplied lock or provision a CLI.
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
    local_data = None
    if artifacts is not None:
        if provider != "copilot" or not existing:
            raise ValueError("Exact local Copilot setup requires a selected existing isolated venv.")
        if type(artifacts) is not str or not artifacts.strip() or any(c in artifacts for c in "\r\n\0"):
            raise ValueError("Specify a local directory or a JSON name-to-path inventory.")
        try:
            local_lock = _read_owned_copilot_local_lock()
            local_data = _local_copilot_lock_data(local_lock)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"Installer-owned SDK lock unavailable: {exc}", file=sys.stderr)
            return 2
        print(f"Selected local SDK {local_lock['sdkVersion']} package setup in {target}. ", flush=True)
        print(f"Installer-owned lock: {len(local_data[0])} wheels; selected files: {artifacts}.", flush=True)
        print("No runtime or model will be started; only missing exact wheels can be installed.", flush=True)
        if not apply:
            print("Preview only. No local archives or environment changes applied.", flush=True)
            return 0
    if artifacts is None:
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
    if artifacts is None:
        print("Selected operation plan:", flush=True)
        if not existing:
            print(_command(create, windows=os.name == "nt"), flush=True)
        print("Check official package metadata in the selected venv without importing the provider.", flush=True)
        print("Only if missing:", flush=True)
        for command in (install, check):
            print(_command(command, windows=os.name == "nt"), flush=True)
    else:
        print("Match the installer-owned lock and selected venv metadata; install only missing exact local wheels.", flush=True)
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
        if artifacts is not None:
            data = local_data
            wheels, _, _, locked = data
            missing = _missing_copilot_wheels(python, target, locked, environment)
            if missing is None:
                print("Selected venv metadata or target does not match the exact local SDK lock; nothing installed.",
                      file=sys.stderr)
                return 2
            try:
                paths, runtime_checked = _local_copilot_wheel_selection(artifacts, data, missing)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"Exact local SDK assets could not be verified: {exc}", file=sys.stderr)
                return 2
            if missing:
                temporary = prepare_temporary()
                requirements = temporary / "copilot-local-requirements.txt"
                # pip consumes only exact local wheel paths and verifies hashes
                # again at consumption; no registry, dependency resolution or upgrade.
                requirements.write_text("".join(
                    f"{row['project']} @ {paths[row['name']].as_uri()} --hash=sha256:{row['sha256']}\n"
                    for row in wheels if row["project"] in missing), encoding="utf-8")
                local_install = [str(python), "-I", "-m", "pip", "--isolated", "install",
                                 "--disable-pip-version-check", "--no-cache-dir", "--no-index",
                                 "--no-deps", "--require-hashes", "-r", str(requirements)]
                if (result := status(local_install)):
                    return report_failure(result)
            # An earlier pip check may have failed after all wheel metadata was
            # written. Matching metadata alone cannot settle a retry.
            if (result := status(check)):
                return report_failure(result)
            if missing and _missing_copilot_wheels(python, target, locked, environment) != set():
                return report_failure(_PACKAGE_UNKNOWN)
            success = True
            print("Exact local SDK package metadata present and pip check passed; existing matching distributions retained.", flush=True)
            if runtime_checked:
                print("Matching pinned runtime archive bytes verified; not unpacked or executed.", flush=True)
            print("CLI selection unchanged. Native runtime and adapter compatibility remain separate.", flush=True)
            return 0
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


def _runtime_components_present(directory: Path, names: list[str]) -> bool:
    try:
        return all((directory / name).is_file() and (directory / name).stat().st_size > 0
                   for name in names)
    except OSError:
        return False


def _copilot_runtime_eligible(python, target, lock, environment):
    selected = dict(lock["runtimeEligibility"], sdkVersion=lock["sdkVersion"],
                    runtimeVersion=lock["runtimeVersion"])
    probe = [str(python), "-I", "-S", "-B", "-c", _PRESENCE_PROBE,
             str(target), "--copilot-runtime-eligibility", json.dumps(selected)]
    return subprocess.run(probe, env=environment, check=False).returncode == 0


def _runtime_projection_matches(destination: Path, projection, *, skip=None) -> bool:
    try:
        root = destination.resolve()
        for name, expected in projection.items():
            if name == skip:
                continue
            file = destination / name
            details = file.lstat()
            if (not file.resolve().is_relative_to(root) or not stat.S_ISREG(details.st_mode)
                    or getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or details.st_size != expected["size"]):
                return False
            digest = hashlib.sha256()
            with file.open("rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(block)
            if digest.hexdigest() != expected["sha256"]:
                return False
        return True
    except (OSError, ValueError, KeyError):
        return False


def _runtime_compatibility_alias(components) -> str:
    alias, = set(components["complete"]) - set(components["wrapper"])
    return alias


def _print_runtime_cli_candidate(destination: Path, components) -> None:
    # This is the vendor cache's compatibility executable, not a new CLI
    # selection or an assertion of native SDK/runtime compatibility.
    print("CLI executable candidate (COPILOT_CLI_PATH; not configured, native compatibility unverified):")
    print(destination.absolute() / _runtime_compatibility_alias(components))


def _verified_runtime_alias_resume(destination: Path, lock) -> bool:
    # The reviewed vendor utility can add a missing compatibility alias
    # without replacing its fully materialized base. Verify the complete
    # selected projection first; never let it overwrite an existing alias.
    components = lock["runtimeComponents"]
    alias = _runtime_compatibility_alias(components)
    wrapper, = [name for name in components["wrapper"] if name.endswith(".exe")]
    projection = lock["runtimeProjection"]
    try:
        (destination / alias).lstat()
    except FileNotFoundError:
        return (set(components["complete"]) <= projection.keys()
                and projection[alias] == projection[wrapper]
                and _runtime_projection_matches(destination, projection, skip=alias))
    except OSError:
        pass
    return False


def setup_copilot_runtime(directory: str, *, apply: bool = False) -> int:
    """Separate ordinary operator request for the SDK's public runtime utility.

    This neither applies SDK package changes nor selects or starts a CLI or
    model. The installer-owned release determines the version and expected
    vendor cache components, not a caller override or a raw archive.
    """
    environment_argument_outcome("copilot", directory, apply=apply)
    target = Path(directory).expanduser().absolute()
    python = environment_python(target)
    if not target.is_dir() or not (target / "pyvenv.cfg").is_file() or not python.is_file():
        raise ValueError("Select an existing isolated Copilot worker environment for runtime setup.")
    if "COPILOT_CLI_PATH" in os.environ:
        selected = Path(os.environ["COPILOT_CLI_PATH"])
        if not selected.is_absolute() or not selected.is_file():
            print("Explicit CLI selection is unavailable. Repair that selection; no runtime provisioned.",
                  file=sys.stderr)
            return 2
        print("Explicit CLI selection retained. No runtime provisioned; compatibility is not established.")
        return 0
    lock = _read_owned_copilot_local_lock()
    _owned_copilot_release(lock)
    runtime = lock["runtime"]
    components = lock["runtimeComponents"]
    version = lock["runtimeVersion"]
    private = target / ".orche" / "runtime" / version

    def pair(base):
        return base / "prebuilds" / components["platform"]

    # Use the SDK's existing complete selected cache when available. Never
    # replace an explicit external override or silently provision a second copy.
    override = os.environ.get("COPILOT_CLI_EXTRACT_DIR")
    if override:
        base = Path(override)
        if not base.is_absolute():
            raise ValueError("Explicit runtime cache must be an absolute directory; unchanged.")
        candidates = [base]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        default = local / components["cacheRoot"] / "cli" / version
        base = private
        candidates = [private, default]
    for candidate in candidates:
        if _runtime_components_present(pair(candidate), components["complete"]):
            print(f"Existing SDK runtime cache components present: {pair(candidate)}.")
            print("No runtime provisioning or selection change. Native compatibility remains separate.")
            _print_runtime_cli_candidate(pair(candidate), components)
            return 0
    if base != private:
        print("Explicit external runtime cache is incomplete; unchanged. Select a private cache or repair it explicitly.",
              file=sys.stderr)
        return 2
    destination = pair(base)
    if not destination.resolve().is_relative_to(target.resolve()):
        raise ValueError("Runtime cache must remain inside the selected worker environment.")
    additive_resume = False
    if destination.exists():
        directory = destination.is_dir()
        occupied = directory and any(destination.iterdir())
        if occupied:
            additive_resume = _verified_runtime_alias_resume(destination, lock)
        if not directory or (occupied and not additive_resume):
            # The public vendor utility can replace incomplete directories and
            # compatibility aliases. Only exact verified additive resume is admitted.
            print("Existing incomplete runtime cache was retained. Repair or select a fresh environment explicitly.",
                  file=sys.stderr)
            return 2
    print(f"Separate Copilot runtime provisioning: SDK {lock['sdkVersion']}, runtime {version}, cache {base}.")
    print(f"The SDK's official utility reuses a complete bundle; otherwise it may download the pinned "
          f"release archive ({runtime['size']} bytes) and checksums. A raw local archive is not a cached bundle.")
    command = [str(python), "-I", "-B", "-m", "copilot", "download-runtime",
               "--in-process", "--version", version]
    if not apply:
        print(_command(command, windows=os.name == "nt"))
        print("Preview only. Add --apply to authorize the runtime operation separately.")
        return 0
    if os.environ.get("COPILOT_CLI_DOWNLOAD_BASE_URL"):
        print("Explicit download source retained; this official-release provisioning route is unavailable with it.",
              file=sys.stderr)
        return 2
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in {"GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN",
                                          "COPILOT_BYOK_API_KEY", "COPILOT_BYOK_BASE_URL", "COPILOT_AUTH_MODE",
                                          "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                                          "PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE", "VIRTUAL_ENV"}
                   and not key.upper().startswith("PIP_")}
    # The override applies only to the vendor provisioning utility, not
    # to later workers or persistent environment variables.
    environment["COPILOT_CLI_EXTRACT_DIR"] = str(base)
    if not _copilot_runtime_eligible(python, target, lock, environment):
        print("Selected environment does not match the SDK runtime utility eligibility; nothing started.",
              file=sys.stderr)
        return 2
    try:
        result = subprocess.run(command, env=environment, check=False).returncode
    except OSError as exc:
        print(f"Official runtime utility could not execute: {exc}", file=sys.stderr)
        return 1
    if result:
        print(f"Official runtime utility stopped ({result}); existing data retained.", file=sys.stderr)
        return result
    if (not _runtime_components_present(destination, components["complete"])
            or (additive_resume and not _runtime_projection_matches(destination, lock["runtimeProjection"]))):
        print("Runtime utility result lacks the expected cache components or exact additive readback; native readiness unconfirmed.",
              file=sys.stderr)
        return 2
    print(f"Official runtime utility completed and cache components are present: {destination}.")
    print("No model, login or CLI selection change; native SDK/runtime compatibility remains separate.")
    _print_runtime_cli_candidate(destination, components)
    return 0
