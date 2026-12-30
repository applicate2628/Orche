# Orche desktop preview

Inspect [version 1 project overviews](../../docs/work-item-execution-tracking.md#scoped-read-overview-version-1).
Select a project, then a task to see the observation time, source, event
counts and evidence paths. Paths are plain text. Counts describe journal
events and give no indication of active workers. The viewer cannot start
a job, open an artifact or modify a project.

## Build and inspect

Run these commands at the Orche source root. The Windows reference
toolchain is Rust 1.100.0 (2024 edition) for x86-64 MSVC. Use the committed
lockfile. The first command checks state against the shared ledger fixture.
The other two need the GPUI window dependencies. The shortcut test does
not open a window.

```sh
cargo test --locked --manifest-path native/desktop/Cargo.toml --target-dir .scratch/desktop
cargo test --locked --manifest-path native/desktop/Cargo.toml --target-dir .scratch/desktop --features window --bin orche-desktop
cargo build --locked --manifest-path native/desktop/Cargo.toml --target-dir .scratch/desktop --features window
```

### Switch local projects and refresh

Run this Python example in an isolated graphical session at the trusted
Orche source root. Set `projects` to the directories you want to inspect.
Only select a trusted Python interpreter and Orche checkout. The viewer
runs their fixed `scripts/agent-run-ledger.py overview --root` command with
the selected root as one argument. Selecting another project cannot
change the interpreter or command.

```python
from pathlib import Path
import os, socket, subprocess, sys

source = Path.cwd().resolve(strict=True)
viewer = source / ".scratch/desktop/debug" / ("orche-desktop.exe" if os.name == "nt" else "orche-desktop")
projects = [source, source / "native" / "desktop"]
roots = [str(p.resolve(strict=True)) for p in projects]
host = socket.gethostname()
subprocess.run([viewer, "--live", sys.executable, source, host, *roots], check=True)
```

The first project loads at startup. Selecting another project reads its
journal. **Обновить** reads the selected project again and keeps the
selected task if it still exists. Refreshing during a read schedules one
follow-up. Switching projects asks the viewer to cancel the previous read.
Once that read finishes, only the last project selected is read. A reply
from a previous visit cannot populate the new view, even after switching back.

Press **Esc** to stop a live read and clear its queued follow-up. The viewer
keeps the selected task, the last displayed observation and any failure
notice. It discards even a reply already waiting for display. The header
shows when cancellation finishes. Press **F5** to retry. If the worker is
still stopping, the header shows the queued retry. Press **Esc** again to
drop it before it starts. If you switch projects and then press Esc, the
new project stays selected without loading its data. Esc never stops a job.

If the read fails or is incomplete, the last complete observation for
that visit is labeled separately with its timestamp and event count.
Missing counts stay unknown. A partial result can still show valid rows.
Switch projects or retry after correcting the source. Closing the window
cancels and reaps the viewer's outstanding read. It leaves jobs alone.

To test the actual local read without opening a window, use this optional
check with the same interpreter and host. It switches between two source
directories without active journals and verifies that missing data stays
unknown.

```python
env = dict(os.environ, ORCHE_TEST_PYTHON=sys.executable, ORCHE_TEST_HOST=host)
subprocess.run(["cargo", "test", "--locked", "--manifest-path", "native/desktop/Cargo.toml",
                "--target-dir", ".scratch/desktop", "--", "--include-ignored"], env=env, check=True)
```

### Inspect one piped snapshot

To view an existing observation without launching any command from the
viewer, use the same setup above and replace the final call with these
lines. Supply the successful command's UTF-8 output directly as bytes.

```python
command = [sys.executable, "-I", "-B", "-X", "utf8", source / "scripts/agent-run-ledger.py",
           "overview", "--root", roots[0]]
snapshot = subprocess.run(command, stdout=subprocess.PIPE, check=True).stdout
subprocess.run([viewer, host, roots[0]], input=snapshot, check=True)
```

This mode accepts a single document on redirected standard input and
has no refresh or project controls. Both modes validate the local host,
canonical root, source and schema. The viewer rejects incomplete transfers
and limits input to 8 MiB per read. The 30 s timeout covers the live
overview command or the one-shot pipe read. It does not apply to the
upstream command in the one-shot example.

### Keyboard navigation

| Keys | Effect |
| --- | --- |
| Tab / Shift+Tab | Move focus between controls without changing the selected task. |
| ↑ / ↓ | Select the previous or next visible task from the focused row or the current selection. With neither, ↑ starts at the end and ↓ at the beginning. |
| Home / End | Select the first or last task. |
| PageUp / PageDown | Scroll the displayed task details in either mode. Keep a tenth of the previous page visible without changing focus or selection. |
| Ctrl+PageUp / Ctrl+PageDown | In live mode, switch to the previous or next project in launch order. Stop at the ends. |
| F5 | In live mode, refresh the current project. |
| Esc | In live mode, cancel the outstanding read and any queued refresh. Does nothing when idle. |

Holding a key can repeat task navigation. Only a fresh key press can
switch projects, refresh or cancel a read. If the active button has focus
and is already at the requested end, the shortcut reveals it after manual
scrolling without refreshing. It leaves the viewport alone when focus
is elsewhere.
A refresh keeps the focus handle for
each surviving task by name. When the list is reordered, the viewer
asks to reveal the moved focused task, or the moved selection if focus
is outside the list. Unchanged rows leave manual scrolling alone.
The details pane keeps its scroll position on ordinary refreshes of the same
task. When a task loses or regains verified data, the pane returns to the
top to reveal the warning or the new observation. This includes tasks first
seen in a partial read, with no previous full snapshot. A new failure
explanation appears at the top even when the older evidence is unchanged.
A refresh that only changes the timestamp preserves the scroll position.
Changing tasks or projects starts at the top, including when the new project
has a task with the same name. Clearing the selection resets the pane.
When the focused task disappears, the overview receives focus.
A failed read leaves no selectable stale rows.

If a refresh fails or cannot confirm the selected journal, the details
show the failure and a separate, explicitly outdated record for that task
from the last complete project snapshot, when available. Its timestamp,
counts and evidence paths belong to that earlier read. The task name remains
visible even when there is no earlier complete record. Project and task
diagnostics pair a Russian explanation with the recognized ledger code.
Unknown causes get a generic message. A confirmed current row takes
precedence even if a different journal failed. A complete refresh that
drops the task clears the selection. Switching projects discards both the
selection and the previous snapshot.

The headless tests cover navigation and read state. In an isolated graphical
session, also verify focus and scrolling on a long list, a refresh with
reordered and removed rows, an unavailable project and a rapid A → B → A
switch. Visual acceptance remains in the
[desktop plan](../../docs/orchestrarium-2.0-plan.md#desktop-implementation-and-verification).

## Terms and Abbreviations

- GPUI is the native user interface framework supplied through GPUI Kit.
- UTF-8 is the Unicode encoding used for this input.
- MiB means mebibyte (1,048,576 bytes).
