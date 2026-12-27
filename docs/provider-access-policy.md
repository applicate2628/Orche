# Provider access: subscription or API?

**Checked: 2026-11-18.** Choose the billing route first, then the role. **Lead** coordinates; **external worker** is called by another agent or orchestrator. A provider's native subagent is not an external worker.

**Supported** means officially documented, subject to the applicable terms. **Restricted** means a stated restriction applies. **Unclear** means this exact arrangement is not settled. These are access findings, not adapter readiness or spending permission.

## 1. Subscription / personal plan

| Provider and official connection | Lead | External worker | Practical boundary |
|---|---|---|---|
| **Codex** — local SDK / app-server, own ChatGPT account | Supported | Supported | User-owned workflow; no account sharing or limit bypass. API is recommended for automation, not universally required. [SDK][codex-sdk] · [Auth][codex-auth] · [Terms][openai-terms] |
| **GitHub Copilot** — official Copilot SDK with an authorized user identity | Supported as an application runtime; native editor Lead is separate | Supported on behalf of the authorized user | GitHub supports local sign-in and app OAuth. Usage is charged to the selected user's Copilot plan; entitlement, organization policy, and rate limits still apply. [Authentication][copilot-auth] · [OAuth][copilot-oauth] · [Billing][copilot-billing] |
| **Claude** — unchanged Claude Code, own subscription login | Supported | Not generally established; see conditions | Native subagents are supported. Hosting the unchanged client with the user's own sign-in has explicit conditions; third-party subscription credential intermediation is restricted without separate Anthropic approval. [Conditions][claude-legal] · [SDK exception][claude-sdk] |
| **Antigravity** — native app/CLI or official ACP editor connection, personal login | Supported in documented use | Unclear for external SDK/ACP orchestration; consumer CLI wrapper restricted | Direct scripts/CI and ACP editors are documented. They do not settle every external orchestrator arrangement. [FAQ][agy-faq] · [ACP][agy-acp] · [Terms §6][agy-terms] |
| **Kimi Code** — official client or supported coding tool, membership | Supported for interactive coding | Depends on actual use; one-off cross-agent delegation not expressly classified | Agent-driven requests are not automatically forbidden. Non-interactive batches/pipelines are restricted; no universal human-presence or approval-click threshold is defined. [Guidelines][kimi-guidelines] · [Codex][kimi-codex] · [Hermes][kimi-hermes] |
| **Grok Build** — official CLI / ACP, eligible subscription entitlement | Supported | Supported | Scripts, automation and orchestration apps are explicitly documented. Preserve account entitlement and limits. [Announcement][grok-build] · [Current guide][grok-headless] · [Terms][grok-terms] |
| **MiniMax Code** — official CLI signed in to M Plan | Supported for individual interactive coding | Headless review and SDK orchestration are documented; coverage of another agent launching a review under the signed-in subscription is not explicit | Supported tools share the same quota. Eligible overflow can consume Credits according to account settings. [CLI and SDK][minimax-code] · [M Plan FAQ][minimax-plan] |
| **Muse Code** — native CLI, eligible personal subscription | Supported in documented native use | Unclear for external SDK use of the subscription | Interactive and headless CLI operation are documented; authentication guidance directs scripts and CI to API keys. The subscription credential stays within Muse Code and its allowance. [CLI][muse-code] · [Headless][muse-extending] · [Subscriptions][muse-subscriptions] · [Terms §3.2][muse-terms] |

## 2. API / cloud developer access

**This is a separate access and billing route, not permission to reuse consumer subscription credentials.** A key issued by Kimi Code membership still belongs in the subscription table.

| Provider and connection | Lead | External worker | Practical boundary |
|---|---|---|---|
| **Codex** — official SDK / app-server with API key | Supported | Supported | Programmatic agent access under the applicable API account and terms. [SDK][codex-sdk] · [Auth][codex-auth] |
| **GitHub Copilot SDK BYOK** — selected model-provider endpoint and API key | Supported as an application runtime; native editor Lead is separate | Supported subject to the model provider's terms | BYOK (bring your own key) bypasses Copilot authentication and uses the selected model provider's billing and limits. It is not a second way to spend a Copilot subscription. Keep the two routes explicit and never fall back between them. [BYOK][copilot-byok] |
| **Claude** — official Agent SDK with supported API/cloud auth | Supported | Supported | Commercial Terms and the selected cloud/account permissions apply. [SDK][claude-sdk] · [Commercial Terms][claude-commercial] |
| **Antigravity** — official SDK with Gemini API key or eligible Google Cloud auth | Supported | Supported | Uses the selected API/cloud entitlement and service terms, not assumed personal-plan quota. [SDK][agy-sdk] · [Auth][agy-auth] · [Terms scope][agy-terms] |
| **Kimi Platform** — platform-issued key, separate API billing | Documented; contractual check incomplete | Documented; contractual check incomplete | Model API for your own agent loop, not a built-in agent runtime. Developer integration is documented; the applicable platform agreement has not been fully verified in this audit. [Quickstart][kimi-platform] · [Product distinction][kimi-comparison] |
| **Grok API** — API key, separate API account/billing | Supported | Supported | Model API for your own agent loop. API agreement explicitly covers integrations into your products/services. [Developer terms §1.1][grok-api-terms] · [API guide][grok-api] |
| **MiniMax model API** — standard pay-as-you-go key | Model API for your own agent loop | Same API for an application-owned worker | Standard API usage is billed separately from M Plan. MiniMax recommends pay-as-you-go for production; the keys are not interchangeable. [Model API][minimax-api] · [Billing][minimax-plan] |
| **Muse Code SDK / Meta Model API** — eligible API account or documented cloud credentials | Supported | Supported for permitted integrations | The official SDK drives Muse Code sessions; the direct Model API serves your own agent loop. Use separate API billing or supported Google Cloud/Azure billing, not subscription quota. [SDK][muse-sdk] · [Auth and billing][muse-auth] · [Terms §§1, 10][muse-terms] |

## Important distinctions

- **GitHub Copilot (checked 2026-11-19):** the personal subscription and BYOK are separate. GitHub also documents a distinct Copilot direct API-token mode and organization-attributed access; a personal subscription alone does not establish those entitlements. Personal use is governed by the applicable GitHub AI and API terms; business and enterprise contract routes can differ. Do not share credentials or bypass rate limits. [Authentication][copilot-auth] · [Product terms][copilot-terms] · [API terms][copilot-api-terms] · [Organization access][copilot-org]
- **AGY Lead → Codex worker:** assess the recipient under Codex's route. This is neither a native AGY subagent nor a wrapper consuming AGY subscription quota. Both providers' applicable terms still apply; this example does not prove Orchestrarium readiness.
- **Claude:** the unchanged-client hosting exception is not blanket permission to collect tokens or offer a third-party Claude.ai login. Consumer automation restrictions retain expressly permitted exceptions. [Conditions][claude-legal] · [Consumer Terms §3(7)][claude-consumer]
- **AGY:** broad Terms §6/FAQ wording is in tension with the explicit ACP editor guide. Documented product support is not a legal amendment inferred here. Python SDK inclusion in Individual plans does not resolve external consumer-quota orchestration. ACP partner-model availability also varies by client. [Terms][agy-terms] · [ACP][agy-acp] · [Plans][agy-pricing]
- **Kimi:** assess the workflow, not the label “worker”. Interactive coding through other agent tools is documented; unattended batch pipelines are a different use. Overseas and mainland terms differ. [Guidelines][kimi-guidelines] · [Overseas Terms §2][kimi-terms]
- **MiniMax (checked 2026-12-28):** The official Python SDK drives `mcode exec`; embedding it does not switch billing to the direct model API. Orche's [offline ACP adapter](sdk-execution.md#minimax-code-acp-addition) targets `mcode acp`, not the Python SDK. Neither the adapter nor this access map confirms live routing or account entitlement.
- **Muse Code (checked 2026-12-25):** Same-user subscription access to the native CLI and official headless operation are documented separately. This does not settle a third-party desktop app driving that signed-in harness via the SDK: [issue #167][muse-sdk-subscription] has no published answer as of this check. Do not extract, share or reuse subscription credentials outside the official Muse Code host, or route through an unauthorized standalone aggregator. The [auth guide][muse-auth] specifies API keys for CI. API and authorized cloud integrations have their own billing and eligibility. Subscription accounts default to Contributor Services; never submit private code or other confidential, sensitive or personal information there. Verify the applicable account setting and data-use authority before sending project content. Account, model, age and jurisdiction eligibility remain binding; Russia is restricted under the current [geographic policy][muse-geo], and geographic controls must not be bypassed. [Subscriptions][muse-subscriptions] · [Terms §§1, 3.2–3.3, 6, 10][muse-terms]

**Muse in Orche: planned only.** The provider is not selectable for SDK setup or dispatch. To qualify protocol compatibility without a model call, use the [official Python preview SDK][muse-python] with a separately installed `muse serve` host. Record the selected SDK and binary versions, the server version and `schema.fingerprint` reported by [initialization][muse-handshake], and a clean host shutdown. No session or model turn is needed for that check. A successful handshake does not establish subscription billing or access to any model.

The [SDK plan](sdk-execution.md#approved-roleaccess-acceptance-scope) owns implementation scope. Its selected routes are project choices, not universal provider bans. Recheck the relevant row when the account, region, contract, billing or use changes. This is a dated source reference, not account-specific legal advice.

**Terms checked:** OpenAI consumer terms effective 2026-01-01; Anthropic consumer 2025-10-08 and commercial 2025-06-17; Google universal terms US version 2026-07-30 plus AGY additional terms; Kimi overseas 2026-11-05; xAI consumer/API terms updated 2026-10-27; Meta Model API terms updated 2026-12-02 and geographic policy updated 2026-12-17 (Muse only, checked 2026-12-25). Regional and separately signed agreements may differ. [Google universal terms][google-terms] · [xAI AUP][grok-aup]

**Abbreviations:** SDK = software development kit; ACP = Agent Client Protocol; CLI = command-line interface; API = application programming interface.

[codex-sdk]: https://learn.chatgpt.com/docs/codex-sdk
[codex-auth]: https://learn.chatgpt.com/docs/auth
[openai-terms]: https://openai.com/policies/terms-of-use/
[claude-legal]: https://code.claude.com/docs/en/legal-and-compliance
[claude-sdk]: https://code.claude.com/docs/en/agent-sdk/overview
[claude-consumer]: https://www.anthropic.com/legal/consumer-terms
[claude-commercial]: https://www.anthropic.com/legal/commercial-terms
[google-terms]: https://policies.google.com/terms
[agy-terms]: https://antigravity.google/terms/
[agy-faq]: https://antigravity.google/docs/faq/
[agy-acp]: https://antigravity.google/docs/ide/extensions/acp/
[agy-pricing]: https://antigravity.google/pricing/
[agy-auth]: https://antigravity.google/docs/install/
[agy-sdk]: https://antigravity.google/docs/sdk/overview/
[kimi-guidelines]: https://www.kimi.com/code/docs/en/kimi-code/community-guidelines.html
[kimi-terms]: https://www.kimi.ai/user/agreement/modelUse?version=v2
[kimi-codex]: https://www.kimi.com/code/docs/en/third-party-tools/codex.html
[kimi-hermes]: https://www.kimi.com/code/docs/en/third-party-tools/hermes.html
[kimi-platform]: https://platform.kimi.ai/docs/get-your-api-key
[kimi-comparison]: https://www.kimi.com/code/docs/en/#platform-comparison
[grok-build]: https://x.ai/news/grok-build-cli
[grok-headless]: https://docs.x.ai/build/cli/headless-scripting
[grok-terms]: https://x.ai/legal/terms-of-service
[grok-aup]: https://x.ai/legal/acceptable-use-policy
[grok-api-terms]: https://x.ai/legal/terms-of-service-enterprise
[grok-api]: https://docs.x.ai/docs/overview
[copilot-auth]: https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/authenticate
[copilot-oauth]: https://docs.github.com/en/copilot/how-tos/copilot-sdk/setup/github-oauth
[copilot-billing]: https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing
[copilot-byok]: https://docs.github.com/en/copilot/how-tos/copilot-sdk/auth/byok
[copilot-terms]: https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#github-copilot
[copilot-api-terms]: https://docs.github.com/en/site-policy/github-terms/github-terms-of-service#h-api-terms
[copilot-org]: https://docs.github.com/en/enterprise-cloud@latest/copilot/how-tos/administer-copilot/manage-for-organization/manage-app-copilot-access
[minimax-code]: https://github.com/MiniMax-AI/minimax-code
[minimax-plan]: https://platform.minimax.io/docs/m-plan/faq
[minimax-api]: https://platform.minimax.io/docs/guides/text-generation
[muse-code]: https://dev.meta.ai/docs/muse-code
[muse-extending]: https://dev.meta.ai/docs/muse-code/extending
[muse-auth]: https://dev.meta.ai/docs/muse-code/auth
[muse-subscriptions]: https://dev.meta.ai/docs/muse-code/subscriptions
[muse-terms]: https://dev.meta.ai/legal/terms-of-service
[muse-geo]: https://dev.meta.ai/legal/geographic-use-policy
[muse-sdk]: https://github.com/meta-models/muse-code-sdk
[muse-sdk-subscription]: https://github.com/meta-models/muse-code-sdk/issues/167
[muse-python]: https://pypi.org/project/muse-code-sdk/1.5.5/
[muse-handshake]: https://meta-models.github.io/muse-code-sdk/next/guides/quickstart/#2-check-who-answered
