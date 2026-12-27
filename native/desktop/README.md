# Orche desktop preview

Inspect one [version 1 project overview](../../docs/work-item-execution-tracking.md#scoped-read-overview-version-1)
from the ledger command. Select a task to see its event counts, observation
time, source and evidence paths. Paths are plain text. The window cannot
launch jobs, open artifacts or change a project. Counts describe journal
events and give no indication of active workers.

## Build and inspect

Run these commands at the Orche source root. The Windows reference
toolchain is Rust 1.100.0 (2024 edition) for x86-64 MSVC. Use the committed
lockfile. The first command checks state against the shared ledger fixture.
Only the second command needs the GPUI window dependencies.

```sh
cargo test --locked --manifest-path native/desktop/Cargo.toml --target-dir .scratch/desktop
cargo build --locked --manifest-path native/desktop/Cargo.toml --target-dir .scratch/desktop --features window
```

In an isolated graphical session, run the following Python example from
the same root. Set `project` to the project you want to inspect. The two
arguments are the expected host and canonical project root. Pass the
successful command's UTF-8 output directly as bytes so the shell cannot
transcode paths or task names.

```python
from pathlib import Path
import os, socket, subprocess, sys

project = Path(".").resolve(strict=True)
host = socket.gethostname()
command = [sys.executable, "-X", "utf8", "-B", "scripts/agent-run-ledger.py",
           "overview", "--root", str(project)]
snapshot = subprocess.run(command, stdout=subprocess.PIPE, check=True).stdout
viewer = Path(".scratch/desktop/debug") / ("orche-desktop.exe" if os.name == "nt" else "orche-desktop")
subprocess.run([viewer, host, str(project)], input=snapshot, check=True)
```

The viewer accepts one complete input document. It rejects an interactive
terminal, empty input, unsupported version or mismatched project. Its
8 MiB input budget bounds the bytes buffered before parsing. Its 30 s
read deadline avoids waiting indefinitely for a pipe to close. Neither
limit applies to the ledger or the upstream command. An oversized or
interrupted transfer yields no preview, never a truncated list.

A missing source and an incomplete read keep unknown totals distinct
from zero. A partially available project can still show valid rows.
Re-run the example to obtain another observation. Live refresh,
multi-project navigation and graphical acceptance remain in the
[desktop plan](../../docs/orchestrarium-2.0-plan.md#desktop-implementation-and-verification).

## Terms and Abbreviations

- GPUI is the native user interface framework supplied through GPUI Kit.
- UTF-8 is the Unicode encoding used for this input.
- MiB means mebibyte (1,048,576 bytes).
