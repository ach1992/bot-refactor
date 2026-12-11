#!/usr/bin/env python3
"""Exact Stable retained-pin migration and restore in an owned socket DB."""
import json
from pathlib import Path
import subprocess
import tempfile

import database_fixture as owned
from broadcast_pin_281_schema_plan import statements

ROOT=Path(__file__).resolve().parents[1]


def run():
    revision='0c5fee0a9a91b07e968b1ffef0eb426aed155d1f'
    with tempfile.TemporaryDirectory(prefix='achbot-pin-baseline-') as temp:
        baseline=Path(temp)/'stable.sql'
        baseline.write_bytes(subprocess.check_output(
            ['git','show',revision+':database/current-schema.sql'],cwd=ROOT))
        with owned.owned_database(baseline,databases=owned.NAMES, seed_sql=owned.seed_at_revision(revision)) as (work,env):
            old,restored=owned.NAMES
            cli=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot','--batch']
            def sql(statement,db=old):
                p=subprocess.run(cli+[db],input=statement,text=True,env=env,capture_output=True,timeout=30)
                if p.returncode:raise RuntimeError(p.stderr)
                return '\n'.join(p.stdout.strip().splitlines()[1:])
            sql("""INSERT INTO send_list(id,state,type,title) VALUES
                (71,3,'text','Historical pin'),(72,3,'text','No pin'),
                (73,3,'text','Never attempted'),(74,3,'text','Incomplete pin');
                INSERT INTO bc_messages(id,broadcast_id,userid,message_id,pinned,deleted) VALUES
                (101,71,1001,11001,1,0),(102,71,9001,19001,0,0),(103,71,9002,19002,0,1),
                (104,72,1001,21001,0,0),(105,73,1001,31001,0,0),(106,74,1001,41001,0,0);
                INSERT INTO bc_jobs(broadcast_id,action,state,`offset`,ok_cnt,fail_cnt) VALUES
                (71,'pin',3,103,1,1),(73,'pin',4,0,0,0),(74,'pin',2,0,0,0);
                INSERT INTO broadcast_history_cleanup(broadcast_id,mode,actor,state,finished_at,
                    planned_recipients,planned_messages,removed_recipients,removed_messages) VALUES
                (71,2,9001,'queued',NULL,2,4,2,1),
                (72,1,9001,'queued',NULL,2,0,1,0),
                (73,2,9001,'done',NOW(),1,1,1,1),
                (74,2,9001,'revoked',NOW(),1,2,0,0);
                """)
            def snapshot(db=old):
                return [sql('SELECT '+cols+' FROM '+table+' ORDER BY id',db) for table,cols in (
                    ('bc_messages','id,broadcast_id,userid,message_id,pinned,deleted,sent_at,pinned_at,deleted_at,reply_markup'),
                    ('bc_jobs','*'),('send_list','*'),
                    ('broadcast_history_cleanup','id,broadcast_id,mode,actor,requested_at,planned_recipients,planned_messages,removed_recipients,removed_messages'))]
            before=snapshot()
            prior_states=sql('SELECT id,state,finished_at FROM broadcast_history_cleanup ORDER BY id')
            dump=subprocess.run(['mariadb-dump','--no-defaults','--protocol=SOCKET',
                '--socket='+str(work/'mysql.sock'),'-uroot','--single-transaction','--skip-lock-tables',old],
                env=env,capture_output=True,check=True,timeout=30).stdout
            for stmt in statements():sql(stmt)
            assert snapshot()==before
            assert sql("SELECT CONCAT(id,':',pin_uncertain) FROM bc_messages ORDER BY id").splitlines()==[
                '101:0','102:1','103:0','104:0','105:0','106:1']
            assert sql("SELECT CONCAT(broadcast_id,':',state,':',eligibility_version,':',finished_at IS NULL) FROM broadcast_history_cleanup ORDER BY id").splitlines()==[
                '71:reconfirm:1:0','72:queued:1:1','73:done:1:0','74:revoked:1:0']
            assert sql("SELECT id,state,finished_at FROM broadcast_history_cleanup WHERE broadcast_id<>71 ORDER BY id").splitlines()==prior_states.splitlines()[1:]
            try:sql(statements()[0])
            except RuntimeError as e:assert 'broadcast_pin_281_already_transitioned' in str(e),e
            else:raise AssertionError('migration rerun accepted')
            assert snapshot()==before
            owned.sql(work,env,'DROP DATABASE '+restored+'; CREATE DATABASE '+restored+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
            subprocess.run(cli+[restored],input=dump,env=env,capture_output=True,check=True,timeout=30)
            assert snapshot(restored)==before
            assert sql('SELECT id,state,finished_at FROM broadcast_history_cleanup ORDER BY id',restored)==prior_states
            assert sql("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND COLUMN_NAME='pin_uncertain'",restored)=='0'
            return {'status':'PASS','checks':['exact_stable_retention_transition','original_identities_flags_and_counters_preserved','historical_pin_uncertainty_conservative','legacy_deep_requires_reconfirmation','legacy_smart_and_terminal_requests_preserved','repeat_rejected_and_restore_verified']}


if __name__=='__main__':print(json.dumps(run()))
