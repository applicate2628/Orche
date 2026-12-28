# Codex Pack Source

This directory contains the Codex-provider source tree inside the Orchestrarium monorepo.

It includes 18 manifest-driven native roles. Current factory defaults are Sol 6.2 High for implementation, Sol 6.2 Extra high for architecture/security, Terra 6.1 High for selected exploration/planning/QA/archival roles, Luna 6 Extra high for the two named mechanical roles. For the two scientific formulation roles, the Orche-managed policy default is the latest compatible Astra at High. Their native TOML model/effort fields and the bare default carrier are unbound: direct named invocations outside the Orche ordinary selector inherit the provider/parent controls and do not guarantee Astra, latest or High. Policy-managed dispatch resolves an explicit pair using the host observation in the Lead [native procedure](skills/lead/operating-model.md#native-astra-task-dependent-route), not a factory version or CLI cache. Exact task/role membership, current host capabilities and launch approvals still govern selection. Named mechanical roles admit High or Extra high only, with no decision authority or fallback; their exact caller-owned tools, root, patch and verification contracts remain binding. User configuration is preserved, not silently rewritten to replace retired choices.

Use it together with:

- [../docs/README.md](../docs/README.md) for the common branch-level docs surface
- [../shared/references/README.md](../shared/references/README.md) for the shared design core
- [../references-codex/README.md](../references-codex/README.md) for the Codex-side provider addendum

Source surface:

- `../shared/AGENTS.shared.md` + `AGENTS.codex.md` assemble the installed Codex `AGENTS.md`
- `agents/*.toml` are create-only native role payloads and `agents/orchestrarium-role-manifest.json` is source-only current-inventory and config-registration validation; hash-pinned recognized prior working or currently-disabled stock role payload upgrades are the only current-role exception, compatible user runtime settings and descriptions are preserved byte-for-byte under manifest v2, while incompatible owned profession instructions or logical names fail closed, and no installed receipt or general historical adoption, update, reclaim, or delete authority exists in 1.x apart from those upgrades and the exact frozen `luna_mechanical` migration
- `skills/<role>/SKILL.md` and `skills/<role>/agents/openai.yaml` define the role catalog
- `skills/lead/` carries operating-model notes, handoff contracts, and validation/publication-safety scripts
- `skills/consultant/` and `skills/second-opinion/` carry the advisory and explicit consultant routing surfaces
- `skills/external-brigade/` carries the bounded parallel external-helper orchestration surface
- `skills/design-panel/` carries the design-panel technique — independent multi-lane design generation on one pinned problem, converged through one mandatory synthesis; the generation-side analog of `skills/review-loop/`

Architecture decision: the installed Codex `AGENTS.md` is intentionally the compact universal minimum, not the place for the full role catalog or long runtime manuals. Keep the universal entrypoint thin and put detailed role contracts in `skills/<role>/SKILL.md`, shared methodology in `../shared/references/`, and Codex-specific addenda in `../references-codex/`. The source `agents/*.toml` files are policy-resolved native role payloads created only when their targets are absent, except for hash-pinned recognized prior working or currently-disabled stock role payload upgrades; compatible user runtime settings and descriptions are preserved byte-for-byte under manifest v2, while incompatible owned profession instructions or logical names fail closed. Manifest mappings are appended to valid config text without reserializing unrelated bytes; exact mappings no-op and collisions fail. An absent config receives `multi_agent_v2 = true` plus all mappings, and only the exact frozen `luna_mechanical` state may otherwise be migrated away. Codex and Claude compose the same complete canonical `lead` payload before either host publishes it. This mirrors the Claude-side pattern where `CLAUDE.md` stays short and `.claude/agents/*.md` carries the detailed role files.

Keep `SKILL.md` frontmatter `description:` values compact because Codex loads them as startup metadata before any one skill body is selected. Put detailed trigger logic, scope, and gate rules in the body of the skill instead; `skills/lead/scripts/validate-skill-pack.*` enforces the Codex metadata budget.

This subtree is the Codex runtime source owned by the monorepo. Shared governance and shared references stay one level up; only the provider-specific runtime source lives here.

## Terms and Abbreviations

- `AGENTS.md`: Codex governance entrypoint assembled from shared and Codex-specific source files.
- `Codex`: OpenAI Codex runtime and production provider line.
- `frontmatter`: YAML metadata block at the top of a skill or agent file.
- `runtime`: installed provider-facing files used by Codex outside the source tree.
- `SKILL.md`: Codex skill entrypoint containing role instructions, scope, artifact, and gate rules.
- `startup metadata`: compact metadata Codex reads before loading a specific skill body.
