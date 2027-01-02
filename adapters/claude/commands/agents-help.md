# Claude Code Pack Help

Display a comprehensive overview of the skill-pack for the user.

## Steps

1. **Read the installed owners.** Read `.claude/CLAUDE.md` for the Claude delta, sibling `AGENTS.md` for shared governance and the role index, and `.claude/agents/team-templates/*.json` for template routing. Project policies may precede the managed block in `.claude/CLAUDE.md`.

2. **Display the following sections in order:**

### Inline role-skills (curated, adopted in THIS conversation)

Exactly five roles can be adopted inline instead of dispatched — no fresh context, no isolation/independence claim, current conversation context is preserved. Everything else remains Agent-tool-only.

| Skill | Purpose | Agent disposition |
| --- | --- | --- |
| `/lead` | Adopt the Lead orchestration role in-session | host-selected main agent / inline role; only stale subagent dispatch is fail-closed — never spawned |
| `/product-manager` | Quick intake/scope framing when priority is unclear | dual — also `subagent_type: product-manager`; a formal cross-initiative roadmap decision, or admitting work that will gate other work, still routes to the subagent |
| `/analyst` | Trivial, bounded factual repository read | dual — also `subagent_type: analyst` |
| `/architect` | Quick-fix/fast-lane seam or blast-radius decision | dual — also `subagent_type: architect` |
| `/planner` | Upgrade a fast-lane inline plan into phased, AC-id'd form | dual — also `subagent_type: planner` |

### Slash commands

| Command | Purpose |
| --- | --- |
| `/agents-help` | This overview |
| `/agents-external-brigade` | Launch a bounded parallel set of external helpers |
| `/agents-review-loop` | Autonomous parallel-review-loop: 2 verdict angles + 1 scout converge on one fix-design artifact |
| `/agents-review` | Full repo-impact review from current changes or a specified target (analyst → QA → reviewer) |
| `/agents-bugfix` | Fix a bug (analyst → implementer → QA) |
| `/agents-test` | Write or verify tests for specified code |
| `/agents-research` | Investigate a question (analyst → architect) |
| `/agents-design` | Research/design under the selected route; Planner only when planning is admitted |
| `/agents-design-panel` | Design panel: N≥2 independently-framed design lanes + mandatory Lead synthesis (generation-side analog of `/agents-review-loop`) |
| `/agents-security` | Security review (security-engineer → security-reviewer) |
| `/agents-second-opinion` | Get a second opinion via consultant (Codex; preserves routing prefs) |
| `/agents-implement` | Execute an approved plan phase by phase |
| `/agents-perf` | Fix a performance issue (performance-engineer → implementer → QA → performance-reviewer) |
| `/agents-refactor` | Safe refactoring with blast-radius analysis |
| `/agents-resume` | Resume an interrupted agent chain from saved state |
| `/agents-qa-session` | Interactive testing: you direct, QA agent investigates |
| `/agents-init-project` | Configure project policies and review or update `.claude/.agents-mode.yaml` interactively |
| `/agents-policies` | View or update a specific policy (`/agents-policies testing tdd`) |
| `/agents-check-policies` | Audit codebase compliance with configured policies |
| `/agents-validate` | Structural integrity check of the skill-pack |
| `/agents-status` | Project dashboard: active chains, policies, pack summary; flags reserved `$product-manager` admissions |
| `/agents-check-safety` | Run a manual staged or range diagnostic; push authorization uses the gate's own fresh canonical sibling scan |

### Decision tree

Show the compact selection order from `.claude/CLAUDE.md`, applying shared admission rules from `AGENTS.md`.

### Templates

Show the installed team-template JSON inventory with each template's description, `when`, `requiresLead`, chain, and required roles.

For a user-specified task, present the relevant existing template descriptions and `when` criteria first, using the supplied intended output, scope and independent review objective. If material facts are unclear, state what is missing instead of selecting a template or role. For each relevant template, show the applicable or potentially relevant `roles` entries by `agentType` and `stage`: a row with `required: true` is required for that stage; a row with a nonempty `whenNeeded` and no `required: true` is conditional, with its stated trigger. Report conflicting or incomplete row-level metadata as unknown rather than guessing. Keep `requiredRoles` as an aggregate list; never use it to mark every occurrence of a profession required. Preserve distinct stage/purpose entries for the same profession without counting it twice in the roster. This informational view does not establish availability, select or authorize a route, dispatch work, or replace the existing role and review contracts.

### Roles by team

Read the installed `AGENTS.md` role index and list its roles grouped by the teams defined there. Derive the count from the distinct role identities in that index; do not count common skills or repeated mentions as additional roles.

### Quick examples

Show 3-4 natural language examples of how to invoke agents:
- "fix the null check in parser.ts" → quick-fix
- "investigate why the cache hit rate dropped" → research
- "build a new export feature for reports" → full-delivery
- "$external-worker implement this approved phase through Codex CLI" → direct invocation
- "$external-reviewer audit this change through Codex CLI" → direct invocation
- "/agents-external-brigade run two external-reviewer lanes plus one explicit Kimi read-only nonauthorizing review lane with independent verification" → direct invocation
- "$consultant what do you think about this approach?" → direct invocation

### Project policies

If `## Project policies` section exists in CLAUDE.md, show current policies. If not, say: "No project policies configured. Run `/agents-init-project` to set up policies and review `.claude/.agents-mode.yaml`."

## Rules

- Keep output concise — this is a quick reference, not documentation.
- Read only `.claude/CLAUDE.md`, sibling `AGENTS.md`, and `.claude/agents/team-templates/*.json`.
- Do not modify any files.
