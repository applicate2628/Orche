//! Read-only desktop state for the ledger's version 1 project overview.
//! Overview owns selection and observations. Only the optional live adapter runs a read.

pub mod live;

use serde::{
    Deserialize, Deserializer,
    de::{MapAccess, Visitor, value::MapAccessDeserializer},
};
use std::collections::HashSet;
use std::sync::Arc;

/// The producer's host and canonical root, chosen before starting the read.
#[derive(Debug, PartialEq, Eq)]
pub struct Project {
    pub host: String,
    pub root: String,
}

#[derive(Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Complete,
    Empty,
    Missing,
    Incomplete,
    Stale,
}

impl State {
    fn known(&self) -> bool {
        matches!(self, Self::Complete | Self::Empty)
    }

    fn accepts_observation(
        &self,
        runs: Option<u64>,
        evidence: Option<u64>,
        cause: Option<&str>,
    ) -> bool {
        match (runs, evidence) {
            (Some(n), Some(m)) => {
                self.known() && cause.is_none() && m <= n && (*self != Self::Empty || n == 0)
            }
            (None, None) => !self.known(),
            _ => false,
        }
    }
}

// Serde also accepts a struct's fields as a positional array. Only named
// records from the ledger can confirm an absence or replace older evidence.
// Read the map directly so duplicate field names still fail.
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

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Scope {
    host: String,
    root: String,
    active_dir: String,
    // A project read must explicitly report null, never a narrower item.
    #[serde(rename = "workItem")]
    _project_only: (),
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Item {
    pub work_item: String,
    pub source: String,
    pub observed_at: String,
    pub state: State,
    // The ledger always writes these fields, including explicit JSON nulls.
    // A missing field means the transfer is incomplete.
    #[serde(deserialize_with = "Option::deserialize")]
    pub cause: Option<String>,
    #[serde(deserialize_with = "Option::deserialize")]
    pub total_runs: Option<u64>,
    #[serde(deserialize_with = "Option::deserialize")]
    pub with_evidence: Option<u64>,
    /// Display only. Opening a path requires a fresh check by the artifact owner.
    pub evidence_links: Vec<String>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Snapshot {
    schema_version: u32,
    #[serde(deserialize_with = "object")]
    scope: Scope,
    pub source: String,
    pub observed_at: String,
    pub state: State,
    #[serde(deserialize_with = "Option::deserialize")]
    pub cause: Option<String>,
    #[serde(deserialize_with = "Option::deserialize")]
    pub item_count: Option<usize>,
    #[serde(deserialize_with = "Option::deserialize")]
    pub total_runs: Option<u64>,
    #[serde(deserialize_with = "Option::deserialize")]
    pub with_evidence: Option<u64>,
    #[serde(deserialize_with = "rows")]
    pub items: Vec<Item>,
}

fn rows<'de, D: Deserializer<'de>>(d: D) -> Result<Vec<Item>, D::Error> {
    #[derive(Deserialize)]
    struct Row(#[serde(deserialize_with = "object")] Item);
    let rows = Vec::<Row>::deserialize(d)?;
    Ok(rows.into_iter().map(|row| row.0).collect())
}

// The local CLI emits item.name and repository-relative paths with '/' separators.
// Check their shape only. The ledger still owns file resolution and existence.
fn valid_component(name: &str) -> bool {
    !matches!(name, "" | "." | "..")
        && !name.contains(['/', '\0'])
        && !(cfg!(windows) && name.contains(['\\', ':']))
}

// The v1 ledger emits UTC to whole seconds. An undated observation cannot
// replace earlier evidence. The timestamp alone establishes no freshness.
fn valid_observation_time(stamp: &str) -> bool {
    const FORMAT: &[u8] = b"####-##-##T##:##:##Z";
    if stamp.len() != FORMAT.len()
        || !stamp.bytes().zip(FORMAT).all(|(byte, &part)| match part {
            b'#' => byte.is_ascii_digit(),
            _ => byte == part,
        })
    {
        return false;
    }
    // All component boundaries are ASCII digits.
    let year = stamp[..4].parse::<u16>().unwrap();
    let pair = |i: usize| stamp[i..i + 2].parse::<u8>().unwrap();
    let leap = year.is_multiple_of(400) || (year.is_multiple_of(4) && !year.is_multiple_of(100));
    let days = match pair(5) {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap => 29,
        2 => 28,
        _ => return false,
    };
    year > 0 && (1..=days).contains(&pair(8)) && pair(11) < 24 && pair(14) < 60 && pair(17) < 60
}

impl Snapshot {
    fn item(&self, name: &str) -> Option<&Item> {
        self.items.iter().find(|row| row.work_item == name)
    }

    // A partial collection can still have complete rows. Only complete
    // observations may supply totals or invalidate a previous selection.
    fn consistent(&self) -> bool {
        // The ledger cannot enumerate an absent or unqualified active directory.
        // A failure during enumeration can still leave individually verified rows.
        if !self.items.is_empty()
            && (self.state == State::Missing
                || matches!(
                    self.cause.as_deref(),
                    Some("active-directory-missing" | "unqualified-active-directory")
                ))
        {
            return false;
        }
        let size_ok = match self.item_count {
            Some(n) => n == self.items.len() && (n > 0 || self.state == State::Empty),
            None => !self.state.known(),
        };
        if !size_ok
            || !valid_observation_time(&self.observed_at)
            || !self.state.accepts_observation(
                self.total_runs,
                self.with_evidence,
                self.cause.as_deref(),
            )
        {
            return false;
        }
        let mut names = HashSet::with_capacity(self.items.len());
        let mut links = HashSet::new();
        for row in &self.items {
            if !valid_observation_time(&row.observed_at)
                || !valid_component(&row.work_item)
                || !names.insert(&row.work_item)
                || row.source
                    != format!(
                        "{}/{}/{}",
                        self.scope.active_dir, row.work_item, self.source
                    )
                || !row.state.accepts_observation(
                    row.total_runs,
                    row.with_evidence,
                    row.cause.as_deref(),
                )
            {
                return false;
            }
            // The ledger emits at most one artifact per included event, deduplicated
            // per journal. withEvidence counts a separate event field.
            links.clear();
            if row.evidence_links.len() as u64 > row.total_runs.unwrap_or(0)
                || row
                    .evidence_links
                    .iter()
                    .any(|link| !link.split('/').all(valid_component) || !links.insert(link))
            {
                return false;
            }
        }
        if !self.state.known() {
            // A failed directory scan can leave any subset of individually
            // valid rows. With a confirmed count, the journals themselves
            // must explain the partial state, in the ledger's priority order.
            if self.item_count.is_none() {
                // Both journal summaries require a completed enumeration.
                return !matches!(
                    self.cause.as_deref(),
                    Some("one-or-more-items-unavailable" | "one-or-more-items-changed")
                );
            }
            // The ledger clears the count on either directory scan failure,
            // even when individual journals also failed.
            if matches!(
                self.cause.as_deref(),
                Some("source-read-failed" | "active-directory-changed")
            ) {
                return false;
            }
            if self
                .items
                .iter()
                .any(|row| matches!(row.state, State::Missing | State::Incomplete))
            {
                return self.state == State::Incomplete;
            }
            return self.state == State::Stale
                && self.items.iter().any(|row| row.state == State::Stale);
        }
        let any_complete = self.items.iter().any(|row| row.state == State::Complete);
        if (self.state == State::Complete) != any_complete {
            return false;
        }
        let sums = self
            .items
            .iter()
            .try_fold((0_u64, 0_u64), |(runs, evidence), row| {
                Some((
                    runs.checked_add(row.total_runs?)?,
                    evidence.checked_add(row.with_evidence?)?,
                ))
            });
        sums == self.total_runs.zip(self.with_evidence)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Failure {
    Timeout,
    Unavailable,
    WrongScope,
    InvalidResponse,
}

pub struct Read(Arc<Project>);
pub struct Reply(Arc<Project>, Result<Snapshot, Failure>);

impl Read {
    pub fn project(&self) -> &Project {
        &self.0
    }

    /// Consume the request once, decoding successful output off the UI thread.
    pub fn finish(self, result: Result<&[u8], Failure>) -> Reply {
        let decoded = result.and_then(|bytes| {
            #[derive(Deserialize)]
            struct Record(#[serde(deserialize_with = "object")] Snapshot);
            let Record(data) =
                serde_json::from_slice(bytes).map_err(|_| Failure::InvalidResponse)?;
            if data.schema_version != 1 {
                return Err(Failure::InvalidResponse);
            }
            if data.scope.host != self.0.host
                || data.scope.root != self.0.root
                || data.scope.active_dir != "work-items/active"
                || data.source != "agent-runs.jsonl"
            {
                return Err(Failure::WrongScope);
            }
            if !data.consistent() {
                return Err(Failure::InvalidResponse);
            }
            Ok(data)
        });
        Reply(self.0, decoded)
    }
}

/// Only current rows participate in selection and navigation.
#[derive(Default)]
pub struct Selection<'a> {
    pub current: Option<&'a Item>,
    pub stale: Option<&'a Item>,
}

pub struct Overview {
    project: Arc<Project>,
    active: Option<Arc<Project>>,
    queued: bool,
    cancelled: bool,
    selected: Option<String>,
    complete: Option<Snapshot>,
    problem: Option<Result<Snapshot, Failure>>,
}

#[derive(Clone, Copy)]
pub enum Navigation {
    Previous,
    Next,
    First,
    Last,
}

impl Navigation {
    /// Keep navigation inside the visible list. With no anchor, enter from the matching end.
    pub fn target(self, current: Option<usize>, len: usize) -> Option<usize> {
        let last = len.checked_sub(1)?;
        let current = current.filter(|&index| index <= last);
        Some(match self {
            Self::Previous => current.map_or(last, |index| index.saturating_sub(1)),
            Self::Next => current.map_or(0, |index| (index + 1).min(last)),
            Self::First => 0,
            Self::Last => last,
        })
    }
}

impl Overview {
    pub fn new(project: Project) -> Self {
        Self {
            project: Arc::new(project),
            active: None,
            queued: false,
            cancelled: false,
            selected: None,
            complete: None,
            problem: None,
        }
    }

    pub fn project(&self) -> &Project {
        &self.project
    }

    pub fn loading(&self) -> bool {
        self.active.is_some()
    }

    /// A follow-up for the selected visit can wait even while the old read stops.
    pub fn refresh_queued(&self) -> bool {
        self.queued
    }

    /// Remains visible after settlement until a new read starts.
    pub fn refresh_cancelled(&self) -> bool {
        self.cancelled
    }

    pub fn latest(&self) -> Option<Result<&Snapshot, Failure>> {
        match &self.problem {
            Some(problem) => Some(problem.as_ref().map_err(|e| *e)),
            None => self.complete.as_ref().map(Ok),
        }
    }

    /// A separate fallback, never presented as the current observation.
    pub fn stale(&self) -> Option<&Snapshot> {
        self.problem.as_ref().and(self.complete.as_ref())
    }

    pub fn selected(&self) -> Option<&str> {
        self.selected.as_deref()
    }

    /// Prefer a confirmed row even if a sibling failed. Never fill gaps in
    /// the current observation with counts or evidence from another read.
    pub fn selection(&self) -> Selection<'_> {
        let Some(name) = self.selected() else {
            return Selection::default();
        };
        let current = self
            .latest()
            .and_then(Result::ok)
            .and_then(|data| data.item(name));
        let stale = if current.is_some_and(|row| row.state.known()) {
            None
        } else {
            self.stale().and_then(|data| data.item(name))
        };
        Selection { current, stale }
    }

    pub fn select(&mut self, name: &str) -> bool {
        if let Some(Ok(data)) = self.latest()
            && data.item(name).is_some()
        {
            self.selected = Some(name.to_owned());
            return true;
        }
        false
    }

    /// Tab can focus a row without selecting it. Resolve both anchors by name after a refresh.
    pub fn navigate(&mut self, direction: Navigation, focused: Option<&str>) -> Option<usize> {
        let rows = &self.latest()?.ok()?.items;
        let locate = |name: &str| rows.iter().position(|row| row.work_item == name);
        let current = focused
            .and_then(locate)
            .or_else(|| self.selected().and_then(locate));
        let index = direction.target(current, rows.len())?;
        self.selected = Some(rows[index].work_item.clone());
        Some(index)
    }

    pub fn switch(&mut self, project: Project) -> Option<Read> {
        if *self.project != project {
            // Each visit has a distinct identity, including A -> B -> A.
            self.project = Arc::new(project);
            self.complete = None;
            self.problem = None;
            self.selected = None;
        }
        self.refresh()
    }

    pub fn refresh(&mut self) -> Option<Read> {
        if self.loading() {
            self.queued = true;
            return None;
        }
        self.cancelled = false;
        self.active = Some(self.project.clone());
        Some(Read(self.project.clone()))
    }

    /// Abandon the outstanding reply and any earlier request to refresh again.
    /// Keep the read active until its worker settles, even if the reply is already ready.
    pub fn cancel_refresh(&mut self) -> bool {
        if !self.loading() || (self.cancelled && !self.queued) {
            return false;
        }
        self.cancelled = true;
        self.queued = false;
        true
    }

    /// Settle the outstanding read and return at most one coalesced refresh.
    pub fn receive(&mut self, Reply(visit, result): Reply) -> Option<Read> {
        if !self.active.as_ref().is_some_and(|p| Arc::ptr_eq(p, &visit)) {
            return None;
        }
        self.active = None;
        if !self.cancelled && Arc::ptr_eq(&visit, &self.project) {
            match result {
                Ok(data) if data.state.known() => {
                    self.selected = self
                        .selected
                        .take()
                        .filter(|name| data.item(name).is_some());
                    self.complete = Some(data);
                    self.problem = None;
                }
                other => self.problem = Some(other),
            }
        }
        if std::mem::take(&mut self.queued) {
            return self.refresh();
        }
        None
    }
}
