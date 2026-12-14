"""Shared private socket-only MariaDB fixture for current source tests.

All ordinary fixtures load the canonical current schema. Negative tests
explicitly damage only their own disposable database.
"""
from __future__ import annotations
import contextlib
import os
import pwd
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
NAMES=['achbot_v4_old','achbot_v4_new']
SEED="""
INSERT INTO users (userid,name,username,wallet,date,isAdmin,first_start) VALUES
(1001,'Fixture','fixture_user',50000,'1700000000',0,'sent'),
(9001,'Fixture Admin','fixture_admin',0,'1700000000',0,'sent'),
(9002,'Fixture Delegate','fixture_delegate',0,'1700000000',1,'sent');
INSERT INTO setting (id,type,value) VALUES (50,'TICKETS_CATEGORY','Technical');
INSERT INTO chats (id,user_id,create_date,title,category,state,rate) VALUES(7,1001,1700000000,'Existing fixture','Technical',0,0);
INSERT INTO chats_info (id,chat_id,sent_date,msg_type,text) VALUES (70,7,1700000000,'USER','Existing message');
"""

def historical_seed(source: str) -> str:
    """Load the historical fixture's literal seed without executing old code."""
    import ast
    tree=ast.parse(source)
    return next(ast.literal_eval(node.value) for node in tree.body
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SEED' for t in node.targets))


def seed_at_revision(revision: str) -> str:
    return historical_seed(subprocess.check_output(
        ['git','show',revision+':tools/database_fixture.py'],cwd=ROOT,text=True))


def normalized_create_table(ddl: str):
    """Compare exact SHOW CREATE definitions, ignoring counter and CHECK order.

    The legacy mysql batch driver escapes newlines; the raw driver does not.
    Constraint names and complete expressions still participate in equality.
    AUTO_INCREMENT preservation is asserted separately by migration fixtures.
    """
    import re
    ddl=re.sub(r' AUTO_INCREMENT=\d+','',ddl).strip()
    lines=ddl.splitlines() if '\n' in ddl else ddl.split(r'\n')
    checks=[line.rstrip(',') for line in lines if re.match(r'^  CONSTRAINT `[^`]+` CHECK ',line)]
    rest=[line for line in lines if not re.match(r'^  CONSTRAINT `[^`]+` CHECK ',line)]
    return rest,sorted(checks)


def owned_table_file_metrics(work:Path,db:str,table:str,metadata:dict) -> dict:
    """Measure an owned file separately from MariaDB's metadata observation.

    InnoDB can allocate/extend a tablespace in the background, and metadata
    and stat are not one atomic sample. Keep both observations, but use the
    filesystem's actual length and allocated blocks for physical metrics.
    An inconsistent table identity/layout is still a hard failure.
    """
    assert (work/'.achbot-access-db').is_file() and db in NAMES
    assert metadata['schema']==db and metadata['table']==table
    assert metadata['engine']=='InnoDB' and metadata['layout']=='file_per_table',metadata
    path=Path(metadata['filename'])
    if not path.is_absolute():path=work/'data'/path
    assert path.resolve()==(work/'data'/db/(table+'.ibd')).resolve(),metadata
    st=path.stat()
    observed_file=int(metadata['file_bytes'])
    observed_allocated=int(metadata['allocated_bytes'])
    assert st.st_size>0 and st.st_blocks>=0 and observed_file>0 and observed_allocated>=0,metadata
    return {'file_bytes':st.st_size,'allocated_bytes':st.st_blocks*512,
        'metadata_file_bytes':observed_file,'metadata_allocated_bytes':observed_allocated,
        'metadata_matches_filesystem':observed_file==st.st_size and observed_allocated==st.st_blocks*512}


def latency_distribution(samples):
    """Nearest-rank percentiles with actual sample count and observed range."""
    import math
    values=sorted(samples)
    assert values and all(math.isfinite(x) and x>=0 for x in values)
    return dict(n=len(values),**{f'p{p}_ms':round(values[math.ceil(p/100*len(values))-1],4)
        for p in (50,95,99)},min_ms=round(values[0],4),max_ms=round(values[-1],4))


def owned_resource_measurement(w,env,db,resources):
    """Sample existing isolated migration subprocess and MariaDB resource costs."""
    import resource
    assert (w/'.achbot-access-db').is_file() and db in NAMES
    def sql(q):return sql_command(w,env,q,db).strip()
    def file_bytes(directory,exclude=()):
        total=0
        for path in directory.rglob('*'):
            if any(base==path or base in path.parents for base in exclude):continue
            try:
                if path.is_file():total+=path.stat().st_blocks*512
            except FileNotFoundError:pass
        return total
    db_pid=int((w/'mysql.pid').read_text())
    def rss_bytes(pid,key):
        try:
            for line in Path(f'/proc/{pid}/status').read_text().splitlines():
                if line.startswith(key+':'):return int(line.split()[1])*1024
        except (FileNotFoundError,ProcessLookupError):pass
        return 0
    status_names=('Created_tmp_tables','Created_tmp_disk_tables','Innodb_os_log_written','Innodb_data_written')
    def server_status():
        rows=sql("SHOW GLOBAL STATUS WHERE Variable_name IN ("+','.join("'"+k+"'" for k in status_names)+")")
        return {k:int(v) for line in rows.splitlines() for k,v in [line.split('\t')]}
    def measured_run(cmd,child_env,label,stdin=None):
        # Linux process samples and actual owned workspace/data file
        # allocations, plus MariaDB counters. Unlinked temporary files
        # and between-sample peaks are not measured file allocations.
        tmpdir=Path(sql('SELECT @@tmpdir')).resolve()
        assert tmpdir==w or w in tmpdir.parents
        db_before=server_status()
        with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
            start=time.monotonic();usage=resource.getrusage(resource.RUSAGE_CHILDREN)
            initial=file_bytes(w/'data');peak=initial
            nondata_initial=file_bytes(w,exclude=(w/'data',))
            nondata_peak=nondata_initial;rss=0
            db_rss_initial=rss_bytes(db_pid,'VmRSS');db_rss_peak=db_rss_initial
            proc=subprocess.Popen(cmd,env=child_env,stdin=stdin,stdout=out,stderr=err)
            while proc.poll() is None:
                rss=max(rss,rss_bytes(proc.pid,'VmHWM'))
                db_rss_peak=max(db_rss_peak,rss_bytes(db_pid,'VmRSS'))
                peak=max(peak,file_bytes(w/'data'))
                nondata_peak=max(nondata_peak,file_bytes(w,exclude=(w/'data',)))
                if time.monotonic()-start>600:
                    proc.kill();proc.wait();raise RuntimeError('disposable measurement timed out')
                time.sleep(.025)
            end=resource.getrusage(resource.RUSAGE_CHILDREN);seconds=time.monotonic()-start
            db_after=server_status()
            resources[label]={'seconds':seconds,'peak_rss_bytes_sampled':rss,
                'db_rss_initial_bytes':db_rss_initial,'db_rss_peak_bytes_sampled':db_rss_peak,
                'data_bytes_initial':initial,'data_bytes_peak_sampled':peak,
                'nondata_bytes_initial':nondata_initial,'nondata_bytes_peak_sampled':nondata_peak,
                'server_status_delta':{key:db_after[key]-value for key,value in db_before.items() if key in db_after},
                'cpu_user_seconds':end.ru_utime-usage.ru_utime,'cpu_system_seconds':end.ru_stime-usage.ru_stime}
            out.seek(0);err.seek(0)
            return subprocess.CompletedProcess(cmd,proc.returncode,out.read().decode(),err.read().decode())
    return measured_run

def owned_table_inventory(w,env,db,tables):
    def sql(q,db):return sql_command(w,env,q,db).strip()
    sql('ANALYZE TABLE '+','.join(tables),db)
    fields=('schema','table','engine','estimated_rows','data_bytes','index_bytes','free_bytes','space','file_bytes','allocated_bytes','filename','layout')
    rows=[dict(zip(fields,line.split('\t'),strict=True)) for line in sql((ROOT/'tools/storage_reclaim_inventory.sql').read_text(),db).splitlines()]
    result={}
    for row in rows:
        if row['table'] not in tables:continue
        physical=owned_table_file_metrics(w,db,row['table'],row)
        result[row['table']]={**{key:int(row[key]) for key in
            ('estimated_rows','data_bytes','index_bytes','free_bytes')},**physical}
    assert set(result)==set(tables)
    return result


def current_schema_tables() -> set[str]:
    """Use the exact canonical DDL projection, never a copied table count."""
    from payment_readiness_preflight import schema_contract
    return set(schema_contract())


def current_table_ddl(name):
    """Exact canonical table definition for a deliberately partial fixture."""
    import re
    source=(ROOT/'database/current-schema.sql').read_text()
    match=re.search(r"CREATE TABLE `"+re.escape(name)+r"` \(.*?\n\) ENGINE=.*?;",source,re.S)
    if match is None:
        raise ValueError('Unknown current table: '+name)
    return match.group()


@contextlib.contextmanager
def owned_database(schema_path=ROOT/'database/current-schema.sql', *, databases=tuple(NAMES), seed_sql=None):
    # Use two databases only for suites that exercise cross-database behavior.
    databases=tuple(databases)
    if len(set(databases))!=len(databases) or not set(databases)<=set(NAMES):
        raise ValueError('Unexpected disposable fixture database selection')
    if seed_sql is None:
        if databases and schema_path.resolve()!=(ROOT/'database/current-schema.sql').resolve():
            raise ValueError('Historical fixture schema requires its explicit matching seed')
        seed_sql=SEED
    for tool in ['mariadb-install-db','mariadbd','mariadb','php']:
        if not shutil.which(tool):raise RuntimeError('Missing existing prerequisite: '+tool)
    env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'LANG':'C.UTF-8','HOME':'/nonexistent'}
    with tempfile.TemporaryDirectory(prefix='achbot-access-native-') as tmp:
        d=Path(tmp);(d/'data').mkdir();(d/'tmp').mkdir()
        (d/'.achbot-access-db').write_text('achbot-current-fixture-only\n')
        # Bootstrap runs alongside other disposable MariaDB fixtures. The
        # server receives a private --tmpdir below; its bootstrap needs the
        # same isolation or concurrent mysql.tmp_* DDL may collide in /tmp.
        env['TMPDIR']=str(d/'tmp')
        with (d/'process.log').open('wb') as log:
            user=pwd.getpwuid(os.getuid()).pw_name
            try:
                subprocess.run(['mariadb-install-db','--no-defaults','--datadir='+str(d/'data'),
                    '--auth-root-authentication-method=normal','--skip-test-db','--user='+user,
                    '--tmpdir='+str(d/'tmp')],
                    env=env,check=True,stdout=log,stderr=log,timeout=45)
            except subprocess.CalledProcessError as error:
                log.flush()
                raise RuntimeError('Disposable MariaDB bootstrap failed (exit '+
                    str(error.returncode)+'): '+
                    (d/'process.log').read_text(errors='replace')[-6000:]) from error
            cmd=['mariadbd','--no-defaults','--datadir='+str(d/'data'),'--socket='+str(d/'mysql.sock'),
                '--pid-file='+str(d/'mysql.pid'),'--log-error='+str(d/'server.log'),'--skip-networking','--skip-name-resolve',
                '--innodb-buffer-pool-size=32M','--innodb-log-file-size=8M','--key-buffer-size=8M','--aria-pagecache-buffer-size=8M',
                '--max-connections=10','--tmpdir='+str(d),'--user='+user]
            server=subprocess.Popen(cmd,env=env,stdout=log,stderr=log)
            client=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(d/'mysql.sock'),'-uroot','--batch']
            try:
                for _ in range(100):
                    if server.poll() is not None:
                        log_path=d/'server.log'
                        detail=log_path.read_text(errors='replace')[-2500:] if log_path.exists() else 'no server log'
                        raise RuntimeError('Owned fixture exited before readiness: '+detail)
                    if (d/'mysql.sock').exists() and subprocess.run(client+['-e','SELECT 1'],env=env,capture_output=True,timeout=3).returncode==0:break
                    time.sleep(.1)
                else:raise RuntimeError('Owned fixture not ready')
                sql=schema_path.read_bytes()+seed_sql.encode() if databases else b''
                for name in databases:
                    subprocess.run(client+['-e','CREATE DATABASE '+name+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'],env=env,check=True,capture_output=True,timeout=5)
                    # MariaDB DDL on a shared development VM may briefly be
                    # I/O-bound. A 10-second subprocess timeout incorrectly
                    # classified slow fixture initialization as product failure.
                    subprocess.run(client+[name],input=sql,env=env,check=True,capture_output=True,timeout=30)
                yield d,env
            finally:
                if server.poll() is None:server.terminate()
                try:server.wait(timeout=10)
                except subprocess.TimeoutExpired:server.kill();server.wait(timeout=5)


def apply_current_adjacent_migration(work:Path,env:dict,dbname:str):
    """Advance a disposable predecessor fixture using the declared release-owned transition."""
    import json
    assert (work/'.achbot-access-db').is_file() and (work/'mysql.sock').is_socket()
    # Compare original service bytes across the additive completion-clock
    # migration. A checksum across different DDL is not a data proof.
    originals={}
    for table in ('service_operations','pays','payment_attempts','discount_redemptions','setting'):
        columns=surviving_table_columns(work,env,dbname,table,set())
        originals[table]=(columns,table_value_projection(work,env,dbname,table,columns))
    transition=json.loads((ROOT/'update/transition.json').read_text())
    migration=transition['migration']
    assert migration == 'update/migration.php', transition
    code = r"""
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$db=new mysqli('localhost','root','',$argv[2],0,$argv[1]);
$db->set_charset('utf8mb4');$db->query("SET time_zone='+00:00'");
$m=require $argv[3];
if (($m['inspect'])($db)!=='before') throw new RuntimeException('fixture_predecessor_schema');
($m['apply'])($db);
if (($m['inspect'])($db)!=='after') throw new RuntimeException('fixture_target_schema');
echo 'PASS';
"""
    result=subprocess.run(['php','-r',code,str(work/'mysql.sock'),dbname,str(ROOT/migration)],
        env=env,capture_output=True,text=True,timeout=60)
    assert result.returncode==0 and result.stdout=='PASS' and not result.stderr,(result.stdout,result.stderr)
    for table,(columns,values) in originals.items():
        assert table_value_projection(work,env,dbname,table,columns)==values,table
    # New clocks on migrated originals remain unobserved, never inferred
    # from a receipt's current state or mutable timestamp.
    for table,predicate in (
        ('pays','local_transition_known<>0 OR local_expired_at_us IS NOT NULL OR local_declined_at_us IS NOT NULL OR local_declined_by IS NOT NULL'),
        ('payment_attempts','issued_at_us IS NOT NULL OR local_verified_at_us IS NOT NULL')):
        assert sql_command(work,env,'SELECT COUNT(*) FROM '+table+' WHERE '+predicate,dbname).strip()=='0',table
    assert sql_command(work,env,'SELECT COUNT(*) FROM service_operations WHERE successful_at_us IS NOT NULL',dbname).strip()=='0'
    assert sql_command(work,env,'SELECT COUNT(*) FROM discount_redemptions WHERE recovery_order_at IS NULL',dbname).strip()=='0'
    assert sql_command(work,env,'SELECT COUNT(*) FROM discount_redemptions WHERE award_key IS NOT NULL OR award_state IS NOT NULL OR award_active_key IS NOT NULL OR service_reward_toman IS NOT NULL',dbname).strip()=='0'

def sql_command(work:Path,env:dict,sql:str,dbname=None):
    # Older MariaDB clients may default to utf8mb3 despite a utf8mb4 schema.
    # Pin the same encoding as the application for both input and readback.
    cmd=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),
         '-uroot','--batch','--skip-column-names','--raw']
    if dbname:cmd.append(dbname)
    cmd+=['-e',sql]
    p=subprocess.run(cmd,env=env,capture_output=True,timeout=15)
    if p.returncode:raise RuntimeError('Isolated MariaDB SQL failed: '+p.stderr.decode(errors='replace')[:600])
    return p.stdout.decode()



def surviving_table_columns(work,env,database,table,retired):
    # Capture the predecessor projection once, not after additive DDL.
    columns=sql_command(work,env,"SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='"+table+"' ORDER BY ORDINAL_POSITION",database).splitlines()
    return [column for column in columns if column not in retired]


def table_value_projection(work,env,database,table,columns):
    # Hex and explicit NULL preserve original bytes, including whitespace.
    expressions=','.join("IFNULL(HEX(CAST(`"+column+"` AS BINARY)),'NULL')" for column in columns)
    return sql_command(work,env,'SELECT '+expressions+' FROM '+table+' ORDER BY id',database).rstrip('\n')


def payment_transition_values(work,env,database):
    return {table:table_value_projection(work,env,database,table,columns) for table,columns in (
        ('pays',('id','local_transition_known','local_expired_at_us','local_declined_at_us','local_declined_by')),
        ('payment_attempts',('id','issued_at_us','local_verified_at_us')))}


def renewal_consent_values(work,env,database):
    return table_value_projection(work,env,database,'orders_list',
        ('id','auto_renew_since_us','auto_renew_start_known'))


def apply_and_verify_renewal_consent_migration(work,env,database):
    # The original fields are compared independently by the caller. Check
    # every new value, the observed baseline against database UTC, and both
    # positive and negative source eligibility in these migration fixtures.
    def sql(query):return sql_command(work,env,query,database).rstrip('\n')
    observed=dict(row.split('\t') for row in sql(
        "SELECT id,COALESCE(status=1 AND BINARY autoRenew='on',0) FROM orders_list ORDER BY id").splitlines())
    assert set(observed.values())=={'0','1'},observed
    clock="SELECT TIMESTAMPDIFF(MICROSECOND,'1970-01-01 00:00:00',UTC_TIMESTAMP(6))"
    before=int(sql(clock))
    apply_current_adjacent_migration(work,env,database)
    after=int(sql(clock))
    migrated=[row.split('\t') for row in sql(
        "SELECT id,IFNULL(auto_renew_since_us,'NULL'),auto_renew_start_known FROM orders_list ORDER BY id").splitlines()]
    assert [row[0] for row in migrated]==list(observed)
    for ident,since,known in migrated:
        assert known=='0',(ident,known)
        if observed[ident]=='1':
            assert since!='NULL' and before<=int(since)<=after,(ident,since,before,after)
        else:
            assert since=='NULL',(ident,since)
    return renewal_consent_values(work,env,database)


# Only test database identity; keep both fixture names for paired proofs.
DBS=tuple(NAMES)
SIDE=DBS
sql=sql_command

def restore_empty_fixture(work,env,db):
    """Recreate only an owned fixture schema after deliberate DDL damage."""
    if db not in NAMES or not (work/'.achbot-access-db').is_file():
        raise ValueError('Not an owned fixture database')
    sql(work,env,'DROP DATABASE '+db+'; CREATE DATABASE '+db+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    cli=['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),'-uroot',db]
    p=subprocess.run(cli,input=(ROOT/'database/current-schema.sql').read_bytes()+SEED.encode(),
                     env=env,capture_output=True,timeout=30)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[:600])


def seed(work,env,url,*,databases=DBS):
    for db in databases:
        sql(work,env,'DELETE FROM orders_list WHERE id=91; DELETE FROM server_config WHERE id IN (2,3,4); DELETE FROM server_plans WHERE id=7;',db)
        for ident,typ in [(2,'pasarguard'),(3,'sanaei'),(4,'alireza')]:
            safe=url.replace("'","''")
            sql(work,env,f"INSERT INTO server_config (id,panel_url,type,username,password,sub_links) VALUES ({ident},'{safe}','{typ}','fixture-admin','fixture-password','');",db)
        sql(work,env,"INSERT INTO server_plans (id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (7,1,3,'Fixture',2592000,2147483648,100,'description',1,'fixture','[2,5]');",db)
        sql(work,env,"INSERT INTO orders_list (id,userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES (91,1001,REPEAT('a',30),7,3,'fixture-user','fixture-uuid',1800000100,'[\"vless://fixture\"]',100,1,'fixture');",db)

def init(work:Path,env:dict,url:str,*,databases=SIDE):
    for db in databases:
        # All tables are fixture-owned; delete dependents before their sources.
        sql(work,env,'SET FOREIGN_KEY_CHECKS=0; DELETE FROM payment_followup_attempts; DELETE FROM payment_followup_intents; DELETE FROM payment_delivery_attempts; DELETE FROM payment_delivery_parts; DELETE FROM payment_delivery_intents; DELETE FROM payment_message_refs; DELETE FROM payment_transactions; DELETE FROM payment_attempts; DELETE FROM referral_awards; DELETE FROM service_mutations; DELETE FROM service_effects; DELETE FROM discount_redemptions; DELETE FROM discount_allowance_adjustments; DELETE FROM service_operations; DELETE FROM wallet_adjustments; DELETE FROM wallet_entries; DELETE FROM orders_list; DELETE FROM pays; DELETE FROM server_plans; DELETE FROM server_info; DELETE FROM server_categories; SET FOREIGN_KEY_CHECKS=1; UPDATE users SET step=\'none\', freetrial=NULL, temp=NULL, wallet=50000, is_agent=0, discount_percent=NULL;',db)
    seed(work,env,url,databases=databases)
    sqls="""
DELETE FROM orders_list;
INSERT INTO server_info (id,title,ucount,remark,flag,active,state)
 VALUES (2,'Fixture purchase server','10','buyfixture','',1,1);
INSERT INTO server_categories (id,title,parent,active)
 VALUES (1,'Fixture category',0,1);
UPDATE server_plans SET server_id=2,catid=1,price=100,
 duration_seconds=2592000,volume_bytes=2147483648,active=1,provider_group_ids='[2,5]' WHERE id=7;
INSERT INTO server_plans (id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
 VALUES (8,1,2,'Free fixture',2592000,2147483648,0,'fixture-free',1,'fixture','[2,5]');
UPDATE users SET is_agent=1, discount_percent='{"normal":10,"plans":{},"servers":{}}', wallet=50000 WHERE userid=9002;
"""
    for db in databases:sql(work,env,sqls,db)
