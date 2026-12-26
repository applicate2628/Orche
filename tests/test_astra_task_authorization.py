"""Offline Astra model choice and legacy task-scope evidence; no model calls."""
import json
import unittest
from scripts.model_routing.launch_policy import qualify_launch
from scripts import provider_prompt

class ScopedAstraTests(unittest.TestCase):
    def grant(self, task="critical-design"):
        return {"taskClass": task, "scope": "accepted architecture task",
                "approvalReference": "user-approved-task"}

    def qualify(self, grant, task="critical-design", effort="high", model="gpt-6.2-astra"):
        return qualify_launch("codex", model, effort, task_class=task,
                              astra_task_authorization=grant)

    def test_accepted_task_classes_and_retries(self):
        for task in ("critical-design", "critical-security", "review"):
            grant = self.grant(task)
            for effort in ("high", "xhigh"):
                for _ in range(2):
                    self.assertIsNone(self.qualify(grant, task, effort))
            self.assertEqual(grant, self.grant(task))

    def test_scope_evidence_is_optional_but_supplied_evidence_must_match(self):
        self.assertIsNone(self.qualify(None))
        self.assertIsNone(self.qualify(None, task="engineering"))
        for grant in (True, {}, [], self.grant("engineering"),
                      dict(self.grant(), scope=" "),
                      dict(self.grant(), approvalReference=""),
                      dict(self.grant(), approvalReference=True)):
            with self.subTest(grant=grant):
                self.assertEqual(self.qualify(grant), "astra-task-authorization-mismatch")
                self.assertEqual(self.qualify(grant, effort="max"), "individual-launch-approval-required")
        self.assertEqual(self.qualify(self.grant("engineering"), "engineering"),
                         "astra-task-authorization-mismatch")

    def test_scope_evidence_preserves_exact_model_and_task_independently_of_effort_agreement(self):
        old, new = "gpt-6.2-astra", "gpt-6.3-astra"
        grant = self.grant()
        cases = (grant, dict(grant, model=old), dict(grant, model=new),
                 *(dict(grant, model=value)
                   for value in (None, "", True, new.upper(), [new])))
        for scope in cases:
            for model in (old, new):
                for effort in ("medium", "high", "xhigh", "max"):
                    with self.subTest(scope=scope, model=model, effort=effort):
                        matches = scope.get("model", old) == model
                        expected = ("individual-launch-approval-required" if effort == "max"
                                    else None if matches else "astra-task-authorization-mismatch")
                        self.assertEqual(self.qualify(scope, model=model, effort=effort), expected)
        self.assertEqual(self.qualify(grant, task="review"), "astra-task-authorization-mismatch")
        self.assertEqual(qualify_launch("codex", new, "high", user_approved_launch=True,
                                       task_class="critical-design", astra_task_authorization=grant),
                         "astra-task-authorization-mismatch")
        self.assertEqual(qualify_launch("codex", new, "max", user_approved_max=True,
                                       task_class="critical-design", astra_task_authorization=grant),
                         "astra-task-authorization-mismatch")
        self.assertIsNone(qualify_launch("codex", new, "max", user_approved_max=True))
        self.assertIsNone(qualify_launch("codex", new, "max", user_approved_max=True,
                                        task_class="critical-design",
                                        astra_task_authorization=dict(grant, model=new)))

    def test_scope_does_not_admit_max_or_legacy_astra(self):
        self.assertIsNone(self.qualify(self.grant(), effort="medium"))
        self.assertEqual(self.qualify(self.grant(), effort="max"), "individual-launch-approval-required")
        self.assertIsNotNone(self.qualify(self.grant(), model="gpt-6-astra"))
        self.assertIsNone(qualify_launch("codex", "gpt-6.2-astra", "max",
                                        user_approved_max=True))

    def test_actual_managed_guard_ordinary_choice_without_extra_grant(self):
        control = provider_prompt.Control()
        control.task_class = "review"
        control.astra_task_authorization = self.grant("review")
        selected = provider_prompt.PolicyBoundLaunch(
            control, "audit", (), "gpt-6.2-astra", "high",
            provider_prompt.ExternalRoleProvenance("architecture-reviewer", "external-reviewer"), None)
        provider_prompt._qualify_managed_model_launch("codex", selected)
        control.astra_task_authorization = None
        provider_prompt._qualify_managed_model_launch("codex", selected)
        maximum = provider_prompt.PolicyBoundLaunch(
            control, "audit", (), "gpt-6.2-astra", "max",
            provider_prompt.ExternalRoleProvenance("architecture-reviewer", "external-reviewer"), None)
        with self.assertRaisesRegex(ValueError, "individual-launch-approval-required"):
            provider_prompt._qualify_managed_model_launch("codex", maximum)

    def test_managed_model_choice_does_not_promote_task_scope_to_max_approval(self):
        control = provider_prompt.Control()
        control.task_class = "review"
        control.astra_task_authorization = self.grant("review")
        selected = provider_prompt.PolicyBoundLaunch(
            control, "audit", (), "gpt-6.3-astra", "high",
            provider_prompt.ExternalRoleProvenance("architecture-reviewer", "external-reviewer"), None)
        with self.assertRaisesRegex(ValueError, "astra-task-authorization-mismatch"):
            provider_prompt._qualify_managed_model_launch("codex", selected)
        control.astra_task_authorization = dict(self.grant("review"), model=selected.model)
        provider_prompt._qualify_managed_model_launch("codex", selected)
        control.astra_task_authorization = None
        provider_prompt._qualify_managed_model_launch("codex", selected)
        maximum = provider_prompt.PolicyBoundLaunch(
            control, "audit", (), "gpt-6.3-astra", "max",
            provider_prompt.ExternalRoleProvenance("architecture-reviewer", "external-reviewer"), None)
        for grant in (self.grant("review"), dict(self.grant("review"), model=selected.model)):
            control.astra_task_authorization = grant
            with self.assertRaisesRegex(ValueError, "individual-launch-approval-required"):
                provider_prompt._qualify_managed_model_launch("codex", maximum)

    def test_unbound_astra_selector_cannot_inherit_native_task_approval(self):
        model = "gpt-6.3-astra"
        grant = dict(self.grant("review"), model=model)
        selector = "registry/" + model.upper()
        self.assertEqual(
            qualify_launch("copilot", selector, "high", task_class="review",
                           astra_task_authorization=grant, native_models=frozenset({selector}),
                           user_approved_launch=True),
            "astra-family-binding-required")
        self.assertIsNone(qualify_launch("codex", model, "high", task_class="review",
                                         astra_task_authorization=grant))

    def test_native_resolver_carries_scope_and_preserves_max_gate(self):
        import importlib.util
        import sys
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("astra_scope_resolver",
                                                     root / "scripts/resolve-agents-mode.py")
        resolver = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = resolver
        spec.loader.exec_module(resolver)
        description = resolver.describe_ordinary_native_role_options(
            "qa-engineer", "review",
            {"explicitModelControl": True, "explicitReasoningEffortControl": True,
             "reportedModelEfforts": {"gpt-6.2-astra": ["high", "max"]}},
            repo_root=root)
        self.assertEqual(description["status"], "available", description)
        grant = self.grant("review")
        args = dict(requested_model="gpt-6.2-astra", requested_effort="high",
                    caller_rationale="substantive audit", preference_deviation_reason="The proof needs stronger reasoning than the QA default.", approved_execution_scope={"read": True},
                    astra_task_authorization=grant)
        decision = resolver.resolve_ordinary_native_dispatch(description, **args)
        self.assertEqual(decision["status"], "resolved", decision)
        self.assertEqual(decision["astraTaskAuthorization"], grant)
        mismatch = resolver.resolve_ordinary_native_dispatch(
            description, **{**args, "astra_task_authorization": dict(grant, taskClass="critical-design")})
        self.assertEqual(mismatch["status"], "denied")
        self.assertEqual(mismatch["configurationDiagnostic"]["reason"], "astra-task-authorization-mismatch")
        self.assertNotIn("invocation", mismatch)
        ordinary = resolver.resolve_ordinary_native_dispatch(
            description, **{**args, "astra_task_authorization": None})
        self.assertEqual(ordinary["status"], "resolved", ordinary)
        self.assertIsNone(ordinary["astraTaskAuthorization"])
        self.assertEqual(ordinary["approvedExecutionScope"], {"read": True})
        missing_scope = resolver.resolve_ordinary_native_dispatch(
            description, **{**args, "approved_execution_scope": {}, "astra_task_authorization": None})
        self.assertEqual(missing_scope["status"], "denied")
        self.assertNotIn("invocation", missing_scope)
        args["requested_effort"] = "max"
        self.assertEqual(resolver.resolve_ordinary_native_dispatch(description, **args)["status"], "denied")

    def test_wrapper_parses_scope_not_provider_flag(self):
        grant = self.grant("review")
        control = provider_prompt.parse_control(
            ["--astra-task-authorization-json", json.dumps(grant),
             "--task-class", "review", "--role", "architecture-reviewer", "audit"],
            provider="codex")
        self.assertEqual(control.astra_task_authorization, grant)
        self.assertFalse(control.user_approved_launch)
        self.assertNotIn("--astra-task-authorization-json", control.provider_flags)
        with self.assertRaises(ValueError):
            provider_prompt.parse_control(
                ["--astra-task-authorization-json", "true", "audit"], provider="codex")

if __name__ == "__main__":
    unittest.main()
