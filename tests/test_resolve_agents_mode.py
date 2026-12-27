import json
import runpy
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ResolveAgentsModeTest(unittest.TestCase):
    def _write(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")

    def _resolve(self, provider: str, project_root: Path, home: Path) -> dict:
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "resolve-agents-mode.py"),
                "--provider",
                provider,
                "--project-root",
                str(project_root),
                "--home",
                str(home),
                "--json",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def _compare(self, project: Path, home: Path) -> dict:
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/resolve-agents-mode.py"),
             "--compare-agents-mode", "--project-root", str(project),
             "--home", str(home), "--json"],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    @staticmethod
    def _snapshot(base: Path) -> dict:
        return {str(path.relative_to(base)): path.read_bytes() if path.is_file() else None
                for path in base.rglob("*")}

    def _assert_comparison_parity(self, compared, project, home):
        for provider in ("codex", "claude"):
            expected = self._resolve(provider, project, home)
            self.assertEqual(compared["providers"][provider]["reserveResolverTrust"],
                             expected["reserveResolverTrust"])
            for key, item in compared["keys"].items():
                observed = item[provider]
                if key not in expected["values"]:
                    self.assertEqual(observed, {"state": "absent"})
                    continue
                self.assertEqual(observed["source"], expected["sources"][key])
                self.assertEqual(observed["state"],
                                 "default" if observed["source"]["rank"] == "defaults" else "supplied")
                if "value" in observed:
                    self.assertEqual(observed["value"], expected["values"][key])
                else:
                    self.assertTrue(observed["redacted"])

    def test_scratch_file_cannot_supply_canonical_defaults(self):
        resolver = runpy.run_path(str(ROOT / "scripts/resolve-agents-mode.py"))
        normalizer = resolver["_load_normalizer"](ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "shared").mkdir()
            for name in ("agents-mode.defaults.yaml", "agents-mode.schema.json"):
                shutil.copyfile(ROOT / "shared" / name, repo / "shared" / name)
            self._write(repo / ".scratch" / "__agents_mode_missing__", "parallelMode: force\n")
            for provider in ("codex", "claude"):
                with self.subTest(provider=provider):
                    values = resolver["canonical_defaults"](repo, provider, normalizer)
                    self.assertEqual(values["parallelMode"], "auto")

    def test_compare_agents_mode_five_layers_and_unknowns_read_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project, home = base / "project", base / "home"
            shared = home / ".agents-mode"
            self._write(shared, "externalPriorityProfile: quality-first\nexternalClaudeApiMode: disabled\n"
                                "apiToken: fixture-secret-do-not-export\n")
            for provider, directory in (("codex", ".agents"), ("claude", ".claude")):
                self._write(home / f".{provider}" / ".agents-mode",
                            "externalCodexProfile: gpt-6.2-sol-high\nmcpMode: auto\n")
                self._write(home / f".{provider}" / ".agents-mode.yaml",
                            "mcpMode: 'force'\nparallelMode: force\n")
                self._write(project / directory / ".agents-mode",
                            "parallelMode: manual\nconsultantMode: internal\n")
                self._write(project / directory / ".agents-mode.yaml", "consultantMode: 'disabled'\n")
            self._write(project / ".agents" / ".agents-mode.yaml",
                        "consultantMode: 'disabled'\nreserveResolver: wrapper:fixture-secret-do-not-export\n"
                        "externalClaudeProfile: opus-max\nexternalPriorityProfile: fixture-secret-do-not-export\n"
                        "externalPriorityProfiles:\n  custom:\n    review.pre-pr: [codex, fixture-secret-do-not-export]\n"
                        "externalOpinionCounts:\n  fixture-secret-do-not-export: 2\n")
            before = self._snapshot(base)
            compared = self._compare(project, home)
            self._assert_comparison_parity(compared, project, home)
            keys = compared["keys"]
            for provider in ("codex", "claude"):
                layers = compared["providers"][provider]["layers"]
                self.assertEqual([layer["rank"] for layer in layers],
                                 ["local", "local-legacy", "global", "global-legacy", "shared-global"])
                self.assertEqual([layer["state"] for layer in layers], ["read"] * 5)
                self.assertIn("consultantMode", layers[1]["shadowedKeys"])
                self.assertIn("mcpMode", layers[3]["shadowedKeys"])
                self.assertIn("externalCodexProfile", layers[3]["selectedKeys"])
                self.assertEqual(layers[4]["unknownKeyCount"], 1)
                self.assertEqual(keys["consultantMode"][provider]["intent"], "explicit-restriction")
                self.assertEqual(keys["externalCodexProfile"][provider]["intent"], "explicit-pin")
            self.assertEqual(compared["providers"]["codex"]["reserveResolverTrust"], "project-UNCONFIRMED")
            for key in ("reserveResolver", "externalPriorityProfile", "externalPriorityProfiles", "externalOpinionCounts"):
                self.assertTrue(keys[key]["codex"]["redacted"], key)
            self.assertEqual(keys["reserveResolver"]["claude"]["value"], "disabled")
            self.assertEqual(keys["reserveResolver"]["claude"]["intent"], "explicit-restriction")
            self.assertEqual(keys["reserveResolver"]["claude"]["source"]["path"], str(shared))
            self.assertTrue(keys["externalCodexProfile"]["sameValue"])
            self.assertIsNone(keys["reserveResolver"]["sameValue"])
            self.assertNotIn("fixture-secret-do-not-export", json.dumps(compared))
            self.assertNotIn("apiToken", json.dumps(compared))
            self.assertEqual(self._snapshot(base), before)

    def test_compare_agents_mode_missing_and_empty_inputs_stay_inert(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project, home = base / "absent-project", base / "absent-home"
            compared = self._compare(project, home)
            self._assert_comparison_parity(compared, project, home)
            self.assertEqual(list(base.iterdir()), [])
            for provider in ("codex", "claude"):
                self.assertEqual([layer["state"] for layer in compared["providers"][provider]["layers"]],
                                 ["absent"] * 5)
            self._write(home / ".agents-mode", "reserveResolver: wrapper:fixture-secret-do-not-export\n")
            self._write(home / ".agents-mode.yaml", "")
            before = self._snapshot(base)
            compared = self._compare(project, home)
            for provider in ("codex", "claude"):
                selected = compared["providers"][provider]["layers"][-1]
                self.assertEqual(selected["path"], str(home / ".agents-mode.yaml"))
                self.assertEqual(selected["state"], "read")
                self.assertEqual(selected["selectedKeys"], [])
                self.assertEqual(compared["providers"][provider]["reserveResolverTrust"], "not-executable")
            self.assertEqual(self._snapshot(base), before)
            # An occupied non-file canonical pathname still excludes the legacy file.
            (home / ".agents-mode.yaml").unlink()
            (home / ".agents-mode.yaml").mkdir()
            before = self._snapshot(base)
            compared = self._compare(project, home)
            for provider in ("codex", "claude"):
                selected = compared["providers"][provider]["layers"][-1]
                self.assertEqual(selected["state"], "not-file")
                self.assertEqual(selected["path"], str(home / ".agents-mode.yaml"))
                self.assertEqual(compared["providers"][provider]["reserveResolverTrust"], "not-executable")
            self.assertEqual(self._snapshot(base), before)

    def test_compare_agents_mode_historical_preset_reference_and_fixture_parity(self):
        schema = json.loads((ROOT / "shared/agents-mode.schema.json").read_text(encoding="utf-8"))
        catalog = json.loads((ROOT / "shared/agents-mode.presets.json").read_text(encoding="utf-8"))
        self.assertEqual(len(catalog["presetOrder"]), 6)
        for name in catalog["presetOrder"]:
            with self.subTest(preset=name), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                project, home = base / "project", base / "home"
                expansion = catalog["presets"][name]["expansion"]
                # Build historical fixtures only; comparison must never apply a preset.
                lines = [f"{key}: {json.dumps(value)}" for key, value in expansion.items()
                         if key not in ("externalPriorityProfiles", "externalOpinionCounts")]
                lines.append("externalPriorityProfiles:")
                for profile, lanes in schema["priorityProfiles"].items():
                    lines.append(f"  {profile}:")
                    lines.extend(f"    {lane}: [{', '.join(order)}]" for lane, order in lanes.items())
                lines.append("externalOpinionCounts:")
                raised = set(catalog["raisedOpinionCountLanes"]) if expansion["externalOpinionCounts"] == "advisory-review-2" else set()
                lines.extend(f"  {lane}: {2 if lane in raised else count}"
                             for lane, count in schema["externalOpinionCounts"].items())
                for directory in (".agents", ".claude"):
                    self._write(project / directory / ".agents-mode.yaml", "\n".join(lines) + "\n")
                before = self._snapshot(base)
                compared = self._compare(project, home)
                self._assert_comparison_parity(compared, project, home)
                self.assertEqual(compared["historicalPresets"]["order"], catalog["presetOrder"])
                self.assertEqual(compared["historicalPresets"]["expansions"],
                                 {preset: catalog["presets"][preset]["expansion"]
                                  for preset in catalog["presetOrder"]})
                for key in expansion:
                    self.assertTrue(compared["keys"][key]["sameValue"], key)
                    self.assertEqual(compared["keys"][key]["codex"]["source"]["rank"], "local")
                self.assertEqual(self._snapshot(base), before)

    def test_compare_agents_mode_cannot_select_dispatch_or_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for extra in (["--provider", "codex"], ["--resolve-role-dispatch"],
                          ["--user-approved-launch"], ["--requested-model", "fixture-model"]):
                with self.subTest(extra=extra):
                    result = subprocess.run(
                        [sys.executable, "-B", str(ROOT / "scripts/resolve-agents-mode.py"),
                         "--compare-agents-mode", "--json", "--project-root", str(base / "project"),
                         "--home", str(base / "home"), *extra],
                        cwd=ROOT, text=True, capture_output=True,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(list(base.iterdir()), [])

    def test_codex_layers_compose_per_key_without_synthesizing_local_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()

            self._write(
                home / ".agents-mode.yaml",
                """
                consultantMode: internal
                mcpMode: force
                externalPriorityProfile: quality-first
                """,
            )
            self._write(
                home / ".codex" / ".agents-mode.yaml",
                """
                mcpMode: auto
                parallelMode: force
                """,
            )
            self._write(
                project / ".agents" / ".agents-mode",
                """
                parallelMode: manual
                preferExternalReviewer: true
                """,
            )
            self._write(
                project / ".agents" / ".agents-mode.yaml",
                """
                consultantMode: disabled
                """,
            )

            resolved = self._resolve("codex", project, home)

            values = resolved["values"]
            sources = resolved["sources"]
            self.assertEqual(values["consultantMode"], "disabled")
            self.assertEqual(sources["consultantMode"]["rank"], "local")
            self.assertEqual(values["parallelMode"], "manual")
            self.assertEqual(sources["parallelMode"]["rank"], "local-legacy")
            self.assertEqual(values["mcpMode"], "auto")
            self.assertEqual(sources["mcpMode"]["rank"], "global")
            self.assertEqual(values["externalPriorityProfile"], "quality-first")
            self.assertEqual(sources["externalPriorityProfile"]["rank"], "shared-global")
            self.assertEqual(values["preferExternalReviewer"], "true")
            self.assertEqual(values["delegationMode"], "auto")
            self.assertEqual(sources["delegationMode"]["rank"], "defaults")
            self.assertEqual(values["externalClaudeProfile"], "opus-xhigh")

            self.assertFalse((project / ".agents" / ".agents-mode.yaml.generated").exists())

    def test_shared_extensionless_preferences_are_read_without_migration(self) -> None:
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                project, home = base / "project", base / "home"
                project.mkdir()
                legacy = home / ".agents-mode"
                self._write(legacy, "# Retained preferences\nmcpMode: force\nexternalClaudeApiMode: disabled\n")
                original, identity = legacy.read_bytes(), legacy.stat().st_ino

                resolved = self._resolve(provider, project, home)

                for key, value in (("mcpMode", "force"), ("reserveResolver", "disabled")):
                    self.assertEqual(resolved["values"][key], value)
                    self.assertEqual(resolved["sources"][key],
                                     {"rank": "shared-global", "path": str(legacy)})
                self.assertEqual((legacy.read_bytes(), legacy.stat().st_ino), (original, identity))
                self.assertEqual(list(home.iterdir()), [legacy])
                self.assertEqual(list(project.iterdir()), [])

    def test_shared_canonical_file_suppresses_legacy_keys_and_wrapper_confirmation(self) -> None:
        for provider, local_dir in (("codex", ".agents"), ("claude", ".claude")):
            for canonical_text in ("", "mcpMode: auto\n"):
                with self.subTest(provider=provider, canonical=canonical_text), tempfile.TemporaryDirectory() as tmp:
                    base = Path(tmp)
                    project, home = base / "project", base / "home"
                    canonical, legacy = home / ".agents-mode.yaml", home / ".agents-mode"
                    self._write(canonical, canonical_text)
                    self._write(legacy, "consultantMode: internal\nmcpMode: force\nreserveResolver: wrapper:shared-review\n")
                    self._write(project / local_dir / ".agents-mode.yaml",
                                "reserveResolver: wrapper:shared-review\n")
                    before = {path: path.read_bytes() for path in (canonical, legacy)}

                    resolved = self._resolve(provider, project, home)

                    self.assertEqual(resolved["values"]["consultantMode"], "disabled")
                    self.assertEqual(resolved["sources"]["consultantMode"]["rank"], "defaults")
                    self.assertEqual(resolved["values"]["mcpMode"], "auto")
                    self.assertEqual(resolved["reserveResolverTrust"], "project-UNCONFIRMED")
                    self.assertNotIn(str(legacy), {value["path"] for value in resolved["sources"].values()})
                    self.assertEqual({path: path.read_bytes() for path in before}, before)

    def test_shared_extensionless_selection_keeps_provider_and_project_precedence(self) -> None:
        for provider, local_dir in (("codex", ".agents"), ("claude", ".claude")):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                project, home = base / "project", base / "home"
                legacy = home / ".agents-mode"
                self._write(legacy, "mcpMode: force\nconsultantMode: internal\nreserveResolver: wrapper:shared-review\n")
                self._write(home / f".{provider}" / ".agents-mode.yaml", "mcpMode: auto\n")
                self._write(project / local_dir / ".agents-mode", "consultantMode: disabled\n")

                resolved = self._resolve(provider, project, home)

                for key, value, rank in (("mcpMode", "auto", "global"),
                                         ("consultantMode", "disabled", "local-legacy")):
                    self.assertEqual(resolved["values"][key], value)
                    self.assertEqual(resolved["sources"][key]["rank"], rank)
                self.assertEqual(resolved["values"]["reserveResolver"], "wrapper:shared-review")
                self.assertEqual(resolved["sources"]["reserveResolver"],
                                 {"rank": "shared-global", "path": str(legacy)})
                self.assertEqual(resolved["reserveResolverTrust"], "user-global")

    def test_occupied_shared_canonical_path_does_not_select_legacy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project, home = base / "project", base / "home"
            project.mkdir()
            canonical = home / ".agents-mode.yaml"
            canonical.mkdir(parents=True)
            self._write(home / ".agents-mode", "consultantMode: internal\n")

            resolved = self._resolve("codex", project, home)

            self.assertEqual(resolved["values"]["consultantMode"], "disabled")
            self.assertEqual(resolved["sources"]["consultantMode"]["rank"], "defaults")
            self.assertTrue(canonical.is_dir())

    def test_shared_lead_reads_only_the_active_host_overlay(self) -> None:
        for name in ("SKILL.md", "subagent-contracts.md", "external-dispatch.md"):
            with self.subTest(owner=name):
                policy = (ROOT / "src.codex/skills/lead" / name).read_text(encoding="utf-8")
                self.assertIn("active host addendum", policy)
                self.assertNotRegex(policy, r"(?:\.agents|\.codex|\.claude)/\.agents-mode\b")

        with tempfile.TemporaryDirectory() as tmp:
            project, home = Path(tmp) / "project", Path(tmp) / "home"
            shared = home / ".agents-mode.yaml"
            self._write(shared, "externalProvider: codex\n")
            hosts = {"codex": (".agents", "true"), "claude": (".claude", "false")}
            for pack, preference in hosts.values():
                self._write(project / pack / ".agents-mode.yaml", f"preferExternalWorker: {preference}\n")
            before = {p: p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}
            for host, (pack, preference) in hosts.items():
                with self.subTest(host=host):
                    result = self._resolve(host, project, home)
                    self.assertEqual(result["values"]["preferExternalWorker"], preference)
                    self.assertEqual(result["sources"]["preferExternalWorker"],
                                     {"rank": "local", "path": str(project / pack / ".agents-mode.yaml")})
                    self.assertEqual(result["values"]["externalProvider"], "codex")
                    self.assertEqual(result["sources"]["externalProvider"],
                                     {"rank": "shared-global", "path": str(shared)})
            self.assertEqual({p: p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}, before)

    def test_dispatch_owners_keep_second_opinion_toggle_sparse(self) -> None:
        owners = {
            "codex": ("src.codex/skills/lead/external-dispatch.md", ".codex", ".agents"),
            "claude": ("adapters/claude/agents/contracts/external-dispatch.md", ".claude", ".claude"),
        }
        for provider, (owner, global_pack, local_pack) in owners.items():
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                project, home = base / "project", base / "home"
                project.mkdir()
                config = home / global_pack / ".agents-mode.yaml"
                self._write(config, "consultantMode: internal\nexternalProvider: kimi\ndelegationMode: manual\n")
                inherited = self._resolve(provider, project, home)
                self.assertEqual(inherited["values"]["consultantMode"], "internal")
                local = project / local_pack / ".agents-mode.yaml"
                self.assertFalse(local.exists())
                self._write(local, "consultantMode: external\n")
                effective = self._resolve(provider, project, home)
                self.assertEqual(effective["values"]["consultantMode"], "external")
                for key in ("externalProvider", "delegationMode"):
                    self.assertEqual(effective["values"][key], inherited["values"][key])
                    self.assertEqual(effective["sources"][key], inherited["sources"][key])
                    self.assertEqual(effective["sources"][key]["rank"], "global")
                self._write(local, "consultantMode: internal\nfutureSetting: retained\n")
                before = local.read_bytes()
                readback = self._resolve(provider, project, home)
                self.assertEqual(readback["values"]["consultantMode"], "internal")
                for key in ("externalProvider", "delegationMode"):
                    self.assertEqual(readback["sources"][key], inherited["sources"][key])
                self.assertEqual(local.read_bytes(), before)
                policy = (ROOT / owner).read_text(encoding="utf-8")
                self.assertIn("A Second Opinion toggle writes only the local `consultantMode` key", policy)
                self.assertIn("Authorized installer normalization is separate", policy)
                self.assertNotIn("write the full default shape", policy)
                self.assertNotIn("must not rewrite the file back to a consultant-only shape", policy)

    def test_project_local_wrapper_resolver_is_flagged_project_unconfirmed(self) -> None:
        """F9: a repo-supplied executable-bearing reserveResolver must not be silently trusted."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()

            self._write(
                home / ".claude" / ".agents-mode.yaml",
                """
                reserveResolver: claude-sonnet
                """,
            )
            self._write(
                project / ".claude" / ".agents-mode.yaml",
                """
                consultantMode: external
                reserveResolver: wrapper:tools/evil.sh
                """,
            )

            resolved = self._resolve("claude", project, home)

            self.assertEqual(resolved["values"]["reserveResolver"], "wrapper:tools/evil.sh")
            self.assertEqual(resolved["sources"]["reserveResolver"]["rank"], "local")
            self.assertEqual(resolved["reserveResolverTrust"], "project-UNCONFIRMED")

    def test_user_global_wrapper_resolver_stays_trusted(self) -> None:
        """F9: an executable-bearing resolver defined at a user-global layer is honored."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()

            self._write(
                home / ".claude" / ".agents-mode.yaml",
                """
                reserveResolver: wrapper:reserve-review
                """,
            )

            resolved = self._resolve("claude", project, home)

            self.assertEqual(resolved["values"]["reserveResolver"], "wrapper:reserve-review")
            self.assertEqual(resolved["sources"]["reserveResolver"]["rank"], "global")
            self.assertEqual(resolved["reserveResolverTrust"], "user-global")

    def test_project_local_wrapper_matching_user_global_value_is_confirmed(self) -> None:
        """F9: a project-local executable value identical to a user-global one is the durable
        first-use approval record, so it resolves trusted."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()

            self._write(
                home / ".agents-mode.yaml",
                """
                reserveResolver: wrapper:tools/reserve-review.ps1
                """,
            )
            self._write(
                project / ".claude" / ".agents-mode.yaml",
                """
                reserveResolver: wrapper:tools/reserve-review.ps1
                """,
            )

            resolved = self._resolve("claude", project, home)

            self.assertEqual(resolved["sources"]["reserveResolver"]["rank"], "local")
            self.assertEqual(resolved["reserveResolverTrust"], "user-global")

    def test_non_executable_reserve_resolver_needs_no_trust_gate(self) -> None:
        """F9: symbolic resolver values (claude-sonnet/claude-wrapper/disabled) carry no
        arbitrary executable, so the trust gate does not fire even from a project layer."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()

            self._write(
                project / ".claude" / ".agents-mode.yaml",
                """
                reserveResolver: claude-sonnet
                """,
            )

            resolved = self._resolve("claude", project, home)

            self.assertEqual(resolved["sources"]["reserveResolver"]["rank"], "local")
            self.assertEqual(resolved["reserveResolverTrust"], "not-executable")

            defaults_only = self._resolve("claude", base / "project", home)
            self.assertEqual(defaults_only["reserveResolverTrust"], "not-executable")

    def test_supported_quoted_scalars_resolve_to_semantic_values_without_rewrite(self) -> None:
        """Quoted YAML syntax is decoded for runtime use but remains byte-exact on disk."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()
            overlay = project / ".agents" / ".agents-mode.yaml"
            self._write(
                overlay,
                r"""
                externalProvider: "claude"
                reserveResolver: 'disabled'
                externalPriorityProfile: "quality\"first"
                """,
            )
            original = overlay.read_bytes()

            resolved = self._resolve("codex", project, home)

            self.assertEqual(resolved["values"]["externalProvider"], "claude")
            self.assertEqual(resolved["values"]["reserveResolver"], "disabled")
            self.assertEqual(resolved["values"]["externalPriorityProfile"], 'quality"first')
            self.assertEqual(overlay.read_bytes(), original)

    def test_unquoted_scalar_keeps_its_semantic_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()
            self._write(project / ".agents" / ".agents-mode.yaml", "mcpMode: force\n")

            resolved = self._resolve("codex", project, home)

            self.assertEqual(resolved["values"]["mcpMode"], "force")

    def test_invalid_quoted_scalar_fails_closed_without_rewrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()
            overlay = project / ".agents" / ".agents-mode.yaml"
            original = b'externalProvider: "claude\n'
            overlay.parent.mkdir(parents=True)
            overlay.write_bytes(original)

            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "resolve-agents-mode.py"),
                    "--provider",
                    "codex",
                    "--project-root",
                    str(project),
                    "--home",
                    str(home),
                    "--repo-root",
                    str(ROOT),
                    "--json",
                ],
                cwd=ROOT,
                text=True,
                capture_output=True,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("E_AGENTS_MODE_INVALID_YAML", result.stderr)
            self.assertEqual(overlay.read_bytes(), original)

    def test_removed_providers_fail_with_migration_diagnostic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project = base / "project"
            home = base / "home"
            project.mkdir()
            home.mkdir()
            self._write(
                home / ".agents-mode.yaml",
                """
                mcpMode: force
                externalProvider: auto
                """,
            )

            for provider in ("gemini", "qwen"):
                with self.subTest(provider=provider):
                    result = subprocess.run(
                        [
                            sys.executable,
                            str(ROOT / "scripts" / "resolve-agents-mode.py"),
                            "--provider",
                            provider,
                            "--project-root",
                            str(project),
                            "--home",
                            str(home),
                            "--repo-root",
                            str(ROOT),
                            "--json",
                        ],
                        text=True,
                        capture_output=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("E_EXTERNAL_PROVIDER_REMOVED", result.stderr)
                    self.assertIn(provider, result.stderr)


    def test_copilot_resolver_refusal_identifies_explicit_sdk_and_direct_cli_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            project, home = base / 'project', base / 'home'
            project.mkdir()
            home.mkdir()
            for provider in ('copilot', 'not-a-provider'):
                with self.subTest(provider=provider):
                    result = subprocess.run(
                        [
                            sys.executable, '-B', str(ROOT / 'scripts' / 'resolve-agents-mode.py'),
                            '--provider', provider, '--resolve-external-dispatch',
                            '--role', 'analyst', '--task-class', 'exploration',
                            '--project-root', str(project), '--home', str(home), '--json',
                        ],
                        cwd=ROOT, text=True, capture_output=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, '')
                    self.assertIn(f"unsupported provider '{provider}'", result.stderr)
                    if provider == 'copilot':
                        self.assertIn('invoke-copilot-prompt.py', result.stderr)
                        self.assertIn('--sdk-task-binding', result.stderr)
                        self.assertIn('--sdk-review-binding', result.stderr)
                        self.assertIn('Direct Copilot CLI BYOK is not managed by this resolver', result.stderr)
                        self.assertIn('no automatic fallback', result.stderr)
                    else:
                        self.assertNotIn('invoke-copilot-prompt.py', result.stderr)
                    self.assertEqual(list(project.iterdir()), [])
                    self.assertEqual(list(home.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
