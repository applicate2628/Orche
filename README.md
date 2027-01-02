# Orche

<img src="assets/branding/orche.png" alt="Little Orche, the small winged green mascot" width="160" height="152">

**Give your coding assistant a task and get a change you can review.**

Orche helps you assign independent tasks to different agents and have a second agent review the change. Keep the plan and the results with the task so you can pick up where you left off.

[Preview the install](INSTALL.md#quick-install)

For managed Windows review and resume, [fresh staged Codex profiles](INSTALL.md#fresh-staged-codex-profiles)
can load one shared entry and retrieve procedures as needed. This opt-in
source preview leaves existing and direct-client installations unchanged.
For an existing installation, [update just the Codex Lead](INSTALL.md#update-only-an-existing-codex-lead)
from its project root or select the global scope explicitly.

The Windows prepared bundle selects a permanent [runtime placement](scripts/distribution/README.md), separate from the provider profile.

## Feature status

**Available** ships through the setups that support it. **Preview** is opt-in or only verified for the documented scenarios. **Planned** is on the roadmap, not part of the current setup.

| What you can do | Status | In practice |
| --- | --- | --- |
| Plan and delegate work | **Available** | Split a change into independent tasks, give each agent a clear result to deliver, and bring the changes together. |
| Review changes independently | **Available** | Have a different agent check the change against the original request. Fix findings and recheck before calling it done. |
| Pick up an interrupted tracked task | **Available** | Continue from the saved plan, results and open checks instead of starting over. |
| Preview an install | **Available** | See what setup would change before applying it. |
| Check changes before pushing | **Available** | On integrations with Git publication checks enabled, inspect what would be sent. |
| Connect agents through software development kits (SDKs) | **Preview** | Selected Codex, Claude API and Copilot integrations are opt-in; some are verified only offline. See [supported scenarios and limits](docs/sdk-execution.md) before relying on an integration. |
| Move an in-progress task to another machine | **Planned** | The proposed handoff verifies that the previous session has stopped and that the saved work is ready for the new machine. See the [product roadmap](docs/orchestrarium-2.0-plan.md#6-safe-cross-host-continuation). |

## Platforms

| Platform | Installer status | Scope |
| --- | --- | --- |
| Windows | **Available** | Native installer. Optional agent integrations are qualified separately. |
| Linux | **Available** | Native installer on supported filesystems. |
| macOS | **Limited** | Installer backend is implemented; native verification covers selected scenarios, not the full release. |
| Windows Subsystem for Linux (WSL) | **Limited** | Selected installer scenarios on Windows-mounted drives have been verified. This does not extend to every filesystem or agent integration. |

See the [platform requirements](INSTALL.md#supported-filesystem-backends) and [verification by platform](docs/effect-bound-filesystem-owner.md#platform-contracts).

## Try it on a bug

> The export dialog forgets the last folder. Make it remember that folder when I reopen the dialog. Keep my other export settings unchanged.

Ask the reviewer to export a file to a new folder in a non-default format, then reopen the dialog. Both choices should still be there. A fix that remembers the folder but resets the format fails the review.

## Turn a discussion into a current account

> Use [`$knowledge-consolidation`](src.codex/skills/knowledge-consolidation/SKILL.md) to combine these notes. Keep the example that explained the result, update the calculation and its caption after the correction, and flag what remains undecided.

For a detailed explanation, follow with [`$scientific-exposition`](src.codex/skills/scientific-exposition/SKILL.md).

## Try it on a scientific argument

> Use [`$scientific-exposition`](src.codex/skills/scientific-exposition/SKILL.md) to turn a research report into two slides. Keep the evidence and the limitation that could change the conclusion visible together.

## Set up a client

| Client | Setup |
| --- | --- |
| Antigravity | [Native startup and design roles plugin preview](INSTALL.md#antigravity-native-startup) |
| Claude Code | [Install](INSTALL.md#claude-code-install-details) |
| Codex | [Install](INSTALL.md#codex-install-details) |

Orche keeps planning, implementation and review consistent across integrations. The tools you can use depend on the integration and how you sign in. Installing Orche does not authorize model use or spending.

[Mozilla Public License 2.0](LICENSE)
