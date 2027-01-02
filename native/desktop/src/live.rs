//! Optional local adapter for the ledger's sole read-only overview command.
//! The launcher is trusted input. Project names and snapshot data never select code.

use super::{Failure, Read, Reply};
use std::io::Read as Stream;
use std::path::PathBuf;
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender, TryRecvError};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const MAX_BYTES: u64 = 8 * 1024 * 1024;
pub const DEADLINE: Duration = Duration::from_secs(30);

pub fn read_snapshot(input: impl Stream) -> Result<Vec<u8>, Failure> {
    let mut bytes = Vec::new();
    input
        .take(MAX_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| Failure::Unavailable)?;
    if bytes.is_empty() || bytes.len() as u64 > MAX_BYTES {
        return Err(Failure::InvalidResponse);
    }
    Ok(bytes)
}

pub struct Ledger {
    python: PathBuf,
    source: PathBuf,
}

impl Ledger {
    pub fn new(python: PathBuf, source: PathBuf) -> Result<Self, &'static str> {
        if !python.is_absolute()
            || !source.is_absolute()
            || !python.is_file()
            || !source.join("scripts/agent-run-ledger.py").is_file()
        {
            return Err(
                "Supply absolute paths to a trusted Python interpreter and Orche checkout.",
            );
        }
        #[cfg(windows)]
        if !python
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("exe"))
        {
            return Err("A Python executable is required.");
        }
        Ok(Self { python, source })
    }

    fn command(&self, root: &str) -> Command {
        let mut command = Command::new(&self.python);
        command
            .current_dir(&self.source)
            .args(["-I", "-B", "-X", "utf8"])
            .arg(self.source.join("scripts/agent-run-ledger.py"))
            .args(["overview", "--root", root])
            .stdin(Stdio::null())
            .stdout(Stdio::piped());
        command
    }

    pub fn start(&self, request: Read) -> Pending {
        let command = self.command(&request.project().root);
        Pending::start(command, request)
    }
}

/// Drop on window close signals cancellation and joins the worker that owns the child.
pub struct Pending {
    cancel: Sender<()>,
    worker: Option<JoinHandle<Reply>>,
    failed: Option<Reply>,
}

impl Pending {
    fn start(command: Command, request: Read) -> Self {
        let (cancel, cancelled) = mpsc::channel();
        let failed = Reply(request.0.clone(), Err(Failure::Unavailable));
        let worker = thread::Builder::new().spawn(move || {
            let bytes = run(command, cancelled, DEADLINE);
            request.finish(bytes.as_deref().map_err(|e| *e))
        });
        Self {
            cancel,
            worker: worker.ok(),
            failed: Some(failed),
        }
    }

    /// Ask the worker to stop this overview read without waiting on the UI thread.
    /// A reply may already be in flight. Keep polling until the worker has exited.
    pub fn request_cancel(&self) {
        let _ = self.cancel.send(());
    }

    pub fn poll(&mut self) -> Option<Reply> {
        if self.worker.as_ref().is_some_and(|task| !task.is_finished()) {
            return None;
        }
        let failed = self.failed.take();
        self.worker
            .take()
            .and_then(|task| task.join().ok())
            .or(failed)
    }
}

impl Drop for Pending {
    fn drop(&mut self) {
        if let Some(worker) = self.worker.take() {
            self.request_cancel();
            let _ = worker.join();
        }
    }
}

fn run(mut command: Command, cancel: Receiver<()>, deadline: Duration) -> Result<Vec<u8>, Failure> {
    if !matches!(cancel.try_recv(), Err(TryRecvError::Empty)) {
        return Err(Failure::Unavailable);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    let start = Instant::now();
    let mut child = command.spawn().map_err(|_| Failure::Unavailable)?;
    // Drain concurrently so a full pipe cannot block process settlement.
    let output = child.stdout.take().expect("piped output");
    let reader = thread::Builder::new().spawn(move || read_snapshot(output));
    let outcome = loop {
        if reader.is_err() {
            break Err(Failure::Unavailable);
        }
        let left = deadline.saturating_sub(start.elapsed());
        if left.is_zero() {
            break Err(Failure::Timeout);
        }
        match child.try_wait() {
            Ok(Some(status)) if status.success() => break Ok(()),
            Ok(Some(_)) | Err(_) => break Err(Failure::Unavailable),
            Ok(None) => {}
        }
        if !matches!(
            cancel.recv_timeout(left.min(Duration::from_millis(20))),
            Err(RecvTimeoutError::Timeout)
        ) {
            break Err(Failure::Unavailable);
        }
    };
    if outcome.is_err() {
        let _ = child.kill();
        let _ = child.wait();
    }
    let bytes = reader
        .map_err(|_| Failure::Unavailable)?
        .join()
        .map_err(|_| Failure::Unavailable)?;
    outcome?;
    bytes
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cancel_running_read_and_retry_last_visit() {
        use crate::{Overview, Project};

        // Wait for a real child to report readiness before requesting cancellation.
        const CHILD: &str = "ORCHE_TEST_BLOCKED_OVERVIEW";
        if std::env::var_os(CHILD).is_some() {
            eprintln!("ready");
            thread::sleep(DEADLINE);
            return;
        }
        let (mut ready, signal) = std::io::pipe().unwrap();
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args(["--nocapture", "cancel_running_read_and_retry_last_visit"])
            .env(CHILD, "1")
            .stderr(signal)
            .stdout(Stdio::piped());
        let project = |root: &str| Project {
            host: "fixture-host".into(),
            root: root.into(),
        };
        let mut view = Overview::new(project("/fixture/project"));
        let mut first = Pending::start(command, view.refresh().unwrap());
        let mut marker = [0; 5];
        ready.read_exact(&mut marker).unwrap();
        assert_eq!(&marker, b"ready");
        assert!(first.poll().is_none());
        let start = Instant::now();
        first.request_cancel();
        assert!(view.switch(project("/second")).is_none());
        assert!(view.switch(project("/fixture/project")).is_none());
        assert!(view.refresh().is_none());
        let reply = loop {
            if let Some(reply) = first.poll() {
                break reply;
            }
            assert!(start.elapsed() < DEADLINE);
            thread::sleep(Duration::from_millis(10));
        };
        assert!(matches!(&reply.1, Err(Failure::Unavailable)));
        assert!(first.poll().is_none());
        let retry = view.receive(reply).unwrap();
        assert!(view.latest().is_none());
        let sample = include_bytes!("../../../tests/fixtures/agent-run-ledger/overview-v1.json");
        assert!(view.receive(retry.finish(Ok(sample))).is_none());
        assert_eq!(view.latest().unwrap().unwrap().total_runs, Some(1));
        assert!(!view.loading());
    }

    #[test]
    fn never_treats_an_overflow_or_failed_command_as_a_snapshot() {
        assert_eq!(
            read_snapshot(std::io::repeat(0)),
            Err(Failure::InvalidResponse)
        );
        // Use this test executable as a short-lived child. A zero deadline
        // makes timeout deterministic, regardless of process startup speed.
        let invoke = |arg: &str, deadline| {
            let mut cmd = Command::new(std::env::current_exe().unwrap());
            cmd.arg(arg).stdout(Stdio::piped()).stderr(Stdio::null());
            let (_cancel, rx) = mpsc::channel();
            run(cmd, rx, deadline)
        };
        assert_eq!(invoke("--list", Duration::ZERO), Err(Failure::Timeout));
        assert_eq!(
            invoke("--invalid-test-option", DEADLINE),
            Err(Failure::Unavailable)
        );
    }
}
