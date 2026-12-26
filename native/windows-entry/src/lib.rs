//! Development-only value contract for the future authenticated Windows entry.
//!
//! This library has no executable, process dispatch, filesystem lookup or release
//! admission. The existing distribution and installer owners remain responsible
//! for authenticated bundle-root resolution, runtime execution and pack effects.

#![forbid(unsafe_code)]

use std::ffi::OsString;
use std::path::Path;

/// The fixed bundle-relative members, fixed Python flags and opaque caller values.
/// A receiving owner must resolve both member paths against its qualified bundle
/// root, never a caller-supplied interpreter or entry path.
pub struct EntryPlan {
    installer_arguments: Vec<OsString>,
}

impl EntryPlan {
    pub fn new(arguments: impl IntoIterator<Item = OsString>) -> Self {
        Self {
            installer_arguments: arguments.into_iter().collect(),
        }
    }

    pub fn interpreter_relative(&self) -> &'static Path {
        Path::new("python/python.exe")
    }

    pub fn python_flags(&self) -> [&'static str; 2] {
        ["-I", "-B"]
    }

    pub fn launcher_relative(&self) -> &'static Path {
        Path::new("launch.py")
    }

    pub fn installer_arguments(&self) -> &[OsString] {
        &self.installer_arguments
    }
}

/// Preserve all 32 bits of a reported Windows child exit code, including high
/// bits represented as a negative signed value. No process-exit action occurs.
pub const fn child_exit_bits(reported: i32) -> u32 {
    reported as u32
}
