//! Pure REF3/REF4 routing of authored UTF-8 spans. No path, host or install authority.
use serde::{Deserialize, Serialize};
use std::io::{self, Read, Write};
use std::process::ExitCode;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sources {
    shared: String,
    codex: String,
    claude: String,
}

// Stable source anchors, never line numbers. None keeps a span in the entry.
// The trigger is also the lookup key in this source's procedure inventory.
type Cut = (&'static str, Option<&'static str>);
const SHARED: &[Cut] = &[
    ("# Shared Governance", None),
    ("## Role index", Some("choosing roles or skills")),
    ("**No-self-residue.", None),
    (
        "### Assistance and owner-equivalent execution",
        Some("using or replacing helpers, including manual execution"),
    ),
    (
        "## Artifact persistence",
        Some("saving work or changing its lifecycle"),
    ),
    ("## Core delegation principles", None),
    (
        "**Task-first dispatch economics",
        Some("selecting model or effort"),
    ),
    ("`$lead`: Root retains", None),
    ("- Use needed stages only", Some("choosing stages")),
    ("- PASS advances;", None),
    (
        "- `quick-fix`:",
        Some("classification, review, planning, side work or resume"),
    ),
    (
        "## Engineering hygiene",
        Some("conflicts, repository work, reuse, design, fixes or cleanup"),
    ),
    ("### Verification and decision discipline", None),
    (
        "- **Regression hygiene:",
        Some("testing or accepting evidence"),
    ),
    (
        "- **Evidence-based completion:",
        Some("diagnosis, edits, claims, reports or completion"),
    ),
    (
        "### Operational and environment safety",
        Some("working with files or exclusions"),
    ),
    ("- **Sensitive-data handling", None),
    (
        "- **Resource lifecycle hygiene:",
        Some("resources, processes, retries or parallel work"),
    ),
    ("- **Worktree safety:", None),
    (
        "### Repo-local concretization",
        Some("setting project policy"),
    ),
    ("## Publication safety", None),
    (
        "- Report verified upstream history",
        Some("commit, publication or PR delivery"),
    ),
];
const CODEX: &[Cut] = &[
    ("# Codex Platform Rules", None),
    (
        "## Bootstrap ",
        Some("reasoning, repository actions, edits, commits or resume"),
    ),
    ("### Codex hook requirements", None),
    (
        "## Default delegation entry point",
        Some("agent selection, launch, results, configuration or troubleshooting"),
    ),
    ("## Template routing", None),
    ("Hook authors must expect", Some("hooks or change review")),
    (
        "## Recovery rule",
        Some("recovery, continuation or task records"),
    ),
    ("## Role resolution paths", None),
    (
        "`$external-worker` and `$external-reviewer`",
        Some("external provider selection"),
    ),
    (
        "## Project bootstrap",
        Some("initializing projects or resolving configuration"),
    ),
    ("## Publication safety scan", None),
];
const CLAUDE: &[Cut] = &[
    ("@AGENTS.md", None),
    ("## Structural enforcement", None),
    ("## Delegation rule", None),
    ("`externalProvider:", Some("external provider selection")),
    ("## Slash command routing", None),
];

#[derive(Serialize)]
struct Span<'a> {
    anchor: &'static str,
    start: usize,
    end: usize,
    trigger: Option<&'static str>,
    procedure: Option<&'a str>,
}

#[derive(Serialize)]
struct Projection<'a> {
    entry: String,
    spans: Vec<Span<'a>>,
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
    for (&(anchor, trigger), range) in cuts.iter().zip(boundaries.windows(2)) {
        let (start, end) = (range[0], range[1]);
        let body = &source[start..end];
        if let Some(action) = trigger {
            // A Markdown anchor can be only a prefix of the heading. Its
            // subtitle is not a substitute for the procedure below it.
            let content = if anchor.starts_with('#') {
                body.split_once('\n').map_or("", |(_, rest)| rest)
            } else {
                &body[anchor.len()..]
            };
            if content.trim().is_empty() {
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
            "\nRead each [source:action] and its references. For publication, review or resume use ",
            "validate-agents-spine.py --native-projection BINARY --project ROOT ",
            "--check-projection FILE --for-action CLIENT ACTION --deliver-action ",
            "(Codex adds --codex-home DIR --codex-cwd DIR). Keys or one --procedure are ",
            "insufficient. Stop unless the entire set is verified and delivered.\n"
        ));
    }
    if entry.len() > 8 * 1024 {
        return Err("entry exceeds 8 KiB");
    }
    Ok(Projection { entry, spans })
}

// Use the same spans as the entry notices. Missing or newly ambiguous
// procedures must stop the entire handoff, including the client part.
type Action = (
    &'static str,
    &'static [&'static str],
    &'static [&'static str],
);
const ACTIONS: &[Action] = &[
    (
        "publication",
        &["- Report verified upstream history"],
        &["## Bootstrap "],
    ),
    (
        "review",
        &[
            "- `quick-fix`:",
            "- **Regression hygiene:",
            "- **Evidence-based completion:",
        ],
        &["Hook authors must expect"],
    ),
    (
        "resume",
        &[
            "- `quick-fix`:",
            "## Artifact persistence",
            "- **Resource lifecycle hygiene:",
        ],
        &["## Bootstrap ", "## Recovery rule"],
    ),
];

fn delivery(
    shared: &Projection<'_>,
    client: &Projection<'_>,
    common: &[&str],
    overlay: &[&str],
) -> Result<Vec<String>, &'static str> {
    let mut selected = Vec::new();
    for (key, part, anchors) in [("shared", shared, common), ("codex", client, overlay)] {
        for anchor in anchors {
            let mut hits = part.spans.iter().filter(|s| s.anchor == *anchor);
            let trigger = hits
                .next()
                .and_then(|s| s.trigger)
                .ok_or("missing procedure")?;
            if hits.next().is_some() {
                return Err("ambiguous procedure");
            }
            selected.push(format!("{key}:{trigger}"));
        }
    }
    Ok(selected)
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
    // Pin the full action policy in the reference, even for an unselected
    // projection. A route change must invalidate an old reference.
    let mut routes = serde_json::json!({});
    for (name, client) in [("codex", &codex), ("claude", &claude)] {
        for &(action, common, overlay) in ACTIONS {
            let extra = if name == "codex" { overlay } else { &[] };
            routes[name][action] = delivery(&shared, client, common, extra)
                .map_err(|e| ("delivery", e))?
                .into();
        }
    }
    if let Some((name, action)) = route {
        let client = routes.get(name).ok_or(("delivery", "unknown client"))?;
        out["delivery"] = client
            .get(action)
            .ok_or(("delivery", "unknown action"))?
            .clone();
    }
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
