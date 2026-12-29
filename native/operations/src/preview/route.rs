//! Compare the selected instructions to the invocation without exporting either.
//! Ignore caller rationale and unrelated settings. This is never a dispatch ticket.
use crate::preview::object;
use crate::preview::read_only_requirements;
use serde::de::{MapAccess, Visitor};
use serde::{Deserialize, Deserializer};
use serde_json::{Value, json};
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Resolution {
    schema_version: u32,
    status: String,
    // Only a denial can carry a failure ID or a configuration diagnostic.
    // A resolved invocation may omit these fields or report JSON null.
    #[serde(default, rename = "stableId")]
    _stable_id: (),
    #[serde(default, rename = "configurationDiagnostic")]
    _configuration_diagnostic: (),
    selection_currentness: String,
    fallback: String,
    task_class: String,
    role: String,
    // Both fields are required. Two nulls select the configured default.
    requested_model: Value,
    requested_effort: Value,
    resolved_profile: String,
    resolved_model: String,
    resolved_effort: String,
    model_tier: String,
    host_capability: String,
    #[serde(deserialize_with = "object")]
    approved_execution_scope: Scope,
    #[serde(deserialize_with = "object")]
    configuration_provenance: Configuration,
    #[serde(deserialize_with = "object")]
    invocation: Invocation,
    #[serde(deserialize_with = "object")]
    profession: Profession,
    #[serde(default, deserialize_with = "object")]
    task_context: TaskContext,
    #[serde(default, deserialize_with = "optional_object")]
    critical_checkpoint: Option<Checkpoint>,
    #[serde(default, deserialize_with = "optional_object")]
    task_skill_selection: Option<SkillSelection>,
    // The resolver emits taskSkillStatus only on a failed catalog lookup.
    #[serde(default, deserialize_with = "reported_string")]
    task_skill_status: Option<String>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Checkpoint {
    #[serde(rename = "checkpoint")]
    stage: String,
    assignment: String,
    #[serde(default, deserialize_with = "reported_string")]
    formulation_kind: Option<String>,
    risks: Vec<String>,
    material_dissent: bool,
    complexity_factors: Vec<String>,
    artifact_sha256: String,
    key: String,
    task_class: String,
    role: String,
    requested_profile: String,
}

impl Checkpoint {
    // The v1 resolver returns sorted, unique grounds. No risk means no
    // independent checkpoint. A formulation is original work, not dissent.
    fn grounds_match(&self) -> bool {
        let formulation = self.stage == "formulation";
        (formulation || !self.risks.is_empty())
            && !(formulation && self.material_dissent)
            && self.risks.windows(2).all(|pair| pair[0] < pair[1])
            && self.risks.iter().all(|risk| match risk.as_str() {
                "cross-owner" | "shared-contract" | "costly-failure" => true,
                "broad-surface" => self.stage == "audit",
                _ => false,
            })
            && self
                .complexity_factors
                .windows(2)
                .all(|pair| pair[0] < pair[1])
            && self.complexity_factors.iter().all(|factor| {
                matches!(
                    factor.as_str(),
                    "coupled-contracts" | "method-uncertainty" | "hard-to-reverse"
                )
            })
    }

    // In the resolver's v1 record only a formulation names an authoring task.
    // Check the resolver's bindings without selecting a role or ranking profiles.
    fn assignment_matches(&self) -> bool {
        match (self.stage.as_str(), self.formulation_kind.as_deref()) {
            ("formulation", Some(kind)) => {
                self.assignment == "producer"
                    && self.task_class == "critical-design"
                    && matches!(
                        (kind, self.role.as_str()),
                        ("algorithm", "algorithm-scientist")
                            | ("mathematical-physical-model", "computational-scientist")
                    )
            }
            (stage, None) => {
                self.assignment == "independent-review"
                    && self.role == "architecture-reviewer"
                    && matches!(
                        (stage, self.task_class.as_str()),
                        ("plan", "critical-design")
                            | ("delivery" | "diagnosis" | "audit", "review")
                    )
            }
            _ => false,
        }
    }
}

// Keep only facts retained by the caller before the resolver returned.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct ExpectedCheckpoint {
    checkpoint: String,
    artifact_sha256: String,
    requested_profile: String,
}

// Absence is allowed. Explicit null and positional arrays are not objects.
fn optional_object<'de, D: Deserializer<'de>, T: Deserialize<'de>>(
    d: D,
) -> Result<Option<T>, D::Error> {
    object(d).map(Some)
}

fn parse_object<'de, T: Deserialize<'de>>(input: &'de [u8]) -> Result<T, serde_json::Error> {
    let mut json = serde_json::Deserializer::from_slice(input);
    let value = object(&mut json)?;
    json.end()?;
    Ok(value)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SkillSelection {
    id: String,
    source: String,
    required: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WorkerSkill {
    id: String,
    source: String,
    name: String,
    // The legacy ID-only selector is optional.
    #[serde(default)]
    required: bool,
}

// Optional reported fields may be absent but never explicitly null.
fn reported_string<'de, D: Deserializer<'de>>(d: D) -> Result<Option<String>, D::Error> {
    String::deserialize(d).map(Some)
}

fn check_worker_skill(r: &Resolution, selector: Option<&str>) -> Result<(), &'static str> {
    let actual = r.invocation.task_skill.as_ref();
    let failed = r.task_skill_selection.as_ref();
    let status = r.task_skill_status.as_deref();
    // A worker catalog lookup and a local task attachment are exclusive.
    // A failed *required* lookup can never produce a resolved invocation.
    let consistent = match (actual, failed, status) {
        (None, None, None) => true,
        _ if !matches!(r.task_context, TaskContext::Absent) => false,
        (Some(skill), None, None) => {
            !skill.id.trim().is_empty()
                && !skill.source.trim().is_empty()
                && !skill.name.trim().is_empty()
        }
        (None, None, Some("unavailable")) => true, // Legacy ID-only lookup.
        (None, Some(skill), Some("absent" | "source-mismatch" | "discovery-unknown")) => {
            !skill.required && !skill.id.trim().is_empty() && !skill.source.trim().is_empty()
        }
        _ => false,
    };
    if !consistent {
        return Err("invalid-resolution");
    }
    let Some(raw) = selector else {
        return Ok(());
    };
    let expected: SkillSelection =
        parse_object(raw.as_bytes()).map_err(|_| "invalid-skill-selection")?;
    if !expected.required || expected.id.trim().is_empty() || expected.source.trim().is_empty() {
        return Err("invalid-skill-selection");
    }
    let skill = actual.ok_or("required-skill-mismatch")?;
    if !skill.required || skill.id != expected.id || skill.source != expected.source {
        return Err("required-skill-mismatch");
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Configuration {
    generic_carrier: String,
    #[serde(deserialize_with = "profile_map")]
    generic_profile_compatibility: BTreeMap<String, String>,
}

// Profile names are dynamic. A normal map silently replaces an earlier
// conflict if the same profile is repeated with a compatible value.
fn profile_map<'de, D: Deserializer<'de>>(d: D) -> Result<BTreeMap<String, String>, D::Error> {
    struct Profiles;
    impl<'de> Visitor<'de> for Profiles {
        type Value = BTreeMap<String, String>;
        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str("unique profile compatibility entries")
        }
        fn visit_map<M: MapAccess<'de>>(self, mut map: M) -> Result<Self::Value, M::Error> {
            let mut profiles = BTreeMap::new();
            while let Some((profile, status)) = map.next_entry()? {
                if profiles.insert(profile, status).is_some() {
                    return Err(serde::de::Error::custom("duplicate profile"));
                }
            }
            Ok(profiles)
        }
    }
    d.deserialize_map(Profiles)
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Profession {
    skill: Value,
    instructions: String,
    instructions_sha256: String,
}

#[derive(Default, Deserialize)]
#[serde(tag = "status", rename_all = "lowercase", deny_unknown_fields)]
enum TaskContext {
    #[default]
    #[serde(skip)]
    Absent,
    Unavailable {
        skill: String,
    },
    Attached {
        skill: String,
        sha256: String,
    },
}

// Check the resolver's own claims, not the authority of the source or client.
fn matches_text(text: &str, digest: &str) -> bool {
    if text.trim().is_empty() {
        return false;
    }
    let mut hash = gix_hash::hasher(gix_hash::Kind::Sha256);
    hash.update(text.as_bytes());
    hash.try_finalize().is_ok_and(|id| id.to_string() == digest)
}

fn instructions_match(r: &Resolution) -> bool {
    let role = &r.profession;
    let Some(extra) = r
        .invocation
        .prompt_preamble
        .strip_prefix(&role.instructions)
    else {
        return false;
    };
    if !matches_text(&role.instructions, &role.instructions_sha256) {
        return false;
    }
    // Only the resolver's explicit task attachment may extend the role text.
    match &r.task_context {
        TaskContext::Absent => extra.is_empty(),
        TaskContext::Unavailable { skill } => !skill.trim().is_empty() && extra.is_empty(),
        TaskContext::Attached { skill, sha256 } => {
            !skill.is_empty()
                && !skill.contains(char::is_whitespace)
                && extra
                    .strip_prefix(&format!("\n\n# Task skill: {skill}\n\n"))
                    .is_some_and(|body| matches_text(body, sha256))
        }
    }
}

// Unlike the surrounding resolver metadata, every invocation field can
// affect execution. An explicit agent type must not hide behind omitAgentType.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Invocation {
    mode: String,
    omit_agent_type: bool,
    fork_turns: String,
    model: String,
    reasoning_effort: String,
    profession_skill: Value,
    prompt_preamble: String,
    #[serde(default, deserialize_with = "optional_object")]
    task_skill: Option<WorkerSkill>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Scope {
    #[serde(default)]
    read_only: bool,
    #[serde(default, deserialize_with = "explicit_bool")]
    write: Option<bool>,
    #[serde(default, deserialize_with = "optional_object")]
    routing_constraints: Option<RoutingConstraints>,
}

// Compare the caller's floors, not the selected pair. Only the resolver
// knows the live policy's tier and effort orders.
#[derive(Deserialize, PartialEq)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct RoutingConstraints {
    #[serde(default, deserialize_with = "reported_string")]
    required_model_tier: Option<String>,
    #[serde(default, deserialize_with = "reported_string")]
    required_effort: Option<String>,
}

impl RoutingConstraints {
    fn valid(&self) -> bool {
        (self.required_model_tier.is_some() || self.required_effort.is_some())
            && [&self.required_model_tier, &self.required_effort]
                .into_iter()
                .flatten()
                .all(|s| !s.is_empty() && s.trim() == s)
    }
}

// A missing write limit and an explicit JSON null are different to the resolver.
fn explicit_bool<'de, D: Deserializer<'de>>(d: D) -> Result<Option<bool>, D::Error> {
    bool::deserialize(d).map(Some)
}

pub fn preview_route(
    input: &[u8],
    output: &str,
    task: &str,
    role: &str,
) -> Result<Value, &'static str> {
    preview_route_with_skill(input, output, task, role, None)
}

/// Compare an independently retained required selector with the receiver's
/// metadata. This never loads the skill or certifies that a client used it.
pub fn preview_route_with_skill(
    input: &[u8],
    output: &str,
    task: &str,
    role: &str,
    required_skill: Option<&str>,
) -> Result<Value, &'static str> {
    preview_bound_route(input, output, task, role, required_skill, None)
}

/// Check independent caller selections without opening an artifact or issuing a grant.
pub fn preview_bound_route(
    input: &[u8],
    output: &str,
    task: &str,
    role: &str,
    required_skill: Option<&str>,
    expected_checkpoint: Option<&str>,
) -> Result<Value, &'static str> {
    preview_route_with_constraints(
        input,
        output,
        task,
        role,
        required_skill,
        expected_checkpoint,
        None,
    )
}

/// Verify independently retained routing floors without ranking the selected pair.
pub fn preview_route_with_constraints(
    input: &[u8],
    output: &str,
    task: &str,
    role: &str,
    required_skill: Option<&str>,
    expected_checkpoint: Option<&str>,
    expected_constraints: Option<&str>,
) -> Result<Value, &'static str> {
    let needs = read_only_requirements(output)?;
    if input.len() > 65536 {
        return Err("resolution-too-large");
    }
    let r: Resolution = parse_object(input).map_err(|_| "invalid-resolution")?;
    if r.schema_version != 1 || r.status != "resolved" || r.selection_currentness != "verified" {
        return Err("unverified-resolution");
    }
    if r.task_class != task || r.role != role {
        return Err("task-binding-changed");
    }
    check_worker_skill(&r, required_skill)?;
    if let Some(raw) = expected_checkpoint {
        let expected: ExpectedCheckpoint =
            parse_object(raw.as_bytes()).map_err(|_| "invalid-checkpoint-selection")?;
        let Some(actual) = &r.critical_checkpoint else {
            return Err("checkpoint-mismatch");
        };
        if actual.stage != expected.checkpoint
            || actual.artifact_sha256 != expected.artifact_sha256
            || actual.requested_profile != expected.requested_profile
        {
            return Err("checkpoint-mismatch");
        }
    }
    // A resolved checkpoint always specifies the pair selected for its profile.
    // Compare the resolver's bindings without repeating model discovery here.
    if let Some(checkpoint) = &r.critical_checkpoint {
        if checkpoint.task_class != task || checkpoint.role != role {
            return Err("task-binding-changed");
        }
        // The resolver binds the stage and artifact in one key. Check that
        // internal claim without opening the artifact or selecting a profile.
        let digest = &checkpoint.artifact_sha256;
        if !checkpoint.assignment_matches()
            || !checkpoint.grounds_match()
            || digest.len() != 64
            || !digest
                .bytes()
                .all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
            || checkpoint.key != format!("{}:{digest}", checkpoint.stage)
        {
            return Err("invalid-resolution");
        }
        // Check the resolver's v1 escalation claim without selecting a model.
        let escalated = checkpoint.material_dissent || !checkpoint.complexity_factors.is_empty();
        if checkpoint.requested_profile != r.resolved_profile
            || !matches!(
                (checkpoint.requested_profile.as_str(), escalated),
                ("astra-high", false) | ("astra-xhigh", true)
            )
        {
            return Err("profile-mismatch");
        }
        if r.requested_model.is_null() || r.requested_effort.is_null() {
            return Err("request-mismatch");
        }
    }
    let scope = &r.approved_execution_scope;
    let limits = scope.routing_constraints.as_ref();
    if limits.is_some_and(|c| !c.valid()) {
        return Err("invalid-resolution");
    }
    if let Some(raw) = expected_constraints {
        let expected: RoutingConstraints =
            parse_object(raw.as_bytes()).map_err(|_| "invalid-routing-constraints")?;
        if !expected.valid() {
            return Err("invalid-routing-constraints");
        }
        if limits != Some(&expected) {
            return Err("routing-constraints-mismatch");
        }
    }
    if scope.write == Some(true) || (!scope.read_only && scope.write != Some(false)) {
        return Err("read-only-scope-required");
    }
    // A named agent, inherited conversation or fallback can change the
    // execution context even when the model and effort still agree.
    if r.invocation.mode != "generic-explicit-profile"
        || !r.invocation.omit_agent_type
        || r.invocation.fork_turns != "none"
        || r.fallback != "none"
        || r.resolved_model != r.invocation.model
        || r.resolved_effort != r.invocation.reasoning_effort
        || !instructions_match(&r)
        || r.profession.skill != r.invocation.profession_skill
        || (!r.profession.skill.is_null() && r.profession.skill != format!("${role}"))
    {
        return Err("invocation-mismatch");
    }
    if !(r.requested_model.is_null() && r.requested_effort.is_null())
        && (r.requested_model != r.resolved_model || r.requested_effort != r.resolved_effort)
    {
        return Err("request-mismatch");
    }
    // An explicit predecessor may differ from the preferred model. Consume
    // the resolver's compatibility decision for this profile without reranking.
    let config = r.configuration_provenance;
    if config.generic_carrier != "known"
        || !matches!(
            config.generic_profile_compatibility.get(&r.resolved_profile),
            Some(status) if status == "compatible"
        )
    {
        return Err("profile-mismatch");
    }
    if !matches!(
        r.host_capability.as_str(),
        "reported" | "capability-unknown"
    ) || [
        task,
        role,
        &r.resolved_profile,
        &r.resolved_model,
        &r.resolved_effort,
        &r.model_tier,
    ]
    .iter()
    .any(|s| {
        s.is_empty()
            || s.len() > 128
            || !s
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
    }) {
        return Err("invalid-resolution");
    }
    Ok(json!({
        "schemaVersion": 1, "status": "preview-only", "output": output,
        "effect": needs.effect, "evidence": needs.evidence,
        "taskClass": task, "role": role, "profile": r.resolved_profile,
        "model": r.resolved_model, "modelTier": r.model_tier,
        "effort": r.resolved_effort, "hostCapability": r.host_capability
    }))
}
