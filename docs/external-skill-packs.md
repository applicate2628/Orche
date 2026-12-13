# Optional skill packs

This catalogue helps you choose an external skill for a specific task. It is not part of the Orche installation or an input to its resolver. A listing does not install or enable a pack, run its setup, grant permissions, or require an account or a paid service.

Start with the project's own instructions and one skill that covers the task. Add a second method only for a separate unmet need. Open the upstream package for other skills when the task warrants them; the entries below are recommendations, not an allowlist. If your client cannot find a selected skill, say which one is missing and continue using verified project guidance where possible. Do not silently swap in a similarly named skill.

## Qt and desktop UI

- [Qt AI Skills](https://github.com/TheQtCompanyRnD/agent-skills): use [qt-cmake-project](https://github.com/TheQtCompanyRnD/agent-skills/blob/main/skills/qt-cmake-project/SKILL.md) for a Qt 6 application built with CMake, not for qmake projects; use [qt-ui-design](https://github.com/TheQtCompanyRnD/agent-skills/blob/main/skills/qt-ui-design/SKILL.md) for layout and interaction guidance; use [qt-cpp-review](https://github.com/TheQtCompanyRnD/agent-skills/blob/main/skills/qt-cpp-review/SKILL.md) for read-only review of Qt 6 C++ code. Check the actual application state and build. Apply QML-specific guidance only to QML. If a project provides a local Widgets `design-advisor`, it owns project-specific conventions.

## Go

- [Go: Production Engineering](https://chatgpt.com/plugins/plugins_6a92c6b7e7948191ab7802aa05afc6f7), from [Go Skills](https://github.com/ashwingopalsamy/golangskills.com): choose `go-language-engineering` for local code or `go-project-and-api-design` for an exported API. Select the verification skill when the change needs a new observable check.
- [Go: Distributed Systems](https://chatgpt.com/plugins/plugins_6a931917afc48191a2ce571d737eb104), from the same publisher: use `go-distributed-coordination` for cross-process ownership and failover, or `go-message-processing` for replay and acknowledgement. Do not bring distributed coordination into an ordinary in-process change.

## Rust and Cargo

- [Apollo GraphQL Agent Skills](https://github.com/apollographql/skills): use [rust-best-practices](https://github.com/apollographql/skills/blob/main/skills/rust-best-practices/SKILL.md) for ownership, buffers, error handling, and focused testing. Read the relevant chapter rather than applying the whole pack.
- [Rust Skills](https://github.com/po4yka/rust-skills): use [cargo-workflows](https://github.com/po4yka/rust-skills/blob/main/skills/cargo-workflows/SKILL.md) for workspace, lockfile, or offline build questions. Use the [Cargo Book](https://doc.rust-lang.org/cargo/commands/cargo-vendor.html) for authoritative vendoring semantics.

## Build and packaging

- [Awesome GitHub Copilot](https://github.com/github/awesome-copilot): use its [vcpkg skill](https://awesome-copilot.github.com/skill/vcpkg/) for overlays, triplets, and manifest setup. Before changing a port, check the [vcpkg Maintainer Guide](https://learn.microsoft.com/en-us/vcpkg/contributing/maintainer-guide).
- For CMake target installation, export, and downstream consumption, use [Kitware's Importing and Exporting Guide](https://cmake.org/cmake/help/latest/guide/importing-exporting/index.html). For Autotools ports, prefer the documented [vcpkg helper](https://learn.microsoft.com/en-us/vcpkg/maintainers/functions/vcpkg_configure_make). These are primary references, not skill installations.

## Product and interface design

- [Intuitive Software Design](https://github.com/ArcanEdge-AI/intuitive-software-design): use its task walkthrough for navigation, task completion, and recovery. Verify the applicable interaction state; visual polish does not prove the behavior.
- [Impeccable](https://github.com/pbakaus/impeccable): use one visual critique or finishing pass. A pack carrying another copy of the skill does not need to run alongside it.
- [Balise Skills](https://github.com/mrstev3n/balise-skills): use `balise-ux-writing` for labels, error messages, and instructions. Check the copy in the actual screen and state.
- [Superdesign](https://github.com/superdesigndev/superdesign-skill) (reference only): use the public examples to compare distinct visual directions. Leave the CLI and hosted service out of this workflow. A web prototype does not verify behavior in a running native application.

## Architecture and implementation

- [Agent Skills](https://github.com/addyosmani/agent-skills): use [incremental-implementation](https://github.com/addyosmani/agent-skills/blob/main/skills/incremental-implementation/SKILL.md) to finish one working slice before widening a change. Use the separate interface-design or test-first skill only when the task calls for it.
- [Matt Pocock Skills](https://github.com/mattpocock/skills): use `improve-codebase-architecture` for an independent look at costly module boundaries and testability. Treat suggestions as proposals; do not let the pack's issue or triage workflow become a second owner.
- [Ponytail](https://github.com/DietrichGebert/ponytail): use for a focused simplification pass. Remove layers that do not serve the contract, not necessary verification or safeguards.
- If your host offers Software Architect, pick one architecture skill for options, boundaries, or an architecture decision record. Do not run a second workflow controller just because another pack has a similar name.

## Testing and review

- [Superpowers](https://github.com/obra/superpowers): use a focused skill for systematic debugging, test-first work, or review. Reuse the project's existing steps instead of running a second process in parallel.
- [Trail of Bits Skills](https://github.com/trailofbits/skills): use [property-based-testing](https://github.com/trailofbits/skills/blob/main/plugins/property-based-testing/skills/property-based-testing/SKILL.md) for an invariant that should hold across many inputs, such as identical results across text chunk boundaries. Prefer refining an existing check or enumerating a small domain where sufficient.
- [CARBON Core](https://github.com/jarbon/carbon-lite) (plugin ID: `carbon-lite`): use a focused behavioral or accessibility check for the actual task, including keyboard and recovery where relevant. Do not infer success from a screenshot or run the separate MCP service just to read the method.

## Diagrams, scientific documents, and MCP

- Use the official [Mermaid documentation](https://mermaid.js.org/intro/) or [KaTeX supported functions](https://katex.org/docs/supported) when the issue is diagram syntax or formula rendering. Check the rendered artifact; these tools do not establish technical correctness of the content.
- For MCP integration, start with the [Model Context Protocol specification](https://modelcontextprotocol.io/specification). Neither a reference nor a registry entry connects to a server or authorizes a tool call. The project controls MCP selection and approval separately.

Before adopting an unfamiliar pack, check the publisher, requested permissions, executable hooks, and any network calls. Verify that it adds a distinct capability rather than another copy of an existing skill. The project's rules and acceptance evidence remain authoritative.
