#!/usr/bin/env python3
"""Positive and negative controls for the current change-impact planner."""
import copy
import json
from pathlib import Path
import unittest

import ci_impact
import ci_quick
import package_current

ROOT = Path(__file__).resolve().parents[1]


class ImpactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roster = ci_quick.roster()
        cls.native = {name for name, _ in ci_quick.NATIVE_TESTS} - {"browser_feedback"}
        cls.runtime = package_current.members()
        cls.sources = {p: (ROOT / p).read_text(encoding="utf-8") for p in ci_impact.inventory()}
        cls.dependencies = ci_impact.prepare_dependencies(cls.roster, cls.sources)

    def plan(self, *changes, full=False):
        return ci_impact.make_plan(roster=self.roster, native=self.native,
            runtime=self.runtime, changed=list(changes), sources=self.sources, full=full, dependencies=self.dependencies)

    def test_full_and_unknown_base(self):
        plan = self.plan(full=True)
        self.assertEqual(plan["mode"], "full")
        self.assertEqual(len(plan["selected"]), len(self.roster))
        self.assertTrue(plan["requires_mariadb"] and plan["package"])
        self.assertIsNone(ci_impact.changes("not-a-commit", "HEAD"))

    def test_docs_and_same_tree(self):
        for plan in (self.plan(), self.plan(("M", "README.md"), ("A", "docs/example.md"),
                                           ("M", "messages/README.md"))):
            self.assertEqual(plan["mode"], "none")
            self.assertFalse(plan["requires_php"] or plan["requires_mariadb"] or plan["package"])
            self.assertEqual(plan["selected"], [])

    def test_support_is_not_commerce(self):
        plan = self.plan(("M", "src/Support/Tickets.php"))
        self.assertEqual(plan["mode"], "affected")
        self.assertIn("current_support", plan["selected"])
        self.assertNotIn("wallet_first_service_execution", plan["selected"])
        self.assertNotIn("wallet_first_manual", plan["selected"])
        self.assertNotIn("current_automatic_backup", plan["selected"])
        self.assertEqual(plan["lint_files"], ["src/Support/Tickets.php"])
        self.assertTrue(plan["requires_mariadb"] and plan["package"])

    def test_backup_is_not_commerce(self):
        plan = self.plan(("M", "src/Backup/Multipart.php"))
        self.assertIn("current_automatic_backup", plan["selected"])
        self.assertNotIn("wallet_first_service_execution", plan["selected"])
        self.assertNotIn("current_support", plan["selected"])

    def test_public_browser_excludes_service_execution(self):
        plan = self.plan(("M", "index.php"))
        self.assertIn("current_web_copy_parity", plan["selected"])
        self.assertIn("browser_feedback", plan["selected"])
        self.assertNotIn("wallet_first_service_execution", plan["selected"])
        # Current readiness uses the real public entrypoint as a source check;
        # a source dependency may legitimately select additional tests.
        self.assertTrue(plan["package"])

    def test_tool_only_uses_dependent_checks(self):
        plan = self.plan(("M", "tools/test_current_promotion_commerce.py"))
        self.assertIn("current_promotion_commerce", plan["selected"])
        self.assertNotIn("wallet_first_service_execution", plan["selected"])
        self.assertFalse(plan["package"] or plan["lint_files"])
        plan = self.plan(("M", "tools/telegram_e2e.py"))
        self.assertIn("telegram_e2e_driver", plan["selected"])
        self.assertFalse(plan["requires_mariadb"] or plan["requires_php"] or plan["package"])

    def test_fixture_dependents(self):
        plan = self.plan(("M", "tools/customer_route_fixture.py"))
        self.assertIn("current_wallet_promotions", plan["selected"])
        self.assertNotIn("wallet_first_service_execution", plan["selected"])
        self.assertFalse(plan["package"])
        plan = self.plan(("M", "tools/database_fixture.py"))
        self.assertIn("current_support", plan["selected"])
        self.assertIn("wallet_first_service_execution", plan["selected"])
        self.assertTrue(plan["requires_mariadb"])

    def test_multiple_changes_are_union(self):
        first = self.plan(("M", "src/Support/Tickets.php"))
        second = self.plan(("M", "src/Backup/Multipart.php"))
        both = self.plan(("M", "src/Support/Tickets.php"), ("M", "src/Backup/Multipart.php"))
        self.assertEqual(set(both["selected"]), set(first["selected"]) | set(second["selected"]))
        self.assertEqual(set(both["lint_files"]), set(first["lint_files"]) | set(second["lint_files"]))

    def test_fail_conservative(self):
        for changed in (("M", "database/current-schema.sql"), ("M", "config.php"),
                        ("M", ".github/workflows/ci.yml"), ("M", "tools/ci_impact.py"),
                        ("M", "src/Unknown.php"), ("D", "src/Support/Tickets.php"),
                        ("A", "src/Support/New.php"), ("M", "unknown.file")):
            with self.subTest(changed=changed):
                self.assertEqual(self.plan(changed)["mode"], "full")

    def test_roster_partition_and_runtime_ownership(self):
        names = {name for name, _, _ in self.roster}
        # Every shipped PHP file must either have meaningful scoped coverage
        # or an explicit conservative full fallback. No silent empty path.
        for path in self.runtime:
            plan = self.plan(("M", path))
            self.assertTrue(plan["selected"], path)
            self.assertEqual(set(plan["selected"]) | set(plan["skipped"]), names)
            self.assertFalse(set(plan["selected"]) & set(plan["skipped"]))
            self.assertTrue(plan["package"])

    def test_adaptive_partition_is_exact(self):
        full = self.plan(full=True)
        self.assertGreater(len(full["shards"]), 1)
        self.assertEqual(self.plan(("M", "README.md"))["shards"], [])
        self.assertEqual(len(self.plan(("M", "src/Support/Tickets.php"))["shards"]), 1)
        for plan in (full, self.plan(("M", "src/Support/Tickets.php")),
                     self.plan(("M", "tools/telegram_e2e.py"))):
            selected = [n for shard in plan["shards"] for n in shard["selected"]]
            lint = [n for shard in plan["shards"] for n in shard["lint_files"]]
            self.assertCountEqual(selected, plan["selected"])
            self.assertCountEqual(lint, plan["lint_files"])
            self.assertEqual(any(s["requires_php"] for s in plan["shards"]), plan["requires_php"])
            self.assertEqual(any(s["requires_mariadb"] for s in plan["shards"]), plan["requires_mariadb"])

    def test_aggregate_exact_reports_and_failures(self):
        # Explicit synthetic proof records for the aggregator itself.
        plan = self.plan(full=True)
        plan["head"] = "a" * 40
        tree = "b" * 40
        reports = []
        for shard in plan["shards"]:
            names = list(shard["selected"])
            if shard["lint_files"]:
                names.append("current_source_syntax")
            reports.append({"head": plan["head"], "tree": tree, "coverage": plan,
                            "shard": shard["id"], "status": "PASS",
                            "php_version_id": 80500 if shard["requires_php"] else None,
                            "elapsed_seconds": 1,
                            "checks": [{"name": name, "status": "PASS"} for name in names]})
        combined = ci_quick.aggregate_reports(plan, reports, tree)
        self.assertEqual(len(combined["checks"]), len(plan["selected"]) + 1)
        self.assertEqual(combined["status"], "PASS")
        for bad in (reports[:-1], reports + reports[:1]):
            with self.assertRaises(ValueError):
                ci_quick.aggregate_reports(plan, bad, tree)
        for field, value in (("head", "c" * 40), ("tree", "d" * 40),
                             ("status", "FAIL"), ("coverage", {}),
                             ("php_version_id", 80400), ("checks", [])):
            bad = copy.deepcopy(reports)
            bad[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                ci_quick.aggregate_reports(plan, bad, tree)
        bad = copy.deepcopy(reports)
        bad[0]["checks"][0]["status"] = "FAIL"
        with self.assertRaises(ValueError):
            ci_quick.aggregate_reports(plan, bad, tree)
        empty = self.plan(("M", "README.md"))
        self.assertEqual(ci_quick.aggregate_reports(empty, [], tree)["checks"], [])
        with self.assertRaises(ValueError):
            ci_quick.aggregate_reports(empty, reports, tree)


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps({"complete": True, "status": "PASS", "cases": result.testsRun}))
