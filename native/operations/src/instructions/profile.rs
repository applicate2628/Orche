//! Reviewed, additive rule profiles. No discovery, file writes or launch authority.
use super::{Projection, ACTIONS};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, HashSet};

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Profile {
    version: u8,
    rules: Vec<Rule>,
}

// Missing selects the legacy contract. Explicit null must not discard rules.
pub(super) fn explicit<'de, D: serde::Deserializer<'de>>(
    input: D,
) -> Result<Option<Profile>, D::Error> {
    Profile::deserialize(input).map(Some)
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Rule {
    id: String,
    title: String,
    enabled: bool,
    scope: Scope,
    text: String,
    options: Vec<Switch>,
}

#[derive(Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "lowercase", deny_unknown_fields)]
enum Scope {
    Procedure {
        id: String,
    },
    Routes {
        clients: Vec<String>,
        actions: Vec<String>,
    },
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Switch {
    id: String,
    // null explicitly means off. Omission is an error, never a default.
    #[serde(deserialize_with = "Deserialize::deserialize")]
    selected: Option<String>,
    choices: Vec<Choice>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Choice {
    id: String,
    text: String,
}

#[derive(Serialize)]
pub(super) struct Catalog<'a> {
    profile: &'a Profile,
    // Stable built-in id -> legacy lookup key. Always required on its routes.
    required: BTreeMap<String, String>,
    // Only enabled rules are eligible for delivery. Keep inactive choices
    // in the reviewed profile so changes to them also invalidate a reference.
    effective: BTreeMap<&'a str, String>,
}

fn valid_id(id: &str) -> bool {
    id.starts_with(|c: char| c.is_ascii_lowercase())
        && id
            .bytes()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
}

fn unique(values: &[String], allowed: impl Fn(&str) -> bool) -> bool {
    let mut seen = HashSet::new();
    !values.is_empty() && values.iter().all(|s| allowed(s) && seen.insert(s))
}

fn valid_text(text: &str) -> bool {
    // Extra text is delivered literally, never as a skill invocation.
    !text.trim().is_empty() && !text.contains(['$', '\0', '\r']) && !text.contains("`skill:")
}

impl Rule {
    fn render(&self) -> Result<String, &'static str> {
        if !valid_text(&self.text) || self.title.trim().is_empty() {
            return Err("invalid rule text or title");
        }
        let mut options = HashSet::new();
        let mut body = self.text.clone();
        for switch in &self.options {
            if !valid_id(&switch.id) || !options.insert(&switch.id) || switch.choices.is_empty() {
                return Err("invalid rule option");
            }
            let mut choices = HashSet::new();
            for choice in &switch.choices {
                if !valid_id(&choice.id) || !choices.insert(&choice.id) || !valid_text(&choice.text)
                {
                    return Err("invalid rule choice");
                }
            }
            if let Some(selected) = &switch.selected {
                let choice = switch
                    .choices
                    .iter()
                    .find(|c| c.id == *selected)
                    .ok_or("unknown rule choice")?;
                body.push('\n');
                body.push_str(&choice.text);
            }
        }
        Ok(body)
    }
}

impl Profile {
    pub(super) fn compile(
        &self,
        parts: [(&str, &Projection<'_>); 3],
    ) -> Result<Catalog<'_>, &'static str> {
        if self.version != 1 {
            return Err("unknown rule profile version");
        }
        let mut required = BTreeMap::new();
        for (source, part) in parts {
            for span in &part.spans {
                if let Some(trigger) = span.trigger {
                    let slug = span.slug.ok_or("missing rule id")?;
                    let id = format!("{source}.{slug}");
                    if required.insert(id, format!("{source}:{trigger}")).is_some() {
                        return Err("duplicate built-in rule id");
                    }
                }
            }
        }
        let mut seen = HashSet::new();
        let mut effective = BTreeMap::new();
        for rule in &self.rules {
            if !rule.id.strip_prefix("user.").is_some_and(valid_id) || !seen.insert(&rule.id) {
                return Err("invalid or duplicate rule id");
            }
            let valid_scope = match &rule.scope {
                Scope::Procedure { id } => required.contains_key(id),
                Scope::Routes { clients, actions } => {
                    unique(clients, |c| matches!(c, "codex" | "claude"))
                        && unique(actions, |a| ACTIONS.iter().any(|item| item.name == a))
                }
            };
            if !valid_scope {
                return Err("invalid rule scope");
            }
            let body = rule.render()?;
            if rule.enabled {
                effective.insert(rule.id.as_str(), body);
            }
        }
        Ok(Catalog {
            profile: self,
            required,
            effective,
        })
    }
}

impl Catalog<'_> {
    pub(super) fn additional(
        &self,
        client: &str,
        action: &str,
        required: &[String],
    ) -> Vec<(String, &str)> {
        let mut result = Vec::new();
        for rule in &self.profile.rules {
            let applies = match &rule.scope {
                Scope::Procedure { id } => required.contains(&self.required[id]),
                Scope::Routes { clients, actions } => {
                    clients.iter().any(|c| c == client) && actions.iter().any(|a| a == action)
                }
            };
            if applies && rule.enabled {
                result.push((rule.id.clone(), self.effective[rule.id.as_str()].as_str()));
            }
        }
        result
    }
}
