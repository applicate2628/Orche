//! Opt-in NTFS caller-authority fixture. No operational command or arbitrary source selector.
use super::owned_windows::{Authority, CreatedDirectory};
use super::*;
use std::time::{SystemTime, UNIX_EPOCH};

fn selected_parent(var: &str) -> PathBuf {
    let path =
        PathBuf::from(std::env::var_os(var).expect("explicit disposable fixture anchor required"));
    assert!(
        path.file_name()
            .unwrap()
            .to_string_lossy()
            .starts_with("orche-copy-admission-parent-")
    );
    path
}

#[test]
#[ignore = "explicit private NTFS caller proof on two supplied disposable parent anchors"]
fn provisioned_caller_is_copy_only_and_preserves_outcome() {
    let d = selected_parent("ORCHE_COPY_AUTHORITY_SOURCE_PARENT");
    let r = selected_parent("ORCHE_COPY_AUTHORITY_RECEIVER_PARENT");
    let acl = Authority::current_user().unwrap();
    // SAFETY: the test operator supplies two dedicated ordinary disposable fixture anchors.
    // These are parents of only newly created artifacts, never source or recipient selectors.
    let (a, b) = unsafe {
        (
            MappedStageDirectory::bind(&d).unwrap(),
            MappedStageDirectory::bind(&r).unwrap(),
        )
    };
    let nonce = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let label = format!("owned-copy-{}-{nonce}", std::process::id());
    let left =
        CreatedDirectory::mint(&acl, a.operation_binding().1.last().unwrap(), &d, &label).unwrap();
    let right =
        CreatedDirectory::mint(&acl, b.operation_binding().1.last().unwrap(), &r, &label).unwrap();
    println!(
        "ORCHE_CALLER_ARENAS {:?} {:?}",
        left.dos_path, right.dos_path
    );

    let occupied = left.child(&acl, "preexisting-lookalike").unwrap();
    let existing_identity = id_for(&occupied.creation_handle).unwrap();
    let foreign = occupied.dos_path.join("sentinel");
    fs::write(&foreign, b"already present; no minted authority").unwrap();
    drop(occupied);
    let refused = left.child(&acl, "preexisting-lookalike");
    assert_eq!(refused.err().unwrap().kind(), io::ErrorKind::AlreadyExists);
    let path = left.dos_path.join("preexisting-lookalike");
    let current = OpenOptions::new()
        .read(true)
        .share_mode(3)
        .custom_flags(OPEN_DIR_OR_FILE)
        .open(&path)
        .unwrap();
    acl.verify_private(&current).unwrap();
    assert_eq!(id_for(&current).unwrap(), existing_identity);
    assert_eq!(
        fs::read(&foreign).unwrap(),
        b"already present; no minted authority"
    );

    for (suffix, fault) in [
        ("ordinary", false),
        ("locked-before-rename", false),
        ("receipt-io", true),
    ] {
        let source = left.child(&acl, &format!("source-{suffix}")).unwrap();
        let store = left.child(&acl, &format!("journal-{suffix}")).unwrap();
        let receiver = right.child(&acl, &format!("receiver-{suffix}")).unwrap();
        let sample = source.dos_path.join("generated-example.bin");
        fs::write(&sample, b"output owned by this fixture producer").unwrap();
        let original = OpenOptions::new().read(true).open(&sample).unwrap();
        let original_id = id_for(&original).unwrap();
        let original_mtime = original.metadata().unwrap().last_write_time();
        if suffix != "ordinary" {
            drop(original);
        }
        let final_tree = receiver.dos_path.join("copy-result");
        let journal_path = store.dos_path.join("owner-journal-v1");
        let run = |mode| {
            copy_private_tree(
                &source.binding,
                &receiver.binding,
                &store.binding,
                OsStr::new("copy-result"),
                mode,
            )
        };
        let copy_while_source_locked = |mode| {
            const SHARING_VIOLATION: i32 = 32;
            let _lock = OpenOptions::new()
                .read(true)
                .share_mode(0)
                .open(&sample)
                .unwrap();
            let probe = OpenOptions::new()
                .read(true)
                .share_mode(1)
                .custom_flags(OPEN_DIR_OR_FILE)
                .open(&sample);
            assert_eq!(probe.unwrap_err().raw_os_error(), Some(SHARING_VIOLATION));
            assert!(matches!(run(mode), Err(Stop::Io(SHARING_VIOLATION))));
        };
        if suffix == "locked-before-rename" {
            copy_while_source_locked(CopyMode::Start);
            // Preflight did not claim the journal or alter the receiver.
            // Retry below with the original operation and its original authorities.
            assert!(fs::read_dir(&receiver.dos_path).unwrap().next().is_none());
            assert!(fs::read_dir(&store.dos_path).unwrap().next().is_none());
            assert_eq!(
                fs::read(&sample).unwrap(),
                b"output owned by this fixture producer"
            );
            let after = OpenOptions::new().read(true).open(&sample).unwrap();
            assert_eq!(id_for(&after).unwrap(), original_id);
            assert_eq!(after.metadata().unwrap().last_write_time(), original_mtime);
        }
        let file_state = |path: &Path| {
            let mut file = OpenOptions::new()
                .read(true)
                .share_mode(1)
                .custom_flags(OPEN_DIR_OR_FILE)
                .open(path)
                .unwrap();
            let identity = id_for(&file).unwrap();
            let mut bytes = Vec::new();
            file.read_to_end(&mut bytes).unwrap();
            (identity, bytes)
        };
        let published_path = final_tree.join("generated-example.bin");
        if fault {
            journal::fail_receipt_write_once();
        }
        let result = run(CopyMode::Start);
        if fault {
            assert!(
                matches!(result,Err(Stop::DestinationMayAlreadyExistSourceRetained {
                step:PublishedStep::Receipt, reason
            }) if matches!(*reason,Stop::Io(112)))
            );
            let published = file_state(&published_path);
            assert_eq!(
                published.1.as_slice(),
                b"output owned by this fixture producer"
            );
            let final_id = || id_for(&attr_pin(&final_tree).unwrap()).unwrap();
            let generation = final_id();
            let pending = file_state(&journal_path);
            // The same I/O error on Resume can leave an earlier rename visible.
            copy_while_source_locked(CopyMode::Resume);
            assert_eq!(final_id(), generation);
            assert_eq!(file_state(&published_path), published);
            assert_eq!(file_state(&journal_path), pending);
            assert_eq!(
                run(CopyMode::Resume).unwrap(),
                Receipt::ObservedCopySourceRetained
            );
            assert_eq!(final_id(), generation);
            assert_eq!(file_state(&published_path), published);
            let completed = file_state(&journal_path);
            assert_eq!(completed.0, pending.0);
            assert!(pending.1.ends_with(b" ready\n"));
            // The v1 owner adds one SHA-256(body), space, body, LF frame.
            let observed_frame: &[u8] =
                b"604cee807f644af47487bf2bbab442b94212ac5119f36f995f78e9e4694dae8c observed\n";
            assert_eq!(
                completed.1.strip_prefix(pending.1.as_slice()),
                Some(observed_frame),
            );
        } else {
            assert_eq!(result.unwrap(), Receipt::ObservedCopySourceRetained);
        }
        let observed = OpenOptions::new()
            .read(true)
            .share_mode(3)
            .custom_flags(OPEN_DIR_OR_FILE)
            .open(&final_tree)
            .unwrap();
        let id = id_for(&observed).unwrap();
        let published = file_state(&published_path);
        let record = file_state(&journal_path);
        assert_eq!(
            run(CopyMode::Resume).unwrap(),
            Receipt::AlreadyObservedCopySourceRetained
        );
        let same = OpenOptions::new()
            .read(true)
            .share_mode(3)
            .custom_flags(OPEN_DIR_OR_FILE)
            .open(&final_tree)
            .unwrap();
        assert_eq!(id_for(&same).unwrap(), id);
        assert_eq!(file_state(&published_path), published);
        assert_eq!(file_state(&journal_path), record);
        assert_eq!(
            fs::read(&sample).unwrap(),
            b"output owned by this fixture producer"
        );
        let after = OpenOptions::new().read(true).open(&sample).unwrap();
        assert_eq!(id_for(&after).unwrap(), original_id);
        assert_eq!(after.metadata().unwrap().last_write_time(), original_mtime);

        // A source can change without a new identity, size or modification time.
        if suffix == "locked-before-rename" {
            let before = after.metadata().unwrap();
            drop(after);
            OpenOptions::new()
                .write(true)
                .open(&sample)
                .unwrap()
                .write_all(b"X")
                .unwrap();
            OpenOptions::new()
                .write(true)
                .open(&sample)
                .unwrap()
                .set_times(fs::FileTimes::new().set_modified(before.modified().unwrap()))
                .unwrap();
            let changed = file_state(&sample);
            let changed_metadata = fs::metadata(&sample).unwrap();
            assert_eq!(changed.0, original_id);
            assert_eq!(changed_metadata.len(), before.len());
            assert_eq!(changed_metadata.last_write_time(), original_mtime);
            assert_eq!(
                changed.1.as_slice(),
                b"Xutput owned by this fixture producer"
            );

            assert!(matches!(run(CopyMode::Resume), Err(Stop::SourceChanged)));
            assert_eq!(file_state(&sample), changed);
            assert_eq!(id_for(&attr_pin(&final_tree).unwrap()).unwrap(), id);
            assert_eq!(file_state(&published_path), published);
            assert_eq!(file_state(&journal_path), record);
            println!("ORCHE_CALLER_PASS changed_source_content");
        }
        println!("ORCHE_CALLER_PASS {suffix}");
    }
    println!("ORCHE_CALLER_PASS private_existing_leaf_does_not_confer_authority");
}
