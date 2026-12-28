//! Read only the fields needed for an offline preview. Ignore prompts, caller
//! rationale and unrelated settings. This report is never a dispatch ticket.
use crate::preview::read_only_requirements;
use serde::de::{MapAccess, Visitor, value::MapAccessDeserializer};
use serde::{Deserialize, Deserializer};
use serde_json::{Value, json};
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Resolution {
    schema_version: u32,
    status: String,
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
struct Profession {
    skill: Value,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Invocation {
    mode: String,
    omit_agent_type: bool,
    fork_turns: String,
    model: String,
    reasoning_effort: String,
    profession_skill: Value,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Scope {
    #[serde(default)]
    read_only: bool,
    #[serde(default, deserialize_with = "explicit_bool")]
    write: Option<bool>,
}

// A missing write limit and an explicit JSON null are different to the resolver.
fn explicit_bool<'de, D: Deserializer<'de>>(d: D) -> Result<Option<bool>, D::Error> {
    bool::deserialize(d).map(Some)
}

// Struct deserialization also accepts positional arrays by default. Only
// accept named fields here and retain Serde's duplicate-field diagnostics.
fn object<'de, D: Deserializer<'de>, T: Deserialize<'de>>(d: D) -> Result<T, D::Error> {
    struct Fields<T>(std::marker::PhantomData<T>);
    impl<'de, T: Deserialize<'de>> Visitor<'de> for Fields<T> {
        type Value = T;
        fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            f.write_str("a JSON object")
        }
        fn visit_map<M: MapAccess<'de>>(self, map: M) -> Result<T, M::Error> {
            T::deserialize(MapAccessDeserializer::new(map))
        }
    }
    d.deserialize_map(Fields(std::marker::PhantomData))
}

pub fn preview_route(
    input: &[u8],
    output: &str,
    task: &str,
    role: &str,
) -> Result<Value, &'static str> {
    let needs = read_only_requirements(output)?;
    if input.len() > 65536 {
        return Err("resolution-too-large");
    }
    let mut json = serde_json::Deserializer::from_slice(input);
    let r: Resolution = object(&mut json).map_err(|_| "invalid-resolution")?;
    json.end().map_err(|_| "invalid-resolution")?;
    if r.schema_version != 1 || r.status != "resolved" || r.selection_currentness != "verified" {
        return Err("unverified-resolution");
    }
    if r.task_class != task || r.role != role {
        return Err("task-binding-changed");
    }
    let scope = r.approved_execution_scope;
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
