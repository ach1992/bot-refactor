#!/usr/bin/env python3
"""Actual current backup send/schedule, private socket MariaDB and local delivery spy."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import time
import zipfile
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
DB=owned.DBS[0]
PASSWORD='synthetic_backup_\\_"_!#;%'
USER='fixture_backup'
DRIVER=r'''<?php
require $argv[1].'/src/Backup/Database.php';
use AchBot\Backup\Database as Backup;
$app=$argv[2];$mode=$argv[3];$archive=$argv[4];
if ($mode==='hold') {
    $lock=fopen(Backup\privateLockPath($app),'c+');
    if (!$lock || !flock($lock,LOCK_EX|LOCK_NB)) exit(3);
    echo "LOCK_HELD\n";fflush(STDOUT);fgets(STDIN);
    flock($lock,LOCK_UN);fclose($lock);exit;
}
$db=new mysqli('localhost','root','',getenv('FIXTURE_DB'),0,getenv('ACHBOT_MYSQLDUMP_SOCKET'));
$db->set_charset('utf8mb4');
$attempts=0;$deliveries=0;
$deliver=static function($file,$caption,$recipient) use (&$deliveries,$mode,$archive,$app) {
    $deliveries++;
    if ($recipient!=='fixture-channel' || !str_contains($caption,'📦 نسخه پشتیبان دیتابیس ربات') ||
        !is_file($file) || substr(file_get_contents($file),0,2)!=='PK' ||
        (fileperms(dirname($file))&0777)!==0700 || (fileperms($file)&0777)!==0600 ||
        file_exists(dirname($file).'/client.cnf') ||
        str_starts_with(realpath($file),realpath($app).DIRECTORY_SEPARATOR))
        {fwrite(STDERR,'fixture archive/privacy contract failed');throw new RuntimeException('fixture archive/privacy contract');}
    if (!copy($file,$archive)) throw new RuntimeException('fixture copy failed');
    return $mode!=='delivery_failure';
};
$send=static function($channel) use (&$attempts,$db,$deliver,$app) {
    $attempts++;
    return Backup\send($db,getenv('FIXTURE_USER'),getenv('FIXTURE_PASSWORD'),
        getenv('FIXTURE_DB'),$channel,$deliver,$app);
};
$result=Backup\schedule($db,'fixture-channel',$send,$app);
if ($mode==='delivery_failure' || $mode==='invalid_dump') {
    $second=Backup\schedule($db,'fixture-channel',$send,$app);
    if ($second!==false) throw new RuntimeException('fixture retry cooldown not enforced');
}
echo json_encode(['result'=>$result,'attempts'=>$attempts,'deliveries'=>$deliveries],JSON_THROW_ON_ERROR);
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    checks=[]
    with owned.owned_database() as (work,env):
        sql=lambda q:owned.sql(work,env,q,DB).strip()
        assert len(sql('SHOW TABLES').splitlines())==35
        escaped=PASSWORD.replace('\\','\\\\').replace("'","''")
        sql("CREATE USER '"+USER+"'@'localhost' IDENTIFIED BY '"+escaped+"'; GRANT ALL PRIVILEGES ON `"+DB+"`.* TO '"+USER+"'@'localhost'")
        real=shutil.which('mariadb-dump',path=env['PATH'])
        assert real
        # A genuine dump supplies valid syntax and realistic headers/trailers
        # for every deterministic malformed/truncated-output negative case.
        actual=subprocess.check_output([real,'--no-defaults','--socket='+str(work/'mysql.sock'),
            '-uroot','--routines','--events','--triggers',DB],env=env,timeout=45)
        data=work/'valid.sql';data.write_bytes(actual)
        fake=work/'synthetic-dump'
        fake.write_text("""#!/usr/bin/env python3
import os, pathlib, stat, sys
first=sys.argv[1]
assert first.startswith('--defaults-extra-file=')
conf=pathlib.Path(first.split('=',1)[1])
assert stat.S_IMODE(conf.stat().st_mode)==0o600
assert os.environ['FIXTURE_PASSWORD'] not in ' '.join(sys.argv)
mode=os.environ['FIXTURE_DUMP_MODE']
raw=pathlib.Path(os.environ['FIXTURE_VALID_SQL']).read_bytes()
if mode=='failure':
    print('Access denied '+os.environ['FIXTURE_PASSWORD'],file=sys.stderr)
    sys.exit(7)
if mode=='junk': raw=b'NOT SQL '+b'x'*2048
elif mode=='truncated': raw=raw[:raw.rfind(b'-- Dump completed on')]
elif mode=='trailing': raw+=b'NON_SQL_AFTER_COMPLETION\\n'
elif mode=='bad_hour': raw=raw[:raw.rfind(b'-- Dump completed on')]+b'-- Dump completed on 2026-10-13 24:31:51\\n'
elif mode=='bad_minute': raw=raw[:raw.rfind(b'-- Dump completed on')]+b'-- Dump completed on 2026-10-13  4:61:51\\n'
elif mode=='no_header': raw=raw.replace(b'-- MariaDB dump',b'-- Invalid dump').replace(b'-- MySQL dump',b'-- Invalid dump')
elif mode=='space_hour': raw=raw[:raw.rfind(b'-- Dump completed on')]+b'-- Dump completed on 2026-10-13  4:31:51\\n'
elif mode=='empty': raw=b''
sys.stdout.buffer.write(raw)
""")
        fake.chmod(0o700)
        driver=work/'backup.php';driver.write_text(DRIVER)
        temp=work/'private-backup-temp';temp.mkdir(mode=0o700)
        e={**env,'TMPDIR':str(temp),'FIXTURE_DB':DB,'FIXTURE_USER':USER,'FIXTURE_PASSWORD':PASSWORD,
            'ACHBOT_MYSQLDUMP_SOCKET':str(work/'mysql.sock'),'FIXTURE_VALID_SQL':str(data)}
        def due(value):
            sql("DELETE FROM setting WHERE type='LAST_BACKUP_TIME'")
            if value is not None:sql("INSERT INTO setting(type,value) VALUES('LAST_BACKUP_TIME','"+str(value)+"')")
        def timestamp():return sql("SELECT value FROM setting WHERE type='LAST_BACKUP_TIME'")
        def invoke(app,mode='success',dump='real',source=ROOT):
            archive=work/(app.name+'.zip')
            archive.unlink(missing_ok=True)
            cmd=['php',str(driver),str(source),str(app),mode,str(archive)]
            child_env={**e,'ACHBOT_MYSQLDUMP_BIN':real if dump=='real' else str(fake),
                'FIXTURE_DUMP_MODE':dump}
            result=subprocess.run(cmd,env=child_env,cwd=app,capture_output=True,text=True,timeout=45)
            assert result.returncode==0 and PASSWORD not in result.stderr and 'fixture archive/privacy contract failed' not in result.stderr,(mode,dump,result.returncode,result.stderr[-600:])
            assert not list(temp.glob('achbot-backup-[0-9a-f]*')), 'private SQL/ZIP/credential residue'
            return json.loads(result.stdout),archive
        def app(name):
            path=work/name;path.mkdir();return path
        def check_archive(path):
            with zipfile.ZipFile(path) as z:
                assert z.testzip() is None and z.namelist()==['bot_backup.sql']
                raw=z.read('bot_backup.sql')
                assert len(raw)>1000 and PASSWORD.encode() not in raw
                assert len(re.findall(rb'CREATE TABLE `[^\x60]+`',raw))==35
                assert b'-- Dump completed on' in raw
        for name in ('junk','truncated','trailing','bad_hour','bad_minute','no_header','empty','failure'):
            prior=int(time.time())-60;due(prior)
            result,archive=invoke(app(name),'invalid_dump',name)
            assert result==dict(result=False,attempts=1,deliveries=0),(name,result)
            assert timestamp()==str(prior) and not archive.exists()
            checks.append('invalid_dump_'+name+'_no_delivery_no_timestamp_advance')
        for name,dump in [('native','real'),('space_hour','space_hour')]:
            due(None)
            result,archive=invoke(app(name),dump=dump)
            assert result==dict(result=True,attempts=1,deliveries=1),result
            assert int(timestamp())>time.time()
            check_archive(archive)
            checks.append('current_'+name+'_archive_private_success')
        prior=int(time.time())-60;due(prior)
        result,archive=invoke(app('failed-delivery'),'delivery_failure')
        assert result==dict(result=False,attempts=1,deliveries=1) and timestamp()==str(prior),result
        check_archive(archive)
        checks.append('failed_delivery_no_advance_and_private_retry_cooldown')
        due(int(time.time())+3600);future=timestamp()
        result,archive=invoke(app('future'))
        assert result==dict(result=True,attempts=0,deliveries=0) and timestamp()==future and not archive.exists()
        checks.append('future_schedule_no_early_send')
        # Independent PHP process holds the exact runtime flock. The second
        # scheduler must neither send nor write its due timestamp.
        prior=int(time.time())-60;due(prior)
        shared=app('competing')
        holder=subprocess.Popen(['php',str(driver),str(ROOT),str(shared),'hold',str(work/'unused.zip')],
            cwd=shared,env=e,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            ready,_,_=select.select([holder.stdout],[],[],8)
            assert ready and holder.stdout.readline().strip()=='LOCK_HELD'
            result,archive=invoke(shared)
            assert result==dict(result=False,attempts=0,deliveries=0) and timestamp()==str(prior)
            holder.stdin.write('release\n');holder.stdin.flush()
            holder.communicate(timeout=8);assert holder.returncode==0
            result,archive=invoke(shared)
            assert result==dict(result=True,attempts=1,deliveries=1) and int(timestamp())>time.time()
            check_archive(archive)
        finally:
            if holder.poll() is None:
                holder.kill();holder.communicate(timeout=5)
        checks.append('independent_scheduler_lock_and_successful_resume')
        # Isolated negative controls: mutate only a throwaway test copy,
        # never checked-in runtime. Verify the assertions detect both bypasses.
        copied=work/'mutation-source'
        (copied/'src/Backup').mkdir(parents=True)
        shutil.copytree(ROOT/'messages',copied/'messages')
        module=copied/'src/Backup/Database.php'
        original=(ROOT/'src/Backup/Database.php').read_text()
        for name,gate,dump,mode in (
            ('validator','if (!completeSqlDump($sql)) {','junk','success'),
            ('delivery','if (!$deliver($zipPath, $caption, $channelId)) {','real','delivery_failure')):
            assert original.count(gate)==1
            # Preserve the actual delivery call so the false result is observed.
            bypass=gate.replace('if (','if (false && ',1) if name=='validator' else 'if (!$deliver($zipPath, $caption, $channelId) && false) {'
            module.write_text(original.replace(gate,bypass,1))
            due(int(time.time())-60)
            # For this deliberate violation, avoid the failure-specific
            # second-attempt assertion in the driver (it must detect success).
            if name=='delivery':
                driver.write_text(DRIVER.replace("if ($mode==='delivery_failure' || $mode==='invalid_dump') {","if ($mode==='invalid_dump') {"))
            try:
                result,archive=invoke(app('mutation-'+name),mode,dump,source=copied)
                assert result==dict(result=True,attempts=1,deliveries=1) and int(timestamp())>time.time(),result
            finally:driver.write_text(DRIVER)
            checks.append('negative_control_detects_bypassed_'+name)
    report={'complete':True,'status':'PASS','scenarios':checks,'cases':len(checks),
            'real_mariadb_dump':True,'real_zip':True,'production_operations':0}
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
