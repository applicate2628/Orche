mod instructions;
#[cfg(windows)]
mod reminder;

use orche_native_operations::{preview_read_only, preview_route_with_skill, publication_match};
use std::io::{self, Read, Write};
use std::process::ExitCode;

fn main() -> Result<ExitCode, Box<dyn std::error::Error + Send + Sync>> {
    let mut args = std::env::args_os().skip(1);
    match (args.next(), args.next(), args.next()) {
        (Some(name), None, None) if name == "check-codex-chain" => {
            return Ok(instructions::check_chain()?);
        }
        (Some(name), None, None) if name == "project-instructions" => {
            return Ok(instructions::run(None)?);
        }
        (Some(name), Some(client), Some(action))
            if name == "project-instructions" && args.next().is_none() =>
        {
            return Ok(instructions::run(Some((
                client.to_str().unwrap_or_default(),
                action.to_str().unwrap_or_default(),
            )))?);
        }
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
        (Some(name), Some(output), Some(task)) if name == "preview-route" => {
            let Some(role) = args.next() else {
                writeln!(io::stderr().lock(), "expected OUTPUT TASK ROLE")?;
                return Ok(ExitCode::from(2));
            };
            let selector = match (args.next(), args.next(), args.next()) {
                (None, None, None) => None,
                (Some(flag), Some(value), None) if flag == "--worker-skill-selection-json" => {
                    Some(value)
                }
                _ => {
                    writeln!(io::stderr().lock(), "invalid-skill-selection")?;
                    return Ok(ExitCode::from(2));
                }
            };
            let mut input = Vec::new();
            io::stdin().lock().take(65537).read_to_end(&mut input)?;
            match preview_route_with_skill(
                &input,
                output.to_str().unwrap_or_default(),
                task.to_str().unwrap_or_default(),
                role.to_str().unwrap_or_default(),
                selector.as_ref().map(|s| s.to_str().unwrap_or_default()),
            ) {
                Ok(report) => writeln!(io::stdout().lock(), "{report}")?,
                Err(reason) => {
                    writeln!(io::stderr().lock(), "{reason}")?;
                    return Ok(ExitCode::from(2));
                }
            }
        }
        _ => {
            let _ = writeln!(
                io::stderr().lock(),
                "usage: orche-native check-codex-chain | project-instructions [CLIENT ACTION] | assemble-review | publication-match [--serial] | mcp-usage-reminder | preview-read-only OUTPUT MUTATION | preview-route OUTPUT TASK ROLE [--worker-skill-selection-json JSON]"
            );
            return Ok(ExitCode::from(2));
        }
    }
    Ok(ExitCode::SUCCESS)
}
