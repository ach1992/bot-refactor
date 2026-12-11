#!/usr/bin/env python3
"""Current source-bound read-only readiness on the actual fresh schema."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile
import io

from payment_policy_fixture import canonical_override
import package_current
import database_fixture as fixture

ROOT = package_current.ROOT
DB = "fresh_readiness"
SECRET = "SYNTHETIC_LOCAL_PAYMENT_SECRET_NEVER_REPORT"
PASSWORD = "synthetic_ro_password_never_report"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    cases = []
    zipped, metadata = package_current.build()
    raw = (json.dumps(metadata, ensure_ascii=False, indent=2)+"\n").encode()
    trusted = hashlib.sha256(raw).hexdigest()
    with fixture.owned_database(databases=()) as (work, env):
        cli = ["mariadb","--no-defaults","--protocol=SOCKET",
               "--socket="+str(work/"mysql.sock"),"-uroot","--batch","--skip-column-names"]
        def sql(statement, database=DB):
            return subprocess.run(cli+([database] if database else []), input=statement,
                text=True, env=env, capture_output=True, check=True, timeout=30).stdout.strip()
        sql("CREATE DATABASE "+DB+" CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci", None)
        sql((ROOT/"database/current-schema.sql").read_text())
        sql("CREATE USER 'readiness_ro'@'localhost' IDENTIFIED BY '"+PASSWORD+"';"
            "GRANT SELECT ON "+DB+".* TO 'readiness_ro'@'localhost';",None)
        runtime=work/"runtime";runtime.mkdir()
        with zipfile.ZipFile(io.BytesIO(zipped)) as archive: archive.extractall(runtime)
        manifest=work/"manifest.json";manifest.write_bytes(raw)
        (runtime/"baseInfo.php").write_text("<?php throw new RuntimeException('"+SECRET+"');")
        database_env=dict(env, PYTHONDONTWRITEBYTECODE="1", ACHBOT_PREFLIGHT_DB_NAME=DB,
            ACHBOT_PREFLIGHT_DB_USER="readiness_ro", ACHBOT_PREFLIGHT_DB_PASSWORD=PASSWORD,
            ACHBOT_PREFLIGHT_DB_SOCKET=str(work/"mysql.sock"))
        def invoke(expected, digest=trusted, candidate=metadata["candidate"], overrides=None):
            call=["python3",str(ROOT/"tools/payment_readiness_preflight.py"),
                "--manifest",str(manifest),"--runtime-dir",str(runtime),
                "--expect-commit",candidate,"--trusted-manifest-sha256",digest]
            result=subprocess.run(call,env=database_env| (overrides or {}),
                text=True,capture_output=True,timeout=30)
            assert not result.stderr and SECRET not in result.stdout and PASSWORD not in result.stdout, result.stderr
            report=json.loads(result.stdout)
            assert result.returncode==expected,(result.returncode,report)
            assert report["completed"] and report["structure_ready"]==(expected!=2),report
            assert report["payment_configuration_ready"]==(expected==0),report
            assert report["ready_for_isolated_operator_smoke"]==(expected==0),report
            return report
        def seed(state,keys,*,raw=False):
            if not raw: state=canonical_override(state)
            def literal(x): return json.dumps(x,separators=(",",":")).replace("'","''")
            sql("DELETE FROM setting; INSERT INTO setting(type,value) VALUES "
                "('BOT_STATES','"+literal(state)+"'),('PAYMENT_KEYS','"+literal(keys)+"')")
        def has(report, check, status):
            return any(c["id"]==check and c["status"]==status for c in report["checks"])
        before=sql("SELECT COUNT(*) FROM setting")
        empty=invoke(3)
        assert before=="0" and sql("SELECT COUNT(*) FROM setting")=="0"
        assert has(empty,"consolidated_schema","PASS") and has(empty,"method_selection","BLOCK")
        assert has(empty,"achbotDiscountStorageReady","PASS")
        no_surplus={"tables":[],"columns":{},"indexes":{}}
        assert empty["schema_surplus"]==no_surplus and has(empty,"schema_surplus","PASS")
        assert empty["source_file_count"]==len(metadata["files"])
        cases.append("fresh_empty_structure_ready_not_payment_configured")
        # Actual SELECT-only account cannot write; do not depend on the
        # diagnostic's transaction alone for the fixture safety boundary.
        denied=subprocess.run(["mariadb","--no-defaults","--protocol=SOCKET",
             "--socket="+str(work/"mysql.sock"),"-ureadiness_ro",DB],
             input="INSERT INTO setting(type,value) VALUES ('unexpected','write')",
             text=True,env=env|{"MYSQL_PWD":PASSWORD},capture_output=True)
        assert denied.returncode!=0 and "denied" in denied.stderr.lower()
        cases.append("select_only_account_cannot_write")
        states={"walletState":"on","cartToCartState":"on","giftCardState":"on",
                "nextpay":"on","zarinpal":"on","nowPaymentWallet":"on","manualUsdtState":"on"}
        keys={"bankAccount":"1234567890","holderName":"Fixture","giftCardUrl":"https://example.com/gift",
              "nextpay":SECRET,"zarinpal":SECRET,"nowpayment":SECRET,
              "manualUsdtWalletBEP20":"0x"+"a"*40,"manualUsdtRateToman":"1000",
              "manualTrxWallet":"TJRabPrwbZy45sbavfcjinPJC18kjpRTv8","manualTrxRateToman":"1000"}
        seed(states,keys)
        stored=sql("SELECT type,value FROM setting ORDER BY id")
        configured=invoke(0)
        assert len(configured["methods"])==8
        assert all(m["offerability"]=="potentially_offerable" for m in configured["methods"].values()),configured
        assert stored==sql("SELECT type,value FROM setting ORDER BY id")
        assert "1234567890" not in json.dumps(configured)
        cases.append("configured_current_methods_and_no_private_output_or_database_writes")
        # Both known retired objects and arbitrary extensions must be found
        # from the same canonical metadata, not from a fixed legacy list.
        sql("CREATE TABLE z_fixture_extra (id INT PRIMARY KEY, note TEXT); "
            "CREATE TABLE admins (id INT PRIMARY KEY); "
            "INSERT INTO z_fixture_extra VALUES (1,'"+SECRET+"'); "
            "INSERT INTO admins VALUES (1); "
            "ALTER TABLE users ADD refcode VARCHAR(50) NOT NULL DEFAULT '0'; "
            "ALTER TABLE orders_list ADD transid VARCHAR(150) NOT NULL DEFAULT ''; "
            "ALTER TABLE payment_attempts ADD order_hash VARCHAR(50) NOT NULL DEFAULT '', "
            "ADD local_amount_toman INT NOT NULL DEFAULT 0, ADD wallet_merchant_profile TEXT NULL, "
            "ADD UNIQUE INDEX uq_payment_attempt_order_hash(order_hash); "
            "ALTER TABLE orders_list ADD z_fixture_note VARCHAR(100) NULL, ADD INDEX idx_fixture_note(z_fixture_note)")
        extra={"tables":["admins","z_fixture_extra"],
            "columns":{"orders_list":["transid","z_fixture_note"],
                "payment_attempts":["local_amount_toman","order_hash","wallet_merchant_profile"],
                "users":["refcode"]},
            "indexes":{"orders_list":["idx_fixture_note"],
                "payment_attempts":["uq_payment_attempt_order_hash"]}}
        affected=extra["tables"]+list(extra["columns"])
        def schema_snapshot():
            return {table:sql("SHOW CREATE TABLE "+table) for table in affected}
        def data_snapshot():
            return (sql("SELECT id,type,HEX(value) FROM setting ORDER BY id"),
                sql("SELECT * FROM admins"),sql("SELECT id,HEX(note) FROM z_fixture_extra"))
        original_schema=schema_snapshot();original_data=data_snapshot()
        warned=invoke(0)
        assert warned["schema_surplus"]==extra and has(warned,"schema_surplus","WARN")
        assert has(warned,"consolidated_schema","PASS")
        assert warned["methods"]==configured["methods"],warned
        assert warned["blocking_checks"]==configured["blocking_checks"]
        assert schema_snapshot()==original_schema and data_snapshot()==original_data
        assert SECRET not in json.dumps(warned)
        cases.append("surplus_retired_and_generic_objects_warn_without_readiness_or_data_changes")
        # Existing domain-specific shape checks remain independently blocking.
        # In particular, the Wallet Transfer cursor requires the original
        # three-column setting table; the advisory inventory must not bypass it.
        sql("ALTER TABLE setting ADD z_fixture_guard VARCHAR(100) NULL; "
            "UPDATE setting SET z_fixture_guard='"+SECRET+"'")
        guard_before=sql("SELECT id,type,HEX(value),HEX(z_fixture_guard) FROM setting ORDER BY id")
        guard_schema=sql("SHOW CREATE TABLE setting")
        guarded=invoke(2)
        assert guarded["schema_surplus"]==dict(extra,columns=dict(extra["columns"],setting=["z_fixture_guard"]))
        assert has(guarded,"schema_surplus","WARN") and has(guarded,"consolidated_schema","PASS")
        assert has(guarded,"achbotWalletTransferFlowReady","BLOCK")
        assert guard_schema==sql("SHOW CREATE TABLE setting")
        assert guard_before==sql("SELECT id,type,HEX(value),HEX(z_fixture_guard) FROM setting ORDER BY id")
        sql("ALTER TABLE setting DROP COLUMN z_fixture_guard")
        # Missing required objects remain blocking even with surplus present.
        sql("ALTER TABLE service_operations DROP INDEX uq_service_command, ADD INDEX uq_service_command(command_kind,command_ref)")
        mixed=invoke(2)
        assert mixed["schema_surplus"]==extra and has(mixed,"schema_surplus","WARN")
        assert "index:uq_service_command" in mixed["schema"]["service_operations"]
        sql("ALTER TABLE service_operations DROP INDEX uq_service_command, ADD UNIQUE INDEX uq_service_command(command_kind,command_ref)")
        assert schema_snapshot()==original_schema and data_snapshot()==original_data
        sql("DROP TABLE admins,z_fixture_extra; "
            "ALTER TABLE users DROP COLUMN refcode; "
            "ALTER TABLE orders_list DROP INDEX idx_fixture_note, DROP COLUMN transid, DROP COLUMN z_fixture_note; "
            "ALTER TABLE payment_attempts DROP INDEX uq_payment_attempt_order_hash, DROP COLUMN order_hash, "
            "DROP COLUMN local_amount_toman, DROP COLUMN wallet_merchant_profile")
        clean=invoke(0)
        assert clean["schema_surplus"]==no_surplus and has(clean,"schema_surplus","PASS")
        assert stored==sql("SELECT type,value FROM setting ORDER BY id")
        cases.append("surplus_inventory_independent_of_required_schema_failure_and_reconciled_clean")
        seed({"cartToCartState":"on"},{"bankAccount":"1234567890"})
        assert has(invoke(3),"method_bank_transfer","BLOCK")
        cases.append("missing_required_payment_setting_not_schema_failure")
        seed({"walletState":"on","gatewayAudience":{"wallet":"off"}},{})
        assert has(invoke(3),"method_selection","BLOCK")
        seed({"walletState":"on","gatewayRules":{"version":1,"methods":{"wallet":[]}}},{})
        assert invoke(3)["methods"]["wallet"]["offerability"]=="configured_but_policy_denied"
        seed({"walletState":"on","gatewayRules":{"version":2,"methods":{}}},{},raw=True)
        assert has(invoke(3),"gateway_policies","BLOCK")
        cases.append("current_gateway_rule_precedence_and_invalid_policy_denied")
        seed({"walletState":"on","gatewayRules":{"version":1,"methods":{"wallet":[]}},
              "gatewayRuleExemptUsers":{"wallet":[123]}},{})
        assert invoke(0)["methods"]["wallet"]["offerability"]=="potentially_offerable"
        for invalid in (None,{"wallet":[0]},{"wallet":[123,123]},{"retired":[123]}):
            seed({"walletState":"on","gatewayRuleExemptUsers":invalid},{},raw=True)
            assert has(invoke(3),"gateway_policies","BLOCK")
        seed({"walletState":"on","gatewayAudience":None},{},raw=True)
        assert has(invoke(3),"gateway_policies","BLOCK")
        cases.append("explicit_exemptions_are_potential_not_actual_authorization")
        fallback={"walletState":"on","gatewayRules":{"version":1,"methods":{"wallet":[]}},
                  "gatewayAmountMode":{"wallet":"fallback"},"gatewayMaxAmountToman":{"wallet":100}}
        seed(fallback,{})
        assert invoke(0)["methods"]["wallet"]["offerability"]=="potentially_offerable"
        for absent in (0,None):
            seed({**fallback,"gatewayMaxAmountToman":{"wallet":absent}},{})
            assert invoke(3)["methods"]["wallet"]["offerability"]=="configured_but_policy_denied"
        seed({**fallback,"gatewayMaxAmountToman":{"wallet":-1}},{},raw=True)
        assert has(invoke(3),"gateway_policies","BLOCK")
        seed({**fallback,"gatewayAmountMode":{"wallet":"unknown"}},{},raw=True)
        assert has(invoke(3),"gateway_policies","BLOCK")
        cases.append("explicit_positive_amount_alternative_is_potential_not_actual_authorization")
        for mode in ("cap","fallback"):
            for bad in (["off"],{"0":"off","wallet":"all"}):
                seed({"walletState":"on","gatewayAudience":bad,
                      "gatewayAmountMode":{"wallet":mode},"gatewayMaxAmountToman":{"wallet":100},
                      "gatewayRuleExemptUsers":{"wallet":[123]}},{},raw=True)
                assert has(invoke(3),"gateway_policies","BLOCK")
        cases.append("malformed_legacy_map_readiness_rejects_numeric_keys")
        # Canonical configuration uses the actual source parser and tree
        # composition; readiness is potential, never an admission proof.
        def leaf(kind, **args):
            return {"kind":kind,"args":args or []}
        def policy(*expr):
            return {"mandatory":[],
                    "access":[{"id":str(i),"name":"","enabled":True,"expression":e}
                              for i,e in enumerate(expr)]}
        canonical={"walletState":"on","gatewayPaymentPolicies":{"version":1,
            "methods":{m:policy(leaf("nobody")) for m in configured["methods"]}}}
        seed(canonical,{})
        assert invoke(3)["methods"]["wallet"]["offerability"]=="configured_but_policy_denied"
        methods=canonical["gatewayPaymentPolicies"]["methods"]
        methods["wallet"]=policy(leaf("phone",mode="iran_mobile"))
        seed(canonical,{})
        assert invoke(0)["methods"]["wallet"]["offerability"]=="potentially_offerable"
        methods["wallet"]=policy(leaf("route",value="topup"))
        seed(canonical,{})
        assert invoke(3)["methods"]["wallet"]["offerability"]=="configured_but_policy_denied"
        methods["wallet"]=policy(leaf("amount",operator="at_most",amount=0))
        seed(canonical,{})
        assert invoke(3)["methods"]["wallet"]["offerability"]=="configured_but_policy_denied"
        seed({**canonical,"gatewayAudience":{}},{},raw=True)
        assert has(invoke(3),"gateway_policies","BLOCK")
        methods["wallet"]=policy(leaf("unregistered"))
        seed(canonical,{})
        assert has(invoke(3),"gateway_policies","BLOCK")
        cases.append("canonical_policy_readiness_and_mixed_ownership_denial")
        # Readiness sees the raw duplicate members, not just PHP's
        # last-wins projection; unrelated or per-flag ambiguity must not
        # hide otherwise healthy methods.
        methods["wallet"]=policy(leaf("everyone"))
        seed(canonical,{})
        allowed_raw=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
        wallet_member='"wallet":'+json.dumps(methods["wallet"],separators=(",",":"))
        assert allowed_raw.count(wallet_member)==1
        duplicate=allowed_raw.replace(wallet_member,
            '"wallet":'+json.dumps(policy(leaf("nobody")),separators=(",",":"))+',"\\u0077allet":'+json.dumps(methods["wallet"],separators=(",",":")),1)
        def raw_state(value):
            sql("UPDATE setting SET value=CONVERT(UNHEX('"+value.encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'")
        raw_state(duplicate)
        r=invoke(3)
        assert has(r,"gateway_policy_json","BLOCK") and has(r,"gateway_policies","BLOCK")
        assert sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")==duplicate.encode().hex().upper()
        unrelated=allowed_raw[:-1]+',"fixture_unrelated":{"name":1,"name":2}}'
        raw_state(unrelated)
        assert invoke(0)["methods"]["wallet"]["offerability"]=="potentially_offerable"
        methods["bank_transfer"]=policy(leaf("everyone"))
        canonical["cartToCartState"]="on"
        seed(canonical,keys)
        flagged=sql("SELECT value FROM setting WHERE type='BOT_STATES'")[:-1]+',"walletState":"off","\\u0077alletState":"on"}'
        raw_state(flagged)
        r=invoke(0)
        assert has(r,"gateway_policy_json","WARN") and r["methods"]["wallet"]["offerability"]=="disabled"
        assert r["methods"]["bank_transfer"]["offerability"]=="potentially_offerable"
        assert sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")==flagged.encode().hex().upper()
        cases.append("raw_policy_ambiguity_readiness_and_unrelated_method_isolation")
        seed({"manualUsdtState":"on"},{"manualUsdtWalletBEP20":"0x"+"a"*40,"manualUsdtRateToman":"1000"})
        r=invoke(0)
        assert r["methods"]["manual_trx"]["offerability"]=="not_offered"
        seed({"manualUsdtState":"on"},{"manualUsdtWallet":"0x"+"a"*40,"manualUsdtRateToman":"1000"})
        assert has(invoke(3),"method_selection","BLOCK")
        seed({"manualUsdtState":"on"},{"manualTrxWallet":keys["manualTrxWallet"],"manualTrxRateToman":"1000"})
        assert invoke(0)["methods"]["manual_usdt"]["offerability"]=="not_offered"
        cases.append("crypto_network_independence_and_no_retired_address_fallback")
        seed({"walletState":"on","smsApiVerifyState":"on"},{})
        assert has(invoke(3),"api_bank_transfer","BLOCK")
        seed({"walletState":"on","smsApiVerifyState":"on"},{"smsApiUrl":"https://example.com/wp-json/ach-pay-manager/v1",
             "smsApiToken":"achpe1:"+__import__("base64").b64encode(b"synthetic"*5).decode()})
        assert invoke(0)["payment_apis"]["bank_transfer"]["local_configuration"]=="present_not_decrypted"
        cases.append("api_envelope_presence_not_decryption_or_authentication")
        seed({"walletState":"on"},{})
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}')")
        assert has(invoke(3),"setting_bot_states","BLOCK")
        seed({"walletState":"on"},{})
        sql("UPDATE setting SET value='[]' WHERE type='BOT_STATES'")
        assert has(invoke(3),"setting_bot_states","BLOCK")
        cases.append("duplicate_and_malformed_settings_reported")
        # Editor availability is separate from settlement readiness.
        # Valid retired history is inert; genuinely broken editor metadata
        # is visible without blocking already configured payment methods.
        seed({"walletState":"on"},{"smsApiHorizonHours":"12","manualUsdtWallet":"historical"})
        def marker(doc):
            raw=json.dumps(doc,separators=(",",":")).encode().hex()
            sql("DELETE FROM setting WHERE type='ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE'; "
                "INSERT INTO setting(type,value) VALUES ('ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE',UNHEX('"+raw+"'))")
        source={"version":1,"last_update_id":701,"actor_id":9001,
                "field_versions":{"manualUsdtRateToman":700,"smsApiHorizonHours":699}}
        marker(source)
        original=sql("SELECT id,type,HEX(value) FROM setting ORDER BY id")
        report=invoke(0)
        assert any(c["id"]=="payment_key_editor_source" and c["code"]=="historical_revisions_retained_not_blocking_editor" for c in report["checks"])
        assert has(report,"payment_key_storage","WARN")
        assert original==sql("SELECT id,type,HEX(value) FROM setting ORDER BY id")
        assert "historical" not in json.dumps(report["methods"])
        for bad in (None,[1],{"manualUsdtRateToman":"700"}):
            marker({**source,"field_versions":bad})
            report=invoke(0)
            assert any(c["id"]=="payment_key_editor_source" and c["code"]=="invalid_source_marker_editor_unavailable" for c in report["checks"])
        marker({**source,"field_versions":{"manualUsdtRateToman":700}})
        assert has(invoke(0),"payment_key_editor_source","PASS")
        sql("INSERT INTO setting(type,value) VALUES ('ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE','{}')")
        assert any(c["id"]=="payment_key_editor_source" and c["code"]=="duplicate_source_marker_editor_unavailable" for c in invoke(0)["checks"])
        seed({"walletState":"on"},{})
        assert has(invoke(0),"payment_key_editor_source","INFO")
        cases.append("retired_and_malformed_editor_history_diagnosed_without_payment_runtime_block")
        seed({"walletState":"on"},{})
        sql("ALTER TABLE payment_delivery_intents DROP CONSTRAINT ck_delivery_source_v2")
        r=invoke(2)
        assert "constraint:ck_delivery_source_v2" in r["schema"]["payment_delivery_intents"]
        sql("ALTER TABLE payment_delivery_intents ADD CONSTRAINT ck_delivery_source_v2 CHECK ((service_operation_id IS NOT NULL OR effect_id IS NOT NULL) AND part_count>0 AND order_id>0)")
        sql("ALTER TABLE service_operations DROP INDEX uq_service_command, ADD INDEX uq_service_command(command_kind,command_ref)")
        r=invoke(2)
        assert "index:uq_service_command" in r["schema"]["service_operations"]
        sql("ALTER TABLE service_operations DROP INDEX uq_service_command, ADD UNIQUE INDEX uq_service_command(command_kind,command_ref)")
        sql("ALTER TABLE payment_delivery_attempts DROP FOREIGN KEY fk_delivery_attempt_part")
        assert "constraint:fk_delivery_attempt_part" in invoke(2)["schema"]["payment_delivery_attempts"]
        sql("ALTER TABLE payment_delivery_attempts ADD CONSTRAINT fk_delivery_attempt_part FOREIGN KEY (intent_id,part_no) REFERENCES payment_delivery_parts(intent_id,part_no)")
        assert invoke(0)["structure_ready"]
        cases.append("missing_check_nonunique_command_and_missing_foreign_key_block")
        # The SELECT-only account must see the actual journal constraints.
        sql("ALTER TABLE discount_redemptions DROP FOREIGN KEY fk_discount_redemption_service")
        r=invoke(2)
        assert "constraint:fk_discount_redemption_service" in r["schema"]["discount_redemptions"]
        sql("ALTER TABLE discount_redemptions ADD CONSTRAINT fk_discount_redemption_service FOREIGN KEY (service_operation_id) REFERENCES service_operations(id)")
        sql("ALTER TABLE discount_allowance_adjustments DROP INDEX uq_discount_allowance_source, ADD INDEX uq_discount_allowance_source(source_ref)")
        r=invoke(2)
        assert "index:uq_discount_allowance_source" in r["schema"]["discount_allowance_adjustments"]
        sql("ALTER TABLE discount_allowance_adjustments DROP INDEX uq_discount_allowance_source, ADD UNIQUE INDEX uq_discount_allowance_source(source_ref)")
        assert has(invoke(0),"achbotDiscountStorageReady","PASS")
        cases.append("read_only_discount_storage_and_missing_journal_constraints")

        # No DB connection is allowed after an identity failure. A deliberately
        # invalid account proves this is the source gate, not a DB failure.
        bad_env={"ACHBOT_PREFLIGHT_DB_NAME":"absent"}
        def source_failure(digest=trusted,candidate=metadata["candidate"]):
            report=invoke(2,digest,candidate,bad_env)
            assert has(report,"source_identity","BLOCK")
            assert report["schema_surplus"] is None
            assert not any(c["id"]=="database_read_only" for c in report["checks"])
        unavailable=invoke(2,overrides=bad_env)
        assert has(unavailable,"source_identity","PASS") and unavailable["schema_surplus"] is None
        cases.append("unavailable_database_inventory_distinguished_from_no_surplus")
        source_failure("0"*64)
        source_failure(candidate="0"*40)
        changed=dict(metadata,files=dict(metadata["files"]))
        changed["files"]["baseInfo.php"]={"size":1,"sha256":"0"*64}
        changed["file_count"]+=1
        malicious=json.dumps(changed).encode();manifest.write_bytes(malicious)
        source_failure(hashlib.sha256(malicious).hexdigest())
        manifest.write_bytes(raw)
        cases.append("untrusted_manifest_commit_or_private_member_rejected_before_db")
        member=runtime/"bot.php";original=member.read_bytes()
        member.write_bytes(original+b"\n")
        source_failure()
        member.unlink();member.symlink_to(runtime/"baseInfo.php")
        source_failure()
        member.unlink();member.write_bytes(original)
        assert invoke(0)["structure_ready"]
        cases.append("tampered_and_symlinked_runtime_member_blocked")
        for extra in ("index.html","settings/warnusers.php","pay/index.php","old.php"):
            stale=runtime/extra
            stale.write_text(SECRET)
            source_failure()
            stale.unlink()
        extra_link=runtime/"settings"/"retired"
        extra_link.symlink_to(work, target_is_directory=True)
        source_failure()
        extra_link.unlink()
        assert invoke(0)["structure_ready"]
        cases.append("unexpected_executables_and_index_shadow_rejected_without_reading_contents")
        assert sql("SELECT COUNT(*) FROM users")=="0" and sql("SELECT COUNT(*) FROM wallet_entries")=="0"
        assert sql("SELECT COUNT(*) FROM service_operations")=="0" and sql("SELECT COUNT(*) FROM pays")=="0"
        cases.append("no_financial_or_service_effects")
    report={"status":"PASS","complete":True,"cases":len(cases),"scenarios":cases,
            "production_mutations":0,"candidate":metadata["candidate"]}
    if args.report:args.report.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))


if __name__=="__main__":main()
