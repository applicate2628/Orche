"""Regression tests for the allowlist-aware publication leak-scanner.

Drives the REAL scanner (`check-publication-safety.py`, both the Claude and
Codex byte-identical-logic copies) via its production `--cached` staged-scan
mode against a throwaway git repo, asserting EXIT CODES (the scanner contract:
exit 1 = BLOCK a leak marker was found; exit 0 = PASS clean). Exit-code
assertions are robust to multi-pattern double-fire (MF7).

Coverage:
  - must-BLOCK rows: concrete Windows/MSYS/macOS user homes (incl. lowercase
    drive, forward-slash, the MSYS-dead leading-slash forms), dev/work/projects
    roots, exact-vs-substring example tokens (`username2`, `meadow`), every
    non-path secret/transcript marker, and secret-combined-with-allowed-token
    lines (MF3).
  - must-PASS rows: every placeholder form, all 8 ALLOWED_USER_TOKENS,
    `%USERPROFILE%` / `%USERNAME%` / `$HOME` / `${...}`, `C:\\Windows\\...`,
    `C:\\Program Files\\...`, and generic prose.
  - Wave A audit pins: Anthropic credential-material content rows (synthetic
    token, env-key assignment) BLOCK while a prose prefix mention PASSes; the
    credential FILENAME blocks in every casing; and the scanner's own source
    passes only under its own filename (self-exemption keyed, no general hole).
  - F7 pins (2026-07-27, delimiter-class over-breadth): a private-field
    assignment, a private call, a secrets-mount path value, a documentation
    placeholder, and an underscored C# DI member access all PASS -- none
    contains a secret, and all five measured BLOCKING against the
    un-narrowed `[^[:alnum:][:space:]]` delimiter class before this fix.

MF6 (gate safety): this test file is itself scanned by the publication gate, so
it must contain NO machine-local-path literal that the scanner would flag. Every
flaggable path is therefore ASSEMBLED AT RUNTIME from fragments (drive letter,
separator, root word, and segment kept as separate string pieces joined by
`_join`), so no complete flaggable path token ever appears as a literal in the
tracked source. A self-test (`test_this_test_file_is_gate_safe`) imports the
reference `find_machine_paths` and asserts this file has zero flaggable lines.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import ctypes
import dataclasses
import importlib.util
import json
import hashlib
import inspect
import io
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import pytest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL_SCANNER = REPO_ROOT / "scripts" / "universal-hooks" / "scripts" / "check-publication-safety.py"
CODEX_SCANNER = REPO_ROOT / "src.codex" / "skills" / "lead" / "scripts" / "check-publication-safety.py"
CLAUDE_SCANNER = REPO_ROOT / 'adapters/claude' / "agents" / "scripts" / "check-publication-safety.py"
CODEX_REF = REPO_ROOT / "src.codex" / "skills" / "lead" / "hooks" / "check-machine-local-path.py"
PUSH_GATE = REPO_ROOT / "src.codex" / "skills" / "lead" / "scripts" / "check-git-push-gate.py"
SCANNERS = (CODEX_SCANNER, CLAUDE_SCANNER)

BACKSLASH = chr(92)  # keep the literal backslash out of source path literals


pytestmark = pytest.mark.usefixtures("isolated_standalone_review_modules")


def _join(*parts: str) -> str:
    """Concatenate fragments with no separator. Used so a complete flaggable
    path is only ever built at runtime, never present as a source literal."""
    return "".join(parts)


def _fixture_object_id(kind: str, data: bytes) -> str:
    return hashlib.sha1(f"{kind} {len(data)}\0".encode("ascii") + data).hexdigest()


def _git() -> str | None:
    from shutil import which
    return which("git")


def _linux_child_subreaper_state() -> int:
    libc = ctypes.CDLL(None, use_errno=True)
    state = ctypes.c_int()
    if libc.prctl(37, ctypes.byref(state), 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_GET_CHILD_SUBREAPER")
    return state.value


def _set_linux_child_subreaper_state(value: int) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, value, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_CHILD_SUBREAPER")


def _assert_batch_finding_lines(
    test: unittest.TestCase,
    output: str,
    rows: dict[str, str],
) -> None:
    """Every named blocking fixture must produce a finding on its fixture line."""
    for line, name in enumerate(rows, start=1):
        with test.subTest(row=name, line=line):
            test.assertRegex(output, rf"\bline={line}\b class=", f"{name!r} must report its fixture line")


def _load_find_machine_paths():
    spec = importlib.util.spec_from_file_location("_mlp_ref_test", str(CODEX_REF))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.find_machine_paths


@unittest.skipUnless(os.name == "nt", "native Windows scanner environment")
def test_windows_sync_scanner_keeps_direct_environment_domain():
    module = _load_canonical_scanner("_environment_sync_scanner")
    name = "N" * 129
    code = "import os,sys;print(os.getenv(sys.argv[1])==sys.argv[2])"
    result = module._run_windows_owned_process(
        [sys.executable, "-c", code, name, "SYNTHETIC"],
        text=True, timeout=5.0, env={name: "SYNTHETIC"},
    )
    assert result.returncode == 0 and result.stdout.strip() == "True"


@unittest.skipUnless(os.name == "nt", "native Windows scanner environment")
def test_windows_async_scanner_keeps_direct_environment_domain():
    import asyncio
    module = _load_canonical_scanner("_environment_async_scanner")
    name = "N" * 129
    code = "import os,sys;print(os.getenv(sys.argv[1])==sys.argv[2])"

    async def receive():
        process = await module._create_windows_owned_async_process(
            (sys.executable, "-c", code, name, "SYNTHETIC"),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            stdin=asyncio.subprocess.DEVNULL, env={name: "SYNTHETIC"},
        )
        try:
            output = await asyncio.wait_for(process.stdout.read(), 5.0)
            assert await asyncio.wait_for(process.wait(), 5.0) == 0
            assert output.strip() == b"True"
            assert process.job.settle(time.monotonic() + 5.0).complete
        finally:
            process.job.close()
            assert await process.close_io()

    asyncio.run(receive())


def _load_canonical_scanner(name: str):
    spec = importlib.util.spec_from_file_location(name, str(CANONICAL_SCANNER))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
    return mod


def _load_push_gate(name: str):
    script_dir = str(PUSH_GATE.parent)
    added = script_dir not in sys.path
    if added:
        sys.path.insert(0, script_dir)
    try:
        sys.modules.pop("hook_common", None)
        spec = importlib.util.spec_from_file_location(name, str(PUSH_GATE))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(name, None)
        if added:
            sys.path.remove(script_dir)
    return mod


def _empty_history_proof(module, selection):
    object_ids = tuple(sorted(selection.object_oids))
    return module.HistoryProof(
        selection.expected_oids,
        object_ids,
        (),
        0,
        0,
        0,
        (),
        (),
        module._commit_set_digest(selection.expected_oids),
        module._oid_set_digest(b"object-set", object_ids),
        module._oid_set_digest(b"blob-set", ()),
        module._subject_set_digest(()),
        module._path_set_digest(()),
    )


# --- Row builders (assembled at runtime; no flaggable literal in source) ------
# Each entry is the file CONTENT to stage. Drive letters / separators / root
# words / segments are kept as fragments and joined so the tracked test source
# never contains a complete machine-local path token.

WIN = "C" + ":"            # "C:" assembled
WIN_D = "D" + ":"
WIN_LOWER = "c" + ":"
BS = BACKSLASH
FS = "/"
USERS = "Use" + "rs"       # "Users" split so the source has no `:\\Users` literal
users_lower = "use" + "rs"
REAL = "real" + "user"     # a concrete (non-allowed) username
DEV = "de" + "v"
WORK = "wo" + "rk"
PROJ = "proj" + "ects"
HOME = "ho" + "me"
ELL = chr(0x2026)          # "…" U+2026, kept out of source as pure-ASCII chr()


def block_rows() -> dict[str, str]:
    return {
        "b01_win_home": _join(WIN, BS, USERS, BS, REAL),
        "b02_win_home_deep": _join(WIN, BS, USERS, BS, REAL, BS, ".claude", BS, "agents"),
        "b03_win_home_lower": _join(WIN_LOWER, BS, users_lower, BS, "petya"),
        "b04_win_home_fwd": _join(WIN, FS, USERS, FS, REAL),
        "b05_dev_root": _join(WIN_D, BS, DEV, BS, "SomeOrg", BS, "SomeProj"),
        "b06_work_root": _join(WIN_D, BS, WORK, BS, "proj"),
        "b07_projects_root": _join(WIN, BS, PROJ, BS, "petya"),  # realistic name (see adjacent finding re: \x)
        "b08_posix_home": _join(FS, HOME, FS, "petya", FS, WORK),
        "b09_macos_home": _join(FS, USERS, FS, "petya", FS, "proj"),
        "b10_msys_home": _join(FS, "c", FS, USERS, FS, "petya", FS, "x"),
        "b11_msys_dev": _join(FS, "d", FS, DEV, FS, "SomeOrg"),
        "b12_token_substring_username2": _join(WIN, BS, USERS, BS, "username2"),
        "b13_token_substring_meadow": _join(WIN, BS, USERS, BS, "meadow"),
        # non-path secrets / transcript markers (assembled so no real secret literal sits in source)
        "b14_aws": "AKIA" + ("A" * 16),
        "b15_ghp": "ghp_" + ("a" * 36),
        "b16_password": "pass" + "word" + ": hunter2",
        "b17_bearer": "Bea" + "rer abc.def.ghi",
        "b18_timestamp": "[" + "12:34:56" + "] transcript line",
        "b19_human": "Hum" + "an: hello there",
        "b20_repl": ">>" + "> repl prompt",
        # MF3: a secret on a line that ALSO contains an allowed path token must STILL block.
        "b21_secret_plus_allowed": _join("pass", "word", ": hunter2  ", WIN, BS, USERS, BS, "<you>"),
        "b22_aws_plus_token": _join("AKIA", "A" * 16, " near ", WIN, BS, USERS, BS, "you"),
        # NEW (Change B): UNC host/share user homes -> concrete machine-local leak.
        "b23_unc_host": _join(BS, BS, "host", BS, USERS, BS, REAL),
        "b24_unc_share": _join(BS, BS, "srv", BS, "share", BS, USERS, BS, REAL),
        "b25_unc_deep_share": _join(BS, BS, "srv", BS, "share", BS, "sub", BS, USERS, BS, REAL),
        # NEW (Wave A audit): Anthropic credential-material content patterns
        # (assembled per MF6 so no trippable token literal sits in this source).
        "b26_sk_ant_token": _join("sk-", "ant-", "a" * 20),
        "b27_anthropic_key_assignment": _join("ANTHROPIC_", "API_", "KEY", "=", "x" * 8),
        # NEW (2026-07-26 value-shape fix): a real secret VALUE for each of the
        # 4 reworked patterns (password/secret/token/api-key) must still BLOCK
        # under the new anchor + value-shape requirement -- these are the
        # POSITIVE-direction fixtures the fix contract requires alongside the
        # negative (declaration) rows in pass_rows() below. Assembled per MF6
        # so no complete trigger literal sits contiguously in this source.
        "b28_secret_quoted_leak": _join("sec", "ret", " = ", '"', "a1b2c3d4e5f6g7h8ijk", '"'),
        "b29_token_quoted_leak": _join("to", "ken", " = ", '"', "a1b2c3d4e5f6g7h8ijk", '"'),
        "b30_apikey_quoted_leak": _join("api", "Key", " = ", '"', "AbCdEf123456ghijklmn", '"'),
        "b31_apikey_bare_digit_leak": _join("api", "_key", "=", "a1b2c3d4e5f6"),
        # Anchor-widening positive guard: a snake_case / camelCase / ALL-CAPS
        # identifier segment must still BLOCK with a real leak value present.
        # b34 also pins the case-sensitivity widening: the old `[Tt]oken`
        # never matched all-caps TOKEN at all (verified pre-fix, see the
        # implementer report), so this row is a coverage IMPROVEMENT, not
        # just a regression guard.
        "b32_access_token_snake_leak": _join("access", "_to", "ken", " = ", '"', "a1b2c3d4e5f6g7h8ijk", '"'),
        "b33_apiToken_camel_leak": _join("api", "To", "ken", " = ", '"', "a1b2c3d4e5f6g7h8ijk", '"'),
        "b34_AUTH_TOKEN_upper_leak": _join("AUTH", "_TO", "KEN", " = ", '"', "A1B2C3D4E5F6G7H8IJK", '"'),
        # NEW (2026-07-27 F1 fix): a quote-STYLE regression reproduced by
        # $security-reviewer -- the quoted branch used to match a literal `"`
        # only, so a SINGLE-quoted or BACKTICK-quoted leak of any length or
        # digit content passed clean (neither `'` nor `` ` `` is in the bare
        # alphabet either). This is the exact false-negative direction this
        # work item exists to close; single-quoted strings are Python's own
        # idiomatic style, and Python is this repo's hook language. Assembled
        # per MF6 so no complete trigger literal sits contiguously in source.
        "b35_token_single_quoted_leak": _join("to", "ken", " = ", "'", "a1b2c3d4e5f6g7h8ijkl", "'"),
        "b36_token_single_quoted_colon_leak": _join("to", "ken", ": ", "'", "a1b2c3d4e5f6g7h8ijkl", "'"),
        "b37_token_backtick_leak": _join("to", "ken", " = ", "`", "a1b2c3d4e5f6g7h8ijkl", "`"),
        "b38_password_single_quoted_leak": _join("pass", "word", " = ", "'", "a1b2c3d4e5f6g7h8ijkl", "'"),
        # NEW (2026-07-27 F2 fix): a quoted value below the flat 12-char floor
        # but WITH a digit used to pass clean even though the identical BARE
        # value blocks (quoting a real secret made it disappear). Fixed by
        # applying the same 5-chars-one-side-of-a-digit bare shape inside the
        # quote/delimiter too. `Summ3r2024` is the reviewer's own example.
        "b39_password_quoted_short_digit_leak": _join("pass", "word", " = ", '"', "Summ3r2024", '"'),
        "b40_token_quoted_short_digit_leak": _join("to", "ken", " = ", '"', "short123", '"'),
        # F4 regression pin: the effective bare floor is 10 chars (not the 6-char
        # nominal floor) when the digit sits centered, because the digit must
        # fall with >=5 chars on ONE side. `abcd5efghi` (10 chars, 4-and-5 split
        # around the digit) is the shortest centered-digit value that still
        # blocks; see the matching pass_rows() pin for the 9-char value that
        # stays clean. Assembled per MF6.
        "b41_token_centered_digit_floor_ten": _join("to", "ken", " = ", "abcd5efghi"),
        "b42_callable_then_later_leak": _join(
            "to", "ken", " = ", "FactoryV1", "(); ",
            "pass", "word", " = ", "A1B2C3D4E5F6",
        ),
        "b43_public_key_token_identity": _join(
            "publicKey", "To", "ken", "=", '"', "0011223344556677", '"',
        ),
        "b44_low_entropy_token": _join("to", "ken", "=", "'", "A" * 12, "'"),
        "b45_low_entropy_access_token": _join(
            "access", "To", "ken", "=", "'", "A" * 12, "'",
        ),
        "b46_tab_token": _join("to", "ken", "\t=\t", "'", "A" * 12, "'"),
        "b47_near_name_token": _join(
            "myPublicKey", "To", "ken", "=", "'", "A" * 12, "'",
        ),
        "b48_bearer": _join("Bea", "rer ", "abcdefghijklmnop"),
        "b49_tab_bearer": _join("Bea", "rer\t", "abcdefghijklmnop"),
        "b50_key_envelope": _join("BEGIN ", "PRIVATE ", "KEY"),
        "b51_binary_machine_path": _join(
            "D", ":", BS, "dev", BS, "synthetic", BS, "build.txt",
        ),
        "b52_nonidentifier_plus_call_suffix": _join(
            "to", "ken", " = ", "A1B2C3D4E5F6", "+", "(", ")",
        ),
        "b53_callable_then_same_family_leak": _join(
            "to", "ken", " = ", "FactoryV1", "(); ",
            "to", "ken", " = ", "A1B2C3D4E5F6",
        ),
    }


def pass_rows() -> dict[str, str]:
    return {
        "p01_angle_name": _join(WIN, BS, USERS, BS, "<name>"),
        "p02_angle_you": _join(WIN, BS, USERS, BS, "<you>"),
        "p03_ellipsis": _join(WIN, BS, USERS, BS, "..."),
        "p04_token_you": _join(WIN, BS, USERS, BS, "you"),
        "p05_token_user": _join(WIN, BS, USERS, BS, "user"),
        "p06_token_username": _join(WIN, BS, USERS, BS, "username"),
        "p07_token_name": _join(WIN, BS, USERS, BS, "name"),
        "p08_token_test": _join(WIN, BS, USERS, BS, "test"),
        "p09_token_example": _join(WIN, BS, USERS, BS, "example"),
        "p10_token_me": _join(WIN, BS, USERS, BS, "me"),
        "p11_token_x": _join(WIN, BS, USERS, BS, "x"),
        "p12_userprofile": "%USER" + "PROFILE%",
        "p13_username_var": _join(WIN, BS, USERS, BS, "%USER" + "NAME%"),
        "p14_home_var": "$" + "HOME",
        "p15_brace_var": "$" + "{CLAUDE_PROJECT_DIR}",
        "p16_user_brace_var": _join(WIN, FS, USERS, FS, "$" + "{USER}"),
        "p17_windows_dir": _join(WIN, BS, "Windows", BS, "System32", BS, "drivers"),
        "p18_program_files": _join(WIN, BS, "Program Files", BS, "App"),
        "p19_prose": "This prose mentions Users and home directories generically.",
        # NEW (Change B): UNC placeholder + allowed token must PASS.
        "p20_unc_angle_you": _join(BS, BS, "host", BS, USERS, BS, "<you>"),
        "p21_unc_token_you": _join(BS, BS, "host", BS, USERS, BS, "you"),
        "p22_unc_ellipsis_doc": _join(BS, BS, "host", BS, USERS, BS, "..."),
        # NEW (Change A): U+2026 ellipsis placeholder in every form must PASS.
        "p23_u2026_backslash": _join(WIN, BS, USERS, BS, ELL),
        "p24_u2026_forward": _join(WIN, FS, USERS, FS, ELL),
        "p25_u2026_macos": _join(FS, USERS, FS, ELL),
        "p26_u2026_bare": _join("see ", ELL, " here"),
        "p27_mixed_dot_ellipsis": _join(WIN, FS, USERS, FS, ".", ELL, "."),
        "p28_u2026_unc": _join(BS, BS, "host", BS, USERS, BS, ELL),
        # SELF-FLOOD GUARDS (C5): an ESCAPED Windows-path JSON literal and a
        # UNC-with-"..." doc literal must BOTH stay exit-0 (the left-anchor +
        # host-label guard rejects the drive-prefixed \\Users\\, the ellipsis
        # filter clears the "..." segment). These are the exact shapes that the
        # commit ADDING these rows would otherwise self-trip the scanner with.
        "p29_json_escaped_literal": _join('"', WIN, BS, BS, USERS, BS, BS, "test", '"'),
        "p30_unc_doc_ellipsis_literal": _join(BS, BS, "host", BS, USERS, BS, "..."),
        # NEW (Wave A audit): a PROSE mention of the credential-token prefixes
        # (no actual token value, no assignment) must stay publishable.
        "p31_credential_prefix_prose": _join(
            "docs discuss the sk-", "ant- token prefix and the ANTHROPIC_",
            " env prefix without any concrete value",
        ),
        # NEW (2026-07-26 value-shape fix): the exact false-positive
        # reproduction -- C# parameter/field DECLARATIONS with no secret
        # present -- must PASS under the new value-shape requirement. These
        # were the reported false-positive rows, measured BLOCKING (exit 1)
        # against the un-fixed scanner before this fix landed. Kept as plain
        # literals (not MF6-obfuscated): neither `default` nor `config.ApiKey`
        # contains a digit or a quote, so no contiguous trigger exists here
        # even pre-obfuscation -- that absence IS the fix being exercised.
        "p32_cancellationToken_param_default": "public async Task RunAsync(CancellationToken cancellationToken = default)",
        "p33_cancellationToken_var_default": "public Task StopAsync(CancellationToken token = default) => Task.CompletedTask;",
        "p34_apikey_member_access": "private readonly string apiKey = config.ApiKey;",
        # Declaration-value shapes named explicitly in the fix contract: none
        # of these bare keywords contains a digit, so the value-shape
        # requirement rejects all of them regardless of the identifier anchor.
        "p35_token_null": "let token = null;",
        "p36_token_none": "token = None",
        "p37_token_nil": "var token = nil",
        "p38_token_undefined": "let token = undefined;",
        "p39_token_empty_string": 'token = ""',
        "p40_token_end_of_line": "token =",
        "p41_token_await_call": "var token = await GetTokenAsync(ct);",
        # Declaration-value negative for the other 2 reworked patterns
        # (token/api-key already covered above): neither bare `null` contains
        # a digit, so both stay clean under the same value-shape requirement.
        "p43_password_declaration": "var password = null;",
        "p44_secret_declaration": "var secret = null;",
        # Anchor rejects the keyword as an incidental substring of an
        # unrelated identifier with no segment boundary before it, even when
        # a real leak-shaped value follows. Assembled per MF6.
        "p42_anchor_incidental_myatoken": _join("my", "a", "to", "ken", " = ", '"', "a1b2c3d4e5f6g7h8ijk", '"'),
        # NEW (2026-07-27 F1 fix guard): the SAME declaration shapes as
        # p35-p38, now in SINGLE-quoted and BACKTICK-quoted form, must stay
        # clean under the new delimiter-class branch -- it must not become a
        # blanket "anything quoted blocks" rule. Kept as plain literals (not
        # MF6-obfuscated): none of `default` / `None` / `null` / `ghp_xxxx`
        # contains a digit, so no contiguous trigger exists even pre-fix.
        "p45_token_single_quoted_default": "token = 'default'",
        "p46_token_single_quoted_none": "token = 'None'",
        "p47_token_single_quoted_null": "token = 'null'",
        "p48_token_backtick_default": "token = `default`",
        "p49_token_single_quoted_ghp_example": "token = 'ghp_xxxx'",
        # F4 regression pin (see the matching b41 in block_rows()): a digit
        # centered in a 9-char value (4 chars before, 4 after) stays clean --
        # the effective floor is 10, not the nominal 6, when the digit cannot
        # land with >=5 chars on either side. Plain literal: 9 chars total
        # with no quote/keyword-adjacency trigger beyond this value shape.
        "p50_token_centered_digit_below_floor": "token = abcd5efgh",
        # NEW (2026-07-27 F7 fix): the delimiter class from the F1 fix
        # (`[^[:alnum:][:space:]]`) matched far more than quote characters --
        # identifier and statement punctuation too (`_ ( [ { < . / ; , -`),
        # which C-family/scripting code supplies a CLOSING member of for free.
        # These four rows are the exact false-positive reproduction (none
        # contains any secret): a private-field assignment, a private call, a
        # path-valued config line, and a documentation placeholder. All four
        # measured BLOCKING against the un-narrowed class before this fix
        # landed; the delimiter class was narrowed to exclude identifier and
        # statement punctuation so all four now PASS. Kept as plain literals
        # (no MF6 obfuscation needed): none contains a digit, so no
        # contiguous trigger exists even pre-fix.
        "p51_private_field_assignment": "token = _refreshTokenValue;",
        "p52_private_call_no_args": "token = _load_token_value()",
        "p53_secrets_mount_path_value": "password: /run/secrets/db_password",
        "p54_doc_placeholder_angle_upper": "api_key = <YOUR_API_KEY>",
        # The finding in one line: idiomatic C# dependency-injection member
        # access with a leading underscore on the field. p34 above
        # (`apiKey = config.ApiKey;`) only stayed clean because `config` has
        # no underscore -- this row is the same member-access shape with the
        # underscore the admission fixture happened to omit.
        "p55_csharp_di_underscored_member_access": "apiKey = _configuration.ApiKey;",
        "p56_digit_bearing_callable": _join(
            "to", "ken", " = ", "_LedgerInvocationTokenV1", "(", "...", ")",
        ),
        "p57_digit_bearing_member_callable": _join(
            "to", "ken", " = ", "FactoryV1", ".", "make", "(", ")",
        ),
    }


def public_token_reproduction_rows() -> dict[str, str]:
    return {
        "port-slots": _join(
            "to", "ken", "=", '"',
            "ZIMP_RUN_MANIFEST_TERMINAL_PORT_SLOTS_INVALID", '"',
        ),
        "orientations": _join(
            "to", "ken", "=", '"',
            "ZIMP_RUN_MANIFEST_TERMINAL_ORIENTATIONS_INVALID", '"',
        ),
        "partition-certificate": _join(
            "ZIMP_ENDPOINT_PARTITION_SUCCESS_TO", "KEN = ", '"',
            "ZIMP_ENDPOINT_PARTITION_OK_IMMUTABLE_CERTIFICATE", '"',
        ),
    }


def public_token_annotation(comment: str = "#") -> str:
    return f"{comment} orchestrarium:public-" + "token"


@unittest.skipIf(_git() is None, "needs git on PATH")
class TestPublicationSafetyScanner(unittest.TestCase):
    def _run_staged_transition(
        self,
        before: dict[str, str],
        after: dict[str, str | None],
        *,
        renames: tuple[tuple[str, str], ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        git = _git()
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run([git, "init", "-q", repo], check=True, capture_output=True)
            subprocess.run(
                [git, "-C", repo, "config", "user.email", "t@t"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [git, "-C", repo, "config", "user.name", "t"],
                check=True,
                capture_output=True,
            )
            for relative, content in before.items():
                path = repo / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            subprocess.run([git, "-C", repo, "add", "-A"], check=True, capture_output=True)
            subprocess.run(
                [git, "-C", repo, "commit", "-q", "--allow-empty", "-m", "base"],
                check=True,
                capture_output=True,
            )
            for old, new in renames:
                (repo / new).parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    [git, "-C", repo, "mv", "--", old, new],
                    check=True,
                    capture_output=True,
                )
            for relative, content in after.items():
                path = repo / relative
                if content is None:
                    path.unlink()
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            subprocess.run([git, "-C", repo, "add", "-A"], check=True, capture_output=True)
            return subprocess.run(
                [sys.executable, str(CANONICAL_SCANNER)],
                cwd=repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

    def _run_cached(
        self,
        scanner: Path,
        content: str,
        env_overrides: dict | None = None,
        filename: str = "fixture.txt",
    ) -> int:
        """Stage `content` as a file in a throwaway repo and run the REAL scanner
        in its production --cached tracked mode (cwd = the throwaway repo). The
        scanner resolves its allowlist owner via its own absolute source path, so
        it uses the real reference hook regardless of cwd. Returns the exit code."""
        return self._run_cached_full(scanner, content, env_overrides=env_overrides, filename=filename)[0]

    def _run_cached_full(
        self,
        scanner: Path,
        content: str,
        env_overrides: dict | None = None,
        filename: str = "fixture.txt",
    ) -> tuple[int, str]:
        """Same as `_run_cached` but also returns stdout, for tests that must
        inspect the scanner's own self-reported RESULT text (2026-07-26
        hardening: check-git-push-gate.py step 8 branch (b) now keys on this
        text, not just the exit code)."""
        proc = self._run_cached_process(scanner, content, env_overrides=env_overrides, filename=filename)
        return proc.returncode, proc.stdout

    def _run_cached_process(
        self,
        scanner: Path,
        content: str,
        env_overrides: dict | None = None,
        filename: str = "fixture.txt",
    ) -> subprocess.CompletedProcess[str]:
        """Run one real cached scan and retain both output channels for callers."""
        git = _git()
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([git, "init", "-q", td], check=True, capture_output=True)
            subprocess.run([git, "-C", td, "config", "user.email", "t@t"], check=True, capture_output=True)
            subprocess.run([git, "-C", td, "config", "user.name", "t"], check=True, capture_output=True)
            fixture = Path(td) / filename
            fixture.parent.mkdir(parents=True, exist_ok=True)
            fixture.write_text(content + "\n", encoding="utf-8")
            subprocess.run([git, "-C", td, "add", filename], check=True, capture_output=True)
            env = dict(os.environ)
            if env_overrides:
                env.update(env_overrides)
            proc = subprocess.run(
                [sys.executable, str(scanner)],
                cwd=td,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
            )
            return proc

    def _run_cached_batch_full(
        self,
        scanner: Path,
        rows: dict[str, str],
    ) -> tuple[int, str]:
        """Stage one named fixture row per line and retain scanner findings."""
        proc = self._run_cached_process(scanner, "\n".join(rows.values()))
        return proc.returncode, proc.stdout + proc.stderr

    def test_cached_batch_reports_each_fixture_line(self) -> None:
        rows = {
            "first": block_rows()["b01_win_home"],
            "second": block_rows()["b14_aws"],
        }
        rc, out = self._run_cached_batch_full(CODEX_SCANNER, rows)
        self.assertEqual(rc, 1)
        _assert_batch_finding_lines(self, out, rows)

    def _assert_cached_block_batch(self, scanner: Path, rows: dict[str, str]) -> None:
        rc, out = self._run_cached_batch_full(scanner, rows)
        self.assertEqual(rc, 1, f"{scanner.name} must BLOCK the fixture batch")
        _assert_batch_finding_lines(self, out, rows)

    def _assert_cached_pass_batch(self, scanner: Path, rows: dict[str, str]) -> None:
        rc, out = self._run_cached_batch_full(scanner, rows)
        self.assertEqual(rc, 0, f"{scanner.name} must PASS the fixture batch: {out!r}")

    def _run_cached_nothing_staged(self, scanner: Path) -> tuple[int, str]:
        """Run the scanner in a real repo with NOTHING staged at all -- the
        live-failure shape (2026-07-25/26): after a commit, the index equals
        HEAD, so `git diff --cached` is empty and the scanner examines nothing.
        Distinct from `_run_cached`, which always stages exactly one file."""
        git = _git()
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([git, "init", "-q", td], check=True, capture_output=True)
            subprocess.run([git, "-C", td, "config", "user.email", "t@t"], check=True, capture_output=True)
            subprocess.run([git, "-C", td, "config", "user.name", "t"], check=True, capture_output=True)
            proc = subprocess.run(
                [sys.executable, str(scanner)],
                cwd=td,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            return proc.returncode, proc.stdout

    def test_block_rows_exit_1(self) -> None:
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self._assert_cached_block_batch(scanner, block_rows())

    def test_pass_rows_exit_0(self) -> None:
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self._assert_cached_pass_batch(scanner, pass_rows())

    def test_digit_bearing_callable_passes_text_scan(self) -> None:
        fixture = pass_rows()["p56_digit_bearing_callable"]
        rc, out = self._run_cached_full(CANONICAL_SCANNER, fixture)
        self.assertEqual(rc, 0, out)

    def test_callable_does_not_hide_later_same_line_text_leak(self) -> None:
        fixture = block_rows()["b53_callable_then_same_family_leak"]
        proc = self._run_cached_process(CANONICAL_SCANNER, fixture)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("PS-FINDING-CONTENT", proc.stderr)

    def test_digit_bearing_member_callable_passes_text_scan(self) -> None:
        fixture = pass_rows()["p57_digit_bearing_member_callable"]
        rc, out = self._run_cached_full(CANONICAL_SCANNER, fixture)
        self.assertEqual(rc, 0, out)

    def test_nonidentifier_value_with_call_suffix_blocks_text_scan(self) -> None:
        fixture = block_rows()["b52_nonidentifier_plus_call_suffix"]
        proc = self._run_cached_process(CANONICAL_SCANNER, fixture)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("PS-FINDING-CONTENT", proc.stderr)

    def test_unannotated_public_protocol_tokens_remain_blocking(self) -> None:
        rows = public_token_reproduction_rows()
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner):
                self._assert_cached_block_batch(scanner, rows)

    def test_terminal_public_token_annotations_clear_source_candidates(self) -> None:
        rows = public_token_reproduction_rows()
        annotated = {
            "port-slots": rows["port-slots"] + "), " + public_token_annotation(),
            "orientations": rows["orientations"] + ", " + public_token_annotation(),
            "partition-certificate": (
                rows["partition-certificate"] + "; " + public_token_annotation("//")
            ),
            "single-quoted": _join(
                "to", "ken", " = '",
                "ZIMP_ENDPOINT_PARTITION_OK_IMMUTABLE_CERTIFICATE", "'; ",
                public_token_annotation(),
            ),
            "capital-token": _join(
                "CAPITAL_TO", "KEN = \"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ",
                public_token_annotation(),
            ),
        }
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner):
                self._assert_cached_pass_batch(scanner, annotated)

    def test_public_token_annotation_rejects_nonbinding_forms(self) -> None:
        value = public_token_reproduction_rows()["partition-certificate"]
        marker = public_token_annotation()
        cases = {
            "malformed": value + "; " + marker + "-extra",
            "embedded-string": value + '; "' + marker + '"',
            "detached": value + "\n" + marker,
            "nonterminal": value + "; " + marker + " trailing",
            "no-separator": value + marker,
            "mismatched-quotes": _join(
                "to", "ken", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE'; ", marker,
            ),
        }
        for name, fixture in cases.items():
            with self.subTest(name=name):
                proc = self._run_cached_process(CANONICAL_SCANNER, fixture)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("class=value-token", proc.stderr)

    def test_public_token_annotation_is_candidate_local_and_rejects_credentials(self) -> None:
        marker = public_token_annotation()
        public = public_token_reproduction_rows()["partition-certificate"]
        earlier_secret = _join(
            "to", "ken", "=\"A1B2C3D4E5F6G7H8IJK\"; ",
        )
        cases = {
            "two-assignments": earlier_secret + public + "; " + marker,
            "auth-camel": _join(
                "auth", "To", "ken", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ",
                marker,
            ),
            "access-snake": _join(
                "access_", "to", "ken", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ",
                marker,
            ),
            "api-acronym": _join(
                "API_TO", "KEN", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ",
                marker,
            ),
            "password-family": _join(
                "pass", "word", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ", marker,
            ),
            "secret-family": _join(
                "sec", "ret", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ", marker,
            ),
            "api-key-family": _join(
                "api_", "key", "=\"ZIMP_ENDPOINT_PARTITION_OK_CERTIFICATE\"; ", marker,
            ),
        }
        for name, fixture in cases.items():
            with self.subTest(name=name):
                proc = self._run_cached_process(CANONICAL_SCANNER, fixture)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("PS-FINDING-CONTENT", proc.stderr)

    def test_public_token_annotation_rejects_credential_purpose_components(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        cases = {
            "authentication": _join(
                "authentica", "tion", "To", "ken=\"", value, "\"; ", marker,
            ),
            "authorization": _join(
                "authoriza", "tion", "To", "ken=\"", value, "\"; ", marker,
            ),
            "authorisation-british": _join(
                "authorisa", "tion", "To", "ken=\"", value, "\"; ", marker,
            ),
            "csrf": _join(
                "cs", "rf", "To", "ken=\"", value, "\"; ", marker,
            ),
            "password-reset": _join(
                "pass", "word", "Reset", "To", "ken=\"", value, "\"; ", marker,
            ),
            "auth-existing": _join(
                "auth", "To", "ken=\"", value, "\"; ", marker,
            ),
            "access-existing": _join(
                "access_", "to", "ken=\"", value, "\"; ", marker,
            ),
            "api-existing": _join(
                "API_TO", "KEN=\"", value, "\"; ", marker,
            ),
        }
        for scanner in SCANNERS:
            for name, fixture in cases.items():
                with self.subTest(scanner=scanner, name=name):
                    proc = self._run_cached_process(scanner, fixture)
                    self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                    self.assertIn("class=value-token", proc.stderr)

    def test_public_token_annotation_rejects_separator_delimited_credential_components(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        cases = {
            "authorization-hyphen": f'authorization-token="{value}"; {marker}',
            "access-dot": f'access.token="{value}"; {marker}',
            "auth-underscore": f'auth_token="{value}"; {marker}',
        }
        for name, fixture in cases.items():
            with self.subTest(name=name):
                proc = self._run_cached_process(CANONICAL_SCANNER, fixture)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("class=value-token", proc.stderr)

    def test_public_token_annotation_rejects_concatenated_credential_cues(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        cases = {
            "access-prefix": f'accesstoken="{value}"; {marker}',
            "api-prefix": f'apitoken="{value}"; {marker}',
            "session-prefix": f'sessiontoken="{value}"; {marker}',
            "access-suffix": f'myaccesstoken="{value}"; {marker}',
            "api-prefix-with-middle": f'apiresponsetoken="{value}"; {marker}',
            "mixed-case": f'aPItoken="{value}"; {marker}',
            "underscore-prefix": f'config_accesstoken="{value}"; {marker}',
            "auth-compound": f'config_authclientToken="{value}"; {marker}',
            "camel-prefix": f'configAuthclientToken="{value}"; {marker}',
            "camel-prefix-alternate": f'myAuthclientToken="{value}"; {marker}',
            "credential-prefix-public-suffix": f'auth_authorshiptoken="{value}"; {marker}',
        }
        for scanner in (CANONICAL_SCANNER, *SCANNERS):
            for name, fixture in cases.items():
                with self.subTest(scanner=scanner, name=name):
                    proc = self._run_cached_process(scanner, fixture)
                    self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                    self.assertIn("class=value-token", proc.stderr)

    def test_public_token_annotation_preserves_lowercase_concatenated_public_names(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        rows = {
            "protocol": f'protocoltoken="{value}"; {marker}',
            "result": f'resulttoken="{value}"; {marker}',
            "embedded-api": f'rapidtoken="{value}"; {marker}',
            "embedded-api-long": f'capitaltoken="{value}"; {marker}',
            "authorship": f'authorshiptoken="{value}"; {marker}',
            "camel-authorship": f'configAuthorshipToken="{value}"; {marker}',
            "underscore-prefix": f'config_protocoltoken="{value}"; {marker}',
            "accessibility": f'config_accessibilitytoken="{value}"; {marker}',
        }
        for scanner in (CANONICAL_SCANNER, *SCANNERS):
            self._assert_cached_pass_batch(scanner, rows)

    def test_public_token_annotation_preserves_separator_delimited_noncredential_contexts(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        rows = {
            "namespace-dot": f'protocol.token="{value}"; {marker}',
            "namespace-hyphen": f'protocol-token="{value}"; {marker}',
            "earlier-prose": f'authorization - token="{value}"; {marker}',
        }
        self._assert_cached_pass_batch(CANONICAL_SCANNER, rows)

    def test_public_token_annotation_preserves_existing_credential_separator_boundaries(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        separators = (".", "-", "_", ":", "::", "/", "\\")
        for separator in separators:
            with self.subTest(separator=separator, kind="credential"):
                identifier = f"authorization{separator}token"
                unannotated = f'{identifier}="{value}"'
                annotated = f"{unannotated}; {marker}"
                baseline = self._run_cached_process(CANONICAL_SCANNER, unannotated)
                candidate = self._run_cached_process(CANONICAL_SCANNER, annotated)
                expected = baseline.returncode
                self.assertEqual(candidate.returncode, expected, candidate.stdout + candidate.stderr)
                if expected:
                    self.assertIn("class=value-token", candidate.stderr)

            with self.subTest(separator=separator, kind="public"):
                public = f'protocol{separator}token="{value}"; {marker}'
                rc, output = self._run_cached_full(CANONICAL_SCANNER, public)
                self.assertEqual(rc, 0, output)

            with self.subTest(separator=separator, kind="whitespace-boundary"):
                prose = f'authorization {separator} token="{value}"; {marker}'
                rc, output = self._run_cached_full(CANONICAL_SCANNER, prose)
                self.assertEqual(rc, 0, output)

        statement_boundary = f'authorization="ordinary"; token="{value}"; {marker}'
        rc, output = self._run_cached_full(CANONICAL_SCANNER, statement_boundary)
        self.assertEqual(rc, 0, output)

    def test_public_token_annotation_preserves_noncredential_components(self) -> None:
        marker = public_token_annotation()
        value = "PUBLIC_PROTOCOL_RESULT_MARKER"
        rows = {
            "plain": _join("to", "ken=\"", value, "\"; ", marker),
            "capital": _join("CAPITAL_TO", "KEN=\"", value, "\"; ", marker),
            "authorship": _join(
                "author", "ship", "To", "ken=\"", value, "\"; ", marker,
            ),
            "user-approved": _join(
                "userApprovedPublic", "To", "ken=\"", value, "\"; ", marker,
            ),
        }
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner):
                self._assert_cached_pass_batch(scanner, rows)

    def test_public_token_annotation_does_not_suppress_other_finding_classes(self) -> None:
        annotated = (
            public_token_reproduction_rows()["partition-certificate"]
            + "; "
            + public_token_annotation()
        )
        simple = block_rows()["b14_aws"] + "; " + annotated
        machine_path = block_rows()["b01_win_home"] + "; " + annotated

        simple_proc = self._run_cached_process(CANONICAL_SCANNER, simple)
        self.assertEqual(simple_proc.returncode, 1, simple_proc.stdout + simple_proc.stderr)
        self.assertIn("class=simple-", simple_proc.stderr)

        path_proc = self._run_cached_process(CANONICAL_SCANNER, machine_path)
        self.assertEqual(path_proc.returncode, 1, path_proc.stdout + path_proc.stderr)
        self.assertIn("class=machine-path", path_proc.stderr)

    def test_clean_repo_exits_0(self) -> None:
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self.assertEqual(self._run_cached(scanner, "nothing machine-local here"), 0)

    def test_clean_nonempty_scan_reports_tracked_examined_count(self) -> None:
        # 2026-07-26 hardening (D2/S6): a REAL clean scan over a non-empty
        # staged set must self-report a distinguishable "tracked, examined N
        # files" result -- this is the exact text check-git-push-gate.py's
        # SCAN_CLEAN_TRACKED_REGEX matches against tool OUTPUT.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                rc, out = self._run_cached_full(scanner, "nothing machine-local here")
                self.assertEqual(rc, 0)
                self.assertIn("publication-safety: clean (tracked, examined 1 file)", out)

    def test_staged_jsonl_append_ignores_unchanged_historical_machine_path(self) -> None:
        historical = _join('{"path":"', WIN_D, BS, DEV, BS, "historical", '"}\n')
        appended = historical + '{"event":"clean-append"}\n'
        proc = self._run_staged_transition(
            {"logs/agent-runs.jsonl": historical},
            {"logs/agent-runs.jsonl": appended},
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_staged_modified_machine_path_reports_new_postimage_line(self) -> None:
        added_path = _join(WIN_D, BS, DEV, BS, "new-output")
        proc = self._run_staged_transition(
            {"notes.txt": "first\nthird\n"},
            {"notes.txt": "first\n" + added_path + "\nthird\n"},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertRegex(proc.stderr, r"\bline=2\b class=machine-path")

    def test_staged_modified_old_secret_still_blocks_full_postimage(self) -> None:
        leak = _join("to", "ken", " = ", "'", "A1B2C3D4E5F6", "'")
        proc = self._run_staged_transition(
            {"settings.txt": leak + "\nold\n"},
            {"settings.txt": leak + "\nnew\n"},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertRegex(proc.stderr, r"\bline=1\b class=value-token")

    def test_staged_remediation_still_checks_unrelated_changes(self) -> None:
        marker = "A" * 12
        previous = _join("to", "ken=", "'", marker, "'") + "\n"
        before = {"old.txt": previous, "settings.txt": previous + "keep\n"}
        cleanup = {"old.txt": None, "settings.txt": "keep\n"}
        clean = self._run_staged_transition(before, cleanup)
        self.assertFalse(marker in clean.stdout + clean.stderr)
        self.assertEqual(clean.returncode, 0)
        self.assertIn("tracked, examined 1 file", clean.stdout)

        added = block_rows()["b39_password_quoted_short_digit_leak"]
        mixed = self._run_staged_transition(before, {**cleanup, "extra.txt": added})
        self.assertFalse(marker in mixed.stdout + mixed.stderr)
        self.assertEqual(mixed.returncode, 1)
        self.assertEqual(mixed.stdout, "")
        self.assertIn("locator=extra.txt", mixed.stderr)
        self.assertIn("class=value-password", mixed.stderr)

    def test_staged_pure_rename_ignores_historical_machine_path(self) -> None:
        historical = _join(WIN_D, BS, DEV, BS, "historical") + "\n"
        proc = self._run_staged_transition(
            {"archive/old.txt": historical},
            {"archive/new.txt": historical},
            renames=(("archive/old.txt", "archive/new.txt"),),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_staged_rename_old_secret_still_blocks_full_postimage(self) -> None:
        leak = _join("to", "ken", " = ", "'", "A1B2C3D4E5F6", "'") + "\n"
        proc = self._run_staged_transition(
            {"old.txt": leak},
            {"renamed.txt": leak},
            renames=(("old.txt", "renamed.txt"),),
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertRegex(proc.stderr, r"\bline=1\b class=value-token")

    def test_staged_added_historical_looking_file_scans_full_postimage(self) -> None:
        machine_path = _join(WIN_D, BS, DEV, BS, "archived-output") + "\n"
        proc = self._run_staged_transition(
            {},
            {"archive/2020/historical-session.txt": machine_path},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("class=machine-path", proc.stderr)

    def test_staged_destination_filename_always_checked(self) -> None:
        proc = self._run_staged_transition(
            {"notes.txt": "clean\n"},
            {".env": "clean\n"},
            renames=(("notes.txt", ".env"),),
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("class=filename-env", proc.stderr)

    def test_staged_ordinary_locator_is_encoded_with_index(self) -> None:
        machine_path = _join(WIN_D, BS, DEV, BS, "new-output") + "\n"
        proc = self._run_staged_transition(
            {},
            {"logs/agent runs.jsonl": machine_path},
        )
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn(
            "kind=tracked-blob locator=logs%2Fagent%20runs.jsonl "
            "staged-index=1 line=1 class=machine-path",
            proc.stderr,
        )

    def test_untrusted_finding_locator_never_emitted(self) -> None:
        unsafe = _join("logs/to", "ken=A1B2C3D4E5F6.txt")
        machine_path = _join(WIN_D, BS, DEV, BS, "new-output") + "\n"
        proc = self._run_staged_transition({}, {unsafe: machine_path})
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("kind=tracked-blob locator=redacted staged-index=1", proc.stderr)
        self.assertNotIn(unsafe, proc.stdout + proc.stderr)

    def test_staged_clean_receipt_shape_unchanged(self) -> None:
        proc = self._run_staged_transition({}, {"clean.txt": "clean\n"})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(
            proc.stdout,
            "publication-safety: clean (tracked, examined 1 file)\n",
        )
        gate = _load_push_gate("_staged_clean_receipt_consumer")
        observed = gate.parse_publication_safety_observation(proc.stdout)
        self.assertEqual(observed.kind, "legacy-nonauthorizing")

    def test_staged_malformed_name_status_fails_closed(self) -> None:
        module = _load_canonical_scanner("_staged_malformed_name_status")
        malformed = subprocess.CompletedProcess([], 0, stdout=b"M\0unterminated", stderr=b"")
        with mock.patch.object(module, "_run_git", return_value=malformed):
            with self.assertRaises(RuntimeError):
                module._tracked_files()

    def test_staged_type_change_without_verified_index_entry_fails_closed(self) -> None:
        module = _load_canonical_scanner("_staged_type_change")
        type_change = subprocess.CompletedProcess([], 0, stdout=b"T\0node\0", stderr=b"")
        with mock.patch.object(module, "_run_git", return_value=type_change):
            with self.assertRaises(RuntimeError):
                module._tracked_files()

    def test_staged_line_coordinates_only_narrow_matching_boundaries(self) -> None:
        module = _load_canonical_scanner("_staged_coordinate_parity")
        response = subprocess.CompletedProcess([], 0, stdout=b"M\0node\0", stderr=b"")
        for blob, expected in ((b"old\r\nnew\n", frozenset({2})),
                               (b"old\x0bmore\nnew\n", None)):
            with (
                self.subTest(expected=expected),
                mock.patch.object(module, "_run_git", return_value=response),
                mock.patch.object(module, "_staged_index_binding", return_value=("100644", "b" * 40, b"node")),
                mock.patch.object(module, "_staged_post_image", return_value=blob),
                mock.patch.object(module, "_staged_blob_oid", return_value="a" * 40),
                mock.patch.object(module, "_staged_added_line_numbers", return_value=frozenset({2})),
            ):
                self.assertEqual(module._tracked_files()[2]["node"], expected)

    def test_path_and_staged_binary_content_uses_shared_classifier(self) -> None:
        module = _load_canonical_scanner("_scan_shared_binary_modes")
        path = "fixture.bin"
        blob = b"\0ordinary"
        finding = module.Finding("PS-FINDING-CONTENT", "history-blob", "", 1, "fixture")
        for mode in ("path", "tracked"):
            options = {"machine_path_lines_by_path": {path: None}} if mode == "tracked" else {}
            with self.subTest(mode=mode), mock.patch.object(
                module, "_binary_content_hits", return_value=[finding],
            ) as classifier:
                outcome = module._scan_content_blobs(mode, [path], {path: blob}, lambda _: [], **options)
                classifier.assert_called_once()
                self.assertEqual(outcome.kind, "findings")
                self.assertEqual(outcome.findings[0].subject_kind, mode + "-blob")

    def test_staged_modified_diff_failure_fails_closed(self) -> None:
        module = _load_canonical_scanner("_staged_diff_failure")
        old_oid, new_oid = "1" * 40, "2" * 40
        calls = (
            subprocess.CompletedProcess([], 0, stdout=b"M\0node\0", stderr=b""),
            subprocess.CompletedProcess([], 0, stdout=f"100644 {new_oid} 0\tnode\0".encode(), stderr=b""),
            subprocess.CompletedProcess([], 0, stdout=b"old\nnew\n", stderr=b""),
            subprocess.CompletedProcess([], 0, stdout=old_oid.encode() + b"\n", stderr=b""),
        )
        failure = subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"diff failed")
        for stop in (failure, KeyboardInterrupt()):
            stdout, stderr = io.StringIO(), io.StringIO()
            with (
                self.subTest(stop=type(stop).__name__),
                mock.patch.object(module, "_repo_root", return_value=Path.cwd()),
                mock.patch.object(module, "_run_git", side_effect=(*calls, stop)) as git,
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(module.main([]), 2)
                self.assertEqual(git.call_args.args[0][-2:], [old_oid, new_oid])
                self.assertEqual(stdout.getvalue(), "")
                self.assertIn("PS-INPUT-REFUSAL", stderr.getvalue())
                if isinstance(stop, KeyboardInterrupt):
                    self.assertIn("reason=cancelled", stderr.getvalue())

    def test_nothing_staged_exits_0_but_reports_zero_examined(self) -> None:
        # THE LIVE FAILURE (2026-07-25/26): with nothing staged at all (the
        # ordinary post-commit state, where the index already equals HEAD),
        # the scan still exits 0 -- but it must be able to tell a caller that
        # it examined NOTHING, so an "examined 0" result is never mistaken for
        # a real pass. This is the exact defect the push-gate hardening closes:
        # an empty scan must never read as a pass.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                rc, out = self._run_cached_nothing_staged(scanner)
                self.assertEqual(rc, 0, "an empty staged set is not itself a finding")
                self.assertIn("examined 0 files", out)
                # And, just as importantly, it must NOT accidentally satisfy
                # the push gate's non-empty regex (`[1-9]\d*`).
                self.assertNotRegex(out, r"examined [1-9]\d* files?")

    def test_path_mode_clean_scan_reports_path_not_tracked(self) -> None:
        # The caller's relative file is diagnostic only, outside a Git worktree.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name), tempfile.TemporaryDirectory() as td:
                fixture = Path(td) / "clean.txt"
                fixture.write_text("nothing machine-local here\n", encoding="utf-8")
                env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
                env["GIT_CEILING_DIRECTORIES"] = str(Path(td).resolve().parent)
                proc = subprocess.run(
                    [sys.executable, "-B", str(scanner), "--path", fixture.name],
                    cwd=td, env=env, capture_output=True, text=True, encoding="utf-8",
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout.strip(), "publication-safety: clean (path, examined 1 file)")
                self.assertEqual(proc.stderr, "")

    def test_path_mode_directory_reports_actual_file_count_not_hardcoded_one(self) -> None:
        # Honesty regression (2026-07-26 adversarial-gate Finding 11a): a
        # `--path` argument naming a DIRECTORY with several files must report
        # the real count it walked, not a hardcoded "1" (the scan_files array
        # always holds exactly one entry -- the `--path` argument itself --
        # regardless of whether it names a file or a directory containing
        # many). Path mode can never satisfy the push gate regardless of
        # count (it is tagged "path", never "tracked"), so this was never a
        # security hole -- only a false record of what was scanned.
        git = _git()
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    subprocess.run([git, "init", "-q", td], check=True, capture_output=True)
                    fixture_dir = Path(td) / "fixtures"
                    fixture_dir.mkdir()
                    (fixture_dir / "a.txt").write_text("nothing machine-local here\n", encoding="utf-8")
                    (fixture_dir / "b.txt").write_text("also nothing machine-local here\n", encoding="utf-8")
                    proc = subprocess.run(
                        [sys.executable, str(scanner), "--path", str(fixture_dir)],
                        cwd=td,
                        capture_output=True, text=True, encoding="utf-8",
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertIn(
                        "publication-safety: clean (path, examined 2 files)", proc.stdout,
                        f"expected the real walked count (2), got: {proc.stdout!r}",
                    )

    def test_env_filename_blocks_even_without_secret_content(self) -> None:
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self.assertEqual(self._run_cached(scanner, "PUBLIC_VALUE=1", filename=".env"), 1)

    def test_secret_md_filename_blocks_in_any_casing_even_without_secret_content(self) -> None:
        # The credential-filename block is format-independent AND
        # case-insensitive: Windows (the pack's primary platform) has a
        # case-insensitive filesystem, so every casing of the staged
        # credential filename must block identically, innocuous content
        # included. (Filename assembled per MF6.)
        for scanner in SCANNERS:
            for filename in ("SECRET" + ".md", "secret" + ".md", "Secret" + ".md"):
                with self.subTest(scanner=scanner.parent.parent.name, filename=filename):
                    self.assertEqual(
                        self._run_cached(scanner, "innocuous release checklist notes", filename=filename),
                        1,
                        f"staged {filename!r} must BLOCK (exit 1) regardless of content",
                    )

    def test_scanner_file_itself_is_scanned_for_real_secret_content(self) -> None:
        # MF6 note: the local variable is deliberately named `leak` -- naming
        # it after the marker it holds would form an assignment line that is
        # itself a scanner trip when THIS file is staged.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                leak = "pass" + "word" + ": hunter2"
                self.assertEqual(
                    self._run_cached(
                        scanner,
                        f"nonpath_patterns=(\\n  {leak!r}\\n)",
                        filename="scripts/universal-hooks/scripts/check-publication-safety.py",
                    ),
                    1,
                )

    def test_scanner_file_allows_exact_intentional_regex_catalog_lines(self) -> None:
        # Catalog entries assembled per MF6: the marker phrases must never sit
        # contiguously in this tracked source, only in the staged fixture.
        catalog = "\n".join(
            [
                _join("re.compile(r\"BEGIN RSA PRIVATE", " KEY\"),"),
                _join("re.compile(r\"BEGIN OPENSSH PRIVATE", " KEY\"),"),
                _join("re.compile(r\"BEGIN PRIVATE", " KEY\"),"),
                _join("re.compile(r\"private", "_key\"),"),
                _join("re.compile(r\"secret", "_key\"),"),
            ]
        )
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self.assertEqual(
                    self._run_cached(
                        scanner,
                        catalog,
                        filename="scripts/universal-hooks/scripts/check-publication-safety.py",
                    ),
                    0,
                )

    def test_scanner_file_blocks_catalog_line_with_secret_comment(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self.assertEqual(
                    self._run_cached(
                        scanner,
                        _join("re.compile(r\"secret", "_key\"), # ", leak),
                        filename="scripts/universal-hooks/scripts/check-publication-safety.py",
                    ),
                    1,
                )

    def test_scanner_file_blocks_secret_suffix_on_other_intentional_prefixes(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        prefixes = (
            '_VALUE = "safe"  # ',
            '_DIGIT_SHAPE = "safe"  # ',
            '_QUOTED = "safe"  # ',
            '_BARE = "safe"  # ',
            "_KEYWORDS = ()  # ",
            "_VALUE_PATTERNS = ()  # ",
            '"""scanner docs"""  # ',
        )
        for scanner in SCANNERS:
            for prefix in prefixes:
                with self.subTest(scanner=scanner.parent.parent.name, prefix=prefix):
                    self.assertEqual(
                        self._run_cached(
                            scanner,
                            prefix + leak,
                            filename="scripts/universal-hooks/scripts/check-publication-safety.py",
                        ),
                        1,
                    )

    def test_scanner_own_source_passes_only_under_its_own_filename(self) -> None:
        # Gate self-block regression (Wave A audit): the REAL scanner source
        # must pass staged under its own filename (its pattern-catalog entries
        # and marker-bearing comments are its own intentional content), while
        # the SAME content staged under any other filename must still BLOCK --
        # the self-exemption is keyed to the scanner's filename and is not a
        # general hole.
        content = CODEX_SCANNER.read_text(encoding="utf-8")
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                self.assertEqual(
                    self._run_cached(
                        scanner, content,
                        filename="scripts/universal-hooks/scripts/check-publication-safety.py",
                    ),
                    0,
                    "scanner source under its own name must PASS (no gate self-block)",
                )
                self.assertEqual(
                    self._run_cached(scanner, content, filename="scripts/some-other-script.py"),
                    1,
                    "scanner source under any other name must still BLOCK",
                )


@unittest.skipIf(_git() is None, "needs git on PATH")
class TestPublicationSafetyWindowsRangeContainment(unittest.TestCase):
    def test_windows_range_and_explicit_source_emit_nonempty_v3_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            origin = root / "origin.git"
            repo = root / "repo"
            subprocess.run([_git(), "init", "-q", "--bare", str(origin)], check=True)
            subprocess.run([_git(), "init", "-q", "-b", "main", str(repo)], check=True)
            for key, value in (("user.email", "t@t"), ("user.name", "t")):
                subprocess.run([_git(), "-C", str(repo), "config", key, value], check=True)
            (repo / "clean.txt").write_text("clean content\n", encoding="utf-8")
            subprocess.run([_git(), "-C", str(repo), "add", "clean.txt"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "clean"], check=True)
            subprocess.run([_git(), "-C", str(repo), "remote", "add", "origin", str(origin)], check=True)
            tip = subprocess.run(
                [_git(), "-C", str(repo), "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()

            for extra, source in (((), "main"), (("--range-source", tip), tip)):
                with self.subTest(extra=extra):
                    result = subprocess.run(
                        [sys.executable, str(CANONICAL_SCANNER), "--range", "origin", "main", *extra],
                        cwd=repo, capture_output=True, text=True, encoding="utf-8",
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("clean (range, receipt=v3, commits=1,", result.stdout)
                    self.assertIn("messages=complete", result.stdout)
                    self.assertIn("history=complete", result.stdout)
                    self.assertIn(
                        f"remote=origin, dst=main, src={source}, tip={tip}", result.stdout
                    )


@unittest.skipUnless(os.name == "nt", "Windows Job ownership regression")
class TestPublicationSafetyWindowsJobOwnership(unittest.TestCase):
    def test_sync_owned_child_never_selects_foreign_reused_parent_pid(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_foreign_pid")
        foreign_pid = 2_147_483_000  # Synthetic only; termination is intercepted.
        owned_pid: list[int] = []
        termination_attempts: list[int] = []
        snapshots = 0
        real_popen = module.subprocess.Popen

        def record_owned_spawn(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            owned_pid.append(process.pid)
            return process

        def reused_parent_snapshot():
            nonlocal snapshots
            snapshots += 1
            if snapshots == 1:
                self.assertEqual(len(owned_pid), 1)
                return ((owned_pid[0], 0), (foreign_pid, owned_pid[0]))
            return ()

        with (
            mock.patch.object(module.subprocess, "Popen", side_effect=record_owned_spawn),
            mock.patch.object(
                module, "_windows_process_rows", side_effect=reused_parent_snapshot,
                create=True,
            ),
            mock.patch.object(
                module, "_windows_terminate_pid",
                side_effect=lambda pid, _timeout: termination_attempts.append(pid),
                create=True,
            ),
        ):
            result = module._run_owned_process(
                [sys.executable, "-c", "print('owned')"], timeout=2.0
            )

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), b"owned")
        self.assertNotIn(foreign_pid, termination_attempts)

    def test_async_selection_refuses_failed_job_launch(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_job_launch_failure")

        class FailingJobOwner:
            @staticmethod
            def launch(**_kwargs):
                raise OSError("injected creation-time Job assignment failure")

        async def select():
            return await module._read_git_lines_bounded(
                (sys.executable, "-c", "print('healthy')"),
                byte_cap=1024,
                line_cap=256,
                deadline=asyncio.get_running_loop().time() + 2.0,
                accepted_codes=frozenset({0}),
            )

        with mock.patch.object(module, "WindowsJobOwnerV1", FailingJobOwner, create=True):
            outcome = asyncio.run(select())

        self.assertIsInstance(outcome, module.Refusal)
        self.assertEqual(outcome.failure_id, "PS-MSG-SPAWN")

    def test_async_binary_batch_preserves_exact_payload_and_reaps_job(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_binary_batch")
        oid = "1" * 40
        payload = b"a\0b\nc"
        child = (
            "import sys;"
            "oid=sys.stdin.buffer.readline().strip();"
            "payload=b'a\\x00b\\nc';"
            "sys.stdout.buffer.write(oid+b' blob '+str(len(payload)).encode()"
            "+b'\\n'+payload+b'\\n');"
            "sys.stdout.buffer.flush();"
            "sys.stdin.buffer.read()"
        )

        async def exercise():
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", child),
                request_timeout=2.0, settle_timeout=2.0,
            )
            self.assertIsNone(await reader.start())
            object_result = await reader.read(oid, "blob")
            finalization = await reader.finalize()
            return object_result, finalization, reader.reap_certificate

        result, finalization, certificate = asyncio.run(exercise())
        self.assertIsInstance(result, module.ObjectReadSuccess)
        self.assertEqual(result.raw, payload)
        self.assertIsNone(finalization)
        self.assertIsNotNone(certificate)
        self.assertTrue(certificate.complete)

    def test_async_selection_drains_large_binary_pipe_with_backpressure(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_pipe_backpressure")
        line = b"x" * 127
        child = (
            "import sys;"
            "sys.stdout.buffer.write((b'x'*127+b'\\n')*4096);"
            "sys.stdout.buffer.flush()"
        )

        async def exercise():
            result = await module._read_git_lines_bounded(
                (sys.executable, "-u", "-c", child),
                byte_cap=600_000, line_cap=128,
                deadline=asyncio.get_running_loop().time() + 5.0,
                accepted_codes=frozenset({0}),
            )
            pending = {
                task for task in asyncio.all_tasks()
                if task is not asyncio.current_task() and not task.done()
            }
            return result, pending

        result, pending = asyncio.run(exercise())
        self.assertIsInstance(result, tuple)
        self.assertEqual(result[0], 0)
        self.assertEqual(len(result[1]), 4096)
        self.assertEqual(result[1][0], line)
        self.assertEqual(result[1][-1], line)
        self.assertEqual(pending, set())

    def test_async_selection_cancel_settles_owned_job_without_pending_tasks(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_selection_cancel")
        owners = []
        real_launch = module.WindowsJobOwnerV1.launch

        def capture_launch(**kwargs):
            owner = real_launch(**kwargs)
            owners.append(owner)
            return owner

        with tempfile.TemporaryDirectory() as td:
            ready = Path(td) / "ready"
            child = (
                "import pathlib,sys,time;"
                "pathlib.Path(sys.argv[1]).write_text('ready',encoding='ascii');"
                "time.sleep(60)"
            )

            async def exercise():
                task = asyncio.create_task(module._read_git_lines_bounded(
                    (sys.executable, "-u", "-c", child, str(ready)),
                    byte_cap=1024, line_cap=256,
                    deadline=asyncio.get_running_loop().time() + 5.0,
                    accepted_codes=frozenset({0}),
                ))
                deadline = asyncio.get_running_loop().time() + 2.0
                while not ready.is_file():
                    self.assertLess(asyncio.get_running_loop().time(), deadline)
                    await asyncio.sleep(0.01)
                task.cancel()
                outcome = await task
                pending = {
                    other for other in asyncio.all_tasks()
                    if other is not asyncio.current_task() and not other.done()
                }
                return outcome, pending

            try:
                with mock.patch.object(
                    module.WindowsJobOwnerV1, "launch", side_effect=capture_launch
                ):
                    outcome, pending = asyncio.run(exercise())
            finally:
                for owner in owners:
                    owner.close()

        self.assertIsInstance(outcome, module.Refusal)
        self.assertEqual(outcome.reason, "cancelled")
        self.assertEqual(pending, set())
        self.assertEqual(len(owners), 1)
        closure = owners[0].settle(time.monotonic(), terminate=False)
        self.assertTrue(closure.complete)
        self.assertTrue(closure.active_zero)
        self.assertTrue(closure.handles_closed)

    def test_sync_stream_constructor_failure_closes_transferred_fd(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_sync_fd_failure")
        owners = []
        transferred = []
        real_launch = module.WindowsJobOwnerV1.launch

        def capture_launch(**kwargs):
            owner = real_launch(**kwargs)
            owners.append(owner)
            real_take = owner.take_stdout_fd

            def take_stdout():
                fd = real_take()
                transferred.append(fd)
                return fd

            owner.take_stdout_fd = take_stdout
            return owner

        try:
            with (
                mock.patch.object(module.WindowsJobOwnerV1, "launch", side_effect=capture_launch),
                mock.patch.object(module.os, "fdopen", side_effect=OSError("injected fdopen")),
            ):
                with self.assertRaises(OSError):
                    module._run_owned_process(
                        [sys.executable, "-c", "pass"], timeout=2.0
                    )
            self.assertEqual(len(transferred), 1)
            with self.assertRaises(OSError):
                os.fstat(transferred[0])
            self.assertTrue(owners[0].settle(time.monotonic()).complete)
        finally:
            for fd in transferred:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_async_bridge_constructor_failure_closes_all_transferred_fds(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_async_fd_failure")
        owners = []
        transferred = []
        real_launch = module.WindowsJobOwnerV1.launch
        real_bridge = module._WindowsAsyncPipeReader
        initial_workers = {
            thread.ident for thread in threading.enumerate()
            if thread.name == "publication-pipe-read"
        }

        def capture_launch(**kwargs):
            owner = real_launch(**kwargs)
            owners.append(owner)
            for name in ("stdout", "stderr"):
                real_take = getattr(owner, f"take_{name}_fd")

                def take(real_take=real_take):
                    fd = real_take()
                    transferred.append(fd)
                    return fd

                setattr(owner, f"take_{name}_fd", take)
            return owner

        def bridge_then_fail(fd, loop):
            if len(transferred) == 1:
                return real_bridge(fd, loop)
            raise OSError("injected second bridge constructor failure")

        async def start():
            return await module._create_windows_owned_async_process(
                (sys.executable, "-c", "pass"),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

        try:
            with (
                mock.patch.object(module.WindowsJobOwnerV1, "launch", side_effect=capture_launch),
                mock.patch.object(module, "_WindowsAsyncPipeReader", side_effect=bridge_then_fail),
            ):
                with self.assertRaises(OSError):
                    asyncio.run(start())
            self.assertEqual(len(transferred), 2)
            for fd in transferred:
                with self.assertRaises(OSError):
                    os.fstat(fd)
            self.assertTrue(owners[0].settle(time.monotonic()).complete)
            remaining_workers = {
                thread.ident for thread in threading.enumerate()
                if thread.name == "publication-pipe-read"
            }
            self.assertEqual(remaining_workers, initial_workers)
        finally:
            for fd in transferred:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_double_cancel_during_launch_closes_eventual_job(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_double_cancel_launch")
        started = threading.Event()
        release = threading.Event()
        returned = threading.Event()

        class SyntheticJob:
            pid = 1234

            def __init__(self) -> None:
                self.owned_child_active = True
                self.handles_closed = False
                self.close_calls = 0

            def close(self):
                self.close_calls += 1
                self.owned_child_active = False
                self.handles_closed = True

        job = SyntheticJob()

        def blocked_launch(**_kwargs):
            started.set()
            if not release.wait(2.0):
                raise TimeoutError("synthetic launch was not released")
            returned.set()
            return job

        async def exercise():
            loop = asyncio.get_running_loop()
            task = asyncio.create_task(module._create_windows_owned_async_process(
                (sys.executable, "-c", "pass"),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            ))

            def cancel_while_launch_runs():
                if started.wait(2.0):
                    loop.call_soon_threadsafe(task.cancel)
                    loop.call_soon_threadsafe(task.cancel)
                release.set()

            canceller = threading.Thread(target=cancel_while_launch_runs)
            canceller.start()
            try:
                try:
                    return "returned", await task
                except asyncio.CancelledError:
                    return "cancelled", None
            finally:
                release.set()
                canceller.join(1.0)

        try:
            with mock.patch.object(
                module.WindowsJobOwnerV1, "launch", side_effect=blocked_launch
            ):
                outcome, process = asyncio.run(exercise())
            self.assertTrue(started.is_set())
            self.assertTrue(returned.is_set())
            if outcome == "returned":
                self.assertIsNotNone(process)
                self.assertIs(process.job, job)
                job.close()
            else:
                self.assertEqual(outcome, "cancelled")
            self.assertEqual(job.close_calls, 1)
            self.assertTrue(job.handles_closed)
            self.assertFalse(job.owned_child_active)
        finally:
            release.set()
            if job.owned_child_active:
                job.close()

    def test_reader_bridge_close_wakes_undelivered_callback_ack(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_undelivered_pipe_ack")
        read_fd, write_fd = os.pipe()
        queued = threading.Event()
        callbacks = []

        class StalledLoop:
            def call_soon_threadsafe(self, callback, *args):
                callbacks.append((callback, args))
                queued.set()

        bridge = None

        async def exercise():
            nonlocal bridge
            bridge = module._WindowsAsyncPipeReader(read_fd, StalledLoop())
            os.write(write_fd, b"x")
            self.assertTrue(await asyncio.to_thread(queued.wait, 2.0))
            return bridge.close(time.monotonic() + 0.1)

        try:
            closed = asyncio.run(exercise())
            self.assertTrue(closed)
            self.assertFalse(bridge._thread.is_alive())
        finally:
            if callbacks:
                callbacks[0][1][-1].set()
            if bridge is not None:
                bridge._thread.join(1.0)
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_double_cancel_during_settlement_still_closes_pipe_bridge(self) -> None:
        module = _load_canonical_scanner("_scanner_windows_double_cancel_settle")
        started = threading.Event()
        release = threading.Event()
        returned = threading.Event()

        class SyntheticJob:
            pid = 1234

            settled = False

            def poll(self):
                return 0

            def settle(self, _deadline, *, terminate):
                self.terminate_requested = terminate
                started.set()
                if not release.wait(2.0):
                    raise TimeoutError("synthetic settlement was not released")
                self.settled = True
                returned.set()
                return SimpleNamespace(complete=True, direct_exit_code=0)

        class SyntheticBridge:
            closed = False

            def close(self, _deadline):
                self.closed = True
                return True

        job = SyntheticJob()
        bridge = SyntheticBridge()
        process = module._WindowsOwnedAsyncProcess(job, [bridge], None, None, None)

        async def exercise():
            loop = asyncio.get_running_loop()
            task = asyncio.create_task(module._settle_owned_async_process(
                process, None, None, timeout_seconds=1.0,
            ))

            def cancel_while_settlement_runs():
                if started.wait(2.0):
                    loop.call_soon_threadsafe(task.cancel)
                    loop.call_soon_threadsafe(task.cancel)
                release.set()

            canceller = threading.Thread(target=cancel_while_settlement_runs)
            canceller.start()
            try:
                try:
                    return "returned", await task
                except asyncio.CancelledError:
                    return "cancelled", None
            finally:
                release.set()
                canceller.join(1.0)

        try:
            outcome, result = asyncio.run(exercise())
            self.assertIn(outcome, {"returned", "cancelled"})
            if outcome == "returned":
                self.assertTrue(result)
            self.assertTrue(started.is_set())
            self.assertTrue(returned.is_set())
            self.assertTrue(job.terminate_requested)
            self.assertTrue(job.settled)
            self.assertTrue(bridge.closed)
        finally:
            release.set()


@unittest.skipIf(_git() is None, "needs git on PATH")
class TestPublicationSafetyScannerRangeMode(unittest.TestCase):
    """Regression tests for `--range <remote> <dst>` (2026-07-27,
    work-items/active/2026-07-26-push-gate-range-receipt/): the scanner's
    subject becomes the commit set about to be PUBLISHED
    (`<tip> --not <authoritative-push-destination-oid>`, or `<tip> --not
    <authoritative-remote-tip>...` for a missing destination), read from
    COMMITTED objects at `tip` -- never the
    working tree or index -- rather than the staged index `tracked` mode
    reads. See that scanner's own `--range` branch for the implementation."""

    def _init_range_repo(self, td: Path) -> Path:
        """git-init a bare 'origin.git' and a working 'repo' next to it,
        wire 'repo' to 'origin' as remote `origin`, and publish one
        throwaway seed commit so `--range origin main` has a real remote
        tracking ref to diff against. Returns the working repo path."""
        git = _git()
        origin = td / "origin.git"
        repo = td / "repo"
        subprocess.run([git, "init", "-q", "--bare", str(origin)], check=True, capture_output=True)
        subprocess.run(
            [git, "init", "-q", "-b", "claude", str(repo)],
            check=True,
            capture_output=True,
        )
        subprocess.run([git, "-C", str(repo), "config", "user.email", "t@t"], check=True, capture_output=True)
        subprocess.run([git, "-C", str(repo), "config", "user.name", "t"], check=True, capture_output=True)
        subprocess.run(
            [git, "-C", str(repo), "remote", "add", "origin", str(origin)], check=True, capture_output=True
        )
        (repo / "seed.txt").write_text("seed content, nothing machine-local here\n", encoding="utf-8")
        subprocess.run([git, "-C", str(repo), "add", "seed.txt"], check=True, capture_output=True)
        subprocess.run([git, "-C", str(repo), "commit", "-q", "-m", "seed"], check=True, capture_output=True)
        subprocess.run(
            [git, "-C", str(repo), "push", "-q", "origin", "HEAD:refs/heads/main"],
            check=True, capture_output=True,
        )
        subprocess.run(
            [git, "-C", str(repo), "branch", "main", "HEAD"],
            check=True,
            capture_output=True,
        )
        return repo

    def _commit_file(self, repo: Path, filename: str, content: str, message: str = "add file") -> None:
        git = _git()
        path = repo / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n", encoding="utf-8")
        subprocess.run([git, "-C", str(repo), "add", filename], check=True, capture_output=True)
        subprocess.run([git, "-C", str(repo), "commit", "-q", "-m", message], check=True, capture_output=True)

    def _rm_file(self, repo: Path, filename: str, message: str = "remove file") -> None:
        git = _git()
        subprocess.run([git, "-C", str(repo), "rm", "-q", filename], check=True, capture_output=True)
        subprocess.run([git, "-C", str(repo), "commit", "-q", "-m", message], check=True, capture_output=True)

    def _run_range(self, scanner: Path, repo: Path, remote: str, dst: str) -> tuple[int, str, str]:
        proc = subprocess.run(
            [sys.executable, str(scanner), "--range", remote, dst],
            cwd=str(repo),
            capture_output=True, text=True, encoding="utf-8",
        )
        return proc.returncode, proc.stdout, proc.stderr

    def _run_binary_payload(self, payload: bytes) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            (repo / "binary-fixture.bin").write_bytes(payload)
            subprocess.run(
                [_git(), "-C", str(repo), "add", "binary-fixture.bin"],
                check=True,
            )
            subprocess.run(
                [_git(), "-C", str(repo), "commit", "-q", "-m", "binary fixture"],
                check=True,
            )
            return self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")

    @staticmethod
    def _synthetic_history_message() -> str:
        return _join("Audit fixture C:", BACKSLASH, "Users", BACKSLASH,
                     "synthetic", BACKSLASH, ".config", BACKSLASH, "example.txt")

    def test_machine_path_review_uses_the_canonical_match_locations(self):
        scan = _load_canonical_scanner("_scanner_machine_path_review_owner")
        fixture = self._synthetic_history_message()
        raw = f"{fixture}\n{fixture}\n".encode("utf-8")
        finder = scan._manual_path_finder(CANONICAL_SCANNER)
        prefix_hits = finder(fixture)
        self.assertTrue(prefix_hits)
        self.assertEqual({fixture[a:b] for a, b in finder._review_occurrences(fixture)},
                         set(prefix_hits))
        rows = scan.analyze_review_candidates(
            raw, b"example.txt", subject_kind="history-blob",
            policy_module=scan._load_review_policy_module(), find_machine_paths=finder,
        )
        self.assertTrue(rows["complete"])
        self.assertTrue(rows["pathsRepresented"])
        self.assertEqual({row["line"] for row in rows["candidates"]
                          if row["detectorClass"] == "machine-path"}, {1, 2})
        self.assertEqual(rows["unresolved"], ())

    def test_reviewed_history_grouping_before_cap(self):
        scan = _load_canonical_scanner("_scanner_reviewed_grouping")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "a.txt", "synthetic fixture")
            for n in range(5):
                self._commit_file(repo, "progress.txt", str(n))
            self._commit_file(repo, "z.txt", "second synthetic fixture")
            seen = []

            def evaluate(_raw, path, _finder, **scope):
                if path not in {"a.txt", "z.txt"}:
                    return []
                seen.append((path, scope["commit_oid"]))
                return [scan.Finding("PS-FINDING-CONTENT", "history-blob", path, 1,
                                     "value-password" if path == "a.txt" else "machine-path")]

            previous = Path.cwd()
            try:
                os.chdir(repo)
                with mock.patch.object(scan, "_MAX_FINDINGS", 2):
                    result = scan._scan_range(
                        "origin", "main", lambda _line: [], source_revision="claude",
                        review_evaluation=SimpleNamespace(scan_text_subject=evaluate),
                    )
            finally:
                os.chdir(previous)
            self.assertEqual(result.kind, "findings")
            self.assertEqual(len(set(seen)), 8)
            self.assertEqual([(x.locator, x.detector_class) for x in result.findings],
                             [("a.txt", "value-password"), ("z.txt", "machine-path")])

    def test_local_history_diagnostics_bind_distinct_commit_messages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            git = _git()

            def oid(revision):
                return subprocess.check_output(
                    [git, "-C", str(repo), "rev-parse", revision], text=True,
                ).strip()

            message = self._synthetic_history_message()
            commits = set()
            for number in range(2):
                self._commit_file(repo, "file" + str(number), "clean", message=message)
                commits.add(oid("HEAD"))

            argv = [
                sys.executable, str(CANONICAL_SCANNER), "--range", "origin",
                "main", "--range-source", "claude",
            ]
            ordinary = subprocess.run(argv, cwd=repo, capture_output=True, text=True)
            self.assertEqual(ordinary.returncode, 1, ordinary.stderr)
            self.assertIn("PS-FINDING-COMMIT-MESSAGE", ordinary.stderr)
            self.assertTrue(all(commit not in ordinary.stderr for commit in commits))
            diag = subprocess.run(
                [*argv, "--history-diagnostics"], cwd=repo, capture_output=True, text=True,
            )
            self.assertEqual(diag.returncode, 1, diag.stderr)
            report = json.loads(diag.stdout)
            self.assertEqual(report["status"], "findings")
            self.assertFalse(report["publicationAuthority"])
            self.assertTrue(report["reportComplete"])
            self.assertEqual(report["scope"]["sourceOid"], oid("HEAD"))
            self.assertEqual(report["scope"]["destinationOid"], oid("main"))
            self.assertRegex(report["scope"]["repositorySha256"], r"^[0-9a-f]{64}$")
            rows = report["commitMessages"]
            self.assertEqual({row["commitOid"] for row in rows}, commits)
            self.assertEqual({(row["field"], row["line"], row["class"]) for row in rows},
                             {("message", 1, "machine-path")})
            self.assertNotIn("synthetic", diag.stdout + diag.stderr)
            self.assertRegex(report["scope"]["destinationEndpointSha256"], r"^[0-9a-f]{64}$")

            other = repo.parent / "other.git"
            subprocess.run([git, "clone", "-q", "--bare", str(repo.parent / "origin.git"),
                            str(other)], check=True, capture_output=True)
            subprocess.run([git, "-C", str(repo), "remote", "set-url", "--push", "origin",
                            str(other)], check=True, capture_output=True)
            moved = subprocess.run(
                [*argv, "--history-diagnostics"], cwd=repo, capture_output=True, text=True,
            )
            self.assertEqual(moved.returncode, 1, moved.stderr)
            new_scope = json.loads(moved.stdout)["scope"]
            self.assertEqual(new_scope["destinationOid"], report["scope"]["destinationOid"])
            self.assertNotEqual(new_scope["destinationEndpointSha256"],
                                report["scope"]["destinationEndpointSha256"])
            self.assertNotEqual(new_scope["selectionSha256"], report["scope"]["selectionSha256"])
            self.assertNotIn("other.git", moved.stdout)

    def test_local_history_diagnostics_marks_a_full_report_cap_as_partial(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            line = self._synthetic_history_message()
            self._commit_file(repo, "clean.txt", "clean", message="\n".join([line] * 40))
            diag = subprocess.run(
                [sys.executable, str(CANONICAL_SCANNER), "--range", "origin", "main",
                 "--range-source", "claude", "--history-diagnostics"],
                cwd=repo, capture_output=True, text=True,
            )
            self.assertEqual(diag.returncode, 1, diag.stderr)
            report = json.loads(diag.stdout)
            self.assertFalse(report["reportComplete"])
            self.assertEqual(len(report["commitMessages"]), report["reportLimit"])
            self.assertLess(len(report["commitMessages"]), 40)
            self.assertNotIn("synthetic", diag.stdout + diag.stderr)

    def test_local_history_diagnostics_is_not_a_receipt_for_clean_or_nonmessage_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "clean.txt", "clean")
            argv = [
                sys.executable, str(CANONICAL_SCANNER), "--range", "origin", "main",
                "--range-source", "claude", "--history-diagnostics",
            ]
            clean = subprocess.run(argv, cwd=repo, capture_output=True, text=True)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            report = json.loads(clean.stdout)
            self.assertFalse(report["publicationAuthority"])
            self.assertNotIn("receipt", clean.stdout.lower())

            self._commit_file(repo, "blocked.txt", self._synthetic_history_message())
            block = subprocess.run(argv, cwd=repo, capture_output=True, text=True)
            self.assertEqual(block.returncode, 1, block.stderr)
            report = json.loads(block.stdout)
            self.assertEqual(report["status"], "findings")
            self.assertEqual(report["commitMessages"], [])
            self.assertGreater(report["otherFindingsShown"], 0)
            self.assertEqual(report["reviewPolicy"], "not-applied")
            self.assertEqual(report["historyFileFindingUnit"], "path-and-blob")
            self.assertEqual(sum(report["otherFindingClassesShown"].values()),
                             report["otherFindingsShown"])
            self.assertIn("machine-path", report["otherFindingClassesShown"])

    def test_history_diagnostics_separates_matching_paths_in_distinct_blobs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            label = "synthetic-report-source.txt"
            oids = set()
            for suffix in ("first", "second"):
                self._commit_file(repo, label, self._synthetic_history_message() + "\n" + suffix)
                oids.add(subprocess.check_output(
                    [_git(), "-C", str(repo), "rev-parse", "HEAD:" + label], text=True,
                ).strip())
            argv = [sys.executable, str(CANONICAL_SCANNER), "--range", "origin",
                    "main", "--range-source", "claude"]
            # Keep receiver discovery on the local Git fixture. Fail even
            # if an optional Python lookup catches the denial.
            offline = r"""
import runpy
import sys

attempts = []

def guard(event, args):
    if event not in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyname_ex", "socket.sendto"}:
        return
    address = args[1] if event in {"socket.connect", "socket.sendto"} else args[0]
    host = address[0] if isinstance(address, tuple) else address
    if host not in {"127.0.0.1", "::1"}:
        attempts.append(event)
        raise OSError("test denied non-loopback network access")

sys.addaudithook(guard)
sys.argv = sys.argv[1:]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    if attempts:
        raise SystemExit(29)
"""
            env = {**os.environ, "GIT_ALLOW_PROTOCOL": "file"}
            regular = subprocess.run(
                [argv[0], "-c", offline, *argv[1:]], cwd=repo, env=env, capture_output=True, text=True,
            )
            diag = subprocess.run(
                [argv[0], "-c", offline, *argv[1:], "--history-diagnostics"],
                cwd=repo, env=env, capture_output=True, text=True,
            )
            self.assertEqual((regular.returncode, diag.returncode), (1, 1))
            report = json.loads(diag.stdout)
            self.assertFalse(report["publicationAuthority"])
            self.assertEqual(report["receiverObjectAttribution"]["externalApiVisibility"], "not-checked")
            findings = report["historyMachinePathObjects"]
            self.assertEqual({row["blobOid"] for row in findings}, oids)
            self.assertEqual(len(findings), 2)
            self.assertEqual({row["line"] for row in findings}, {1})
            self.assertEqual(len({row["pathSha256"] for row in findings}), 1)
            self.assertEqual(report["unattributedHistoryMachinePathFindingsShown"], 0)
            self.assertTrue(all(row["class"] == "machine-path" for row in findings))
            self.assertNotIn(label, diag.stdout + diag.stderr)
            self.assertNotIn("synthetic", diag.stdout + diag.stderr)
            self.assertTrue(all(oid not in regular.stdout + regular.stderr for oid in oids))

    def test_range_mode_clean_scan_reports_remote_dst_tip_receipt(self) -> None:
        # The exact receipt shape check-git-push-gate.py's SCAN_CLEAN_RANGE_
        # REGEX matches: mode word "range", a non-empty examined count, and
        # the remote/dst/tip fields the gate compares against push argv.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    self._commit_file(repo, "b.txt", "clean content, nothing machine-local here")
                    expected_blob_bytes = len(subprocess.run(
                        [_git(), "-C", str(repo), "cat-file", "blob", "HEAD:b.txt"],
                        check=True, capture_output=True,
                    ).stdout)
                    git = _git()
                    tip = subprocess.run(
                        [git, "-C", str(repo), "rev-parse", "HEAD"],
                        check=True, capture_output=True, text=True,
                    ).stdout.strip()
                    rc, out, err = self._run_range(scanner, repo, "origin", "claude")
                    self.assertEqual(rc, 0, err)
                    self.assertRegex(
                        out,
                        rf"^publication-safety: clean \(range, receipt=v3, commits=1, "
                        rf"commit-set=[0-9a-f]{{64}}, messages=complete, objects=3, "
                        rf"object-set=[0-9a-f]{{64}}, blobs=1, blob-set=[0-9a-f]{{64}}, "
                        rf"blob-bytes={expected_blob_bytes}, text=1, binary=0, subjects=1, "
                        rf"subject-set=[0-9a-f]{{64}}, paths=1, path-set=[0-9a-f]{{64}}, "
                        rf"history=complete, remote=origin, dst=claude, "
                        rf"src=claude, tip={tip}\)\n?$",
                    )

    def test_range_mode_equal_destination_is_not_creditable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            tip = subprocess.run(
                [_git(), "-C", str(repo), "rev-parse", "refs/heads/main"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            for scanner in (CANONICAL_SCANNER, *SCANNERS):
                with self.subTest(scanner=scanner):
                    proc = subprocess.run(
                        [sys.executable, str(scanner), "--range", "origin", "refs/heads/main",
                         "--range-source", tip],
                        cwd=repo, capture_output=True, text=True, encoding="utf-8",
                    )
                    self.assertEqual(proc.returncode, 3, proc.stderr)
                    self.assertIn("up-to-date; nothing to scan", proc.stdout)
                    self.assertNotIn("receipt=", proc.stdout)
                    self.assertEqual(proc.stderr, "")

    def test_range_mode_unequal_empty_range_still_refuses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            git = _git()
            self._commit_file(repo, "next.txt", "different receiver tip")
            subprocess.run([git, "-C", str(repo), "push", "-q", "origin", "HEAD:refs/heads/main"],
                           check=True, capture_output=True)
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "main")
            self.assertEqual(rc, 2, err)
            self.assertEqual(out, "")
            self.assertIn("PS-MSG-COVERAGE reason=empty-selection", err)

    def test_equal_range_reports_final_tip_timeout_as_timeout(self) -> None:
        scanner = _load_canonical_scanner("scanner_equal_range_deadline")
        tip = "a" * 40
        selected = scanner.RangeSelection("origin", "main", "HEAD", tip, (), destination_oid=tip)
        async def selected_range(*args, **kwargs):
            return selected
        def timed_out(*args, **kwargs):
            raise subprocess.TimeoutExpired("fixture", 0)
        for budget_already_spent in (False, True):
            with self.subTest(budget_already_spent=budget_already_spent):
                options = {} if budget_already_spent else {"tip_resolver": timed_out}
                with mock.patch.object(scanner, "_range_selection", selected_range), contextlib.ExitStack() as stack:
                    if budget_already_spent:
                        stack.enter_context(mock.patch.object(scanner, "_remaining_seconds", timed_out))
                    outcome = asyncio.run(scanner._scan_range_async("origin", "main", lambda _: [], **options))
                self.assertEqual(outcome.refusal.failure_id, "PS-MSG-READ-TIMEOUT")
                stdout, _, exit_code = scanner._format_outcome(outcome)
                self.assertEqual((stdout, exit_code), ("", 2))

    def test_sustained_scan_warns_once_and_never_revives_stalled_work(self) -> None:
        scanner = _load_canonical_scanner("scanner_inactivity_advisory")
        clock = mock.Mock(return_value=10.0)
        warning = io.StringIO()
        budget = scanner._ScanInactivity(11.0, 1.0, clock=clock, warn=True)
        with contextlib.redirect_stderr(warning):
            for tick in (10.75, 11.5, 12.0):
                clock.return_value = tick
                self.assertEqual(budget.observe_unit(), tick)
            clock.return_value = 13.0
            self.assertIsNone(budget.observe_unit())
            self.assertEqual(budget.remaining(), 0.0)
        self.assertEqual(warning.getvalue().count("verified work continues"), 1)

        failed_stderr = mock.Mock()
        failed_stderr.write.side_effect = OSError("closed")
        clock.return_value = 10.0
        budget = scanner._ScanInactivity(11.0, 1.0, clock=clock, warn=True)
        with contextlib.redirect_stderr(failed_stderr):
            self.assertEqual(budget.observe_unit(), 10.0)
            clock.return_value = 10.5
            self.assertEqual(budget.observe_unit(), 10.5)
            clock.return_value = 11.0
            self.assertEqual(budget.observe_unit(), 11.0)
        failed_stderr.write.assert_called_once()
        self.assertEqual(budget.remaining(), 1.0)

    def test_productive_standalone_range_survives_elapsed_budget(self) -> None:
        scanner = _load_canonical_scanner("scanner_productive_standalone_range")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            for number in range(4):
                self._commit_file(repo, f"new-{number}.txt", f"ordinary text {number}")
            elapsed = 0.0
            acquisition_deadline = None
            original_step = scanner._VerifiedWorkPhase.step
            original_time_left = scanner._time_left
            original_budget_init = scanner._ScanInactivity.__init__
            original_acquisition = scanner._acquire_indexed_history

            def time_left(deadline, clock=None):
                if deadline is acquisition_deadline and isinstance(deadline, float) and clock is not None:
                    return original_time_left(deadline, lambda: clock() + elapsed)
                return original_time_left(deadline, clock)

            def budget_init(budget, initial, interval, **options):
                original_budget_init(budget, initial, interval,
                                     clock=lambda: time.monotonic() + elapsed, **options)

            async def acquire(*args, **kwargs):
                nonlocal acquisition_deadline
                acquisition_deadline = args[4]
                try:
                    return await original_acquisition(*args, **kwargs)
                finally:
                    acquisition_deadline = None

            def consume_work(phase):
                nonlocal elapsed
                if phase._name == "acquired":
                    elapsed += 2.0
                original_step(phase)

            before = Path.cwd()
            try:
                os.chdir(repo)
                with mock.patch.object(scanner._ScanInactivity, "__init__", budget_init), \
                        mock.patch.object(scanner._VerifiedWorkPhase, "step", consume_work), \
                        mock.patch.object(scanner, "_acquire_indexed_history", acquire), \
                        mock.patch.object(scanner, "_time_left", time_left):
                    outcome = asyncio.run(scanner._scan_range_async(
                        "origin", "main", lambda _: (), source_revision="HEAD", scan_timeout=5.0,
                    ))
            finally:
                os.chdir(before)
            self.assertGreater(elapsed, 5.0)
            self.assertEqual(outcome.kind, "clean", outcome.refusal)

    def test_range_acquisition_verifies_object_bytes_before_indexing(self) -> None:
        scanner = _load_canonical_scanner("scanner_range_object_identity")
        async def acquire(fmt, kind):
            oid = "a" * fmt.hex_length
            selected = scanner.RangeSelection("origin", "main", "HEAD", oid, (oid,), (oid,), fmt)
            reader = mock.Mock()
            reader.read = mock.AsyncMock(return_value=scanner.ObjectReadSuccess(
                oid, oid, kind, b"ordinary fixture bytes"))
            index = mock.Mock()
            index.acquisition_targets.return_value = iter(((oid, kind == "commit"),))
            result = await scanner._acquire_indexed_history(
                selected, reader, lambda _: [], scanner.CoverageRecorder((oid,)),
                time.monotonic() + 5, index,
            )
            self.assertEqual(result.reason, "object-content-identity")
            index.record_acquired.assert_not_called()
        for fmt in (scanner._SHA1_OBJECT_FORMAT, scanner._SHA256_OBJECT_FORMAT):
            for kind in ("commit", "tree", "blob"):
                with self.subTest(object_format=fmt.name, kind=kind):
                    asyncio.run(acquire(fmt, kind))

    def test_range_mode_reads_content_at_tip_not_working_tree(self) -> None:
        # O16, the single most important range-mode content-source property:
        # a file DIRTY in the working tree with a planted secret but CLEAN at
        # tip must PASS (exit 0) -- proving content comes from the committed
        # blob, never disk.
        leak = "pass" + "word" + ": hunter2"
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    self._commit_file(repo, "b.txt", "clean content, nothing machine-local here")
                    (repo / "b.txt").write_text(leak + "\n", encoding="utf-8")  # dirty disk, NOT staged/committed
                    rc, out, err = self._run_range(scanner, repo, "origin", "claude")
                    self.assertEqual(rc, 0, err)
                    self.assertIn("publication-safety: clean (range,", out)

    def test_range_mode_blocks_secret_committed_within_range(self) -> None:
        # The mirror case: a secret committed (present at tip) blocks, even
        # though it was never staged in THIS invocation's index (there is no
        # index-staging step in this flow at all -- the commit already
        # happened in an earlier turn, exactly the operator's workflow).
        leak = "pass" + "word" + ": hunter2"
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    self._commit_file(repo, "c.txt", leak)
                    rc, out, err = self._run_range(scanner, repo, "origin", "claude")
                    self.assertEqual(rc, 1, out)
                    self.assertIn("publication-safety scan found potential tracked-content leak markers", err)

    def test_range_mode_add_then_delete_secret_blocks(self) -> None:
        # Complete-history coverage: unpublished content remains publication
        # input even when a later unpublished commit deletes its final path.
        leak = "pass" + "word" + ": hunter2"
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    self._commit_file(repo, "gone.txt", leak)
                    self._rm_file(repo, "gone.txt")
                    rc, out, err = self._run_range(scanner, repo, "origin", "claude")
                    self.assertEqual(rc, 1, out + err)
                    self.assertEqual(out, "")
                    self.assertIn("PS-FINDING-CONTENT", err)
                    self.assertNotIn(leak, err)

    def test_range_mode_sanitized_tip_still_blocks_historical_secret(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "history.txt", leak, message="unsafe history")
            self._commit_file(repo, "history.txt", "clean replacement", message="sanitize tip")
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)
            self.assertNotIn(leak, err)

    def test_range_mode_rename_maps_historical_blob_to_both_paths(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "before.txt", leak, message="unsafe path")
            subprocess.run([_git(), "-C", str(repo), "mv", "before.txt", "after.txt"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "rename"], check=True)
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_empty_remote_ref_inventory_scans_and_redacts_secret(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            origin = root / "origin.git"
            repo = root / "repo"
            subprocess.run([_git(), "init", "-q", "--bare", str(origin)], check=True)
            subprocess.run(
                [_git(), "init", "-q", "-b", "claude", str(repo)], check=True
            )
            subprocess.run([_git(), "-C", str(repo), "config", "user.email", "t@t"], check=True)
            subprocess.run([_git(), "-C", str(repo), "config", "user.name", "t"], check=True)
            subprocess.run([_git(), "-C", str(repo), "remote", "add", "origin", str(origin)], check=True)
            self._commit_file(repo, "root.txt", leak, message="root commit")
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)
            self.assertNotIn(leak, err)

    def test_range_mode_merge_parent_history_is_scanned_after_tip_delete(self) -> None:
        leak = "pass" + "word" + ": hunter2"
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            base = subprocess.run(
                [_git(), "-C", str(repo), "branch", "--show-current"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            subprocess.run([_git(), "-C", str(repo), "checkout", "-q", "-b", "side"], check=True)
            self._commit_file(repo, "side-secret.txt", leak, message="side secret")
            subprocess.run([_git(), "-C", str(repo), "checkout", "-q", base], check=True)
            self._commit_file(repo, "main.txt", "clean main", message="main change")
            subprocess.run(
                [_git(), "-C", str(repo), "merge", "--no-ff", "-q", "side", "-m", "merge side"],
                check=True,
            )
            self._rm_file(repo, "side-secret.txt", message="delete merged secret")
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_shared_blob_keeps_path_local_scanner_exemption(self) -> None:
        content = CANONICAL_SCANNER.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            first = repo / "scripts" / "check-publication-safety.py"
            second = repo / "copies" / "not-the-scanner.py"
            first.parent.mkdir(parents=True)
            second.parent.mkdir(parents=True)
            first.write_text(content, encoding="utf-8")
            second.write_text(content, encoding="utf-8")
            subprocess.run([_git(), "-C", str(repo), "add", "scripts", "copies"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "shared blob"], check=True)
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_deduplicates_blob_bytes_but_keeps_each_subject(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            for name in ("a.txt", "b.txt"):
                (repo / name).write_text("shared clean\n", encoding="utf-8")
            subprocess.run([_git(), "-C", str(repo), "add", "a.txt", "b.txt"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "shared clean blob"], check=True)
            expected_blob_bytes = len(subprocess.run(
                [_git(), "-C", str(repo), "cat-file", "blob", "HEAD:a.txt"],
                check=True, capture_output=True,
            ).stdout)
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 0, err)
            self.assertIn("blobs=1", out)
            self.assertIn(f"blob-bytes={expected_blob_bytes}", out)
            self.assertIn("text=1, binary=0", out)
            self.assertIn("subjects=2", out)
            self.assertIn("paths=2", out)

    def test_value_keyword_prefilter_preserves_matching_observations(self) -> None:
        module = _load_canonical_scanner("_scanner_ascii_keyword_prefilter")
        class WithoutPrefilter(str):
            def isascii(self):
                return False
        lines = ["ordinary prose without credential assignments", "x" * 4096,
                 "Unicode \u0131 \u0130 \u017f \u212a"]
        for family in ("password", "secret", "token", "api_key", "api-key", "ApiKey"):
            for spelling in (family, family.upper(), family.title()):
                lines.extend([spelling + " = 'synthetic" + "123456value'",
                              spelling + " = callable_name()",
                              "prefix_" + spelling + " = 'synthetic" + "123456value'"])
        lines.extend(["ap\u0131_key = 'synthetic" + "123456value'",
                      "pa\u017f\u017fword = 'synthetic" + "123456value'"])
        def observed(line, binary):
            return [(row.family, row.leaf_index, row.match.span(), row.match.groups())
                    for row in module._line_observations(line, 2, 5, "history-blob", binary=binary)]
        for line in lines:
            for binary in (False, True):
                with self.subTest(line=line, binary=binary):
                    self.assertEqual(observed(line, binary), observed(WithoutPrefilter(line), binary))

    def test_selected_history_budget_preserves_object_and_time_bounds(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("ORCHE_PUBLICATION_SCAN_SECONDS", None)
            module = _load_canonical_scanner("_scanner_selected_history_budget")
        self.assertEqual(module._MAX_BLOBS, 50_000)
        self.assertEqual(module._MAX_PATH_BYTES, 4_096)
        self.assertEqual(module._MAX_BLOB_BYTES, 64 * 1024 * 1024)
        self.assertEqual(module._SCAN_DEADLINE_SECONDS, 240.0)
        for seconds in ("240", "900", "3600"):
            with self.subTest(seconds=seconds), mock.patch.dict(
                os.environ, {"ORCHE_PUBLICATION_SCAN_SECONDS": seconds},
            ):
                self.assertEqual(module._publication_scan_budget_seconds(), float(seconds))
        for seconds in ("239", "3601", "900.0"):
            with self.subTest(seconds=seconds), mock.patch.dict(
                os.environ, {"ORCHE_PUBLICATION_SCAN_SECONDS": seconds},
            ):
                with self.assertRaises(ValueError):
                    module._publication_scan_budget_seconds()
        # Exact path coverage is indexed on disk, independently of unique
        # blob count; per-object bytes and the shared deadline still bound work.
        with contextlib.closing(module.sqlite3.connect("")) as db:
            index = module._HistoryIndex(db)
            index.add_blob("blob", 1, b"digest", False)
            for path in (b"first", b"second", b"third"):
                self.assertTrue(index.add(("owner", path, "blob"), "100644"))
            subjects, paths = index.seal()
            self.assertEqual(index.blob_count, 1)
            self.assertEqual((len(subjects), len(paths)), (3, 3))

    def test_blob_limits_are_inclusive_and_receipt_counts_only_unique_objects(self) -> None:
        module = _load_canonical_scanner("_scanner_aggregate_budget_boundary")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            payloads = {"a.txt": b"shared clean\n", "b.txt": b"shared clean\n",
                        "c.txt": b"distinct clean\n"}
            for name, payload in payloads.items():
                (repo / name).write_bytes(payload)
            subprocess.run([_git(), "-C", str(repo), "add", "."], check=True, capture_output=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-qm", "budget boundary"],
                           check=True, capture_output=True)
            total = sum(map(len, set(payloads.values())))
            finder = module._path_finder(CANONICAL_SCANNER)
            largest = max(map(len, payloads.values()))
            for budget, cap, reason in (
                ("_MAX_BLOB_BYTES", largest - 1, "blob-bytes"),
                ("_MAX_BLOBS", 1, "blob-count"),
            ):
                with self.subTest(budget=budget), contextlib.chdir(repo), mock.patch.object(module, budget, cap):
                    outcome = module._scan_range("origin", "refs/heads/main", finder, source_revision="HEAD")
                    self.assertEqual(outcome.kind, "refusal")
                    self.assertEqual(outcome.refusal.failure_id, "PS-MSG-LIMIT")
                    self.assertEqual(outcome.refusal.reason, reason)
            with (contextlib.chdir(repo), mock.patch.object(module, "_MAX_BLOB_BYTES", largest),
                  mock.patch.object(module, "_MAX_BLOBS", 2)):
                outcome = module._scan_range("origin", "refs/heads/main", finder, source_revision="HEAD")
            self.assertEqual(outcome.kind, "clean")
            self.assertEqual(outcome.history.blob_bytes, total)
            self.assertEqual(len(outcome.history.blob_ids), 2)
            self.assertEqual(len(outcome.history.subjects), 3)

    def test_history_blob_changed_between_acquisition_and_scan_refuses(self) -> None:
        module = _load_canonical_scanner("_scanner_history_blob_reread")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "body.txt", "clean original")
            blob = subprocess.check_output([_git(), "-C", str(repo), "rev-parse", "HEAD:body.txt"]).decode().strip()
            rereads = []
            class ChangedReader(module._AsyncGitObjectReader):
                async def read(self, oid, expected_type, *, scan_deadline=None):
                    result = await super().read(oid, expected_type, scan_deadline=scan_deadline)
                    if oid == blob and not isinstance(result, module.Refusal):
                        rereads.append(oid)
                        if len(rereads) == 2:
                            return dataclasses.replace(result, raw=b"clean modified\n")
                    return result
            with contextlib.chdir(repo):
                outcome = asyncio.run(module._scan_range_async(
                    "origin", "refs/heads/main", module._path_finder(CANONICAL_SCANNER),
                    source_revision="HEAD", reader_factory=ChangedReader,
                ))
            self.assertEqual(len(rereads), 2)
            self.assertEqual(outcome.kind, "refusal")
            self.assertEqual(outcome.refusal.failure_id, "PS-MSG-COVERAGE")
            self.assertEqual(outcome.refusal.reason, "object-content-identity")

    def test_range_mode_same_raw_path_with_two_blobs_binds_two_detector_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "versioned.txt", "clean version one")
            self._commit_file(repo, "versioned.txt", "clean version two")
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 0, err)
            self.assertIn("blobs=2", out)
            self.assertIn("subjects=2", out)
            self.assertIn("paths=2", out)

    def test_range_mode_receipt_records_explicit_text_and_binary_disposition(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            text_fixture = repo / "text.txt"
            binary_fixture = repo / "binary.bin"
            text_fixture.write_text("clean text\n", encoding="utf-8")
            binary_fixture.write_bytes(b"\0\xff\x01")
            subprocess.run([_git(), "-C", str(repo), "add", "text.txt", "binary.bin"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "mixed blobs"], check=True)
            expected_blob_bytes = sum(len(subprocess.run(
                [_git(), "-C", str(repo), "cat-file", "blob", f"HEAD:{name}"],
                check=True, capture_output=True,
            ).stdout) for name in ("text.txt", "binary.bin"))
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 0, err)
            self.assertIn("blobs=2", out)
            self.assertIn(f"blob-bytes={expected_blob_bytes}", out)
            self.assertIn("text=1, binary=1", out)

    def test_range_mode_binary_blob_with_secret_marker_blocks_and_redacts(self) -> None:
        sentinel = "A1B2C3D4E5F6G7H8IJK"
        leak = _join("to", "ken", " = ", sentinel).encode("ascii")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            (repo / "binary-secret.bin").write_bytes(b"\0prefix " + leak + b" suffix")
            subprocess.run([_git(), "-C", str(repo), "add", "binary-secret.bin"], check=True)
            subprocess.run([_git(), "-C", str(repo), "commit", "-q", "-m", "binary payload"], check=True)
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)
        self.assertNotIn(sentinel, out + err)

    def test_range_mode_terminal_public_token_annotations_are_clean(self) -> None:
        rows = public_token_reproduction_rows()
        annotated = "\n".join((
            rows["port-slots"] + "), " + public_token_annotation(),
            rows["orientations"] + ", " + public_token_annotation(),
            rows["partition-certificate"] + "; " + public_token_annotation("//"),
        ))
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "protocol.py", annotated)

            rc, out, err = self._run_range(
                CANONICAL_SCANNER, repo, "origin", "claude"
            )

        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("PS-FINDING", out + err)

    def test_range_mode_binary_public_token_annotation_still_blocks(self) -> None:
        annotated = (
            public_token_reproduction_rows()["partition-certificate"]
            + "; "
            + public_token_annotation()
        )

        rc, out, err = self._run_binary_payload(
            b"\0" + annotated.encode("ascii")
        )

        self.assertEqual(rc, 1, out + err)
        self.assertIn("class=value-token", err)

    def test_range_mode_commit_message_public_token_annotation_still_blocks(self) -> None:
        annotated = (
            public_token_reproduction_rows()["partition-certificate"]
            + "; "
            + public_token_annotation()
        )
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "clean.txt", "clean", message=annotated)

            rc, out, err = self._run_range(
                CANONICAL_SCANNER, repo, "origin", "claude"
            )

        self.assertEqual(rc, 1, out + err)
        self.assertIn("PS-FINDING-COMMIT-MESSAGE", err)
        self.assertIn("class=value-token", err)

    def test_range_mode_binary_public_key_identity_and_text_heuristics_are_clean(self) -> None:
        public_key_token = block_rows()["b43_public_key_token_identity"]
        payload = _join(
            "\0", public_key_token, "\0", "private", "_key", "\0",
            "secret", "_key", "\0", "$ explain",
        ).encode("ascii")

        rc, out, err = self._run_binary_payload(payload)

        self.assertEqual(rc, 0, out + err)
        self.assertIn("text=0, binary=1", out)
        self.assertNotIn("PS-FINDING", out + err)

    def test_range_mode_binary_digit_bearing_callable_is_clean(self) -> None:
        fixture = pass_rows()["p56_digit_bearing_callable"]
        payload = b"\0" + fixture.replace("(", "   (", 1).encode("ascii")

        rc, out, err = self._run_binary_payload(payload)

        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("PS-FINDING", out + err)

    def test_range_mode_binary_callable_does_not_hide_later_same_line_leak(self) -> None:
        fixture = block_rows()["b53_callable_then_same_family_leak"]

        rc, out, err = self._run_binary_payload(b"\0" + fixture.encode("ascii"))

        self.assertEqual(rc, 1, out + err)
        self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_binary_digit_bearing_member_callable_is_clean(self) -> None:
        fixture = pass_rows()["p57_digit_bearing_member_callable"]

        rc, out, err = self._run_binary_payload(b"\0" + fixture.encode("ascii"))

        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("PS-FINDING", out + err)

    def test_range_mode_binary_nonidentifier_value_with_call_suffix_blocks(self) -> None:
        fixture = block_rows()["b52_nonidentifier_plus_call_suffix"]

        rc, out, err = self._run_binary_payload(b"\0" + fixture.encode("ascii"))

        self.assertEqual(rc, 1, out + err)
        self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_binary_strong_credentials_and_machine_paths_still_block(self) -> None:
        cases = {
            name: b"\0" + block_rows()[row].encode("ascii")
            for name, row in {
                "low-entropy-token": "b44_low_entropy_token",
                "low-entropy-access-token": "b45_low_entropy_access_token",
                "tab-token": "b46_tab_token",
                "near-name-token": "b47_near_name_token",
                "bearer": "b48_bearer",
                "tab-bearer": "b49_tab_bearer",
                "private-key-envelope": "b50_key_envelope",
                "machine-path": "b51_binary_machine_path",
            }.items()
        }
        for name, payload in cases.items():
            with self.subTest(name=name):
                rc, out, err = self._run_binary_payload(payload)
                self.assertEqual(rc, 1, out + err)
                self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_binary_public_key_token_exclusion_is_per_match(self) -> None:
        payload = _join(
            "\0", block_rows()["b43_public_key_token_identity"], " ",
            block_rows()["b45_low_entropy_access_token"],
        ).encode("ascii")

        rc, out, err = self._run_binary_payload(payload)

        self.assertEqual(rc, 1, out + err)
        self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_text_public_key_token_still_uses_full_text_rules(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(
                repo,
                "metadata.txt",
                block_rows()["b43_public_key_token_identity"],
                message="text metadata fixture",
            )

            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")

        self.assertEqual(rc, 1, out + err)
        self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_decoy_scanner_basename_has_no_exemption(self) -> None:
        content = CANONICAL_SCANNER.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(
                repo,
                "decoy/check-publication-safety.py",
                content,
                message="decoy scanner basename",
            )
            rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
            self.assertEqual(rc, 1, out + err)
            self.assertIn("PS-FINDING-CONTENT", err)

    def test_range_mode_exact_scanner_owner_paths_keep_catalog_exemption(self) -> None:
        content = CANONICAL_SCANNER.read_text(encoding="utf-8")
        approved = (
            "scripts/universal-hooks/scripts/check-publication-safety.py",
            "src.codex/skills/lead/scripts/check-publication-safety.py",
            "adapters/claude/agents/scripts/check-publication-safety.py",
            "src.claude/agents/scripts/check-publication-safety.py",
            "adapters/claude/agents/scripts/check-publication-safety.py",
        )
        for path in approved:
            with self.subTest(path=path), tempfile.TemporaryDirectory() as td:
                repo = self._init_range_repo(Path(td))
                self._commit_file(repo, path, content, message="approved scanner owner")
                rc, out, err = self._run_range(CANONICAL_SCANNER, repo, "origin", "claude")
                self.assertEqual(rc, 0, out + err)
                self.assertIn("receipt=v3", out)

    def test_historical_scanner_catalog_exemption_is_history_only(self) -> None:
        module = _load_canonical_scanner("_scanner_historical_catalog")
        historical = "src.claude/agents/scripts/check-publication-safety.py"
        catalog = _join('re.compile(r"BEGIN PRIVATE', ' KEY"),')
        leak = "pass" + "word" + ": hunter2"

        for kind in ("history-blob", "git-object-blob"):
            with self.subTest(kind=kind):
                self.assertFalse(module._content_hits(
                    catalog, historical, lambda _line: (), subject_kind=kind,
                ))
                for path, content in (
                    ("decoy/check-publication-safety.py", catalog),
                    (historical, catalog + " # " + leak),
                    (historical, catalog + "\n" + leak),
                ):
                    with self.subTest(path=path, content_kind="catalog or synthetic leak"):
                        self.assertTrue(module._content_hits(
                            content, path, lambda _line: (), subject_kind=kind,
                        ))

        for kind in ("tracked-blob", "path-blob", "commit-message", "tag-annotation"):
            with self.subTest(kind=kind):
                self.assertTrue(module._content_hits(
                    catalog, historical, lambda _line: (), subject_kind=kind,
                ))

    def test_claude_history_handover_is_not_a_whole_source_exemption(self) -> None:
        module = _load_canonical_scanner("_scanner_qualified_source_handover")
        current = "adapters/claude/agents/scripts/check-publication-safety.py"
        historical = "src.claude/agents/scripts/check-publication-safety.py"
        catalog = _join('re.compile(r"BEGIN RSA PRIVATE', ' KEY"),')
        ordinary = _join("pass", "word: hunter2")
        for path in (current, historical):
            with self.subTest(path=path):
                self.assertEqual(list(module._selected_text_lines(catalog, path, "history-blob")), [])
                self.assertTrue(list(module._selected_text_lines(catalog, path, "commit-message")))
                self.assertTrue(
                    module._content_hits(ordinary, path, lambda _line: (), subject_kind="history-blob")
                )
        self.assertTrue(list(module._selected_text_lines(catalog, historical, "tracked-blob")))

    def test_bounded_oid_reader_refuses_count_bytes_and_deadline(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_oid_stream")
        oid = "1" * 40

        async def run_row(body: str, *, count_cap: int, byte_cap: int, timeout: float):
            deadline = asyncio.get_running_loop().time() + timeout
            return await module._read_git_oid_lines_bounded(
                (sys.executable, "-u", "-c", body),
                count_cap=count_cap,
                byte_cap=byte_cap,
                deadline=deadline,
            )

        rows = {
            "count": (
                "import sys;sys.stdout.buffer.write(b'1'*40+b'\\n'+b'2'*40+b'\\n'+b'3'*40+b'\\n')",
                2,
                1_000,
                1.0,
                "PS-MSG-LIMIT",
            ),
            "bytes": (
                "import sys;sys.stdout.buffer.write(b'1'*40+b'\\n')",
                2,
                40,
                1.0,
                "PS-MSG-LIMIT",
            ),
            "deadline": (
                "import time;time.sleep(60)",
                2,
                1_000,
                0.1,
                "PS-MSG-READ-TIMEOUT",
            ),
            "duplicate": (
                "import sys;sys.stdout.buffer.write((b'1'*40+b'\\n')*2)",
                2,
                1_000,
                1.0,
                "PS-MSG-FRAME",
            ),
            "malformed": (
                "import sys;sys.stdout.buffer.write(b'x'*40+b'\\n')",
                2,
                1_000,
                1.0,
                "PS-MSG-FRAME",
            ),
        }
        for name, (body, count_cap, byte_cap, timeout, failure_id) in rows.items():
            with self.subTest(name=name):
                result = asyncio.run(run_row(
                    body, count_cap=count_cap, byte_cap=byte_cap, timeout=timeout
                ))
                self.assertIsInstance(result, module.Refusal)
                self.assertEqual(result.failure_id, failure_id, result)

    def test_tree_traversal_frontier_is_bounded_without_a_cache_admission_cap(self) -> None:
        deadline_module = _load_canonical_scanner("_scanner_v3_tree_deadline")

        async def expired_guard():
            loop = asyncio.get_running_loop()
            return deadline_module._tree_traversal_guard(
                deadline=loop.time() - 1.0,
                frontier=0,
            )

        deadline_refusal = asyncio.run(expired_guard())
        self.assertEqual(deadline_refusal.failure_id, "PS-MSG-READ-TIMEOUT")

        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit_file(repo, "nested/value.txt", "clean nested value")
            previous = Path.cwd()
            try:
                os.chdir(repo)
                for name, expected in (("_MAX_TREE_FRONTIER", "refusal"),
                                       ("_MAX_TREE_CACHE_ENTRIES", "clean")):
                    module = _load_canonical_scanner("_scanner_v3_tree_" + name.lower())
                    setattr(module, name, 0)
                    with self.subTest(cap=name):
                        outcome = module._scan_range(
                            "origin", "claude", lambda _line: []
                        )
                        self.assertEqual(outcome.kind, expected)
                        if expected == "refusal":
                            self.assertEqual(outcome.refusal.reason, "tree-frontier")
            finally:
                os.chdir(previous)

    def test_range_mode_self_exemption_for_scanner_copy_inside_range(self) -> None:
        # Guard G3: the scanner's own copy, committed inside a scanned range,
        # must self-exempt under the FOUR-field commit-mode grep shape
        # (`<tip>:<path>:<lineno>:<content>`), not self-block on its own
        # pattern-catalog lines.
        content = CODEX_SCANNER.read_text(encoding="utf-8")
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    self._commit_file(
                        repo,
                        "scripts/universal-hooks/scripts/check-publication-safety.py",
                        content,
                        message="add scanner",
                    )
                    rc, out, err = self._run_range(scanner, repo, "origin", "claude")
                    self.assertEqual(rc, 0, err)

    def test_range_mode_rejects_unconfigured_remote_name_and_redacts_value(self) -> None:
        # F6/F7: an exact configured-remote-name check, and the rejected
        # value must never be echoed (it may carry credentials).
        secret_url = "https://user:token123@example.com/x.git"
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    rc, out, err = self._run_range(scanner, repo, secret_url, "claude")
                    self.assertEqual(rc, 2)
                    self.assertNotIn(secret_url, err)
                    self.assertNotIn("token123", err)
                    self.assertIn("id=PS-MSG-RANGE reason=remote", err)

    def test_range_mode_rejects_glob_remote_value(self) -> None:
        # Remote selection is an exact configured name; glob-like input must
        # never select or combine configured push destinations.
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    rc, out, err = self._run_range(scanner, repo, "*", "claude")
                    self.assertEqual(rc, 2)
                    self.assertIn("id=PS-MSG-RANGE reason=remote", err)

    def test_range_mode_missing_arguments_errors(self) -> None:
        for scanner in SCANNERS:
            with self.subTest(scanner=scanner.parent.parent.name):
                with tempfile.TemporaryDirectory() as td:
                    repo = self._init_range_repo(Path(td))
                    proc = subprocess.run(
                        [sys.executable, str(scanner), "--range", "origin"],
                        cwd=str(repo),
                        capture_output=True, text=True, encoding="utf-8",
                    )
                    self.assertEqual(proc.returncode, 2)


@unittest.skipIf(_git() is None, "needs git on PATH")
class TestPublicationSafetyScannerV3(unittest.TestCase):
    """Item-6 contract guards target the universal owner directly."""

    def _git_run(
        self, repo: Path, *args: str, input_text: str | None = None, check: bool = True
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [_git(), "-C", str(repo), *args],
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=check,
        )

    def _init_range_repo(
        self,
        root: Path,
        *,
        publish_seed: bool = True,
        object_format: str = "sha1",
    ) -> Path:
        origin = root / "origin.git"
        repo = root / "repo"
        format_args = [] if object_format == "sha1" else [f"--object-format={object_format}"]
        subprocess.run(
            [_git(), "init", "-q", "--bare", *format_args, str(origin)], check=True
        )
        subprocess.run(
            [_git(), "init", "-q", "-b", "main", *format_args, str(repo)], check=True
        )
        self._git_run(repo, "config", "user.email", "t@t")
        self._git_run(repo, "config", "user.name", "t")
        self._git_run(repo, "remote", "add", "origin", str(origin))
        self._commit(repo, "seed.txt", "clean seed", "seed")
        if publish_seed:
            self._git_run(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
        return repo

    def _commit(self, repo: Path, name: str, content: str, message: str) -> str:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content + "\n", encoding="utf-8")
        self._git_run(repo, "add", name)
        self._git_run(repo, "commit", "-q", "-F", "-", input_text=message)
        return self._git_run(repo, "rev-parse", "HEAD").stdout.strip()

    def _run_range(self, repo: Path, remote: str = "origin", dst: str = "main") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CANONICAL_SCANNER), "--range", remote, dst],
            cwd=repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux shared subreaper owner"
    )
    def test_default_range_path_finishes_reader_before_tip_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit(repo, "candidate.txt", "clean candidate", "candidate")
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(CANONICAL_SCANNER),
                    "--range",
                    "origin",
                    "main",
                ],
                cwd=repo,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                start_new_session=True,
            )
            try:
                stdout, stderr = process.communicate(timeout=8.0)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate(timeout=2.0)
                self.fail("default range path nested the process-wide owner")

            self.assertEqual(0, process.returncode, stdout + stderr)
            self.assertIn("receipt=v3", stdout)
            self.assertEqual("", stderr)

    def _run_path(self, content: str) -> subprocess.CompletedProcess:
        return self._run_path_process(content)

    def _run_path_process(self, content: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run([_git(), "init", "-q", str(repo)], check=True)
            fixture = repo / "fixture.txt"
            fixture.write_text(content + "\n", encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CANONICAL_SCANNER), "--path", str(fixture)],
                cwd=repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

    def _run_path_batch_full(self, rows: dict[str, str]) -> tuple[int, str]:
        """Run one real path-mode scan over one named fixture row per line."""
        proc = self._run_path_process("\n".join(rows.values()))
        return proc.returncode, proc.stdout + proc.stderr

    def _expected_digest(self, rows: list[str]) -> str:
        ordered = [value.lower() for value in rows]
        frame = lambda value: len(value).to_bytes(8, "big") + value
        digest = hashlib.sha256(
            frame(b"publication-safety-range-receipt-v3")
            + frame(b"commit-set")
        )
        for value in ordered:
            digest.update(frame(value.encode("ascii")))
        return digest.hexdigest()

    def _leak_message(self, label: str) -> str:
        return _join(label, "\n\n", "to", "ken", " = ", "A1B2C3D4E5F6G7H8IJK")

    def test_uppercase_identifier_polarity_matrix(self) -> None:
        families = {
            "password": ("password", "service_password", "servicePassword", "DBPassword", "DBPASSWORD"),
            "secret": ("secret", "service_secret", "serviceSecret", "AWSSecret", "AWSSECRET"),
            "token": ("token", "service_token", "serviceToken", "APIToken", "APITOKEN"),
            "api-key": ("api_key", "service_api_key", "serviceApiKey", "XApiKey", "MYAPIKEY"),
        }
        values = ("A1B2C3D4E5F6G7H8IJK", '"A1B2C3D4E5F6G7H8IJK"')
        blocked_rows: dict[str, str] = {}
        for family, identifiers in families.items():
            for identifier in identifiers:
                for value in values:
                    quoted = "quoted" if value.startswith('"') else "bare"
                    blocked_rows[f"{family}:{identifier}:{quoted}"] = f"{identifier} = {value}"
        self.assertEqual(len(blocked_rows), 40)
        rc, out = self._run_path_batch_full(blocked_rows)
        self.assertEqual(rc, 1, out)
        _assert_batch_finding_lines(self, out, blocked_rows)
        rc, out = self._run_path_batch_full(block_rows())
        self.assertEqual(rc, 1, out)
        _assert_batch_finding_lines(self, out, block_rows())
        rc, out = self._run_path_batch_full(pass_rows())
        self.assertEqual(rc, 0, out)
        pass_rows_for_matrix = {
            "incidental-myatoken": "myatoken = A1B2C3D4E5F6G7H8IJK",
            "declaration-cancellation-token": "CancellationToken cancellationToken = default",
        }
        rc, out = self._run_path_batch_full(pass_rows_for_matrix)
        self.assertEqual(rc, 0, out)

    def test_range_message_exactly_once(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._commit(repo, "one.txt", "clean one", "first clean message")
            self._commit(repo, "two.txt", "clean two", "second clean message")
            selected = self._git_run(
                repo, "rev-list", "--topo-order", "HEAD", "--not", "--remotes=origin"
            ).stdout.splitlines()
            proc = self._run_range(repo)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(f"commits={len(selected)}", proc.stdout)
            self.assertIn(f"commit-set={self._expected_digest(selected)}", proc.stdout)
            self.assertIn("messages=complete", proc.stdout)

    def test_range_object_format_matrix_scans_complete_text_and_binary_graph(self) -> None:
        for object_format, oid_length in (("sha1", 40), ("sha256", 64)):
            with self.subTest(object_format=object_format), tempfile.TemporaryDirectory() as td:
                repo = self._init_range_repo(Path(td), object_format=object_format)
                self.assertEqual(
                    self._git_run(repo, "rev-parse", "--show-object-format").stdout.strip(),
                    object_format,
                )
                self._commit(repo, "nested/text.txt", "clean text", "clean text commit")
                (repo / "binary.bin").write_bytes(b"\0\1\2")
                self._git_run(repo, "add", "binary.bin")
                self._git_run(repo, "commit", "-q", "-m", "clean binary commit")
                tip = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
                commits = self._git_run(
                    repo, "rev-list", "--topo-order", "HEAD", "--not", "--remotes=origin"
                ).stdout.splitlines()
                objects = self._git_run(
                    repo,
                    "rev-list",
                    "--objects",
                    "--no-object-names",
                    "HEAD",
                    "--not",
                    "--remotes=origin",
                ).stdout.splitlines()

                proc = self._run_range(repo)

                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(len(tip), oid_length)
                self.assertTrue(all(len(oid) == oid_length for oid in commits))
                self.assertTrue(all(len(oid) == oid_length for oid in objects))
                self.assertIn(f"commits={len(commits)}", proc.stdout)
                self.assertIn(f"objects={len(objects)}", proc.stdout)
                self.assertIn("blobs=2", proc.stdout)
                self.assertIn("text=1", proc.stdout)
                self.assertIn("binary=1", proc.stdout)
                self.assertIn(f"tip={tip})", proc.stdout)

    def test_range_selection_refuses_unknown_git_object_format(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_unknown_object_format")
        responses = (
            subprocess.CompletedProcess(["git", "remote"], 0, "origin\n", ""),
            subprocess.CompletedProcess(
                ["git", "rev-parse", "--show-object-format"], 0, "sha512\n", ""
            ),
        )
        with mock.patch.object(module, "_run_git", side_effect=responses):
            result = asyncio.run(module._range_selection(
                module.RangeRequest("origin", "main", "main")
            ))

        self.assertIsInstance(result, module.Refusal)
        self.assertEqual(result.failure_id, "PS-MSG-RANGE")
        self.assertEqual(result.phase, "selection")
        self.assertEqual(result.reason, "object-format")

    def test_v3_commit_set_digest_row_mutation(self) -> None:
        rows = ["1" * 40, "2" * 40, "3" * 40]
        for mutation in (rows[:-1], rows + [rows[-1]], [rows[0], rows[1], "4" * 40]):
            with self.subTest(mutation=tuple(mutation)):
                self.assertNotEqual(
                    self._expected_digest(rows), self._expected_digest(mutation)
                )

    def test_range_commit_graph_matrix(self) -> None:
        cases = ("non-tip-body", "trailer", "rename", "delete", "binary", "add-delete", "initial", "other-remote", "merge")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                repo = self._init_range_repo(root, publish_seed=case in {"non-tip-body", "trailer", "rename", "delete", "binary", "add-delete", "merge"})
                message = self._leak_message(case)
                if case == "non-tip-body":
                    self._commit(repo, "a.txt", "clean a", message)
                    self._commit(repo, "b.txt", "clean b", "clean tip")
                elif case == "trailer":
                    self._commit(repo, "a.txt", "clean a", "clean subject\n\nSigned-off-by: t\n" + message)
                elif case == "rename":
                    self._git_run(repo, "mv", "seed.txt", "renamed.txt")
                    self._git_run(repo, "commit", "-q", "-F", "-", input_text=message)
                elif case == "delete":
                    self._git_run(repo, "rm", "seed.txt")
                    self._git_run(repo, "commit", "-q", "-F", "-", input_text=message)
                elif case == "binary":
                    (repo / "binary.bin").write_bytes(b"\0\1\2")
                    self._git_run(repo, "add", "binary.bin")
                    self._git_run(repo, "commit", "-q", "-F", "-", input_text=message)
                elif case == "add-delete":
                    self._commit(repo, "gone.txt", "clean transient", message)
                    self._git_run(repo, "rm", "gone.txt")
                    self._git_run(repo, "commit", "-q", "-m", "clean delete")
                elif case == "initial":
                    self._commit(repo, "initial.txt", "clean initial", message)
                elif case == "other-remote":
                    backup = root / "backup.git"
                    subprocess.run([_git(), "init", "-q", "--bare", str(backup)], check=True)
                    self._git_run(repo, "remote", "add", "backup", str(backup))
                    self._commit(repo, "other.txt", "clean other", message)
                    self._git_run(repo, "push", "-q", "backup", "HEAD:refs/heads/main")
                else:
                    base = self._git_run(repo, "branch", "--show-current").stdout.strip()
                    self._git_run(repo, "checkout", "-q", "-b", "side")
                    self._commit(repo, "side.txt", "clean side", "clean side")
                    self._git_run(repo, "checkout", "-q", base)
                    self._commit(repo, "base.txt", "clean base", "clean base")
                    self._git_run(repo, "merge", "--no-ff", "side", "-q", "-m", message)
                proc = self._run_range(repo)
                self.assertEqual(proc.returncode, 1, f"case={case} out={proc.stdout!r} err={proc.stderr!r}")
                self.assertNotIn("A1B2C3D4E5F6G7H8IJK", proc.stdout + proc.stderr)

    def test_history_diagnostics_matches_constructed_graph(self) -> None:
        # Build the expected disclosure set from the fixture topology, not the
        # same revision-walk command being tested.
        for depth, destination in ((1, "main"), (3, "main"), (3, "new-branch")):
            with self.subTest(depth=depth, destination=destination), tempfile.TemporaryDirectory() as td:
                repo = self._init_range_repo(Path(td))
                self._git_run(repo, "branch", "unrelated")
                self._git_run(repo, "switch", "-q", "unrelated")
                self._commit(repo, "outside.txt", "unrelated local state", "unrelated")
                self._git_run(repo, "switch", "-q", "main")
                self._git_run(repo, "branch", "side")
                expected = [
                    self._commit(repo, f"main-{n}.txt", str(n), f"main {n}")
                    for n in range(depth)
                ]
                self._git_run(repo, "switch", "-q", "side")
                expected.extend(
                    self._commit(repo, f"side-{n}.txt", str(n), f"side {n}")
                    for n in range(depth)
                )
                self._git_run(repo, "switch", "-q", "main")
                self._git_run(repo, "merge", "-q", "--no-ff", "side", "-m", "merged")
                source = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
                expected.append(source)
                proc = subprocess.run(
                    [sys.executable, str(CANONICAL_SCANNER), "--range", "origin",
                     destination, "--range-source", "main", "--history-diagnostics"],
                    cwd=repo, capture_output=True, text=True, encoding="utf-8",
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                report = json.loads(proc.stdout)
                self.assertEqual(report["status"], "clean")
                self.assertFalse(report["publicationAuthority"])
                self.assertTrue(report["reportComplete"])
                self.assertEqual(report["scope"]["sourceOid"], source)
                # V3 binds traversal order. Accept either parent order and any
                # interleaving that respects both parent chains.
                from itertools import combinations

                valid_digests = set()
                for slots in combinations(range(2 * depth), depth):
                    left = iter(reversed(expected[:depth]))
                    right = iter(reversed(expected[depth:-1]))
                    order = [source] + [
                        next(left if i in slots else right) for i in range(2 * depth)
                    ]
                    valid_digests.add(self._expected_digest(order))
                self.assertIn(report["scope"]["commitSetSha256"], valid_digests)
                self.assertEqual(report["commitMessages"], [])

    def test_history_metadata_volume_does_not_stop_individually_valid_commits(self):
        module = _load_canonical_scanner("_scanner_metadata_volume")
        tree = _fixture_object_id("tree", b"")
        message = b"synthetic fixture data\n" * 24_000
        commits = {}
        parent_edges = []
        prior = ()
        for _ in range(33):
            prefix = b"tree " + tree.encode("ascii") + b"\n"
            if prior:
                prefix += b"parent " + prior[0].encode("ascii") + b"\n"
            raw = prefix + b"\n" + message
            oid = _fixture_object_id("commit", raw)
            commits[oid] = raw
            parent_edges.append((oid, prior))
            prior = (oid,)
        parents = tuple(reversed(parent_edges))
        ids = tuple(oid for oid, _ in parents)
        selection = module.RangeSelection(
            "origin", "main", "main", ids[0], ids, (*ids, tree),
            expected_parents=parents,
        )
        self.assertGreater(len(message) * len(ids), 16 * 1024 * 1024)
        self.assertLess(len(message) + 100, 1024 * 1024)

        class Reader:
            async def read(self, oid, _object_type, *, scan_deadline):
                if oid == tree:
                    return module.ObjectReadSuccess(oid, oid, "tree", b"")
                return module.ObjectReadSuccess(oid, oid, "commit", commits[oid])

        seen = []

        def check_text(text, oid, _find_machine_paths, **kwargs):
            self.assertEqual(kwargs["subject_kind"], "commit-message")
            seen.append((oid, len(text)))
            return ()

        async def exercise():
            recorder = module.CoverageRecorder(ids)
            with mock.patch.object(module, "_content_hits", side_effect=check_text):
                result = await module._acquire_history(
                    selection, Reader(), None, recorder,
                    asyncio.get_running_loop().time() + 30,
                )
            self.assertNotIsInstance(result, module.Refusal)
            history, coverage, findings = result
            self.assertEqual(seen, [(oid, len(message)) for oid in ids])
            self.assertEqual(history.commit_set, self._expected_digest(list(ids)))
            self.assertEqual(coverage.scanned_message_oids, ids)
            self.assertEqual(findings, ())

        asyncio.run(exercise())

    def test_history_passes_whole_admitted_blob_to_each_policy_path(self):
        module = _load_canonical_scanner("_scanner_whole_line_owner")
        paths = (b"a.txt", b"b.txt")
        former_cap = 8 * 1024 * 1024
        for size, binary in (
            (former_cap, False), (former_cap + 1, False),
            (former_cap + 1, True), (module._MAX_BLOB_BYTES, True),
        ):
            with self.subTest(size=size, binary=binary):
                payload = (b"\0" if binary else b"X") * (size - 4) + b"TAIL"
                blob = _fixture_object_id("blob", payload)
                raw_tree = b"".join(b"100644 " + path + b"\0" + bytes.fromhex(blob)
                                    for path in paths)
                tree = _fixture_object_id("tree", raw_tree)
                raw_commit = b"tree " + tree.encode("ascii") + b"\n\nsynthetic"
                commit = _fixture_object_id("commit", raw_commit)
                records = {
                    commit: ("commit", raw_commit),
                    tree: ("tree", raw_tree), blob: ("blob", payload),
                }
                selection = module.RangeSelection(
                    "origin", "main", "main", commit, (commit,), (commit, tree, blob)
                )
                seen = []

                class Reader:
                    async def read(self, oid, _object_type, *, scan_deadline):
                        kind, raw = records[oid]
                        return module.ObjectReadSuccess(oid, oid, kind, raw)

                def observe_text(text, path, _machine_paths, *, subject_kind, **_):
                    if subject_kind == "history-blob":
                        number, offset, line = next(module._selected_text_lines(text, path, subject_kind))
                        self.assertEqual((number, offset, len(line), line[-4:]), (1, 0, size, "TAIL"))
                        seen.append(path)
                    return []

                def observe_binary(raw, path, _machine_paths, **_):
                    self.assertEqual((len(raw), raw[-4:]), (size, b"TAIL"))
                    seen.append(path)
                    return []

                async def exercise():
                    with (mock.patch.object(module, "_content_hits", side_effect=observe_text),
                          mock.patch.object(module, "_binary_content_hits", side_effect=observe_binary)):
                        result = await module._acquire_history(
                            selection, Reader(), None, module.CoverageRecorder((commit,)),
                            asyncio.get_running_loop().time() + 15,
                        )
                    self.assertNotIsInstance(result, module.Refusal)
                    history, coverage, findings = result
                    self.assertEqual(seen, [path.decode() for path in paths])
                    self.assertEqual(len(history.subjects), len(paths))
                    self.assertEqual(coverage.scanned_message_oids, (commit,))
                    self.assertEqual(findings, ())

                asyncio.run(exercise())

    def test_oversize_transport_subject_is_classified_locally_without_native_failure_fallback(self):
        module = _load_canonical_scanner("_scanner_large_matcher_subject")
        native_inputs = []
        short = ("fixture small", False)
        large = ("x" * (2 * 1024 * 1024) + " suffix", True)
        candidate = (short, large, ("tail", False))

        class NativeMatcher:
            async def match(self, rows, deadline):
                native_inputs.append(tuple(rows))
                if any(len(text) > 2 * 1024 * 1024 for text, _ in rows):
                    raise ValueError("fixture native engine cannot classify this subject")
                return tuple((("native evidence", text),) for text, _ in rows)

        async def probe():
            owner = module._HistoryProcesses(None, None)
            owner._serial = False
            owner._matcher_context = object()
            owner._matcher = NativeMatcher()
            deadline = asyncio.get_running_loop().time() + 10
            matched = await owner.match(candidate, deadline)
            self.assertEqual(native_inputs, [(short, candidate[2])])
            self.assertEqual(matched, ((("native evidence", "fixture small"),),
                                       None, (("native evidence", "tail"),)))
            self.assertIsNone((await owner.match((large,), deadline))[0])
            self.assertEqual(len(native_inputs), 1)

            class BrokenMatcher:
                async def match(self, rows, deadline):
                    raise ValueError("fixture existing worker failure")

            owner._matcher = BrokenMatcher()
            with self.assertRaisesRegex(ValueError, "existing worker failure"):
                await owner.match(candidate, deadline)

        asyncio.run(probe())

    def test_range_first_push_empty_remote_scans_clean_initial_commit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td), publish_seed=False)

            proc = self._run_range(repo)

            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("publication-safety: clean (range, receipt=v3, commits=1,", proc.stdout)
            self.assertIn("messages=complete", proc.stdout)
            self.assertIn("remote=origin, dst=main, src=main,", proc.stdout)

    def test_range_message_zero_file_nonzero_commit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            self._git_run(repo, "rm", "seed.txt")
            self._git_run(repo, "commit", "-q", "-m", "clean delete")
            proc = self._run_range(repo)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("receipt=v3, commits=1", proc.stdout)
            self.assertIn("blobs=0", proc.stdout)
            self.assertIn("subjects=0", proc.stdout)
            self.assertIn("paths=0", proc.stdout)
            self.assertIn("messages=complete", proc.stdout)

    def test_range_fail_closed_matrix(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_failures")
        for name in ("Refusal", "_decode_commit_message", "_parse_batch_header"):
            self.assertTrue(hasattr(module, name), name)
        failures = (
            (b"tree " + b"1" * 40 + b"\nencoding latin1\n\nclean", "PS-MSG-DECODE"),
            (b"tree " + b"1" * 40 + b"\n\n\xff", "PS-MSG-DECODE"),
            (b"tree " + b"1" * 40 + b"\n\n" + b"a" * (1_048_576 + 1), "PS-MSG-LIMIT"),
        )
        for raw, failure_id in failures:
            with self.subTest(failure_id=failure_id):
                outcome = module._decode_commit_message(raw)
                self.assertEqual(outcome.failure_id, failure_id)
        for header in (b"missing", b"1" * 40 + b" blob 2", b"2" * 40 + b" commit 2", b"1" * 40 + b" commit nope"):
            with self.subTest(header=header[:8]):
                outcome = module._parse_batch_header(header, "1" * 40, "commit")
                self.assertEqual(outcome.failure_id, "PS-MSG-FRAME")
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run([_git(), "init", "-q", str(repo)], check=True)
            proc = self._run_range(repo, "missing")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("PS-MSG-RANGE", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_tip_changed(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_tip")
        self.assertTrue(hasattr(module, "_confirm_tip"))
        refusal = module._confirm_tip(
            "1" * 40, lambda _timeout=None: "2" * 40
        )
        self.assertEqual(refusal.failure_id, "PS-MSG-TIP-CHANGED")

    def test_range_destination_selects_named_commit_and_truthful_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            original_branch = self._git_run(
                repo, "branch", "--show-current"
            ).stdout.strip()
            self._git_run(repo, "switch", "-q", "-c", "candidate")
            candidate_tip = self._commit(
                repo, "candidate-only.txt", "clean candidate", "candidate"
            )
            self._git_run(repo, "switch", "-q", original_branch)
            self._commit(
                repo,
                "head-only.txt",
                _join("to", "ken", " = ", "A1B2C3D4E5F6G7H8IJK"),
                "unrelated head",
            )

            symbolic = self._run_range(repo, dst="candidate")
            full_sha = self._run_range(repo, dst=candidate_tip)

            self.assertEqual(symbolic.returncode, 0, symbolic.stderr)
            self.assertEqual(full_sha.returncode, 0, full_sha.stderr)
            self.assertIn("commits=1", symbolic.stdout)
            self.assertIn("paths=1", symbolic.stdout)
            self.assertIn(
                f"dst=candidate, src=candidate, tip={candidate_tip})",
                symbolic.stdout,
            )
            for field in (
                "commit-set", "object-set", "blob-set", "blob-bytes",
                "subject-set", "path-set", "tip",
            ):
                symbolic_value = symbolic.stdout.split(f"{field}=", 1)[1].split(",", 1)[0].rstrip(")\n")
                full_sha_value = full_sha.stdout.split(f"{field}=", 1)[1].split(",", 1)[0].rstrip(")\n")
                self.assertEqual(symbolic_value, full_sha_value, field)

    def test_range_destination_content_cannot_be_laundered_by_clean_head(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            original_branch = self._git_run(
                repo, "branch", "--show-current"
            ).stdout.strip()
            self._git_run(repo, "switch", "-q", "-c", "candidate")
            self._commit(
                repo,
                "candidate-only.txt",
                _join("to", "ken", " = ", "A1B2C3D4E5F6G7H8IJK"),
                "candidate",
            )
            self._git_run(repo, "switch", "-q", original_branch)
            self._commit(repo, "head-only.txt", "clean head", "unrelated head")

            proc = self._run_range(repo, dst="candidate")

            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("PS-FINDING-CONTENT", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_replace_ref_cannot_substitute_clean_commit_for_pushed_history(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            seed = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
            bad = self._commit(
                repo,
                "bad.txt",
                "clean body",
                self._leak_message("replace-original"),
            )
            tree = self._git_run(repo, "rev-parse", f"{bad}^{{tree}}").stdout.strip()
            replacement = self._git_run(
                repo,
                "commit-tree",
                tree,
                "-p",
                seed,
                input_text="clean replacement\n",
            ).stdout.strip()
            self._git_run(repo, "replace", bad, replacement)
            self._commit(repo, "tip.txt", "clean tip", "clean tip")

            proc = self._run_range(repo)

            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("PS-FINDING-COMMIT-MESSAGE", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_refuses_nonempty_graft_overlay_before_history_scan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            seed = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
            self._commit(
                repo,
                "bad.txt",
                "clean body",
                self._leak_message("grafted-parent"),
            )
            tip = self._commit(repo, "tip.txt", "clean tip", "clean tip")
            grafts = repo / ".git" / "info" / "grafts"
            grafts.parent.mkdir(parents=True, exist_ok=True)
            grafts.write_text(f"{tip} {seed}\n", encoding="ascii")

            proc = self._run_range(repo)

            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("PS-MSG-RANGE", proc.stderr)
            self.assertIn("reason=graft-overlay", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_excludes_only_authoritative_destination_oid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            bad = self._commit(
                repo,
                "bad.txt",
                "clean body",
                self._leak_message("stale-local-remote"),
            )
            self._git_run(repo, "update-ref", "refs/remotes/origin/decoy", bad)
            self._commit(repo, "tip.txt", "clean tip", "clean tip")

            proc = self._run_range(repo)

            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("PS-FINDING-COMMIT-MESSAGE", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_missing_destination_excludes_remote_tips_without_local_tracking(self) -> None:
        for tracking_state in ("missing", "stale"):
            with self.subTest(tracking_state=tracking_state), tempfile.TemporaryDirectory() as td:
                repo = self._init_range_repo(Path(td), publish_seed=False)
                self._commit(
                    repo,
                    "remote-finding.txt",
                    "clean remote body",
                    self._leak_message("remote-main-finding"),
                )
                self._git_run(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
                self._git_run(repo, "switch", "-q", "-c", "new-branch")
                first = self._commit(
                    repo, "new-one.txt", "clean new one", "clean new one"
                )
                self._commit(repo, "new-two.txt", "clean new two", "clean new two")
                tracking_ref = "refs/remotes/origin/main"
                if tracking_state == "missing":
                    self._git_run(repo, "update-ref", "-d", tracking_ref)
                else:
                    self._git_run(repo, "update-ref", tracking_ref, first)

                proc = subprocess.run(
                    [
                        sys.executable,
                        str(CANONICAL_SCANNER),
                        "--range",
                        "origin",
                        "new-branch",
                        "--range-source",
                        "HEAD",
                    ],
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )

                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("publication-safety: clean (range, receipt=v3, commits=2,", proc.stdout)
                self.assertNotIn("PS-FINDING", proc.stdout + proc.stderr)

    def test_range_missing_destination_uses_local_commit_subset_of_remote_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._init_range_repo(root, publish_seed=False)
            self._commit(
                repo,
                "remote-finding.txt",
                "clean remote body",
                self._leak_message("remote-main-finding"),
            )
            self._git_run(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
            tagged_tip = self._commit(
                repo, "tagged-only.txt", "clean tagged only", "clean tagged only"
            )
            self._git_run(
                repo, "tag", "-a", "remote-base", "-m", "remote base", tagged_tip
            )
            self._git_run(repo, "push", "-q", "origin", "refs/tags/remote-base")

            pr_repo = root / "pr-source"
            subprocess.run(
                [_git(), "init", "-q", "-b", "pr-source", str(pr_repo)], check=True
            )
            self._git_run(pr_repo, "config", "user.email", "t@t")
            self._git_run(pr_repo, "config", "user.name", "t")
            pr_tip = self._commit(
                pr_repo, "pr-only.txt", "clean remote pr", "clean remote pr"
            )
            self._git_run(
                pr_repo,
                "push",
                "-q",
                str(root / "origin.git"),
                "HEAD:refs/pull/1/head",
            )
            self.assertNotEqual(
                self._git_run(repo, "cat-file", "-e", pr_tip, check=False).returncode,
                0,
            )

            self._git_run(repo, "switch", "-q", "-c", "new-branch")
            for index in range(3):
                self._commit(
                    repo,
                    f"new-{index}.txt",
                    f"clean new {index}",
                    f"clean new {index}",
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(CANONICAL_SCANNER),
                    "--range",
                    "origin",
                    "new-branch",
                    "--range-source",
                    "HEAD",
                ],
                cwd=repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(
                "publication-safety: clean (range, receipt=v3, commits=3,",
                proc.stdout,
            )
            self.assertNotIn("PS-FINDING", proc.stdout + proc.stderr)

    def test_range_missing_destination_excludes_remote_only_annotated_tag_peel(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            publisher = self._init_range_repo(root, publish_seed=False)
            published = self._commit(
                publisher,
                "published.txt",
                "clean published body",
                self._leak_message("published-tag-history"),
            )
            self._git_run(publisher, "push", "-q", "origin", "HEAD:refs/heads/main")
            self._git_run(
                publisher,
                "tag",
                "-a",
                "published-base",
                "-m",
                "published base",
                published,
            )
            tag_oid = self._git_run(
                publisher, "rev-parse", "refs/tags/published-base"
            ).stdout.strip()
            self._git_run(
                publisher, "push", "-q", "origin", "refs/tags/published-base"
            )

            repo = root / "consumer"
            subprocess.run([_git(), "init", "-q", "-b", "main", str(repo)], check=True)
            self._git_run(repo, "config", "user.email", "t@t")
            self._git_run(repo, "config", "user.name", "t")
            self._git_run(repo, "remote", "add", "origin", str(root / "origin.git"))
            self._git_run(repo, "fetch", "-q", "--no-tags", "origin", "refs/heads/main")
            self._git_run(repo, "reset", "-q", "--hard", "FETCH_HEAD")
            remote_only = self._commit(
                publisher, "remote-only.txt", "clean remote only", "clean remote only"
            )
            self._git_run(
                publisher,
                "tag",
                "-a",
                "remote-only",
                "-m",
                "remote only",
                remote_only,
            )
            remote_only_tag = self._git_run(
                publisher, "rev-parse", "refs/tags/remote-only"
            ).stdout.strip()
            self._git_run(
                publisher, "push", "-q", "origin", "refs/tags/remote-only"
            )
            self._git_run(root / "origin.git", "update-ref", "-d", "refs/heads/main")
            self.assertEqual(
                self._git_run(repo, "cat-file", "-e", published).returncode,
                0,
            )
            self.assertNotEqual(
                self._git_run(repo, "cat-file", "-e", tag_oid, check=False).returncode,
                0,
            )
            self.assertNotEqual(
                self._git_run(repo, "cat-file", "-e", remote_only, check=False).returncode,
                0,
            )
            self.assertNotEqual(
                self._git_run(
                    repo, "cat-file", "-e", remote_only_tag, check=False
                ).returncode,
                0,
            )
            self._git_run(repo, "switch", "-q", "-c", "new-branch")
            self._commit(repo, "new.txt", "clean new", "clean new")

            proc = self._run_range(repo, dst="new-branch")

            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn(
                "publication-safety: clean (range, receipt=v3, commits=1,",
                proc.stdout,
            )
            self.assertNotIn("PS-FINDING", proc.stdout + proc.stderr)

    def test_range_missing_destination_refuses_local_noncommit_remote_tip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            blob = self._git_run(repo, "rev-parse", "HEAD:seed.txt").stdout.strip()
            self._git_run(
                repo, "push", "-q", "origin", f"{blob}:refs/tags/blob-only"
            )
            self._commit(repo, "new.txt", "clean new", "clean new")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(CANONICAL_SCANNER),
                    "--range",
                    "origin",
                    "new-branch",
                    "--range-source",
                    "HEAD",
                ],
                cwd=repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("reason=remote-ref-type", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_missing_destination_refuses_remote_only_tag_peeled_to_local_blob(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            publisher = self._init_range_repo(root)
            blob_oid = self._git_run(
                publisher, "rev-parse", "HEAD:seed.txt"
            ).stdout.strip()

            repo = root / "consumer"
            subprocess.run([_git(), "init", "-q", "-b", "main", str(repo)], check=True)
            self._git_run(repo, "config", "user.email", "t@t")
            self._git_run(repo, "config", "user.name", "t")
            self._git_run(repo, "remote", "add", "origin", str(root / "origin.git"))
            self._git_run(repo, "fetch", "-q", "--no-tags", "origin", "refs/heads/main")
            self._git_run(repo, "reset", "-q", "--hard", "FETCH_HEAD")

            self._git_run(
                publisher, "tag", "-a", "blob-base", "-m", "blob base", blob_oid
            )
            tag_oid = self._git_run(
                publisher, "rev-parse", "refs/tags/blob-base"
            ).stdout.strip()
            self._git_run(publisher, "push", "-q", "origin", "refs/tags/blob-base")
            self._git_run(root / "origin.git", "update-ref", "-d", "refs/heads/main")
            self.assertEqual(
                self._git_run(repo, "cat-file", "-e", blob_oid).returncode,
                0,
            )
            self.assertNotEqual(
                self._git_run(repo, "cat-file", "-e", tag_oid, check=False).returncode,
                0,
            )
            self._git_run(repo, "switch", "-q", "-c", "new-branch")
            self._commit(repo, "new.txt", "clean new", "clean new")

            proc = self._run_range(repo, dst="new-branch")

            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("reason=remote-ref-type", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_missing_destination_refuses_malformed_remote_ref_inventory(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_inventory")
        tip = "1" * 40
        other = "2" * 40
        cases = {
            "invalid-oid": (b"not-an-oid\trefs/heads/main",),
            "malformed-row": (tip.encode("ascii"),),
            "invalid-ref": (f"{tip}\tHEAD".encode("ascii"),),
            "invalid-ref-empty-component": (
                f"{tip}\trefs/heads//main".encode("ascii"),
            ),
            "invalid-ref-dot-component": (
                f"{tip}\trefs/heads/.hidden".encode("ascii"),
            ),
            "invalid-ref-lock-suffix": (
                f"{tip}\trefs/heads/main.lock".encode("ascii"),
            ),
            "invalid-ref-double-dot": (
                f"{tip}\trefs/heads/main..next".encode("ascii"),
            ),
            "invalid-ref-at-brace": (
                f"{tip}\trefs/heads/main@{{next".encode("ascii"),
            ),
            "invalid-ref-forbidden-byte": (
                f"{tip}\trefs/heads/main?next".encode("ascii"),
            ),
            "invalid-ref-trailing-dot": (
                f"{tip}\trefs/heads/main.".encode("ascii"),
            ),
            "invalid-ref-pseudoref": (
                f"{tip}\trefs/tags/base^{{commit}}".encode("ascii"),
            ),
            "orphan-tag-peel": (
                f"{tip}\trefs/tags/base^{{}}".encode("ascii"),
            ),
            "non-tag-peel": (
                f"{tip}\trefs/heads/main".encode("ascii"),
                f"{tip}\trefs/heads/main^{{}}".encode("ascii"),
            ),
            "duplicate-tag-peel": (
                f"{tip}\trefs/tags/base".encode("ascii"),
                f"{other}\trefs/tags/base^{{}}".encode("ascii"),
                f"{other}\trefs/tags/base^{{}}".encode("ascii"),
            ),
            "conflicting-tag-peel": (
                f"{tip}\trefs/tags/base".encode("ascii"),
                f"{tip}\trefs/tags/base^{{}}".encode("ascii"),
                f"{other}\trefs/tags/base^{{}}".encode("ascii"),
            ),
            "duplicate-ref": (
                f"{tip}\trefs/heads/main".encode("ascii"),
                f"{tip}\trefs/heads/main".encode("ascii"),
            ),
            "conflicting-ref": (
                f"{tip}\trefs/heads/main".encode("ascii"),
                f"{other}\trefs/heads/main".encode("ascii"),
            ),
        }

        async def run_case(remote_rows: tuple[bytes, ...]):
            async def fake_reader(argv, **_kwargs):
                if "get-url" in argv:
                    return 0, (b"synthetic-push-destination",)
                if "ls-remote" in argv and "--exit-code" in argv:
                    return 2, ()
                if "ls-remote" in argv:
                    return 0, remote_rows
                if "rev-list" in argv:
                    return 0, (tip.encode("ascii"),)
                raise AssertionError(argv)

            with (
                mock.patch.object(
                    module,
                    "_run_range_git",
                    return_value=subprocess.CompletedProcess(
                        ["git", "remote"], 0, "origin\n", ""
                    ),
                ),
                mock.patch.object(
                    module,
                    "_detect_git_object_format",
                    return_value=module._SHA1_OBJECT_FORMAT,
                ),
                mock.patch.object(module, "_graft_overlay_present", return_value=False),
                mock.patch.object(module, "_resolve_commit", return_value=tip),
                mock.patch.object(module, "_read_git_lines_bounded", side_effect=fake_reader),
                mock.patch.object(
                    module,
                    "_read_git_oid_lines_bounded",
                    new=mock.AsyncMock(return_value=(tip,)),
                ),
            ):
                return await module._range_selection(
                    module.RangeRequest("origin", "new-branch", "HEAD")
                )

        for name, rows in cases.items():
            with self.subTest(case=name):
                outcome = asyncio.run(run_case(rows))
                self.assertIsInstance(outcome, module.Refusal)
                self.assertIn(outcome.failure_id, {"PS-MSG-FRAME", "PS-MSG-RANGE"})

    def test_remote_ref_inventory_preserves_large_mixed_advertisement(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_inventory_mixed")
        head_oid = "1" * 40
        tag_oid = "2" * 40
        peeled_oid = "3" * 40
        pull_oid = "4" * 40
        notes_oid = "5" * 40
        rows = tuple(
            [
                f"{head_oid}\trefs/heads/branch-{index:05d}".encode("ascii")
                for index in range(66)
            ]
            + [
                f"{tag_oid}\trefs/tags/tag-{index:05d}".encode("ascii")
                for index in range(33)
            ]
            + [
                f"{peeled_oid}\trefs/tags/tag-{index:05d}^{{}}".encode("ascii")
                for index in range(7)
            ]
            + [f"{notes_oid}\trefs/notes/commits".encode("ascii")]
            + [
                f"{pull_oid}\trefs/pull/{index}/head".encode("ascii")
                for index in range(1, 612)
            ]
        )
        self.assertEqual(len(rows), 718)

        outcome = module._parse_remote_ref_tip_oids(rows, module._SHA1_OBJECT_FORMAT)

        self.assertIsInstance(outcome, tuple)
        self.assertEqual(len(outcome), 711)
        self.assertEqual(len({tip.refname for tip in outcome}), 711)
        for prefix, count, oid in (
            (b"refs/heads/", 66, head_oid),
            (b"refs/tags/", 33, tag_oid),
            (b"refs/pull/", 611, pull_oid),
            (b"refs/notes/", 1, notes_oid),
        ):
            selected = [tip for tip in outcome if tip.refname.startswith(prefix)]
            self.assertEqual(len(selected), count)
            self.assertTrue(all(tip.oid == oid for tip in selected))
        peeled = [tip for tip in outcome if tip.peeled_oid is not None]
        self.assertEqual(len(peeled), 7)
        self.assertTrue(all(tip.peeled_oid == peeled_oid for tip in peeled))
        self.assertEqual(peeled[0].refname, b"refs/tags/tag-00000")
        self.assertEqual(peeled[-1].refname, b"refs/tags/tag-00006")
        self.assertEqual(outcome[-1].refname, b"refs/pull/611/head")

    def test_range_missing_destination_refuses_over_cap_remote_ref_inventory(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_inventory_cap")
        tip = "1" * 40
        remote_rows = tuple(
            f"{tip}\trefs/heads/branch-{index:05d}".encode("ascii")
            for index in range(module._MAX_REMOTE_REFS + 1)
        )

        async def fake_reader(argv, **_kwargs):
            if "get-url" in argv:
                return 0, (b"synthetic-push-destination",)
            if "ls-remote" in argv and "--exit-code" in argv:
                return 2, ()
            if "ls-remote" in argv:
                return 0, remote_rows
            if "rev-list" in argv:
                return 0, (tip.encode("ascii"),)
            raise AssertionError(argv)

        with (
            mock.patch.object(
                module,
                "_run_range_git",
                return_value=subprocess.CompletedProcess(
                    ["git", "remote"], 0, "origin\n", ""
                ),
            ),
            mock.patch.object(
                module,
                "_detect_git_object_format",
                return_value=module._SHA1_OBJECT_FORMAT,
            ),
            mock.patch.object(module, "_graft_overlay_present", return_value=False),
            mock.patch.object(module, "_resolve_commit", return_value=tip),
            mock.patch.object(module, "_read_git_lines_bounded", side_effect=fake_reader),
            mock.patch.object(
                module,
                "_read_git_oid_lines_bounded",
                new=mock.AsyncMock(return_value=(tip,)),
            ),
        ):
            outcome = asyncio.run(
                module._range_selection(
                    module.RangeRequest("origin", "new-branch", "HEAD")
                )
            )

        self.assertIsInstance(outcome, module.Refusal)
        self.assertEqual(outcome.failure_id, "PS-MSG-LIMIT")

    def test_verified_prior_roots_use_bounded_revision_stdin(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_revision_stdin")
        for fmt in (module._SHA1_OBJECT_FORMAT, module._SHA256_OBJECT_FORMAT):
            tip = "a" * fmt.hex_length
            long_roots = tuple(f"{n:0{fmt.hex_length}x}" for n in range(1, 901))
            self.assertLess(len(long_roots), module._MAX_REMOTE_REFS)
            self.assertGreater(sum(len(oid) + 1 for oid in long_roots), 32767)
            for native in (False, True):
                for exclusions in ((), (long_roots[0],), long_roots):
                    with self.subTest(format=fmt.name, native=native, roots=len(exclusions)):
                        async def run_case():
                            calls = []
                            expected = (tip + "\n" + "".join("^" + oid + "\n" for oid in exclusions)).encode("ascii")

                            async def reader(argv, **kwargs):
                                self.assertTrue("--stdin" in argv, "revisions must not be expanded in Git argv")
                                self.assertLess(len(subprocess.list2cmdline(argv)), 32767)
                                self.assertIs(kwargs["object_format"], fmt)
                                calls.append(argv)
                                store_row = kwargs.get("store_row")
                                if "--use-bitmap-index" in argv:
                                    self.assertEqual(kwargs["input_bytes"], "".join(oid + "\n" for oid in exclusions).encode("ascii"))
                                    self.assertIsNone(kwargs["count_cap"])
                                    self.assertIsNone(kwargs["byte_cap"])
                                    for oid in exclusions:
                                        self.assertTrue(store_row(oid))
                                    return ()
                                self.assertEqual(kwargs["input_bytes"], expected)
                                if "--parents" in argv:
                                    if store_row is None:
                                        return ((tip, ()),)
                                    self.assertTrue(store_row(tip, ()))
                                else:
                                    if store_row is None:
                                        return (tip,)
                                    self.assertTrue(store_row(tip))
                                    if native and exclusions:
                                        self.assertTrue(store_row(exclusions[0]))
                                return ()

                            destination = "refs/heads/new"
                            primary = module.RangeRequest("origin", destination, tip)
                            request = module.NativePushRequest(
                                fmt, {}, "synthetic-endpoint", "", "", "", "", "",
                                (module.NativePushUpdate(b"refs/heads/source", tip,
                                                         destination.encode(), "0" * fmt.hex_length),),
                            )
                            with (
                                mock.patch.object(module, "_detect_git_object_format", return_value=fmt),
                                mock.patch.object(module, "_graft_overlay_present", return_value=False),
                                mock.patch.object(module, "_resolve_commit", return_value=tip),
                                mock.patch.object(module, "_run_range_git", return_value=
                                                  subprocess.CompletedProcess([], 0, "origin\n", "")),
                                mock.patch.object(module, "_unique_push_destination", new=mock.AsyncMock(
                                                  return_value="synthetic-endpoint")),
                                mock.patch.object(module, "_remote_destination_oid", new=mock.AsyncMock(
                                                  return_value=exclusions[0] if len(exclusions) == 1 else None)),
                                mock.patch.object(module, "_remote_ref_tip_oids", new=mock.AsyncMock(return_value=())),
                                mock.patch.object(module, "_local_remote_commit_tip_oids", new=mock.AsyncMock(
                                                  return_value=exclusions)),
                                mock.patch.object(module, "_native_prior_receiver_roots", new=mock.AsyncMock(
                                                  return_value=exclusions)),
                                mock.patch.object(module, "_read_parent_graph_bounded", new=reader),
                                mock.patch.object(module, "_read_git_oid_lines_bounded", new=reader),
                            ):
                                if native:
                                    deadline = module.time.monotonic() + 30
                                    with module._open_history_index(deadline) as index:
                                        result = await module._native_commit_range_selection(
                                            primary, request, deadline, index)
                                else:
                                    result = await module._range_selection(primary)

                            self.assertEqual(len(calls), 2 + int(native and bool(exclusions)))
                            self.assertEqual(result.expected_parents, ((tip, ()),))
                            self.assertEqual(result.expected_oids, (tip,))
                            self.assertEqual(result.object_oids, (tip,))

                        asyncio.run(run_case())

    def test_revision_stdin_matches_git_argv_on_synthetic_graph(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_revision_stdin_real")
        for fmt in (module._SHA1_OBJECT_FORMAT, module._SHA256_OBJECT_FORMAT):
            with self.subTest(format=fmt.name), tempfile.TemporaryDirectory() as td:
                repo = self._init_range_repo(Path(td), publish_seed=False, object_format=fmt.name)
                prior = self._commit(repo, "ancestor.txt", "prior", "prior")
                self._commit(repo, "first.txt", "first", "first")
                tip = self._commit(repo, "tip.txt", "tip", "tip")
                for exclusions in ((), (prior,)):
                    exclusion_args = ("--not", *exclusions) if exclusions else ()
                    flags = ("--parents", "--topo-order")
                    baseline_graph = self._git_run(
                        repo, "--no-replace-objects", "rev-list", *flags, tip, *exclusion_args
                    ).stdout.splitlines()
                    object_flags = ("--objects", "--no-object-names")
                    baseline_objects = self._git_run(
                        repo, "--no-replace-objects", "rev-list", *object_flags, tip, *exclusion_args
                    ).stdout.splitlines()

                    async def read_graph():
                        deadline = asyncio.get_running_loop().time() + 20
                        revisions = module._revision_stdin((tip,), exclusions)
                        argv = (_git(), "-C", str(repo), "--no-replace-objects", "rev-list")
                        graph = await module._read_parent_graph_bounded(
                            (*argv, *flags, "--stdin"), deadline=deadline,
                            object_format=fmt, input_bytes=revisions)
                        objects = await module._read_git_oid_lines_bounded(
                            (*argv, *object_flags, "--stdin"), deadline=deadline,
                            object_format=fmt, input_bytes=revisions, count_cap=100,
                            byte_cap=fmt.list_byte_cap(100))
                        return graph, objects

                    graph, objects = asyncio.run(read_graph())
                    self.assertEqual(graph, tuple((oid, tuple(parents)) for oid, *parents in
                                                 (row.split() for row in baseline_graph)))
                    self.assertEqual(objects, tuple(baseline_objects))

    def test_range_missing_destination_accepts_exact_ref_cap_with_tag_peels(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_inventory_exact_cap")
        tag_oid = "1" * 40
        commit_oid = "2" * 40
        rows = tuple(
            row
            for index in range(module._MAX_REMOTE_REFS)
            for row in (
                f"{tag_oid}\trefs/tags/tag-{index:05d}".encode("ascii"),
                f"{commit_oid}\trefs/tags/tag-{index:05d}^{{}}".encode("ascii"),
            )
        )

        outcome = module._parse_remote_ref_tip_oids(rows, module._SHA1_OBJECT_FORMAT)

        self.assertIsInstance(outcome, tuple)
        self.assertEqual(len(outcome), module._MAX_REMOTE_REFS)
        self.assertTrue(all(row.peeled_oid == commit_oid for row in outcome))

    def test_range_missing_destination_refuses_conflicting_local_tag_peel(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_local_peel")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            local_commit_oid = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
            self._git_run(repo, "tag", "-a", "base", "-m", "base", local_commit_oid)
            tag_oid = self._git_run(repo, "rev-parse", "refs/tags/base").stdout.strip()
            advertised_commit_oid = self._commit(
                repo, "other.txt", "clean other", "clean other"
            )

            async def exercise():
                return await module._local_remote_commit_tip_oids(
                    (
                        module.RemoteRefTip(
                            b"refs/tags/base", tag_oid, advertised_commit_oid
                        ),
                    ),
                    deadline=asyncio.get_running_loop().time() + 5.0,
                    object_format=module._SHA1_OBJECT_FORMAT,
                )

            previous_cwd = Path.cwd()
            os.chdir(repo)
            try:
                outcome = asyncio.run(exercise())
            finally:
                os.chdir(previous_cwd)

        self.assertIsInstance(outcome, module.Refusal)
        self.assertEqual(outcome.failure_id, "PS-MSG-RANGE")
        self.assertEqual(outcome.reason, "remote-ref-type")

    def test_range_missing_destination_remote_ref_query_failure_refuses(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_ref_query_failure")
        refusal = module._refusal("PS-MSG-RANGE", "selection-child")

        async def exercise():
            return await module._remote_ref_tip_oids(
                "synthetic-push-destination",
                deadline=asyncio.get_running_loop().time() + 5.0,
                object_format=module._SHA1_OBJECT_FORMAT,
            )

        with mock.patch.object(
            module,
            "_read_git_lines_bounded",
            new=mock.AsyncMock(return_value=refusal),
        ):
            outcome = asyncio.run(exercise())

        self.assertIs(outcome, refusal)

    def test_range_timeout_reaps_spawned_git_process_tree(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_range_tree_timeout")
        self.assertTrue(hasattr(module, "_run_owned_process"))
        with tempfile.TemporaryDirectory() as td:
            child_pid_path = Path(td) / "child.pid"
            wrapper = (
                "import pathlib,subprocess,sys,time;"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
                "pathlib.Path(sys.argv[1]).write_text(str(child.pid),encoding='ascii');"
                "time.sleep(60)"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                module._run_owned_process(
                    [sys.executable, "-c", wrapper, str(child_pid_path)],
                    timeout=0.5,
                )
            self.assertTrue(child_pid_path.exists(), "wrapper did not spawn its sleeper")
            child_pid = int(child_pid_path.read_text(encoding="ascii"))
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                try:
                    os.kill(child_pid, 0)
                except OSError:
                    break
                time.sleep(0.05)
            else:
                self.fail("timed-out range Git process left its sleeper child alive")

    @unittest.skipIf(os.name == "nt", "POSIX process-group regression")
    def test_posix_timeout_preserves_result_after_group_reap(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_posix_timeout_order")
        with tempfile.TemporaryDirectory() as td:
            pids_path = Path(td) / "pids"
            wrapper = (
                "import os,pathlib,subprocess,sys,time;"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],"
                "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
                "pathlib.Path(sys.argv[1]).write_text(f'{os.getpid()} {child.pid}',encoding='ascii');"
                "time.sleep(60)"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                module._run_owned_process(
                    [sys.executable, "-c", wrapper, str(pids_path)], timeout=0.5
                )
            group_pid = int(pids_path.read_text(encoding="ascii").split()[0])
            with self.assertRaises(ProcessLookupError):
                os.killpg(group_pid, 0)

    @unittest.skipIf(os.name == "nt", "POSIX bounded sync cleanup")
    def test_posix_timeout_preserves_output_with_bounded_post_settlement_communicate(
        self,
    ) -> None:
        module = _load_canonical_scanner("_scanner_sync_bounded_communicate")
        real_popen = module.subprocess.Popen
        communicate_timeouts: list[float | None] = []

        class RecordingProcess:
            def __init__(self, *args, **kwargs):
                self._process = real_popen(*args, **kwargs)

            def __getattr__(self, name):
                return getattr(self._process, name)

            def communicate(self, *args, **kwargs):
                communicate_timeouts.append(kwargs.get("timeout"))
                return self._process.communicate(*args, **kwargs)

        module.subprocess.Popen = RecordingProcess
        started = time.monotonic()
        try:
            with self.assertRaises(subprocess.TimeoutExpired) as captured:
                module._run_owned_process(
                    [
                        sys.executable,
                        "-u",
                        "-c",
                        "import time;print('before-timeout',flush=True);time.sleep(60)",
                    ],
                    timeout=0.2,
                    text=True,
                )
        finally:
            module.subprocess.Popen = real_popen

        self.assertLess(time.monotonic() - started, 4.0)
        self.assertGreaterEqual(len(communicate_timeouts), 2)
        self.assertEqual(0.2, communicate_timeouts[0])
        self.assertIsNotNone(communicate_timeouts[1])
        self.assertIn("before-timeout", captured.exception.output)

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux sync BaseException cleanup"
    )
    def test_posix_keyboard_interrupt_settles_and_reraises_original(self) -> None:
        module = _load_canonical_scanner("_scanner_sync_keyboard_interrupt")
        helper = module._POSIX_PROCESS_GROUP
        initial_state = _linux_child_subreaper_state()
        real_popen = module.subprocess.Popen
        interruption = KeyboardInterrupt("injected-communicate-interrupt")
        created = []

        class InterruptingProcess:
            def __init__(self, *args, **kwargs):
                self._process = real_popen(*args, **kwargs)
                self._first = True
                created.append(self)

            def __getattr__(self, name):
                return getattr(self._process, name)

            def communicate(self, *args, **kwargs):
                if self._first:
                    self._first = False
                    raise interruption
                return self._process.communicate(*args, **kwargs)

        module.subprocess.Popen = InterruptingProcess
        observed_locked = True
        observed_group = True
        observed_closed = False
        try:
            with self.assertRaises(KeyboardInterrupt) as captured:
                module._run_owned_process(
                    [sys.executable, "-c", "import time;time.sleep(60)"],
                    timeout=2.0,
                )
            self.assertIs(interruption, captured.exception)
            observed_locked = helper._LINUX_SUBREAPER_LOCK.locked()
            process = created[0]
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                observed_group = False
            observed_closed = process.stdout.closed and process.stderr.closed
        finally:
            module.subprocess.Popen = real_popen
            if created:
                process = created[0]
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    process._process.communicate(timeout=2.0)
                except (subprocess.TimeoutExpired, OSError, ValueError):
                    pass
            _set_linux_child_subreaper_state(initial_state)
            if helper._LINUX_SUBREAPER_LOCK.locked():
                helper._LINUX_SUBREAPER_LOCK.release()

        self.assertFalse(observed_locked)
        self.assertFalse(observed_group)
        self.assertTrue(observed_closed)

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux child-subreaper regression"
    )
    def test_posix_success_reaps_ignoring_descendant_after_parent_exits(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_posix_exited_parent")
        with tempfile.TemporaryDirectory() as td:
            pids_path = Path(td) / "pids"
            ready_path = Path(td) / "ready"
            wrapper = (
                "import os,pathlib,subprocess,sys,time;"
                "code=\"import os,pathlib,signal,sys,time\\n"
                "signal.signal(signal.SIGTERM,signal.SIG_IGN)\\n"
                "[os.close(fd) for fd in (0,1,2)]\\n"
                "pathlib.Path(sys.argv[1]).write_text('ready',encoding='ascii')\\n"
                "time.sleep(60)\";"
                "child=subprocess.Popen([sys.executable,'-c',code,sys.argv[2]]);"
                "deadline=time.monotonic()+5;"
                "exec(\"while not pathlib.Path(sys.argv[2]).is_file():\\n"
                "    assert time.monotonic()<deadline\\n"
                "    time.sleep(0.01)\");"
                "pathlib.Path(sys.argv[1]).write_text("
                "f'{os.getpid()} {child.pid}',encoding='ascii')"
            )

            result = module._run_owned_process(
                [
                    sys.executable,
                    "-c",
                    wrapper,
                    str(pids_path),
                    str(ready_path),
                ],
                timeout=2.0,
            )

            self.assertEqual(0, result.returncode)
            process_group, descendant_pid = map(
                int, pids_path.read_text(encoding="ascii").split()
            )
            with self.assertRaises(ProcessLookupError):
                os.killpg(process_group, 0)
            self.assertFalse(Path(f"/proc/{descendant_pid}").exists())

    @unittest.skipIf(os.name == "nt", "POSIX process-group regression")
    def test_posix_async_cancel_returns_refusal_after_group_reap(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_posix_cancel_order")
        with tempfile.TemporaryDirectory() as td:
            pids_path = Path(td) / "pids"
            wrapper = (
                "import os,pathlib,subprocess,sys,time;"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],"
                "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
                "pathlib.Path(sys.argv[1]).write_text(f'{os.getpid()} {child.pid}',encoding='ascii');"
                "time.sleep(60)"
            )

            async def exercise_cancel():
                task = asyncio.create_task(module._read_git_lines_bounded(
                    (sys.executable, "-u", "-c", wrapper, str(pids_path)),
                    byte_cap=1024,
                    line_cap=256,
                    deadline=asyncio.get_running_loop().time() + 5.0,
                    accepted_codes=frozenset({0}),
                ))
                deadline = asyncio.get_running_loop().time() + 1.0
                while not pids_path.exists():
                    self.assertLess(asyncio.get_running_loop().time(), deadline)
                    await asyncio.sleep(0.01)
                task.cancel()
                return await task

            outcome = asyncio.run(exercise_cancel())
            self.assertIsInstance(outcome, module.Refusal)
            self.assertEqual(outcome.reason, "cancelled")
            group_pid = int(pids_path.read_text(encoding="ascii").split()[0])
            with self.assertRaises(ProcessLookupError):
                os.killpg(group_pid, 0)

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux asyncio child observation"
    )
    def test_async_owner_observes_direct_status_without_stealing_child_reap(self) -> None:
        module = _load_canonical_scanner("_scanner_async_direct_observation")

        async def exercise():
            process, owner, observation = await module._create_owned_async_process(
                (sys.executable, "-c", "raise SystemExit(7)"),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(asyncio.shield(observation.task), timeout=2.0)
            settled = await module._settle_owned_async_process(
                process,
                owner,
                observation,
                drain_readers=(process.stdout, process.stderr),
            )
            return process, observation, settled

        process, observation, settled = asyncio.run(exercise())
        self.assertTrue(settled)
        self.assertEqual(7, process.returncode)
        self.assertEqual(7, observation.poll())
        self.assertTrue(observation.task.done())

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux asyncio group signal ownership"
    )
    def test_async_owner_alone_sends_term_then_kill(self) -> None:
        module = _load_canonical_scanner("_scanner_async_owner_signals")
        helper = module._POSIX_PROCESS_GROUP
        real_os = helper.os
        signals: list[int] = []
        temp = tempfile.TemporaryDirectory()
        ready = Path(temp.name) / "ready"

        def killpg(process_group: int, signum: int) -> None:
            if signum:
                signals.append(signum)
            real_os.killpg(process_group, signum)

        helper.os = SimpleNamespace(
            **{
                name: getattr(real_os, name)
                for name in dir(real_os)
                if not name.startswith("__") and name != "killpg"
            },
            killpg=killpg,
        )
        try:
            async def exercise():
                process, owner, observation = await module._create_owned_async_process(
                    (
                        sys.executable,
                        "-c",
                        "import pathlib,signal,sys,time;"
                        "signal.signal(signal.SIGTERM,signal.SIG_IGN);"
                        "pathlib.Path(sys.argv[1]).write_text('ready',encoding='ascii');"
                        "time.sleep(60)",
                        str(ready),
                    ),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                process.terminate = mock.Mock(
                    side_effect=AssertionError("async transport terminate called")
                )
                process.kill = mock.Mock(
                    side_effect=AssertionError("async transport kill called")
                )
                deadline = asyncio.get_running_loop().time() + 2.0
                while not ready.is_file():
                    self.assertLess(asyncio.get_running_loop().time(), deadline)
                    await asyncio.sleep(0.01)
                settled = await module._settle_owned_async_process(
                    process,
                    owner,
                    observation,
                    timeout_seconds=1.0,
                    drain_readers=(process.stdout, process.stderr),
                )
                return process, observation, settled

            process, observation, settled = asyncio.run(exercise())
        finally:
            helper.os = real_os
            temp.cleanup()

        self.assertTrue(settled)
        self.assertEqual([signal.SIGTERM, signal.SIGKILL], signals)
        self.assertIsNotNone(process.returncode)
        self.assertEqual(process.returncode, observation.poll())

    @unittest.skipUnless(
        sys.platform.startswith("linux"), "Linux asyncio output drain"
    )
    def test_async_one_shot_settlement_drains_output_to_eof_without_pending_task(self) -> None:
        module = _load_canonical_scanner("_scanner_async_output_drain")

        async def exercise():
            process, owner, observation = await module._create_owned_async_process(
                (
                    sys.executable,
                    "-c",
                    "import os,time;os.write(1,b'x'*65536);time.sleep(60)",
                ),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            settled = await module._settle_owned_async_process(
                process,
                owner,
                observation,
                timeout_seconds=1.0,
                drain_readers=(process.stdout, process.stderr),
            )
            pending = {
                task
                for task in asyncio.all_tasks()
                if task is not asyncio.current_task() and not task.done()
            }
            return process, observation, settled, pending

        process, observation, settled, pending = asyncio.run(exercise())
        self.assertTrue(settled)
        self.assertTrue(process.stdout.at_eof())
        self.assertTrue(process.stderr.at_eof())
        self.assertTrue(observation.task.done())
        self.assertEqual(set(), pending)

    def test_range_settles_descendants_after_parent_exit(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_range_parent_exit")
        for exit_code in (0, 7):
            with self.subTest(exit_code=exit_code), tempfile.TemporaryDirectory() as td:
                child_pid_path = Path(td) / "child.pid"
                wrapper = (
                    "import pathlib,subprocess,sys;"
                    "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],"
                    "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
                    "pathlib.Path(sys.argv[1]).write_text(str(child.pid),encoding='ascii');"
                    "sys.exit(int(sys.argv[2]))"
                )
                outcome = module._run_owned_process(
                    [
                        sys.executable, "-c", wrapper, str(child_pid_path),
                        str(exit_code),
                    ],
                    timeout=2.0,
                )
                self.assertEqual(outcome.returncode, exit_code)
                child_pid = int(child_pid_path.read_text(encoding="ascii"))
                try:
                    os.kill(child_pid, 0)
                except OSError:
                    pass
                else:
                    self.fail(
                        f"range parent exit {exit_code} left its sleeper child alive"
                    )

    def test_object_reader_close_settles_exited_parent_descendants(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_reader_close_tree")
        with tempfile.TemporaryDirectory() as td:
            child_pid_path = Path(td) / "child.pid"
            wrapper = (
                "import pathlib,subprocess,sys;"
                "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],"
                "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
                "pid_file=pathlib.Path(sys.argv[1]);"
                "pending=pid_file.with_suffix('.pending');"
                "pending.write_text(str(child.pid),encoding='ascii');"
                "pending.replace(pid_file);"
                "sys.stdin.buffer.read()"
            )

            async def exercise_reader_close():
                reader = module.ObjectReaderSession(
                    argv=(sys.executable, "-u", "-c", wrapper, str(child_pid_path)),
                    request_timeout=1.0,
                    settle_timeout=1.0,
                )
                self.assertIsNone(await reader.start())
                deadline = asyncio.get_running_loop().time() + 1.0
                while not child_pid_path.exists():
                    self.assertLess(asyncio.get_running_loop().time(), deadline)
                    await asyncio.sleep(0.01)
                self.assertIsNone(await reader.finalize())

            asyncio.run(exercise_reader_close())
            child_pid = int(child_pid_path.read_text(encoding="ascii"))
            try:
                os.kill(child_pid, 0)
            except OSError:
                pass
            else:
                self.fail("object-reader close left its sleeper child alive")

    def test_range_remote_probes_use_fresh_aliases_and_hide_push_destination(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_pushurl_transport")
        canary = _join("https://probe-user:", "credential-canary", "@example.invalid/repo.git")
        captured: list[tuple[tuple[str, ...], dict[str, str]]] = []

        async def fake_reader(argv, **kwargs):
            captured.append((argv, kwargs["env"]))
            if "--exit-code" in argv:
                return 2, ()
            return 0, ((b"1" * 40) + b"\trefs/heads/main",)

        async def exercise_remote_probes():
            destination = await module._remote_destination_oid(
                canary,
                "main",
                deadline=asyncio.get_running_loop().time() + 5.0,
                object_format=module._SHA1_OBJECT_FORMAT,
            )
            refs = await module._remote_ref_tip_oids(
                canary,
                deadline=asyncio.get_running_loop().time() + 5.0,
                object_format=module._SHA1_OBJECT_FORMAT,
            )
            return destination, refs

        stderr = io.StringIO()
        with (
            mock.patch.object(
                module.secrets,
                "token_hex",
                side_effect=("a" * 64, "b" * 64),
            ) as nonce,
            mock.patch.object(module, "_read_git_lines_bounded", side_effect=fake_reader),
        ):
            with contextlib.redirect_stderr(stderr):
                destination, refs = asyncio.run(exercise_remote_probes())

        self.assertIsNone(destination)
        self.assertEqual(len(refs), 1)
        self.assertEqual(nonce.call_args_list, [mock.call(32), mock.call(32)])
        self.assertEqual(len(captured), 2)
        aliases: list[str] = []
        for argv, child_env in captured:
            alias = next(value for value in argv if value.startswith("publication-safety-probe://"))
            aliases.append(alias)
            self.assertRegex(alias, r"^publication-safety-probe://[0-9a-f]{64}$")
            self.assertNotIn(canary, repr(argv) + stderr.getvalue())
            self.assertEqual(child_env["GIT_CONFIG_COUNT"], "1")
            self.assertEqual(child_env["GIT_CONFIG_KEY_0"], f"url.{canary}.insteadOf")
            self.assertEqual(child_env["GIT_CONFIG_VALUE_0"], alias)
            self.assertNotIn(canary, child_env.values())
        self.assertNotEqual(aliases[0], aliases[1])

    def test_range_remote_probe_fresh_alias_resists_rewrite_scopes(self) -> None:
        for rewrite_scope in ("system", "global", "local"):
            with self.subTest(rewrite_scope=rewrite_scope), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                repo = self._init_range_repo(root)
                first_target = root / "origin.git"
                second_target = root / "second.git"
                subprocess.run(
                    [_git(), "init", "-q", "--bare", str(second_target)], check=True
                )

                synthetic_remote = f"freeze-probe-{rewrite_scope}://repository"
                first_url = first_target.resolve().as_uri()
                second_url = second_target.resolve().as_uri()
                isolated_system = root / "system.gitconfig"
                isolated_global = root / "global.gitconfig"
                isolated_system.write_text("", encoding="utf-8")
                isolated_global.write_text("", encoding="utf-8")
                scanner_env = os.environ.copy()
                scanner_env.update({
                    "GIT_CONFIG_SYSTEM": str(isolated_system),
                    "GIT_CONFIG_GLOBAL": str(isolated_global),
                })
                scanner_env.pop("GIT_CONFIG_NOSYSTEM", None)
                config_argv = {
                    "system": [_git(), "config", "--file", str(isolated_system)],
                    "global": [_git(), "config", "--file", str(isolated_global)],
                    "local": [_git(), "-C", str(repo), "config", "--local"],
                }[rewrite_scope]
                for key, value in (
                    (f"url.{first_url}.insteadOf", synthetic_remote),
                    (f"url.{second_url}.insteadOf", first_url),
                    (f"url.{second_url}.insteadOf", "publication-safety-probe://"),
                ):
                    subprocess.run(
                        [*config_argv, "--add", key, value],
                        cwd=root,
                        check=True,
                        capture_output=True,
                    )
                self._git_run(repo, "remote", "set-url", "origin", synthetic_remote)

                frozen = subprocess.run(
                    [_git(), "-C", str(repo), "remote", "get-url", "--push", "--all", "origin"],
                    env=scanner_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                ).stdout.strip()
                self.assertEqual(frozen, first_url)

                omitted_without_pin = self._commit(
                    repo,
                    "finding.txt",
                    "clean body",
                    self._leak_message(f"{rewrite_scope}-rewrite-finding"),
                )
                self._git_run(
                    repo,
                    "push",
                    "-q",
                    second_url,
                    "HEAD:refs/heads/main",
                )
                self._commit(repo, "tip.txt", "clean tip", "clean tip")

                direct_url_probe = subprocess.run(
                    [_git(), "-C", str(repo), "ls-remote", "--refs", first_url, "refs/heads/main"],
                    env=scanner_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                self.assertEqual(
                    direct_url_probe.stdout.split("\t", 1)[0],
                    omitted_without_pin,
                    "a direct URL remains subject to a chained insteadOf rewrite",
                )

                fresh_alias = "publication-safety-probe://" + ("c" * 64)
                binding_env = scanner_env.copy()
                for key in tuple(binding_env):
                    if key == "GIT_CONFIG_COUNT" or re.fullmatch(
                        r"GIT_CONFIG_(?:KEY|VALUE)_\d+", key
                    ):
                        del binding_env[key]
                binding_env.update({
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": f"url.{first_url}.insteadOf",
                    "GIT_CONFIG_VALUE_0": fresh_alias,
                })
                one_pass_probe = subprocess.run(
                    [_git(), "-C", str(repo), "ls-remote", "--refs", fresh_alias, "refs/heads/main"],
                    env=binding_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                seed = self._git_run(repo, "rev-parse", "HEAD~2").stdout.strip()
                self.assertEqual(one_pass_probe.stdout.split("\t", 1)[0], seed)

                proc = subprocess.run(
                    [sys.executable, str(CANONICAL_SCANNER), "--range", "origin", "main"],
                    cwd=repo,
                    env=scanner_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )

                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("PS-FINDING-COMMIT-MESSAGE", proc.stderr)
                self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)
                for hidden in (
                    synthetic_remote,
                    first_url,
                    second_url,
                    "publication-safety-probe://",
                ):
                    self.assertNotIn(hidden, proc.stdout + proc.stderr)

    def test_range_remote_probe_binding_preserves_git_config_visibility(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_probe_config_visibility")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            config_path = root / "global.gitconfig"
            destination = "ext::git-upload-pack synthetic/repository.git"
            subprocess.run(
                [_git(), "config", "--file", str(config_path), "credential.helper", "synthetic-helper"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [_git(), "config", "--file", str(config_path), "protocol.ext.allow", "always"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            ambient = {
                "GIT_CONFIG_GLOBAL": str(config_path),
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "discarded.synthetic",
                "GIT_CONFIG_VALUE_0": "discarded",
            }
            with (
                mock.patch.dict(os.environ, ambient, clear=False),
                mock.patch.object(module.secrets, "token_hex", return_value="d" * 64),
            ):
                binding = module._remote_probe_binding(destination)

            self.assertNotIsInstance(binding, module.Refusal)
            alias, child_env = binding
            self.assertEqual(alias, "publication-safety-probe://" + ("d" * 64))
            self.assertEqual(child_env["GIT_CONFIG_COUNT"], "2")
            self.assertEqual(child_env["GIT_CONFIG_KEY_0"], "discarded.synthetic")
            self.assertEqual(child_env["GIT_CONFIG_VALUE_0"], "discarded")
            self.assertEqual(child_env["GIT_CONFIG_KEY_1"], f"url.{destination}.insteadOf")
            self.assertEqual(child_env["GIT_CONFIG_VALUE_1"], alias)

            for key, expected in (
                ("credential.helper", "synthetic-helper"),
                ("protocol.ext.allow", "always"),
            ):
                visible = subprocess.run(
                    [_git(), "config", "--get", key],
                    cwd=root,
                    env=child_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                self.assertEqual(visible.stdout.strip(), expected)

            parsed_self_map = subprocess.run(
                [_git(), "config", "--get", f"url.{destination}.insteadOf"],
                cwd=root,
                env=child_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            self.assertEqual(parsed_self_map.stdout.strip(), alias)


    def test_range_remote_probe_binding_preserves_inherited_command_scope_config(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_probe_inherited_command_scope")
        ambient = {
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "credential.useHttpPath",
            "GIT_CONFIG_VALUE_0": "true",
            "GIT_CONFIG_KEY_1": "protocol.file.allow",
            "GIT_CONFIG_VALUE_1": "never",
        }
        with (
            mock.patch.dict(os.environ, ambient, clear=False),
            mock.patch.object(module.secrets, "token_hex", return_value="e" * 64),
        ):
            binding = module._remote_probe_binding("https://example.invalid/repository.git")

        self.assertNotIsInstance(binding, module.Refusal)
        alias, child_env = binding
        self.assertEqual(child_env["GIT_CONFIG_COUNT"], "3")
        self.assertEqual(child_env["GIT_CONFIG_KEY_0"], "credential.useHttpPath")
        self.assertEqual(child_env["GIT_CONFIG_VALUE_0"], "true")
        self.assertEqual(child_env["GIT_CONFIG_KEY_1"], "protocol.file.allow")
        self.assertEqual(child_env["GIT_CONFIG_VALUE_1"], "never")
        self.assertEqual(child_env["GIT_CONFIG_KEY_2"], "url.https://example.invalid/repository.git.insteadOf")
        self.assertEqual(child_env["GIT_CONFIG_VALUE_2"], alias)

    def test_range_remote_probe_binding_refuses_malformed_command_scope_config(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_probe_malformed_command_scope")
        cases = (
            {"GIT_CONFIG_COUNT": "bogus"},
            {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "only-key"},
            {"GIT_CONFIG_COUNT": "0", "GIT_CONFIG_KEY_0": "orphan", "GIT_CONFIG_VALUE_0": "orphan"},
        )
        for ambient in cases:
            with self.subTest(ambient=ambient), mock.patch.dict(os.environ, ambient, clear=False):
                for key in tuple(os.environ):
                    if key.startswith("GIT_CONFIG_") and key not in ambient:
                        os.environ.pop(key, None)
                outcome = module._remote_probe_binding("https://example.invalid/repository.git")
                self.assertIsInstance(outcome, module.Refusal)
                self.assertEqual(outcome.failure_id, "PS-MSG-RANGE")
                self.assertEqual(outcome.reason, "remote-binding")

    def test_range_remote_probe_rng_failure_refuses_before_git(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_remote_probe_rng_failure")
        reader = mock.AsyncMock(side_effect=AssertionError("Git must not run"))

        async def exercise_remote_probes():
            destination = await module._remote_destination_oid(
                "https://example.invalid/repository.git",
                "main",
                deadline=asyncio.get_running_loop().time() + 5.0,
                object_format=module._SHA1_OBJECT_FORMAT,
            )
            refs = await module._remote_ref_tip_oids(
                "https://example.invalid/repository.git",
                deadline=asyncio.get_running_loop().time() + 5.0,
                object_format=module._SHA1_OBJECT_FORMAT,
            )
            return destination, refs

        with (
            mock.patch.object(module.secrets, "token_hex", side_effect=OSError("rng unavailable")),
            mock.patch.object(module, "_read_git_lines_bounded", new=reader),
        ):
            outcomes = asyncio.run(exercise_remote_probes())

        for outcome in outcomes:
            self.assertIsInstance(outcome, module.Refusal)
            self.assertEqual(outcome.failure_id, "PS-MSG-RANGE")
            self.assertEqual(outcome.reason, "remote-binding")
        reader.assert_not_awaited()

    def test_range_uses_unique_pushurl_not_fetch_url_for_destination_oid(self) -> None:
        for push_has_seed in (True, False):
            with self.subTest(push_has_seed=push_has_seed), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                repo = self._init_range_repo(root)
                push_target = root / "push.git"
                subprocess.run(
                    [_git(), "init", "-q", "--bare", str(push_target)], check=True
                )
                seed = self._git_run(repo, "rev-parse", "HEAD").stdout.strip()
                if push_has_seed:
                    self._git_run(
                        repo,
                        "push",
                        "-q",
                        str(push_target),
                        f"{seed}:refs/heads/main",
                    )
                self._commit(
                    repo,
                    "bad.txt",
                    "clean body",
                    self._leak_message("fetch-ahead-push-behind"),
                )
                self._git_run(repo, "push", "-q", "origin", "HEAD:refs/heads/main")
                self._commit(repo, "tip.txt", "clean tip", "clean tip")
                self._git_run(
                    repo, "config", "remote.origin.pushurl", str(push_target)
                )

                proc = self._run_range(repo)

                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("PS-FINDING-COMMIT-MESSAGE", proc.stderr)
                self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_refuses_multiple_configured_push_destinations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = self._init_range_repo(root)
            first = root / "push-one.git"
            second = root / "push-two.git"
            for target in (first, second):
                subprocess.run([_git(), "init", "-q", "--bare", str(target)], check=True)
                self._git_run(
                    repo, "config", "--add", "remote.origin.pushurl", str(target)
                )
            self._commit(repo, "tip.txt", "clean tip", "clean tip")

            proc = self._run_range(repo)

            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
            self.assertIn("PS-MSG-RANGE", proc.stderr)
            self.assertIn("reason=push-destination", proc.stderr)
            self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_source_override_is_explicit_and_truthful_in_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            original_branch = self._git_run(
                repo, "branch", "--show-current"
            ).stdout.strip()
            self._git_run(repo, "switch", "-q", "-c", "candidate")
            self._commit(repo, "candidate.txt", "clean candidate", "candidate")
            self._git_run(repo, "switch", "-q", original_branch)
            source_tip = self._commit(repo, "source.txt", "clean source", "source")

            proc = subprocess.run(
                [
                    sys.executable, str(CANONICAL_SCANNER),
                    "--range", "origin", "candidate",
                    "--range-source", source_tip,
                ],
                cwd=repo,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(
                f"dst=candidate, src={source_tip}, tip={source_tip})",
                proc.stdout,
            )

    def test_range_destination_refuses_missing_and_noncommit_objects(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            blob = self._git_run(repo, "rev-parse", "HEAD:seed.txt").stdout.strip()
            self._git_run(repo, "update-ref", "refs/tags/blob-only", blob)

            for destination in ("missing", "refs/tags/blob-only"):
                with self.subTest(destination=destination):
                    proc = self._run_range(repo, dst=destination)
                    self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                    self.assertIn("id=PS-MSG-RANGE", proc.stderr)
                    self.assertNotIn("publication-safety: clean", proc.stdout + proc.stderr)

    def test_range_destination_drift_refuses_after_real_acquisition(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_destination_drift")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            original_branch = self._git_run(
                repo, "branch", "--show-current"
            ).stdout.strip()
            self._git_run(repo, "switch", "-q", "-c", "candidate")
            self._commit(repo, "candidate-only.txt", "clean candidate", "candidate")
            self._git_run(repo, "switch", "-q", original_branch)
            replacement_tip = self._commit(
                repo, "replacement.txt", "clean replacement", "replacement"
            )
            moved = False

            def move_destination(_event, _oid) -> None:
                nonlocal moved
                if not moved:
                    self._git_run(
                        repo, "update-ref", "refs/heads/candidate", replacement_tip
                    )
                    moved = True

            with contextlib.chdir(repo):
                outcome = asyncio.run(module._scan_range_async(
                    "origin", "candidate", lambda _line: [],
                    coverage_observer=move_destination,
                ))

            self.assertTrue(moved)
            self.assertEqual(outcome.kind, "refusal")
            self.assertEqual(outcome.refusal.failure_id, "PS-MSG-TIP-CHANGED")

    def test_range_destination_ignores_unrelated_head_drift(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_unrelated_head")
        with tempfile.TemporaryDirectory() as td:
            repo = self._init_range_repo(Path(td))
            original_branch = self._git_run(
                repo, "branch", "--show-current"
            ).stdout.strip()
            self._git_run(repo, "switch", "-q", "-c", "candidate")
            candidate_tip = self._commit(
                repo, "candidate-only.txt", "clean candidate", "candidate"
            )
            self._git_run(repo, "switch", "-q", original_branch)
            self._commit(repo, "head-only.txt", "clean head", "unrelated head")
            moved = False

            def move_head(_event, _oid) -> None:
                nonlocal moved
                if not moved:
                    self._git_run(
                        repo, "symbolic-ref", "HEAD", "refs/heads/candidate"
                    )
                    moved = True

            with contextlib.chdir(repo):
                outcome = asyncio.run(module._scan_range_async(
                    "origin", "candidate", lambda _line: [],
                    coverage_observer=move_head,
                ))

            self.assertTrue(moved)
            self.assertEqual(outcome.kind, "clean", outcome.refusal)
            self.assertEqual(outcome.selection.tip, candidate_tip)

    def test_receipt_v3_canonicalization(self) -> None:
        module = _load_canonical_scanner("_scanner_v3_receipt")
        rows = ["2" * 40, "1" * 40]
        selection = module.RangeSelection(
            "origin one", "refs/heads/topic", "refs/heads/topic", "2" * 40,
            tuple(rows), tuple(rows),
        )
        history = _empty_history_proof(module, selection)
        line = module._serialize_range_receipt_v3(
            history, selection.remote, selection.destination,
            selection.source, selection.tip,
        )
        self.assertEqual(
            line,
            "publication-safety: clean (range, receipt=v3, commits=2, "
            f"commit-set={self._expected_digest(rows)}, messages=complete, "
            f"objects=2, object-set={history.object_set}, blobs=0, "
            f"blob-set={history.blob_set}, blob-bytes=0, text=0, binary=0, "
            f"subjects=0, subject-set={history.subject_set}, paths=0, "
            f"path-set={history.path_set}, history=complete, "
            "remote=origin%20one, dst=refs%2Fheads%2Ftopic, "
            "src=refs%2Fheads%2Ftopic, tip=" + "2" * 40 + ")",
        )
        self.assertFalse(hasattr(module, "_serialize_range_receipt_v2"))

    def test_range_contract_unchanged_after_staged_delta(self) -> None:
        self.test_receipt_v3_canonicalization()

    def test_redacted_finding_output(self) -> None:
        sentinel = "A1B2C3D4E5F6G7H8IJK"
        proc = self._run_path(_join("to", "ken", " = ", sentinel))
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn(sentinel, proc.stdout + proc.stderr)
        self.assertIn("PS-FINDING-CONTENT", proc.stderr)
        self.assertIn("line=1", proc.stderr)
        self.assertIn("class=", proc.stderr)

    def test_tracked_and_path_no_message_fields(self) -> None:
        path_proc = self._run_path("clean content")
        self.assertEqual(path_proc.returncode, 0, path_proc.stderr)
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run([_git(), "init", "-q", str(repo)], check=True)
            self._git_run(repo, "config", "user.email", "t@t")
            self._git_run(repo, "config", "user.name", "t")
            (repo / "clean.txt").write_text("clean content\n", encoding="utf-8")
            self._git_run(repo, "add", "clean.txt")
            tracked_proc = subprocess.run(
                [sys.executable, str(CANONICAL_SCANNER)], cwd=repo,
                capture_output=True, text=True, encoding="utf-8",
            )
        self.assertEqual(tracked_proc.returncode, 0, tracked_proc.stderr)
        for output in (path_proc.stdout, tracked_proc.stdout):
            self.assertNotIn("commits=", output)
            self.assertNotIn("commit-set=", output)
            self.assertNotIn("messages=", output)


class TestPublicationSafetyScannerR2Contract(unittest.TestCase):
    """Durable R2 guards for lifecycle, multiplicity, and typed redaction."""

    def _module(self, suffix: str):
        return _load_canonical_scanner("_scanner_r2_" + suffix)

    def test_object_reader_uses_owner_deadline_without_inventing_shorter_limit(self) -> None:
        module = self._module("object_deadline")
        oid = "a" * 40
        for operation in ("read", "classify"):
            for case, owner, explicit, expected, writes in (
                ("within-owner", 120.0, None, None, True),
                ("expired-owner", 100.0, None, "PS-MSG-READ-TIMEOUT", False),
                ("invalid-owner", float("inf"), None, "PS-MSG-READ-TIMEOUT", False),
                ("short-owner", 104.0, None, "PS-MSG-READ-TIMEOUT", True),
                ("short-explicit", 120.0, 4.0, "PS-MSG-READ-TIMEOUT", True),
                ("standalone-default", None, None, "PS-MSG-READ-TIMEOUT", True),
                ("standalone-explicit", None, 8.0, None, True),
            ):
                with self.subTest(operation=operation, case=case):
                    async def exercise():
                        loop = asyncio.get_running_loop()
                        elapsed = 100.0
                        read_deadlines = []
                        stdin = mock.Mock(drain=mock.AsyncMock())
                        stdout = mock.Mock(
                            readline=mock.AsyncMock(return_value=(oid + " blob 1\n").encode("ascii")),
                            readexactly=mock.AsyncMock(side_effect=(b"x", b"\n")),
                        )
                        reader = module._AsyncGitObjectReader(
                            **({} if explicit is None else {"request_timeout": explicit})
                        )
                        reader._process = mock.Mock(stdin=stdin, stdout=stdout)
                        reader._state = module.ReaderState.ACTIVE

                        async def complete(awaitable, deadline):
                            nonlocal elapsed
                            read_deadlines.append(deadline)
                            # More than the old five-second default before the first operation completes.
                            elapsed = 106.0
                            if elapsed >= deadline:
                                awaitable.close()
                                raise asyncio.TimeoutError
                            return await awaitable

                        with mock.patch.object(loop, "time", side_effect=lambda: elapsed), \
                                mock.patch.object(reader, "_within", new=complete):
                            if operation == "read":
                                result = await reader.read(oid, "blob", scan_deadline=owner)
                            else:
                                result = await reader.classify(
                                    oid, object_format=module._SHA1_OBJECT_FORMAT, scan_deadline=owner)

                        self.assertEqual(stdin.write.called, writes)
                        if expected is None:
                            self.assertNotIsInstance(result, module.Refusal)
                            if operation == "read":
                                self.assertEqual(result.raw, b"x")
                            else:
                                self.assertEqual(result.object_type, "blob")
                        else:
                            self.assertEqual(result.failure_id, expected)
                            self.assertTrue(reader._poisoned)
                        if writes:
                            limit = (owner if explicit is None and owner is not None
                                     else min(owner, 100.0 + explicit) if owner is not None
                                     else 100.0 + (5.0 if explicit is None else explicit))
                            self.assertTrue(read_deadlines)
                            self.assertEqual(set(read_deadlines), {limit})
                        else:
                            self.assertEqual(read_deadlines, [])

                    asyncio.run(exercise())

    def test_r2_async_reader_and_coverage_contract_exist(self) -> None:
        module = self._module("owners")
        required = (
            "ObjectReadSuccess",
            "CoverageProof",
            "_AsyncGitObjectReader",
            "ObjectReaderSession",
            "_build_coverage_proof",
        )
        missing = tuple(name for name in required if not hasattr(module, name))
        self.assertEqual(missing, (), "R2-OWNER-CONTRACT")

    def test_r2_coverage_proof_rejects_every_multiset_mutation(self) -> None:
        module = self._module("coverage")
        self.assertTrue(hasattr(module, "_build_coverage_proof"), "R2-COVERAGE-OWNER")
        if not hasattr(module, "_build_coverage_proof"):
            return
        expected = ("1" * 40, "2" * 40, "3" * 40)
        clean = module._build_coverage_proof(expected, expected, expected, expected)
        self.assertEqual(type(clean).__name__, "CoverageProof", "R2-COVERAGE-CLEAN")
        mutations = {
            "omission": expected[:-1],
            "duplicate": expected + (expected[-1],),
            "substitution": expected[:-1] + ("4" * 40,),
            "extra": expected + ("4" * 40,),
        }
        for axis in (1, 2, 3):
            for mutation, rows in mutations.items():
                values = [expected, expected, expected, expected]
                values[axis] = rows
                with self.subTest(axis=axis, mutation=mutation):
                    refusal = module._build_coverage_proof(*values)
                    self.assertEqual(refusal.failure_id, "PS-MSG-COVERAGE")
                    self.assertEqual(refusal.phase, "coverage")
                    self.assertEqual(refusal.reason, "multiplicity")

    def test_r2_refusal_schema_and_failure_registry_are_complete(self) -> None:
        module = self._module("failures")
        expected = {
            "PS-MSG-RANGE",
            "PS-MSG-READ",
            "PS-MSG-SPAWN",
            "PS-MSG-READ-TIMEOUT",
            "PS-MSG-REAP",
            "PS-MSG-FRAME",
            "PS-MSG-DECODE",
            "PS-MSG-LIMIT",
            "PS-MSG-COVERAGE",
            "PS-MSG-TIP-CHANGED",
        }
        self.assertTrue(hasattr(module, "_SCANNER_REFUSAL_IDS"), "R2-REFUSAL-REGISTRY")
        if not hasattr(module, "_SCANNER_REFUSAL_IDS"):
            return
        self.assertEqual(set(module._SCANNER_REFUSAL_IDS), expected)
        fields = tuple(module.Refusal.__dataclass_fields__)
        self.assertEqual(fields, ("failure_id", "phase", "reason"))
        self.assertNotIn("detail", fields)

    def test_r2_range_composition_root_is_async_and_finalization_aware(self) -> None:
        module = self._module("composition")
        self.assertTrue(hasattr(module, "_scan_range_async"), "R2-ASYNC-COMPOSITION")
        self.assertTrue(hasattr(module, "_finalize_range_outcome"), "R2-FINALIZER-PRECEDENCE")
        if not hasattr(module, "_scan_range_async"):
            return
        import inspect
        self.assertTrue(inspect.iscoroutinefunction(module._scan_range_async))
        outcome_fields = tuple(module.ScanOutcome.__dataclass_fields__)
        self.assertIn("reap_certificate", outcome_fields)
        self.assertIn("coverage", outcome_fields)

    def test_r2_reader_deadline_cancellation_and_reap_are_behavioral(self) -> None:
        module = self._module("reader_lifecycle")
        self.assertTrue(hasattr(module, "_AsyncGitObjectReader"), "R2-READER-LIFECYCLE")
        if not hasattr(module, "_AsyncGitObjectReader"):
            return

        oid = "1" * 40
        raw = b"tree " + b"2" * 40 + b"\n\nclean"
        helpers = {
            "header": "import sys,time; sys.stdin.buffer.readline(); time.sleep(60)",
            "body": (
                "import sys,time; o=sys.stdin.buffer.readline().strip(); "
                "sys.stdout.buffer.write(o+b' commit 10\\n'); sys.stdout.buffer.flush(); time.sleep(60)"
            ),
            "delimiter": (
                "import sys,time; o=sys.stdin.buffer.readline().strip(); "
                "sys.stdout.buffer.write(o+b' commit 10\\n'+b'x'*10); "
                "sys.stdout.buffer.flush(); time.sleep(60)"
            ),
        }

        async def finalize_until_terminal(reader, label: str) -> None:
            result = await reader.finalize()
            if result is not None:
                self.assertEqual(result.failure_id, "PS-MSG-REAP", label)
                self.assertEqual(reader.state, module.ReaderState.REAP_PENDING, label)
                result = await reader.finalize()
            self.assertIsNone(result, label)
            self.assertTrue(reader.reap_certificate.complete, label)

        async def timeout_row(label: str, body: str) -> None:
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", body),
                request_timeout=0.15,
                settle_timeout=0.25,
            )
            self.assertIsNone(await reader.start(), label)
            started = time.monotonic()
            refusal = await reader.read(oid, "commit")
            self.assertLess(time.monotonic() - started, 1.0, label)
            self.assertEqual(refusal.failure_id, "PS-MSG-READ-TIMEOUT", label)
            await finalize_until_terminal(reader, label)
            self.assertIsNotNone(reader.process.returncode, label)

        async def cancellation_row() -> None:
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", helpers["header"]),
                request_timeout=5.0,
                settle_timeout=0.25,
            )
            self.assertIsNone(await reader.start())
            task = asyncio.create_task(reader.read(oid, "commit"))
            await asyncio.sleep(0.05)
            task.cancel()
            refusal = await task
            self.assertEqual(refusal.failure_id, "PS-MSG-READ")
            self.assertEqual(refusal.reason, "cancelled")
            await finalize_until_terminal(reader, "cancelled")
            self.assertTrue(task.done())
            self.assertIsNotNone(reader.process.returncode)

        async def success_row() -> None:
            encoded = repr(raw)
            body = (
                "import sys; o=sys.stdin.buffer.readline().strip(); r=" + encoded + "; "
                "sys.stdout.buffer.write(o+b' commit '+str(len(r)).encode()+b'\\n'+r+b'\\n'); "
                "sys.stdout.buffer.flush()"
            )
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", body),
                request_timeout=1.0,
                settle_timeout=0.25,
            )
            self.assertIsNone(await reader.start())
            result = await reader.read(oid, "commit")
            self.assertEqual(type(result).__name__, "ObjectReadSuccess")
            self.assertEqual(result.raw, raw)
            await finalize_until_terminal(reader, "success")
            self.assertIsNotNone(reader.process.returncode)

        async def exercise() -> None:
            for label, body in helpers.items():
                with self.subTest(phase=label):
                    await timeout_row(label, body)
            await cancellation_row()
            await success_row()

        asyncio.run(exercise())

    def test_r2_composition_all_returns_finalize_once_and_cleanup_wins(self) -> None:
        module = self._module("all_returns")
        oid = "1" * 40
        other = "2" * 40
        selection = module.RangeSelection(
            "origin", "refs/heads/main", "refs/heads/main", oid,
            (oid,), (oid,)
        )
        originals = (module._range_selection, module._acquire_history)

        def complete_certificate(identity: str = "fixture"):
            tick = asyncio.get_running_loop().time()
            child = module.ChildObservation(identity, 0, True, tick)
            stdin = module.TransportObservation("owned", "input-closed", True, None, tick)
            stdout = module.TransportObservation("owned", "output-eof", True, None, tick)
            finalizer = module.FinalizerObservation("fixture-task", True, False, False, tick)
            return module.ReaderReapCertificate(
                "fixture-session", 1, identity, "fixture-task", child, stdin, stdout,
                finalizer, (), tick + 1e-6, module.ReaderState.REAPED,
            )

        class FakeReader:
            def __init__(self, row: str) -> None:
                self.row = row
                self.finalize_calls = 0
                self.reap_certificate = None
                self.state = module.ReaderState.ACTIVE

            async def start(self):
                if self.row == "start-exception":
                    raise RuntimeError("synthetic")
                if self.row == "start-refusal":
                    return module._refusal("PS-MSG-READ", "spawn")
                return None

            async def finalize(self):
                self.finalize_calls += 1
                if self.row == "cleanup-refusal":
                    self.state = module.ReaderState.REAP_PENDING
                    return module._refusal("PS-MSG-REAP", "unreaped")
                self.reap_certificate = complete_certificate()
                self.state = module.ReaderState.REAPED
                return None

        async def exercise() -> None:
            module._range_selection = mock.AsyncMock(return_value=selection)

            async def acquire(
                selected, reader, find_machine_paths, recorder, _deadline
            ):
                if reader.row == "read-exception":
                    raise RuntimeError("synthetic")
                if reader.row == "read-refusal":
                    return module._refusal("PS-MSG-READ", "short-read")
                if reader.row == "decode-refusal":
                    return module._refusal("PS-MSG-FRAME", "commit-separator")
                recorder.record(module.CoverageEvent.REQUESTED, oid)
                recorder.record(
                    module.CoverageEvent.ACQUIRED,
                    other if reader.row == "coverage-refusal" else oid,
                )
                findings = module._content_hits(
                    "clean", oid, find_machine_paths,
                    subject_kind="commit-message",
                )
                recorder.record(module.CoverageEvent.SCANNED, oid)
                coverage = recorder.proof()
                if isinstance(coverage, module.Refusal):
                    return coverage
                return (
                    _empty_history_proof(module, selected),
                    coverage,
                    tuple(findings),
                )

            module._acquire_history = acquire
            rows = {
                "start-exception": "PS-MSG-READ",
                "start-refusal": "PS-MSG-READ",
                "read-exception": "PS-MSG-READ",
                "read-refusal": "PS-MSG-READ",
                "decode-refusal": "PS-MSG-FRAME",
                "coverage-refusal": "PS-MSG-COVERAGE",
                "tip-drift": "PS-MSG-TIP-CHANGED",
            }
            for row, expected_failure in rows.items():
                with self.subTest(row=row):
                    reader = FakeReader(row)
                    resolver = (
                        (lambda _timeout=None: other)
                        if row == "tip-drift"
                        else (lambda _timeout=None: oid)
                    )
                    outcome = await module._scan_range_async(
                        "origin", "refs/heads/main", lambda _line: [],
                        tip_resolver=resolver,
                        reader_factory=lambda: reader,
                    )
                    self.assertEqual(outcome.kind, "refusal")
                    self.assertEqual(outcome.refusal.failure_id, expected_failure)
                    self.assertTrue(outcome.reap_certificate.complete)
                    self.assertEqual(reader.finalize_calls, 1)

            for row, finder, expected_kind in (
                ("clean", lambda _line: [], "clean"),
                ("finding", lambda _line: ["synthetic"], "findings"),
            ):
                with self.subTest(row=row):
                    reader = FakeReader(row)
                    outcome = await module._scan_range_async(
                        "origin", "refs/heads/main", finder,
                        tip_resolver=lambda _timeout=None: oid,
                        reader_factory=lambda: reader,
                    )
                    self.assertEqual(outcome.kind, expected_kind)
                    self.assertTrue(outcome.reap_certificate.complete)
                    self.assertEqual(reader.finalize_calls, 1)

            reader = FakeReader("cleanup-refusal")
            outcome = await module._scan_range_async(
                "origin", "refs/heads/main", lambda _line: [],
                tip_resolver=lambda _timeout=None: oid,
                reader_factory=lambda: reader,
            )
            self.assertEqual(outcome.kind, "refusal")
            self.assertEqual(outcome.refusal.failure_id, "PS-MSG-REAP")
            self.assertIsNone(outcome.reap_certificate)
            self.assertEqual(reader.finalize_calls, 2)

        try:
            asyncio.run(exercise())
        finally:
            module._range_selection, module._acquire_history = originals


class TestPublicationSafetyScannerR3Contract(unittest.TestCase):
    """R3 RED/GREEN guards for cancellation, live coverage, and redaction."""

    def _module(self, suffix: str):
        return _load_canonical_scanner("_scanner_r3_" + suffix)

    def test_r3_cancel_during_finalize_retries_until_reaped(self) -> None:
        module = self._module("cancel_finalize")

        async def exercise() -> None:
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", "import time; time.sleep(60)"),
                request_timeout=1.0,
                settle_timeout=0.2,
            )
            self.assertIsNone(await reader.start())
            process = reader.process
            self.assertIsNotNone(process)
            finalize_reached = asyncio.Event()
            release_finalize = asyncio.Event()
            drive_finalizer = reader._drive_finalizer

            async def drive_finalizer_at_barrier():
                finalize_reached.set()
                await release_finalize.wait()
                return await drive_finalizer()

            reader._drive_finalizer = drive_finalizer_at_barrier
            try:
                task = asyncio.create_task(module._finalize_reader(reader))
                await asyncio.wait_for(finalize_reached.wait(), timeout=1.0)
                task.cancel()
                release_finalize.set()
                first = await task
                self.assertIsNotNone(first)
                self.assertEqual(first.failure_id, "PS-MSG-READ")
                self.assertEqual(first.reason, "cancelled")
                retry = await reader.finalize()
                if retry is not None and retry.failure_id == "PS-MSG-REAP":
                    retry = await reader.finalize()
                self.assertIsNone(retry, "R3-CANCEL-RETRY-FAILED")
                self.assertIsNotNone(process.returncode, "R3-CANCEL-LEFT-CHILD-LIVE")
                self.assertTrue(reader.is_finalized)
                self.assertEqual(reader.state.name, "REAPED")
                certificate = reader.reap_certificate
                self.assertIsNotNone(certificate)
                self.assertTrue(certificate.complete)
            finally:
                release_finalize.set()
                if process.returncode is None:
                    process.kill()
                    await process.wait()

        asyncio.run(exercise())

    def test_r3_live_reader_detector_oid_multiplicity(self) -> None:
        module = self._module("live_coverage")
        self.assertTrue(hasattr(module, "CoverageRecorder"), "R3-LIVE-COVERAGE-OWNER")
        self.assertTrue(hasattr(module, "CoverageEvent"), "R3-LIVE-COVERAGE-EVENT")
        signature = inspect.signature(module._scan_range_async)
        self.assertIn("coverage_observer", signature.parameters, "R3-LIVE-COVERAGE-SEAM")

        oid = "1" * 40
        selection = module.RangeSelection(
            "origin", "refs/heads/main", "refs/heads/main", "2" * 40,
            (oid,), (oid,)
        )

        class Reader:
            def __init__(self, returned_oid=oid):
                self.returned_oid = returned_oid
                self.reap_certificate = None
                self.state = module.ReaderState.ACTIVE

            async def start(self):
                return None

            async def finalize(self):
                tick = asyncio.get_running_loop().time()
                child = module.ChildObservation("fixture", 0, True, tick)
                stdin = module.TransportObservation("owned", "input-closed", True, None, tick)
                stdout = module.TransportObservation("owned", "output-eof", True, None, tick)
                finalizer = module.FinalizerObservation("fixture-task", True, False, False, tick)
                self.reap_certificate = module.ReaderReapCertificate(
                    "fixture-session", 1, "fixture", "fixture-task", child,
                    stdin, stdout, finalizer, (), tick + 1e-6,
                    module.ReaderState.REAPED,
                )
                self.state = module.ReaderState.REAPED
                return None

        originals = (
            module._range_selection,
            module._acquire_history,
            module._confirm_tip,
            module._content_hits,
        )

        async def acquire(selected, reader, finder, recorder, _deadline):
            oid_value = selected.expected_oids[0]
            recorder.record(module.CoverageEvent.REQUESTED, oid_value)
            recorder.record(module.CoverageEvent.ACQUIRED, reader.returned_oid)
            module._content_hits(
                "clean message", oid_value, finder,
                subject_kind="commit-message",
            )
            recorder.record(module.CoverageEvent.SCANNED, oid_value)
            coverage = recorder.proof()
            if isinstance(coverage, module.Refusal):
                return coverage
            return _empty_history_proof(module, selected), coverage, ()

        async def run_case(*, returned_oid=oid, expected=(oid,), detector_fault=False):
            module._range_selection = mock.AsyncMock(return_value=module.RangeSelection(
                selection.remote,
                selection.destination,
                selection.source,
                selection.tip,
                expected,
                expected,
            ))
            module._acquire_history = acquire
            module._confirm_tip = lambda *_args: None
            if detector_fault:
                module._content_hits = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                    RuntimeError("synthetic-detector-fault")
                )
            else:
                module._content_hits = lambda *_args, **_kwargs: []
            events = []
            return await module._scan_range_async(
                "origin", "refs/heads/main", lambda _line: [],
                reader_factory=lambda: Reader(returned_oid),
                coverage_observer=lambda event, value: events.append((event, value)),
            ), events

        try:
            clean, events = asyncio.run(run_case())
            self.assertEqual(clean.kind, "clean")
            self.assertEqual(clean.coverage.expected_count, 1)
            self.assertEqual(clean.coverage.requested_count, 1)
            self.assertEqual(clean.coverage.acquired_count, 1)
            self.assertEqual(clean.coverage.scanned_count, 1)
            self.assertEqual(
                [event for event, _value in events],
                [
                    module.CoverageEvent.REQUESTED,
                    module.CoverageEvent.ACQUIRED,
                    module.CoverageEvent.SCANNED,
                ],
            )
            wrong, _ = asyncio.run(run_case(returned_oid="4" * 40))
            self.assertEqual(wrong.refusal.failure_id, "PS-MSG-COVERAGE")
            duplicate, _ = asyncio.run(run_case(expected=(oid, oid)))
            self.assertEqual(duplicate.refusal.failure_id, "PS-MSG-COVERAGE")
            detector, _ = asyncio.run(run_case(detector_fault=True))
            self.assertEqual(detector.kind, "refusal")
            self.assertNotEqual(detector.kind, "clean")
            self.assertNotEqual(
                module._commit_set_digest((oid, "4" * 40)),
                module._commit_set_digest(("4" * 40, oid)),
            )
        finally:
            (
                module._range_selection,
                module._acquire_history,
                module._confirm_tip,
                module._content_hits,
            ) = originals

    def test_r3_scanner_formatter_redacts_every_sensitive_subject(self) -> None:
        module = self._module("redaction")
        self.assertTrue(hasattr(module, "_format_outcome"), "R3-SCANNER-FORMATTER")
        if not hasattr(module, "_format_outcome"):
            return
        sentinels = {
            "staged": "SENTINEL_STAGE_VALUE",
            "path": "SENTINEL_PATH_VALUE",
            "tip": "SENTINEL_TIP_VALUE",
            "subject": "SENTINEL_MESSAGE_SUBJECT",
            "body": "SENTINEL_MESSAGE_BODY",
            "trailer": "SENTINEL_MESSAGE_TRAILER",
            "machine": _join(WIN, BS, USERS, BS, "sentinel-user"),
            "exception": "SENTINEL_EXCEPTION_TEXT",
        }
        for label, sentinel in sentinels.items():
            finding = module.Finding(
                "PS-FINDING-CONTENT", "path-blob", sentinel, 7, "value-token"
            )
            outcome = module.ScanOutcome("findings", "path", findings=(finding,))
            rendered = module._format_outcome(outcome)
            self.assertIsInstance(rendered, tuple)
            combined = "\n".join(str(value) for value in rendered)
            with self.subTest(subject=label, channel="formatter"):
                self.assertNotIn(sentinel, combined, "R3-REDACTION-SENTINEL")

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                module._emit_outcome(outcome)
            channels = stdout.getvalue() + stderr.getvalue()
            with self.subTest(subject=label, channel="runtime"):
                self.assertNotIn(sentinel, channels, "R3-REDACTION-RUNTIME")


class TestPublicationSafetyScannerR4Contract(unittest.TestCase):
    """R4 guards for observed settlement and live proof boundaries."""

    def _module(self, suffix: str):
        return _load_canonical_scanner("_scanner_r4_" + suffix)

    def test_r4_certificate_contains_only_observed_owned_participants(self) -> None:
        module = self._module("certificate")
        self.assertTrue(hasattr(module, "ReaderReapCertificate"), "R4-READER-CERTIFICATE")
        certificate_type = module.ReaderReapCertificate
        self.assertFalse(
            {"writer_task_joined", "reader_task_joined", "child_reaped"}
            & {field.name for field in dataclasses.fields(certificate_type)},
            "R4-FABRICATED-CERTIFICATE-FIELDS",
        )
        child = module.ChildObservation("child-1", 0, True, 2.0)
        stdin = module.TransportObservation("owned", "input-closed", True, None, 2.1)
        stdout = module.TransportObservation("owned", "output-eof", True, None, 2.2)
        finalizer = module.FinalizerObservation("task-1", True, False, False, 2.3)
        certificate = certificate_type(
            "session-1", 1, "child-1", "task-1", child, stdin, stdout,
            finalizer, (), 2.4, module.ReaderState.REAPED,
        )
        self.assertTrue(certificate.complete)
        mutations = (
            dataclasses.replace(certificate, attempts_used=3),
            dataclasses.replace(certificate, owned_child_identity="child-2"),
            dataclasses.replace(certificate, child=dataclasses.replace(child, terminal_observed=False)),
            dataclasses.replace(certificate, stdin=dataclasses.replace(stdin, observed=False)),
            dataclasses.replace(certificate, stdout=dataclasses.replace(stdout, terminal_fact="unobserved")),
            dataclasses.replace(certificate, finalizer=dataclasses.replace(finalizer, completion_observed=False)),
            dataclasses.replace(certificate, verified_at_monotonic_tick=2.0),
            dataclasses.replace(certificate, terminal_state=module.ReaderState.REAP_PENDING),
        )
        for index, mutated in enumerate(mutations):
            with self.subTest(index=index):
                self.assertFalse(mutated.complete, "R4-CERTIFICATE-MUTATION-ACCEPTED")

    def test_r4_reader_uses_one_three_second_budget_and_two_entries(self) -> None:
        module = self._module("deadline")
        self.assertEqual(module.OBJECT_REAP_ATTEMPT_SECONDS, 3.0)
        self.assertEqual(module.OBJECT_REAP_MAX_ATTEMPTS, 2)

        async def exercise() -> None:
            reader = module.ObjectReaderSession(
                argv=(sys.executable, "-u", "-c", "import time; time.sleep(60)"),
                request_timeout=1.0,
                settle_timeout=0.2,
            )
            self.assertIsNone(await reader.start())
            process = reader.process
            self.assertIsNotNone(process)
            try:
                finalization = await reader.finalize()
                if finalization is not None and finalization.failure_id == "PS-MSG-REAP":
                    finalization = await reader.finalize()
                self.assertIsNone(finalization)
                certificate = reader.reap_certificate
                self.assertIsNotNone(certificate)
                self.assertTrue(certificate.complete)
                self.assertLessEqual(certificate.attempts_used, 2)
                self.assertIsNotNone(process.returncode)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()

        asyncio.run(exercise())

    def test_r4_live_coverage_fault_port_drives_emitter(self) -> None:
        module = self._module("coverage")
        signature = inspect.signature(module._scan_range_async)
        self.assertIn("coverage_fault", signature.parameters, "R4-COVERAGE-FAULT-SEAM")
        self.assertTrue(hasattr(module, "CoverageFaultPort"), "R4-COVERAGE-FAULT-PORT")

        first, second = "1" * 40, "2" * 40
        expected = (first, second)

        class Reader:
            def __init__(self):
                self.reap_certificate = None
                self.state = module.ReaderState.ACTIVE

            async def start(self):
                return None

            async def finalize(self):
                tick = asyncio.get_running_loop().time()
                child = module.ChildObservation("fixture", 0, True, tick)
                stdin = module.TransportObservation("owned", "input-closed", True, None, tick)
                stdout = module.TransportObservation("owned", "output-eof", True, None, tick)
                finalizer = module.FinalizerObservation("fixture-task", True, False, False, tick)
                self.reap_certificate = module.ReaderReapCertificate(
                    "fixture-session", 1, "fixture", "fixture-task", child,
                    stdin, stdout, finalizer, (), tick + 1e-6,
                    module.ReaderState.REAPED,
                )
                self.state = module.ReaderState.REAPED
                return None

        originals = (
            module._range_selection, module._acquire_history,
            module._confirm_tip, module._content_hits,
        )
        module._range_selection = mock.AsyncMock(return_value=module.RangeSelection(
            "origin", "refs/heads/main", "refs/heads/main", "4" * 40,
            expected, expected
        ))
        module._confirm_tip = lambda *_args: None
        module._content_hits = lambda *_args, **_kwargs: []

        async def acquire(selected, _reader, _finder, recorder, _deadline):
            for oid in selected.expected_oids:
                recorder.record(module.CoverageEvent.REQUESTED, oid)
                recorder.record(module.CoverageEvent.ACQUIRED, oid)
                module._content_hits(
                    "clean message", oid, lambda _line: [],
                    subject_kind="commit-message",
                )
                recorder.record(module.CoverageEvent.SCANNED, oid)
            coverage = recorder.proof()
            if isinstance(coverage, module.Refusal):
                return coverage
            return _empty_history_proof(module, selected), coverage, ()

        module._acquire_history = acquire

        def run(transform, selection_oids=expected):
            module._range_selection = mock.AsyncMock(return_value=module.RangeSelection(
                "origin", "refs/heads/main", "refs/heads/main", "4" * 40,
                selection_oids, selection_oids,
            ))
            outcome = asyncio.run(module._scan_range_async(
                "origin", "refs/heads/main", lambda _line: [],
                reader_factory=Reader,
                coverage_fault=module.CoverageFaultPort(transform),
            ))
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = module._emit_outcome(outcome)
            return outcome, code, stdout.getvalue(), stderr.getvalue()

        mutations = {
            "omit-requested": lambda event, oid: () if (
                event is module.CoverageEvent.REQUESTED and oid == first
            ) else ((event, oid),),
            "omit-acquired": lambda event, oid: () if (
                event is module.CoverageEvent.ACQUIRED and oid == first
            ) else ((event, oid),),
            "omit-scanned": lambda event, oid: () if (
                event is module.CoverageEvent.SCANNED and oid == first
            ) else ((event, oid),),
            "duplicate": lambda event, oid: ((event, oid), (event, oid)) if (
                event is module.CoverageEvent.ACQUIRED and oid == first
            ) else ((event, oid),),
            "substitute": lambda event, oid: ((event, "5" * 40),) if (
                event is module.CoverageEvent.SCANNED and oid == first
            ) else ((event, oid),),
            "extra": lambda event, oid: ((event, oid), (event, "6" * 40)) if (
                event is module.CoverageEvent.REQUESTED and oid == first
            ) else ((event, oid),),
        }
        try:
            for row, transform in mutations.items():
                outcome, code, stdout, stderr = run(transform)
                with self.subTest(row=row):
                    self.assertEqual(outcome.refusal.failure_id, "PS-MSG-COVERAGE")
                    self.assertEqual(code, 2)
                    self.assertNotIn("receipt=v3", stdout + stderr)

            duplicate_input, code, stdout, stderr = run(
                lambda event, oid: ((event, oid),), (first, first)
            )
            self.assertEqual(duplicate_input.refusal.failure_id, "PS-MSG-COVERAGE")
            self.assertEqual(code, 2)
            self.assertNotIn("receipt=v3", stdout + stderr)

            deferred = []
            def reorder(event, oid):
                if event is not module.CoverageEvent.SCANNED:
                    return ((event, oid),)
                deferred.append(oid)
                if len(deferred) == 1:
                    return ()
                return ((event, deferred[1]), (event, deferred[0]))

            reordered, code, stdout, stderr = run(reorder)
            independently_observed = (second, first)
            self.assertEqual(reordered.coverage.scanned_message_oids, independently_observed)
            self.assertEqual(code, 0)
            self.assertIn("commit-set=" + module._commit_set_digest(expected), stdout)
            self.assertEqual(stderr, "")

            clean, code, stdout, stderr = run(lambda event, oid: ((event, oid),))
            self.assertEqual(clean.kind, "clean")
            self.assertEqual(clean.coverage.scanned_message_oids, expected)
            self.assertEqual(code, 0)
            self.assertIn("receipt=v3", stdout)
            self.assertEqual(stderr, "")
        finally:
            (
                module._range_selection, module._acquire_history,
                module._confirm_tip, module._content_hits,
            ) = originals

    def test_r4_actual_boundary_redaction_matrix(self) -> None:
        module = self._module("redaction")
        sentinels = {
            "staged": "R4_STAGE_SENTINEL",
            "path": "R4_PATH_SENTINEL",
            "history": "R4_HISTORY_SENTINEL",
            "subject": "R4_SUBJECT_SENTINEL",
            "body": "R4_BODY_SENTINEL",
            "trailer": "R4_TRAILER_SENTINEL",
            "machine": _join(WIN, BS, USERS, BS, "r4-sentinel-user"),
        }
        subjects = {
            "staged": "tracked-blob", "path": "path-blob", "history": "history-blob",
            "subject": "commit-message", "body": "commit-message",
            "trailer": "commit-message", "machine": "path-blob",
        }
        for row, sentinel in sentinels.items():
            outcome = module.ScanOutcome(
                "findings", "range" if subjects[row] == "commit-message" else "path",
                findings=(module.Finding(
                    "PS-FINDING-COMMIT-MESSAGE" if subjects[row] == "commit-message" else "PS-FINDING-CONTENT",
                    subjects[row], sentinel, 1, "value-token",
                ),),
            )
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                module._emit_outcome(outcome)
            with self.subTest(row=row):
                self.assertNotIn(sentinel, stdout.getvalue() + stderr.getvalue(), f"R4-REDACTION:{row}")


class TestPublicationSafetyScannerR5Proof(unittest.TestCase):
    """Proof-only inventory for the four architecture R4 enforcement gaps."""

    def test_r5_proof_inventory(self) -> None:
        required = {
            "test_r5_reader_retry_and_certificate_mutation_matrix",
            "test_r5_live_counter_detector_skip_and_producer_redaction_matrix",
        }
        self.assertEqual(required - set(dir(self.__class__)), set(), "R5-MISSING-PROBE")

    def _module(self, suffix: str):
        return _load_canonical_scanner("_scanner_r5_" + suffix)

    def test_r5_reader_retry_and_certificate_mutation_matrix(self) -> None:
        module = self._module("reader_retry")

        async def exercise() -> None:
            reader = module.ObjectReaderSession(settle_timeout=0.01)
            reader._state = module.ReaderState.ACTIVE
            tick = asyncio.get_running_loop().time()
            first = module._ReaderFinalizerResult(
                module._refusal("PS-MSG-REAP", "unreaped"),
                module.ChildObservation("owned-child", None, False, tick),
                module.TransportObservation(
                    "owned", "input-closed", True, None, tick + 0.01
                ),
                module.TransportObservation(
                    "owned", "unobserved", False, "stdout-drain", tick + 0.02
                ),
                ("stdout-drain",),
            )
            second = module._ReaderFinalizerResult(
                None,
                module.ChildObservation("owned-child", 0, True, tick + 0.03),
                module.TransportObservation(
                    "owned", "input-closed", True, None, tick + 0.04
                ),
                module.TransportObservation(
                    "owned", "output-eof", True, None, tick + 0.05
                ),
                (),
            )
            rows = iter((first, second))

            async def drive():
                reader._attempts_used += 1
                reader._state = module.ReaderState.FINALIZING
                return next(rows)

            with mock.patch.object(
                reader, "_drive_finalizer", side_effect=drive
            ) as finalizer:
                refusal = await reader.finalize()
                self.assertEqual(refusal.failure_id, "PS-MSG-REAP")
                self.assertEqual(reader.state, module.ReaderState.REAP_PENDING)
                self.assertIsNone(reader.reap_certificate)

                self.assertIsNone(await reader.finalize())
                self.assertEqual(reader.state, module.ReaderState.REAPED)
                certificate = reader.reap_certificate
                self.assertIsNotNone(certificate)
                self.assertTrue(certificate.complete)
                self.assertEqual(certificate.attempts_used, 2)
                self.assertEqual(finalizer.call_count, 2)

                stable = reader.reap_certificate
                self.assertIsNone(await reader.finalize())
                self.assertIs(reader.reap_certificate, stable)
                self.assertEqual(finalizer.call_count, 2, "R5-REAPED-REENTERED")

            certificate = reader.reap_certificate
            mutations = {
                "attempt-zero": dataclasses.replace(certificate, attempts_used=0),
                "attempt-overflow": dataclasses.replace(certificate, attempts_used=3),
                "owned-child": dataclasses.replace(
                    certificate, owned_child_identity="other-child"
                ),
                "child-return": dataclasses.replace(
                    certificate,
                    child=dataclasses.replace(certificate.child, return_code=None),
                ),
                "child-terminal": dataclasses.replace(
                    certificate,
                    child=dataclasses.replace(
                        certificate.child, terminal_observed=False
                    ),
                ),
                "stdin-owner": dataclasses.replace(
                    certificate,
                    stdin=dataclasses.replace(certificate.stdin, ownership="not-owned"),
                ),
                "stdin-fact": dataclasses.replace(
                    certificate,
                    stdin=dataclasses.replace(certificate.stdin, terminal_fact="unobserved"),
                ),
                "stdin-observed": dataclasses.replace(
                    certificate,
                    stdin=dataclasses.replace(certificate.stdin, observed=False),
                ),
                "stdout-owner": dataclasses.replace(
                    certificate,
                    stdout=dataclasses.replace(certificate.stdout, ownership="not-owned"),
                ),
                "stdout-fact": dataclasses.replace(
                    certificate,
                    stdout=dataclasses.replace(certificate.stdout, terminal_fact="unobserved"),
                ),
                "stdout-observed": dataclasses.replace(
                    certificate,
                    stdout=dataclasses.replace(certificate.stdout, observed=False),
                ),
                "owned-finalizer": dataclasses.replace(
                    certificate, owned_finalizer_identity="other-task"
                ),
                "finalizer-complete": dataclasses.replace(
                    certificate,
                    finalizer=dataclasses.replace(
                        certificate.finalizer, completion_observed=False
                    ),
                ),
                "finalizer-cancel": dataclasses.replace(
                    certificate,
                    finalizer=dataclasses.replace(certificate.finalizer, cancelled=True),
                ),
                "finalizer-error": dataclasses.replace(
                    certificate,
                    finalizer=dataclasses.replace(
                        certificate.finalizer, exception_observed=True
                    ),
                ),
                "verification-order": dataclasses.replace(
                    certificate,
                    verified_at_monotonic_tick=max(
                        certificate.child.observed_at_monotonic_tick,
                        certificate.stdin.observed_at_monotonic_tick,
                        certificate.stdout.observed_at_monotonic_tick,
                        certificate.finalizer.observed_at_monotonic_tick,
                    ),
                ),
                "terminal-state": dataclasses.replace(
                    certificate, terminal_state=module.ReaderState.REAP_PENDING
                ),
            }
            for name, mutated in mutations.items():
                with self.subTest(participant=name):
                    self.assertFalse(mutated.complete, "R5-READER-CERTIFICATE-ACCEPTED")

        asyncio.run(exercise())

    def test_r5_live_counter_detector_skip_and_producer_redaction_matrix(self) -> None:
        module = self._module("coverage_redaction")
        oid = "1" * 40
        selection = module.RangeSelection(
            "origin", "refs/heads/main", "refs/heads/main", "2" * 40,
            (oid,), (oid,)
        )

        class Reader:
            def __init__(self):
                self.reap_certificate = None
                self.state = module.ReaderState.ACTIVE

            async def start(self):
                return None

            async def finalize(self):
                tick = asyncio.get_running_loop().time()
                child = module.ChildObservation("fixture", 0, True, tick)
                stdin = module.TransportObservation(
                    "owned", "input-closed", True, None, tick
                )
                stdout = module.TransportObservation(
                    "owned", "output-eof", True, None, tick
                )
                finalizer = module.FinalizerObservation(
                    "fixture-task", True, False, False, tick
                )
                self.reap_certificate = module.ReaderReapCertificate(
                    "fixture-session", 1, "fixture", "fixture-task", child,
                    stdin, stdout, finalizer, (), tick + 1e-6,
                    module.ReaderState.REAPED,
                )
                self.state = module.ReaderState.REAPED
                return None

        originals = (
            module._range_selection,
            module._acquire_history,
            module._confirm_tip,
            module._content_hits,
        )
        module._range_selection = mock.AsyncMock(return_value=selection)
        module._confirm_tip = lambda *_args: None

        async def acquire(selected, _reader, finder, recorder, _deadline):
            for selected_oid in selected.expected_oids:
                recorder.record(module.CoverageEvent.REQUESTED, selected_oid)
                recorder.record(module.CoverageEvent.ACQUIRED, selected_oid)
                module._content_hits(
                    "clean message", selected_oid, finder,
                    subject_kind="commit-message",
                )
                recorder.record(module.CoverageEvent.SCANNED, selected_oid)
            coverage = recorder.proof()
            if isinstance(coverage, module.Refusal):
                return coverage
            return _empty_history_proof(module, selected), coverage, ()

        module._acquire_history = acquire

        async def run(*, detector_completes: bool):
            state = {"complete": False}
            events = []

            def detector(*_args, **_kwargs):
                state["complete"] = detector_completes
                return []

            def observer(event, value):
                if event is module.CoverageEvent.SCANNED and not state["complete"]:
                    raise RuntimeError("R5-DETECTOR-SKIPPED")
                events.append((event, value))

            module._content_hits = detector
            outcome = await module._scan_range_async(
                "origin", "refs/heads/main", lambda _line: [],
                reader_factory=Reader,
                coverage_observer=observer,
            )
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = module._emit_outcome(outcome)
            return outcome, events, code, stdout.getvalue() + stderr.getvalue()

        try:
            with mock.patch.object(module, "Counter", wraps=module.Counter) as counter:
                clean, events, code, output = asyncio.run(
                    run(detector_completes=True)
                )
            self.assertEqual(clean.kind, "clean")
            self.assertEqual(code, 0)
            self.assertIn("receipt=v3", output)
            self.assertGreaterEqual(counter.call_count, 5, "R5-LIVE-COUNTER-BYPASSED")
            self.assertEqual(
                [event for event, _value in events],
                [
                    module.CoverageEvent.REQUESTED,
                    module.CoverageEvent.ACQUIRED,
                    module.CoverageEvent.SCANNED,
                ],
            )

            skipped, _events, code, output = asyncio.run(
                run(detector_completes=False)
            )
            self.assertEqual(skipped.kind, "refusal")
            self.assertEqual(code, 2)
            self.assertNotIn("receipt=v3", output)

            module._content_hits = originals[3]

            body_sentinel = _join("R5_BODY_", "123456789")
            path_sentinel = _join("R5_PATH_", "123456789", ".txt")
            machine_sentinel = _join("R5_MACHINE_", "123456789")
            secret_line = _join(
                "to", "ken", " = ", '"', body_sentinel, '"'
            )
            producer_rows = {
                "message-body": module._content_hits(
                    secret_line, oid, lambda _line: [],
                    subject_kind="commit-message",
                ),
                "path-locator": module._content_hits(
                    secret_line, path_sentinel, lambda _line: [],
                    subject_kind="path-blob",
                ),
                "machine-classifier": module._content_hits(
                    "ordinary line", path_sentinel,
                    lambda _line: [machine_sentinel],
                    subject_kind="history-blob",
                ),
            }
            scratch = REPO_ROOT / ".scratch"
            scratch.mkdir(exist_ok=True)
            for label, findings in producer_rows.items():
                self.assertTrue(findings, "R5-PRODUCER-DID-NOT-FIRE")
                outcome = module.ScanOutcome(
                    "findings", "range", findings=tuple(findings)
                )
                stdout, stderr = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    self.assertEqual(module._emit_outcome(outcome), 1)
                combined = stdout.getvalue() + stderr.getvalue()
                with tempfile.TemporaryDirectory(
                    prefix="r5-redaction-", dir=scratch
                ) as temp_dir:
                    persisted = Path(temp_dir) / "evidence.txt"
                    persisted.write_text(combined, encoding="utf-8")
                    channels = {
                        "stdout": stdout.getvalue(),
                        "stderr": stderr.getvalue(),
                        "assertion": f"row={label};output={combined}",
                        "persisted": persisted.read_text(encoding="utf-8"),
                    }
                for sentinel in (
                    body_sentinel, path_sentinel, machine_sentinel
                ):
                    for channel, rendered in channels.items():
                        with self.subTest(row=label, channel=channel):
                            self.assertNotIn(sentinel, rendered)
        finally:
            (
                module._range_selection,
                module._acquire_history,
                module._confirm_tip,
                module._content_hits,
            ) = originals


class TestPublicationSafetyScannerEarlyRefusalCleanup(unittest.TestCase):
    def _module(self, suffix: str):
        return _load_canonical_scanner("_scanner_cleanup_" + suffix)

    def test_large_residual_output_is_discarded_while_child_settles(self) -> None:
        module = self._module("large_residual")
        oid = "1" * 40
        rows = (
            (
                "oversized",
                oid,
                module._MAX_BLOB_BYTES + 1,
                module._refusal("PS-MSG-LIMIT", "blob-bytes"),
            ),
            (
                "bad-identity",
                "2" * 40,
                4 * 1024 * 1024,
                module._refusal("PS-MSG-FRAME", "identity"),
            ),
        )

        async def exercise(label: str, returned_oid: str, size: int, expected) -> None:
            producer = (
                "import sys\n"
                "request = sys.stdin.buffer.readline().strip()\n"
                f"sys.stdout.buffer.write(b'{returned_oid} blob {size}\\n')\n"
                "sys.stdout.buffer.flush()\n"
                "chunk = b'x' * 65536\n"
                f"remaining = {size}\n"
                "while remaining:\n"
                "    part = chunk[:min(len(chunk), remaining)]\n"
                "    sys.stdout.buffer.write(part)\n"
                "    sys.stdout.buffer.flush()\n"
                "    remaining -= len(part)\n"
                "sys.stdout.buffer.write(b'\\n')\n"
                "sys.stdout.buffer.flush()\n"
            )
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", producer),
                request_timeout=1.0,
                settle_timeout=3.0,
            )
            self.assertIsNone(await reader.start(), label)
            try:
                refusal = await reader.read(oid, "blob")
                self.assertEqual(refusal, expected, label)
                finalization = await reader.finalize()
                self.assertIsNone(finalization, label)
                certificate = reader.reap_certificate
                self.assertIsNotNone(certificate, label)
                self.assertTrue(certificate.complete, label)
                self.assertEqual(certificate.cleanup_errors, (), label)
                self.assertEqual(certificate.attempts_used, 1, label)
                outcome = module._finalize_range_outcome(
                    module.ScanOutcome("refusal", "range", refusal=refusal),
                    finalization,
                    certificate,
                )
                self.assertEqual(outcome.refusal, expected, label)
                self.assertIs(outcome.reap_certificate, certificate, label)
            finally:
                process = reader.process
                if process is not None and process.returncode is None:
                    process.kill()
                    await process.wait()

        async def run_rows() -> None:
            for row in rows:
                with self.subTest(row=row[0]):
                    await exercise(*row)

        asyncio.run(run_rows())

    def test_normal_reader_still_rejects_trailing_output(self) -> None:
        module = self._module("normal_trailing")
        oid = "1" * 40
        producer = (
            "import sys\n"
            "request = sys.stdin.buffer.readline().strip()\n"
            "sys.stdout.buffer.write(request + b' blob 1\\n' + b'x\\ntrailing')\n"
            "sys.stdout.buffer.flush()\n"
            "sys.stdin.buffer.read()\n"
        )

        async def exercise() -> None:
            reader = module._AsyncGitObjectReader(
                argv=(sys.executable, "-u", "-c", producer),
                request_timeout=1.0,
                settle_timeout=1.0,
            )
            self.assertIsNone(await reader.start())
            try:
                result = await reader.read(oid, "blob")
                self.assertEqual(type(result).__name__, "ObjectReadSuccess")
                self.assertIsNone(await reader.finalize())
                self.assertEqual(reader.state, module.ReaderState.REAP_PENDING)
                outcome = module._finalize_range_outcome(
                    module.ScanOutcome("clean", "range"), None, reader.reap_certificate
                )
                self.assertEqual(outcome.kind, "refusal")
                self.assertEqual(outcome.refusal.failure_id, "PS-MSG-REAP")
                self.assertIsNotNone(reader.process.returncode)
            finally:
                if reader.process is not None and reader.process.returncode is None:
                    reader.process.kill()
                    await reader.process.wait()

        asyncio.run(exercise())


class TestReviewedCandidateProjection(unittest.TestCase):
    """Detector identity and projection checks; no reviewer authority is minted."""

    def setUp(self):
        # Standalone policy imports must not occupy the next captured scan's
        # reserved module slots. Restore only these test-owned import effects.
        missing = object()
        before = {name: sys.modules.get(name, missing) for name in (
            "_orchestrarium_publication_review_policy_v1",
            "_orchestrarium_linked_runtime_subroots_v1",
        )}
        def restore():
            for name, value in before.items():
                if value is missing:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
        self.addCleanup(restore)

    def _owners(self):
        scanner = _load_canonical_scanner("_reviewed_candidate_projection")
        return scanner, scanner._load_review_policy_module()

    def test_every_engine_selected_start_includes_overlaps(self):
        scanner = _load_canonical_scanner("_reviewed_matching_starts")
        self.assertEqual(
            [match.span() for match in scanner._matching_starts(re.compile("aa"), "aaa")],
            [(0, 2), (1, 3)],
        )
        self.assertEqual(
            [match.span() for match in scanner._matching_starts(re.compile("a+"), "aaa")],
            [(0, 3), (1, 3), (2, 3)],
        )
        with self.assertRaisesRegex(RuntimeError, "zero-width"):
            list(scanner._matching_starts(re.compile(""), "x"))

    def test_same_line_candidates_and_independent_families_survive(self):
        scanner = _load_canonical_scanner("_reviewed_complete_content")
        text = _join("private", "_key", " private", "_key", " secret", "_key")
        hits = scanner._content_hits(text, "sample.txt", lambda _line: ())
        self.assertEqual([row.detector_class for row in hits], ["simple-10", "simple-10", "simple-11"])
        capped = scanner._content_hits(text, "sample.txt", lambda _line: (), max_findings=1)
        self.assertEqual(len(capped), 1)
        visited = []
        scanner._content_hits("\n".join((text, text, text)), "sample.txt",
                              lambda line: visited.append(line), max_findings=1)
        self.assertEqual(len(visited), 3)

    def test_catalog_keeps_all_token_leaves_and_semantic_identity(self):
        scanner, policy = self._owners()
        definitions = scanner.detector_definitions(policy)
        value = definitions["value-token-v1"]["definition"]
        self.assertEqual(len(value["leaves"]), 2)
        self.assertEqual(value["exclusions"], ["callable-rhs-v1", "public-token-v1", "scanner-self-v1"])
        self.assertEqual(definitions, scanner.detector_definitions(policy))

    def test_original_utf8_bom_and_line_separators_keep_byte_coordinates(self):
        scanner, policy = self._owners()
        text = _join(chr(0xfeff), chr(0x03b1), "\r\n", chr(0x2028), "private", "_key", "\r\n")
        raw = text.encode("utf-8")
        rows = scanner.analyze_review_candidates(raw, b"sample.txt", subject_kind="tracked-blob", policy_module=policy)["candidates"]
        self.assertEqual(len(rows), 1)
        candidate = rows[0]["candidate"]
        start = raw.index(_join("private", "_key").encode("ascii"))
        self.assertEqual(candidate["startByte"], start)
        self.assertEqual(candidate["endByteExclusive"], start + 11)
        self.assertEqual(candidate["sha256"], hashlib.sha256(raw[start:start + 11]).hexdigest())
        invalid = scanner.analyze_review_candidates(b"\xff" + raw, b"sample.txt", subject_kind="tracked-blob", policy_module=policy)
        self.assertEqual(invalid["candidates"], ())
        self.assertTrue(invalid["unresolved"])

    def test_equivalent_assignment_keeps_contributors_but_repeated_rhs_does_not_merge(self):
        scanner, policy = self._owners()
        rhs = "A1B2C3D4E5F6"
        text = _join("Auth", "Token", " = '", rhs, "'; Auth", "Token", " = '", rhs, "'")
        rows = scanner.analyze_review_candidates(text.encode("ascii"), b"sample.txt", subject_kind="tracked-blob", policy_module=policy)["candidates"]
        token_rows = [row for row in rows if row["detector"]["ruleId"] == "value-token-v1"]
        self.assertEqual(len(token_rows), 2)
        self.assertTrue(all(len(row["candidate"]["contributors"]) == 2 for row in token_rows))
        self.assertNotEqual(token_rows[0]["candidate"]["assignment"], token_rows[1]["candidate"]["assignment"])

    def test_region_projects_one_complete_group_and_rejects_multiple_or_straddling(self):
        scanner, policy = self._owners()
        raw = _join("private", "_key private", "_key").encode("ascii")
        rows = scanner.analyze_review_candidates(raw, b"sample.txt", subject_kind="tracked-blob", policy_module=policy)["candidates"]
        detector = rows[0]["detector"]
        region = scanner._byte_region(raw, 0, 11)
        projected = scanner.project_review_candidate(raw, b"sample.txt", detector, region, policy_module=policy)
        self.assertEqual(projected, {"status": "bound", "candidate": rows[0]["candidate"], "reason": "none"})
        for start, end in ((0, len(raw)), (1, 11)):
            with self.subTest(start=start, end=end):
                result = scanner.project_review_candidate(
                    raw, b"sample.txt", detector, scanner._byte_region(raw, start, end), policy_module=policy,
                )
                self.assertNotEqual(result["status"], "bound")

    def test_qualified_wire_is_distinct_and_never_formats_zero_applications(self):
        # Formatter evidence only: this constructed value grants no authority.
        scanner, policy = self._owners()
        used = (("D1", "a" * 64),)
        evidence = scanner.ReviewedEvidence("b" * 64, used, 1, "c" * 64,
                                           base64.b64encode(policy.C([list(row) for row in used])).decode("ascii"))
        outcome = scanner.ScanOutcome("clean", "tracked", file_count=1, review=evidence)
        stdout, stderr, status = scanner._format_outcome(outcome)
        self.assertEqual((stderr, status), ("", 0))
        self.assertTrue(stdout.startswith("publication-safety: qualified (staged, examined=1, policy-snapshot="))
        self.assertTrue(stdout.endswith(", unresolved=0, evaluation=complete)"))
        self.assertNotIn("publication-safety: clean", stdout)
        empty = dataclasses.replace(outcome, review=dataclasses.replace(evidence, applied=0))
        self.assertEqual(scanner._format_outcome(empty)[2], 2)

    def _captured_policy_fixture(self):
        scanner, policy = self._owners()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            repo = Path(tmp) / "repo"
            repo.mkdir()
            leaf = home / ".agents" / "publication" / "reviewed-exceptions.json"
            leaf.parent.mkdir(parents=True)
            leaf.write_bytes(policy.canonical_document(1, []))
            with mock.patch.object(policy.Path, "home", return_value=home):
                read = policy.read_policy_snapshot(policy.resolve_trusted_origin(), repo)
        self.assertEqual(read.snapshot["status"], "captured")
        return scanner, policy, read

    def _prepare_captured(self, scanner, policy, snapshot, observation):
        # Synthetic child closure only; use the real policy decoder, not an
        # approval, live policy file or publication operation.
        injection = {
            "__injected_review_policy_module__": policy,
            "__injected_review_execution__": "gate-captured-v1",
            "__injected_review_policy_snapshot__": snapshot,
            "__injected_review_repository_observation__": observation,
        }
        with (
            mock.patch.object(policy, "__file__", "<closure>/publication_review_policy.py"),
            mock.patch.dict(scanner.__dict__, injection),
        ):
            return scanner._prepare_review_evaluation(REPO_ROOT, time.monotonic() + 10)

    def test_captured_child_decodes_its_snapshot_once_per_evaluation(self):
        scanner, policy, supplied = self._captured_policy_fixture()
        observation = {"status": "not-requested", "repository": None, "diagnostic": "not-needed"}
        with mock.patch.object(policy, "decode_policy_snapshot", wraps=policy.decode_policy_snapshot) as decode:
            for count in (1, 2):
                evaluation, exchanges = self._prepare_captured(scanner, policy, supplied.snapshot, observation)
                self.assertEqual(decode.call_count, count)
                self.assertIs(decode.call_args.args[0], supplied.snapshot)
                self.assertEqual(evaluation.read, supplied)
                self.assertIsNot(evaluation.read.snapshot, supplied.snapshot)
                self.assertEqual(evaluation.execution, "gate-captured-v1")
                self.assertEqual(exchanges, [])
        observation.clear()
        self.assertIsNone(evaluation.repository)

    def test_captured_child_refuses_invalid_snapshot_before_invalid_observation(self):
        scanner, policy, supplied = self._captured_policy_fixture()
        corrupted = dict(supplied.snapshot, rawSha256="0" * 64)
        with self.assertRaisesRegex(policy.PolicyInputError, "^snapshot-raw-digest$"):
            self._prepare_captured(scanner, policy, corrupted, {})
        with self.assertRaisesRegex(RuntimeError, "^review-policy-repository$"):
            self._prepare_captured(scanner, policy, supplied.snapshot, {})

    def test_explicit_policy_read_is_compared_to_its_decoded_snapshot(self):
        scanner, policy, supplied = self._captured_policy_fixture()
        mismatches = {"snapshot_id": "0" * 64, "usable_records": ({"id": "different"},)}
        for execution in ("standalone-v1", "gate-captured-v1"):
            for field, value in mismatches.items():
                with self.subTest(execution=execution, field=field), self.assertRaisesRegex(
                    RuntimeError, "^review-policy-snapshot$"
                ):
                    scanner.ReviewEvaluation(
                        policy_module=policy, policy_read=dataclasses.replace(supplied, **{field: value}),
                        repository_observation={}, execution=execution,
                    )

    def test_absent_policy_does_not_request_repository_metadata(self):
        scanner, policy = self._owners()
        policy_read = policy.decode_policy_snapshot({
            "schemaVersion": 1, "status": "absent", "origin": None,
            "rawBase64": None, "rawSha256": None, "diagnostic": "absent",
        })
        with (
            mock.patch.object(scanner, "_load_review_policy_module", return_value=policy),
            mock.patch.object(policy, "resolve_trusted_origin", return_value=object()),
            mock.patch.object(policy, "read_policy_snapshot", return_value=policy_read),
            mock.patch.object(scanner, "_capture_review_repository", side_effect=AssertionError("metadata not needed")),
        ):
            evaluation, exchanges = scanner._prepare_review_evaluation(REPO_ROOT, time.monotonic() + 10)
        self.assertIsNone(evaluation.repository)
        self.assertEqual(exchanges, [])

    def test_application_evidence_calls_single_digest_owner_with_all_ordered_rows(self):
        # Pure evidence method fixture; no snapshot authority or policy is issued.
        scanner, policy = self._owners()
        evaluation = object.__new__(scanner.ReviewEvaluation)
        evaluation.policy = policy
        evaluation.read = SimpleNamespace(snapshot_id="b" * 64)
        evaluation.unresolved = 0
        evaluation._applications = []
        self.assertIsNone(evaluation.evidence())
        entries = []
        for index in range(scanner._MAX_FINDINGS + 1):
            subject = {"repositorySha256": "a" * 64, "mode": "range-blob-text",
                       "commitOid": "1" * 40, "rawPathBase64": base64.b64encode(f"p{index:04d}".encode()).decode(),
                       "blobOid": "2" * 40, "blobSha256": "c" * 64, "blobByteCount": 1, "gitMode": "100644"}
            candidate = {"normalFormId": "nf-simple-match-v1", "startByte": 0, "endByteExclusive": 1,
                         "sha256": "d" * 64, "assignment": None, "contributors": [], "occurrenceSha256": "e" * 64}
            detector = {"ruleId": "fixture", "meaningSha256": "f" * 64}
            row = {"subject": subject, "occurrenceSha256": candidate["occurrenceSha256"],
                   "bindingSha256": "a" * 64, "decisionId": "D1", "recordSha256": "b" * 64,
                   "occurrenceId": f"O{index}"}
            entries.append((subject, candidate, detector, row))
        evaluation._applications = list(reversed(entries))
        expected_rows = [row for _subject, _candidate, _detector, row in entries]
        expected_digest = policy.applied_set_digest(expected_rows)
        original_owner = policy.applied_set_digest
        acquired = []

        def observe(rows):
            self.assertNotIsInstance(rows, (list, tuple))
            acquired.extend(rows)
            return original_owner(acquired)

        with mock.patch.object(policy, "applied_set_digest", side_effect=observe) as owner:
            evidence = evaluation.evidence()
        owner.assert_called_once()
        self.assertEqual(acquired, expected_rows)
        self.assertEqual(evidence.applied_set, expected_digest)
        self.assertEqual(evidence.applied, scanner._MAX_FINDINGS + 1)
        self.assertEqual(evidence.used_decisions, (("D1", "b" * 64),))
        self.assertEqual(evidence.used_token, base64.b64encode(policy.C([["D1", "b" * 64]])).decode("ascii"))
        evaluation.unresolved = 1
        with self.assertRaisesRegex(RuntimeError, "unresolved"):
            evaluation.evidence()

    def test_partial_captured_injection_has_no_standalone_fallback(self):
        scanner = _load_canonical_scanner("_reviewed_partial_injection")
        with mock.patch.dict(scanner.__dict__, {"__injected_review_execution__": "gate-captured-v1"}):
            with self.assertRaisesRegex(RuntimeError, "injection"):
                scanner._load_review_policy_module()


class TestThisTestFileIsGateSafe(unittest.TestCase):
    """MF6: assert this very test file contains no machine-local-path literal the
    scanner would flag, so staging it never self-trips the publication gate."""

    def test_no_flaggable_literal_in_this_source(self) -> None:
        find_machine_paths = _load_find_machine_paths()
        src = Path(__file__).read_text(encoding="utf-8")
        offenders = []
        for n, line in enumerate(src.splitlines(), start=1):
            hits = find_machine_paths(line)
            if hits:
                offenders.append((n, hits, line.strip()[:80]))
        self.assertEqual(offenders, [], f"flaggable literals in test source: {offenders}")

        scanner = _load_canonical_scanner("scanner_source_self_gate")
        relative_path = Path(__file__).relative_to(REPO_ROOT).as_posix()
        text_findings = scanner._content_hits(src, relative_path, find_machine_paths)
        binary_findings = scanner._binary_content_hits(
            src.encode("utf-8"), relative_path, find_machine_paths
        )
        self.assertEqual(text_findings, [], f"content findings in test source: {text_findings}")
        self.assertEqual(binary_findings, [], f"binary findings in test source: {binary_findings}")


if __name__ == "__main__":
    unittest.main()


def test_binary_run_memo_preserves_each_finding_and_machine_path_check(monkeypatch):
    from types import SimpleNamespace

    scanner = _load_canonical_scanner("_scanner_binary_run_memo")
    lexical_inputs = []
    path_inputs = []

    def observations(line, number, offset, kind, *, binary, raw_matches=None):
        assert raw_matches is None
        lexical_inputs.append(line)
        assert binary and kind == "history-blob"
        if line.startswith("FLAG"):
            item = SimpleNamespace(diagnostic_class="synthetic")
            yield item
            yield item

    def paths(line):
        path_inputs.append(line)
        return line == "FLAG"

    monkeypatch.setattr(scanner, "_line_observations", observations)
    monkeypatch.setattr(scanner, "_observation_key", lambda item: item.diagnostic_class)
    large = "FLAG" + "X" * 4096
    raw = b"\0quiet\0FLAG\0quiet\n\0FLAG\0" + large.encode("ascii")
    findings = scanner._binary_content_hits(raw, "fixture.bin", paths)
    assert [(f.line, f.detector_class) for f in findings] == [
        (1, "synthetic"), (1, "machine-path"),
        (2, "synthetic"), (2, "machine-path"), (2, "synthetic"),
    ]
    assert path_inputs == ["quiet", "FLAG", "quiet", "FLAG", large]
    assert lexical_inputs == ["quiet", "FLAG", large]
    scanner._binary_content_hits(raw, "fixture.bin", paths)
    assert lexical_inputs == ["quiet", "FLAG", large] * 2

def test_binary_matcher_batches_preserve_complete_findings_and_reject_short_output():
    scanner = _load_canonical_scanner("_scanner_binary_matcher")
    raw = b"\0quiet\r\n" * 9000 + b"\0ordinary\n\0ordinary"
    visits = []

    class Matcher:
        def __init__(self, short=False):
            self.batches = []
            self.short = short

        async def match(self, rows, deadline):
            self.batches.append(len(rows))
            assert all(binary for _, binary in rows)
            return tuple(tuple(scanner._python_rule_matches(line, binary=True))
                         for line, _ in (rows[:-1] if self.short else rows))

    def path(line):
        visits.append(line)
        return line == "ordinary"

    expected = scanner._binary_content_hits(raw, "fixture.bin", path, max_findings=1)
    assert len(expected) == 1 and len(visits) == 9002
    visits.clear()

    async def verify():
        deadline = asyncio.get_running_loop().time() + 10
        matcher = Matcher()
        result = await scanner._binary_content_hits_with_matcher(
            raw, "fixture.bin", path, matcher, deadline, max_findings=1,
        )
        assert result == expected and len(visits) == 9002
        assert matcher.batches == [1, 2]
        with pytest.raises(ValueError):
            await scanner._binary_content_hits_with_matcher(
                raw, "fixture.bin", path, Matcher(short=True), deadline,
            )

    asyncio.run(verify())


@unittest.skipUnless(os.name == "nt", "Windows scanner launch custody")
def test_windows_scanner_keeps_pending_launch_owner_for_both_callers(monkeypatch):
    import asyncio
    import gc
    import weakref

    module = _load_canonical_scanner("_launch_custody_scanner")
    references = []
    retries = []

    class Pending:
        def close(self):
            retries.append("close")

        def settle(self, *_args, **_kwargs):
            retries.append("settle")

    def launch(**_kwargs):
        pending = Pending()
        references.append(weakref.ref(pending))
        error = module.WindowsJobError("WJOB-RESUME", "process-resume")
        error.windows_job_pending_owner = pending
        raise error

    monkeypatch.setattr(module.WindowsJobOwnerV1, "launch", staticmethod(launch))
    argv = (sys.executable, "-c", "pass")
    case = unittest.TestCase()
    with case.assertRaises(module.WindowsJobError) as caught:
        module._run_windows_owned_process(list(argv), text=False, timeout=5.0, env=None)
    assert caught.exception.failure_id == "WJOB-RESUME"
    del caught
    with case.assertRaises(module.WindowsJobError) as caught:
        asyncio.run(module._create_windows_owned_async_process(argv))
    assert caught.exception.failure_id == "WJOB-RESUME"
    del caught
    gc.collect()
    assert len(references) == 2 and all(ref() is not None for ref in references)
    assert not retries


@pytest.mark.parametrize("platform, flags", [("nt", 0x08000000), ("posix", 0)])
def test_direct_git_probe_preserves_output_without_opening_a_console(monkeypatch, platform, flags):
    scanner = _load_canonical_scanner("_direct_git_probe")
    run = mock.Mock()
    monkeypatch.setattr(scanner, "os", SimpleNamespace(name=platform))
    monkeypatch.setattr(scanner, "subprocess", SimpleNamespace(run=run, CREATE_NO_WINDOW=0x08000000))
    args = ["rev-parse", "--show-toplevel"]
    result = subprocess.CompletedProcess(args, 128, stdout="", stderr="not a repository")
    run.return_value = result
    assert scanner._run_git(args, text=True, timeout=3) is result
    assert run.call_args.args == ([scanner._GIT_EXECUTABLE, *args],)
    options = run.call_args.kwargs
    assert options.get("creationflags", 0) == flags
    assert options["capture_output"] and options["text"] and options["timeout"] == 3
    run.side_effect = subprocess.TimeoutExpired(args, 3)
    with pytest.raises(subprocess.TimeoutExpired):
        scanner._run_git(args, timeout=3)


def test_standalone_history_diagnostic_retains_verified_inactivity_budget(monkeypatch, capsys):
    scanner = _load_canonical_scanner("_orche_standalone_inactivity_test")
    root = Path("ordinary-diagnostic-fixture")
    policy = SimpleNamespace(repository_digest=lambda repository: "fixture",
                             C=lambda value: json.dumps(value, sort_keys=True).encode("ascii"))
    observation = {"status": "captured", "repository": "fixture"}
    selection = scanner.RangeSelection("origin", "destination", "source", "a" * 40, (),
                                       destination_endpoint_sha256="b" * 64)
    settled = scanner.ScanOutcome("clean", "range", selection=selection, coverage=object(),
                                  history=SimpleNamespace(commit_ids=(), commit_set="c" * 64))
    earlier = scanner.ScanOutcome("refusal", "range",
                                  refusal=scanner._refusal("PS-MSG-READ", "reader"))

    for state in ("settled", "expired-during-formatting", "earlier-refusal"):
        with monkeypatch.context() as local:
            tick = [10.0]
            captures = []
            refusals = []

            def capture(actual_policy, actual_root, budget):
                assert actual_policy is policy and actual_root == root
                assert isinstance(budget, scanner._ScanInactivity)
                captures.append(budget)
                return observation, ()

            def range_scan(remote, destination, finder, *, source_revision, work_budget, diagnostic_objects):
                assert (remote, destination, source_revision, finder) == ("origin", "destination", "source", None)
                assert work_budget is captures[0]
                assert diagnostic_objects is True
                if state == "earlier-refusal":
                    tick[0] = 12.0
                    return earlier
                tick[0] = 10.75
                scanner._VerifiedWorkPhase("classified", budget=work_budget).step()
                tick[0] = 11.25  # Past the original cutoff; the completed unit renewed it.
                assert work_budget.remaining() == 0.5
                return settled

            def format_report(value, **kwargs):
                if state == "expired-during-formatting":
                    tick[0] = 11.75
                return json.dumps(value, **kwargs)

            def emit_refusal(outcome):
                refusals.append(outcome)
                return 2

            local.setattr(scanner, "_SCAN_DEADLINE_SECONDS", 1.0)
            local.setattr(scanner, "time", SimpleNamespace(monotonic=lambda: tick[0]))
            local.setattr(scanner, "json", SimpleNamespace(dumps=format_report))
            local.setattr(scanner, "_load_review_policy_module", lambda: policy)
            local.setattr(scanner, "_capture_review_repository", capture)
            local.setattr(scanner, "_scan_range", range_scan)
            local.setattr(scanner, "_emit_outcome", emit_refusal)
            status = scanner._emit_history_diagnostics(root, "origin", "destination", "source", None)
            stdout = capsys.readouterr().out

            if state == "earlier-refusal":
                assert status == 2 and len(captures) == 1 and not stdout
                assert len(refusals) == 1 and refusals[0] is earlier
            else:
                assert len(captures) == 2 and captures[0] is captures[1]
                if state == "settled":
                    assert status == 0 and not refusals
                    parsed = json.loads(stdout)
                    assert parsed["reportComplete"] is True and parsed["publicationAuthority"] is False
                else:
                    assert status == 2 and not stdout and len(refusals) == 1
                    assert refusals[0].kind == "refusal"
                    assert refusals[0].refusal.failure_id == "PS-MSG-READ-TIMEOUT"


def test_standalone_range_selection_keeps_one_live_or_fixed_deadline(monkeypatch):
    scanner = _load_canonical_scanner("_orche_range_selection_inactivity_test")
    request = scanner.RangeRequest("origin", "refs/heads/ordinary", "HEAD")
    tip, prior, blob = ("a" * 40, "b" * 40, "c" * 40)
    object_format = scanner._SHA1_OBJECT_FORMAT
    endpoint = "ordinary-fixture-receiver"
    revisions = f"{tip}\n^{prior}\n".encode("ascii")
    parents = ((tip, (prior,)),)
    objects = (tip, blob)

    for kind in ("inactivity", "fixed", "expired-in-setup"):
        with monkeypatch.context() as local:
            tick = [10.0]
            clock = lambda: tick[0]
            budget = 13.0 if kind == "fixed" else scanner._ScanInactivity(13.0, 3.0, clock=clock)
            expired = kind == "expired-in-setup"
            # The loop clock has a different origin but advances at the same rate.
            fake_loop = SimpleNamespace(time=lambda: 100.0 + tick[0] - 10.0)
            active = kind == "inactivity"

            def check_deadline(value, remaining):
                if active:
                    assert value is budget
                    assert value.remaining() == remaining
                else:
                    assert value == 103.0
                    assert value - fake_loop.time() == remaining

            def resolve(source, timeout_seconds, *, object_format):
                assert source == request.source and timeout_seconds == 3.0
                assert object_format is scanner._SHA1_OBJECT_FORMAT
                tick[0] = 13.0 if expired else 10.5
                return tip

            async def choose(remote, *, deadline):
                assert remote == request.remote
                check_deadline(deadline, 2.5)
                tick[0] += 0.5
                return endpoint

            async def read_graph(*args, **kwargs):
                check_deadline(kwargs["deadline"], 2.0)
                tick[0] = 11.5
                if active:
                    assert budget.observe_unit() == tick[0]
                return parents

            async def read_objects(*args, **kwargs):
                check_deadline(kwargs["deadline"], 3.0 if active else 1.5)
                return objects

            remotes = mock.Mock(return_value=SimpleNamespace(returncode=0, stdout="origin\n"))
            choose_destination = mock.AsyncMock(side_effect=choose)
            destination_oid = mock.AsyncMock(return_value=prior)
            graph = mock.AsyncMock(side_effect=read_graph)
            object_ids = mock.AsyncMock(side_effect=read_objects)
            local.setattr(scanner, "time", SimpleNamespace(monotonic=clock))
            local.setattr(scanner, "asyncio", SimpleNamespace(get_running_loop=lambda: fake_loop))
            local.setattr(scanner, "_run_range_git", remotes)
            local.setattr(scanner, "_detect_git_object_format", mock.Mock(return_value=object_format))
            local.setattr(scanner, "_graft_overlay_present", mock.Mock(return_value=False))
            local.setattr(scanner, "_resolve_commit", resolve)
            local.setattr(scanner, "_unique_push_destination", choose_destination)
            local.setattr(scanner, "_remote_destination_oid", destination_oid)
            local.setattr(scanner, "_read_parent_graph_bounded", graph)
            local.setattr(scanner, "_read_git_oid_lines_bounded", object_ids)

            selection = asyncio.run(scanner._range_selection(request, budget))
            remotes.assert_called_once_with(["remote"], text=True, timeout=3.0)
            if expired:
                assert selection.failure_id == "PS-MSG-READ-TIMEOUT"
                choose_destination.assert_not_awaited()
                destination_oid.assert_not_awaited()
                graph.assert_not_awaited()
                object_ids.assert_not_awaited()
                continue
            shared_deadline = budget if active else 103.0
            choose_destination.assert_awaited_once_with(request.remote, deadline=shared_deadline)
            destination_oid.assert_awaited_once_with(
                endpoint, request.destination, deadline=shared_deadline, object_format=object_format,
            )
            graph.assert_awaited_once_with(
                scanner._range_git_argv("rev-list", "--parents", "--topo-order", "--stdin"),
                deadline=shared_deadline, object_format=object_format, input_bytes=revisions,
            )
            object_ids.assert_awaited_once_with(
                scanner._range_git_argv("rev-list", "--objects", "--no-object-names", "--stdin"),
                count_cap=scanner._MAX_OBJECTS, byte_cap=object_format.list_byte_cap(scanner._MAX_OBJECTS),
                deadline=shared_deadline, object_format=object_format, input_bytes=revisions,
            )
            assert isinstance(selection, scanner.RangeSelection)
            assert (selection.tip, selection.destination_oid, selection.expected_oids) == (tip, prior, (tip,))
            assert (selection.object_oids, selection.expected_parents, selection.prior_receiver_roots) == (
                objects, parents, (prior,),
            )
