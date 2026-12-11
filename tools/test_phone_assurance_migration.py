#!/usr/bin/env python3
"""Isolated exact Stable upgrade, rejected mappings and backup restoration."""
import json
from pathlib import Path
import subprocess
import tempfile

import database_fixture as owned
from phone_286_schema_plan import METHODS, statements

ROOT = Path(__file__).resolve().parents[1]


def run():
    revision='0c5fee0a9a91b07e968b1ffef0eb426aed155d1f'
    with tempfile.TemporaryDirectory(prefix="achbot-phone-baseline-") as temp:
        baseline = Path(temp) / "stable.sql"
        baseline.write_bytes(subprocess.check_output(
            ["git", "show", revision+':database/current-schema.sql'], cwd=ROOT))
        with owned.owned_database(baseline, databases=owned.NAMES, seed_sql=owned.seed_at_revision(revision)) as (work, env):
            old, restored = owned.NAMES
            def sql(statement, db=old):
                if statement.startswith("DELIMITER"):
                    result = subprocess.run(["mariadb","--no-defaults","--protocol=SOCKET",
                        "--socket="+str(work/"mysql.sock"),"-uroot","--batch",db],
                        input=statement,text=True,env=env,capture_output=True,timeout=15)
                    if result.returncode:
                        raise RuntimeError(result.stderr[-1000:])
                    return result.stdout.strip()
                return owned.sql(work, env, statement, db).strip()
            def columns(db=old):
                return sql("SHOW CREATE TABLE users", db)
            def snapshot(db=old):
                return sql("SELECT id,userid,HEX(phone),wallet,name,username,first_start FROM users ORDER BY id", db)
            def states(db=old):
                return json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'", db))
            def set_states(doc):
                sql("DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','"+json.dumps(doc,separators=(",",":"))+"')")
            legacy = {"requirePhone":"off","requireIranPhone":"off",
                      "gatewayAudience":{"bank_transfer":{"test":"unchanged"}},
                      "walletState":"on","someUnrelatedKey":[1,"x",False]}
            sql("UPDATE users SET phone=CASE userid WHEN 1001 THEN '989121234567' WHEN 9001 THEN '+989351234567' ELSE 'unknown-value' END")
            before = snapshot()
            before_schema = columns()
            for invalid in ({"requirePhone":"on"}, {"requireIranPhone":"on"},
                            {"requirePhone":None}, {"requirePhone":"OFF"},
                            {"gatewayPhoneAssurance":{}}):
                set_states(invalid)
                try:
                    sql(statements()[0])
                except RuntimeError as e:
                    assert "phone_286_mapping_requires_owner" in str(e), str(e)
                else:
                    raise AssertionError("unapproved legacy mapping accepted")
                assert snapshot()==before and columns()==before_schema
            for key in ("requirePhone","requireIranPhone"):
                sql("DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','{"+json.dumps(key)+':"off",'+json.dumps(key)+':"on"}'+chr(39)+")")
                try:
                    sql(statements()[0])
                except RuntimeError as e:
                    assert "phone_286_mapping_requires_owner" in str(e),str(e)
                else:
                    raise AssertionError("duplicate legacy flag accepted")
                assert snapshot()==before and columns()==before_schema
            set_states(legacy)
            sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}')")
            try:
                sql(statements()[0])
            except RuntimeError as e:
                assert "phone_286_ambiguous_settings" in str(e),str(e)
            else:
                raise AssertionError("ambiguous settings accepted")
            set_states(legacy)
            dump = subprocess.run(["mariadb-dump","--no-defaults","--protocol=SOCKET",
                "--socket="+str(work/"mysql.sock"),"-uroot","--single-transaction",
                "--skip-lock-tables","--default-character-set=utf8mb4",old],
                env=env,capture_output=True,check=True,timeout=30).stdout
            for stmt in statements():
                sql(stmt)
            after = states()
            assert after == {**{k:v for k,v in legacy.items() if k not in ("requirePhone","requireIranPhone")},
                             "gatewayPhoneAssurance":{"version":1,"methods":{
                                 m:{"mode":"off","exemption":None,"exempt_users":[]} for m in METHODS}}}
            assert snapshot() == before.replace("393839313231323334353637","2B393839313231323334353637",1)
            assert sql("SELECT COUNT(*) FROM users WHERE phone_verified_at IS NOT NULL OR phone_verification_source IS NOT NULL")=="0"
            try:
                sql(statements()[0])
            except RuntimeError as e:
                assert "phone_286_mapping_requires_owner" in str(e),str(e)
            else:
                raise AssertionError("migration rerun accepted")
            php = r"""<?php
require $argv[1].'/tools/legacy_payment_policy_parser.php';
require_once $argv[1].'/tools/legacy_payment_policy_oracle.php';
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$states=json_decode($db->query("SELECT value FROM setting WHERE type='BOT_STATES'")->fetch_row()[0],true,512,JSON_THROW_ON_ERROR);
if (array_keys($states['gatewayPhoneAssurance']['methods'])!==array_keys(achbotPayUxAudienceMethods()))
    throw new RuntimeException('migration_method_registry');
$policy=&$states['gatewayPhoneAssurance']['methods']['bank_transfer'];
$policy['mode']='iran_mobile';
$states['gatewayRuleExemptUsers']=['bank_transfer'=>[1001]];
function expectDecision(mysqli $db,array $states,string $expected,string $method='bank_transfer'): void {
    $actual=achbotPhoneAssuranceDecisionLocked($db,1001,$states,$method,1790000000);
    if ($actual['status']!==$expected) throw new RuntimeException('decision_'.$expected.'_'.$actual['status']);
}
$db->begin_transaction();
try {
    expectDecision($db,$states,'needed');
    expectDecision($db,$states,'off','wallet');
    $policy['exempt_users']=[1001];
    expectDecision($db,$states,'exempt');
    $policy['exempt_users']=[];
    $policy['exemption']=['kind'=>'registered','operator'=>'at_least','days'=>30];
    expectDecision($db,$states,'exempt');
    $db->query("UPDATE users SET date='unavailable' WHERE userid=1001");
    expectDecision($db,$states,'needed');
    $policy['exemption']=['kind'=>'any','conditions'=>[$policy['exemption'],['kind'=>'users','ids'=>[1001]]]];
    expectDecision($db,$states,'exempt');
    $policy['exemption']['kind']='all';
    expectDecision($db,$states,'needed');
    $policy['exemption']=null;
    $db->query("UPDATE users SET phone_verification_source='telegram_contact',phone_verified_at=UTC_TIMESTAMP(6) WHERE userid=1001");
    expectDecision($db,$states,'satisfied');
    $db->query("UPDATE users SET phone='+447911123456' WHERE userid=1001");
    expectDecision($db,$states,'needed');
    $policy['mode']='mobile';
    expectDecision($db,$states,'satisfied');
    $db->query("UPDATE users SET phone='+989412345678' WHERE userid=1001");
    expectDecision($db,$states,'satisfied');
    $policy['mode']='iran_mobile';
    expectDecision($db,$states,'satisfied');
    $db->query("UPDATE users SET phone='+98941234567' WHERE userid=1001");
    expectDecision($db,$states,'needed');
} finally {$db->rollback();}
echo 'PASS';
"""
            script=Path(temp)/"decision.php"
            script.write_text(php)
            result=subprocess.run(["php",str(script),str(ROOT),str(work/"mysql.sock"),old],
                env=env,capture_output=True,text=True,timeout=20)
            assert result.returncode==0 and result.stdout=="PASS",result.stderr
            assert sql("SELECT COUNT(*) FROM users WHERE phone_verified_at IS NOT NULL OR phone_verification_source IS NOT NULL")=="0"

            # Restore only inside the owned, socket-only fixture.
            owned.sql(work,env,"DROP DATABASE "+restored+"; CREATE DATABASE "+restored+" CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            subprocess.run(["mariadb","--no-defaults","--protocol=SOCKET","--socket="+str(work/"mysql.sock"),
                "-uroot","--default-character-set=utf8mb4",restored],input=dump,
                env=env,capture_output=True,check=True,timeout=30)
            assert snapshot(restored)==before and columns(restored)==before_schema
            assert states(restored)==legacy
            return {"status":"PASS","checks":["exact_stable_off_mapping","customer_data_settings_preserved","unapproved_duplicate_repeat_rejected","backup_restored","locked_policy_decisions","unknown_fact_semantics","independent_access_exemption","rollback_verified"]}


if __name__ == "__main__":
    print(json.dumps(run()))
