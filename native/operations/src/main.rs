#[cfg(windows)]
mod reminder;

use orche_native_operations::publication_match;
use std::io::{self, Read, Write};
use std::process::ExitCode;

fn main() -> Result<ExitCode, Box<dyn std::error::Error + Send + Sync>> {
    let mut args = std::env::args_os().skip(1);
    match (args.next(), args.next(), args.next()) {
        (Some(name), None, None) if name == "assemble-review" => {
            use orche_native_operations::{ReviewProgress, assemble_review};
            let mut input = Vec::new();
            const LIMIT: usize = 1024 * 1024;
            io::stdin()
                .lock()
                .take(LIMIT as u64 + 1)
                .read_to_end(&mut input)?;
            if input.len() > LIMIT {
                writeln!(io::stderr().lock(), "review-too-large")?;
                return Ok(ExitCode::from(2));
            }
            match assemble_review(&input) {
                Ok(ReviewProgress::Complete(bytes)) => io::stdout().lock().write_all(&bytes)?,
                Ok(ReviewProgress::Incomplete { verified }) => {
                    writeln!(io::stderr().lock(), "incomplete-review verified={verified}")?;
                    return Ok(ExitCode::from(3));
                }
                Err(reason) => {
                    writeln!(io::stderr().lock(), "{reason}")?;
                    return Ok(ExitCode::from(2));
                }
            }
        }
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
        _ => {
            let _ = writeln!(
                io::stderr().lock(),
                "usage: orche-native publication-match [--serial] | mcp-usage-reminder | assemble-review"
            );
            return Ok(ExitCode::from(2));
        }
    }
    Ok(ExitCode::SUCCESS)
}
