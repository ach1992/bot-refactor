#!/usr/bin/env python3
"""Positive and negative controls for the current change-impact planner."""
import copy
import io
import json
import shutil
import zipfile
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ci_impact
import ci_content
import ci_previous
import ci_quick
import package_current
import service_matrix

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

    def test_license_distribution_and_corresponding_source(self):
        runtime = set(self.runtime)
        notices = set(package_current.NOTICE_FILES)
        self.assertTrue(runtime.isdisjoint(notices))
        self.assertTrue(all(path.endswith(".php") for path in runtime))
        expected = runtime | {"LICENSE", package_current.IDENTITY_MEMBER}
        self.assertEqual(set(package_current.package_members()), expected)
        zipped, metadata = package_current.build()
        self.assertEqual(set(metadata["files"]), expected)
        with zipfile.ZipFile(io.BytesIO(zipped)) as archive:
            self.assertEqual(set(archive.namelist()), expected)
            self.assertFalse(any(path.startswith("LICENSES/") or
                                 path == "THIRD-PARTY-NOTICES.md"
                                 for path in archive.namelist()))
            bundled = archive.read("LICENSE")
            self.assertTrue(bundled.startswith((ROOT / "LICENSE").read_bytes()))
            proof = metadata["files"]["LICENSE"]
            self.assertNotIn("git_blob_sha1", proof)
            self.assertEqual(proof["sha256"], package_current.sha256(bundled))
            self.assertEqual(proof["size"], len(bundled))
            self.assertEqual(proof["source_git_blobs"], {
                path: package_current.git("rev-parse", "HEAD:" + path).decode().strip()
                for path in notices})
            for path in notices:
                self.assertIn((ROOT / path).read_bytes(), bundled)
            for path in runtime:
                self.assertEqual(archive.read(path), (ROOT / path).read_bytes())
            self.assertEqual(archive.read(package_current.IDENTITY_MEMBER),
                package_current.runtime_identity(metadata["candidate"],metadata["tree"]))
            self.assertEqual(metadata["files"][package_current.IDENTITY_MEMBER],
                package_current.runtime_identity_record(metadata["candidate"],metadata["tree"]))
            # Prove the simple country check runs from the deployed package.
            with tempfile.TemporaryDirectory(prefix="achbot-phone-package-") as temp:
                archive.extractall(temp)
                result = subprocess.run(["php","-r",
                    'require $argv[1]."/src/Customers/PhoneIdentity.php"; '
                    'echo json_encode(achbotPhoneSatisfiesMode(achbotPhoneInternational("989121234567"),"iran_mobile"));',temp],
                    capture_output=True,text=True,check=True,timeout=15)
                self.assertTrue(json.loads(result.stdout))
        self.assertEqual((zipped,metadata),package_current.build())
        for path in notices:
            plan = self.plan(("M", path))
            self.assertEqual(plan["selected"], [])
            self.assertEqual(plan["lint_files"], [])
            self.assertTrue(plan["package"])
            self.assertFalse(plan["requires_php"] or plan["requires_mariadb"])
        for path in ("third_party/phpqrcode/VERSION",
                     "third_party/phpqrcode/lib/full/qrimage.php",
                     "third_party/phpqrcode/tools/merge.php"):
            plan = self.plan(("M", path))
            self.assertEqual(plan["selected"], ["ci_impact"])
            self.assertFalse(plan["package"] or plan["requires_mariadb"])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            shutil.copytree(ROOT / "third_party/phpqrcode", source)
            (source / "lib/merged").mkdir()
            subprocess.run(["php", str(source / "tools/merge.php")], check=True,
                           capture_output=True)
            self.assertEqual((source / "lib/merged/phpqrcode.php").read_bytes(),
                             (ROOT / "phpqrcode/phpqrcode.php").read_bytes())

    def test_service_section_ownership(self):
        variants=ci_impact.SERVICE_VARIANTS
        for path,sections in ci_impact.SERVICE_ROUTE_SECTIONS.items():
            plan=self.plan(("M",path))
            expected={name for name,(section,_) in variants.items() if section in sections}
            self.assertEqual(set(plan["selected"]) & set(variants),expected,path)
        shared=self.plan(("M","src/Services/Execution.php"))
        self.assertTrue(set(variants)<=set(shared["selected"]))
        changed_driver=self.plan(("M","tools/test_wallet_first_service_execution.py"))
        self.assertTrue(set(variants)<=set(changed_driver["selected"]))

    def test_service_section_proof(self):
        for name,(section,mode) in ci_impact.SERVICE_VARIANTS.items():
            modes=["strict","off"] if mode=="both" else [mode]
            if section in service_matrix.ROUTES:
                cases=list(service_matrix.case_names(section,modes))
            else:
                cases=(["actual_large_buy_all_names_bounded_durable_owner_channel_reports",
                        "terminal_service_continuations_and_partial_refund_exact_original_deduplication"] if section=="bulk"
                       else [m+"_"+case for m in modes for case in ci_quick.SERVICE_REQUIRED_CASES[section]])
            report={"complete":True,"section":section,"mysqli_modes":modes,"checks":cases,"cases":len(cases)}
            if section in ("matrix","matrix-buy-variants"):
                routes=service_matrix.ROUTES[section]
                report["retention_metrics"]=[{"kind":"abandoned_checkout","mode":m,"route":r,
                    "eligible_rows":1,"repeat_eligible":0,"saved_bytes":100} for m in modes for r in routes]
                with self.assertRaises(ValueError):
                    ci_quick.validate_proof(name,json.dumps({**report,"retention_metrics":report["retention_metrics"][:-1]}))
            self.assertEqual(ci_quick.validate_proof(name,json.dumps(report))["case_names"],cases)
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name,json.dumps({**report,"section":"wrong"}))
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name,json.dumps({**report,"checks":cases[:-1],"cases":len(cases)-1}))
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name,json.dumps({**report,"mysqli_modes":[]}))
    def test_matrix_coverage_without_redundant_mode_cross_product(self):
        modes=("strict","off")
        methods=service_matrix.METHODS
        all_modes_by_method={m:set() for m in methods}
        for section,routes in service_matrix.ROUTES.items():
            pairs=[]
            for mode in modes:
                selected=service_matrix.methods_for(section,modes,mode)
                self.assertIn(("wallet",None),selected)
                for method in selected:
                    all_modes_by_method[method].add(mode)
                    pairs.extend((method,route) for route in routes)
                self.assertEqual(service_matrix.methods_for(section,(mode,),mode),methods)
                self.assertEqual(len(service_matrix.case_names(section,(mode,))),len(methods)*len(routes))
            from collections import Counter
            self.assertEqual(Counter(pairs),Counter({
                (method,route):2 if method==("wallet",None) else 1
                for method in methods for route in routes}))
        self.assertTrue(all(v==set(modes) for v in all_modes_by_method.values()))

    def test_delete_section_ownership_and_evidence(self):
        variants=ci_impact.DELETE_VARIANTS
        cron=self.plan(("M","src/Notifications/Warnings.php"))
        self.assertEqual(set(cron["selected"]) - ci_impact.SOURCE_AUDITS,
                         {"delete_reconfirmation_cron"})
        for path in ("src/Subscription/AccountDeletion.php","tools/test_post_v9_delete_recovery.py"):
            self.assertTrue(set(variants)<=set(self.plan(("M",path))["selected"]))
        for name,section in variants.items():
            cases=list(ci_quick.DELETE_REQUIRED_CASES[section])
            report={"complete":True,"section":section,"checks":cases,"cases":len(cases)}
            self.assertEqual(ci_quick.validate_proof(name,json.dumps(report))["case_names"],cases)
            for invalid in ({**report,"section":"wrong"},
                            {**report,"checks":cases[:-1],"cases":len(cases)-1},
                            {**report,"checks":cases[:-1]+["unexpected"]}):
                with self.assertRaises(ValueError):
                    ci_quick.validate_proof(name,json.dumps(invalid))

    def test_cron_worker_ownership_not_stub_paths(self):
        for path, suite in (("settings/cronRunner.php","cron_runner"),
                            ("settings/CronExecution.php","cron_runner"),
                            ("src/Jobs/Checkpoint.php","broadcast_delivery"),
                            ("src/Notifications/Warnings.php","delete_reconfirmation_cron")):
            plan=self.plan(("M",path))
            expected={suite}
            if path=="settings/cronRunner.php":
                expected.update({"updater_foundation","updater_database"})
            elif path=="settings/CronExecution.php":
                expected.add("updater_database")
            self.assertEqual(set(plan["selected"]) - ci_impact.SOURCE_AUDITS,
                             expected,path)
        self.assertNotIn("cron_runner",self.plan(("M","src/Finance/AutomaticRenewal.php"))["selected"])
        for path in ("src/Updater/Gate.php","src/Updater/CronQualification.php"):
            self.assertIn("cron_runner",self.plan(("M",path))["selected"])


    def test_full_and_unknown_base(self):
        plan = self.plan(full=True)
        self.assertEqual(plan["mode"], "full")
        self.assertEqual(len(plan["selected"]), len(self.roster))
        self.assertTrue(plan["requires_mariadb"] and plan["package"])
        self.assertIsNone(ci_impact.changes("not-a-commit", "HEAD"))

    def test_docs_and_same_tree(self):
        for plan in (self.plan(), self.plan(("M", "README.md"), ("A", "docs/example.md"),
                                           ("M", "messages/README.md"), ("M", "tools/ACCEPTANCE.md"))):
            self.assertEqual(plan["mode"], "none")
            self.assertFalse(plan["requires_php"] or plan["requires_mariadb"] or plan["package"])
            self.assertEqual(plan["selected"], [])

    def test_python_ci_comment_equivalence(self):
        path = "tools/ci_quick.py"
        original = "#!/usr/bin/env python3\n# coding: utf-8\n# See docs/old-layout/CI-VALIDATION.md.\nvalue = 1\n"
        current = original.replace("docs/old-layout/", "docs/")
        cases = [
            (current, True),
            (original, False),
            (current.replace("value = 1", "value = 2"), False),
            (current.replace("value = 1", "value = 1 # comment"), False),
            (current.replace("# See", "# noqa: See"), False),
            (current.replace("# See", "# fmt: off See"), False),
            (current.replace("# See", "# type: ignore See"), False),
            (current.replace("# See", "# /// script"), False),
            (current.replace("\n", "\r\n"), False),
            (current.replace("utf-8", "latin-1"), False),
            (current.replace("python3", "python"), False),
            (current.replace("# See", "# See test_ci_impact.py"), False),
            (current.replace("# See", "    # See"), False),
            (current.replace("# See", "# See\n# Another"), False),
            (current.replace("value = 1", "value = ("), False),
        ]
        for after, equivalent in cases:
            with self.subTest(after=after):
                inert = ci_impact.python_comment_changes(
                    [("M", path)], lambda p: original, lambda p: after,
                    self.sources, same_mode=lambda p: True)
                self.assertEqual(inert, {path: "python_ci_comments"} if equivalent else {})
                plan = ci_impact.make_plan(roster=self.roster, native=self.native,
                    runtime=self.runtime, changed=[("M", path)], sources=self.sources,
                    dependencies=self.dependencies, inert=inert)
                self.assertEqual(plan["mode"], "none" if equivalent else "full")
                self.assertEqual(plan["package"], not equivalent)
        for status, file, same_mode in (("A",path,True), ("D",path,True),
                ("M",path,False)):
            self.assertEqual(ci_impact.python_comment_changes(
                [(status,file)],lambda p: original,lambda p: current,
                self.sources,same_mode=lambda p: same_mode),{})
        self.assertFalse(ci_impact.python_comment_equivalent(
            'x = """\n# literal\n"""\n', 'x = """\n# changed\n"""\n', self.sources))
        self.assertFalse(ci_impact.python_comment_equivalent(
            "x = 1\n\n# first\n", "x = 1\n\n# pragma: no cover\n", self.sources))
        self.assertTrue(ci_impact.same_regular_git_mode("HEAD","HEAD",path))
        self.assertFalse(ci_impact.same_regular_git_mode("HEAD","HEAD","tools/nonexistent.py"))
        # In a mixed change the real runtime owner must still be selected.
        mixed = ci_impact.make_plan(roster=self.roster,native=self.native,
            runtime=self.runtime,changed=[("M",path),("M","src/Support/Tickets.php")],
            sources=self.sources,dependencies=self.dependencies,
            inert={path:"python_ci_comments"})
        self.assertEqual(mixed["selected"],self.plan(("M","src/Support/Tickets.php"))["selected"])
        self.assertTrue(mixed["package"])

    def test_test_fixture_python_comments(self):
        path = "tools/test_current_referral_settings.py"
        original = "#!/usr/bin/env python3\n# coding: utf-8\nvalue = 1\n# Existing note\nresult = value\n"
        for after in (original.replace("Existing note","Updated note"),
                      original.replace("# Existing note\n",""),
                      original.replace("result = value","# Another ordinary note\nresult = value"),
                      original.replace("result = value","result = value # Ordinary note")):
            inert = ci_impact.python_comment_changes(
                [("M",path)], lambda p: original, lambda p: after,
                self.sources,same_mode=lambda p: True)
            self.assertEqual(inert,{path:"python_comments"})
            result=ci_impact.make_plan(roster=self.roster,native=self.native,
                runtime=self.runtime,changed=[("M",path)],sources=self.sources,
                dependencies=self.dependencies,inert=inert)
            self.assertEqual(result["mode"],"none")
            self.assertFalse(result["package"] or result["requires_php"] or result["requires_mariadb"])
        for after in (original.replace("value = 1","value = 2"),
                      original.replace("# Existing note","# type: ignore"),
                      original.replace("# Existing note","# noqa: F841"),
                      original.replace("# Existing note","# See source_fixture.py"),
                      original.replace("utf-8","latin-1"),
                      original.replace("result = value","result = (")):
            self.assertEqual(ci_impact.python_comment_changes(
                [("M",path)],lambda p: original,lambda p: after,
                self.sources,same_mode=lambda p: True),{})
        self.assertFalse(ci_impact.python_comment_equivalent(
            'x = """\n# literal\n"""\n', 'x = """\n# changed\n"""\n',
            self.sources,preserve_positions=False))
        self.assertEqual(self.plan(("M",path))["selected"],["current_referral_settings"])
        mixed=ci_impact.make_plan(roster=self.roster,native=self.native,
            runtime=self.runtime,changed=[("M",path),("M","src/Support/Tickets.php")],
            sources=self.sources,dependencies=self.dependencies,inert={path:"python_comments"})
        self.assertEqual(mixed["selected"],self.plan(("M","src/Support/Tickets.php"))["selected"])

    def test_extracted_fixture_exact_source_and_missing_functions(self):
        from source_fixture import write_extracted_driver
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"tools").mkdir()
            (root/"tools/source_scan.php").write_bytes((ROOT/"tools/source_scan.php").read_bytes())
            (root/"src").mkdir()
            origin=root/"src/probe.php"
            body="<?php\nfunction example() { return 'one'; }\n"
            origin.write_text(body)
            driver=root/"driver.php"
            script=("<?php $root=$argv[1]; require_once $root.'/tools/source_scan.php';"
                    "echo achbotExtractFunction($root.'/src/probe.php','example');")
            def compiled():
                write_extracted_driver(driver,script,root,{"src/probe.php":["example"]})
                direct=subprocess.check_output(["php","-r",
                    "require $argv[1].'/tools/source_scan.php';echo achbotExtractFunction($argv[1].'/src/probe.php','example');",
                    str(root)])
                return subprocess.check_output(["php",str(driver),str(root)]),direct
            first, direct=compiled()
            self.assertEqual(first,direct)
            self.assertIn(b"'one'",first)
            origin.write_text(body.replace("'one'","'two'"))
            second,direct=compiled()
            self.assertEqual(second,direct)
            self.assertNotEqual(first,second)
            with self.assertRaises(RuntimeError):
                write_extracted_driver(driver,script,root,{"src/probe.php":["missing"]})
            bad=script.replace("'example'","'missing'")
            write_extracted_driver(driver,bad,root,{"src/probe.php":["example"]})
            failed=subprocess.run(["php",str(driver),str(root)],capture_output=True)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn(b"Unknown route fixture function",failed.stderr)

    def test_previous_validator_comment_identity(self):
        # Exercise the actual Git blobs/modes, not a mocked equality verdict.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", tmp, *args], stderr=subprocess.DEVNULL, text=True).strip()
            git("init", "-q")
            git("config", "user.name", "CI fixture")
            git("config", "user.email", "ci-fixture@example.invalid")
            tool = root / "tools/ci_quick.py"
            tool.parent.mkdir()
            workflow = root / ci_previous.WORKFLOW
            workflow.parent.mkdir(parents=True)
            workflow.write_text("name: fixture\n")
            original = "#!/usr/bin/env python3\n# coding: utf-8\n# See docs/old-layout/CI-VALIDATION.md.\nvalue = 1\n"
            tool.write_text(original)
            def commit(message):
                git("add", "-A")
                git("commit", "-qm", message)
                return git("rev-parse", "HEAD")
            base = commit("base")
            tool.write_text(original.replace("docs/old-layout/", "docs/"))
            comment = commit("ordinary comment")
            with patch.object(ci_impact, "ROOT", root), patch.object(ci_previous, "ROOT", root):
                self.assertTrue(ci_previous.same_validator(base, comment))
                self.assertTrue(ci_previous.same_validator(comment, comment))
                git("update-index", "--chmod=+x", "tools/ci_quick.py")
                git("commit", "-qm", "mode change")
                mode = git("rev-parse", "HEAD")
                self.assertFalse(ci_previous.same_validator(base, mode))
                tool.chmod(0o644)
                tool.write_text(tool.read_text().replace("value = 1", "value = 2"))
                changed = commit("behavior change")
                self.assertFalse(ci_previous.same_validator(base, changed))
                tool.write_text(original)
                workflow.write_text("name: changed\n")
                changed_workflow = commit("workflow change")
                self.assertFalse(ci_previous.same_validator(base, changed_workflow))

    def test_support_is_not_commerce(self):
        plan = self.plan(("M", "src/Support/Tickets.php"))
        self.assertEqual(plan["mode"], "affected")
        self.assertIn("current_support", plan["selected"])
        self.assertFalse(set(ci_impact.SERVICE_VARIANTS) & set(plan["selected"]))
        self.assertNotIn("wallet_first_manual", plan["selected"])
        self.assertNotIn("current_automatic_backup", plan["selected"])
        self.assertEqual(plan["lint_files"], ["src/Support/Tickets.php"])
        self.assertTrue(plan["requires_mariadb"] and plan["package"])

    def test_backup_is_not_commerce(self):
        plan = self.plan(("M", "src/Backup/Multipart.php"))
        self.assertIn("current_automatic_backup", plan["selected"])
        self.assertIn("backup_http_privacy", plan["selected"])
        self.assertFalse(set(ci_impact.SERVICE_VARIANTS) & set(plan["selected"]))
        self.assertNotIn("current_support", plan["selected"])

    def test_lightweight_security_scope_and_proof(self):
        for file, name in (
            ("tools/test_next_bootstrap_privacy.py", "bootstrap_privacy"),
            ("tools/test_post_v9_webhook_config.py", "webhook_config"),
            ("tools/test_backup_hotfix_http.py", "backup_http_privacy"),
        ):
            plan = self.plan(("M", file))
            self.assertEqual(plan["selected"], [name])
            self.assertTrue(plan["requires_php"])
            self.assertFalse(plan["requires_mariadb"] or plan["package"])
        self.assertIn("bootstrap_privacy", self.plan(("M","settings/jdf.php"))["selected"])
        for name in ("bootstrap_privacy", "backup_http_privacy", "webhook_config"):
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name, '{"complete":true,"cases":1}')

    def test_public_browser_excludes_service_execution(self):
        plan = self.plan(("M", "index.php"))
        self.assertIn("current_web_copy_parity", plan["selected"])
        self.assertIn("browser_feedback", plan["selected"])
        self.assertFalse(set(ci_impact.SERVICE_VARIANTS) & set(plan["selected"]))
        # Current readiness uses the real public entrypoint as a source check;
        # a source dependency may legitimately select additional tests.
        self.assertTrue(plan["package"])

    def test_tool_only_uses_dependent_checks(self):
        plan = self.plan(("M", "tools/test_current_promotion_commerce.py"))
        self.assertIn("current_promotion_commerce", plan["selected"])
        self.assertFalse(set(ci_impact.SERVICE_VARIANTS) & set(plan["selected"]))
        self.assertFalse(plan["package"] or plan["lint_files"])
        plan = self.plan(("M", "tools/telegram_e2e.py"))
        self.assertIn("telegram_e2e_driver", plan["selected"])
        self.assertFalse(plan["requires_mariadb"] or plan["requires_php"] or plan["package"])

    def test_opt_in_tools_and_glob_scenario_ownership(self):
        for path in ci_impact.OPTIONAL_TOOLS:
            plan=self.plan(("M",path))
            self.assertFalse(plan["selected"] or plan["package"] or plan["requires_mariadb"],path)
        for status in ("A","M","D"):
            plan=self.plan((status,"tools/fixtures/telegram_e2e_wallet_input_recovery.json"))
            self.assertEqual(plan["selected"],["telegram_e2e_driver"])
            self.assertFalse(plan["package"] or plan["requires_mariadb"] or plan["requires_php"])
        self.assertEqual(self.plan(("M","tools/telegram_e2e_requirements.txt"))["selected"],
                         ["telegram_e2e_driver"])
        self.assertEqual(self.plan(("M","tools/unknown_optional.py"))["mode"],"full")
        self.assertEqual(self.plan(("M","tools/service_matrix.py"))["mode"],"full")

    def test_shared_route_driver_is_not_a_scenario_dependency(self):
        self.assertEqual(set(self.plan(("M","tools/test_current_customer_routes.py"))["selected"]),
                         set(ci_impact.CUSTOMER_VARIANTS))
        self.assertEqual(set(self.plan(("M","tools/customer_route_driver.py"))["selected"]),
                         set(ci_impact.CUSTOMER_VARIANTS) | {"current_promotion_commerce",
                          "current_wallet_promotions","manual_checkout_conversation","payment_ux","current_channel_exemption","gateway_admin","gateway_rules","payment_policy","broadcast_composer","broadcast_delivery","broadcast_automation"})
        self.assertIn("current_customer_routes", self.plan(("M","src/Telegram/UserProfile.php"))["selected"])
        self.assertEqual(self.plan(("M","tools/web_login_fixture.js"))["selected"],["current_web_copy_parity"])

    def test_phone_assurance_semantic_ownership(self):
        for path in ("src/Customers/PhoneIdentity.php",):
            plan = self.plan(("M", path))
            self.assertEqual(plan["mode"], "affected", path)
            self.assertIn("phone_assurance", plan["selected"], path)
            self.assertTrue(plan["requires_php"] and plan["package"], path)
        for path in ("src/Finance/PaymentPolicyAdmin.php", "src/Finance/PhoneCheckout.php"):
            plan = self.plan(("M", path))
            self.assertEqual(plan["mode"], "affected", path)
            self.assertNotIn("phone_assurance", plan["selected"], path)

    def test_actual_shared_route_operation_owners(self):
        for path, expected in (
            ("src/Finance/PromotionReports.php", {"current_promotion_commerce","current_wallet_promotions"}),
            ("src/Finance/Routes/PromotionAdministration.php", {"current_promotion_commerce","current_wallet_promotions"}),
            ("src/Finance/PromotionGuidedEditor.php", {"current_promotion_commerce","current_wallet_promotions","current_customer_routes","gateway_admin"}),
            ("src/Finance/PromotionEditor.php", {"current_promotion_commerce","current_wallet_promotions"}),
            ("src/Finance/PromotionDrafts.php", {"current_promotion_commerce","current_wallet_promotions"}),
            ("src/Finance/PromotionAdministration.php", {"current_promotion_commerce","current_wallet_promotions"}),
            ("src/Finance/Routes/ManualCheckout.php", {"current_customer_routes","current_wallet_promotions","manual_checkout_conversation","payment_ux"}),
            ("src/Finance/Routes/PrePayment.php", {"current_customer_routes","current_wallet_promotions","manual_checkout_conversation","payment_ux"}),
            ("src/Services/Resolution.php", {"current_customer_routes","current_promotion_commerce"}),
            ("src/Finance/FollowupOutbox.php", {"current_wallet_promotions","manual_checkout_conversation"}),
            ("src/Finance/DeliveryRetention.php", {"storage_maintenance","current_promotion_commerce","wallet_first_manual","service_execution_reports","nonpaid_trial_bulk"}),
            ("src/Services/PlanRetention.php", {"storage_maintenance","service_execution_plan_recovery"}),
            ("src/Finance/FollowupRetention.php", {"storage_maintenance","wallet_first_manual","wallet_first_hosted","current_wallet_promotions","operational_report_outbox"}),
            ("src/Finance/ApiPayments.php", {"manual_checkout_conversation"}),
        ):
            selected=set(self.plan(("M",path))["selected"])
            self.assertTrue(expected <= selected, (path,expected-selected))
        for path in ("src/Finance/PromotionReports.php","src/Finance/Routes/PromotionAdministration.php"):
            selected=set(self.plan(("M",path))["selected"])
            self.assertFalse({"manual_checkout_conversation","payment_ux"} & selected)
        selected=set(self.plan(("M","src/Support/Routes.php"))["selected"])
        self.assertIn("customer_route_content",selected)
        self.assertNotIn("current_customer_routes",selected)
        self.assertNotIn("current_wallet_promotions",selected)
        self.assertNotIn("current_promotion_commerce",selected)

    def test_retention_leaf_and_shared_policy_ownership(self):
        services=set(ci_impact.SERVICE_VARIANTS)
        for path,sections in (
            ("src/Finance/DraftRetention.php",{"matrix","matrix-buy-variants"}),
            ("src/Services/PlanRetention.php",{"plan-recovery"}),
        ):
            selected=set(self.plan(("M",path))["selected"])
            self.assertEqual(selected & services,
                {n for n,(section,_) in ci_impact.SERVICE_VARIANTS.items() if section in sections})
            self.assertIn("storage_maintenance",selected)
        selected=set(self.plan(("M","src/Services/PlanRetention.php"))["selected"])
        self.assertEqual(selected-ci_impact.SOURCE_AUDITS,{
            "storage_maintenance","service_execution_plan_recovery","native_import_alias_duplicate"})
        selected=set(self.plan(("M","src/Broadcast/ActionRetention.php"))["selected"])
        self.assertEqual(selected-ci_impact.SOURCE_AUDITS,{
            "storage_maintenance","broadcast_history_cleanup","broadcast_delivery"})
        owners={"storage_maintenance","wallet_first_fresh_schema","wallet_first_manual",
                "wallet_first_hosted","current_wallet_promotions","broadcast_delivery",
                "broadcast_automation","operational_report_outbox","agency_current",
                "native_import_alias_duplicate","nonpaid_trial_bulk"}
        for path in ("src/Storage/Policy.php","src/Storage/DomainLease.php"):
            self.assertTrue(owners<=set(self.plan(("M",path))["selected"]))

    def test_exact_leaf_and_packaging_ownership(self):
        for path, owners in (
            ("src/Finance/Routes/WalletTransfer.php", {"wallet_transfer","current_wallet_promotions","telegram_html_composed_notices"}),
            ("src/Finance/Routes/AdminWallet.php", {"admin_wallet","current_referral_settings","telegram_html_wallet_reports"}),
            ("src/Finance/GatewayRuleAdmin.php", {"gateway_admin","payment_api_admin","payment_ux","current_database_isolation"}),
            ("src/Plans/Administration.php", {"customer_route_catalogue_admin","current_referral_settings","management_menu_context","telegram_html_plan_prompts"}),
        ):
            selected=set(self.plan(("M",path))["selected"])-ci_impact.SOURCE_AUDITS
            self.assertTrue(owners<=selected,(path,owners-selected))
            self.assertFalse(set(ci_impact.SERVICE_VARIANTS)&selected,path)
            self.assertNotIn("current_customer_routes",selected,path)
        plan=self.plan(("M","tools/package_current.py"))
        self.assertEqual(set(plan["selected"]),{"ci_impact","installed_runtime_verification","current_payment_readiness"})
        self.assertTrue(plan["package"])

    def test_gateway_section_ownership_and_inventory(self):
        names = set(ci_impact.GATEWAY_VARIANTS)
        self.assertEqual(set(self.plan(("M", "src/Finance/GatewayRuleAdmin.php"))["selected"]) & names,
                         {"gateway_admin"})
        self.assertEqual(set(self.plan(("M", "tools/legacy_payment_policy_parser.php"))["selected"]) & names,
                         names)
        self.assertEqual(set(self.plan(("M", "tools/test_post_v9_gateway_rules.py"))["selected"]) & names,
                         names)
        self.assertEqual(set(self.plan(("M", "src/Broadcast/AdvertisingReports.php"))["selected"]) &
                         set(ci_impact.SERVICE_VARIANTS), {"service_execution_reports"})
        inventory = ci_quick.suite_inventory()
        self.assertEqual([row["name"] for row in inventory], [n for n,_,_ in self.roster])
        for row in inventory:
            name = row["name"]
            self.assertEqual(row["requires_mariadb"], name in self.native | ci_impact.OTHER_DB)
            self.assertEqual(row["requires_php"], name not in ci_impact.NO_PHP)
            self.assertEqual(row["requires_history"], name in ci_impact.HISTORY_SUITES)
        for name, section in ci_impact.GATEWAY_VARIANTS.items():
            cases = list(ci_quick.REQUIRED_SCENARIOS[name])
            report = {"complete": True, "section": section, "cases": len(cases),
                      "scenarios": cases, "source_real": True, "owned_original_mariadb": True,
                      "php_runtime": True, "payment_effects": 0, "telegram_calls": 0, "provider_effects": 0}
            ci_quick.validate_proof(name, json.dumps(report))
            for invalid in (dict(report, section="wrong"), dict(report, payment_effects=1),
                            dict(report, scenarios=cases[:-1]), dict(report, cases=0)):
                with self.assertRaises(ValueError):
                    ci_quick.validate_proof(name, json.dumps(invalid))

    def test_customer_section_proof(self):
        for name,section in ci_impact.CUSTOMER_VARIANTS.items():
            cases=list(ci_quick.REQUIRED_SCENARIOS[name])
            report={"complete":True,"status":"PASS","section":section,"scenarios":cases,"cases":len(cases)}
            ci_quick.validate_proof(name,json.dumps(report))
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name,json.dumps(dict(report,section="wrong")))
            with self.assertRaises(ValueError):
                ci_quick.validate_proof(name,json.dumps(dict(report,scenarios=cases[:-1],cases=len(cases)-1)))

    def test_fixture_dependents(self):
        plan = self.plan(("M", "tools/customer_route_fixture.py"))
        self.assertIn("current_wallet_promotions", plan["selected"])
        self.assertFalse(set(ci_impact.SERVICE_VARIANTS) & set(plan["selected"]))
        self.assertFalse(plan["package"])
        plan = self.plan(("M", "tools/database_fixture.py"))
        self.assertIn("current_support", plan["selected"])
        self.assertTrue(set(ci_impact.SERVICE_VARIANTS) <= set(plan["selected"]))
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

    def test_timing_only_and_history_dependencies(self):
        plan = self.plan(("M",ci_impact.TIMING_DATA))
        self.assertEqual(plan["selected"], ["ci_impact"])
        self.assertFalse(plan["requires_mariadb"] or plan["package"])
        # These two suites read the released schema and seed through
        # direct/transitive fixtures. A shallow shard cannot run them.
        for path, suite in (("tools/test_campaign_stages.py", "broadcast_automation"),
                            ("tools/test_renewal_consent.py", "renewal_consent")):
            affected = self.plan(("M", path))
            owners = [shard for shard in affected["shards"] if suite in shard["selected"]]
            self.assertEqual(len(owners), 1, (path, suite))
            self.assertTrue(owners[0]["requires_history"], (path, suite))
        full = self.plan(full=True)
        self.assertGreaterEqual(sum(s["requires_history"] for s in full["shards"]), 1)
        for shard in full["shards"]:
            self.assertEqual(shard["requires_history"],
                             bool(ci_impact.HISTORY_SUITES & set(shard["selected"])))
        for raw in ('[]','{"ci_impact":0}','{"ci_impact":true}'):
            with self.assertRaises(ValueError):
                ci_impact.timing_hints(raw)

    def test_package_obligation_survives_without_duplicate_build(self):
        original = {"package_on_integration":True,"kind":"previous_pr_ancestor"}
        plan = self.plan(("M","README.md"))
        ci_quick.apply_package_obligation(plan,original)
        self.assertFalse(plan["package"])
        self.assertTrue(plan["package_on_integration"])
        next_plan=self.plan(("M", "docs/example.md"))
        ci_quick.apply_package_obligation(next_plan,{"kind":"previous_pr_ancestor",
            "package_on_integration":plan["package_on_integration"]})
        self.assertFalse(next_plan["package"])
        self.assertTrue(next_plan["package_on_integration"])
        merged=self.plan()
        ci_quick.apply_package_obligation(merged,{"kind":"merged_identical_tree",
            "package_on_integration":next_plan["package_on_integration"]})
        self.assertTrue(merged["package"])
        self.assertFalse(merged["selected"])
        docs=self.plan(("M","README.md"))
        ci_quick.apply_package_obligation(docs,{"kind":"merged_identical_tree",
            "package_on_integration":False})
        self.assertFalse(docs["package"])

    def test_explicit_failure_cannot_be_affirmative_proof(self):
        for false_flag in ({"complete":False},{"pass":False},
                           {"status":"FAIL"},{"result":"ERROR"}):
            with self.assertRaises(ValueError):
                ci_quick.validate_proof("ci_impact",json.dumps(
                    {"complete":True,"pass":True,"status":"PASS",**false_flag}))
        self.assertEqual(ci_quick.validate_proof("ci_impact",
            '{"complete":true,"cases":1}'),{"cases":1})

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


    def test_content_classification(self):
        path = "messages/fa/user.php"
        original = "<?php return ['legacy_buttons'=>['cancel'=>'Cancel','next'=>'Next'], 'test'=>['m'=>['text'=>'<b>{amount}</b> old','parameters'=>['amount']]]];"
        def plan(after, file=path, before=original):
            inert, copy_keys, presentation = ci_content.classify(
                [("M", file)], lambda p: before, lambda p: after, {file})
            return ci_impact.make_plan(roster=self.roster,native=self.native,
                runtime=self.runtime,changed=[("M",file)],sources=self.sources,
                dependencies=self.dependencies,inert=inert,copy=copy_keys,
                input_labels=ci_content.input_keys({}),presentation=presentation)
        for after in (original.replace("Next","ادامه"), original.replace("Next","API [v2] *"), original.replace(" old"," new"),
                      original.replace("return","/* comment */ return")):
            result=plan(after)
            self.assertEqual(result["selected"],[])
            self.assertTrue(result["package"])
            self.assertFalse(result["requires_php"] or result["requires_mariadb"])
        for after in (original.replace("{amount}","{price}"),
                      original.replace("<b>","<i>"),
                      original.replace("'next'=>'Next'","'next'=>'Next','new'=>'New'"),
                      original.replace("'next'=>'Next'","'next'=>strtoupper('Next')"),
                      original.replace("'next'=>'Next'","'next'=>'Next','next'=>'Other'")):
            self.assertEqual(plan(after)["mode"],"full")
        marker=original.replace(" old"," PRICE-TOMAN")
        self.assertEqual(plan(marker)["mode"],"full")
        command=plan(original.replace("Cancel","انصراف"))
        self.assertEqual(command["mode"],"affected")
        self.assertEqual(set(command["selected"]),ci_impact.BEHAVIORAL_CATALOG_SUITES["legacy_buttons.cancel"])
        self.assertNotIn("service_execution_core_strict",command["selected"])
        self.assertIn("test.new_command",ci_content.input_keys({
            "example.php":"<?php if ($input === achbotMessage('test.new_command')) {}"}))
        before="<?php function f(){return 12;}"
        self.assertEqual(plan(before.replace("return","// comment\nreturn"),"bot.php",before)["selected"],[])
        self.assertEqual(plan(before.replace("12","13"),"bot.php",before)["mode"],"full")
        scoped=plan(before.replace("12","13"),"src/Support/Tickets.php",before)
        self.assertIn("current_support",scoped["selected"])
        self.assertNotIn("current_copy_ownership",scoped["selected"])
        display=plan("<?php sendMessage(achbotMessage('test.new'),null,'HTML');",
                     "src/Support/Tickets.php",before)
        self.assertIn("current_copy_ownership",display["selected"])

    def test_php_fixture_comment_boundaries_are_not_inert(self):
        path = "botRuntime.php"
        marker = "// Final ordinary-editor cancellation"
        original = (ROOT / path).read_text()
        self.assertIn(marker, self.sources["tools/customer_route_driver.py"])
        # Unanchored literal boundaries have the same lexical-context
        # requirement. Wrapping the actual comment leaves a stray closing
        # delimiter in a fixture starting at the original marker.
        line = next(line for line in original.splitlines() if line.startswith(marker))
        for name, changed in (
                ("rename", original.replace(marker, "// Ordinary editor cancellation", 1)),
                ("wrap", original.replace(line, "/*\n"+line+"\n*/", 1))):
            with self.subTest(change=name):
                inert, copy, presentation = ci_content.classify(
                    [("M", path)], lambda _: original, lambda _: changed, {path},
                    fixture_sources=self.sources)
                self.assertNotIn(path, inert)
                self.assertFalse(copy)
                result = ci_impact.make_plan(roster=self.roster, native=self.native,
                    runtime=self.runtime, changed=[("M",path)], sources=self.sources,
                    dependencies=self.dependencies, inert=inert, copy=copy,
                    presentation=presentation)
                self.assertIn("current_referral_settings", result["selected"])
                self.assertIn("current_customer_routes", result["selected"])
        # Unreferenced explanatory text and an edit preserving the boundary
        # are still inert, with no product-suite execution.
        for changed in (original.replace(marker, marker+" note", 1),
                        original.replace("<?php", "<?php\n// Ordinary explanatory note", 1)):
            inert, _, _ = ci_content.classify([("M",path)],
                lambda _:original, lambda _:changed,{path},fixture_sources=self.sources)
            self.assertEqual(inert, {path:"php_trivia"})

    def test_moderation_fixture_newline_boundary(self):
        path = "config.php"
        original = (ROOT / path).read_text()
        marker = "\n//---"
        self.assertIn(r"\n//---", self.sources["tools/direct_gift_fixture.py"])
        self.assertIn(marker, ci_content.fixture_markers({
            "tools/direct_gift_fixture.py": self.sources["tools/direct_gift_fixture.py"]}))
        self.assertEqual(original.count(marker), 1)
        start = original.index("function handleToggleCallbacks(")
        end = original.index(marker, start)
        self.assertGreater(end, start)
        # Renaming/removal and moving the comment away from its required
        # raw newline invalidate the actual extraction, even if PHP tokens
        # and the code-relative comment position have not changed.
        for replacement in ("\n// Ordinary moderation note", "\n", "\n    //---", " //---"):
            changed = original.replace(marker, replacement, 1)
            self.assertNotIn(marker, changed[start:])
            with self.subTest(replacement=replacement):
                inert, copy, presentation = ci_content.classify(
                    [("M",path)], lambda _:original, lambda _:changed, {path},
                    fixture_sources=self.sources)
                self.assertNotIn(path, inert)
                self.assertFalse(copy)
                plan = ci_impact.make_plan(roster=self.roster, native=self.native,
                    runtime=self.runtime, changed=[("M",path)], sources=self.sources,
                    dependencies=self.dependencies, inert=inert, copy=copy,
                    presentation=presentation)
                self.assertTrue({"direct_gift_native","scheduled_gift_native"} <= set(plan["selected"]))
        # The exact literal and executable-token position can survive while
        # the lexical context changes. The real slice then ends inside an
        # unterminated comment, despite the full PHP file remaining valid.
        wrapped = original.replace(marker, "\n/*"+marker+"\n*/", 1)
        self.assertEqual(wrapped.count(marker), 1)
        for source, fragment_valid in ((original, True), (wrapped, False)):
            fragment = "<?php\n" + source[start:source.index(marker, start)]
            self.assertEqual(subprocess.run(["php", "-l"], input=source,
                text=True, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(["php", "-l"], input=fragment,
                text=True, capture_output=True).returncode == 0, fragment_valid)
        inert, copy, presentation = ci_content.classify(
            [("M",path)], lambda _:original, lambda _:wrapped, {path},
            fixture_sources=self.sources)
        self.assertNotIn(path, inert)
        self.assertFalse(copy)
        plan = ci_impact.make_plan(roster=self.roster, native=self.native,
            runtime=self.runtime, changed=[("M",path)], sources=self.sources,
            dependencies=self.dependencies, inert=inert, copy=copy,
            presentation=presentation)
        self.assertTrue({"direct_gift_native","scheduled_gift_native"} <= set(plan["selected"]))
        # Same boundary at the same code position, ordinary prose/blank-line
        # edits elsewhere and edits after the matched prefix remain inert.
        for changed in (original.replace(marker, "\n"+marker, 1),
                        # Build the unconsumed comment without declaring a
                        # new literal boundary in the tracked fixture source.
                        original.replace(marker, "\n/"+"* Ordinary note */"+marker, 1),
                        original.replace(marker, marker+" explanatory note", 1),
                        original.replace("<?php", "<?php\n// Ordinary explanatory note", 1)):
            self.assertIn(marker, changed)
            inert, _, _ = ci_content.classify([("M",path)], lambda _:original,
                lambda _:changed, {path}, fixture_sources=self.sources)
            self.assertEqual(inert, {path:"php_trivia"})

    def test_current_config_section_catalog_relationship(self):
        path="messages/fa/user.php"
        source=(ROOT/path).read_text()
        _,entries=ci_content.catalog(ci_content.tokenize({path:source})[path])
        section=entries["subscription.presentation.config_message.text.2953f9a4ad"][0]
        template=entries["legacy_messages.config_details_message"][0]
        caption=next(line for line in section.splitlines() if line.strip() and line!="CONNECT-LINK")
        edited=caption+" fixture copy"
        def literal(value):
            return "'" + value.replace(chr(92), chr(92)*2).replace("'", chr(92)+"'") + "'"
        def fixture(main, removable):
            return ("<?php return ['legacy_messages'=>['config_details_message'=>"
                + literal(main) + "],'subscription'=>['presentation.config_message.text.2953f9a4ad'=>"
                + literal(removable) + "]];")
        source=fixture(template,section)
        for after in (fixture(template.replace(caption,edited,1),section),
                      fixture(template,section.replace(caption,edited,1)),
                      fixture(template.replace(caption,edited,1),section.replace(caption,edited,1))):
            inert,copy_keys,presentation=ci_content.classify([("M",path)],
                lambda _:source,lambda _:after,{path})
            result=ci_impact.make_plan(roster=self.roster,native=self.native,
                runtime=self.runtime,changed=[("M",path)],sources=self.sources,
                dependencies=self.dependencies,inert=inert,copy=copy_keys,
                input_labels=ci_content.input_keys({}),presentation=presentation)
            self.assertEqual(result["mode"],"affected")
            self.assertEqual(set(result["selected"]),
                ci_impact.BEHAVIORAL_CATALOG_SUITES["legacy_messages.config_details_message"])
            self.assertTrue(result["package"])
        self.assertIn("gateway_admin",ci_impact.BEHAVIORAL_CATALOG_SUITES["legacy_buttons.cancel"])
        self.assertNotIn("gateway_rules",ci_impact.BEHAVIORAL_CATALOG_SUITES["legacy_buttons.cancel"])

    def test_actual_catalog_parser_agrees_with_php(self):
        from catalog_fixture import catalog
        loaded={}
        for path in ci_content.CATALOGS:
            source=(ROOT/path).read_text()
            tokens=ci_content.tokenize({path:source})[path]
            _,entries=ci_content.catalog(tokens)
            for key,(value,params) in entries.items():
                self.assertNotIn(key,loaded)
                loaded[key]=value if params is None else {"text":value,"parameters":params}
        actual={topic+"."+key:value for topic,entries in catalog().items() for key,value in entries.items()}
        self.assertEqual(loaded,actual)

    def test_previous_validation_receipt(self):
        old,new,base,tree=("a"*40,"b"*40,"c"*40,"d"*40)
        repo={"id":12}
        pr={"number":9,"base":{"ref":"main","sha":base,"repo":repo},
            "head":{"ref":"topic","sha":new,"repo":repo}}
        past_pr=copy.deepcopy(pr);past_pr["head"]["sha"]=old
        past_run={"id":21,"run_attempt":1,"workflow_id":8,"path":ci_previous.WORKFLOW,
                  "event":"pull_request","head_sha":old,"repository":repo,
                  "head_repository":repo,"status":"completed","conclusion":"success",
                  "pull_requests":[past_pr]}
        current_run={**past_run,"head_sha":new,"id":22,"status":"in_progress","conclusion":None}
        job={"name":ci_previous.REQUIRED_JOB,"head_sha":old,"run_id":21,"run_attempt":1,
             "status":"completed","conclusion":"success"}
        report={"head":old,"tree":tree,"status":"PASS","coverage":{
                "schema":2,"base":base,"head":old,"tree":tree,"mode":"affected",
                "selected":["current_support"],"skipped":["current_automatic_backup"],
                "lint_files":[],"package":True,"previous":None},
                "checks":[{"name":"current_support","status":"PASS"}]}
        responses={
            "actions/workflows/8/runs?event=pull_request&status=success&per_page=100&branch=topic":{"workflow_runs":[past_run]},
            "actions/workflows/8/runs?event=pull_request&status=success&per_page=100&head_sha="+old:{"workflow_runs":[past_run]},
            "actions/runs/21":past_run,
            "actions/runs/21/attempts/1/jobs?per_page=100":{"total_count":1,"jobs":[job]},
            "actions/runs/21/artifacts?per_page=100":{"artifacts":[{"id":31,"name":"achbot-current-"+old,"expired":False}]},
            "commits/"+new+"/pulls?per_page=100":[{**past_pr,"merged_at":"2026-12-01T00:00:00Z","merge_commit_sha":new}],
        }
        def find(**overrides):
            arguments=dict(event_name="pull_request",event={"repository":repo,"pull_request":pr},
                current_run=current_run,api=lambda key:responses[key],read_artifact=lambda _:report,
                current_head=new,base=base,tree=tree,is_ancestor=lambda a,b:True,
                validator_equal=lambda a,b:True,source_tree=lambda _:tree)
            return ci_previous.find_previous(**{**arguments,**overrides})
        self.assertEqual(find()["kind"],"previous_pr_ancestor")
        self.assertTrue(find()["package_on_integration"])
        inherited={**report,"coverage":{**report["coverage"],"package":False,
            "package_on_integration":True}}
        self.assertTrue(find(read_artifact=lambda _:inherited)["package_on_integration"])
        self.assertIsNone(find(read_artifact=lambda _: {**report,"coverage":{
            **report["coverage"],"package_on_integration":False}}))
        # Actual Actions API behavior: prior runs retain their immutable
        # head_sha, but the PR association follows the PR's current head.
        past_pr["head"]["sha"]=new
        self.assertEqual(find()["head"],old)
        past_pr["number"]=10
        self.assertIsNone(find())
        past_pr["number"]=9
        job["head_sha"]=new
        self.assertIsNone(find())
        job["head_sha"]=old
        self.assertIsNone(find(validator_equal=lambda a,b:False))
        self.assertIsNone(find(is_ancestor=lambda a,b:False))
        self.assertIsNone(find(base="e"*40))
        self.assertIsNone(find(read_artifact=lambda _:{"status":"PASS"}))
        self.assertIsNone(find(read_artifact=lambda _:{**report,"checks":[]}))
        job["conclusion"]="failure";self.assertIsNone(find());job["conclusion"]="success"
        past_pr["head"]["sha"]=old
        push={"repository":repo,"ref":"refs/heads/main","after":new}
        push_run={**current_run,"event":"push"}
        self.assertEqual(find(event_name="push",event=push,current_run=push_run)["kind"],"merged_identical_tree")
        self.assertIsNone(find(event_name="push",event=push,current_run=push_run,source_tree=lambda _:"e"*40))
        # A fork, wrong workflow, and a report on a different original base
        # are not equivalent evidence, even when the reported tests passed.
        fork=copy.deepcopy(pr);fork["head"]["repo"]={"id":99}
        self.assertIsNone(find(event={"repository":repo,"pull_request":fork}))
        self.assertIsNone(find(current_run={**current_run,"path":"other.yml"}))
        self.assertIsNone(find(read_artifact=lambda _:{**report,"coverage":{**report["coverage"],"base":"e"*40}}))


if __name__ == "__main__":
    result = unittest.main(exit=False).result
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps({"complete": True, "status": "PASS", "cases": result.testsRun}))
