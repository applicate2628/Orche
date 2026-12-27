"""Fresh read-only input stamps for local maintenance checks."""

import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def snapshot():
    """Detect checkout drift, including dirty inputs and same-size rewrites."""
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, timeout=30,
    )
    stamp = {}
    for raw in files.split(b"\0"):
        if not raw:
            continue
        path = ROOT / os.fsdecode(raw)
        st = path.lstat()
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Use standalone validation for non-regular input {path}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        stamp[raw] = (st.st_dev, st.st_ino, st.st_mode, st.st_mtime_ns,
                      st.st_ctime_ns, digest.digest())
    return stamp, os.environ.copy(), sys.executable
