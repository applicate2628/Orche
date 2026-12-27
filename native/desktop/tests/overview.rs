use orche_desktop::{Failure, Navigation, Overview, Project, State};
use serde_json::{Value, json};

// Also checked against the real command by tests/test_agent_run_ledger.py.
const SAMPLE: &[u8] = include_bytes!("../../../tests/fixtures/agent-run-ledger/overview-v1.json");

fn project() -> Project {
    Project {
        host: "fixture-host".into(),
        root: "/fixture/project".into(),
    }
}

fn observe(view: &mut Overview, bytes: &[u8]) {
    let request = view.refresh().unwrap();
    assert!(view.receive(request.finish(Ok(bytes))).is_none());
}

#[test]
fn keyboard_moves_from_focus_or_selection_by_name_in_current_order_without_reading() {
    use Navigation::*;
    let mut view = Overview::new(project());
    assert_eq!(view.navigate(Next, None), None);
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    for name in ["second", "third"] {
        let mut row = data["items"][0].clone();
        row["workItem"] = json!(name);
        row["source"] = json!(format!("work-items/active/{name}/agent-runs.jsonl"));
        row["evidenceLinks"] = json!([]);
        row["withEvidence"] = json!(0);
        data["items"].as_array_mut().unwrap().push(row);
    }
    data["itemCount"] = json!(3);
    data["totalRuns"] = json!(3);
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.navigate(Next, None), Some(0));
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert_eq!(view.navigate(Previous, None), Some(0));
    assert_eq!(view.navigate(Last, None), Some(2));
    assert_eq!(view.navigate(Next, None), Some(2));
    assert_eq!(view.selected(), Some("third"));

    data["items"].as_array_mut().unwrap().reverse();
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.selected(), Some("third"));
    assert_eq!(view.navigate(Next, None), Some(1));
    assert_eq!(view.selected(), Some("second"));
    // Tab moved focus to the first row, without changing the selection.
    assert_eq!(view.navigate(Next, Some("third")), Some(1));
    assert_eq!(view.navigate(Previous, None), Some(0));
    assert_eq!(view.selected(), Some("third"));
    assert_eq!(view.navigate(Next, Some("removed")), Some(1));
    assert_eq!(view.navigate(First, None), Some(0));
    assert!(!view.loading());
}

#[test]
fn coalesces_refresh_and_discards_an_earlier_visit_to_the_same_project() {
    let mut view = Overview::new(project());
    let old = view.refresh().unwrap();
    assert!(view.refresh().is_none());
    let mut other = project();
    other.host = "another-host".into();
    assert!(view.switch(other).is_none());
    assert!(view.switch(project()).is_none());
    let next = view.receive(old.finish(Ok(SAMPLE))).unwrap();
    assert!(view.latest().is_none());
    assert_eq!(next.project(), &project());
    assert!(view.receive(next.finish(Ok(SAMPLE))).is_none());
    let snapshot = view.latest().unwrap().unwrap();
    assert_eq!(snapshot.total_runs, Some(1));
    assert_eq!(snapshot.items[0].evidence_links.len(), 1);
}

#[test]
fn keeps_selection_and_marks_only_same_scope_data_stale_on_failure() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    let request = view.refresh().unwrap();
    view.receive(request.finish(Err(Failure::Timeout)));
    assert!(matches!(view.latest(), Some(Err(Failure::Timeout))));
    assert_eq!(view.navigate(Navigation::Next, Some("ledger-helper")), None);
    assert_eq!(view.stale().unwrap().observed_at, "2026-12-27T10:00:00Z");
    observe(&mut view, SAMPLE);
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert!(view.stale().is_none());
    let mut other = project();
    other.root.push_str("-other");
    let next = view.switch(other).unwrap();
    assert!(view.selected().is_none());
    assert!(view.latest().is_none());
    view.receive(next.finish(Ok(SAMPLE)));
    assert!(matches!(view.latest(), Some(Err(Failure::WrongScope))));
    assert!(view.stale().is_none());
}

#[test]
fn distinguishes_unknown_totals_from_zero_and_removes_only_confirmed_absences() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    data["state"] = json!("missing");
    data["cause"] = json!("active-directory-missing");
    data["items"] = json!([]);
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        data[field] = Value::Null;
    }
    observe(&mut view, data.to_string().as_bytes());
    let missing = view.latest().unwrap().unwrap();
    assert_eq!(missing.state, State::Missing);
    assert_eq!(missing.total_runs, None);
    assert_eq!(view.navigate(Navigation::Last, None), None);
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert_eq!(view.stale().unwrap().total_runs, Some(1));
    data["itemCount"] = json!(0);
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    data["state"] = json!("complete");
    data["totalRuns"] = json!(0);
    data["withEvidence"] = json!(0);
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert_eq!(view.stale().unwrap().total_runs, Some(1));
    data["state"] = json!("empty");
    data["cause"] = Value::Null;
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        data[field] = json!(0);
    }
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.latest().unwrap().unwrap().total_runs, Some(0));
    assert_eq!(view.navigate(Navigation::Previous, None), None);
    assert!(view.selected().is_none());
    assert!(view.stale().is_none());
}

#[test]
fn a_partial_collection_can_show_good_rows_but_cannot_replace_the_complete_snapshot() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    data["state"] = json!("incomplete");
    data["cause"] = json!("one-or-more-items-unavailable");
    data["itemCount"] = json!(2);
    data["totalRuns"] = Value::Null;
    data["withEvidence"] = Value::Null;
    data["items"].as_array_mut().unwrap().push(json!({
        "workItem": "missing", "source": "work-items/active/missing/agent-runs.jsonl",
        "state": "missing", "cause": "journal-missing", "observedAt": "2026-12-27T10:00:02Z",
        "totalRuns": null, "withEvidence": null, "evidenceLinks": []
    }));
    observe(&mut view, data.to_string().as_bytes());
    let rows = &view.latest().unwrap().unwrap().items;
    assert_eq!((rows[0].total_runs, rows[1].total_runs), (Some(1), None));
    data["state"] = json!("complete");
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.stale().unwrap().total_runs, Some(1));
}

#[test]
fn rejects_ambiguous_selection_and_totals_that_cannot_be_reconciled() {
    let mut view = Overview::new(project());
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    let duplicate = data["items"][0].clone();
    data["items"].as_array_mut().unwrap().push(duplicate);
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        data[field] = json!(2);
    }
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    data["items"][1]["workItem"] = json!("second");
    data["items"][1]["source"] = json!("work-items/active/second/agent-runs.jsonl");
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.latest().unwrap().unwrap().total_runs, Some(2));
    for (field, wrong) in [("totalRuns", 3), ("withEvidence", 1)] {
        let mut changed = data.clone();
        changed[field] = json!(wrong);
        observe(&mut view, changed.to_string().as_bytes());
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    }
    for field in ["totalRuns", "withEvidence"] {
        data["items"][0][field] = json!(u64::MAX);
        data[field] = json!(0);
    }
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.stale().unwrap().total_runs, Some(2));
}

#[test]
#[ignore = "requires ORCHE_TEST_PYTHON and ORCHE_TEST_HOST for a real local overview"]
fn switches_between_real_cli_roots_and_ignores_the_first_reply() {
    use orche_desktop::live::{DEADLINE, Ledger, Pending};
    use std::path::Path;
    use std::time::{Duration, Instant};

    fn receive(mut task: Pending) -> orche_desktop::Reply {
        let start = Instant::now();
        loop {
            if let Some(reply) = task.poll() {
                return reply;
            }
            assert!(start.elapsed() < DEADLINE + Duration::from_secs(2));
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    let desktop = Path::new(env!("CARGO_MANIFEST_DIR"));
    let source = desktop.parent().unwrap().parent().unwrap();
    let python = std::env::var_os("ORCHE_TEST_PYTHON").unwrap();
    let host = std::env::var("ORCHE_TEST_HOST").unwrap();
    let ledger = Ledger::new(python.into(), source.into()).unwrap();
    let project = |root: &Path| Project {
        host: host.clone(),
        root: root.to_str().unwrap().to_owned(),
    };
    let mut view = Overview::new(project(desktop));
    let first = ledger.start(view.refresh().unwrap());
    let other = source
        .join("tests")
        .join("fixtures")
        .join("agent-run-ledger");
    assert!(view.switch(project(&other)).is_none());
    let next = view.receive(receive(first)).unwrap();
    assert!(view.latest().is_none());
    assert_eq!(next.project(), &project(&other));
    assert!(view.receive(receive(ledger.start(next))).is_none());
    let data = view.latest().unwrap().unwrap();
    assert_eq!((&data.state, data.total_runs), (&State::Missing, None));
}
