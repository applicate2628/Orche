"""Re-execute installer entrypoints with a supported Python when necessary."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys


VERSION_FAILURE = (
    "FAIL: Python 3.11 or newer is required to run the Orchestrarium installer."
)
_VERSION_PROBE = (
    "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
)


def _windows_console_attached() -> bool:
    import ctypes
    from ctypes.wintypes import DWORD, HWND

    console = ctypes.WinDLL("kernel32", use_last_error=True)
    console_window = console.GetConsoleWindow
    console_window.argtypes, console_window.restype = (), HWND
    if console_window():
        return True

    # An attached console can have no window handle. A positive count, including
    # the required capacity when one slot is too small, still proves attachment.
    process_list = console.GetConsoleProcessList
    process_list.argtypes, process_list.restype = (ctypes.POINTER(DWORD), DWORD), DWORD
    slot = (DWORD * 1)()
    ctypes.set_last_error(0)
    count = process_list(slot, len(slot))
    error = ctypes.get_last_error()
    if count:
        return True
    if error == 6:  # ERROR_INVALID_HANDLE: verified with a genuinely detached process.
        return False
    if error:
        raise ctypes.WinError(error)
    raise OSError("Windows console process-list query failed without an error code")


def installer_child_options(*, require_known_attachment: bool = False) -> dict:
    if sys.platform != "win32":
        return {}
    try:
        attached = _windows_console_attached()
    except (ImportError, AttributeError, OSError):
        if require_known_attachment:
            raise
        # An unavailable probe does not justify changing legacy stream handling.
        return {}
    if attached:
        return {}
    # Keep each present standard stream directly bound; a missing input gets EOF.
    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        **{name: stream if stream is not None else subprocess.DEVNULL
           for name, stream in zip(("stdin", "stdout", "stderr"),
                                   (sys.stdin, sys.stdout, sys.stderr))},
    }


def _is_current_executable(candidate: str) -> bool:
    try:
        return os.path.samefile(candidate, sys.executable)
    except (FileNotFoundError, OSError):
        return os.path.normcase(os.path.realpath(candidate)) == os.path.normcase(
            os.path.realpath(sys.executable)
        )


def ensure_supported_python(entrypoint: str) -> None:
    """Continue in-place under the first Python 3.11+ candidate."""
    if sys.version_info >= (3, 11):
        return

    for command in ("python3", "python"):
        candidate = shutil.which(command)
        if candidate is None or _is_current_executable(candidate):
            continue
        try:
            result = subprocess.run(
                [candidate, "-c", _VERSION_PROBE],
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except OSError:
            continue
        if result.returncode == 0:
            arguments = [candidate, entrypoint, *sys.argv[1:]]
            options = installer_child_options()
            if options:
                try:
                    child = subprocess.Popen(arguments, **options)
                except (OSError, ValueError):
                    # Do not try another interpreter after an uncertain launch.
                    if sys.stderr is not None:
                        print("FAIL: The windowless Python handoff could not be prepared.", file=sys.stderr)
                    raise SystemExit(2) from None
                raise SystemExit(child.wait())
            try:
                os.execv(candidate, arguments)
            except OSError:
                continue

    print(VERSION_FAILURE, file=sys.stderr)
    raise SystemExit(2)
