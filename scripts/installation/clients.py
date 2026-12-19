"""Qualified host integrations, not a registry of SDK model vendors.

One lifecycle owner serves all entries. Adding a model-provider adapter does not
qualify its host installation, configuration editing or hook transport.
"""
from pathlib import PurePosixPath


# Independent apply effects settled, but at least one instruction document was held.
INSTALL_PARTIAL_EXIT = 10
ANTIGRAVITY_ROLE_PLUGIN = "orchestrarium-roles"


CLIENTS = {
    "codex": {
        "id": "codex", "label": "Codex", "primary": True,
        "canonical_runtime": ".agents/skills/lead", "transport_runtime": ".agents/skills/lead",
        "source_root": "src.codex", "references_root": "references-codex",
        "roots": (".codex", ".agents"), "provider_root": ".codex",
        "payload_roots": (".agents/skills", ".agents/contracts", ".codex/agents",
                          ".codex/contracts", ".codex/orchestrarium-runtime"),
        "documents": {"global": {".codex/AGENTS.md": "codex"},
                      "project": {"AGENTS.md": "codex"}},
        "mode_file": {"global": ".codex/.agents-mode.yaml", "project": ".agents/.agents-mode.yaml"},
        "registration": ".codex/hooks.json", "hook_format": "shell",
        "native_config": ".codex/config.toml", "default_agent_key": None,
        "feature_defaults": {"multi_agent_v2": True},
        "legacy_shared_roots": ((".codex/skills", ".agents/skills"),),
    },
    "claude": {
        "id": "claude", "label": "Claude Code", "primary": False,
        "canonical_runtime": ".claude/skills/lead", "transport_runtime": ".claude/agents",
        "source_root": "adapters/claude", "references_root": "adapters/claude/references",
        "roots": (".claude",), "provider_root": ".claude",
        "payload_roots": (".claude/skills", ".claude/agents", ".claude/commands", ".claude/contracts"),
        "documents": {"global": {".claude/CLAUDE.md": "claude", ".claude/AGENTS.md": "shared"},
                      "project": {".claude/CLAUDE.md": "claude", ".claude/AGENTS.md": "shared"}},
        "mode_file": {"global": ".claude/.agents-mode.yaml", "project": ".claude/.agents-mode.yaml"},
        "registration": ".claude/settings.json", "hook_format": "exec",
        "native_config": None, "default_agent_key": "agent", "feature_defaults": {},
        "legacy_shared_roots": ((".claude/skills", ".agents/skills"),),
    },
    "antigravity": {
        "id": "antigravity", "label": "Antigravity", "command": "agy", "primary": False,
        "canonical_runtime": ".agents/orchestrarium-antigravity/runtime",
        "transport_runtime": ".agents/orchestrarium-antigravity/runtime",
        "source_root": "adapters/antigravity", "references_root": "shared/references",
        "roots": (".agents", ".gemini"), "provider_root": ".agents/orchestrarium-antigravity",
        "scope_prefixes": {"project": ".agents/orchestrarium-antigravity/",
                           "global": ".gemini/config/orchestrarium-antigravity/"},
        "projection_configs": {"project": (".agents/hooks.json", ".agents/skills.json", ".agents/rules.json"),
                               "global": (".gemini/config/hooks.json", ".gemini/config/skills.json", ".gemini/config/rules.json")},
        "payload_roots": (".agents/orchestrarium-antigravity", ".gemini/config/orchestrarium-antigravity"),
        "documents": {"global": {}, "project": {}},
        "mode_file": {"global": ".gemini/config/orchestrarium-antigravity/.agents-mode.yaml",
                      "project": ".agents/orchestrarium-antigravity/.agents-mode.yaml"},
        "registration": ".agents/hooks.json", "hook_format": "named-command",
        "native_config": None, "default_agent_key": None, "feature_defaults": {},
        "legacy_shared_roots": (),
    },
}


def antigravity_role_plugin_root(scope: str) -> PurePosixPath:
    base = PurePosixPath(CLIENTS["antigravity"]["scope_prefixes"][scope]).parent
    return base / "plugins" / ANTIGRAVITY_ROLE_PLUGIN


def get_client(name: str) -> dict:
    try:
        return CLIENTS[name]
    except (KeyError, TypeError) as exc:
        raise ValueError("No qualified host-install adapter: " + str(name)) from exc
