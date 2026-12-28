#[cfg(windows)]
mod reminder;

use orche_native_operations::{preview_read_only, publication_match};
use std::io::{self, Write};
use std::process::ExitCode;

fn main() -> Result<ExitCode, Box<dyn std::error::Error + Send + Sync>> {
    let mut args = std::env::args_os().skip(1);
    match (args.next(), args.next(), args.next()) {
        (Some(name), None, None) if name == "mcp-usage-reminder" => {
            #[cfg(windows)]
            reminder::emit()?;
            #[cfg(not(windows))]
            {
                let _ = writeln!(io::stderr().lock(), "mcp-usage-reminder requires Windows");
                return Ok(ExitCode::from(2));
            }
        }
        (Some(name), flag, None)
            if name == "publication-match" && flag.as_ref().is_none_or(|arg| arg == "--serial") =>
        {
            publication_match::run(|| flag.is_some())?;
        }
        (Some(name), Some(output), Some(mutation))
            if name == "preview-read-only" && args.next().is_none() =>
        {
            match preview_read_only(
                output.to_str().unwrap_or_default(),
                mutation.to_str().unwrap_or_default(),
            ) {
                Ok(req) => writeln!(io::stdout().lock(), "{} {}", req.effect, req.evidence)?,
                Err(reason) => {
                    writeln!(io::stderr().lock(), "{reason}")?;
                    return Ok(ExitCode::from(2));
                }
            }
        }
        _ => {
            let _ = writeln!(
                io::stderr().lock(),
                "usage: orche-native publication-match [--serial] | mcp-usage-reminder | preview-read-only OUTPUT MUTATION"
            );
            return Ok(ExitCode::from(2));
        }
    }
    Ok(ExitCode::SUCCESS)
}
