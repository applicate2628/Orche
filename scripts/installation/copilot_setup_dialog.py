"""Private Windows control smoke; a button result is not setup authority."""
from __future__ import annotations

from ctypes import POINTER, Structure, byref, c_int, c_long, c_ssize_t, c_uint, c_void_p, c_wchar_p, cast, sizeof
from enum import Enum, auto
import os
import sys

from .sdk_setup import copilot_first_use_binding, render_copilot_first_use_preview


class _Decision(Enum):
    UNAVAILABLE = auto()
    CANCELLED = auto()
    REQUESTED = auto()


_CANCEL = 2  # IDCANCEL, also returned by Escape and the close button.
_CONTINUE = 100
_SYSTEM32 = 0x00000800  # LOAD_LIBRARY_SEARCH_SYSTEM32.


class _Button(Structure):
    # Windows SDK CommCtrl.h uses pshpack1.h for both Task Dialog structures.
    _pack_ = 1
    _fields_ = [("nButtonID", c_int), ("pszButtonText", c_wchar_p)]


class _Config(Structure):
    _pack_ = 1
    _fields_ = [
        ("cbSize", c_uint), ("hwndParent", c_void_p), ("hInstance", c_void_p),
        ("dwFlags", c_int), ("dwCommonButtons", c_int), ("pszWindowTitle", c_wchar_p),
        ("mainIcon", c_void_p), ("pszMainInstruction", c_wchar_p), ("pszContent", c_wchar_p),
        ("cButtons", c_uint), ("pButtons", POINTER(_Button)), ("nDefaultButton", c_int),
        ("cRadioButtons", c_uint), ("pRadioButtons", POINTER(_Button)), ("nDefaultRadioButton", c_int),
        ("pszVerificationText", c_wchar_p), ("pszExpandedInformation", c_wchar_p),
        ("pszExpandedControlText", c_wchar_p), ("pszCollapsedControlText", c_wchar_p),
        ("footerIcon", c_void_p), ("pszFooter", c_wchar_p), ("pfCallback", c_void_p),
        ("lpCallbackData", c_ssize_t), ("cxWidth", c_uint),
    ]


def _is_active_session(wtsapi32, session: int) -> bool:
    if session == 0:
        return False
    query = wtsapi32.WTSQuerySessionInformationW
    query.argtypes = [c_void_p, c_uint, c_int, POINTER(c_void_p), POINTER(c_uint)]
    query.restype = c_int
    free = wtsapi32.WTSFreeMemory
    free.argtypes, free.restype = [c_void_p], None
    data, size = c_void_p(), c_uint()
    try:
        # Current local server, WTSConnectState; WTSActive has value zero.
        return bool(query(None, session, 8, byref(data), byref(size))
                    and data.value and size.value == sizeof(c_int)
                    and cast(data, POINTER(c_int)).contents.value == 0)
    finally:
        if data.value:
            free(data)


def _is_owned_foreground_window(user32, kernel32, wtsapi32, window: int) -> bool:
    """Check local desktop context only, not operator identity or consent."""
    foreground = user32.GetForegroundWindow
    foreground.argtypes, foreground.restype = [], c_void_p
    if foreground() != window:
        return False
    owner = user32.GetWindowThreadProcessId
    owner.argtypes, owner.restype = [c_void_p, POINTER(c_uint)], c_uint
    pid = c_uint()
    thread = owner(window, byref(pid))
    current_thread = kernel32.GetCurrentThreadId
    current_thread.argtypes, current_thread.restype = [], c_uint
    if not thread or thread != current_thread() or pid.value != os.getpid():
        return False
    session_id = kernel32.ProcessIdToSessionId
    session_id.argtypes, session_id.restype = [c_uint, POINTER(c_uint)], c_int
    session = c_uint()
    if not session_id(pid.value, byref(session)) or not session.value:
        return False
    for query in (user32.IsWindowVisible, user32.IsWindowEnabled):
        query.argtypes, query.restype = [c_void_p], c_int
        if not query(window):
            return False
    return _is_active_session(wtsapi32, session.value) and foreground() == window


def _run_task_dialog(config: _Config) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        from ctypes import WinDLL

        user32 = WinDLL("user32", winmode=_SYSTEM32)
        kernel32 = WinDLL("kernel32", winmode=_SYSTEM32)
        wtsapi32 = WinDLL("wtsapi32", winmode=_SYSTEM32)
        if not _is_owned_foreground_window(user32, kernel32, wtsapi32, config.hwndParent):
            return None
        dialog = WinDLL("comctl32", winmode=_SYSTEM32).TaskDialogIndirect
        dialog.argtypes = [POINTER(_Config), POINTER(c_int), POINTER(c_int), POINTER(c_int)]
        dialog.restype = c_long  # HRESULT
        button = c_int()
        return button.value if dialog(byref(config), byref(button), None, None) == 0 else None
    except (OSError, ImportError, AttributeError):
        # The retained GUI must supply common-controls v6; do not emulate it
        # with a terminal prompt, a remote click, or a different dialog.
        return None


_TEXT = {
    "en": ("Orche: Copilot setup preview", "Finish preview", "Cancel", "Show plan", "Hide plan",
           "Requested SDK: Copilot.\nSDK availability: not checked.\nThis tests only the Copilot SDK preview dialog. It will not download or install anything."),
    "ru": ("Orche: предпросмотр установки Copilot", "Завершить просмотр", "Отмена",
           "Показать план", "Скрыть план", "Запрошенный SDK: Copilot.\nНаличие SDK: не проверялось.\nПроверяется только окно предпросмотра Copilot SDK; эта проверка ничего не скачает и не установит."),
}


def _show_proposed_plan(plan, expected_plan_sha256: str, parent_window: int, language: str) -> _Decision:
    """Use only in the retained installer entry. No outcome authorizes setup."""
    if (type(parent_window) is not int or not 0 < parent_window < 1 << (8 * sizeof(c_void_p))
            or type(language) is not str or language not in _TEXT
            or type(expected_plan_sha256) is not str):
        return _Decision.UNAVAILABLE
    try:
        digest = copilot_first_use_binding(plan)
    except ValueError:
        return _Decision.UNAVAILABLE
    if digest is None or digest != expected_plan_sha256:
        return _Decision.UNAVAILABLE
    preview = render_copilot_first_use_preview(plan, detail_language=language)
    if preview is None:
        return _Decision.UNAVAILABLE

    title, proceed, cancel, expand, collapse, summary = _TEXT[language]
    buttons = (_Button * 2)((_CONTINUE, proceed), (_CANCEL, cancel))
    config = _Config(cbSize=sizeof(_Config), hwndParent=parent_window,
                     dwFlags=0x0008 | 0x1000,  # Allow cancellation; position relative to owner.
                     pszWindowTitle=title, pszContent=summary,
                     cButtons=2, pButtons=buttons, nDefaultButton=_CANCEL,
                     pszExpandedInformation=preview.body,
                     pszExpandedControlText=collapse, pszCollapsedControlText=expand)
    result = _run_task_dialog(config)
    return {_CONTINUE: _Decision.REQUESTED, _CANCEL: _Decision.CANCELLED}.get(result, _Decision.UNAVAILABLE)
