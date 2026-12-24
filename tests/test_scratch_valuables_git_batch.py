"""Regression for complete, correctly bound advisory Git batch results."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "scripts/universal-hooks/scripts/check-scratch-valuables.py"
SPEC = importlib.util.spec_from_file_location("scratch_advisory_git_batch", HOOK)
assert SPEC and SPEC.loader
hook = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = hook
SPEC.loader.exec_module(hook)


class ScratchAdvisoryGitBatchTests(unittest.TestCase):
    def test_incomplete_or_unbound_git_batch_discloses_age_fallback(self):
        # The normal Git command knows one retained blob and one unique file.
        # Alter only the returned batch evidence at the carrier boundary:
        # success with a missing, duplicate, mismatched, or non-blob row must
        # not make the whole advisory silently claim Git verification.
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            retained = b"retained content\n"
            subprocess.run(
                ["git", "-C", str(repo), "hash-object", "-w", "--stdin"],
                input=retained, check=True, capture_output=True,
            )
            scratch = repo / ".scratch"
            scratch.mkdir()
            (scratch / "retained.md").write_bytes(retained)
            old = scratch / "unique.md"
            old.write_bytes(b"unique evidence\n")
            timestamp = time.time() - 30 * hook.SECONDS_PER_DAY
            os.utime(old, (timestamp, timestamp))

            report = hook.ScanReport()
            normal = hook._scan_valuables(scratch, time_budget_seconds=10, report=report)
            self.assertEqual([item["path"] for item in normal], ["unique.md"])
            self.assertEqual(report.candidates_git_verified, 2)
            self.assertEqual(report.candidates_budget_age_gated, 0)

            real_run = hook._run_git_stdin_batch
            for fault in ("omitted", "duplicate", "foreign", "wrong-type", "bad-hash"):
                with self.subTest(fault=fault):
                    def altered_result(root, args, lines, timeout_seconds):
                        result = real_run(root, args, lines, timeout_seconds)
                        if result is None or result.returncode:
                            return result
                        rows = result.stdout.splitlines()
                        if fault == "bad-hash":
                            if "hash-object" in args:
                                rows[0] = "oops"
                            else:
                                return result
                        elif "cat-file" in args:
                            present = next(row for row in rows if " blob " in row)
                            absent = next(row for row in rows if row.endswith(" missing"))
                            if fault == "omitted":
                                rows = [present]
                            elif fault == "duplicate":
                                rows = [present, present]
                            elif fault == "foreign":
                                oid = absent.split()[0]
                                other = ("0" if oid[0] != "0" else "1") + oid[1:]
                                rows = [present, other + " missing"]
                            elif fault == "wrong-type":
                                rows = [present.replace(" blob ", " tree "), absent]
                        return subprocess.CompletedProcess(
                            result.args, result.returncode, "\n".join(rows) + "\n", result.stderr,
                        )

                    report = hook.ScanReport()
                    with patch.object(hook, "_run_git_stdin_batch", altered_result):
                        degraded = hook._scan_valuables(
                            scratch, time_budget_seconds=10, report=report,
                        )
                    self.assertEqual([item["path"] for item in degraded], ["unique.md"])
                    self.assertEqual(report.candidates_git_verified, 0)
                    self.assertEqual(report.candidates_budget_age_gated, 2)
                    self.assertIn("complete", hook._build_message(degraded, report))
                    self.assertIn("file age", hook._build_message(degraded, report))


if __name__ == "__main__":
    unittest.main()
