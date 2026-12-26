use orche_windows_entry_contract::{EntryPlan, child_exit_bits};
use std::ffi::OsString;
use std::path::Path;

#[test]
fn fixed_bundle_relative_members_and_python_flags() {
    let plan = EntryPlan::new([OsString::from("other-program.exe")]);
    assert_eq!(plan.interpreter_relative(), Path::new("python/python.exe"));
    assert_eq!(plan.python_flags(), ["-I", "-B"]);
    assert_eq!(plan.launcher_relative(), Path::new("launch.py"));
    assert!(plan.interpreter_relative().is_relative());
    assert!(plan.launcher_relative().is_relative());
    assert_eq!(
        plan.installer_arguments(),
        [OsString::from("other-program.exe")]
    );
}

#[test]
fn argument_values_and_order_are_not_reparsed() {
    let expected = [
        OsString::from("--clients"),
        OsString::from("codex"),
        OsString::from(""),
        OsString::from("a b"),
        OsString::from("a\"b"),
        OsString::from("C:\\folder with spaces\\"),
        OsString::from("\u{0442}\u{0435}\u{0441}\u{0442}\u{4e2d}"),
        OsString::from("--"),
        OsString::from("--help"),
    ];
    assert_eq!(
        EntryPlan::new(expected.clone()).installer_arguments(),
        expected
    );
    assert!(EntryPlan::new([]).installer_arguments().is_empty());
}

#[cfg(windows)]
#[test]
fn non_unicode_windows_argument_is_preserved() {
    use std::os::windows::ffi::OsStringExt;
    let argument = OsString::from_wide(&[0xd800, 0x005c, 0x0020]);
    assert_eq!(
        EntryPlan::new([argument.clone()]).installer_arguments(),
        [argument]
    );
}

#[test]
fn full_windows_exit_code_bits_are_preserved() {
    for (reported, expected) in [
        (0, 0),
        (2, 2),
        (255, 255),
        (256, 256),
        (i32::MIN, 0x8000_0000),
        (-1, 0xffff_ffff),
    ] {
        assert_eq!(child_exit_bits(reported), expected);
    }
}
