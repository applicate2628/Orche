//! Optional ordinary foreground host observation. No operation is authorized.
//! Only a matching button notification can begin the fixed request.
//! This route does not independently establish the notification's origin.
//! The observed result stays in this window, never in a command or receipt.
use std::cell::Cell;
use std::process::ExitCode;
use std::sync::mpsc::{TryRecvError, channel};
use std::thread;
use windows::Security::Credentials::UI::{UserConsentVerificationResult, UserConsentVerifier};
use windows::Win32::Foundation::{HINSTANCE, HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::Graphics::Gdi::{COLOR_WINDOW, GetSysColorBrush};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::RemoteDesktop::{
    NOTIFY_FOR_THIS_SESSION, ProcessIdToSessionId, WTSGetActiveConsoleSessionId,
    WTSRegisterSessionNotification, WTSUnRegisterSessionNotification,
};
use windows::Win32::System::Threading::{GetCurrentProcessId, GetCurrentThreadId};
use windows::Win32::System::WinRT::{
    IUserConsentVerifierInterop, RO_INIT_SINGLETHREADED, RoInitialize, RoUninitialize,
};
use windows::Win32::UI::Input::KeyboardAndMouse::EnableWindow;
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::core::{HSTRING, PCWSTR, factory, w};
use windows_future::{AsyncStatus, IAsyncOperation};

use super::{LifetimeEnd, UNSUPPORTED_STATE, lifetime_pipe, read_lifetime, settle_lifetime};

const BUTTON: i32 = 1;
const TIMER: usize = 1;
const CLASS: PCWSTR = w!("OrcheResidentObservation");
const MESSAGE: &str =
    "Orche: observe verification of the current Windows user. No operation will be authorized.";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Outcome {
    Verified,
    Cancelled,
    Unavailable,
    Failed,
}
impl Outcome {
    fn observed(result: UserConsentVerificationResult) -> Self {
        match result {
            UserConsentVerificationResult::Verified => Self::Verified,
            UserConsentVerificationResult::Canceled => Self::Cancelled,
            UserConsentVerificationResult::DeviceNotPresent
            | UserConsentVerificationResult::NotConfiguredForUser
            | UserConsentVerificationResult::DisabledByPolicy
            | UserConsentVerificationResult::DeviceBusy => Self::Unavailable,
            _ => Self::Failed,
        }
    }
    fn label(self) -> PCWSTR {
        match self {
            Self::Verified => w!("Windows verification observed. Nothing was authorized."),
            Self::Cancelled => w!("Verification canceled. Nothing was authorized."),
            Self::Unavailable => w!("Verification unavailable. Nothing was authorized."),
            Self::Failed => w!("Verification unsuccessful. Nothing was authorized."),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Phase {
    Ready,
    Waiting,
    Terminal(Outcome),
}
impl Phase {
    fn begin(&mut self, current: bool) -> bool {
        if *self != Self::Ready {
            return false;
        }
        *self = if current {
            Self::Waiting
        } else {
            Self::Terminal(Outcome::Unavailable)
        };
        current
    }
    fn complete(&mut self, current: bool, result: Outcome) {
        if *self == Self::Waiting {
            *self = Self::Terminal(if current {
                result
            } else {
                Outcome::Unavailable
            });
        }
    }
}

thread_local! {
    static CLICKED: Cell<bool> = const { Cell::new(false) };
    static CLOSED: Cell<bool> = const { Cell::new(false) };
    static SESSION_CHANGED: Cell<bool> = const { Cell::new(false) };
}

unsafe extern "system" fn window_proc(
    hwnd: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match message {
        WM_COMMAND
            if (wparam.0 & 0xffff) == BUTTON as usize
                && ((wparam.0 >> 16) & 0xffff) == BN_CLICKED as usize =>
        {
            // Match the reported child control, not menu/accelerator ids.
            // This does not authenticate the notification sender or input.
            let child = unsafe { GetDlgItem(Some(hwnd), BUTTON) };
            if child.is_ok_and(|button| button.0 as isize == lparam.0) {
                CLICKED.set(true);
            }
            LRESULT(0)
        }
        WM_CLOSE | WM_DESTROY => {
            CLOSED.set(true);
            LRESULT(0)
        }
        WM_WTSSESSION_CHANGE => {
            // Registration is for this session. An observed session change
            // invalidates the local observation; it is not continuity proof.
            SESSION_CHANGED.set(true);
            LRESULT(0)
        }
        _ => unsafe { DefWindowProcW(hwnd, message, wparam, lparam) },
    }
}

fn local_session() -> Option<u32> {
    let mut session = 0;
    // Session zero, no attached physical console and remote sessions refuse.
    unsafe {
        ProcessIdToSessionId(GetCurrentProcessId(), &mut session).ok()?;
        (session != 0 && session != u32::MAX && WTSGetActiveConsoleSessionId() == session)
            .then_some(session)
    }
}

struct OwnedWindow {
    hwnd: HWND,
    registered: bool,
    timer: usize,
}
impl Drop for OwnedWindow {
    fn drop(&mut self) {
        unsafe {
            if self.timer != 0 {
                let _ = KillTimer(Some(self.hwnd), self.timer);
            }
            if self.registered {
                let _ = WTSUnRegisterSessionNotification(self.hwnd);
            }
            let _ = DestroyWindow(self.hwnd);
        }
    }
}
impl OwnedWindow {
    // Point-in-time window/session checks, not continuous attestation.
    fn current(&self, session: u32, foreground: bool) -> bool {
        if CLOSED.get() || SESSION_CHANGED.get() || local_session() != Some(session) {
            return false;
        }
        let mut process = 0;
        unsafe {
            IsWindow(Some(self.hwnd)).as_bool()
                && IsWindowVisible(self.hwnd).as_bool()
                && !IsIconic(self.hwnd).as_bool()
                && GetWindowThreadProcessId(self.hwnd, Some(&mut process)) == GetCurrentThreadId()
                && process == GetCurrentProcessId()
                && (!foreground || GetForegroundWindow() == self.hwnd)
        }
    }

    fn create() -> windows::core::Result<(Self, HWND, HWND)> {
        unsafe {
            let instance = HINSTANCE(GetModuleHandleW(None)?.0);
            let class = WNDCLASSW {
                lpfnWndProc: Some(window_proc),
                hInstance: instance,
                hCursor: LoadCursorW(None, IDC_ARROW)?,
                hbrBackground: GetSysColorBrush(COLOR_WINDOW),
                lpszClassName: CLASS,
                ..Default::default()
            };
            if RegisterClassW(&class) == 0 {
                return Err(windows::core::Error::from_thread());
            }
            let hwnd = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                CLASS,
                w!("Orche - Local Windows verification observation"),
                WS_CAPTION | WS_SYSMENU,
                CW_USEDEFAULT,
                CW_USEDEFAULT,
                570,
                155,
                None,
                None,
                Some(instance),
                None,
            )?;
            let mut window = Self {
                hwnd,
                registered: false,
                timer: 0,
            };
            let status = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("STATIC"),
                w!("Optional device verification only. Nothing will be authorized or launched."),
                WS_CHILD | WS_VISIBLE,
                14,
                14,
                535,
                40,
                Some(hwnd),
                None,
                Some(instance),
                None,
            )?;
            let button = CreateWindowExW(
                WINDOW_EX_STYLE(0),
                w!("BUTTON"),
                w!("Observe Windows verification"),
                WS_CHILD | WS_VISIBLE | WS_TABSTOP,
                14,
                58,
                230,
                36,
                Some(hwnd),
                Some(HMENU(BUTTON as usize as *mut _)),
                Some(instance),
                None,
            )?;
            WTSRegisterSessionNotification(hwnd, NOTIFY_FOR_THIS_SESSION)?;
            window.registered = true;
            window.timer = SetTimer(Some(hwnd), TIMER, 100, None);
            if window.timer == 0 {
                return Err(windows::core::Error::from_thread());
            }
            let _ = ShowWindow(hwnd, SW_SHOWNORMAL);
            Ok((window, status, button))
        }
    }
}

struct Apartment;
impl Apartment {
    fn initialize() -> Option<Self> {
        unsafe {
            RoInitialize(RO_INIT_SINGLETHREADED).ok()?;
        }
        Some(Self)
    }
}
impl Drop for Apartment {
    fn drop(&mut self) {
        unsafe {
            RoUninitialize();
        }
    }
}
type Operation = IAsyncOperation<UserConsentVerificationResult>;
struct Pending(Option<Operation>);
impl Drop for Pending {
    fn drop(&mut self) {
        if let Some(op) = self.0.take() {
            // The local window/lifetime no longer owns an observation. No
            // result can be published from this discarded operation.
            // Cancellation is requested, not proof of Windows settlement.
            let _ = op.Cancel();
        }
    }
}

fn request(window: &OwnedWindow, session: u32) -> Result<Operation, Outcome> {
    let interop = factory::<UserConsentVerifier, IUserConsentVerifierInterop>()
        .map_err(|_| Outcome::Unavailable)?;
    if !window.current(session, true) {
        return Err(Outcome::Unavailable);
    }
    // Windows owns its verification UI. This fixed text contains no user
    // input, project data, permission request, token, or credential.
    unsafe { interop.RequestVerificationForWindowAsync(window.hwnd, &HSTRING::from(MESSAGE)) }
        .map_err(|_| Outcome::Failed)
}

fn poll(op: &Operation) -> Option<Outcome> {
    match op.Status() {
        Ok(AsyncStatus::Started) => None,
        Ok(AsyncStatus::Completed) => Some(
            op.GetResults()
                .map(Outcome::observed)
                .unwrap_or(Outcome::Failed),
        ),
        Ok(AsyncStatus::Canceled) => Some(Outcome::Cancelled),
        _ => Some(Outcome::Failed),
    }
}

fn show_status(status: HWND, label: PCWSTR) -> bool {
    unsafe { SetWindowTextW(status, label).is_ok() }
}

/// This is the same parent's ordinary lifetime channel, not a new protocol.
/// Neither the diagnostic nor exit code describes consent.
pub(super) fn run() -> ExitCode {
    if !lifetime_pipe() {
        return super::refusal(UNSUPPORTED_STATE, "unsupported-lifetime-channel");
    }
    let Some(session) = local_session() else {
        return ExitCode::from(UNSUPPORTED_STATE);
    };
    let (send, receive) = channel();
    // No message is accepted from the parent. EOF or one unsupported byte
    // alone settles the process lifetime, including a pending UI operation.
    if thread::Builder::new()
        .spawn(move || {
            let _ = send.send(read_lifetime());
        })
        .is_err()
    {
        return super::refusal(super::LIFETIME_FAILURE, "lifetime-read-failed");
    }
    let apartment = Apartment::initialize();
    let Ok((window, status, button)) = OwnedWindow::create() else {
        return ExitCode::from(UNSUPPORTED_STATE);
    };
    let mut pending = Pending(None);
    let mut state = Phase::Ready;
    // On all returns, pending is dropped before the parent window/apartment.
    loop {
        match receive.try_recv() {
            Ok(end) => return settle_lifetime(end),
            Err(TryRecvError::Disconnected) => return settle_lifetime(LifetimeEnd::ReadFailed),
            Err(TryRecvError::Empty) => {}
        }
        if CLOSED.get() {
            return ExitCode::SUCCESS;
        }
        if !window.current(session, false) {
            return ExitCode::from(UNSUPPORTED_STATE);
        }
        if CLICKED.replace(false) && state == Phase::Ready {
            // Disable even on failure: one matching UI notification can
            // begin an observation, never an internal retry or second prompt.
            let enabled = apartment.is_some() && window.current(session, true);
            let requested = state.begin(enabled);
            unsafe {
                let _ = EnableWindow(button, false);
            }
            if requested {
                match request(&window, session) {
                    Ok(op) => {
                        pending.0 = Some(op);
                        if !show_status(status, w!("Waiting for Windows verification...")) {
                            return ExitCode::from(UNSUPPORTED_STATE);
                        }
                    }
                    Err(outcome) => state.complete(window.current(session, true), outcome),
                }
            }
            if let Phase::Terminal(outcome) = state {
                if !show_status(status, outcome.label()) {
                    return ExitCode::from(UNSUPPORTED_STATE);
                }
            }
        }
        if let Some(outcome) = pending.0.as_ref().and_then(poll) {
            state.complete(window.current(session, true), outcome);
            if let Some(op) = pending.0.take() {
                let _ = op.Close();
            }
            if let Phase::Terminal(outcome) = state {
                if !show_status(status, outcome.label()) {
                    return ExitCode::from(UNSUPPORTED_STATE);
                }
            }
        }
        let mut event = MSG::default();
        let ret = unsafe { GetMessageW(&mut event, None, 0, 0) }.0;
        if ret <= 0 {
            return ExitCode::from(UNSUPPORTED_STATE);
        }
        unsafe {
            let _ = TranslateMessage(&event);
            DispatchMessageW(&event);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_begun_current_observation_cannot_be_reused() {
        let mut state = Phase::Ready;
        assert!(state.begin(true));
        assert!(!state.begin(true));
        state.complete(true, Outcome::Verified);
        assert_eq!(state, Phase::Terminal(Outcome::Verified));
        assert!(!state.begin(true));
    }

    #[test]
    fn a_late_result_cannot_survive_context_loss() {
        let mut state = Phase::Ready;
        assert!(state.begin(true));
        state.complete(false, Outcome::Verified);
        assert_eq!(state, Phase::Terminal(Outcome::Unavailable));
        state.complete(true, Outcome::Verified);
        assert_eq!(state, Phase::Terminal(Outcome::Unavailable));
    }

    #[test]
    fn no_eligible_context_no_request() {
        let mut state = Phase::Ready;
        assert!(!state.begin(false));
        assert_eq!(state, Phase::Terminal(Outcome::Unavailable));
        assert!(!state.begin(true));
    }

    #[test]
    fn only_official_verified_outcome_is_positive() {
        use UserConsentVerificationResult as R;
        assert_eq!(Outcome::observed(R::Verified), Outcome::Verified);
        assert_eq!(Outcome::observed(R::Canceled), Outcome::Cancelled);
        for refusal in [
            R::DeviceNotPresent,
            R::NotConfiguredForUser,
            R::DisabledByPolicy,
            R::DeviceBusy,
        ] {
            assert_eq!(Outcome::observed(refusal), Outcome::Unavailable);
        }
        assert_eq!(Outcome::observed(R::RetriesExhausted), Outcome::Failed);
        assert_eq!(Outcome::observed(R(99)), Outcome::Failed);
    }
}
