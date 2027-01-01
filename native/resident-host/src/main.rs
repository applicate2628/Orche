//! Ordinary, non-authorizing local resident lifetime entry.
//!
//! The existing parent owns the actual process and its lifetime pipe. An open
//! pipe, a diagnostic, or this executable's exit cannot establish any protected
//! admission. The parent observes process settlement through its own handle.
//! There is no request protocol or dispatch path: only EOF is normal shutdown.

#![deny(unsafe_op_in_unsafe_fn)]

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
fn run() -> ExitCode {
    use std::io::{ErrorKind, Read};
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Storage::FileSystem::{FILE_TYPE_PIPE, GetFileType};

    let input = io::stdin();
    // The borrowed standard-input handle stays live throughout the read.
    // GetFileType observes its kind only; it does not change or close it.
    let is_pipe = unsafe { GetFileType(input.as_raw_handle()) == FILE_TYPE_PIPE };
    if !is_pipe {
        return refusal(UNSUPPORTED_STATE, "unsupported-lifetime-channel");
    }

    let mut lifetime = input.lock();
    diagnostic("waiting-for-owner-close protected-unavailable");
    let mut unsupported = [0_u8; 1];
    loop {
        match lifetime.read(&mut unsupported) {
            Ok(0) => {
                diagnostic("stopped");
                return ExitCode::SUCCESS;
            }
            Ok(_) => {
                // No byte is accepted as a command or included in diagnostics.
                return refusal(LIFETIME_FAILURE, "unexpected-lifetime-payload");
            }
            Err(error) if error.kind() == ErrorKind::Interrupted => continue,
            Err(_) => return refusal(LIFETIME_FAILURE, "lifetime-read-failed"),
        }
    }
}

#[cfg(not(windows))]
fn run() -> ExitCode {
    refusal(UNSUPPORTED_STATE, "unsupported-platform")
}

fn main() -> ExitCode {
    let mut arguments = std::env::args_os().skip(1);
    match (arguments.next(), arguments.next()) {
        (Some(first), None) if first == "run" => run(),
        _ => refusal(INVALID_INVOCATION, "invalid-invocation"),
    }
}
