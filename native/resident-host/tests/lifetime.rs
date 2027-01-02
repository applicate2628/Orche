#![cfg(windows)]

use std::io::{BufRead, BufReader, Write};
use std::os::windows::process::CommandExt;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};
use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;

const WAIT: Duration = Duration::from_secs(10);
const WAITING: &str = "resident-host-lifecycle-v1 waiting-for-owner-close protected-unavailable";
const STOPPED: &str = "resident-host-lifecycle-v1 stopped";
const INVALID: &str = "resident-host-lifecycle-v1 invalid-invocation";
const CHANNEL: &str = "resident-host-lifecycle-v1 unsupported-lifetime-channel";
const PAYLOAD: &str = "resident-host-lifecycle-v1 unexpected-lifetime-payload";

struct OwnedChild(Child);

impl OwnedChild {
    fn wait_bounded(&mut self) -> ExitStatus {
        let deadline = Instant::now() + WAIT;
        loop {
            if let Some(status) = self.0.try_wait().expect("observe owned terminal") {
                return status;
            }
            assert!(Instant::now() < deadline, "owned child failed to settle");
            thread::sleep(Duration::from_millis(10));
        }
    }

    fn assert_running(&mut self) {
        assert!(self.0.try_wait().expect("inspect owned child").is_none());
    }
}

impl Drop for OwnedChild {
    fn drop(&mut self) {
        if self.0.try_wait().ok().flatten().is_none() {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
}

fn command() -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_orche-resident-host"));
    command.creation_flags(CREATE_NO_WINDOW);
    command
}

fn start_owned() -> (OwnedChild, Receiver<String>, JoinHandle<()>) {
    let mut child = OwnedChild(
        command()
            .arg("run")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .expect("start fixed local benign resident child"),
    );
    let stdout = child.0.stdout.take().expect("child diagnostics");
    let (send, receive) = mpsc::channel();
    let reader = thread::spawn(move || {
        for item in BufReader::new(stdout).lines() {
            let line = item.expect("read fixed diagnostics");
            if send.send(line).is_err() {
                break;
            }
        }
    });
    (child, receive, reader)
}

fn observe_waiting(child: &mut OwnedChild, lines: &Receiver<String>) {
    // The diagnostic alone is not process readiness or admission evidence.
    assert_eq!(
        lines.recv_timeout(WAIT).expect("contact diagnostic"),
        WAITING
    );
    child.assert_running();
}

#[test]
fn owner_close_settles_normal_shutdown() {
    let (mut child, lines, reader) = start_owned();
    observe_waiting(&mut child, &lines);
    drop(child.0.stdin.take().expect("owned lifetime pipe"));
    assert!(child.wait_bounded().success());
    reader
        .join()
        .expect("join diagnostic reader after process terminal");
    assert_eq!(
        lines.recv_timeout(WAIT).expect("normal diagnostic"),
        STOPPED
    );
    assert!(lines.try_recv().is_err());
}

#[test]
fn owner_cancellation_observes_actual_child_terminal() {
    let (mut child, lines, reader) = start_owned();
    observe_waiting(&mut child, &lines);
    // Keep the lifetime pipe open: normal close must not race cancellation.
    child
        .0
        .kill()
        .expect("cancel only this test's own benign child");
    assert!(!child.wait_bounded().success());
    drop(child.0.stdin.take());
    reader
        .join()
        .expect("join diagnostic reader after process terminal");
    assert!(!lines.try_iter().any(|line| line == STOPPED));
}

#[test]
fn lifetime_channel_never_accepts_payload() {
    let (mut child, lines, reader) = start_owned();
    observe_waiting(&mut child, &lines);
    child
        .0
        .stdin
        .as_mut()
        .expect("owned lifetime pipe")
        .write_all(b"x")
        .expect("benign unsupported byte");
    assert_eq!(child.wait_bounded().code(), Some(4));
    drop(child.0.stdin.take());
    reader
        .join()
        .expect("join diagnostic reader after process terminal");
    assert_eq!(
        lines.recv_timeout(WAIT).expect("refusal diagnostic"),
        PAYLOAD
    );
    assert!(lines.try_recv().is_err());
}

#[test]
fn invocation_is_fixed_and_refuses_extra_or_unknown_arguments() {
    for arguments in [&[][..], &["status"][..], &["run", "extra"][..]] {
        let result = command()
            .args(arguments)
            .output()
            .expect("fixed benign refusal");
        assert_eq!(result.status.code(), Some(2));
        assert_eq!(
            String::from_utf8(result.stdout)
                .expect("fixed diagnostic")
                .trim(),
            INVALID
        );
    }
}

#[test]
fn absent_pipe_is_not_ordinary_shutdown() {
    let result = command()
        .arg("run")
        .stdin(Stdio::null())
        .output()
        .expect("fixed benign refusal");
    assert_eq!(result.status.code(), Some(3));
    assert_eq!(
        String::from_utf8(result.stdout)
            .expect("fixed diagnostic")
            .trim(),
        CHANNEL
    );
}

#[test]
fn interactive_entry_never_accepts_arguments_or_an_absent_pipe() {
    // Neither call can display a window: the extra argument or absent pipe
    // refuses before entering the foreground component.
    let extra = command()
        .args(["run-interactive", "extra"])
        .output()
        .expect("fixed invocation refusal");
    assert_eq!(extra.status.code(), Some(2));
    let missing = command()
        .arg("run-interactive")
        .stdin(Stdio::null())
        .output()
        .expect("fixed channel refusal");
    #[cfg(feature = "operator-observation")]
    {
        assert_eq!(missing.status.code(), Some(3));
        assert_eq!(
            String::from_utf8(missing.stdout)
                .expect("fixed diagnostic")
                .trim(),
            CHANNEL
        );
    }
    #[cfg(not(feature = "operator-observation"))]
    {
        assert_eq!(missing.status.code(), Some(2));
        assert_eq!(
            String::from_utf8(missing.stdout)
                .expect("fixed diagnostic")
                .trim(),
            INVALID
        );
    }
}
