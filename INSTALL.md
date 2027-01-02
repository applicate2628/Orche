# Install Orche


Scoped child Lead coordination is an explicit Python Host integration over existing admitted requests and lifecycle owners, not an automatically enabled CLI mode. Root can select separate fresh-handoff decisions through Codex, official Claude API or Copilot, or supported persistent Codex/Claude/Copilot native decision sessions with received-evidence recovery; no mode enables launches by itself. Claude persistent decisions reuse canonical native transcript custody and exact-path resume; received intent recovery does not require a new inference. A child may start from an explicit goal/context with no executable tasks yet. New child task proposals use durable handoff to existing Root admission; only Root-published admitted requests extend the executable catalog. Explicit Root task/route decisions can be registered and restored from existing admission evidence without reconstructing model defaults. See [child Lead integration and remaining boundaries](docs/sdk-execution.md#scoped-child-lead-host-integration). Offline coverage does not imply installed/native acceptance.

## Update only an existing Codex Lead

Use the trusted source checkout for the installer. The command updates the canonical
Lead tree, its runtime helpers and its existing ownership records. The version 2
Lead receipt must match the complete managed tree. Select one scope per run.

- **Project.** From the root of the installed Git worktree, run
  `python /absolute/path/to/Orche/install.py --clients codex --update-owned-lead --dry-run`.
  The project Codex receipt must also claim that tree and the Lead receipt.
  Missing or global claims, a nested working directory and custom targets are refused.
  This works with an existing staged project without replacing its short instruction file.
- **Global.** From the source checkout run
  `python install.py --global --clients codex --update-owned-lead --dry-run`.
  An existing global Codex receipt must agree. If only that receipt is absent,
  global repair leaves it absent and requires the stock role policy and manifest.

After checking the preview, repeat the same command without `--dry-run` to apply.
Repeat the preview to verify that the tree is current. A malformed, unreadable,
linked or conflicting receipt blocks the update.
An alternate Codex skill path must identify the same canonical tree; the installer preserves that link.
The update does not install missing skills, rewrite instructions, roles or hooks, or grant client trust.
Checks for other clients sharing storage still apply.
A POSIX apply requires descriptor-bound mode and xattr verification for surviving ordinary entries; without that backend
it refuses with E_CANONICAL_LEAD_POSIX_METADATA_UNSUPPORTED. A read-only preview does not certify that capability.
The ordinary selected non-Lead update remains `--update-owned-skill NAME`. Do not run concurrent writers on different replicas of a synchronized profile.

## Official agent SDK setup

Orche supplies its integration code, not repackaged vendor SDKs or coding CLI
binaries. Agent SDKs are installed separately using each vendor's ordinary
supported package installation, including its normal dependencies. Such a package
may itself install or download a CLI/runtime; the setup proposal discloses that
before presenting a command. No dependency metadata is rewritten and no
`--no-deps` workaround is used in the current setup workflow.

The following `python install.py` examples are generic source-development setup,
not proof that an existing environment derives from the retained runtime.
To print a proposal without installing anything:

```sh
python install.py --sdk-setup codex --sdk-python .venv-codex/bin/python
```

To see exactly which SDK wheel and native runtime an Orche-managed first use would
need on Windows x64, run the read-only proposal **on that target**. Set
`$INSTALLER_PYTHON` to a verified Python 3.11 or newer executable on that
computer; `-B` prevents Python from writing bytecode during the preview.

```powershell
& $INSTALLER_PYTHON -I -B install.py --sdk-setup copilot --sdk-venv $SDK_VENV --first-use-plan
```

The JSON reports the host name, proposed interpreter and cache, and the published
artifact hashes. A drive-letter path in the preview is only a proposed address;
it does not prove the drive or directory is local or free of reparse points. A
future installer must verify the same host and an ordinary path on fixed local
storage before making changes. This preview neither inspects the venv nor
downloads or installs packages, and it authorizes nothing. A separately selected
`COPILOT_CLI_PATH` is never replaced. The proposal does not accept `--apply`;
authenticated host confirmation is not yet connected. Generic SDK setup below
is a different operator action.

To use or create a selected provider environment through the installer:

```sh
python install.py --sdk-setup codex --sdk-venv .venv-codex
python install.py --sdk-setup codex --sdk-venv .venv-codex --apply
```

The first command prints a plan without invoking the selected interpreter.
Explicit apply checks only the selected venv's local package metadata, without
starting site hooks or importing the SDK. If the package is present, its bytes
are left alone and adapter compatibility remains unverified. If metadata or
environment ownership is ambiguous, setup stops without installing or upgrading
a package. If the package is missing, apply installs the official package from
PyPI with normal dependencies, runs `pip check` and verifies that the package is
now present. A new venv uses the current supported installer Python. Codex's
normal installation includes its declared CLI package; other vendor runtimes are
disclosed by the selected proposal. Nothing logs in or calls a model.

The probe binds the selected interpreter to the selected venv before pip runs.
Run setup serially for a given venv, with no other writers to that environment.
Child processes do not inherit pip/Python install-redirection settings; pip uses
its isolated mode and the official index, not ambient target/prefix configuration.
Temporary installation data stays beside the selected environment. A failed
complete environment can be retried with the same command. An interrupted venv
creation is retained, never cleared automatically: repair it explicitly or choose
a new directory. An unrelated non-venv directory is not overwritten. Cleanup
warnings do not erase the successful installation result.

On Windows select `.venv-codex/Scripts/python.exe` instead. Create/select an
appropriate separate environment first; the argument identifies its interpreter,
not the immutable installer-bundle interpreter. The `--sdk-python` proposal prints the official
package command and `pip check` without executing them. Neither mode registers a
host, changes routing or launches a model. A successful package installation alone does
not qualify Orche's adapter or authorize provider quota use. Package resolution
selects available dependency-compatible releases; adapter/protocol compatibility
still needs the existing checks, not an assumption that every latest release works.

For the audited Windows delivery path, choose a **fresh** SDK venv created by
retained Python, not an arbitrary existing venv. The setup helper can reuse a
venv and resolve compatible releases; it does not itself establish retained-base
provenance or reproduce the exact observed SDK/CLI version. For example, set
`RETAINED_ROOT` to the verified retained bundle and `SDK_VENV` to the new SDK
environment path, then preview through its public launcher:

```powershell
& "$RETAINED_ROOT/orche.ps1" --permanent-runtime --sdk-setup codex --sdk-venv $SDK_VENV
```

The example uses `--permanent-runtime` because the bundle is already retained.
Omit `--apply` to preview SDK setup; `--dry-run` is not accepted here. The
preview creates no copy even with a valid `--retain-to` destination.

Only the separately authorized `--apply` installs the SDK. Before using
the resulting `SDK_PYTHON` (the venv's `Scripts/python.exe`), verify that
`sys.base_prefix` identifies `RETAINED_ROOT/python`. The observed Codex handoff
used `openai-codex` and `openai-codex-cli-bin` **0.170.0**, including the selected
CLI's `--version` result. A different version or base is not covered by that
checkpoint; package setup success alone is not equivalent evidence. Do not fall
back to a host interpreter if the selected retained-derived environment is absent.

Run the existing SDK-enabled entrypoint with that same selected Python. The
current worker profile uses its caller's `sys.executable`, fixed worker source
and isolated `-I -u` arguments; no `PYTHONPATH` injection or alternate executable
substitution is required. For example, use the selected environment's Python to
invoke `scripts/provider_prompt.py` with the existing admitted review arguments.
The distribution launcher remains the base installer, not a provider worker.
Never pip-install into the qualified immutable bundle runtime: use the separate
provider environment so existing runtime evidence and retention remain valid.

Antigravity (AGY) is a native Lead direction, not Gemini CLI. The bounded
[startup projection](#antigravity-native-startup) is separate from a live SDK
execution route. A native Lead's own session/subagents, an installed agent SDK,
and a programmatically invoked worker are distinct. Existing worker admission
and account boundaries remain unchanged. In particular,
Claude workers retain the official API/cloud credential boundary, not a wrapper
around a native Lead's subscription session.

The setup catalog describes official agent SDK installations and information-only
integration entries. Kimi's current Python agent SDK depends on legacy
`kimi-cli`; it is not asserted compatible with the separate newer Kimi Code CLI.
Grok's ACP (Agent Client Protocol) integration with Grok Build is not relabelled
as a standalone Grok-branded agent SDK. `python install.py --sdk-setup minimax`
and `python install.py --sdk-setup mimo` print the respective official ACP
entry points and existing source-only qualification boundaries for
[MiniMax](docs/sdk-execution.md#minimax-code-acp-addition) and
[MiMoCode](docs/sdk-execution.md#mimocode-acp-addition).
They require no worker interpreter, propose no package command, and refuse SDK
environment apply. Neither enables a native host, worker route or provider
spending. The separately published MiniMax Python SDK is not qualified by the
ACP fixtures. Ordinary LLM API clients are not substitutes for agent SDKs in
this workflow.

## Antigravity native startup

This source integration uses the existing installer transaction and ownership
receipt. It projects shared governance, an AGY-specific addendum, the distinct
`orchestrarium-lead` skill, an always-on rule and a `SessionStart` context hook.
It does not install or start Antigravity, log in, call a model, enforce native
tool permissions, or receive native subagent execution results.

```sh
python scripts/install-client.py --client antigravity --target /path/to/project --allow-unsafe-target --dry-run
python scripts/install-client.py --client antigravity --target /path/to/project --allow-unsafe-target
python scripts/install-client.py --client antigravity --global --dry-run
```

Omitting `--dry-run` applies the selected installation. Repeating the same
command updates owned content; changed or unknown payloads are preserved rather
than overwritten. Removal uses the same entry point with `--uninstall` for a
preview and `--uninstall --apply` to remove verified owned content.

Project payloads live under `.agents/orchestrarium-antigravity/`; global payloads
live under `~/.gemini/config/orchestrarium-antigravity/`. Additive `skills.json`
and `rules.json` entries discover only that projection. A named
`orchestrarium-session-start` entry in the neighboring `hooks.json` registers
its Python hook. Codex `.agents/skills/lead`, other discovery entries, unrelated
hooks and user-modified content remain outside this ownership.

To install only the files and discovery entries, pass `--no-hypothesis-hook` or set
`ORCHESTRARIUM_NO_HYPOTHESIS_HOOK=1`. This skips both SessionStart and PreToolUse
registration; it neither modifies nor verifies existing hook entries.
An existing ownership record is preserved for later maintenance. Registration
alone does not prove that a native session received the instructions.

The hook reads instructions from its installed directory, not paths supplied
in the incoming event. Its documented native output supplies context, not
permission or task-completion evidence. A named PreToolUse registration also applies the existing machine-local-path
AUDIT rule to `write_to_file.CodeContent` and
`replace_file_content.ReplacementContent`. Findings return native `allow` with
an advisory reason, never `auto_approve`, permission overrides or a task gate.
Scratch targets and placeholder paths retain the shared policy. Unknown or
malformed input and internal diagnostic failures leave native execution unchanged.
The separate `run_command` advisory reuses the shared stray-artifact AUDIT
classifier with the documented Bash `CommandLine` and actual tool `Cwd`. It
warns about unrequested worktrees, mangled redirects and undirected build/log
artifacts at a confirmed repository root; it never executes the inspected
command. Existing directory-change, directed-output and requested-isolation
exceptions are unchanged. Missing/relative cwd cannot be replaced by the hook
process cwd or a workspace guess to claim a repository-root finding.
Multi-edit chunk decoding, other event hooks, native subagent handoff and
installed/live behavior remain separate qualification work.
Official contracts: [discovery](https://antigravity.google/docs/customization-discovery/)
and [hooks](https://antigravity.google/docs/hooks/). The vendor discovery paths
are distinct from Orche's chosen managed subtree and ownership identifiers.

### Orche Roles plugin (bounded design preview)

When you select Antigravity, the normal Orche installer adds the
`orchestrarium-roles` plugin alongside the existing Lead in that scope:

| Selected scope | Plugin directory |
| --- | --- |
| Project | `.agents/plugins/orchestrarium-roles/` |
| Global | `~/.gemini/config/plugins/orchestrarium-roles/` |

These are Google's [manual plugin discovery locations](https://antigravity.google/docs/plugins/#manual-plugin-installation).
The installer writes the versioned plugin manifest and its bundled roles, not
the application's settings or a separate direct agent registration. Preview
does not write anything. An unowned, modified, or unexpected same-name bundle
is preserved and reported separately; Lead setup continues. Uninstall checks
bundle ownership before taking a rollback snapshot. If it finds an unowned,
modified, or unreadable member, it keeps the whole plugin, including its
discovery manifest, and reports a partial uninstall. The independent Lead
components can still be removed. An unchanged owned bundle is removed normally.

Version `0.2.0` adds six design advisory roles to the existing Planner.
It upgrades an unchanged installer-owned `0.1.0` bundle without changing
Planner's bytes. The compatibility map below lists each canonical Orche role
(the unprefixed name in the unmanaged legacy catalog) and its owned native
identifier. The prefixes avoid claiming generic user agent names. Other
legacy roles and external worker or reviewer routes are not included.

| Canonical role | Owned native ID | Assignment mode |
| --- | --- | --- |
| `planner` | `orche-planner` | Plan from the supplied design and constraints |
| `algorithm-scientist` | `orche-algorithm-scientist` | Algorithm design |
| `computational-scientist` | `orche-computational-scientist` | Modeling design, not conformance review |
| `product-analyst` | `orche-product-analyst` | Product brief |
| `ux-designer` | `orche-ux-designer` | Static design, not live behavior review |
| `security-engineer` | `orche-security-engineer` | Defensive design from redacted evidence |
| `reliability-engineer` | `orche-reliability-engineer` | Reliability design, not a recovery exercise |

Each role works from the assigning Lead's supplied packet. The package declares
only `send_message`, disables shell execution and inheritance of external tools
or additional customizations, and does not expose any primary agent. Returning
only to the assigning Lead is an instruction, not an enforced restriction on
which known conversation can receive messages. Orche setup does not call a
model. Antigravity may select enabled subagents for background delegation;
model use and spending still follow the host and the user's authorization.

To confirm availability without starting a model, reopen Antigravity App's
`Customizations → Installed`, open Orche Roles, and compare its Agents tab
with the exact identifiers above. Confirm the selected project's customizations still
include the separate `orchestrarium-lead` skill. Do not enable a disabled
plugin or change workspace trust to make the check pass. The installer tests
validate file placement and ownership, not application discovery, the VS Code
extension, native dispatch, or the Copilot software development kit (SDK).

## Explicit AGY native-child association

The managed package includes `scripts/sdk_execution/native_binding.py`. Root can
use this local helper before and after an authorized native `invoke_subagent`.
It does not launch AGY, consume quota, grant access, enforce workspace scope or
verify native execution. Use the absolute helper path in the selected managed
package and the existing absolute work-item directory; no development checkout
or another provider's installed tree is a fallback.

Prepare an assignment JSON file with `schema_version: 1`,
`kind: "native-child-assignment"`, an enduring `assignment_id`,
`provider: "antigravity"`, `parent_conversation_id`, `role`, a nonempty `scope`
array of Root-selected scope descriptions, `task`, `expected_artifact` (within the
existing work-item artifact policy), and `acceptance`. These are Root's recorded
instructions, not a new permission grant or a native sandbox description.

```text
python <managed-package>/scripts/sdk_execution/native_binding.py --work-item <absolute-work-item> prepare --assignment-file <assignment.json> --started-at <UTC-timestamp>
python <managed-package>/scripts/sdk_execution/native_binding.py --work-item <absolute-work-item> bind --assignment-id <id> --assignment-sha256 <prepared-digest> --child-conversation-id <observed-child-id> --evidence-reference <Root-observation-reference> --started-at <UTC-timestamp>
python <managed-package>/scripts/sdk_execution/native_binding.py --work-item <absolute-work-item> readback --assignment-id <id>
```

Keep the prepared assignment ID and digest together in the native task prompt. After the native spawn,
Root explicitly records the observed child ID and its evidence reference. Do not
infer that ID from successful hook completion or automatically relaunch an
uncertain spawn. This correlation pair does not authenticate the child. Native `PostToolUse` does not document a child-result/ID field, and
`SessionStart` does not guarantee that the original task prompt appears in
`lastUserInput`. No hook payload alone creates or authorizes this association.

The same association can be read after restart without running a provider. A
conflicting child or changed assignment is not silently overwritten. Completed
ledger rows here describe Root's registration operations, not the child's task
completion. Verify the child's actual work and close it through the existing
project owners; the helper does not create a review verdict, native terminal
receipt or automatic closure.

## AGY Lead to external Codex SDK review

The AGY managed package includes the existing Orche Codex review entrypoint at
`<managed-root>/scripts/invoke-codex-prompt.py`, with its shared lifecycle,
schemas and receiving dependencies. Project and global managed roots are listed
above. It neither copies Codex skills nor falls back to another client's runtime.
The selected wrapper, its own ordinary root and the current helper cohort are
bound by the existing ledger owner; missing or changed owned components fail
that operation rather than selecting a sibling Codex package.

Use the same [explicit Codex review contract](docs/sdk-execution.md#explicit-codex-review-opt-in-repository-local-contract)
and arguments from the native Lead's explicitly admitted task. Select the official
SDK environment created from the [retained Python runtime](#bundled-python-entry-and-local-assembly)
through [official SDK setup](#official-agent-sdk-setup); do not resolve a host
`python` from PATH. In the example, `SDK_PYTHON` is the exact selected SDK
environment interpreter, and `MANAGED_ROOT` is the installed AGY package:

```powershell
& $SDK_PYTHON -I -B "$MANAGED_ROOT/scripts/invoke-codex-prompt.py" TOPIC --sdk-review-binding BINDING.json --prompt-file PROMPT --terminal-receipt ABSOLUTE_TERMINAL.json --ledger WORK_ITEM --ledger-role qa-engineer --ledger-artifact sdk-review.json --ledger-max-events TASK_EVENT_BOUND --ledger-max-bytes TASK_BYTE_BOUND --timeout-secs TASK_DEADLINE -- --model SELECTED_MODEL -c model_reasoning_effort=SELECTED_EFFORT
```

Upper-case values are caller-selected placeholders, not a ready-to-run grant or
arbitrary default limits. Use the actual Host permissions, account/native trust,
work-item and task limits. The binding is not authorization. The Python environment
must already contain the officially installed compatible SDK; installing this
Orche integration neither provisions it nor calls a model. Existing Windows
containment and current receiving checks still apply. This source slice qualifies
an isolated installed Reviewer path with a synthetic native peer, not a live AGY
session, all Codex roles, or native acceptance. See the
[provider access matrix](docs/provider-access-policy.md) for account boundaries.

### Read-only external Codex Consultant

For advisory tasks, the native Lead uses the same installed entrypoint with
`--sdk-task-binding` version 3, `contextMode: "fresh"`, and
`--ledger-role consultant` instead of the review selector. Retain the existing
prompt, model/effort, work-item and terminal-receipt arguments; select read-only
sandboxing and the actual authorized account. See the
[SDK execution contract](docs/sdk-execution.md) for the complete binding schema.

To continue after a completed canonical result, use binding version 5 with
`contextMode: "continuation"` and `predecessorEvidenceRunId` from that result's
canonical evidence run. The shared owner restores and checks the received native
session context; do not copy a thread identifier into an invented receipt, replay
a completed turn or silently substitute a fresh session after an uncertain result.
The returned evidence remains nonauthorizing and must be read by the originating Lead.

Installed-path streaming tests exercise the actual installed entrypoint, Codex
adapter, scanner and canonical receiving with a synthetic SDK peer and process
boundary. They do not prove that a real AGY/Gemini Lead has invoked the route.
A separate user-operated originating-session checkpoint passed on 2026-11-19:
one fresh read-only Consultant handoff through installed `c835cc37`, with
GPT-6.2-Sol/medium/default and SDK/CLI 0.170.0. Its received result was verified
without another inference. This does not qualify the whole current source,
AGY-to-Codex continuation, Worker writes or global rollout. See the
[exact checkpoint and source-delta review](docs/sdk-execution.md#user-operated-originating-lead-checkpoint-2026-11-19);
historical direct Codex fresh/continuation evidence remains separate.

### Scoped external Codex Worker

The same managed entrypoint supports the existing `--sdk-task-binding` version 4
contract and a canonical Worker profession, such as `backend-engineer`.
Set `writeWorkspace` to the exact absolute working directory. Use a task worktree
or source subtree separate from the installed AGY control plane; do not make the
entire project writable when it contains the managed package. Keep the binding,
prompt, terminal receipt, ledger, credentials and `CODEX_PROMPTS_DIR` capture
directory outside that write workspace. These are existing custody checks, not
new AGY permissions. The Host must already authorize the actual write task.

A received task result is nonauthorizing evidence, not proof that file changes
were accepted. Inspect and review actual changes before completion. If execution
or receiving is interrupted, preserve evidence and use existing recovery rather
than automatically repeating a possibly completed write. Installed-path offline
checks use a synthetic native result and do not establish OS sandbox enforcement
or real model file writes. Native qualification remains separate.

## Selected-client copies and uninstall

Codex is the primary host. The common installer lifecycle serves the qualified
client catalog; other integrations do not own separate install/update/remove logic.
Each client gets ordinary independent skill files from the same repository source:
Codex under `.agents/skills`, the existing Claude adapter under `.claude/skills`.
The installer no longer creates shared installed skill links or updates an
unselected client's transport.

Preview selected removal, then apply it explicitly:

```sh
python install.py --clients codex --global --uninstall
python install.py --clients codex --global --uninstall --apply
```

The versioned installation record owns exact payload files and structural
configuration entries, not whole user directories. Modified files, user additions
and unrelated settings are preserved. A partially preserved payload returns status
2 with its residual record; conflicting owned configuration fails before removal.
No record means no inferred deletion authority. The bundled interpreter is retained;
automatic last-consumer runtime reclamation is not implemented.

### Machine-local hook registration

A pre-SDK Git tag is a source checkpoint, not a backup or rollback of machine
hooks, settings, inventories or trust. Preserve the selected installation's
recovery objects; ordinary transaction failure rollback below does not provide
a public post-success undo or authorize overwriting later user edits.

For a Codex installation whose hook configuration is a leaf symlink into shared
storage, the optional `--localize-hook-file` flag composes localization with the
normal installer transaction. Preview that same installation with `--dry-run`
first. Use the retained bundle entrypoint so subsequent owned registrations use
its Python, not an interpreter found on the host PATH.

The phase requires an existing installation record matching the selected owned
handlers and script digests. It preserves the entire configuration byte-for-byte,
including foreign entries, replaces only the local link with an ordinary file,
and retains the original link object. The shared referent is never rewritten.
Any previous local inventory is retained separately rather than reused as trust;
normal installation owns the resulting local registration and inventory update.
Linked parent directories and unresolved ownership need a separately reviewed
migration, not inferred adoption by hook name.

An ordinary failed transaction restores the original local link and inventory.
Observed later edits are preserved for recovery, not overwritten by rollback.
Retained recovery objects are not permission to overwrite a subsequently changed
configuration. Localization alone neither repairs a stale interpreter command
nor grants native hook trust, and it does not qualify a live provider call.
Shared skill/agent trees and other clients are outside this flag's scope.

### Explicit legacy hook snapshot

If the old installation has no provider installation record, do not fabricate one
or fall back from a failed ownership check. The existing Codex installer front
door supports a separate, explicitly reviewed maintenance selection:
`--reviewed-hook-snapshot <selection.json> --reviewed-hook-snapshot-sha256 <sha256>`.
Run it with the retained Python. The default is a read-only preview; `--apply`
performs only the reviewed operation after the required approval. Do not combine
this mode with normal installation, localization, or uninstall options.

The selection pins the original and candidate configuration bytes, exact command
positions, script digests, and the replacement executable identity. Only the
interpreter argument may change; script arguments, foreign entries and all other
configuration bytes remain intact. The local hook-file link is retained for
recovery and replaced by a local file. The shared referent and installed scripts
are not rewritten. The existing inventory producer creates a new local inventory;
this neither adopts a package nor grants native client trust.

Cloud-file script inputs are read-only dependencies, not permission to write
through linked or placeholder paths. Their namespace, physical identity and
content must remain verified. A missing local payload or unsupported identity
cannot be repaired by downloading, changing attributes, or weakening the writer
checks during preview. Failure rollback retains the original link and prior
inventory; it preserves later edits rather than overwriting them. Retained files
are recovery evidence, not a separate automatic post-success undo command.

### Legacy shared skill links

Explicit migration is separate from installation. Preview selected known legacy
skill links before conversion:

```sh
python install.py --clients claude --global --materialize-legacy-skills
python install.py --clients claude --global --materialize-legacy-skills --apply
```

Conversion uses the existing transaction owner, preserves the referent and user
extras, and restores original link objects on an ordinary failed transaction.
For Codex, the ordinary source already belongs to that client: obsolete
`.codex/skills` aliases are retired rather than duplicated. A secondary client
receives its own independent ordinary copy.
It does not log in, launch models, install a new version, or grant uninstall
ownership over arbitrary legacy files. Unknown/external referents and nested links
are refused. An unselected client that still depends on shared storage blocks
mutation of that storage; select and migrate that consumer first.

An existing global Claude skills-root link can point to an independent skill
store. Normal installation keeps the link itself, updating only the admitted
contents. A root shared with another provider is not an independent store;
legacy individual skill aliases must still be handled separately. A logical
v1 copy-layout ownership record does not authorize uninstall from a linked
store. The same isolation check applies to each supported linked Claude
payload subroot, including agents and commands.

For an old shared installation, conversion alone is not an SDK upgrade. After
conversion, run the normal installer for that same selected secondary client
(for example, `python install.py --clients claude --global`). This installs its
own transport and records the independent layout. Only then update Codex. Old
receipts are carried only for authenticated converted skill trees; unknown or
modified files do not acquire removal authority through conversion.

### Reviewing an unrecognized installed Claude transport

A normal global Claude preview can review a complete, coherent older transport
set without changing the profile. Use
`python install.py --clients claude --global --dry-run` and review the listed
transport additions and replacements, plus the other effects in the installation
preview. The report summarizes how many transport files will stay unchanged.
If it provides a selection value, that value describes the transport preview;
it is not approval. To accept those exact transport changes, pass
`--replace-current-claude-transport <selection>` to the same single-client
global installation without `--dry-run`. This still applies the other planned
installation changes. A changed target, linked root, member, or staged
transport invalidates the selection. No approval is needed to keep an
otherwise supported user-managed directory link.

A successful update records its independent transport layout in a small
provider-local attestation, separate from the unchanged provider receipt
format. The receipt can own that attestation without acquiring removal rights
over an unchanged file solely because its bytes match the package. A later
ordinary update does not silently adopt untouched pre-existing files. A
foreign attestation file is preserved and does not authorize a new claim.

Reading the receipt with an older installer is not the same as qualifying a
return to that installer. An older coordination check may not understand the
new attestation. Where a supported return is prescribed, restore the matching
profile data and its receipt through the existing recovery path, not just the
older runtime package.

Fresh-install/uninstall and the migrated secondary-client roundtrip pass on
Windows (Python 3.15.2) and Linux (Python 3.12.14). Exact Codex alias retirement
and rollback pass on Linux; the corresponding final Windows run is pending.
These scoped results do not qualify every global layout, SDK containment, macOS
or release-publication requirement.

Publication scanning requires Git 2.36 or newer for the owned reader
batch-command protocol; native-hook registration is a separate capability check.

## Bundled Python entry and local assembly

Orche is the product name. Little Orche is its mascot. The
[source repository](https://github.com/applicate2628/Orche) is now named Orche.
The rename did not change installed paths or technical names, including receipt,
configuration and ownership identifiers. The source installer
still supports the established Python entry points; the new distribution layer
does not rewrite their file/update/rollback rules.

The common root selector supports `--list-clients` and explicit `--clients codex
claude`, followed by the existing installer flags. Without an explicit selection
an interactive console offers multiple selection, the real installer dry-run and
confirmation. Noninteractive input without `--clients` refuses without applying;
blank/invalid menu input does not silently select every client. The catalog distinguishes Codex and Claude packs from the bounded Antigravity
startup integration; listing a client does not qualify every execution route.

Local bundle assembly is implemented by `scripts/distribution/build.py`. Supply a
previously qualified Python tree and its runtime-evidence record, an absent output directory
outside the source/runtime trees, a target tuple and an explicit release label:

```sh
python scripts/distribution/build.py --runtime runtime \
  --runtime-evidence runtime-evidence.json --output orche-bundle \
  --target linux-x64 --release development
```

`development` denotes an unpublished local build, not a chosen product version
or Git tag. This command does not download, sign, publish or activate a release.
It preserves interpreter-relative layout and copies the installer/resources plus
Little Orche, the mascot. Build interruption leaves an incomplete output for diagnosis;
a completed `bundle.json` is written last. Existing output is never overwritten.

The bundle's `orche` shell entry or `orche.ps1` Windows entry invokes only its
bundled Python and shared `launch.py`. All manifest paths are relative to the
bundle, independent of caller CWD. The shared entry rejects a missing/mismatched
interpreter/target and normalizes Python-specific environment for child processes;
there is no system-Python fallback. It delegates to the existing pack installer:

```sh
./orche --clients codex --target /path/to/project --allow-unsafe-target --dry-run
```

Hooks record the installer's absolute interpreter path. Keep the bundle in
place while its hooks use it. To copy it without starting the installer, run
`./orche --retain-only ABSOLUTE_DIRECTORY` with no installer arguments.
To retain the bundle and install in one step:

```sh
./orche --retain-to /absolute/permanent/orche/development --clients codex \
  --target /path/to/project --allow-unsafe-target
```

Put the lifetime option before installer arguments. For a command that can
apply changes, `--retain-to` copies the bundle and restarts through the
retained Python. Both copy modes require an absolute destination that does
not yet exist. Existing releases are never replaced or automatically removed.

For explicit Windows shared placement under the positively identified native
ProgramData Known Folder at Orche/releases/<release>, the launcher provisions
a new Orche root with the local installation account's ownership and inheritable
write access. Local users retain read and execute access. The new root is
verified before exclusive same-parent promotion; failed verification retains
only a noncanonical diagnostic directory. A parent that permits replacement by
an unrelated owner prevents this initial provisioning. Existing
roots and other explicit paths retain the prior operator-managed directory
contract; this operation does not qualify existing ownership or change ACLs.
The existing user and machine defaults are unchanged.

For a bundle already in place, use `--permanent-runtime` instead.

On Windows, an ordinary client pack installation with explicit client
selection from a prepared bundle
defaults to the user's LocalAppData Known Folder under
`Programs/Orche/releases/<candidate-id>`. For example:

```powershell
.\orche.ps1 --clients codex --global
.\orche.ps1 --runtime-scope machine --clients codex --global
```

The second command explicitly selects the machine-wide Program Files Known
Folder. The launcher does not elevate, change access permissions or fall back
to another owner. The scope selects only the retained runtime; provider global,
repo and target installation scopes are unchanged. Other lifecycle operations,
interactive menus, shared hooks, unprepared bundles and non-Windows applies still require
`--retain-to ABSOLUTE_DIRECTORY` or `--permanent-runtime`. See the
[distribution guide](scripts/distribution/README.md) for the placement contract.

The first ordinary apply retains a new runtime once. For another client or
project, or retrying a confirmed failed installer dispatch, independently verify
the existing retained payload and candidate against the original trusted seal
and expected digest, confirm its local owner, then use the retained bundle's
launcher with `--permanent-runtime` and the intended installer options. For
example, from that verified retained release:

```powershell
.\orche.ps1 --permanent-runtime --clients claude --global
```

This route does not copy the runtime again. An occupied default destination
from the original prepared bundle is not evidence of successful retention;
the launcher reports it without adopting or overwriting it. Preserve the
directory if verification fails. Do not replay an installer invocation whose
effects are still unknown.

Help, client listing and ordinary read-only previews need no lifetime option
and create no copy even with a valid `--retain-to` destination. A shared-hook
preview requires `--permanent-runtime` and rejects `--retain-to`.

If retention fails, inspect any partial copy before retrying. A manifest
alone does not confirm successful readback.

Moving/deleting a retained location after apply requires
explicit re-registration; relative archive paths alone do not make that safe.
Automatic retained-release placement is supported for explicit ordinary Windows
client installation from a prepared bundle as described above. Remote authenticity
verification and npm/irm acquisition are not implemented. Do not use this as an
authenticated internet bootstrap.

See the [distribution guide](scripts/distribution/README.md) for assembly from
a committed source, independent payload verification, and the optional Windows
private retention route. None of those operations installs a pack.

Local assembly and retention require verified, quiescent source/runtime trees and
an exclusively controlled destination-parent hierarchy throughout copying and
launch. Static root/parent links and Windows reparse points are refused; ordinary
POSIX payload symlinks must stay inside the payload. Copying preserves links it
observes for final validation, but its link check and open are not atomic. Any
concurrent leaf or ancestor replacement is outside this local contract; stronger
confinement would require native-handle-bound acquisition/publication.

Linux local no-hook installation is exercised separately from SDK native process
containment, whose qualified SDK backend remains Windows-only. The
[historical native packaging record](https://github.com/applicate2628/Orchestrarium/blob/31a68a50c15e2d5066da9970c91369b69a125ea3/scripts/distribution/runtime-evidence.md)
covers earlier Windows runtime and packaging inputs: retained-interpreter startup
and bounded no-hook project install, repeat and uninstall. It does not qualify
the current standard-library bundle, global installation, or hook-enabled
execution. The source includes the
[macOS x64 notice inventory](scripts/distribution/notices/python-build-standalone/macos-x64-cp315/source.json)
for the recorded runtime inputs. This does not establish native macOS bundle
acceptance or notice coverage for other macOS targets. The builder's target
list does not establish release availability.


This monorepo ships a Python-owned root installer (`install.py`) plus the thin POSIX launcher `install.sh`. They require Python 3.11 or newer, offer the supported Codex and Claude Code packs, then forward arguments to the matching pack-specific installers in the `scripts/` directory.

The ordinary installation below selects a client pack; optional SDK setup is separate.
For the frozen pre-SDK baseline and later source changes, see the [version guide](docs/orchestrarium-2.0-plan.md#current-delivery-order-and-completed-work).
Installing a pack does not install provider executables or authorize provider launches.

Optional local distribution assembly is documented in [the distribution guide](scripts/distribution/README.md). It requires an independently qualified standalone CPython standard-library runtime and binds its bytes and selected target notices before assembly. It packages this existing installer without changing its ownership or provider policies. Earlier distribution observations remain historical evidence and do not qualify the new runtime profile.
For a linked global Codex registration shared across hosts, the
[shared hook installation](scripts/distribution/README.md#shared-codex-hook-file)
stages one retained bundle at the same path on each host. The installer owns
the registration changes; use the native `/hooks` interface for trust.
To change only the shared registrations and their generated inventory, add
`--hooks-only` to the retained bundle command. This mode requires an existing
complete owned registration and does not install or update skills, roles,
documents, settings, or trust.

See the [Orche distribution project](docs/npm-distribution-project.md) for
planned PowerShell, POSIX shell, and optional npm acquisition of this installer.

## Supported filesystem backends

The synchronized installer admits native Windows and POSIX hosts (Linux, macOS and Windows Subsystem for Linux) through the existing transaction owner. Unknown platforms fail before target resolution or staging with E_INSTALLER_PLATFORM_UNSUPPORTED. Admission is not a capability override: selected identities, content, permissions, destination occupancy, timestamp representability and recovery checks remain mandatory.

The supported contract is ordinary cooperating writers serialized by the caller. Observed foreign replacements and ambiguous settlement are refused or retained for recovery. This is not protection against hostile concurrent writers or a guarantee of atomic directory publication. No trust settings are granted and no live profile is changed by enabling the backend. See the [effect-bound owner contract](docs/effect-bound-filesystem-owner.md) for platform-specific evidence and limits.

The optional `invoke-copilot-prompt.py` entrypoint supports explicitly bound, fresh prompt-only SDK Consultant and Reviewer tasks through the existing Windows launch and canonical receiving owners. It requires a preprovisioned runtime and explicit private authentication; it never falls back to a native CLI, downloads a runtime, or claims account identity or OS sandboxing. An explicit scoped Worker binding additionally uses Host-owned Read/Write/Edit tools with the existing per-effect permission and protected-path checks; it does not grant native shell or unrestricted filesystem access. Version-5 Consultant task bindings can continue an exactly received predecessor by evidence-run identity, using the actual completed session tip and existing single-successor claim; fork, Reviewer continuation and Worker continuation are not enabled. The existing Python Host child-Lead composition also supports explicitly selected Copilot decision sessions with canonical recovery; this is not a new CLI Lead mode or native-subagent control. These paths have offline evidence only, not installed/native acceptance. See [SDK execution](docs/sdk-execution.md).

The installer-managed helper payload includes optional software development kit (SDK) modules for both host packs; it does not provision their Python dependencies, log in, change billing, or activate execution. The explicit `--sdk-review-binding` option supports Codex reviews and prompt-only Claude reviews on the current Windows containment path; omission retains the legacy command-line interface (CLI) route. The dispatch module is registered in the source installer payload; installed readback and bridge qualification must be verified before use; diagnostic recovery is implemented but not yet native-qualified. See [SDK execution](docs/sdk-execution.md). The separate `--sdk-task-binding` selector supports read-only Codex Consultant advice with `--ledger-role consultant`, using the same binding and existing launch/receiving owners. Version 5 selects a received predecessor by evidence-run identity for continuation after restart or an explicit native conversation fork; the existing canonical artifact/ledger carries the receipt, and completed turns are not replayed. Older artifacts without a continuation receipt remain readable but do not establish a resumable session. The Claude wrapper also supports an explicit prompt-only Consultant SDK task with a concrete model and selected official API/cloud credentials: it consumes supplied prompt/handoff context, grants no filesystem tools, and records auth-context selection rather than claiming account identity. The mutually exclusive `--sdk-review-binding` selector also supports prompt-only Claude review with a canonical reviewer profession. Review and task schemas stay separate; even a PASS review remains external-nonauthorizing evidence and cannot close obligations. The Python Host executor and explicit Claude Worker task route support Write/Edit through per-tool Host permission and protected-state custody. Public Worker file operations are checked against the admitted workspace and protected control paths; this is application-level enforcement, not an operating-system sandbox. Claude Reviewer and Consultant routes remain prompt-only. Claude Consultant version-5 bindings can resume an exactly received native transcript through its verified private path and canonical one-successor claim; missing or changed transcript evidence is not replaced with a fresh session. This does not enable Reviewer/Worker continuation and is not an OS-exclusive transcript lock. Persistent Claude child decisions use the separate scoped Host coordination route. Binding version 4 also admits an explicitly selected Codex Worker profession with a whole-workspace write boundary; binding, prompt, ledger, credentials, runtime, terminal and capture storage stay outside that workspace. Existing `CODEX_PROMPTS_DIR` selects an external capture directory. This source path has offline regression evidence only, not installed or live qualification; default routes and spending permissions are unchanged.

The Codex installer materializes 18 manifest native-role TOMLs and registers their compatible name/description/file mappings in `.codex/config.toml`. Ordinary role defaults follow the current role policy, including GPT-6.1 Terra and GPT-6.2 Sol profiles; scientific-software-engineer defaults to Sol high. The named Luna `mechanical-scout` and `mechanical-worker` roles have zero decision authority: when its feature is enabled and the caller supplies a valid exact plan, `resolve_role_dispatch` returns `native-required`; disabled state returns `E_NATIVE_V2_DISABLED`. This named corridor requires exact `gpt-6-luna` with `xhigh` as the default named-corridor effort; host rejection is the nonauthorizing `E_LUNA_UNAVAILABLE` handoff. Factory payload hashes and approved stock-only migrations remain exact. All 18 factory role TOMLs ship `[features] apps=false` and `plugins=false`; compatible user tuning remains supported, main-session settings stay unchanged, and these flags do not establish selective MCP-server startup isolation. Manifest version 2 separately binds the owned parsed profession instructions, so compatible user runtime tuning and descriptions are preserved byte-for-byte without re-signing or rewriting TOML. Incompatible profession instructions, logical names or ambiguous registration sources remain preserved and fail closed; a known configured model/effort conflict holds the affected invocation under existing policy rather than declaring the model unavailable. These roles are native shared-policy corridors, not agents-mode or external-provider settings. Named mechanical callers consume the policy-only `resolve_role_dispatch` contract before considering native launch; host outcomes are not replayed and no fallback exists. Ordinary producer professions may explicitly select nonauthorizing `luna-high` or `luna-xhigh` at the policy-admitted `exploration`/`engineering` intersection through `describe_ordinary_native_role_options` then `resolve_ordinary_native_dispatch`, retaining profession, scoped tools/effects, omitted defaults, independent gates and final review/critical/recovery membership. Follow the shared Task-first dispatch economics owner: Luna 6 Extra high for bounded mechanics, Terra 6.1 High as a task-fit candidate, Sol 6.2 High for ordinary coding, and Astra High/Extra high directly for admitted scientific formulation, complex audit, architecture or security. Supported Astra Medium, High and Extra high need no separate model-choice or cost confirmation within an already authorized task and spending scope; Max retains exact-attempt approval. Separate launch/spending permissions and current user/host controls remain binding. Sol Max is neither a prerequisite nor an automatic substitute for Astra.

Windows directory projections select native junctions for OS-resolved local drive targets before acquiring creator handles. Other namespaces retain symbolic-link semantics and their existing privilege requirements; no error-triggered fallback or elevation occurs. Both representations keep native identity and target verification through creation, replacement and rollback. Junction recognition uses native reparse tags on every supported Python version. An owned projection inverse compares its no-follow identity and exact stored reparse bytes even after the owned target was removed; it does not acquire authority over a replacement referent.

On Windows, an accepted-prior skill tree with the same managed paths and file types can be updated without recreating existing files. The installer checks file identity, bytes and access policy before and after writing, then verifies the whole tree before finishing the transaction. Only disposable bytecode from the existing ownership scope is invalidated. A changed file with another hard link or a change in managed tree structure uses the existing strict staged path. These are caller-serialized updates, not atomic generation changes.

## Unsupported atomic directory publication

A prepared directory with no previous target, or with a verified retained original and an empty current target, may use the existing exclusive-tree constructor when native no-replace publication is unavailable and relative descriptor operations are supported. Migration remains separate. This is caller-serialized construction, not atomic directory publication: partial new identities are journaled for rollback, and the writer retains prepared-image cleanup ownership. For an original directory or regular file moving into its declared retained slot, the owner may exclusively create and verify its own empty typed reservation, then rename the original over that reservation through held parent descriptors. Initial file migration also uses this mechanism; reservation custody stays in its migration record until confirmed movement or checked cleanup, so a failed reservation is not treated as an original backup. Original identities are preserved; observed occupants, changed reservations and uncertain outcomes are not adopted. This is not blind overwrite or protection against uncooperative concurrent writers. Other unsupported selected publication still reports E_ATOMIC_DIRECTORY_PUBLISH_UNSUPPORTED. Component qualification alone does not establish full installer lifecycle acceptance; use the platform-specific receiving evidence.

### Choosing the execution platform

A Windows-resident target can use the native Windows installer or the qualified WSL/DrvFS path. The chosen backend owns the entire transaction; the filesystem must support its required primitives. Do not translate individual POSIX operations into Windows subprocess calls: doing so loses the pinned parent-directory identity used by the POSIX owner.

Retaining existing directories and regular files requires native no-replace support or the bounded owned-reservation transition described above. Unsupported primitives and unrepresentable inverse metadata still fail without a pathname fallback. Keep Linux, macOS and mounted Windows filesystem results separate; component tests that substitute admission verify only their declared components.

Claude supports ownership-aware uninstall through the existing installer. Installation, repeat, selected upgrade, rollback and uninstall are distinct acceptance results. Unknown or modified user data is preserved; transaction-disposal tests alone do not prove uninstall acceptance.

## Reviewed global Codex document refresh

This separate installer operation is for a mixed, marked global `AGENTS.md`
whose custom lines must remain inside the managed frame. It can optionally
update the canonical and local copies of the UI continuity contract. It does not
install skills, change trust or hooks, move links, or claim the mixed instructions.

Prepare a review manifest with the exact keys below. Use the independently
verified **prior stock source root**, not the current installer or a guess
based on existing profile contents. The old shared instructions and Codex adapter,
and the old UI contract when selected, must match their exact SHA-256 hashes.
The old shared instructions and Codex adapter
must assemble to the managed frame already recorded in the provider receipt.
For clause replacement, the named rule must be unique outside code and comments
in the old stock, new stock and installed frame. It is either a one-line `- **Name:** rule text` entry or a two-space-indented
one-line `**Name.** rule text` subclause. The installed clause must match the
old stock exactly; other locally edited clauses are left alone.

- `schema`: `orche.codex-documents.v1`
- `previousSourceRoot`: absolute path to the reviewed, ordinary prior source
- `previousSharedSha256`: prior `shared/AGENTS.shared.md` hash
- `previousCodexSha256`: prior `src.codex/AGENTS.codex.md` hash
- `rule`: exact shared-rule name when replacing an existing stock clause
- `insertSection`: instead of `rule`, select one new stock `##` section by
  its exact title. Requires `adoptCanonicalUi: false`. The section must be
  absent from the predecessor and selected managed frame. The installer uses
  one unchanged active paragraph and the next active level-2 heading, both
  unique and outside code, comments, and raw HTML. The original blank gap
  must be intact. An intervening heading is not part of the selected section.
  Only the selected section is added.
- `adoptCanonicalUi`: `false` for an instruction-only refresh; `true` to also
  adopt the unclaimed canonical UI copy and update the recorded local UI copy
- `previousUiSha256`: include only when adopting the UI copies; hash the prior
  `shared/references/ui-transition-continuity.md`

```sh
python install.py --clients codex --global --reviewed-codex-documents "$MANIFEST"
python install.py --clients codex --global --reviewed-codex-documents "$MANIFEST" \
  --reviewed-codex-documents-selection "$REVIEWED_SHA256" --apply
```

The first invocation only observes and proposes. Review the selected source
and current physical destinations, including the UI adoption and local update
only if requested, before passing the selection hash to apply. A rule-only
update does not read UI contents or write any receipt. It refuses when a known
unselected profile path aliases the selected document. The existing provider
receipt still has to corroborate the stock predecessor. The hash binds current
inputs and outcomes on that host; it does not grant permission. A stale
selection, ambiguous rule, alias conflict or unrecognized canonical preimage
refuses. The installer retains the file identities of all selected documents.
When UI copies are selected, it updates the existing provider receipt last.
It leaves the historical stock claim unchanged, so ordinary later installs
still preserve the mixed
frame. Apply holds the ordinary Codex provider and canonical-skills writer
leases; those leases may initialize their normal persistent markers but do not
change the canonical-skills receipt. Preview acquires no lease. On Windows
every changed file must already have Archive set and ReadOnly clear; the
operation does not change attributes or permissions to qualify a file.
Use one cooperating writer for a synchronized profile; the operation is not
an atomic publish across synchronization replicas or a crash-recovery protocol.
If commit settlement is reported unresolved, verify current state instead
of retrying the old selection.

### Fresh staged Codex profiles

**Source preview for managed Windows review and resume only.** Use a separate
ordinary user home and a fresh project. Keep the complete policy for direct
clients. This option cannot migrate an existing profile, adopt a linked file,
copy trust or bypass a failed hook check. The two documents tell direct
sessions to stop. Only the managed launcher enforces delivery.

1. Build the [native dispatcher](native/operations/README.md#optional-dispatcher-windows-x64-qualification)
   from the reviewed source. Use its trusted absolute path and the absolute
   path to a reviewed [version 4 projection](native/operations/README.md#instruction-projections).
   The installer invokes that executable. Keep both inputs outside writable
   project content. Use the same source and reference for both installs.
2. With HOME and USERPROFILE set to the same dedicated ordinary home and
   CODEX_HOME set to its absolute `.codex` child, run the following commands.
   Start in the source checkout. Use the resolved Python executable. The second
   invocation runs from the root of the new Git project. The two transactions
   are independent. A global install alone does not qualify the project.

```powershell
$installer = (Resolve-Path .\scripts\install-codex.py).Path
$options = @('--staged-codex-instructions', $dispatcher, $reference)
& $python -B $installer --global @options
if ($LASTEXITCODE) { throw 'Global installation failed' }
Push-Location $newProject
try {
    & $python -B $installer @options
    if ($LASTEXITCODE) { throw 'Project installation failed' }
} finally { Pop-Location }
```

3. Review hook registrations and complete native interactive trust in the
   selected profile. Verify both documents, receipts and effective settings.
   The project notice contains the expected global SHA-256. Independently
   compare it with the reviewed installation before supplying the digest to
   [staged launch](native/operations/README.md#automatic-delivery-for-one-admitted-action).
   Neither a digest nor an acknowledgment grants permission. Missing entries,
   overrides, a changed reference or a tighter budget can still block launch.

### Check the local rules before a Codex migration

Use the same reviewed-document preview with a separate
`orche.codex-residual.v1` manifest. This operation is read-only. It
rejects `--apply` and never issues a selection for a write.

| Field | Reviewed input |
| --- | --- |
| `schema` | `orche.codex-residual.v1` |
| `previousSourceRoot` | Absolute directory containing the previous shared and Codex sources |
| `previousSharedSha256`, `previousCodexSha256` | SHA-256 of each original file, including its line endings |
| `documentSha256` | SHA-256 of the complete current global document |
| `reviewedRules` | Up to 32 distinct names of stock rules already refreshed in this document, or an empty array |
| `retainedLines` | Increasing, unique line numbers of local insertions inside the marked block, or an empty array. Count the opening marker as 1 and count blank lines. Both markers must stay in place. |

```sh
python -B install.py --clients codex --global --reviewed-codex-documents "$MANIFEST" --dry-run
```

The historical installation receipt must match the previous pack. Each
named rule must already match its current shared source. Removing only
the selected insertions must reproduce that amended predecessor, allowing
CRLF line endings. The preview counts the prefix, insertions and suffix
in order with their original UTF-8 bytes. It returns the count and digest
without printing the rules. Keep these results local. A mismatch requires
review of the original document and its owners.

The digest describes a candidate. Check headings, scope, dependencies,
instruction budget and the effective delivery route before using it.
Keep full instructions available to clients without managed delivery.

### Recover a missing Codex document receipt

An installation receipt belongs to the selected profile. A link to a
shared document does not transfer that authority. The reviewed-document
command stops before returning a selection in each of these cases.

| Diagnostic context | What to verify |
| --- | --- |
| `reviewed-receipt-missing` | The logical profile's receipt was absent at read time. Recover the matching profile and its receipt together. |
| `reviewed-receipt-unclaimed` | A valid receipt exists but has no claim for this document. Check the original installation scope. A contract-only receipt cannot establish ownership of rules. |
| `reviewed-document-predecessor` | Check the chosen sources and the recorded predecessor digest. |
| `reviewed-document-residual` | Check the exact local insertions and the amended historical text. |
| `reviewed-document-section` | Check the selected section and its neighboring anchors. |

Never borrow another host's receipt or redirect the check to the document's
backing directory. Without a matching recovery set, rehearse a fresh install
in a separate ordinary profile. Keep the original linked profile intact.
Preserve reviewed local instructions outside the selected frame before an
[explicit replacement](docs/provider-receipt-planning.md#explicit-selected-current-codex-document-replacement).
Review the new document digest and character interval after this preparation.
An ordinary replacement may discard any custom lines left inside the frame.

Check the resulting receipt with a separate copy of the exact source pair.
Verify the remaining bytes, rule order, scope, client delivery and rollback.
A new receipt covers only the newly installed profile. It cannot prove
historical ownership or authorize switching a live profile. Uninstalling
the entire provider to shorten a working instruction file is unsafe.

## Quick install

From the repository root, preview only the selected clients. POSIX global
install uses `HOME`; Windows uses `USERPROFILE` with no fallback to `HOME`.

```bash
python install.py --clients codex claude --global --dry-run
```

```powershell
python .\install.py --clients codex claude --global --dry-run
```

To preview a specific project, set the path to the intended existing project:

```bash
python install.py --clients codex --target "$PROJECT_ROOT" --allow-unsafe-target --dry-run
```

```powershell
python .\install.py --clients codex --target "$ProjectRoot" --allow-unsafe-target --dry-run
```

The host catalog is `codex`, `claude`, and `antigravity`. To use the interactive
menu, omit `--clients` in a terminal: enter client numbers separated by commas
or spaces, or enter `a` to select all.
Empty input or `q` cancels; there is no default. The menu previews before asking whether to apply. Without a terminal,
`--clients` is required. After reviewing an explicit preview, rerun the same
selection without `--dry-run` to apply. Selected clients are processed separately;
a failure does not undo an earlier client's successful installation.

`--dry-run` does not create move-capability probes inside installed targets.
It may prepare and dispose private staging under the process temporary directory;
required native move capabilities are checked before a real apply.

Every `--target` install requires the explicit `--allow-unsafe-target` acknowledgement; without it, the installer exits before mutation. The flag admits the named custom project target but does not disable path, reparse-point, collision, transaction, or rollback checks.

The installer's `Target:` line names only the provider root (`.codex/` or `.claude/`), not every mutation root. Here `<home>` means the validated global home selected from `HOME` on POSIX or `USERPROFILE` on Windows:

| Mode | Codex mutation roots | Claude Code mutation roots |
| --- | --- | --- |
| `--target <project> --allow-unsafe-target` | `<project>/.codex/`, `<project>/.agents/`, and `<project>/AGENTS.md` | `<project>/.claude/` |
| `--global` | `<home>/.codex/` and `<home>/.agents/` | `<home>/.claude/` |

Shared global preferences are read-only compatibility input. The resolver selects
`<home>/.agents-mode.yaml`; only when that pathname is absent does it select the
legacy `<home>/.agents-mode`. This is one whole-file selection: an existing
canonical file excludes every legacy key and any legacy wrapper confirmation.
Neither file is rewritten or renamed. Each selected client writes only its own
operator settings. For Antigravity, see [native startup scope](#antigravity-native-startup).

When an admitted runtime subroot is a supported symbolic link or junction, the installer binds and mutates its resolved referent while preserving and rechecking that link identity.

Copied metadata is checked at each operation boundary. Timestamp assignment must be proved exactly at the filesystem's supported precision by the current call's acquired result; a later observation cannot excuse a wrong or unproved assignment. Subsequent permitted reads can advance access time. A returned access-time observation therefore describes that later acquisition, not a permanent timestamp guarantee: acceptance still requires the same native object and content and the complete stable modification-time, mode, flags and extended-attribute effect. Rollback likewise proves the exact original timestamp restoration boundary and preserved stable effect; it does not promise that future reads leave access time unchanged.

Forward extended-attribute copying is best effort only for an accounted record of an explicitly permitted error from that extended-attribute operation itself. A similar error from acquisition, identity checks, timestamps, mode or recording is not optional. Inverse metadata restoration errors remain mandatory failures. Unknown effects, foreign changes or missing operation proof preserve the primary cause and guarded recovery instead of continuing or reporting a clean rollback. A successful bounded metadata check does not establish installed pack delivery, global rollout success or settlement of earlier recovery.

**Qualification note (2026-10-31):** a broad Windows regression run observed an intermittent `E_ROLLBACK_SETTLEMENT_FAILED` during initial-install backup cleanup. An isolated retry and an adjacent-test sequence completed that initial installation without reproducing the failure; the later linked-subroot exercise remained unavailable without symlink privilege. This does not establish the intermittent failure as fixed or native linked-path coverage as passing. A separately reproduced Windows shared-handle delay now receives up to 250 ms of observation-only grace after native deletion has been issued. A replacement, persistent hold or OS error still fails; deletion is never retried against the path. This bounded fix has not been established as the cause of that original intermittent failure. Preserve any reported recovery data; do not bypass identity checks or report whole-suite acceptance from the focused green runs.

On Windows, an admitted exact-tree replacement preserves owner, group and the discretionary access-control list (DACL), including its protection and inheritance flags, for ordinary files and directories present at the same relative path in both trees. It captures the destination policy through bound handles and supplies it when creating each replacement, before payload writes; it does not reset permissions on the installed tree or enable privileges. New members inherit their replacement parent, while removed members remain with the retained original until transaction settlement. An unsupported owner/group, capture, creation or readback failure refuses publication rather than accepting broader access. Rollback uses the retained original objects. Staging has the intended final access policy from creation, not a promise of secrecy until publication. These checks detect observed security drift but do not freeze concurrent permission changes. Full security descriptors, system access-control lists (SACLs), integrity labels, security preservation through scalar/copy writers inside an already replaced tree, reparse members and crash recovery are outside this bounded qualification. Existing platform and live-installation holds still apply.

Maintainer note for this monorepo: the repository root contains the installer source. A checkout does not create a project-local Codex runtime. When you are editing this repository itself, a missing local `.agents/` tree can be perfectly valid if you are using the global install under `~/.codex/`. If you want this repository to behave as a repo-local install target, create that state intentionally through `scripts/install-codex.*` or the root router instead of hand-writing `.agents/` files.

## Optional project preferences

Project init offers only a consultant preference (external preferred or off) and use of fitting tools (as needed or required). Force requires actual use of selected relevant, available skills, plugins and MCP, but grants no permission to install, enable, make network requests or spend. Init writes only explicitly selected local keys and does not expand presets, pin inherited values or launch providers.

Canonical operator-overlay output now uses `.agents-mode.yaml` on every provider line. Legacy extensionless `.agents-mode` files remain compatibility input only: decision-driving reads should resolve provider overlays in this read order (highest to lowest precedence, per-key resolution) — local `.agents-mode.yaml`, local legacy `.agents-mode`, matching pack-local global `~/.<provider>/.agents-mode.yaml`, matching pack-local global legacy `.agents-mode`, the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent), then built-in defaults — each key resolves to the highest layer that defines it; layers compose, they do not replace each other wholesale. Resolution never writes files. Full normalization is a separate, explicitly authorized maintenance action in the same scope and must not recreate a legacy path.

Installation does not create preference files or copy defaults into them. Project and shared-global preferences keep their exact bytes and filenames. Global installation checks and, where admitted, migrates only the selected provider's existing preferences, including explicit legacy reserve disable. Unset values continue to inherit.

Maintainers changing scalar keys, provider sets, priority profiles, opinion counts, or preset expansions must keep `shared/agents-mode.defaults.yaml`, `shared/agents-mode.schema.json`, `shared/agents-mode.presets.json`, and the provider init surfaces aligned; `python scripts/validate-agents-mode-contract.py --root .` checks that contract directly, the pack validators invoke it in source-mode validation, and runtime normalization reads the schema for provider/lane policy while preserving the YAML exemplar as emitted install shape. Run `python scripts/sync-agents-mode-docs.py --root . --write` to refresh generated reference/init selection snippets after intentional schema or preset edits. For installer-path regression coverage, run `python scripts/validate-agents-mode-installers.py --root .`; it creates disposable targets under `/.scratch/`, runs the Python installers against disposable profiles, and checks inheritance.

Project repositories that use Orche task-memory closeout should keep `agent-runs.jsonl` beside each active `status.md`. The file is local task memory, not publication content; run `scripts/agent-run-ledger.* --work-item <path> init` for one-time status/ledger migration, `scripts/agent-run-ledger.* --work-item <path> append ...` to append one validated event with rollback on failure, `scripts/validate-work-item-state.* --work-item <path>` before single-item closeout, and `scripts/check-work-items-state.* --root . --stale-hours 24` before broad closeout or interruption recovery to reconcile active work items, subagent execution, artifacts, gates, and evidence. The sole invalid-closure recovery procedure is in [docs/work-item-execution-tracking.md](docs/work-item-execution-tracking.md); this installation guide does not duplicate it.

## Codex install details

Use `python scripts/install-codex.py` or its thin POSIX launcher `scripts/install-codex.sh` when you want the Codex pack directly.

| Command | Result |
| --- | --- |
| `bash scripts/install-codex.sh --global` | Installs into `~/.codex/` |
| `bash scripts/install-codex.sh --target "$PROJECT_ROOT" --allow-unsafe-target` | Installs into the target project's `.agents/skills/` and merges root `AGENTS.md` |
| `python .\scripts\install-codex.py --global` | Installs into `~/.codex/` |
| `python .\scripts\install-codex.py --target "$ProjectRoot" --allow-unsafe-target` | Installs into the target project's `.agents/skills/` and merges root `AGENTS.md` |
| `python .\scripts\install-codex.py --global --enroll-kimi` | Runs the optional non-writing Kimi executable version/help readiness diagnostic; it does not enroll or authorize normal launch |
| `python .\scripts\install-codex.py --global --replace-kimi-enrollment` | Compatibility alias for the same non-writing readiness diagnostic |
| `python .\scripts\install-codex.py --global --verify-kimi-enrollment` | Compatibility alias for the same non-writing readiness diagnostic |
| `python .\scripts\install-codex.py --global --enroll-kimi --kimi-offline-policy 24h` | Fails explicitly with `E_KIMI_OFFLINE_POLICY_OBSOLETE`; the retired option performs no diagnostic or state write |

Notes:

- Project-level Codex installs use `.agents/skills/` plus the project root `AGENTS.md`.
- The internal [provider receipt components](docs/provider-receipt-planning.md) now prepare Codex and Claude document proposals with exact input bytes before the existing merge writes. Claude keeps its existing universal-newline matching view and first-render-before-second-read order, while preserving exact original bytes outside the selected managed body. Receipt-driven document updates and migration remain disabled: preparation does not adopt existing text or qualify physical storage authority and coupled transaction receiving.
- Fresh-file receipt bootstrap can create `.orche-install.v1.json` inside the selected `.codex/` or `.claude/` provider root, under the home or project directory. It records only positively received new payload files through the existing installer transaction. On the default route, existing receipts, user document blocks, configurations and linked-owner files are not adopted or refreshed. The record adds no copy-layout claim and does not enable receipt-driven updates or uninstall. Qualification is pure/static source coverage; physical creation, races and recovery remain open. See the [receipt contract](docs/provider-receipt-planning.md#fresh-payload-receipt-bootstrap).
- Claude global/project installs accept repeatable `--replace-claude-instruction PATH=SHA256` selections for existing source-listed `agents/NAME.md` or `commands/...md` files. Supply the exact reviewed current file digest; selection is not generated from a receipt or `--force`. Unselected instructions stay preserved. Source, target and receipt inputs are bound before writes; one receipt projection preserves unrelated entries and layout. Selected global linked agents/commands roots use their existing bound physical owners and preserve the logical receipt mapping. Nonordinary selected leaves, missing/wrong owner bindings, malformed receipt input, aliases or stale selections detected at preflight refuse before content changes. A later binding or combined-receipt conflict fails the selected transaction through existing recovery rather than publishing a stale receipt. Physical replacement and recovery remain unqualified; see the [selection contract](docs/provider-receipt-planning.md#explicit-selected-current-claude-replacement).
- Claude global/project installs can instead use one --replace-claude-receipted-instructions RECEIPT_SHA256 to explicitly authorize current replacement of the exact source-listed instruction files recorded in the selected receipt. Hash the complete raw receipt bytes, including JSON whitespace. Do not combine this option with individual --replace-claude-instruction selections. Configurations, documents, removed source names and unrecorded files are not selected. All selected members must exist as ordinary files and still match their recorded raw digests; stale receipt input, case aliases, no eligible entries or a changed, missing or linked selected member refuses the entire explicit batch before content writes. This is a bounded current migration, not automatic historical authority, and it leaves the no-option behavior unchanged. Review the [receipt selection contract](docs/provider-receipt-planning.md#receipt-selected-current-claude-migration); physical execution and recovery remain unqualified.
- Codex global/project installs accept one --replace-codex-document SHA256:START:END for an explicitly reviewed current managed or qualified legacy interval. SHA256 covers the complete raw UTF-8 document; START/END are Python character offsets, not bytes or line numbers. Repeated flags, stale input, ambiguous frames and unsupported nonordinary destinations refuse without falling back to the legacy renderer. Both source Markdown files, the selected document and its receipt are bound to the existing transaction, and the project budget warning remains. Without this option, an unmarked exact top-level Shared Governance or Codex Platform Rules heading now refuses with E_CODEX_DOCUMENT_LEGACY_OWNERSHIP_REQUIRED instead of granting automatic legacy replacement. Preserve the original document and review its intended replacement interval. Explicit selection accepts only its existing qualified shapes; BOM, indented, closing-hash and Default Delegation-led variants are not universally supported and need manual reconciliation, not invented authority. This refusal occurs at document preparation; it does not promise that the public installer performed no earlier operations. See the [Codex selection contract](docs/provider-receipt-planning.md#explicit-selected-current-codex-document-replacement); physical execution/recovery acceptance remains open.
- Codex document merging uses the bundled Markdown parser to select managed-block starts outside code examples and recognize ambiguous unmarked legacy headings. Marked updates retain the first raw end marker after their start, so filtering code cannot widen the replaced range. Unmarked matching legacy headings refuse instead of replacing through a Project policies boundary. A selected start without a following end marker, or an active end marker without a start, refuses before the merge writes. This is not a complete Markdown-aware frame or ownership check; an end marker inside an example within the selected body still has the old termination behavior. Codex keeps the original UTF-8 user slices, including CRLF, lone CR and LF line endings, outside the selected replacement extent; the newly rendered managed pack uses LF. Receipt-bound migration and installer-safety receiving remain open. Do not treat this correction as qualification for a live migration.
- New Windows directory projections use junctions (mount-point reparse data) through the original creator handle. They do not require symbolic-link privilege or invoke a pathname-based fallback. Existing valid symbolic links remain accepted. Junction recognition also works on Python 3.11. Targets and filesystems must support native directory junctions; network-share targets are not a supported junction destination, and native failures remain failures without automatic retries or privilege changes. This compatibility correction does not qualify the full Windows transaction, race, rollback or crash lifecycle.
- A modified global Lead with a valid ordinary v2 receipt can be explicitly selected with one `--replace-modified-lead v1:RECEIPT_SHA256:CURRENT_TREE_V2:STAGED_TREE_V2`. All hashes are exactly 64 lowercase hexadecimal characters: the first covers the complete raw existing receipt bytes, the second the current authored Lead manifest, and the third the intended composed source stage. Ordinary receipt drift still refuses, but reports a nonauthorizing candidate and bounded changed-member summary so the operator can inspect and approve the exact state and source. Never automatically retry with that candidate; the selection replaces the entire authored Lead, not only a named hotfix. Preserve a verified paired backup before a real update.
- The modified-Lead selection requires global scope, a genuinely changed valid v2-receipted tree and all three current identities. Duplicate/malformed/stale/unused selections, missing or legacy-v1 receipt, project scope and combination with unreceipted Lead adoption refuse. It does not change `--force`, non-Lead ownership, native settings, linked-root authority, peer transport qualification or platform holds. Other independently required installer gates can still refuse the full operation. Receipt and installed/source tree currentness remain checked before writes; the existing transaction owns both selected-tree replacement and the actual old receipt. If the current tree already equals the composed source, the same explicit selection may qualify finalization from that source without claiming that the entire installer invocation is receipt-only.
- Only the existing finalizer publishes the Lead receipt after comparing the complete admitted installed manifest with the source stage minus separately proven retired members. The printed stage digest is therefore distinct from the final manifest digest when those retirements apply. No receipt is fabricated for arbitrary current bytes, no old receipt is deleted to bypass its protection, and no workstation-specific prior hash is added. This route still requires applicable deployment authorization and qualification for the selected machine and complete invocation.
- Codex owns its ordinary `.agents/skills/` payload. New installs do not synthesize `.codex/skills/` compatibility links. The historical `--migrate-legacy-skill` projection-creation option is retired; use the explicit legacy-copy migration preview above.
- Each client's own skill root holds its Lead and non-Lead receipts. Clean receipted trees update through the same canonical materializer; user extras remain outside managed-member ownership. Global-only exact unreceipted adoption flags remain separate admission controls. Preserve the tree and receipts together for downgrade/recovery.
- The non-Lead receipt map `.orchestrarium-nonlead-skills-receipt.v1.json` lives in each selected client's own skill root; clients do not share an installed map. New entries bind each canonical skill to its complete managed-member manifest. Changes to managed members, malformed maps, missing entries and removed source skills fail closed; unrelated user files remain protected. Legacy string digests require independent factory structure and are not upgraded to ownership proof merely by being read. A legacy unlisted tree with no map needs one reviewed `--replace-unreceipted-skill-sha256 NAME=tree-v2:SHA256` grant per affected skill; the global-only flag is repeatable and `--dry-run` reports exact names, digests, and replacement count without writing. Wrong, unused, duplicate, Lead, or project-target grants refuse; `--force` does not bypass this rule. Preserve a paired tree/map backup before a real migration or downgrade. The selected client's canonical tree and map share the main installer transaction. Legacy link conversion is a separate explicitly requested preview/apply operation; normal installation does not run a post-commit alias-creation pass.
- The common `$vcpkg-ports-updater` and `$vcpkg-builder` skills cover admitted vcpkg overlay synchronization, named-root inventory sweeps, and separately admitted runtime build gates. Codex installs materialize their canonical trees through the existing skill iterator; exact reinstall is a no-op, and a differing same-name tree is admitted only by a matching global receipt, a historical stock predecessor, or a one-time exact unreceipted grant. Claude carries provider-neutral body/reference sources and receives an independent copy of the same canonical source at install time; it does not copy Codex-only `agents/openai.yaml` metadata into the Claude source tree.
- The common knowledge-style [`$post-spawn-cleanup`](src.codex/skills/post-spawn-cleanup/SKILL.md) uses the same canonical skill iterator, non-Lead receipt and existing provider compatibility/discovery paths; it adds no standalone install target or cleanup process. Its [conditional Windows reference](src.codex/skills/post-spawn-cleanup/references/windows-native-mcp.md) is conditional guidance for the selected endpoint and capabilities. Creator-bound resource ownership and actual teardown readback remain required: a ProcessRunner Job covers only the processes it launched, not unknown native Model Context Protocol (MCP) servers. Source availability is not installed discovery; receive the selected canonical tree, receipt and compatibility through the normal installer owner.
- The common `$generalize-from-instance` skill turns fixture-, geometry-, dataset-, user-case-, or one-off behavior into an owner-level general contract while retaining the original case only as regression evidence.
- The `$implementation-to-theory` utility reconstructs the theory, numerical algorithms, and derivation behind existing scientific code while tracing equations to implementation; importing it does not authorize solver changes, expensive computations, or publication.
- The common [`$knowledge-consolidation`](src.codex/skills/knowledge-consolidation/SKILL.md) skill reconciles conversations, decisions and drafts inline. A normal pack install picks it up for Codex and Claude Code from the same source. No additional role, service or transcript access is required. Supply the records to reconcile.
- The common `$scientific-exposition` skill guides detailed explanations and audits of scientific reasoning across documents and slides. It works inline without extra tools or a separate role.
- The installed Codex `AGENTS.md` is intentionally the compact universal minimum: it carries the shared governance layer plus the thin Codex runtime entrypoint, while detailed installed role behavior lives in the `skills/<role>/SKILL.md` files. Shared/provider reference docs remain source-tree maintainer canon and are not copied into target projects.
- Codex installs create absent native role TOMLs under `.codex/agents/`; the source manifest validates all 18 current payloads and is never installed as an ownership receipt. Identical regular files are no-ops. Recognized exact hash-pinned prior working or currently-disabled stock role payloads may migrate; compatible user runtime settings and formatting are preserved, while customized payloads fail closed when profession instructions or identities are incompatible. Type collisions and reparse points fail without mutation. The same manifest drives `[agents.<name>]` config registration: exact mappings no-op, absent mappings append deterministically, and same-name field/shape collisions fail without changing config. Every unrelated config byte/comment/key and `agents.max_concurrent_threads_per_session` is preserved; an absent config receives `[features] multi_agent_v2 = true` plus every mapping. The exact frozen `agents.luna_mechanical` mapping is the sole other 1.x migration exception: it is removed only with a missing legacy file or the exact hash-pinned `agents/luna-mechanical.toml`; any differing mapping/file fails closed and remains. All config and legacy changes share the installer transaction and rollback. Other adoption, update, deletion, and reclaim remain 2.0 work.
- Codex hook inventory authority is exactly `codex-hook-inventory.json` beside the final ordinary `hooks.json` storage file. An ordinary selected file remains unchanged; a selected file symlink and any directory symlink or junction components in its referent path are preserved and resolved through one bounded component walk. Every supported link/junction identity, kind, and raw target plus the resolved file, real parent, and ordinary inventory are bound against later retargeting or drift. Dangling components, directory leaf targets, link cycles, opaque unsupported reparse points, alternate inventory names or locations, and inventory links remain rejected. Hook-health failures use a strict 4,096-byte internal envelope and the two health-owned failure identifiers, while successful health output is temporary-file-backed and replayed byte-for-byte without a semantic size ceiling. Failed installs continue every independent rollback action and preserve the exact original exception and all acquired cleanup causes privately. A selected cache-aware tree keeps every sealed member exact while recognizing completed ordinary runtime cache observations; unknown members, changing writers, links and identity drift still refuse. Rollback restores the exact original target or target absence and preserves a cache-bearing current tree at the bound `.after` location, together with only the verified enclosing directories needed to support it. Those retained entries are fulfilled custody, distinct from unresolved actions, original beforeimages and permission to replay or delete recovery data. Both installers emit line-oriented `FAIL:` stderr and exit 1. Public bodies replace raw primary/member messages, payloads, link values and absolute or relative paths with fixed categories, supported stable identifiers and contexts, participant domains, managed slots and target-path hashes; unsupported or failed rendering is explicitly unavailable. The internal exception arguments, objects and member order remain intact. Copy-setter details retain operation, installation or rollback direction, failure stage, comparison fields, before/projected/observed timestamps in Unix-epoch nanoseconds and decimal flags (none remains distinct from zero/unavailable), plus the SHA256 digest of the actual normalized target path. Resolve a target hash only through controlled same-operation context or complete selected-path evidence. Scalar text remains limited to 40 ASCII bytes and retained path evidence to 131072 UTF-8 bytes; oversized components remain unavailable without changing metadata acceptance. Each scalar diagnostic addition retains its 768-byte payload and 2048-byte envelope budget; acquired members, safe comparisons, recovery roles and custody outcomes have no aggregate detail cap. Unavailable optional context does not weaken settlement or change failure polarity. Consumers of the removed raw prose or path text must migrate to these safe fields. A process terminated before ordinary failure output runs supplies no diagnostic packet.
- Unreceipted-tree adoption refusals use the existing typed failure boundary and expose only a validated canonical skill name (up to 128 ASCII characters) and `tree-v2:<sha256>` token in the `adoption=` field. The token describes the observed tree; it is not consent and does not bypass later identity, receipt or scope checks. Old bare digests remain legacy lookup keys requiring independent factory evidence. Malformed evidence, arbitrary exception text and paths are not rendered as adoption hints.
- Immediate installer cause details append `primary-cause=kind:...;id:...;context:...;errno:...;winerror:...` to the existing failure body and append `cause-kind`, `cause-id`, `cause-context`, `errno`, and `winerror` to each cleanup detail. The fixed kinds are `installer-failure`, `filesystem-error`, `validation-error`, `runtime-error`, `unsupported`, and `unavailable`; typed IDs and contexts reuse the existing allowlists. Native error numbers appear only for exact supported built-in filesystem error types when the exact integer exists in Python's standard error-code map and is nonzero. A Windows error code appears only when its native descriptor returns an exact integer from 1 through 4294967295. Missing, malformed, unknown, or unsupported values are `unavailable`. These fields describe only the immediate cause: the installer does not print exception text or walk exception chains, and diagnostics do not alter rollback, exit status, or recovery authority.
- Codex installs copy `agent-run-ledger.*`, `validate-work-item-state.*`, and `check-work-items-state.*` into `.agents/skills/lead/scripts/` for project installs or `$HOME/.agents/skills/lead/scripts/` for global installs so task-memory operators can use the helpers without the source checkout.
- On reinstall, absent native roles are created and exact role files and config mappings are no-ops. Recognized exact-stock role payloads can migrate, and compatible configured role files are preserved unless positively identified factory controls admit the documented migration. Incompatible instructions and ambiguous mappings are preserved and fail closed. Without stock provenance, factory-control migration is not authorized; compatible configured role bytes remain preserved and admissible. The source manifest is not an installed ownership receipt; the frozen `luna_mechanical` migration remains separately bounded as above.
- Installed Codex validation treats preserved user-added skills as warnings rather than pack metadata-budget failures. The strict metadata budget applies to Orche-owned roles and utility skills, while extra global skills remain visible as non-blocking orphan warnings.
- The Claude installer treats `agents-` as a RESERVED pack namespace in `commands/` and `skills/`: on reinstall it reclaims (removes) any target `commands/agents-*.md` file or `skills/agents-*/` directory the current pack no longer ships (a renamed/removed flow, or a stale generated skill from an older standalone-branch install — the monorepo path ships flows only as `commands/`). Non-namespaced user files are always preserved; do not author files under the `agents-` prefix. `--dry-run` prints the planned reclaim without deleting.
- Claude installs copy `agent-run-ledger.*`, `validate-work-item-state.*`, and `check-work-items-state.*` into `.claude/agents/scripts/` for project installs or `~/.claude/agents/scripts/` for global installs so task-memory operators can use the helpers without the source checkout.
- Both production installers also copy the pure Version 3 (V3) solution-attempt reducer to `solution_attempt/reducer.py` and the bounded process owner to `process_supervision/process_runner.py` below that provider's installed scripts directory. Process Runner Version 1 (`ProcessRunnerV1`) remains Windows-only: it owns provider-prompt operations and detached Slice A validation, while skill-pack validator child checks use it on Windows. On POSIX, the validator runtime, publication scanner, and installer hook-health runner own their private process groups through `process_supervision/posix_process_group.py`; generic `ProcessRunnerV1` remains unavailable there. On Windows, the migrated Python and Git child paths retain bounded output capture and descendant-process-tree settlement through runner-owned, executable-specific, same-run probes; adapters cannot supply their own attestation. On the direct single-executable Windows CLI route, the Codex wrapper supplies a built-in argument-parser contract and the process owner must qualify the executable and that contract before reading the prompt. The ordinary Claude wrapper supplies no such contract and refuses that route with `PSV1-ARGV-CODEC-UNSUPPORTED`. This is not native vendor execution acceptance; explicit SDK routes retain their own qualification. Generic `ProcessRunnerV1` requests on POSIX fail at request validation with `PSV1-POSIX-ORACLE-UNAVAILABLE` before executable acquisition or subprocess creation. The returned result is non-success, does not claim an empty descendant tree, closes runner-owned resources, and starts no child. Kimi is explicit-only through fixed `kimi-code/k3` for policy-admitted read-only exploration/research/planning/review or mapped `external-worker` engineering. Its optional validated capability file may select admitted read tools/Model Context Protocol servers or scoped worker tools; omission preserves empty tools/servers/subagents and permission `reject`. Every result is independently verified, nonauthorizing, and outside `auto`. Grok remains unavailable in 1.x. The generic Windows command-line interface remains fail-closed unavailable, and a Rust implementation remains deferred to 2.0. The installers do not copy the source-only durable operation store at `scripts/agent_run_persistence/operation_store.py` or route activation registry at `scripts/process_supervision/route_activation_registry.py`.
- A managed Windows caller using the installed Python process runner can opt in to private Job settlement diagnostics by supplying a per-run in-memory receiver as `ProcessRequestV1.diagnostic_port` (an object with `emit(event_id, fields)`). Verify the loaded runner and Job owner against the intended installation in the same invocation. There is no new command-line flag or receiver: retain the observation through the caller's existing private receipt, only after checking `runTokenSha256` against the returned result. An observer should capture only the expected event, with bounded in-memory work and no network or file I/O in the callback.
- `process.supervision.windows.job-grace.v1` is delivered after the runner's cleanup attempt. A previously loaded Job helper without the opt-in capability still settles normally and emits no grace event. Ordinary receiver errors do not change the result; a process interruption can still propagate after cleanup. `activeProcesses` is the last confirmed accounting count at the first grace-guard decision, not a process identity or proof that a member remained after the query. `cleanupAtEntryMs`, `cleanupRemainingMs` and `executionRemainingMs` report the original separate budgets; `directExitObservedAtEntry` and `readersFinishedAtEntry` report observation at settlement entry. A finished reader is not proof of complete capture. Keep direct exit, stream completeness, first cause and final cleanup separately. No event means no positive grace observation was delivered; it does not prove an empty Job. Use the ordinary result and typed query/cleanup failures; do not relaunch to fill a missing field. The public receipt, stop behavior and success criteria remain unchanged.
- **Windows test receipts.** The [detached source validator](scripts/validate-slice-a-detached.py) runs the Codex and Claude pack checks through their Python entry points on Windows. Installing the process helper does not qualify that route for an ordinary `go test` run. A [Windows Job](scripts/process_supervision/windows_job.py) tracks the process tree. Its `closure.complete` can also be true after forced termination. Once the caller takes the output descriptors, only its readers can establish end of stream and closure for each pipe.
- Normal Windows Kimi launch resolves the already-installed fixed `~/.kimi-code/bin/kimi.exe` afresh for each run and does not depend on enrollment, a version/hash allowlist, a live manifest, high-water state, or offline admission policy. `ProcessRunnerV1` binds the executable it opens, accepts an absent optional caller binding, and supports a junction or file symlink whose final ordinary executable has a different name. The legacy enrollment, replacement, and verification names are optional non-writing version/help readiness diagnostics only; a non-null `--kimi-offline-policy` fails clearly as obsolete before diagnostic or state work. The canonical wrapper alone owns the fixed `kimi-code/k3` file prompt, optional validated capability file, and the existing failure, timeout, cancellation, process-tree settlement, capture, and cleanup contract. Without that file, tools, Model Context Protocol servers, and subagents remain empty and permission is `reject`; selected capabilities remain caller-scoped and independently verified. The configured model identifier is not independent server-side model attestation, and the wrapper does not promise compatibility with an arbitrary future breaking Kimi command-line interface change. Orche never downloads or replaces the vendor executable.
- The canonical Codex-line operator file is `.agents/.agents-mode.yaml` for project installs and `~/.codex/.agents-mode.yaml` for global installs.
- For this installer monorepo itself, the absence of project-local `.agents/.agents-mode.yaml` in this checkout is not automatically a bug when the maintainer is working against the global install. Ordinary reads should fall back to `~/.codex/.agents-mode.yaml` before treating the state as missing.
- Decision-driving reads should resolve through the Codex read order (highest to lowest precedence, per-key): `.agents/.agents-mode.yaml`, local legacy `.agents/.agents-mode`, pack-local global `~/.codex/.agents-mode.yaml`, pack-local global legacy `~/.codex/.agents-mode`, the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent), built-in defaults. Resolution never writes files. An explicitly authorized installer or full-configuration normalization normalizes the effective file to the canonical format in the same scope without recreating a legacy file or introducing an implicit local override. A Second Opinion toggle updates only the local consultant key; it does not normalize or pin inherited settings.
- `externalProvider: auto` is lane-driven rather than host-pack-driven. It resolves through the active production priority profile documented in [`docs/agents-mode-reference.md`](docs/agents-mode-reference.md), stays on the Codex/Claude pair, and must not silently self-bounce into the same provider line. The shipped production profiles are `balanced` for the quiet default and `quality-first` for maximum result quality.
- The installer copies `shared/external-prompt-governance.md` to the wrapper directory as `scripts/external-prompt-governance.md`. The source validator binds that capsule to the canonical Remote execution section and marked block in `shared/AGENTS.shared.md`. A raw provider prompt cannot substitute for that projection.
- `externalModelMode` is the shared production model policy: for `runtime-default`, the caller obtains the installed runtime's observed supported model and effort and passes them explicitly at launch; if not observed, the route is unavailable. `pinned-top-pro` starts on the strongest documented provider-native model/profile and does not authorize a retired-model fallback on provider exhaustion.
- The shipped `sol-latest-xhigh` and speed preset `sol-latest-high` select the newest admitted Sol that the selected external Codex host reports at that effort. If the host reports a newer same-effort Sol absent from the catalogue, selection is unresolved (`newer-model-not-admitted`), not an automatic predecessor launch. Resolve the profile against that host's complete `model/list` capture and pass the returned concrete flags. `default` inherits `externalModelMode`; a versioned profile keeps its exact model and effort. Max retains its separate approval.
- `reserve` is the advisory/review-only supplemental profile candidate after primary `claude`/`codex`. It is symbolic rather than a scalar provider key: `reserveResolver: claude-sonnet | claude-wrapper | wrapper:<command> | disabled` binds it to a concrete read-only resolver. Use `wrapper:<command>` for a PATH-resolved command or repo-relative wrapper path, and keep it out of implementation/editing fallback.
- `externalClaudeProfile` is Codex-line only and selects or overrides the Claude CLI execution profile: `sonnet-high` maps to Sonnet with `--effort high`, `opus-xhigh` (the shipped default) maps to Opus with `--effort xhigh`, `opus-max` maps to Opus with `--effort max` (max-depth escalation for especially hard tasks at caller discretion), and `fable-xhigh` maps to Fable with `--effort xhigh` (the current Claude flagship-family best-effort tier; the `fable` flagship alias as of 2026-07). New Codex installs seed `opus-xhigh` by default unless a preset or explicit operator choice overrides it.
- Full mode tables live in [`docs/agents-mode-reference.md`](docs/agents-mode-reference.md).
- After first-time Codex project install, run `$init-project` in Codex to write `## Project policies` to the root `AGENTS.md` and optionally select two project preferences in `.agents/.agents-mode.yaml`.
- If a repo-local lane policy explicitly asks for consultant input at closeout, it follows the configured `consultantMode`. `consultantMode: disabled` waives consultant closeout instead of blocking the batch, and any requested consultant sweep stays advisory-only rather than replacing review or human gates.
- The design-panel technique installs as `$HOME/.agents/skills/design-panel/` (global) or `<project>/.agents/skills/design-panel/` (project), source `src.codex/skills/design-panel/`. No dedicated panel-state validator is installed; the pack validator checks only file presence and invariant markers (`DP1`-`DP8`).
- Validation commands: `python src.codex/skills/lead/scripts/validate-skill-pack.py` or its POSIX launcher `bash src.codex/skills/lead/scripts/validate-skill-pack.sh`.

### Update one already owned global Codex skill

Use the selected-skill route to preview a hotfix without reinstalling the pack.
For example, from the intended source version:

```sh
python install.py --clients codex --global --update-owned-skill vak-dissertation-review --dry-run
```

This operation selects one existing non-Lead skill in the global Codex pack.
Both the managed-member and provider ownership receipts must match the installed
files. The update must keep the same managed paths and file types. Missing or
changed ownership evidence, modified managed files, a changed layout, or a
legacy client still using the shared storage cause refusal before installed
changes. This route does not adopt or migrate an installation.

A supported global `~/.agents` directory link, including one to a synchronized
location, uses the same path binding as a full install and is preserved. The
resolved `skills` directory, selected skill, `.codex` receipt root and packaged
skill must still satisfy the ordinary-path checks.

After preview, stop affected readers and writers before applying the same
command without `--dry-run`. An already current skill is a no-op. An update
touches only the selected managed skill and its two ownership receipts; user
files, other skills, settings, hooks and trust are not updated. `RESULT: OK`
does not restart Codex or prove live skill discovery. Isolated fixture checks
are not acceptance of a particular package or working profile.

### Explicit receipt-only reconciliation for one member

If a previously managed non-Lead member already contains the exact bytes of
the independently verified desired package but both ownership receipts still
hold its prior digest, the normal update above continues to refuse. Use this
separate, opt-in recovery only after reviewing the current owner and content.
For example, with the same verified source or retained package as the planned
update:

```sh
python install.py --clients codex --global --update-owned-skill vak-dissertation-review --reconcile-owned-skill-member references/deliverables-and-pipeline.md --dry-run
```

Review the reported host, profile, skill, member, previous and desired digests,
and the two receipt digests. Stop affected readers and writers. Explicitly
select that preview with its `selectionSha256`, on the same target and with
the same verified source, replacing `--dry-run` by
`--reconcile-skill-selection SHA256`. A selection is a precondition, not
permission; the operator must approve prospective ownership of this one
existing file. The operation does not assert that the old receipts authorized
the observed bytes or establish where those bytes came from.

Both existing receipts must agree on the selected skill's managed membership;
the selected ordinary, single-link file must match the desired source exactly,
and every other managed member in that skill must retain its recorded bytes.
The preview binds source and installed identities and both receipt preimages.
Apply rechecks the selection under the existing receipt writer leases and
settles only the two receipt effects in the existing transaction. It never
writes or replaces the selected payload, adopts unknown files, or updates
neighboring members. Unsupported paths, missing or contradictory evidence,
arbitrary edits and changed selections remain refusals. After a successful
reconciliation, separately preview the ordinary update or full pack install;
its default ownership checks are unchanged. Do not edit receipts manually.

## Claude Code install details

Use `python scripts/install-claude.py` or its thin POSIX launcher `scripts/install-claude.sh` when you want the Claude Code pack directly.

| Command | Result |
| --- | --- |
| `bash scripts/install-claude.sh --global` | Installs into `~/.claude/` |
| `bash scripts/install-claude.sh --target "$PROJECT_ROOT" --allow-unsafe-target` | Installs into the target project's `.claude/` plus the shared `.agents/` skill surface |
| `python .\scripts\install-claude.py --global` | Installs into `~/.claude/` |
| `python .\scripts\install-claude.py --target "$ProjectRoot" --allow-unsafe-target` | Installs into the target project's `.claude/` plus the shared `.agents/` skill surface |

Notes:

- Project-level Claude installs create or update `.claude/AGENTS.md` and `.claude/CLAUDE.md`.
- Claude keeps `.claude/CLAUDE.md` short. Leaf role instructions remain under `.claude/agents/*.md`, with five curated exceptions whose common contracts are authored in `src.codex/skills/<role>/SKILL.md` and installed as ordinary copies at `.claude/skills/<role>/SKILL.md`: `lead` is selected as the main agent only when Claude resolves `settings.json.agent: lead` or the operator supplies `--agent lead`; its documented `initialPrompt: /lead` loads the inline Lead contract, while a stale `subagent_type: lead` dispatch still fails closed. The four duals `product-manager`, `analyst`, `architect`, `planner` each keep a thin delegate wrapper that loads the same-named skill.
- User-side Claude imports (for example `@my-notes.md`) are preserved across reinstalls when they live after the required `@AGENTS.md` line and before the Claude managed-body begin marker.
- The canonical Claude-line operator file is `.claude/.agents-mode.yaml` for project installs and `~/.claude/.agents-mode.yaml` for global installs.
- Decision-driving reads should resolve through the Claude read order (highest to lowest precedence, per-key): `.claude/.agents-mode.yaml`, local legacy `.claude/.agents-mode`, pack-local global `~/.claude/.agents-mode.yaml`, pack-local global legacy `~/.claude/.agents-mode`, the shared cross-pack global `~/.agents-mode.yaml` (legacy `~/.agents-mode` only when the canonical pathname is absent), built-in defaults. Resolution never writes files. An explicitly authorized installer or full-configuration normalization normalizes the effective file to the canonical format in the same scope without recreating a legacy file or introducing an implicit local override. A Second Opinion toggle updates only the local consultant key; it does not normalize or pin inherited settings.
- The installer leaves the Claude main-agent setting alone. Opt in explicitly with `--agent lead` or a user-owned setting.
- Explicit self-provider selection is override-only; ordinary `auto` must not silently resolve back into the same host line.
- `reserveResolver` controls the concrete reserve path. `claude-wrapper` resolves to the Python-owned Claude-line transport `.claude/agents/scripts/invoke-claude-api.py` (also exposed through its thin POSIX launcher), which reads repo-local `.claude/SECRET.md` first and then `~/.claude/SECRET.md`, exports the declared `ANTHROPIC_*` environment, and then runs plain `claude`; `wrapper:<command>` may point to another approved PATH-resolved or repo-relative read-only wrapper — "approved" means exactly the layer-provenance trust gate: the value is defined (or identically confirmed) at a user-global config layer (`~/.claude/.agents-mode.yaml`, its legacy sibling, or the selected shared-global file described above); a `wrapper:<command>` supplied only by a project-local `.agents-mode.yaml` (which a cloned repository can ship) resolves as `reserveResolverTrust: project-UNCONFIRMED` per `scripts/resolve-agents-mode.py` and must not be launched before explicit first-use user confirmation, recorded durably by writing the approved value into a user-global layer. `externalClaudeProfile` stays Codex-line only for primary Claude CLI runs.
- Practical launch rules: use `python .claude/agents/scripts/invoke-claude-api.py` on every host, or the Bash launcher on POSIX/Git Bash. The Python transport accepts `--print-secret-path`, forwards Claude flags unchanged, preserves the provider exit code, and honors `CLAUDE_BIN` when the active environment cannot see `claude`.
- External provider CLI launches use file-based prompts by default: write substantive task prompts to temporary prompt files and feed them through stdin or a provider-supported file-input mechanism instead of putting the full prompt in argv.
- If a primary Claude external run is obviously unauthenticated on the plain `claude` path, do not silently convert that run to the secret-backed wrapper. Advisory/review lanes may still reach the independent `reserve` candidate later in the profile order; mutating implementation, code-generation, file-editing, or publication work must not use the resolved `reserve` transport.
- For Codex commit review, use `codex review --commit <sha>` without a free-form prompt; if custom review instructions are needed, prefer a narrower `codex exec` run on the admitted scope.
- For wide release or parity audits, split the admitted scope by repo, file set, or lane instead of launching one mega neutral-dir prompt across the whole pack family.
- Full mode tables live in [`docs/agents-mode-reference.md`](docs/agents-mode-reference.md).
- After first-time Claude project install, run `/agents-init-project` in Claude Code to write `## Project policies` in `.claude/CLAUDE.md` and optionally select two project preferences in `.claude/.agents-mode.yaml`.
- If a repo-local lane policy explicitly asks for consultant input at closeout, it follows the configured `consultantMode`. `consultantMode: disabled` waives consultant closeout instead of blocking the batch, and any requested consultant sweep stays advisory-only rather than replacing review or human gates.
- The design-panel technique installs as `~/.claude/agents/contracts/design-panel.md` + `~/.claude/commands/agents-design-panel.md` (global) or the `<project>/.claude/` equivalents (project), source `adapters/claude/agents/contracts/design-panel.md` + `adapters/claude/commands/agents-design-panel.md`. No dedicated panel-state validator is installed; the pack validator checks only file presence and invariant markers (`DP1`-`DP8`).
- Validation commands: `python adapters/claude/agents/scripts/validate-skill-pack.py` or its POSIX launcher `bash adapters/claude/agents/scripts/validate-skill-pack.sh`.

## Multi-pack setup

To install both supported packs into the same target project, select the default `Codex + Claude` router option or run the two pack-specific installers with the same target arguments.

Expected default project-level result:

```text
project/
  AGENTS.md
  .codex/
    agents/
    hooks.json             ← hook entries (PreToolUse + Stop + SessionStart) merged here
  .agents/
    .agents-mode.yaml
    skills/                ← role skills + common skills (e.g. repo-cleanup/, windows-gui-manual-testing/, mathtype-book-page/)
  .claude/
    .agents-mode.yaml
    AGENTS.md
    CLAUDE.md
    settings.json          ← hook entries merged here; existing main-agent selection is preserved
    agents/                ← leaf-role subagents + dual-safe Lead main-agent definition + delegate-style common-skill wrappers
    commands/
    skills/                ← inline /lead orchestration skill + common skills such as repo-cleanup/ reachable from main conv and subagents
```

Reference directories are development-only and are not installed:

- `shared/references/`
- `docs/`
- `references-codex/`
- `adapters/claude/references/`


## Post-install customization

Customize each platform in the place that platform actually reads:

- Codex: append project-specific rules below the installed section in the project root `AGENTS.md`.
- Claude Code: append project-specific rules after `<!-- END ORCHESTRARIUM CLAUDE MANAGED -->` in `.claude/CLAUDE.md`.
- Claude Code: keep an active standalone `@AGENTS.md` outside the managed body. User imports and prose may appear before or after that body and remain in order, including repeated user imports. An import inside a code example does not supply the active shared-governance dependency.
- Configure consultant and external-dispatch preferences in `.agents/.agents-mode.yaml` for Codex or `.claude/.agents-mode.yaml` for Claude Code.
- Shared design references in `shared/references/` are repository-maintainer documentation only; they are not copied into target projects and should not be treated as installed runtime docs.

### Claude document ownership and migration

This is an Orche installer convention for both global and project installs, not a provider-native ownership format. `CLAUDE.md` has one body bounded by the complete standalone lines `<!-- BEGIN ORCHESTRARIUM CLAUDE MANAGED -->` and `<!-- END ORCHESTRARIUM CLAUDE MANAGED -->`. The required `@AGENTS.md` anchor stays outside that body. `AGENTS.md` uses the corresponding `SHARED` markers. Reinstall replaces only each managed body; edits inside it are overwritten. Foreign text outside it remains in position with its original newline bytes; newly rendered managed content uses line feed (LF) endings.

Unmarked current-stock documents migrate automatically only when the complete unchanged source body can be matched exactly once. Outside imports, prose, whitespace, and project policies are retained without a separate import-area layout rule. An ordinary `@AGENTS.md` import alone is user text, not proof of an old pack body. A foreign document receives the bounded body beside an existing active shared-governance import, or receives the required import and bounded body before its original text when none is active. Reinstall keeps those outside slices byte-exact, including their original newline endings. Some older or internally edited unmarked pack bodies have no provable boundary and require explicit migration; duplicate body matches, missing active shared governance, and malformed reserved markers fail safely. Both documents are classified before either is written, including during dry-run.

Code examples in either document confer no ownership: quoted imports, markers, headings, and complete source bodies remain user text. The Source installer bundles markdown-it-py and mdurl with their original licenses to determine code context using its CommonMark dialect. The [dependency inventory](scripts/installer_markdown/provenance.json) identifies the exact bundled copies, not a runtime version requirement. Before changing a bundled parser, review its provenance and license, its internal source-offset contracts, and the document ownership and preservation tests; qualify the actual changed implementation before delivery. Existing Python 3.11+ installation commands are unchanged; no pip, network fetch, virtual environment, or extra user setup is needed for this parser. Actual code spans can continue across lazy list or quote paragraph lines, while true block boundaries keep separate paragraphs independent. Exact legacy migration requires an active pack heading in that same source-body occurrence, while allowing code examples inside the genuine body. An additional active unproved pack body remains ambiguous even when a quoted current body is present. This local parser convention does not establish an exact match to a provider's undisclosed import parser.

On `E_CLAUDE_DOC_LEGACY_AMBIGUOUS` or `E_CLAUDE_DOC_MARKERS_INVALID`, the diagnostic names the affected document and neither document is changed. Back up both documents, identify and preserve your custom imports and rules, then explicitly restore a complete current-stock body or repair the marker boundaries around only the content you intend the installer to replace. Put custom imports and rules outside that body as described above, and rerun dry-run before reinstalling. Do not mark uncertain user text as installer-owned. `E_CLAUDE_DOC_SOURCE_SHAPE` instead means the source layout is unsupported; use a consistent supported installer/source revision rather than editing user documents to bypass it.

A failed new install restores original document bytes through the existing transaction. Downgrading the installer executable is different: older installers do not understand these boundaries and can truncate retained content. Back up both documents before a downgrade and explicitly restore/preserve their custom content; rerunning an old installer is not a safe document rollback.

### Structural enforcement hooks (auto-installed)

Both Claude Code and Codex CLI expose hook surfaces. The archival Stop adapter is retired and is neither registered nor installed. The retained production surfaces contain twelve Codex entries and thirteen Claude entries. Codex adds the root-only parallel/MCP reminder; Claude adds its provider-only typed-routing audit. Upgrade removes only the obsolete adapter/registration and preserves every retained registration identity.

The production hook runtime is direct Python on every platform. During installation, `resolve_hook_target` obtains the absolute interpreter path from that installer process's `sys.executable`. Before any registration mutation, the installer checks every owned hook: the interpreter and `.py` target must be absolute regular files; on Windows the interpreter must be a non-reparse `.exe`, and on POSIX it must have execute permission. The later health gate actually launches every registered hook. A missing or invalid interpreter or target therefore fails the install loudly instead of leaving a registration that never fires. The serialized Claude Code entry is an executable plus argument array; the Codex Windows entry preserves the existing unquoted spelling for simple absolute paths. Unicode and spaced paths use a bare drive/share prefix followed by a quoted tail, compatible with cmd and PowerShell without a wrapper process. Code points are preserved without language-specific rules or normalization. Expansion operators, wildcards, quotes (including PowerShell's typographic double-quote delimiters) and line controls are refused. Encoding and ownership decoding share the existing invocation owner. Every owned Codex command handler receives a short English `statusMessage`; the installer does not synthesize handler `name` or `description` fields and preserves unrelated hooks plus top-level metadata.

Upgrade ordering is fixed: **SYNC → REGISTER → VERIFY → RECLAIM**. Reclaim cannot run unless `scripts/check-hook-health.py` first verifies every registered executable and target. Its hash-gated retired-file manifest removes only exact last-pack-owned hook shell or PowerShell files; customized copies are preserved. Reclaim is last, idempotent, and dry-run-visible.

For a later global upgrade, a lead runs Claude Code first, verifies the direct-Python registration, then installs and checks hook health:

#### Claude Code Python workflow

```powershell
python .\scripts\install-claude.py --global --dry-run
python .\scripts\install-claude.py --global
python "$HOME\.agents\skills\lead\scripts\check-hook-health.py" --target "$HOME\.claude\settings.json" --platform claude --verify-fires
```

Then install Codex. If the installer reports `PENDING_MANUAL_TRUST`, start Codex interactively and trust the listed identities before running the strict health check:

#### Codex Python workflow

```powershell
python .\scripts\install-codex.py --global --dry-run
python .\scripts\install-codex.py --global
# Run only when the installer reports PENDING_MANUAL_TRUST:
codex
python "$HOME\.agents\skills\lead\scripts\check-hook-health.py" --target "$HOME\.codex\hooks.json" --platform codex --verify-fires --codex-trust-mode require
```

#### Codex Bash workflow

The equivalent Bash or Git Bash Codex workflow is:

```bash
bash scripts/install-codex.sh --global --dry-run
bash scripts/install-codex.sh --global
# Run only when the installer reports PENDING_MANUAL_TRUST:
codex
python "$HOME/.agents/skills/lead/scripts/check-hook-health.py" --target "$HOME/.codex/hooks.json" --platform codex --verify-fires --codex-trust-mode require
```

#### Codex manual trust step

After a hook command changes, review its current definition before trusting it.
In interactive Codex, open `/hooks`; in the desktop app, open **Settings > Hooks**
or **Review hooks**. Confirm the affected Orche entries use the intended
retained Python and existing scripts. Do not grant trust to unrelated entries.

Codex records trust against each hook's current hash. New or changed non-managed
hooks are skipped until the user reviews and trusts their current definitions; installing files or generating an
inventory does not grant trust. Noninteractive execution is not a substitute for
this manual review. After explicitly trusting the intended entries, rerun the read-only trust report before the
next provider task. Do not bypass hook trust to make a check pass.

See the [official hook review instructions](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks).
Unchanged definitions do not require another review. Declining new entries leaves already-trusted hooks active.

#### Hook implementation

Production installers accept only the direct-Python hook runtime. The retained `.sh` files are manual POSIX launchers for source and installed non-hook commands; they are not a second hook-registration profile.

The production Codex and Claude Code installs also project the sole normative English source `shared/references/ui-transition-continuity.md` into one neutral leaf, `contracts/ui-transition-continuity.md`, at the effective pack root. Codex global installs use `$HOME/.agents/contracts/`, and Codex project installs use `<repo>/.agents/contracts/`; installed `skills/<role>/SKILL.md` files refer to it as `../../contracts/ui-transition-continuity.md`. The existing Codex provider-root copies at `$HOME/.codex/contracts/` and `<repo>/.codex/contracts/` remain compatibility projections for current consumers. Claude global installs use `~/.claude/contracts/`, and Claude project installs use `<repo>/.claude/contracts/`; installed `agents/<role>.md` files refer to it as `../contracts/ui-transition-continuity.md`.

Runtime installation is English-only. `shared/references/ru/ui-transition-continuity.md` is a required non-authoritative maintainer/operator mirror and is not installed. The full `shared/references/` tree is not installed, and there is no provider-specific semantic copy. This uses the existing install commands and transaction; it introduces no new install command or workflow.

The git-push marker now registers `check-git-push-gate-runner.py`, a minimal cached-import entry point for fixed siblings `hook_common.py` and `git_push_gate_preflight.py`, with policy `check-git-push-gate.py` loaded when required. Any load or delegation failure denies without raw detail. This changes the Codex command identity, so the next install requires the documented interactive trust review.

- **PreToolUse bugfix-discipline hook** (`check-bugfix-discipline.py`): catches the model about to make a code-mutating tool call (`Edit`/`Write`/`NotebookEdit`/`apply_patch`) in response to a bug-report or change-request signal (`fix`, `change`, `broken`, `не работает`, `исправь`, `пофикси`, traceback, `Error:`), without first invoking `/agents-bugfix` or otherwise capturing diagnostic data. It reads the PreToolUse envelope's `transcript_path`, checks the current turn for discipline signals, and emits a structured deny payload when the pre-fix gate was skipped. It skips subagent contexts (envelope `agent_id` present) and exempts writes to non-code artifact paths (`.reports/`, `.scratch/`, `.plans/`, `work-items/`, `docs/`), so a report/plan/doc write under a bug-vocabulary prompt is never falsely blocked (proven on a real transcript).
- **PreToolUse git-push publication-gate hook** (`check-git-push-gate.py`; registered on a `Bash` matcher): a technical target and leak-check backstop. Root receives genuine human review and consent for the specific publication before submitting the command; the hook does not reconstruct consent from chat history, special markers, stored bindings or a PR oracle. It qualifies one supported actual push and its command-scoped native Git pre-push callback. Git supplies the actual updates to that callback, which requires one fresh bounded, reaped, nonempty version-3 union of their commit/tree/blob graphs relative to content already disclosed to the same qualified receiver and a separate version-4 result covering newly disclosed actual update roots; the callback rechecks currentness around the scans. Ordinary clean and explicit security-reviewer-qualified outcomes keep their coverage, provenance, current used-authority and resource guarantees; failed or incomplete checks and target drift refuse. PR and ordinary pushes share this technical path. Human consent, revocation/no-push, PR scope and actual host/server restrictions remain separately binding; hook success proves neither human consent nor completed publication.
- The new `publication_review_policy.py` runtime module follows the existing universal-hook mirror/provider-tree installation path; it is not a second `RUNTIME_HELPERS` destination. It reuses the existing `linked_runtime_subroots.py` materialization and declared source-pack binding. Source, both source packs and installed components must provide the coherent ten-role closure, including receiver binding in `transfer_binding.py` and matcher transport in `publication_match_wire.py`, before qualified receiving. Runtime reviewed-policy data remains separate at `$HOME/.agents/publication/reviewed-exceptions.json`: only the trusted caller promotes an actual security-reviewer decision received by Root. Installing or rolling back code never provisions a grant, overwrites that policy or restores a revoked grant. Host-required hook trust remains the existing separate host step.

- **Stop passive-polling hook** (`check-passive-polling-stop.py`): catches the model about to end its turn by saying it is waiting for an async external source (bot/review/CI/job/notification/reply) without a relevant current-turn state check. It reads `last_assistant_message` from the Stop envelope, respects `stop_hook_active=true`, exempts user handoffs like `waiting for your response` / `жду твоего подтверждения`, supports the per-stop `[acknowledge-passive-stop]` override, and otherwise requires a relevant probe such as `date`, `Get-Date`, `gh pr view`, `gh run list`, `gh api`, `curl`, process/task output, or reading an output/log/task file. After preserving that decision, one stable staged `status.md` explicitly armed with the exact current `session_id` and `turn_id`, `Continuation intent: ready`, active state, and a nonempty `Next action` produces one `STOP-CONTINUITY-READY` continuation; missing, stale, ambiguous, or drifting intent allows Stop.
- **Work-item lifecycle.** No archival Stop adapter is installed or registered. The installed lifecycle owner moves and reconciles records; only physical archive placement makes a record terminal. Status and closure text supply required evidence but do not substitute for the move. For an already-`fixed` current flat bug whose parent remains active, use the installed owner's explicit-apply `archive-fixed-bug` command documented in [the operator contract](docs/work-item-execution-tracking.md#archive-an-already-fixed-flat-bug-under-an-active-or-archived-parent); installation of this source change does not itself grant apply authority.
- **PreToolUse machine-local-path hook** (`check-machine-local-path.py`; lives in the typed `agents/hooks/` (Claude) / `skills/lead/hooks/` (Codex) dir and imports `hook_common` from the sibling `scripts/`): a **warn-only AUDIT** hook that flags a machine-local absolute path (a concrete user home or workstation dev root; placeholders like `<you>`, `%USERPROFILE%`, `${CLAUDE_PROJECT_DIR}` are allowed) written into a non-`.scratch/` tracked file. It matches the edit's own `tool_input`, delivers the warning to the model as `hookSpecificOutput.additionalContext` JSON on standard output, and returns exit 0 on both a hit and a clean check. It never blocks (never exit 2) and fails open on any internal error.
- **PreToolUse no-trash-in-repo hook** (`check-no-trash-in-repo.py`; same typed `hooks/` dir, registered with a `Bash`/`PowerShell`-inclusive matcher so it sees the `git worktree add` command from either shell tool): a **warn-only AUDIT** hook — the stray-artifact guard (filename and install-marker retained for install continuity; a rename to `check-stray-artifact` is a tracked follow-up) — that warns on four things. It warns on every confidently parsed `git worktree add` except one add whose command ends with the exact `# orchestrarium:requested-isolation-worktree` marker required by the installed parallel-isolation protocol; missing, near-match, quoted, reused, or batch markers do not suppress the audit. `git worktree list/remove/prune`, `git add` (not `git worktree add`), `git` inside a quoted string, and non-git commands never warn; the parser is shell-aware (shlex tokenization, command-position tracking across `&&`/`;`/`|`/`(`, env-assignment-prefix and git-global-option skipping) and fails open on any tokenizer error. This replaced a name-based version that warned only on new dirs named `kosyaks`/`mistake-log` — useless, because those are the *user's* personal-process vocabulary, not names the *agent* (the actor a PreToolUse hook guards) ever creates, so it never fired; the real reported problem was the agent creating stray artifacts, chiefly unrequested worktrees, so the guard now keys on the OPERATION. (2) A **mangled Windows redirect target** — a drive-letter prefix carrying no path separator (`> r:Tempxbuild.log`), the signature of a shell eating the backslashes of `r:\Temp\x\build.log` and silently creating one file named after the whole mangled path while the command reports success; always a mistake, so this trigger is not gated on where the process is running. (3) A **build/log artifact redirected into the repository ROOT** (`> build.log`, `> probe.obj`) — a target with no directory component lands in the process working directory, which for a tool-run command is the repo root. (4) A **compiler invocation whose output lands in the repository root** — `ifx`/`ifort`/`icx`/`gfortran`/`cl`/`gcc` with at least one source operand and no output-directing flag, which is how a recorded cleanup of 54 untracked build artifacts (16 MB, 47 of them in two days) accumulated in a consuming repo's root. Triggers (3) and (4) fire only when the process CWD is CONFIRMED to be a repository root (`cwd/.git` exists — directory for a clone, file for a worktree/submodule) **and** the command contains no `cd`/`pushd`/`popd`; a directory change makes the destination undecidable, so the guard stays silent (running a tool from inside its own `.scratch/` output dir is the correct pattern, not a defect). Redirect destinations are judged from the RAW command text because posix tokenization eats backslashes — `> r:\Temp\x\build.log` and `> r:Tempxbuild.log` tokenize identically, and a legitimate `> .scratch\t\build.log` would otherwise collapse to a bare name and look root-destined. Deferred: the Claude `Agent` tool's `isolation: "worktree"` form. Dropped: outside-repo writes (allow-list FP-floods) and arbitrary in-repo trash (no reliable non-name signal) — note triggers (2)-(4) do NOT repeat that mistake: "writes outside the repo" is an OPEN set needing an unenumerable allow-list, whereas an artifact extension written to the ROOT is CLOSED on both axes (enumerable extensions, one destination directory), so no allow-list is required. Matches its own `tool_input`, and (like the sibling audit hooks above) delivers its warning to the MODEL as one line of `hookSpecificOutput.additionalContext` JSON on stdout with exit 0 — never a stderr-plus-exit-1 form, which was measured to reach nobody on either provider line — never blocks (never exit 2), and fails open on any tokenizer or internal error.
- **PreToolUse stale-relation-residue hook** (`check-stale-relation-residue.py`; same typed `hooks/` dir): a **warn-only AUDIT** hook — the structural backstop for architecture law C6 ("a superseding change leaves only the correct current state") — that flags an `Edit`/`Write` ADDING a stale-relation residue phrase (`deprecated alias`, `former alias`/`former name`, `(was X)`/`(formerly X)` parentheticals, `misregistered as`, arrow+alias, "is wrong, the correct is") into a LIVE-tree file. For diff/apply_patch payloads it scans ONLY added lines (erasing residue never warns). Exempt: provenance surfaces (`work-items/`, changelogs/release notes, `/archive/`+`/legacy/` trees, `.scratch/`, `.git/`) where recording a superseded relation IS the point. The stale-vs-live discriminator is review-bound. On a hit it emits `hookSpecificOutput.additionalContext` JSON on standard output and returns exit 0; a clean check and internal failure also return 0. It never blocks (never exit 2).
- **PreToolUse repository-orientation hook** (`check-repository-orientation.py`; same typed `hooks/` dir, registered on the full edit/shell matcher including `PowerShell`): a **warn-only AUDIT** hook that checks for exactly one assistant-authored `REPOSITORY ORIENTATION:` record before risky repository mutation or repository-local run/build/test actions. It validates `scope`, `status`, `workflow`, `protected`, `evidence`, a `path:line` citation, non-conflict status, and scope ancestry; skips discovery-only commands, local artifact writes, and subagent envelopes; and adds a stronger path-segment warning for `archive`, `deprecated`, `superseded`, or `frozen` unless the record states the matching non-live status plus explicit user-approved historical scope. It never scans repository prose or infers canon from deprecation words. One or both findings are combined into one `hookSpecificOutput.additionalContext` JSON object on standard output; hit, clean, and internal-error paths return 0, and the audit never blocks (never exit 2).
- **Claude-only PreToolUse mcp-momentum hook** (`check-mcp-momentum.py`; registered on the exact `Grep|Bash|PowerShell|shell_command|exec_command` matcher): a consumer of the shared [MCP continuity policy](shared/references/mcp-continuity.md). It recognizes native `Grep`; shell-shaped inputs using default-recursive `rg`/`ag`/`ack` or explicit-recursive `grep`; source scopes, source selectors, symbol patterns, and `rg --files`; and it stays silent only when every explicit scope resolves from the raw envelope `cwd` to `work-items/`, `.reports/`, `.plans/`, or `.scratch/` at the nearest repository root. A matching segment at any other depth is not exempt, and mixed source/exempt scopes still fire. Claude installs a provider-specific adapter in `agents/scripts/`: `mcpMode: auto` and subagents remain advisory, while root `mcpMode: force` denies every qualifying search with `[MCP-FORCE-1]`, independent of home MCP configuration. Exact `[approve-mcp-fallback:v1]` in the bounded host-projected `user`-role record allows one recovery turn; assistant/tool injection cannot mint it, but this projection is not authenticated authorization and a forged host-shaped user record can satisfy it. Unresolved modes allow with a stable diagnostic. Every qualifying advisory is the same generic runtime-discovery checkpoint; configured names are neither read nor printed. Named tools in documentation are non-normative examples and never selection logic; internal errors fail open.
- **Codex PreToolUse parallel/MCP reminder** (`check-parallel-mcp-momentum.py`; registered on the supported local-tool matcher): a soft root-only reminder that fires only when both effective `delegationMode` and `parallelMode` are `auto` or `force`. It tells the Lead to dispatch compatible ready independent lanes without waiting for running lanes, refill released capacity, and pass each lane the approved project context. It keeps leaves non-spawning, asks for small contexts and compact returns, and reminds the Lead to settle owned processes and disposable artifacts while preserving user or uncertain state. It does not decide independence, spawn, schedule, block, count tokens, or set fan-out; leaf, manual, unresolved, malformed, and internal-error paths are silent exit 0.
- **PreToolUse typed-routing hook** (`check-typed-routing.py`; **Claude-only**, same typed `agents/hooks/` dir, registered on the `Agent` subagent-dispatch matcher): a **warn-only AUDIT** hook that nudges when the orchestrator dispatches the built-in catch-all `subagent_type: general-purpose` for work that looks like typed specialist work (an implementation/review/design/security/performance/toolchain signal in the dispatch prompt), so the routing smell surfaces at the dispatch decision — the one moment it is observable. It skips subagent contexts (`agent_id`), keys on the Phase-0-captured dispatch shape (`tool_name` `Agent`, `tool_input.subagent_type`) and is INERT if that shape is absent (a mismatch makes it fire nothing, never a false block). A nudge is delivered as `hookSpecificOutput.additionalContext` JSON on standard output; hit, clean, and internal-error paths return 0, and it never blocks (never exit 2). It has no Codex mirror — Codex CLI exposes no analogous subagent-dispatch tool, so the Codex pack's hook count is unchanged.
- **SessionStart MCP-usage reminder** (`mcp-usage-reminder.py`): informational context injection at startup/resume/compaction. It does not block, but it makes MCP/tool-discovery a visible checkpoint for codebase, architecture, API/docs, search, browser, debugger, profiler, and repository-understanding tasks; under `mcpMode: force`, relevant MCP use remains a standing instruction.
- **SessionStart delegation-posture reminder** (`agents-mode-reminder.py`): informational context injection at startup/resume/compaction. It reads the effective `delegationMode` from a self-contained first-match walk of the documented `.agents-mode.yaml` read-order and, ONLY when that mode is `force` or `auto`, emits an imperative directive telling the main conversation to adopt the `$lead` orchestration role in-session and route non-trivial tasks to the matching specialist role (spawned via the Agent tool on Claude; activated as a skill on Codex), and maintain `work-items/` recovery state; it is SILENT on `manual` and on the no-file/unresolved state (fail-safe). Because the shipped default is now `auto`, a default install surfaces the auto delegation directive automatically, without an `/agents-init-project` run. It exists because `delegationMode` is pack governance the host never parses on its own — without it the main conversation never sees `force` and never applies it. Generic and fail-open (any error emits nothing and exits 0).
- **SessionStart scratch-valuables watchdog** (`check-scratch-valuables.py`): informational context at startup/resume/compaction. It does not delete, move or modify repository data. A bounded directory walk and read-only Git probes identify non-empty, non-junk content absent from the current object database; age ranks candidates, with an age-based fallback when Git cannot be used. Git hashing bypasses clean filters and enables long Windows paths only for that command. Temporary stdin transport files are privately created and settled outside the target repository. A quiet or partial scan is not permission to dispose of scratch: existing blobs may be unreferenced, and required logs may be excluded from this advisory. The existing owned-tree lifecycle proof separately checks independent retained custody before its selected disposition. See [source hygiene](shared/references/repository-source-hygiene.md#scratch-independent-recovery). Errors or unavailable advisory checks never become a global work gate.
- **UserPromptSubmit turn-anchor reminder** (`turn-anchor-reminder.py`): informational context injection at the START OF EVERY TURN, not just SessionStart/compaction. It re-anchors two turn-boundary postures ("a passed slice is not completion, keep going until blocked" and "delegate at the first decision point via `$lead`") because their failure moment is the turn boundary itself, which a once-per-session reminder cannot reach once a long turn's own momentum takes over (measured in-session: ~100 consecutive successful tool calls with the reminder still in context, never consulted). It also appends the current bounded `session_id` and `turn_id` for selective lifecycle-owner arming; it never writes or arms status itself. Deliberately short — this text is paid for on every turn, so detail stays in the SessionStart reminders and the spine. Always emits; fail-open (never exit 2, which would erase the user's prompt per the hooks reference).

**The production installers auto-register all retained entries by default** (thirteen for Claude Code, including the Claude-only `check-typed-routing` audit, and twelve for Codex CLI, including the Codex-only parallel/MCP reminder) in both `--global` and `--target <project>` modes via an idempotent JSON merge that preserves all your other settings and hooks. Upgrade removes the exact owned Codex search-audit registration, preserves custom siblings and metadata, and reclaims only its hash-matching retired file after synchronization and health verification:

- Claude Code installer merges the hook entry into `~/.claude/settings.json` (`--global`) or `<project>/.claude/settings.json` (`--target`).
- Codex CLI installer merges the hook entry into `~/.codex/hooks.json` (`--global`) or `<project>/.codex/hooks.json` (`--target`).
- Compatible non-Codex/Claude wrappers can use `scripts/install-hypothesis-hook.py --platform generic` to emit the provider-neutral exec-form JSON entry; runtimes with a different native schema should adapt from the installed universal hook/helper payload rather than forking the hook logic.

Opt out at install time with:

- `bash scripts/install-claude.sh --global --no-hypothesis-hook` (or `-NoHypothesisHook` on PowerShell)
- `bash scripts/install-codex.sh --global --no-hypothesis-hook` (or `-NoHypothesisHook` on PowerShell)
- Set `ORCHESTRARIUM_NO_HYPOTHESIS_HOOK=1` in the environment before running any installer

(The flag and env-var names retain the legacy "hypothesis-hook" prefix for back-compat with operators who already scripted them; the hook itself is now the bugfix-discipline guard.)

To remove already-installed hook entries without uninstalling the pack:

```bash
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-git-push-gate --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --script-marker check-git-push-gate --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-machine-local-path --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --script-marker check-machine-local-path --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-no-trash-in-repo --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --script-marker check-no-trash-in-repo --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-repository-orientation --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --script-marker check-repository-orientation --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-mcp-momentum --script-path "" --remove
# check-typed-routing is Claude-only (no Codex mirror):
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --script-marker check-typed-routing --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --hook-event Stop --script-marker check-passive-polling-stop --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --hook-event Stop --script-marker check-passive-polling-stop --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --hook-event SessionStart --script-marker mcp-usage-reminder --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --hook-event SessionStart --script-marker mcp-usage-reminder --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --hook-event SessionStart --script-marker agents-mode-reminder --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --hook-event SessionStart --script-marker agents-mode-reminder --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --hook-event SessionStart --script-marker check-scratch-valuables --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --hook-event SessionStart --script-marker check-scratch-valuables --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.claude/settings.json --platform claude --hook-event UserPromptSubmit --script-marker turn-anchor-reminder --script-path "" --remove
python scripts/install-hypothesis-hook.py --target ~/.codex/hooks.json --platform codex --hook-event UserPromptSubmit --script-marker turn-anchor-reminder --script-path "" --remove
```

Entries are identified independently by script marker: `check-bugfix-discipline`, `check-git-push-gate`, `check-machine-local-path`, `check-no-trash-in-repo`, `check-stale-relation-residue`, `check-repository-orientation`, and (Claude-only) `check-mcp-momentum` + `check-typed-routing` for `PreToolUse`, `check-passive-polling-stop` for `Stop`, `mcp-usage-reminder` + `agents-mode-reminder` + `check-scratch-valuables` for `SessionStart`, and `turn-anchor-reminder` for `UserPromptSubmit`. Re-running the installer is idempotent: it finds each entry by marker and updates it in place rather than appending duplicates. **Scope of preservation:** the merge preserves every part of the file outside our entries — your other hooks and top-level user keys (env, attribution, permissions, enabledPlugins, model, theme) survive. **Scope of overwrite:** the merge does NOT preserve hand-edits inside our entries' `command`/`args` fields; reinstall normalizes matched entries back to canonical form. To preserve manual overrides, pass `--no-hypothesis-hook` (PowerShell: `-NoHypothesisHook`) on every future install or set `ORCHESTRARIUM_NO_HYPOTHESIS_HOOK=1`; the opt-out does not block `--remove`.

**Per-event overrides (no install change).** For a non-bug code edit whose user message happens to contain a bug-trigger word (e.g. "fix this typo" — really a docs edit), put `[skip-bugfix-discipline]` in your assistant message acknowledging the override; the PreToolUse guard pulls back for the next turn only. For an approved publication, only genuine USER content supplies `[approve-publication]` authority. The owner receives the actually reviewed exact operation and its original association, then requalifies later state; neutral steering does not require another approval. A directly explicit reviewed user scope needs no independent packet/question, while structured replies retain actual Q/A. Every attempt still needs a new complete graph scan; index labels, fulfillment, revocation or unresolved effects cannot become standing permission. For a legitimate Stop handoff that uses waiting language, include `[acknowledge-passive-stop]` in that final assistant message; the passive-polling Stop guard pulls back for that stop only. Status or closure text never moves a work-item: use the installed lifecycle owner for terminalization and reconciliation.

**Codex-specific note: manual trust is registration-identity based.** Codex stores trust by declaration position: registration source path, event, matcher-group index, and handler index. It separately compares the normalized definition hash, which includes the matcher, handler type, and command. A new position or changed definition is untrusted until you start `codex` interactively and choose **Trust all and continue** for the affected entries; editing Python source behind an unchanged registered command does not by itself change that identity. Installer verification may report `PENDING_MANUAL_TRUST` only for complete identities created or replaced by that transaction, while pre-existing untrusted or modified identities fail closed. After the interactive step, run the explicit `--target ... --platform codex --codex-trust-mode require` health command shown above; `--verify-fires` alone does not prove trust. Claude Code does not require this step.

The installer preserves untouched positions: same-slot replacement, append, and trailing removal work normally. If a mixed group requires moving an untouched handler, installation stops with E_CODEX_HOOK_SLOT_SHIFT and rolls back its changes rather than silently invalidating trust. If you choose to migrate the group, separate its declarations and review changed trust in Codex before retrying. The installer never transfers trust.

**Cross-platform hook command shape.** The only supported hook runtime registers the absolute interpreter reported by `sys.executable` followed by the absolute `.py` target path. The same direct-Python target resolution is used on Windows and POSIX; only the provider schema differs (Claude Code uses `command` plus `args`, while Codex stores one shell-form command string). Windows Codex commands keep existing simple-path bytes unchanged. Unicode/spaced paths quote the tail after a bare path prefix; quoting the entire executable would be a string expression in PowerShell. Local drive paths are exercised under cmd, Windows PowerShell and PowerShell 7; UNC execution still requires a suitable host/share qualification. Changed registrations retain the native trust-review requirement; the installer does not grant trust. Retained `.sh` files are manual launchers for non-hook commands only.

When both packs are installed, keep shared project policies aligned across both files. The repository's dev overlays, `AGENTS.md` and `CLAUDE.md`, are for maintaining this monorepo and are not copied into target projects by the install scripts.

Coordination Model candidate: [design and qualification holds](docs/codex-coordination-model.md). The candidate is not activated and does not provision dependencies.

Managed adapters supply actual assigned-role provenance and consume `--user-approved-launch` locally before `--`; it is only the caller projection of genuine exact-attempt Max approval. Supported Astra Medium, High and Extra high require no separate model-choice agreement within authorized scope and spending bounds. Optional `--astra-task-authorization-json` retains existing genuine task-scope evidence when applicable; caller-checked scope, restrictions, revocation and limits remain binding, and that evidence never authorizes Max. `provider_prompt.launch` and the native selector share the pure `model_routing/launch_policy.py` rule. A complete selected logical package includes that nested module, including relocated transports; a FILE link on R/P does not move its companion namespace to the referent directory. Missing/broken mandatory support fails truthfully before effects. Prefer completing the qualified package; declared same-owner Assistance with all canonical rule, scope, genuine permission where needed, resources and readback guarantees may be selected by Root without a new ordinary permission loop. There is no catch-and-allow, raw-flag authority or automatic retry. Roleless direct-user compatibility does not permit managed callers to omit their assigned profession.

## Codex global-backed project instructions

Codex project installation reuses the full native global policy only when the
selected global file contains the exact current managed Orche block. The full
rules are not shortened. The installer checks CODEX_HOME (or the normal global
Codex home), gives a nonempty AGENTS.override.md precedence over AGENTS.md,
and keeps complete project instructions when that source is missing, unreadable,
ambiguous, or different. Explicit CODEX_HOME reuse requires an absolute path;
relative or literal-tilde values conservatively keep the full project policy.
Only ASCII-whitespace-only candidates are skipped for reuse; other whitespace
ambiguity conservatively keeps the complete local policy. A global installation always keeps the complete policy.
This is an Orche installer decision based on the qualified Codex native loader,
not a promise that other clients load the same files.


Windows default discovery reads the OS Profile Known Folder used by the pinned
native client, not HOME/USERPROFILE overrides. POSIX reuse admits an absolute
HOME; unavailable default-home evidence keeps the full project policy. This does
not change the existing installer's global target selection. The lookup is read-only.

The project then contains a short managed dependency notice and preserves user
instructions outside that block. To keep an independently portable project,
use `python install.py --clients codex --standalone-instructions` with the same
project target options. Reapplying without that flag may reuse a matching global
policy again. This option does not change other clients or remove the global file.
Preview reports the selected layout without writing either instruction file.
It reports a regular project AGENTS.override.md next to the managed AGENTS.md
because [Codex 0.177.4 selects that override first](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/core/src/agents_md.rs#L356-L370),
even when empty. The installer leaves the override unchanged. This advisory
does not measure the settings or instruction chain of a running session.

Start a new Codex session after changing the instruction layout: existing sessions
may hold an earlier global snapshot. A different machine, CODEX_HOME, or removed
global installation requires reinstallation with --standalone-instructions.
Global uninstall warns about that dependency; it neither scans arbitrary projects
nor silently rewrites them. The uninstall ownership receipt continues to protect
user additions and modified managed content. No global consumer registry is added.

The historical Codex 0.163.0 source inspection (not a current install pin) reads the first nonempty global candidate fully:
[codex-home instructions](https://github.com/openai/codex/blob/83086188ae0614bd882818ff1aa23f3194962012/codex-rs/codex-home/src/instructions/mod.rs).
Project document size limits are a separate mechanism. Source inspection and
isolated file-lifecycle tests do not establish live model compliance or measured
token savings. External worker framing remains self-contained where required.

## Codex native instruction ownership

The always-composed Codex `AGENTS.md` keeps the universal native-dispatch kernel. Detailed ordinary and named-mechanical procedures live in the already installed Lead `operating-model.md`; callers read its applicable named sections at the kernel's selection, submission, receiving and native configuration/install diagnostic triggers. This does not activate Lead or eagerly import the full operating-model. Resolve Source/project/global paths only within the already selected layout; a missing selected project procedure is not permission to use global content with project controls. Restore missing applicable content after handoff/compaction, reusing unchanged instructions actually present.

The existing Lead package/receipt update carries these sections for Codex and the common skill tree; they remain Codex-specific and do not alter Claude Agent or external dispatch. No installer mechanism, user-owned document handling, ordering or client limit changes. This reduces the eager payload but does not establish complete effective-budget coverage, runtime loading or post-compaction compliance; the standalone instruction-budget issue remains open.

## Bounded pre-SDK Claude removal

For Claude receipts without the independent-copy layout, `python scripts/install-claude.py --global --uninstall`
previews the exact currently selected receipt and objects. Review its file/control lists,
then repeat with `--apply --uninstall-selection <SHA256>` only for that selection.
Project mode uses the existing target option. Independent-copy receipts instead use
the ownership-driven removal described above and do not accept this selection token.
The token is current-state selection,
not historical root ownership; changing the receipt or selected objects invalidates it.
Newly created control files are recorded only from transaction creator witnesses.
Pre-existing or subsequently edited controls are not adopted: their presence preserves
the runtime and returns a partial result. Modified payload and unrecorded user files
remain; directories and the residual receipt are retained. Removal uses the existing
transaction, and a late failure restores its effects. Preview performs no target writes.
Global agents/skills/commands junctions use the existing linked-root authority.
The selection binds their current logical and physical identities and link chain;
retargeting invalidates the preview. Junctions and neighboring files remain untouched.
Project links, nested links, and shared Codex runtime removal remain outside this route.
An old receipt is not promoted into proof of historical physical ownership.
Receipted document blocks are removed through the shared configuration renderer;
bytes outside the markers are preserved exactly. Edited or ambiguous owned blocks
preserve the installation. An already absent block is a no-op, not document deletion.

Receipted linked documents bind their physical file and full link chain to the
preview, then use the existing scalar transaction owner. The link remains in
place. The qualified effect-bound backend owns platform admission; Windows, Linux,
macOS and mounted Windows filesystem receiving remain separate evidence. Earlier SDK
Linux tests do not by themselves qualify every lifecycle path in this merged source.

## Terms and Abbreviations

- `AGENTS.md`: agent governance file installed for Codex and materialized as a shared-governance module for example providers.
- `agent-run-ledger.*`: helper script family that initializes legacy work-item ledger files and appends validated `agent-runs.jsonl` events.
- `agents-mode`: Orche YAML overlay that records delegation, provider, consultant, parallelism, MCP, and workdir preferences.
- `agent-runs.jsonl`: JSONL execution ledger stored beside `status.md` for machine-readable work-item state.
- `check-work-items-state.*`: helper script family that checks every active work item under a repository root.
- `Claude Code`: Anthropic's Claude runtime and production provider line.
- `Codex`: OpenAI Codex runtime and production provider line.
- `DACL`: discretionary access-control list, the ordered Windows permissions controlling access to an object.
- `SACL`: system access-control list, including Windows auditing policy; not copied by the bounded tree-replacement policy.
- `externalProvider: auto`: production routing mode that stays on the Codex/Claude pair in shipped defaults.
- `evidence`: concrete verification data such as a command result, artifact path, review result, log summary, or observed output supporting a gate.
- `errno`: integer filesystem error-number field validated against Python's standard-library error-code map; only known nonzero values are reported.
- `global install`: install into a user-level provider runtime root such as `~/.codex/` or `~/.claude/`.
- `JSON`: JavaScript Object Notation; structured data format used here for machine-readable contract files.
- `JSONL`: JSON Lines; one JSON object per line, used here for append-only execution events.
- `ledger`: append-only record of agent runs, gates, artifacts, and evidence for a work item.
- `MCP`: Model Context Protocol; provider/runtime mechanism for tool and resource servers.
- `POSIX`: Portable Operating System Interface; here the Python `os.name == "posix"` host family, including Linux, macOS and Windows Subsystem for Linux.
- `power-mode`: historical init preset for hardest tasks where maximum useful result matters more than latency; starts from the `quality-first` provider-order profile.
- `runtime`: installed provider-facing files and directories read by the provider tool.
- `schema`: structured contract describing allowed keys, values, defaults, provider sets, and routing shapes.
- `stdin`: standard input stream used by CLIs and wrappers.
- `status.md`: human-readable recovery summary for the active work item.
- `winerror`: native Windows error code; the installer reports only an exact integer in the unsigned 32-bit range.

- `SDK`: Software Development Kit; optional provider integration helpers, not launch authority.
- `Host`: invoking orchestration session that retains authorization.
