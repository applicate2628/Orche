# Client integration notes

The workflow is the same across clients. The tools each client provides can
differ. Permissions depend on how you authenticate and the scope you approve.
Installing a client pack does not authorize a model launch or spending.

The installer supports Antigravity native startup, Claude Code and Codex.
Loading instructions at startup does not establish SDK execution or full
lifecycle support. A reference to Kimi or Grok in the documentation is
not an execution-routing or credential grant.

## Codex CLI

When using Codex through a terminal, use the
[OpenAI Codex CLI](https://learn.chatgpt.com/docs/codex/cli#getting-started).
Its command is `codex`; its npm package is `@openai/codex`, not `codex`.
If more than one program has that command name, check which installation
your shell selects.

## Claude Code authentication

A native interactive Claude Code session and an automated worker are different
routes. The explicit Claude SDK worker route accepts direct Anthropic API
authentication or the supported Amazon Bedrock and Google Cloud Vertex AI
modes. Configuration is not proof of account access or consent to spend.
Consumer subscription credentials are not an authorized programmatic worker
route. Missing Claude credentials do not block a selected Codex route.

The separate legacy `invoke-claude-prompt.py` transport runs headless
`claude -p`. It applies the same programmatic authentication rule as the SDK
and refuses subscription-only use even with a legacy override. Conflicting
selections fail rather than choosing another route. It does not execute
`apiKeyHelper` or substitute for an unavailable SDK. See
[Anthropic's authentication guidance](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use).

## Antigravity native startup

The selected native session can receive shared governance through the installed
SessionStart hook and discover a separate Lead skill/rule. The common installer
preserves other clients and user customizations. This is not a wrapper around a
consumer subscription CLI, nor permission to start a provider. A narrow native pre-write advisory uses the shared machine-local-path AUDIT
classifier without granting permission or blocking execution. Remaining tool/lifecycle
hooks, subagent receiving and separately admitted SDK/API routes retain their
own implementation and qualification boundaries. See [installation scope](../INSTALL.md#antigravity-native-startup).

## Terms and Abbreviations

- SDK: software development kit; transport capability does not imply host-install qualification.
- OAuth: delegated account authorization.
- CLI: command-line interface.
