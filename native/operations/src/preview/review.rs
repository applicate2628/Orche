//! Reassemble a complete synthetic/private review. The trusted receiver
//! still owns packet identity, provenance, policy and all write decisions.
use crate::preview::object;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Request {
    packet_id: String,
    packet_body: String,
    window_size: std::num::NonZeroUsize,
    windows: Vec<String>,
    #[serde(default, deserialize_with = "saved_prefix")]
    saved_prefix: Option<SavedPrefix>,
    #[serde(default, deserialize_with = "resume_at")]
    resume_at: Option<std::num::NonZeroUsize>,
}

// Absence selects the original coverage check. Explicit null must never
// turn a requested recovery into a fresh assembly.
fn resume_at<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> Result<Option<std::num::NonZeroUsize>, D::Error> {
    std::num::NonZeroUsize::deserialize(d).map(Some)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct SavedPrefix {
    window_count: std::num::NonZeroUsize,
    sha256: String,
}

fn saved_prefix<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<SavedPrefix>, D::Error> {
    object(d).map(Some)
}

impl Request {
    // The caller retains this receipt separately from the raw replies. Neither
    // the packet digest nor ID coverage detects a changed verdict or reason.
    fn check_saved_prefix(&self) -> Result<(), &'static str> {
        if self.resume_at.is_some() && self.saved_prefix.is_none() {
            return Err("missing-prefix");
        }
        let Some(saved) = &self.saved_prefix else {
            return Ok(());
        };
        let prefix = self
            .windows
            .get(..saved.window_count.get())
            .ok_or("missing-prefix")?;
        let bytes = serde_json::to_vec(&(&self.packet_id, self.window_size.get(), prefix))
            .map_err(|_| "invalid-review")?;
        let mut hash = gix_hash::hasher(gix_hash::Kind::Sha256);
        hash.update(&bytes);
        let digest = hash.try_finalize().map_err(|_| "invalid-review")?;
        if digest.to_string() != saved.sha256 {
            return Err("prefix-drift");
        }
        Ok(())
    }
}

// The policy owner supplies C(packet without packetId). Hash those exact
// bytes so a truncated occurrence list cannot masquerade as the full packet.
#[derive(Deserialize)]
struct Packet {
    occurrences: Vec<Finding>,
}

#[derive(Deserialize)]
#[serde(transparent)]
struct Finding(#[serde(deserialize_with = "object")] Identity);

#[derive(Deserialize)]
struct Identity {
    id: String,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Review {
    packet_id: String,
    decisions: Vec<Row>,
    removal_condition: String,
}

#[derive(Deserialize, Serialize)]
#[serde(transparent)]
struct Row(#[serde(deserialize_with = "object")] Decision);

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Decision {
    id: String,
    verdict: String,
    reason: String,
}

pub enum ReviewProgress {
    Complete(Vec<u8>),
    Incomplete { verified: usize },
}

pub fn assemble_review(input: &[u8]) -> Result<ReviewProgress, &'static str> {
    let mut json = serde_json::Deserializer::from_slice(input);
    let req: Request = object(&mut json).map_err(|_| "invalid-review")?;
    json.end().map_err(|_| "invalid-review")?;
    let mut hash = gix_hash::hasher(gix_hash::Kind::Sha256);
    hash.update(b"orchestrarium.review-packet.v1\0");
    hash.update(req.packet_body.as_bytes());
    let packet_id = hash
        .try_finalize()
        .map_err(|_| "invalid-packet")?
        .to_string();
    if req.packet_id != packet_id {
        return Err("packet-drift");
    }
    req.check_saved_prefix()?;
    let mut body = serde_json::Deserializer::from_str(&req.packet_body);
    let packet: Packet = object(&mut body).map_err(|_| "invalid-packet")?;
    body.end().map_err(|_| "invalid-packet")?;
    let ids = &packet.occurrences;
    if ids.is_empty() {
        return Err("empty-packet");
    }
    let mut unique = HashSet::new();
    if ids
        .iter()
        .any(|r| r.0.id.trim().is_empty() || !unique.insert(&r.0.id))
    {
        return Err("invalid-packet-ids");
    }
    let mut result = Review {
        packet_id,
        decisions: Vec::new(),
        removal_condition: String::new(),
    };
    let mut chunks = ids.chunks(req.window_size.get());
    let checkpoint = req.saved_prefix.as_ref().zip(req.resume_at);
    for (index, raw) in req.windows.into_iter().enumerate() {
        let chunk = chunks.next().ok_or("extra-window")?;
        // Parse original assistant text here. Re-encoding client-parsed
        // objects could silently drop duplicate keys or trailing prose.
        let mut message = serde_json::Deserializer::from_str(&raw);
        let w: Review = object(&mut message).map_err(|_| "invalid-window")?;
        message.end().map_err(|_| "invalid-window")?;
        if w.packet_id != result.packet_id {
            return Err("wrong-packet");
        }
        if w.removal_condition.trim().is_empty() {
            return Err("missing-removal-condition");
        }
        if result.removal_condition.is_empty() {
            result.removal_condition = w.removal_condition;
        } else if result.removal_condition != w.removal_condition {
            return Err("changed-removal-condition");
        }
        // The receiver consumes reasons in order. Retries may return the same
        // decisions in a different order within an otherwise identical window.
        let mut rows: HashMap<_, Option<Row>> = chunk.iter().map(|r| (&r.0.id, None)).collect();
        for Row(d) in w.decisions {
            let slot = rows.get_mut(&d.id).ok_or("unknown-or-duplicate-id")?;
            if slot.is_some() {
                return Err("unknown-or-duplicate-id");
            }
            if !matches!(d.verdict.as_str(), "approve" | "reject") || d.reason.trim().is_empty() {
                return Err("invalid-decision");
            }
            *slot = Some(Row(d));
        }
        for finding in chunk {
            let row = rows.remove(&finding.0.id).flatten().ok_or("missing-id")?;
            result.decisions.push(row);
        }
        // A prior receipt and its matching windows could both be stale.
        // Compare the caller's independent cursor at the verified boundary,
        // before counting any new replies as progress.
        if checkpoint.is_some_and(|(saved, offset)| {
            index + 1 == saved.window_count.get()
                && (result.decisions.len() != offset.get() || offset.get() >= ids.len())
        }) {
            return Err("progress-drift");
        }
    }
    if result.decisions.len() != ids.len() {
        return Ok(ReviewProgress::Incomplete {
            verified: result.decisions.len(),
        });
    }
    serde_json::to_vec(&result)
        .map(ReviewProgress::Complete)
        .map_err(|_| "invalid-review")
}
