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

    // Escape during a switch cancels the pending read, without returning to the old host.
    let old = view.refresh().unwrap();
    let mut other = project();
    other.host = "another-host".into();
    assert!(view.switch(other).is_none());
    assert!(view.cancel_refresh());
    assert!(view.receive(old.finish(Ok(SAMPLE))).is_none());
    assert!(view.latest().is_none());
    assert!(view.refresh_cancelled());
    assert_eq!(view.project().host, "another-host");
}

#[test]
fn cancelling_a_refresh_discards_ready_data_and_prior_queue_but_allows_a_new_retry() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    assert!(!view.cancel_refresh());
    assert!(!view.refresh_cancelled());

    // The worker finished before Escape, but the window has not collected the reply.
    let mut empty: Value = serde_json::from_slice(SAMPLE).unwrap();
    empty["state"] = json!("empty");
    empty["items"] = json!([]);
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        empty[field] = json!(0);
    }
    let bytes = serde_json::to_vec(&empty).unwrap();
    let ready = view.refresh().unwrap().finish(Ok(&bytes));
    assert!(view.refresh().is_none());
    assert!(view.cancel_refresh());
    assert!(!view.cancel_refresh());
    assert!(view.loading());
    assert!(view.receive(ready).is_none());
    assert!(!view.loading());
    assert!(view.refresh_cancelled());
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert_eq!(view.selection().current.unwrap().evidence_links.len(), 1);
    assert!(view.stale().is_none());

    // A new F5 waits for the cancelled read to settle, then runs exactly once.
    let running = view.refresh().unwrap();
    assert!(!view.refresh_cancelled());
    assert!(view.cancel_refresh());
    assert!(view.refresh().is_none());
    assert!(view.refresh().is_none());
    let retry = view
        .receive(running.finish(Err(Failure::Unavailable)))
        .unwrap();
    assert!(!view.refresh_cancelled());
    assert_eq!(view.selection().current.unwrap().total_runs, Some(1));
    assert!(view.receive(retry.finish(Ok(&bytes))).is_none());
    assert!(!view.loading());
    assert_eq!(view.latest().unwrap().unwrap().state, State::Empty);
    assert!(view.selected().is_none());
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
    let details = view.selection();
    assert!(details.current.is_none());
    let previous = details.stale.unwrap();
    assert_eq!(previous.observed_at, "2026-12-27T10:00:01Z");
    assert_eq!(
        previous.evidence_links[0],
        "work-items/active/ledger-helper/reviews/qa.md"
    );
    // Cancelling a retry does not hide the failure or promote the outdated snapshot.
    let retry = view.refresh().unwrap();
    assert!(view.cancel_refresh());
    assert!(view.receive(retry.finish(Ok(SAMPLE))).is_none());
    assert!(matches!(view.latest(), Some(Err(Failure::Timeout))));
    assert!(view.selection().current.is_none());
    assert_eq!(view.selection().stale.unwrap().evidence_links.len(), 1);
    observe(&mut view, SAMPLE);
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert!(view.stale().is_none());
    assert!(view.selection().stale.is_none());
    let request = view.refresh().unwrap();
    view.receive(request.finish(Err(Failure::Unavailable)));
    assert!(view.selection().stale.is_some());

    let other = || Project {
        root: "/fixture/other".into(),
        ..project()
    };
    // A retry from the first visit times out after switching away and back.
    let retry = view.refresh().unwrap();
    assert!(view.switch(other()).is_none());
    assert!(view.selection().stale.is_none());
    assert!(view.selected().is_none());
    assert!(view.latest().is_none());
    assert!(view.switch(project()).is_none());
    let current = view.receive(retry.finish(Err(Failure::Timeout))).unwrap();
    assert_eq!(current.project(), &project());
    assert!(view.latest().is_none());
    assert!(view.stale().is_none());
    assert!(view.selected().is_none());
    assert!(view.receive(current.finish(Ok(SAMPLE))).is_none());
    assert!(!view.loading());
    assert!(matches!(view.latest(), Some(Ok(_))));
    assert!(view.selected().is_none());

    let next = view.switch(other()).unwrap();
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
    assert!(view.selection().current.is_none());
    assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");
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
    // A failed enumeration mislabeled as empty must not erase the selection.
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.selected(), Some("ledger-helper"));
    assert_eq!(view.selection().stale.unwrap().total_runs, Some(1));
    data["cause"] = Value::Null;
    // Missing diagnostic data cannot confirm that the selected task disappeared.
    let mut partial = data.clone();
    partial.as_object_mut().unwrap().remove("cause");
    observe(&mut view, partial.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");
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
fn positional_records_cannot_confirm_absence_or_displace_a_queued_retry() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));

    let data: Value = serde_json::from_slice(SAMPLE).unwrap();
    let positional = json!([
        1,
        data["scope"],
        data["source"],
        data["observedAt"],
        "empty",
        null,
        0,
        0,
        0,
        []
    ]);
    let mut scope = data.clone();
    scope["scope"] = json!([
        "fixture-host",
        "/fixture/project",
        "work-items/active",
        null
    ]);
    let mut items = data.clone();
    let row = &data["items"][0];
    items["items"][0] = json!([
        row["workItem"],
        row["source"],
        row["observedAt"],
        "complete",
        null,
        1,
        1,
        []
    ]);

    for damaged in [positional, scope, items] {
        let first = view.refresh().unwrap();
        assert!(view.refresh().is_none());
        let bytes = serde_json::to_vec(&damaged).unwrap();
        let retry = view.receive(first.finish(Ok(&bytes))).unwrap();
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert_eq!(view.selected(), Some("ledger-helper"));
        assert_eq!(view.selection().stale.unwrap().evidence_links.len(), 1);
        assert!(view.receive(retry.finish(Ok(SAMPLE))).is_none());
        assert_eq!(view.selection().current.unwrap().evidence_links.len(), 1);
        assert!(view.stale().is_none());
        assert!(!view.loading());
    }
}

#[test]
fn undated_observations_cannot_confirm_removal_or_replace_current_evidence() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    let mut empty = data.clone();
    empty["items"] = json!([]);
    empty["state"] = json!("empty");
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        empty[field] = json!(0);
    }
    empty["observedAt"] = json!("");
    observe(&mut view, empty.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.selected(), Some("ledger-helper"));
    for invalid in [
        "2026-12-27T10:00:01",
        "2026-12-27T24:00:00Z",
        "2100-02-29T10:00:01Z",
        "2026-12-27T10:00:éZ",
    ] {
        data["items"][0]["observedAt"] = json!(invalid);
        observe(&mut view, data.to_string().as_bytes());
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert!(view.selection().current.is_none());
        assert_eq!(
            view.selection().stale.unwrap().observed_at,
            "2026-12-27T10:00:01Z"
        );
    }
    let next = "2028-02-29T23:59:59Z";
    data["observedAt"] = json!(next);
    data["items"][0]["observedAt"] = json!(next);
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.selection().current.unwrap().observed_at, next);
    assert!(view.stale().is_none());
}

#[test]
fn an_unavailable_directory_cannot_present_rows_as_current_during_recovery() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    for field in ["itemCount", "totalRuns", "withEvidence"] {
        data[field] = Value::Null;
    }
    for (state, cause) in [
        ("missing", "active-directory-missing"),
        ("incomplete", "active-directory-missing"),
        ("incomplete", "unqualified-active-directory"),
    ] {
        data["state"] = json!(state);
        data["cause"] = json!(cause);
        let read = view.refresh().unwrap();
        assert!(view.refresh().is_none());
        let bytes = serde_json::to_vec(&data).unwrap();
        let retry = view.receive(read.finish(Ok(&bytes))).unwrap();
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert_eq!(view.navigate(Navigation::Next, None), None);
        assert!(view.selection().current.is_none());
        assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");

        // A real interruption during enumeration can preserve qualified rows.
        data["state"] = json!("incomplete");
        data["cause"] = json!("source-read-failed");
        let partial = serde_json::to_vec(&data).unwrap();
        assert!(view.receive(retry.finish(Ok(&partial))).is_none());
        assert_eq!(view.selection().current.unwrap().work_item, "ledger-helper");
        assert!(view.selection().stale.is_none());
    }

    data["items"] = json!([]);
    data["cause"] = json!("unqualified-active-directory");
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(view.latest().unwrap().unwrap().state, State::Incomplete);
    assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");
    observe(&mut view, SAMPLE);
    assert_eq!(view.selection().current.unwrap().work_item, "ledger-helper");
    assert!(view.selection().stale.is_none());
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
    assert!(view.select("ledger-helper"));
    assert!(view.selection().stale.is_none());
    for field in ["totalRuns", "withEvidence"] {
        let mut partial = data.clone();
        partial["items"][1].as_object_mut().unwrap().remove(field);
        observe(&mut view, partial.to_string().as_bytes());
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");
    }
    // A journal failure needs a failed row. Losing the count cannot turn
    // that claim into an interrupted directory scan with only good rows.
    let mut inconsistent = data.clone();
    inconsistent["items"].as_array_mut().unwrap().pop();
    for (state, cause) in [
        ("incomplete", "one-or-more-items-unavailable"),
        ("stale", "one-or-more-items-unavailable"),
        ("stale", "one-or-more-items-changed"),
    ] {
        inconsistent["state"] = json!(state);
        inconsistent["cause"] = json!(cause);
        for count in [json!(1), Value::Null] {
            inconsistent["itemCount"] = count;
            observe(&mut view, inconsistent.to_string().as_bytes());
            assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
            assert!(view.selection().current.is_none());
            assert_eq!(view.selection().stale.unwrap().total_runs, Some(1));
        }
    }
    inconsistent["itemCount"] = Value::Null;
    inconsistent["cause"] = json!("active-directory-changed");
    observe(&mut view, inconsistent.to_string().as_bytes());
    assert_eq!(view.selection().current.unwrap().total_runs, Some(1));
    assert!(view.selection().stale.is_none());

    let mut changed_only = data.clone();
    changed_only["items"][1]["state"] = json!("stale");
    changed_only["items"][1]["cause"] = json!("source-changed");
    observe(&mut view, changed_only.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    changed_only["state"] = json!("stale");
    changed_only["cause"] = json!("one-or-more-items-changed");
    observe(&mut view, changed_only.to_string().as_bytes());
    assert_eq!(view.selection().current.unwrap().total_runs, Some(1));

    // An interrupted scan cannot reuse a previous count, even if the
    // visible rows alone would explain the same state. Preserve a queued retry.
    for (rows, cause) in [
        (&data, "source-read-failed"),
        (&changed_only, "active-directory-changed"),
    ] {
        let mut scan = rows.clone();
        scan["cause"] = json!(cause);
        let read = view.refresh().unwrap();
        assert!(view.refresh().is_none());
        let bytes = serde_json::to_vec(&scan).unwrap();
        let retry = view.receive(read.finish(Ok(&bytes))).unwrap();
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert!(view.selection().current.is_none());
        assert_eq!(view.selection().stale.unwrap().total_runs, Some(1));
        scan["itemCount"] = Value::Null;
        let bytes = serde_json::to_vec(&scan).unwrap();
        assert!(view.receive(retry.finish(Ok(&bytes))).is_none());
        assert_eq!(view.selection().current.unwrap().total_runs, Some(1));
        assert!(view.selection().stale.is_none());
    }

    // A supposedly complete row with a read failure cannot mask old evidence.
    let mut conflicting = data.clone();
    conflicting["items"][0]["cause"] = json!("source-read-failed");
    observe(&mut view, conflicting.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert!(view.selection().current.is_none());
    assert_eq!(view.selection().stale.unwrap().total_runs, Some(1));
    observe(&mut view, data.to_string().as_bytes());
    assert!(view.selection().stale.is_none());
    assert!(view.select("missing"));
    assert!(view.selection().stale.is_none());

    // A task seen only in a partial read may disappear without a fallback.
    let mut next = data.clone();
    next["items"][1]["workItem"] = json!("other");
    next["items"][1]["source"] = json!("work-items/active/other/agent-runs.jsonl");
    observe(&mut view, next.to_string().as_bytes());
    assert!(view.latest().unwrap().is_ok());
    assert_eq!(view.selected(), Some("missing"));
    assert!(view.selection().current.is_none());
    assert!(view.selection().stale.is_none());

    // A failed read cannot clear that selection or borrow another task's history.
    let failed = view.refresh().unwrap();
    view.receive(failed.finish(Err(Failure::Unavailable)));
    assert_eq!(view.selected(), Some("missing"));
    assert!(view.selection().current.is_none());
    assert!(view.selection().stale.is_none());
    observe(&mut view, data.to_string().as_bytes());
    let restored = view.selection().current.unwrap();
    assert_eq!(restored.work_item, "missing");
    assert_eq!(restored.cause.as_deref(), Some("journal-missing"));

    // The selected journal now fails while the collection remains partial.
    assert!(view.select("ledger-helper"));
    let mut changed = data.clone();
    let row = &mut changed["items"][0];
    row["state"] = json!("stale");
    row["cause"] = json!("source-changed");
    row["totalRuns"] = Value::Null;
    row["withEvidence"] = Value::Null;
    row["evidenceLinks"] = json!([]);
    observe(&mut view, changed.to_string().as_bytes());
    let details = view.selection();
    let current = details.current.unwrap();
    assert_eq!(current.state, State::Stale);
    assert_eq!(current.total_runs, None);
    assert!(current.evidence_links.is_empty());
    let old = details.stale.unwrap();
    assert_eq!(old.total_runs, Some(1));
    assert_eq!(old.evidence_links.len(), 1);
    data["state"] = json!("complete");
    observe(&mut view, data.to_string().as_bytes());
    assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
    assert_eq!(view.stale().unwrap().total_runs, Some(1));
}

#[test]
fn a_project_row_must_name_one_direct_child_even_when_its_source_matches() {
    let mut view = Overview::new(project());
    observe(&mut view, SAMPLE);
    assert!(view.select("ledger-helper"));
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    for name in [".", "..", "../other", "nested/task", "task\0alias"] {
        let row = &mut data["items"][0];
        row["workItem"] = json!(name);
        row["source"] = json!(format!("work-items/active/{name}/agent-runs.jsonl"));
        observe(&mut view, data.to_string().as_bytes());
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        assert_eq!(view.selection().stale.unwrap().work_item, "ledger-helper");
    }
    observe(&mut view, SAMPLE);
    assert_eq!(view.selection().current.unwrap().work_item, "ledger-helper");
    assert!(view.selection().stale.is_none());
}

#[test]
fn invalid_artifact_lists_cannot_replace_selected_evidence() {
    let mut view = Overview::new(project());
    let mut data: Value = serde_json::from_slice(SAMPLE).unwrap();
    // Artifact paths and event evidence annotations are independent in overview v1.
    data["withEvidence"] = json!(0);
    data["items"][0]["withEvidence"] = json!(0);
    observe(&mut view, data.to_string().as_bytes());
    assert!(view.select("ledger-helper"));
    let original = data["items"][0]["evidenceLinks"][0].as_str().unwrap();
    for (runs, links) in [
        (0, json!(["ghost.md"])),
        (1, json!(["one.md", "two.md"])),
        (2, json!(["one.md", "one.md"])),
        (1, json!([""])),
        (1, json!(["/outside.md"])),
        (1, json!(["reports/../other.md"])),
        (1, json!(["reports//alias.md"])),
        #[cfg(windows)]
        (1, json!(["C:/outside.md"])),
        #[cfg(windows)]
        (1, json!([r"reports\..\other.md"])),
    ] {
        let mut invalid = data.clone();
        invalid["totalRuns"] = json!(runs);
        invalid["items"][0]["totalRuns"] = json!(runs);
        invalid["items"][0]["evidenceLinks"] = links;
        if runs == 0 {
            invalid["state"] = json!("empty");
            invalid["items"][0]["state"] = json!("empty");
        }
        observe(&mut view, invalid.to_string().as_bytes());
        assert!(matches!(view.latest(), Some(Err(Failure::InvalidResponse))));
        let selection = view.selection();
        assert!(selection.current.is_none());
        assert_eq!(selection.stale.unwrap().evidence_links[0], original);
    }
    // A legitimate artifact may live elsewhere in the same repository.
    data["items"][0]["evidenceLinks"] = json!(["docs/отчёт.md"]);
    observe(&mut view, data.to_string().as_bytes());
    assert_eq!(
        view.selection().current.unwrap().evidence_links[0],
        "docs/отчёт.md"
    );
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
