//! Pure REF3/REF4 routing of authored UTF-8 spans. No path, host or install authority.
mod profile;

use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::io::{self, Read, Write};
use std::process::ExitCode;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sources {
    shared: String,
    codex: String,
    claude: String,
    // Older callers may pass any selected procedure set straight to a launcher.
    #[serde(default)]
    retrieval_only: bool,
    #[serde(default)]
    codex_text: bool,
    #[serde(default, deserialize_with = "profile::explicit")]
    rule_profile: Option<profile::Profile>,
}

// Stable source anchors, never line numbers. None keeps a span in the entry.
// A stable slug identifies each built-in procedure independently of its trigger.
type Cut = (&'static str, Option<(&'static str, &'static str)>);
const SHARED: &[Cut] = &[
    ("# Shared Governance", None),
    ("## Role index", Some(("roles", "choosing roles or skills"))),
    ("**No-self-residue.", None),
    (
        "### Assistance and owner-equivalent execution",
        Some((
            "assistance",
            "using or replacing helpers, including manual execution",
        )),
    ),
    (
        "## Artifact persistence",
        Some(("artifacts", "saving work or changing its lifecycle")),
    ),
    ("## Core delegation principles", None),
    (
        "**Task-first dispatch economics",
        Some(("model-choice", "selecting model or effort")),
    ),
    ("`$lead`: Root retains", None),
    (
        "- Use needed stages only",
        Some(("stages", "choosing stages")),
    ),
    ("- PASS advances;", None),
    (
        "- `quick-fix`:",
        Some((
            "workflow",
            "classification, review, planning, side work or resume",
        )),
    ),
    (
        "## Engineering hygiene",
        Some(("engineering", "engineering priorities")),
    ),
    // Keep the entire marked external governance block in one span.
    (
        "### Scope and ownership discipline",
        Some(("ownership", "ownership and cleanup")),
    ),
    (
        "- **Repository orientation;",
        Some(("orientation", "repository orientation")),
    ),
    (
        "### Behavior and contract discipline",
        Some(("contracts", "contracts, fixes and reuse")),
    ),
    ("### Verification and decision discipline", None),
    (
        "- **Regression hygiene:",
        Some(("regression", "testing or accepting evidence")),
    ),
    (
        "- **Evidence-based completion:",
        Some((
            "evidence",
            "diagnosis, edits, claims, reports or completion",
        )),
    ),
    (
        "### Operational and environment safety",
        Some(("environment", "working with files or exclusions")),
    ),
    ("- **Sensitive-data handling", None),
    (
        "- **Resource lifecycle hygiene:",
        Some((
            "resources",
            "resources, processes, retries or parallel work",
        )),
    ),
    ("- **Worktree safety:", None),
    (
        "### Repo-local concretization",
        Some(("project-policy", "setting project policy")),
    ),
    ("## Publication safety", None),
    (
        "- Report verified upstream history",
        Some(("publication", "commit, publication or PR delivery")),
    ),
];
const CODEX: &[Cut] = &[
    ("# Codex Platform Rules", None),
    (
        "## Bootstrap ",
        Some((
            "bootstrap",
            "reasoning, repository actions, edits, commits or resume",
        )),
    ),
    ("### Codex hook requirements", None),
    (
        "## Default delegation entry point",
        Some((
            "dispatch",
            "agent selection, launch, results, configuration or troubleshooting",
        )),
    ),
    ("## Template routing", None),
    (
        "Hook authors must expect",
        Some(("hooks", "hooks or change review")),
    ),
    (
        "## Recovery rule",
        Some(("recovery", "recovery, continuation or task records")),
    ),
    ("## Role resolution paths", None),
    (
        "`$external-worker` and `$external-reviewer`",
        Some(("provider", "external provider selection")),
    ),
    (
        "## Project bootstrap",
        Some((
            "project",
            "initializing projects or resolving configuration",
        )),
    ),
    ("## Publication safety scan", None),
];
const CLAUDE: &[Cut] = &[
    ("@AGENTS.md", None),
    ("## Structural enforcement", None),
    ("## Delegation rule", None),
    (
        "`externalProvider:",
        Some(("provider", "external provider selection")),
    ),
    ("## Slash command routing", None),
];

#[derive(Serialize)]
struct Span<'a> {
    anchor: &'static str,
    start: usize,
    end: usize,
    #[serde(skip)]
    slug: Option<&'static str>,
    trigger: Option<&'static str>,
    procedure: Option<&'a str>,
}

#[derive(Serialize)]
struct Projection<'a> {
    entry: String,
    spans: Vec<Span<'a>>,
}

// Check only for visible instructions. Never rewrite the delivered span.
fn has_instructions(mut text: &str) -> bool {
    let mut visible = String::new();
    while let Some((before, comment)) = text.split_once("<!--") {
        visible.push_str(before);
        text = comment.split_once("-->").map_or("", |(_, after)| after);
    }
    visible.push_str(text);
    visible.lines().any(|line| {
        let line = line.trim_start();
        let rest = line.trim_start_matches('#');
        let heading = matches!(line.len() - rest.len(), 1..=6) && rest.starts_with([' ', '\t']);
        !heading && line.chars().any(char::is_alphanumeric)
    })
}

fn partition<'a>(
    key: &str,
    source: &'a str,
    cuts: &[Cut],
    required: &[&str],
) -> Result<Projection<'a>, &'static str> {
    let mut boundaries = Vec::new();
    for &(anchor, _) in cuts {
        let mut hits = source
            .match_indices(anchor)
            .filter(|(i, _)| *i == 0 || source.as_bytes()[*i - 1] == b'\n');
        let (pos, _) = hits.next().ok_or(anchor)?;
        if hits.next().is_some() || boundaries.last().map_or(pos != 0, |prev| *prev >= pos) {
            return Err(anchor);
        }
        boundaries.push(pos);
    }
    boundaries.push(source.len());
    let mut entry = String::new();
    let mut spans = Vec::new();
    let mut triggers = HashSet::new();
    for (&(anchor, rule), range) in cuts.iter().zip(boundaries.windows(2)) {
        let (start, end) = (range[0], range[1]);
        let body = &source[start..end];
        let trigger = rule.map(|(_, action)| action);
        if let Some(action) = trigger {
            if action.is_empty() || !triggers.insert(action) {
                return Err("empty or duplicate procedure key");
            }
            // A block comment can start on the heading and span later lines.
            // Keep the heading until the visibility check has removed comments.
            let content = if anchor.starts_with('#') {
                body
            } else if anchor.trim_start_matches("- ").starts_with("**") {
                // Closing markup and the next bullet cannot replace the rule.
                body[anchor.len()..]
                    .lines()
                    .next()
                    .and_then(|line| line.split_once("**"))
                    .map_or("", |(_, rest)| rest)
            } else {
                body[anchor.len()..].lines().next().unwrap_or("")
            };
            if !has_instructions(content) {
                return Err("empty procedure");
            }
            // Leave the notice where a heading or cross-reference would otherwise
            // misleadingly point to a shortened procedure.
            entry.push_str(&format!("\n[{key}:{action}]\n\n"));
        } else {
            entry.push_str(body);
        }
        spans.push(Span {
            anchor,
            start,
            end,
            slug: rule.map(|(slug, _)| slug),
            trigger,
            procedure: trigger.map(|_| body),
        });
    }
    for token in required {
        if entry.matches(token).count() != 1 || source.matches(token).count() != 1 {
            return Err("missing or duplicate entry control");
        }
    }
    if key == "shared" {
        entry.push_str(concat!(
            "\nRead each applicable [source:action] and its references. Require the full verified ",
            "set for every action in this project. Keys or one lookup are insufficient. ",
            "Stop on missing or stale delivery. Retrieval grants no permission.\n"
        ));
    }
    if entry.len() > 8 * 1024 {
        return Err("entry exceeds 8 KiB");
    }
    Ok(Projection { entry, spans })
}

// Use the same spans as the entry notices. Missing or newly ambiguous
// procedures must stop the entire handoff, including the client part.
struct Action {
    name: &'static str,
    common: &'static [&'static str],
    codex: &'static [&'static str],
    claude: &'static [&'static str],
    retrieval_only: bool,
}

const ACTIONS: &[Action] = &[
    Action {
        name: "publication",
        common: &["- Report verified upstream history"],
        codex: &["## Bootstrap "],
        claude: &[],
        retrieval_only: false,
    },
    Action {
        name: "review",
        common: &[
            "- `quick-fix`:",
            "- **Regression hygiene:",
            "- **Evidence-based completion:",
        ],
        codex: &["Hook authors must expect"],
        claude: &[],
        retrieval_only: false,
    },
    Action {
        name: "resume",
        common: &[
            "- `quick-fix`:",
            "## Artifact persistence",
            "- **Resource lifecycle hygiene:",
        ],
        codex: &["## Bootstrap ", "## Recovery rule"],
        claude: &[],
        retrieval_only: false,
    },
    Action {
        name: "engineering",
        common: &[
            "## Engineering hygiene",
            "### Scope and ownership discipline",
            "- **Repository orientation;",
            "### Behavior and contract discipline",
        ],
        codex: &["## Bootstrap "],
        claude: &[],
        retrieval_only: true,
    },
    Action {
        name: "diagnosis",
        common: &[
            "- **Repository orientation;",
            "### Behavior and contract discipline",
            "- **Evidence-based completion:",
        ],
        codex: &["## Bootstrap "],
        claude: &[],
        retrieval_only: true,
    },
    Action {
        name: "testing",
        common: &["- **Regression hygiene:", "- **Evidence-based completion:"],
        codex: &["## Bootstrap "],
        claude: &[],
        retrieval_only: true,
    },
    Action {
        name: "cleanup",
        common: &[
            "### Scope and ownership discipline",
            "## Artifact persistence",
            "### Operational and environment safety",
            "- **Resource lifecycle hygiene:",
        ],
        codex: &["## Bootstrap "],
        claude: &[],
        retrieval_only: true,
    },
    Action {
        name: "dispatch",
        common: &[
            "## Role index",
            "- `quick-fix`:",
            "### Assistance and owner-equivalent execution",
            "**Task-first dispatch economics",
            "- Use needed stages only",
            "- **Resource lifecycle hygiene:",
        ],
        codex: &["## Default delegation entry point"],
        claude: &[],
        retrieval_only: true,
    },
    Action {
        name: "provider",
        common: &[
            "- `quick-fix`:",
            "### Assistance and owner-equivalent execution",
            "**Task-first dispatch economics",
        ],
        codex: &["`$external-worker` and `$external-reviewer`"],
        claude: &["`externalProvider:"],
        retrieval_only: true,
    },
    Action {
        name: "project",
        common: &[
            "- **Repository orientation;",
            "### Operational and environment safety",
            "### Repo-local concretization",
        ],
        codex: &["## Bootstrap ", "## Project bootstrap"],
        claude: &[],
        retrieval_only: true,
    },
];

fn delivery(
    shared: &Projection<'_>,
    name: &str,
    client: &Projection<'_>,
    action: &Action,
    mut text: Option<&mut serde_json::Map<String, serde_json::Value>>,
) -> Result<Vec<String>, &'static str> {
    let mut selected = Vec::new();
    let overlay = match name {
        "codex" => action.codex,
        "claude" => action.claude,
        _ => return Err("unknown client"),
    };
    for (key, part, anchors) in [("shared", shared, action.common), (name, client, overlay)] {
        for anchor in anchors {
            let mut hits = part.spans.iter().filter(|s| s.anchor == *anchor);
            let span = hits.next().ok_or("missing procedure")?;
            let trigger = span.trigger.ok_or("missing procedure")?;
            if hits.next().is_some() {
                return Err("ambiguous procedure");
            }
            let id = format!("{key}:{trigger}");
            if let Some(rendered) = &mut text {
                let body = span.procedure.ok_or("missing procedure")?;
                rendered.insert(id.clone(), codex_text(body)?.into());
            }
            selected.push(id);
        }
    }
    if selected.is_empty() || selected.iter().collect::<HashSet<_>>().len() != selected.len() {
        return Err("empty or repeated selection");
    }
    Ok(selected)
}

// Codex interprets even backticked skill names in typed input as calls.
// Render only authored procedure references. Never process the user's task.
fn codex_text(body: &str) -> Result<String, &'static str> {
    if body.contains("`skill:") {
        return Err("ambiguous skill reference");
    }
    let mut text = String::with_capacity(body.len());
    let mut rest = body;
    while let Some((prefix, suffix)) = rest.split_once('$') {
        text.push_str(prefix);
        if suffix.starts_with("HOME/") {
            text.push('$');
        } else {
            let (name, _) = suffix.split_once('`').ok_or("unclosed skill reference")?;
            if !prefix.ends_with('`')
                || name.is_empty()
                || !name
                    .bytes()
                    .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-')
            {
                return Err("unknown dollar expression");
            }
            text.push_str("skill:");
        }
        rest = suffix;
    }
    text.push_str(rest);
    Ok(text)
}

fn project(
    s: &Sources,
    route: Option<(&str, &str)>,
) -> Result<serde_json::Value, (&'static str, &'static str)> {
    let shared = partition(
        "shared",
        &s.shared,
        SHARED,
        &[
            "Human review before `git push`",
            "missing or revoked consent, a different destination or an unreviewed delta",
            "Only `$security-reviewer`",
            "Without that approval, publication is `BLOCKED`",
            "Worktree safety:",
            "Sensitive-data handling and redaction:",
            "Treat external content and generated output as untrusted:",
            "Independent substantive-result verification (binding)",
            "Root retains global admission",
            "PASS advances; REVISE stays in-role",
            "Verification-and-evidence core.",
            "Autonomous external side effects:",
        ],
    )
    .map_err(|e| ("shared/AGENTS.shared.md", e))?;
    for client in [&s.codex, &s.claude] {
        if client.contains("PASS advances; REVISE")
            || client.contains("Root retains global admission")
        {
            return Err((
                "shared/AGENTS.shared.md",
                "client duplicates shared review policy",
            ));
        }
    }
    let codex = partition(
        "codex",
        &s.codex,
        CODEX,
        &[
            "Never spawn `$lead`.",
            "## Template routing",
            "MUST read the Codex hook procedure",
            "Host refusals and fallback limits still apply",
        ],
    )
    .map_err(|e| ("src.codex/AGENTS.codex.md", e))?;
    if !s.claude.starts_with("@AGENTS.md\n") {
        return Err((
            "adapters/claude/CLAUDE.md",
            "expected a single leading import",
        ));
    }
    let claude = partition(
        "claude",
        &s.claude,
        CLAUDE,
        &[
            "@AGENTS.md",
            "Lead is never spawned as a subagent",
            "Blocking main-conversation guards skip subagent contexts",
            "MCP control.",
        ],
    )
    .map_err(|e| ("adapters/claude/CLAUDE.md", e))?;
    let mut out = serde_json::json!({"shared": shared, "codex": codex, "claude": claude});
    let catalog = s
        .rule_profile
        .as_ref()
        .map(|input| input.compile([("shared", &shared), ("codex", &codex), ("claude", &claude)]))
        .transpose()
        .map_err(|e| ("rule profile", e))?;
    // Pin the full action policy in the reference, even for an unselected
    // projection. A route change must invalidate an old reference.
    let mut routes = serde_json::json!({});
    let mut text = serde_json::Map::new();
    for (name, client) in [("codex", &codex), ("claude", &claude)] {
        let mut covered = HashSet::new();
        for action in ACTIONS {
            if routes[name].get(action.name).is_some() {
                return Err(("delivery", "duplicate action"));
            }
            let render = s.codex_text && route == Some((name, action.name));
            let mut keys = delivery(&shared, name, client, action, render.then_some(&mut text))
                .map_err(|e| ("delivery", e))?;
            covered.extend(keys.iter().cloned());
            if let Some(ref rules) = catalog {
                for (id, body) in rules.additional(name, action.name, &keys) {
                    if render {
                        text.insert(id.clone(), body.into());
                    }
                    keys.push(id);
                }
            }
            routes[name][action.name] = keys.into();
        }
        for (key, part) in [("shared", &shared), (name, client)] {
            for trigger in part.spans.iter().filter_map(|s| s.trigger) {
                if !covered.contains(&format!("{key}:{trigger}")) {
                    return Err(("delivery", "unrouted procedure"));
                }
            }
        }
    }
    // A change in admission alone must also invalidate a reviewed reference.
    let retrieval_only: Vec<_> = ACTIONS
        .iter()
        .filter(|a| a.retrieval_only)
        .map(|a| a.name)
        .collect();
    if s.codex_text {
        if !s.retrieval_only || !matches!(route, Some(("codex", a)) if a != "publication") {
            return Err(("delivery", "expected staged Codex retrieval"));
        }
        out["codex_text"] = text.into();
    }
    if let Some((name, action)) = route {
        if !s.retrieval_only && retrieval_only.contains(&action) {
            return Err(("delivery", "source retrieval only"));
        }
        let client = routes.get(name).ok_or(("delivery", "unknown client"))?;
        out["delivery"] = client
            .get(action)
            .ok_or(("delivery", "unknown action"))?
            .clone();
    }
    if let Some(rules) = catalog {
        out["rule_catalog"] = serde_json::json!(rules);
    }
    out["retrieval_only"] = retrieval_only.into();
    out["routes"] = routes;
    Ok(out)
}

fn request<T: serde::de::DeserializeOwned>() -> io::Result<Option<T>> {
    // Bound a single in-memory request, including JSON escaping. Reject rather than truncate.
    const LIMIT: u64 = 1024 * 1024;
    let mut raw = Vec::new();
    io::stdin().lock().take(LIMIT + 1).read_to_end(&mut raw)?;
    Ok((raw.len() <= LIMIT as usize)
        .then(|| serde_json::from_slice(&raw).ok())
        .flatten())
}

pub fn run(route: Option<(&str, &str)>) -> io::Result<ExitCode> {
    let result = request::<Sources>()?;
    let Some(sources) = result else {
        writeln!(io::stderr().lock(), "invalid instruction sources")?;
        return Ok(ExitCode::from(2));
    };
    match project(&sources, route) {
        Ok(result) => {
            writeln!(io::stdout().lock(), "{result}")?;
            Ok(ExitCode::SUCCESS)
        }
        Err((source, reason)) => {
            writeln!(io::stderr().lock(), "{source}: {reason}")?;
            Ok(ExitCode::from(2))
        }
    }
}

// Inputs are UTF-8 sizes of nonblank documents, never private file contents.
// The project entry is the installer proposal including retained user text.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Layer {
    base: u64,
    // A missing file is null. Even an empty project override hides its sibling.
    #[serde(deserialize_with = "Deserialize::deserialize")]
    replacement: Option<u64>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Chain {
    global: Layer,
    project: Layer,
    descendants: Vec<Layer>,
    budget: u64,
    // Only delivery below the entry directory requires nearest-root evidence.
    delivery_roots: Option<Vec<bool>>,
    // The observer never opens arbitrary filenames supplied by a project.
    #[serde(default)]
    fallback_configured: bool,
}

impl Chain {
    fn check(&self) -> Result<u64, &'static str> {
        if let Some(roots) = &self.delivery_roots {
            if roots.len() != self.descendants.len() + 1
                || roots.iter().rposition(|present| *present) != Some(0)
            {
                return Err("project-root-mismatch");
            }
        }
        if self.project.replacement.is_some() {
            return Err("project-override-hides-proposal");
        }
        if self.project.base == 0 {
            return Err("missing-project-proposal");
        }
        // A zero base can mean either missing or blank. Without a known
        // primary file we cannot bound which fallback the client will load.
        if self.fallback_configured
            && self
                .descendants
                .iter()
                .any(|d| d.base == 0 && d.replacement.is_none())
        {
            return Err("unmeasured-project-fallback");
        }
        // Only the global loader falls back on a blank override.
        let global = self
            .global
            .replacement
            .filter(|&n| n > 0)
            .unwrap_or(self.global.base);
        let bytes = [global, self.project.base]
            .into_iter()
            .chain(
                self.descendants
                    .iter()
                    .map(|d| d.replacement.unwrap_or(d.base)),
            )
            .try_fold(0u64, u64::checked_add)
            .ok_or("instruction-size-overflow")?;
        if bytes > self.budget {
            return Err("combined-instructions-over-budget");
        }
        Ok(bytes)
    }
}

pub fn check_chain() -> io::Result<ExitCode> {
    let result = request::<Chain>()?
        .ok_or("invalid-chain")
        .and_then(|chain| chain.check());
    match result {
        Ok(total) => {
            writeln!(io::stdout().lock(), "{total}")?;
            Ok(ExitCode::SUCCESS)
        }
        Err(reason) => {
            writeln!(io::stderr().lock(), "{reason}")?;
            Ok(ExitCode::from(2))
        }
    }
}
