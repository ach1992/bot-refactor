#!/usr/bin/env python3
"""Actual current backup send/schedule, private socket MariaDB and local delivery spy."""
from __future__ import annotations
import argparse
import hashlib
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
namespace AchBot\Backup\Database {
    function file_get_contents($path,...$args) {
        $fault=getenv('FIXTURE_FAULT');
        if (basename($path)==='manifest.json' && $fault==='manifest_read') return false;
        $data=\file_get_contents($path,...$args);
        return basename($path)==='manifest.json' && $fault==='manifest_short' && is_string($data)?substr($data,0,-1):$data;
    }
    function file_put_contents($path,...$args) {
        if (getenv('FIXTURE_FAULT')==='checkpoint_write' && basename($path)==='manifest.tmp' &&
            is_file(dirname($path).'/manifest.json')) return false;
        return \file_put_contents($path,...$args);
    }
    function rename($from,$to,...$args) {
        if (getenv('FIXTURE_FAULT')==='checkpoint_rename' && basename($from)==='manifest.tmp' &&
            basename($to)==='manifest.json' && is_file($to)) return false;
        return \rename($from,$to,...$args);
    }
    function stream_copy_to_stream($from,$to,...$args) {
        if (getenv('FIXTURE_FAULT')==='part_write') return false;
        return \stream_copy_to_stream($from,$to,...$args);
    }
    function hash_file($algo,$path,...$args) {
        if (getenv('FIXTURE_FAULT')==='part_read' && str_contains(basename($path),'.zip.part')) return false;
        return \hash_file($algo,$path,...$args);
    }
}
namespace {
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
$attempts=0;$deliveries=0;$parts=[];
$recipient=getenv('FIXTURE_CHANNEL')?:'fixture-channel';
$deliver=static function($file,$caption,$channel) use (&$deliveries,&$parts,$mode,$archive,$app,$recipient) {
    $deliveries++;
    $multipart=str_starts_with($mode,'multipart');
    if ($channel!==$recipient || !str_contains($caption,'📦 نسخه پشتیبان دیتابیس ربات') ||
        !is_file($file) || (!$multipart && substr(file_get_contents($file),0,2)!=='PK') ||
        (fileperms(dirname($file))&0777)!==0700 || (fileperms($file)&0777)!==0600 ||
        file_exists(dirname($file).'/client.cnf') || file_exists(dirname($file).'/bot_backup.sql') ||
        str_starts_with(realpath($file),realpath($app).DIRECTORY_SEPARATOR))
        {fwrite(STDERR,'fixture archive/privacy contract failed');throw new RuntimeException('fixture archive/privacy contract');}
    if ($multipart) {
        $name=basename($file);
        if (!is_dir($archive) && !mkdir($archive,0700)) throw new RuntimeException('fixture part capture failed');
        if (!copy($file,$archive.'/'.$name)) throw new RuntimeException('fixture copy failed');
        $parts[]=['name'=>$name,'bytes'=>filesize($file),'sha256'=>hash_file('sha256',$file),'caption'=>$caption,'recipient'=>$channel];
        if ($mode==='multipart_unknown') return null;
        if ($mode==='multipart_rate') return ['ok'=>false,'error_code'=>429,'description'=>'Too Many Requests','parameters'=>['retry_after'=>180]];
        if ($mode==='multipart_wrong_ack') return ['ok'=>true,'result'=>['message_id'=>12,'chat'=>['id'=>-100999,'username'=>'other']]];
        return ['ok'=>true,'result'=>['message_id'=>12,'chat'=>['id'=>-100123,'username'=>ltrim($recipient,'@')]]];
    }
    if (!copy($file,$archive)) throw new RuntimeException('fixture copy failed');
    return $mode!=='delivery_failure';
};
$send=static function($channel) use (&$attempts,$db,$deliver,$app) {
    $attempts++;
    return Backup\send($db,getenv('FIXTURE_USER'),getenv('FIXTURE_PASSWORD'),
        getenv('FIXTURE_DB'),$channel,$deliver,$app);
};
$result=Backup\schedule($db,$recipient,$send,$app);
if ($mode==='delivery_failure' || $mode==='invalid_dump') {
    $second=Backup\schedule($db,$recipient,$send,$app);
    if ($second!==false) throw new RuntimeException('fixture retry cooldown not enforced');
}
$report=['result'=>$result,'attempts'=>$attempts,'deliveries'=>$deliveries];
if (str_starts_with($mode,'multipart')) $report['parts']=$parts;
echo json_encode($report,JSON_THROW_ON_ERROR);
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-disposable',action='store_true',required=True)
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    checks=[]
    with owned.owned_database() as (work,env):
        sql=lambda q:owned.sql(work,env,q,DB).strip()
        expected_tables=owned.current_schema_tables()
        assert set(sql('SHOW TABLES').splitlines())==expected_tables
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
        def invoke(app,mode='success',dump='real',source=ROOT,part_limit=None,recipient='fixture-channel',fault=''):
            multipart=mode.startswith('multipart')
            archive=work/(app.name+('-parts' if multipart else '.zip'))
            if not multipart:archive.unlink(missing_ok=True)
            cmd=['php',str(driver),str(source),str(app),mode,str(archive)]
            child_env={**e,'ACHBOT_MYSQLDUMP_BIN':real if dump=='real' else str(fake),
                'FIXTURE_DUMP_MODE':dump,'FIXTURE_CHANNEL':recipient,'FIXTURE_FAULT':fault}
            child_env.pop('ACHBOT_BACKUP_PART_BYTES',None)
            if part_limit is not None:child_env['ACHBOT_BACKUP_PART_BYTES']=str(part_limit)
            result=subprocess.run(cmd,env=child_env,cwd=app,capture_output=True,text=True,timeout=45)
            assert result.returncode==0 and PASSWORD not in result.stderr and 'PRIVATE_MANIFEST_SENTINEL' not in result.stderr and 'fixture archive/privacy contract failed' not in result.stderr,(mode,dump,result.returncode,result.stderr[-600:])
            assert not list(temp.glob('achbot-backup-[0-9a-f]*')), 'private SQL/ZIP/credential residue'
            return json.loads(result.stdout),archive
        def app(name):
            path=work/name;path.mkdir();return path
        def check_archive(path):
            with zipfile.ZipFile(path) as z:
                assert z.testzip() is None and z.namelist()==['bot_backup.sql']
                raw=z.read('bot_backup.sql')
                assert len(raw)>1000 and PASSWORD.encode() not in raw
                tables=re.findall(rb'^CREATE TABLE `([^\x60]+)`',raw,re.M)
                assert sorted(t.decode('ascii') for t in tables)==sorted(expected_tables)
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
        # The actual hosted upload boundary is decimal MB, and the
        # configurable part bound must never exceed it.
        plan_code=r"""require 'src/Backup/Database.php';echo json_encode([\AchBot\Backup\Database\uploadPlan(49999999),\AchBot\Backup\Database\uploadPlan(50000000),\AchBot\Backup\Database\uploadPlan(50000001),\AchBot\Backup\Database\uploadPlan(135000001)]);"""
        plan_env=dict(e);plan_env.pop('ACHBOT_BACKUP_PART_BYTES',None)
        plan=json.loads(subprocess.check_output(['php','-r',plan_code],cwd=ROOT,env=plan_env))
        assert plan==[{'part_bytes':49999999,'count':1},{'part_bytes':50000000,'count':1},
            {'part_bytes':45000000,'count':2},{'part_bytes':45000000,'count':4}],plan
        checks.append('public_upload_boundary_and_unbounded_archive_plan')

        def spool(application):
            return temp/('achbot-backup-state-'+hashlib.sha256(str(application.resolve()).encode()).hexdigest())/'pending'
        def release_cooldown(application):
            (spool(application).parent/'scheduler.lock').write_text('0')
        def manifest(application):
            pending=spool(application)
            assert pending.stat().st_mode&0o777==0o700
            assert all(p.stat().st_mode&0o777==0o600 for p in pending.iterdir())
            assert {p.name for p in pending.iterdir()}=={'archive.zip','manifest.json'}
            return json.loads((pending/'manifest.json').read_text())
        def multipart_call(application,mode='multipart_success',recipient='@fixture-channel',dump='real',fault=''):
            return invoke(application,mode,dump,part_limit=2048,recipient=recipient,fault=fault)
        prior=int(time.time())-60;due(prior)
        large=app('multipart-resume')
        first,parts=multipart_call(large)
        assert not first['result'] and first['deliveries']==1 and timestamp()==str(prior),first
        sealed=manifest(large)
        assert sealed['next']==1 and len(sealed['digests'])>1
        original_zip=(spool(large)/'archive.zip').read_bytes()
        assert hashlib.sha256(original_zip).hexdigest()==sealed['sha256']
        assert sealed['sha256'] in first['parts'][0]['caption']
        assert first['parts'][0]['bytes']<=2048
        # Pending work must not regenerate even when the dump binary is broken.
        assert multipart_call(large,dump='failure')[0]['deliveries']==0 # cooldown
        release_cooldown(large)
        failed,_=multipart_call(large,'multipart_unknown',dump='failure')
        assert failed['deliveries']==1 and not failed['result'] and timestamp()==str(prior)
        assert manifest(large)==sealed
        release_cooldown(large)
        limited,_=multipart_call(large,'multipart_rate',dump='failure')
        assert limited['parts']==failed['parts'] and manifest(large)==sealed
        assert int((spool(large).parent/'scheduler.lock').read_text())>=time.time()+170
        release_cooldown(large)
        wrong,_=multipart_call(large,'multipart_wrong_ack',dump='failure')
        assert wrong['parts']==failed['parts'] and manifest(large)==sealed
        release_cooldown(large)
        resumed,_=multipart_call(large,dump='failure')
        assert resumed['parts']==failed['parts'],(resumed,failed)
        assert resumed['result']==(len(sealed['digests'])==2)
        next_part=2
        while not resumed['result']:
            assert timestamp()==str(prior) and manifest(large)['next']==next_part
            release_cooldown(large)
            resumed,_=multipart_call(large,dump='failure')
            assert resumed['deliveries']==1
            next_part+=1
        assert next_part==len(sealed['digests']) and int(timestamp())>time.time() and not spool(large).exists()
        ordered=sorted(parts.iterdir())
        assert len(ordered)==len(sealed['digests'])
        rebuilt=b''.join(part.read_bytes() for part in ordered)
        assert rebuilt==original_zip and hashlib.sha256(rebuilt).hexdigest()==sealed['sha256']
        assert [hashlib.sha256(part.read_bytes()).hexdigest() for part in ordered]==sealed['digests']
        restored=work/'multipart-reconstructed.zip';restored.write_bytes(rebuilt);check_archive(restored)
        checks.extend(['multipart_actual_dump_reconstructs_exact_verified_zip',
            'multipart_partial_unknown_wrong_ack_and_rate_limit_resume_same_part',
            'multipart_complete_only_after_all_parts_acknowledged_and_private_cleanup'])
        # A configured destination change cannot redirect an existing snapshot.
        due(prior);changed=app('multipart-recipient')
        first,_=multipart_call(changed);old=manifest(changed)
        assert first['deliveries']==1
        release_cooldown(changed)
        second,_=multipart_call(changed,recipient='@new-channel')
        new=manifest(changed)
        assert new['recipient']=='@new-channel' and new['id']!=old['id'] and new['next']==1
        assert second['parts'][0]['recipient']=='@new-channel' and old['id'] not in second['parts'][0]['name']
        assert timestamp()==str(prior)
        shutil.rmtree(spool(changed)) # synthetic fixture cleanup only
        checks.append('multipart_destination_change_never_redirects_pending_archive')
        # Same-size corruption in an unacknowledged part is detected before
        # delivery. The real operator is not falsely told backup succeeded.
        due(prior);corrupt=app('multipart-corruption');multipart_call(corrupt)
        before=manifest(corrupt);archive=spool(corrupt)/'archive.zip'
        with archive.open('r+b') as f:
            f.seek(before['part_bytes']);byte=f.read(1);f.seek(before['part_bytes']);f.write(bytes([byte[0]^1]))
        release_cooldown(corrupt)
        rejected,_=multipart_call(corrupt,dump='failure')
        assert rejected['deliveries']==0 and not rejected['result'] and not spool(corrupt).exists() and timestamp()==str(prior)
        release_cooldown(corrupt)
        recovered,_=multipart_call(corrupt)
        assert recovered['deliveries']==1 and manifest(corrupt)['id']!=before['id']
        shutil.rmtree(spool(corrupt))
        checks.append('multipart_same_size_corruption_never_acknowledged')
        due(prior);lost=app('multipart-lost');multipart_call(lost)
        before=manifest(lost);(spool(lost)/'archive.zip').unlink()
        release_cooldown(lost)
        recovered,_=multipart_call(lost)
        assert recovered['deliveries']==1 and manifest(lost)['id']!=before['id'] and timestamp()==str(prior)
        shutil.rmtree(spool(lost))
        checks.append('multipart_missing_archive_rebuilt_without_mixing_ids')
        # Interrupted staging (no manifest and no sends) may be discarded safely.
        due(prior);staging=app('multipart-staging')
        pending=spool(staging);pending.parent.mkdir(mode=0o700);pending.mkdir(mode=0o700)
        (pending/'archive.zip').write_bytes(b'interrupted');(pending/'archive.zip').chmod(0o600)
        recovered,_=multipart_call(staging)
        assert recovered['deliveries']==1 and manifest(staging)['next']==1
        shutil.rmtree(pending)
        checks.append('multipart_interrupted_staging_rebuilt_without_old_delivery')
        # A symlink is not a private spool. No outside file can be read or removed.
        due(prior);unsafe=app('multipart-unsafe');pending=spool(unsafe);pending.parent.mkdir(mode=0o700)
        outside=work/'outside-fixture';outside.mkdir();(outside/'sentinel').write_text('preserve')
        pending.symlink_to(outside,target_is_directory=True)
        rejected,_=multipart_call(unsafe)
        assert not rejected['result'] and rejected['deliveries']==0 and (outside/'sentinel').read_text()=='preserve'
        pending.unlink()
        checks.append('multipart_unsafe_spool_rejected_without_outside_mutation')
        # R4: the actual scheduler must retire only confirmed-invalid owned
        # checkpoints, preserve uncertain I/O, and complete a verified new or
        # resumed snapshot without advancing the due timestamp prematurely.
        def finish_snapshot(application,part_dir,state,result):
            while not result['result']:
                assert timestamp()==str(prior)
                release_cooldown(application)
                result,_=multipart_call(application,dump='failure')
                assert result['deliveries']==1,result
            assert int(timestamp())>time.time() and not spool(application).exists()
            names=sorted(p for p in part_dir.iterdir() if state['id'] in p.name)
            assert len(names)==len(state['digests'])
            assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in names]==state['digests']
            restored=work/(application.name+'-restored.zip')
            restored.write_bytes(b''.join(p.read_bytes() for p in names))
            assert hashlib.sha256(restored.read_bytes()).hexdigest()==state['sha256']
            check_archive(restored)

        for fault in ('invalid_json','invalid_structure','invalid_progress'):
            due(prior);application=app('manifest-'+fault)
            first,parts=multipart_call(application);old=manifest(application)
            pending=spool(application);checkpoint=pending/'manifest.json'
            if fault=='invalid_json':
                checkpoint.write_text('{"private":"PRIVATE_MANIFEST_SENTINEL"')
            elif fault=='invalid_structure':
                checkpoint.write_text(json.dumps({**old,'digests':['PRIVATE_MANIFEST_SENTINEL']}))
            else:
                checkpoint.write_text(json.dumps({**old,'next':len(old['digests'])+1}))
            release_cooldown(application)
            rejected,_=multipart_call(application,dump='failure')
            assert rejected['deliveries']==0 and not rejected['result'] and timestamp()==str(prior),rejected
            assert not pending.exists()
            release_cooldown(application)
            fresh,_=multipart_call(application);new=manifest(application)
            assert new['id']!=old['id'] and new['next']==1 and fresh['deliveries']==1
            assert all(old['id'] not in part['name'] for part in fresh['parts'])
            finish_snapshot(application,parts,new,fresh)
            checks.append('multipart_manifest_'+fault+'_rebuilds_and_completes')

        for fault in ('manifest_read','manifest_short','checkpoint_write','checkpoint_rename','part_write','part_read'):
            due(prior);application=app('fault-'+fault)
            first,parts=multipart_call(application);state=manifest(application)
            pending=spool(application);checkpoint=pending/'manifest.json'
            original=checkpoint.read_bytes();original_archive=(pending/'archive.zip').read_bytes()
            release_cooldown(application)
            failed,_=multipart_call(application,dump='failure',fault=fault)
            acknowledged_before_checkpoint=fault.startswith('checkpoint_')
            assert not failed['result'] and failed['deliveries']==int(acknowledged_before_checkpoint),failed
            assert timestamp()==str(prior) and checkpoint.read_bytes()==original
            assert (pending/'archive.zip').read_bytes()==original_archive
            assert not list(pending.glob('backup-*.zip.part*'))
            release_cooldown(application)
            resumed,_=multipart_call(application,dump='failure')
            assert resumed['deliveries']==1
            assert resumed['parts'][0]['sha256']==state['digests'][state['next']]
            assert state['id'] in resumed['parts'][0]['name']
            if acknowledged_before_checkpoint: assert failed['parts']==resumed['parts']
            finish_snapshot(application,parts,state,resumed)
            checks.append('multipart_'+fault+'_preserves_checkpoint_and_completes')

        # Invalid content does not grant authority to delete an unknown child.
        due(prior);application=app('manifest-unknown-child')
        first,parts=multipart_call(application);old=manifest(application)
        pending=spool(application);checkpoint=pending/'manifest.json'
        checkpoint.write_text('{"private":"PRIVATE_MANIFEST_SENTINEL"')
        sentinel=pending/'unowned.txt';sentinel.write_text('preserve');sentinel.chmod(0o600)
        old_archive=(pending/'archive.zip').read_bytes()
        release_cooldown(application)
        rejected,_=multipart_call(application,dump='failure')
        assert not rejected['result'] and rejected['deliveries']==0 and timestamp()==str(prior)
        assert sentinel.read_text()=='preserve' and (pending/'archive.zip').read_bytes()==old_archive
        assert checkpoint.read_text()=='{"private":"PRIVATE_MANIFEST_SENTINEL"'
        sentinel.unlink() # authorized disposable fixture correction only
        release_cooldown(application)
        fresh,_=multipart_call(application);new=manifest(application)
        assert new['id']!=old['id']
        finish_snapshot(application,parts,new,fresh)
        checks.append('multipart_invalid_manifest_unsafe_child_preserved_until_resolution')
        # Exercise actual default-sized parts, not merely a scaled limit.
        boundary=work/'boundary';boundary.mkdir(mode=0o700)
        payload=boundary/'fixture.dat'
        with payload.open('wb') as stream: stream.truncate(50_000_001)
        zpath=boundary/'synthetic.zip'
        with zipfile.ZipFile(zpath,'w',compression=zipfile.ZIP_STORED) as z:
            z.write(payload,'fixture.dat')
        zpath.chmod(0o600)
        expected=hashlib.sha256(zpath.read_bytes()).hexdigest()
        code=r"""
        require $argv[1].'/src/Backup/Database.php';
        use AchBot\Backup\Database as B;
        umask(0077);$path=$argv[2];$dir=$argv[3];$size=filesize($path);
        $plan=B\uploadPlan($size);
        $state=B\stageMultipart($dir,$path,$size,$plan,'fixture','-100123');
        $parts=[];$deliver=static function($file,$caption,$recipient) use (&$parts,$argv) {
            $parts[]=['bytes'=>filesize($file),'timeout'=>B\uploadTimeout($file)];
            copy($file,$argv[4].'/'.basename($file));
            return ['ok'=>true,'result'=>['message_id'=>count($parts),'chat'=>['id'=>-100123]]];
        };
        $a=B\deliverMultipart($dir,$state,$deliver,'-100123');
        $b=B\resumeMultipart($dir,$deliver,'-100123');
        echo json_encode(['first'=>$a,'last'=>$b,'parts'=>$parts,'sha256'=>$state['sha256']]);
        """
        output=boundary/'parts';output.mkdir()
        boundary_env=dict(plan_env);boundary_env.pop('ACHBOT_BACKUP_UPLOAD_TIMEOUT_SECONDS',None)
        result=json.loads(subprocess.check_output(['php','-r',code,'--',str(ROOT),str(zpath),str(boundary/'pending'),str(output)],env=boundary_env,cwd=ROOT,timeout=45))
        assert result['first'] is False and result['last'] is True and result['sha256']==expected
        assert len(result['parts'])==2 and result['parts'][0]['bytes']==45_000_000
        assert all(part['bytes']<=50_000_000 and part['timeout']>=20 for part in result['parts'])
        restored=boundary/'restored.zip'
        with restored.open('wb') as dest:
            for part in sorted(output.iterdir()):
                with part.open('rb') as src: shutil.copyfileobj(src,dest)
        assert hashlib.sha256(restored.read_bytes()).hexdigest()==expected and not (boundary/'pending').exists()
        with zipfile.ZipFile(restored) as z: assert z.testzip() is None and z.getinfo('fixture.dat').file_size==50_000_001
        checks.append('multipart_actual_zip_above_50mb_default_limit_and_reconstruction')
        # Isolated negative controls: mutate only a throwaway test copy,
        # never checked-in runtime. Verify the assertions detect both bypasses.
        copied=work/'mutation-source'
        (copied/'src/Backup').mkdir(parents=True)
        shutil.copytree(ROOT/'messages',copied/'messages')
        shutil.copy2(ROOT/'src/Backup/Multipart.php',copied/'src/Backup/Multipart.php')
        module=copied/'src/Backup/Database.php'
        original=(ROOT/'src/Backup/Database.php').read_text()
        for name,gate,dump,mode in (
            ('validator','if (!completeSqlDump($sql)) {','junk','success'),
            ('delivery',"if ($result!==true) {\n            reportFailure('telegram_upload_failed');",'real','delivery_failure')):
            assert original.count(gate)==1
            # Preserve the actual delivery call so the false result is observed.
            bypass=gate.replace('if (','if (false && ',1) if name=='validator' else gate.replace('if ($result!==true)', 'if ($result!==true && false)',1)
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
