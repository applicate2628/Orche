# Publication Safety Check

Inspect staged blobs before commit, or diagnose the selected unpublished history before a push.

## Steps

1. Before commit, run: `bash .claude/agents/scripts/check-publication-safety.sh`.
2. After the final commit, optionally run the diagnostic range check: `bash .claude/agents/scripts/check-publication-safety.sh --range <remote> <dst>`. At push evaluation the gate runs its own fresh canonical range scan; this manual result cannot mint authorization.
3. Report the observed scan outcome: complete with no findings, findings with their reported review status, or incomplete/unconfirmed. Never describe a reviewed finding as an ordinary clean result. Label counts and distinguish displayed findings from the full population; a truncated list is not the total.
4. For findings, report only the stable failure identifier, subject kind, sanitized locator or commit object identifier, line, detector class, observed disposition, responsible owner and next safe action. Never request or echo the matched value, raw message, full machine path, command, or subprocess output.
   - **Unresolved:** evidence is missing or inconclusive. Keep the finding unresolved and refer it for confidential review.
   - **Remediation required:** an exposure is established. Correct the exposure and address affected credentials where applicable; a label or a tip-only edit does not settle historical findings.
   - **Review pending:** evidence indicates potentially nonsecret or intentionally controlled content, but the independent `security-reviewer` disposition has not been received. Consult the existing confidential review owner; do not infer clearance from a public origin or user assurance.
   - **Review received:** report only the actual independent review disposition and its applicable scope. A finding established as nonsecret still follows Lead's [Reviewed publication exceptions](../skills/lead/operating-model.md#reviewed-publication-exceptions) in the installed pack. Do not treat its receipt as a clean scan or permission to publish.
   These labels describe observed evidence; this command does not change finding or policy state.
5. Treat all command output as diagnostic. The existing human publication review, receiver protections and the gate's own fresh native checks remain required. A manual result or review label cannot authorize a push.

## Arguments

If `$ARGUMENTS` is provided, pass it through:
- `--path <path>` — scan a specific path instead of staged files
- `--range <remote> <dst>` — after the final commit, diagnose the selected outgoing commit and content history according to the scanner's repository and receiver observation

## Rules

- This is a read-only check — do not modify any files.
- Run from the repository root.
- A manual range checks selected historical commit messages and content, not only current-tip blobs. Its scope is the observed selection, not a statement about later receiver state or the actual callback's complete coverage.
- Do not infer a missing commit/path binding, the total population, review credit or publication authorization from a diagnostic report. Refer to the canonical publication policy through the Lead section above.
- On Windows PowerShell, run the shipped Python entrypoint: `python .claude/agents/scripts/check-publication-safety.py`
