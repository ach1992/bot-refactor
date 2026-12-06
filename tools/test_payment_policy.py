#!/usr/bin/env python3
"""Run policy composition and original-source migration parity on a private DB."""
from pathlib import Path
import argparse
import json
import subprocess
import database_fixture as owned
from test_payment_policy_routes import check_routes, DB as ROUTE_DB

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    db = owned.NAMES[0]
    with owned.owned_database(databases=(db,ROUTE_DB)) as (work, env):
        p = subprocess.run(
            ["php", "-n", "-d", "extension=mysqlnd", "-d", "extension=mysqli",
             "-d", "allow_url_fopen=0", "-d",
             "disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail",
             str(ROOT / "tools/test_payment_policy.php"), str(work / "mysql.sock"), db],
            cwd=work, env=env, capture_output=True, text=True, timeout=90)
        if p.returncode or p.stderr:
            raise RuntimeError(f"Policy fixture failure {p.returncode}: {p.stdout[-2000:]} {p.stderr[-2000:]}")
        result = json.loads(p.stdout)
        assert result["status"] == "PASS" and result["source_real_parity_cases"] > 0, result
        # The operator-facing CLI is exercised against the actual private
        # socket DB. It must emit only counts/hashes and require exact preview
        # identity; the fixture cannot reach any installation.
        def sql(statement):
            return owned.sql(work,env,statement,db).strip()
        private_doc=dict(walletState='on',gatewayRuleExemptUsers={'wallet':[987654321]},
                         opaque={'secret':'SYNTHETIC_PRIVATE_FIELD'})
        sql("DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES',CONVERT(UNHEX('"+json.dumps(private_doc).encode().hex()+"') USING utf8mb4))")
        # Preserve exact private-row identity and original bytes, alongside
        # independent settings and financial evidence. Recovery is rehearsed
        # only in this isolated socket database.
        original_id=sql("SELECT id FROM setting WHERE type='BOT_STATES'")
        original_hex=sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('policy-recovery-evidence',1001,'BUY_SUB',100,1700000000,'paid')")
        evidence=lambda: sql("SELECT id,hash_id,user_id,type,price,request_date,state FROM pays ORDER BY id")
        before_evidence=evidence()
        other_settings=lambda: sql("SELECT id,type,HEX(value) FROM setting WHERE type<>'BOT_STATES' ORDER BY id")
        before_other=other_settings()
        original=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
        cli_env=env|dict(ACHBOT_MIGRATION_DB_NAME=db,ACHBOT_MIGRATION_DB_USER='root',
                         ACHBOT_MIGRATION_DB_PASSWORD='',ACHBOT_MIGRATION_DB_SOCKET=str(work/'mysql.sock'))
        def migrate(*argv, expected=0):
            proc=subprocess.run(['php',str(ROOT/'tools/payment_policy_migrate.php'),*argv],
                                cwd=work,env=cli_env,capture_output=True,text=True,timeout=30)
            assert proc.returncode==expected and not proc.stderr,(proc.returncode,proc.stdout,proc.stderr)
            assert '987654321' not in proc.stdout and 'SYNTHETIC_PRIVATE_FIELD' not in proc.stdout
            return json.loads(proc.stdout)
        preview=migrate('preview')
        assert preview['status']=='PASS' and preview['settings_row_present']
        assert sql("SELECT value FROM setting WHERE type='BOT_STATES'")==original
        assert migrate('apply','0'*64,preview['after_sha256'],expected=2)['reason']=='payment_policy_migration_preview_changed'
        assert sql("SELECT value FROM setting WHERE type='BOT_STATES'")==original
        applied=migrate('apply',preview['before_sha256'],preview['after_sha256'])
        assert applied['after_sha256']==preview['after_sha256']
        actual=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
        assert actual['opaque']=={'secret':'SYNTHETIC_PRIVATE_FIELD'} and actual['walletState']=='on'
        assert 'gatewayRuleExemptUsers' not in actual and 'gatewayPaymentPolicies' in actual
        again=migrate('preview')
        assert again['before_sha256']==again['after_sha256']==preview['after_sha256']
        migrate('apply',again['before_sha256'],again['after_sha256'])
        assert json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))==actual
        assert evidence()==before_evidence and other_settings()==before_other
        assert sql("SELECT id FROM setting WHERE type='BOT_STATES'")==original_id
        # Rehearse the documented fenced, equivalent-only recovery (no
        # application writes or financial effects occurred in the fixture).
        assert sql("SELECT SHA2(value,256) FROM setting WHERE type='BOT_STATES'")==preview['after_sha256']
        sql("UPDATE setting SET value=CONVERT(UNHEX('"+original_hex+"') USING utf8mb4) WHERE id="+original_id+" AND type='BOT_STATES' AND SHA2(value,256)='"+preview['after_sha256']+"'")
        assert sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")==original_hex
        assert sql("SELECT SHA2(value,256) FROM setting WHERE type='BOT_STATES'")==preview['before_sha256']
        assert evidence()==before_evidence and other_settings()==before_other
        recovered=migrate('preview')
        assert recovered['before_sha256']==preview['before_sha256'] and recovered['after_sha256']==preview['after_sha256']
        sql("DELETE FROM setting WHERE type='BOT_STATES'")
        empty=migrate('preview')
        assert not empty['settings_row_present']
        migrate('apply',empty['before_sha256'],empty['after_sha256'])
        assert json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))['gatewayPaymentPolicies']['version']==1
        routes=check_routes(work,env)
        routes.append('explicit_operator_cli_preview_apply_stale_noop_fresh_private_output_and_exact_recovery')
        proof = {**result, "complete": True, "cases": result["checks"]+len(routes),
                 "route_checks":routes,
                 "owned_database": True, "production_mutations": 0, "external_requests": 0}
        if args.report:
            args.report.write_text(json.dumps(proof))
        print(json.dumps(proof))
