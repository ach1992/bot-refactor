#!/usr/bin/env python3
"""Exact reviewed pre-automatic-history schema, isolated migration and restore."""
import json
from pathlib import Path
import subprocess
import tempfile

import database_fixture as owned
from broadcast_auto_281_schema_plan import statements

ROOT=Path(__file__).resolve().parents[1]

def run():
    revision='cee2d3e6bb897e21831d3a9a03197962dd577353'
    with tempfile.TemporaryDirectory(prefix='achbot-auto-baseline-') as temp:
        baseline=Path(temp)/'baseline.sql'
        baseline.write_bytes(subprocess.check_output(
            ['git','show',revision+':database/current-schema.sql'],cwd=ROOT))
        with owned.owned_database(baseline,databases=owned.NAMES, seed_sql=owned.seed_at_revision(revision)) as (work,env):
            old,restored=owned.NAMES
            cli=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--batch']
            def sql(statement,db=old):
                p=subprocess.run(cli+[db],input=statement,text=True,env=env,capture_output=True,timeout=30)
                if p.returncode:raise RuntimeError(p.stderr)
                return '\n'.join(p.stdout.strip().splitlines()[1:])
            sql("""INSERT INTO send_list(id,state,type,title,created_at,updated_at,draft_revision) VALUES
                (71,3,'text','Known terminal',NOW()-INTERVAL 200 DAY,NOW()-INTERVAL 150 DAY,NULL),
                (72,4,'text','Unknown cancelled',NOW()-INTERVAL 200 DAY,NOW()-INTERVAL 150 DAY,NULL),
                (73,3,'text','Unknown terminal',NOW()-INTERVAL 200 DAY,NULL,NULL),
                (74,3,'text','Unknown action age',NOW()-INTERVAL 200 DAY,NOW()-INTERVAL 150 DAY,NULL),
                (75,4,'draft','Discarded draft',NOW()-INTERVAL 200 DAY,NULL,REPEAT('a',32)),
                (76,2,'text','Active',NOW()-INTERVAL 200 DAY,NULL,NULL);
                INSERT INTO bc_jobs(broadcast_id,action,state,created_at,updated_at) VALUES
                (74,'unpin',4,NOW()-INTERVAL 140 DAY,NULL);
                INSERT INTO broadcast_history_cleanup(broadcast_id,mode,actor,state,finished_at,
                    planned_recipients,planned_messages,removed_recipients,removed_messages,eligibility_version) VALUES
                (71,2,9001,'queued',NULL,2,4,2,1,2),
                (72,1,9001,'done',NOW(),2,0,2,0,2);
                INSERT INTO setting(type,value) VALUES ('STORAGE_RETENTION','{"days":{"abandoned_checkout":7,"advertising":30,"delivery":90,"service":90},"automatic":{"abandoned_checkout":false,"advertising":true,"delivery":false,"service":false},"interval_seconds":86400,"actor":9001,"revision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}');
                """)
            projections=[
                ('send_list','id,state,type,title,created_at,updated_at,draft_revision'),
                ('bc_jobs','*'),('bc_messages','*'),('setting','*'),
                ('broadcast_history_cleanup','id,broadcast_id,mode,actor,state,finished_at,requested_at,planned_recipients,planned_messages,removed_recipients,removed_messages,eligibility_version')]
            def snapshot(db=old):
                return [sql('SELECT '+cols+' FROM '+table+' ORDER BY id',db) for table,cols in projections]
            before=snapshot()
            dump=subprocess.run(['mariadb-dump','--no-defaults','--protocol=SOCKET',
                '--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction','--skip-lock-tables',old],
                env=env,capture_output=True,check=True,timeout=30).stdout
            for stmt in statements():sql(stmt)
            assert snapshot()==before
            assert sql("SELECT CONCAT(id,':',history_observed_at IS NOT NULL) FROM send_list ORDER BY id").splitlines()==['71:0','72:1','73:1','74:1','75:0','76:0']
            assert sql("SELECT COUNT(*) FROM send_list WHERE history_observed_at IS NOT NULL AND history_observed_at>=NOW()-INTERVAL 1 MINUTE")=='3'
            assert sql("SELECT COUNT(*) FROM broadcast_history_cleanup WHERE storage_request_id IS NOT NULL")=='0'
            try:sql(statements()[0])
            except RuntimeError as e:assert 'broadcast_auto_281_already_transitioned' in str(e),e
            else:raise AssertionError('migration rerun accepted')
            owned.sql(work,env,'DROP DATABASE '+restored+'; CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            subprocess.run(cli+[restored],input=dump,env=env,capture_output=True,check=True,timeout=30)
            assert snapshot(restored)==before
            assert sql("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_NAME IN ('history_observed_at','storage_request_id')",restored)=='0'
            return {'status':'PASS','checks':['exact_pre_auto_history_transition','legacy_unknown_terminal_observation_not_backdated','original_policy_and_manual_cleanup_preserved','repeat_rejected_and_restore_verified']}

if __name__=='__main__':print(json.dumps(run()))
