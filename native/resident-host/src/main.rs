//! Ordinary, non-authorizing local resident lifetime entry.
//!
//! The existing parent owns the actual process and its lifetime pipe. An open
//! pipe, a diagnostic, or this executable's exit cannot establish any protected
//! admission. The parent observes process settlement through its own handle.
//! There is no request protocol or dispatch path. In the default run mode only EOF is normal shutdown.

#![deny(unsafe_op_in_unsafe_fn)]

#[cfg(all(windows, feature = "operator-observation"))]
mod operator_observation;

use std::io::{self, Write};
use std::process::ExitCode;

const PREFIX: &str = "resident-host-lifecycle-v1";
const INVALID_INVOCATION: u8 = 2;
const UNSUPPORTED_STATE: u8 = 3;
#[cfg(windows)]
const LIFETIME_FAILURE: u8 = 4;

fn diagnostic(message: &str) {
    // Diagnostics are observational, never an admission or settlement.
    let mut output = io::stdout().lock();
    if writeln!(output, "{PREFIX} {message}").is_ok() {
        let _ = output.flush();
    }
}

fn refusal(code: u8, cause: &str) -> ExitCode {
    diagnostic(cause);
    ExitCode::from(code)
}

#[cfg(windows)]
enum LifetimeEnd {
    Closed,
    Payload,
    ReadFailed,
}

#[cfg(windows)]
fn lifetime_pipe() -> bool {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Storage::FileSystem::{FILE_TYPE_PIPE, GetFileType};

    // The borrowed standard-input handle stays live; GetFileType observes its
    // kind only and does not change or close it.
    unsafe { GetFileType(io::stdin().as_raw_handle()) == FILE_TYPE_PIPE }
}

#[cfg(windows)]
fn read_lifetime() -> LifetimeEnd {
    use std::io::{ErrorKind, Read};
    let input = io::stdin();
    let mut lifetime = input.lock();
    let mut unsupported = [0_u8; 1];
    loop {
        match lifetime.read(&mut unsupported) {
            Ok(0) => return LifetimeEnd::Closed,
            Ok(_) => return LifetimeEnd::Payload,
            Err(error) if error.kind() == ErrorKind::Interrupted => continue,
            Err(_) => return LifetimeEnd::ReadFailed,
        }
    }
}

#[cfg(windows)]
fn settle_lifetime(end: LifetimeEnd) -> ExitCode {
    match end {
        LifetimeEnd::Closed => {
            diagnostic("stopped");
            ExitCode::SUCCESS
        }
        // No byte is accepted as a command or included in diagnostics.
        LifetimeEnd::Payload => refusal(LIFETIME_FAILURE, "unexpected-lifetime-payload"),
        LifetimeEnd::ReadFailed => refusal(LIFETIME_FAILURE, "lifetime-read-failed"),
    }
}

#[cfg(windows)]
fn run() -> ExitCode {
    if !lifetime_pipe() {
        return refusal(UNSUPPORTED_STATE, "unsupported-lifetime-channel");
    }
    diagnostic("waiting-for-owner-close protected-unavailable");
    settle_lifetime(read_lifetime())
}

#[cfg(not(windows))]
fn run() -> ExitCode {
    refusal(UNSUPPORTED_STATE, "unsupported-platform")
}

fn main() -> ExitCode {
    let mut arguments = std::env::args_os().skip(1);
    match (arguments.next(), arguments.next()) {
        (Some(first), None) if first == "run" => run(),
        #[cfg(all(windows, feature = "operator-observation"))]
        (Some(first), None) if first == "run-interactive" => operator_observation::run(),
        _ => refusal(INVALID_INVOCATION, "invalid-invocation"),
    }
}
