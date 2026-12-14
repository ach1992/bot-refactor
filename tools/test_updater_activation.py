#!/usr/bin/env python3
"""Owned adjacent activation/migration fixtures. No published fixture release,
provider calls, real customer data, global web-server changes or host deployment.

--http requires nginx, php-fpm and openssl for actual isolated HTTPS/OPcache.
Default CI runs the same DB snapshot/migration and exact restore boundary.
"""
from __future__ import annotations
import argparse
import contextlib
import concurrent.futures
import copy
import fcntl
import hashlib
import hmac
import http.cookiejar
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import database_fixture as owned
import package_current

ROOT=Path(__file__).resolve().parents[1]
SECRET='Synthetic_Updater_Only_Webhook_2026'
MERCHANT='owned-updater-fixture-ipn'
MIGRATION=r'''<?php
if (PHP_SAPI!=='cli' || realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {
    http_response_code(404);exit;
}
return [
    'inspect'=>static function(mysqli $db):string {
        $exists=(int)$db->query("SELECT COUNT(*) FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users'
            AND COLUMN_NAME='updater_fixture_mark'")->fetch_row()[0];
        if (!$exists) return 'before';
        return (int)$db->query("SELECT COUNT(*) FROM users WHERE updater_fixture_mark<>1")->fetch_row()[0]===0
            ?'after':'partial';
    },
    'apply'=>static function(mysqli $db):void {
        $db->query('ALTER TABLE users ADD COLUMN updater_fixture_mark INT NOT NULL DEFAULT 0');
        /* FIXTURE_EFFECT */
        $db->query('UPDATE users SET updater_fixture_mark=1');
    },
];
'''
PREPARE=r'''require $argv[1].'/src/Updater/Preparation.php';
use AchBot\Updater\{Instance,Storage,Database,RuntimeFiles,Package};
$root=$argv[2];$before=json_decode(file_get_contents($argv[3]),true,512,JSON_THROW_ON_ERROR);
$after=json_decode(file_get_contents($argv[4]),true,512,JSON_THROW_ON_ERROR);
$stage=$argv[5];$id=$argv[6];
$instance=Instance::read($root);$storage=new Storage($root,true);
$storage->qualifyPrivacy($instance->url);$storage->enableGate();
$db=Database::read($root)->connect();
$prior=$storage->read('installed.json');
if (($prior['manifest']['candidate']??null)!==$before['candidate'])
    $prior=['tag'=>'v99.0.0','release_id'=>9900,'manifest'=>$before,'legacy'=>false,
        'actual_schema'=>Database::schema($db)];
$db->close();
Package::transition($after['manifest'],$prior['tag']);
RuntimeFiles::prepare($root,$before,$after['manifest']);
$opDir=$storage->operation($id,true);
if (!rename($stage,$opDir.'/stage') || !mkdir($opDir.'/backup',0700))
    throw new RuntimeException('fixture_stage_failed');
$modes=RuntimeFiles::backup($root,$before,$opDir.'/backup');
$storage->write('installed.json',$prior);
$storage->write('operation.json',['id'=>$id,'phase'=>'prepared','target'=>$after['tag'],
    'before'=>$prior,'after'=>$after,'backup_modes'=>$modes,'updated_at'=>gmdate('c')]);
echo "prepared";
'''
RESERVE=r'''require $argv[1].'/src/Finance/HostedReceipt.php';
require $argv[2].'/baseInfo.php';
$db=new mysqli('localhost',$dbUserName,$dbPassword,$dbName);$db->set_charset('utf8mb4');
$db->begin_transaction();
$id=(int)$db->query("SELECT id FROM pays WHERE hash_id='updater-first-ipn'")->fetch_row()[0];
$r=achbotHostedReceiptReserveLocked($db,$id,1001,'nowpayments',null,
    ['usd'=>'2.05','local_price'=>100],'owned-fixture-merchant',$argv[3]);
if ($r['status']!=='reserved') throw new RuntimeException('fixture_reservation_failed');
$db->commit();echo 'reserved';
'''

def sha(data):return hashlib.sha256(data).hexdigest()

def php(env,*args):
    p=subprocess.run(['php',*args],env=env,capture_output=True,text=True,timeout=60)
    if p.returncode:raise RuntimeError(f'Owned PHP exit {p.returncode}: {p.stderr[-2500:]}')
    return p.stdout

def sql(work,env,db,query):return owned.sql_command(work,env,query,db).strip()

def digest_rows(work,env,db):
    # Exact data-only portable dump; normalize only the dump trailer/date
    # and server-generated sandbox header. Preserve all data and counters.
    args=['mariadb-dump','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),
          '-uroot','--skip-dump-date','--skip-extended-insert','--order-by-primary','--no-create-info',db]
    raw=subprocess.check_output(args,env=env,timeout=30)
    raw=re.sub(rb'^-- Host: .* Database: .*$',b'-- fixture database',raw,flags=re.M)
    return sha(raw)

def restore(work,env,dump,name='updater_restore_fixture'):
    assert (work/'.achbot-access-db').is_file()
    owned.sql_command(work,env,'CREATE DATABASE '+name+' CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    with dump.open('rb') as fp:
        subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),
            '-uroot',name],env=env,stdin=fp,capture_output=True,check=True,timeout=30)

def config(path,url,db,user='root',password=''):
    password_hash=php(os.environ,'-r','echo password_hash("owned-updater-password",PASSWORD_DEFAULT);')
    (path/'baseInfo.php').write_text("<?php $botUrl="+json.dumps(url)+";$botUsername='owned_fixture';"+
        "$botToken='synthetic-never-real';$telegramWebhookSecret="+json.dumps(SECRET)+
        ";$dbName="+json.dumps(db)+";$dbUserName="+json.dumps(user)+";$dbPassword="+json.dumps(password)+";"+
        "$updaterUsername='fixture-owner';$updaterPasswordHash='"+password_hash+"';")
    (path/'baseInfo.php').chmod(0o600)

def database_cases(work,env,checks):
    db=owned.NAMES[0];instance=work/'db-check';instance.mkdir()
    config(instance,'https://fixture.invalid',db)
    stage=work/'migration-source';(stage/'update').mkdir(parents=True)
    source=stage/'update/migration.php';source.write_text(MIGRATION)
    backup=work/'snapshot';backup.mkdir(mode=0o700)
    before=digest_rows(work,env,db)
    out=php(env,'-d','mysqli.default_socket='+str(work/'mysql.sock'),'-r',r'''
        require $argv[1].'/src/Updater/Package.php';require $argv[1].'/src/Updater/Database.php';
        require $argv[1].'/src/Updater/Migration.php';
        $cfg=AchBot\Updater\Database::read($argv[2]);$db=$cfg->connect();
        AchBot\Updater\Database::readiness($db,$argv[1]);
        $m=new AchBot\Updater\Migration($argv[3],['files'=>['update/migration.php'=>[
            'sha256'=>hash_file('sha256',$argv[3].'/update/migration.php')]]]);
        $before=$m->inspect($db);$schema=AchBot\Updater\Database::schema($db);
        $backup=$cfg->snapshot($db,$argv[4],$argv[1]);$m->apply($db);
        $after=$m->inspect($db);
        echo json_encode(compact('before','after','backup','schema')+[
            'schema_after'=>AchBot\Updater\Database::schema($db),'rollback'=>$m->rollbackCompatible($db)],JSON_THROW_ON_ERROR);
    ''',str(ROOT),str(instance),str(stage),str(backup))
    receipt=json.loads(out);assert receipt['before']=='before' and receipt['after']=='after'
    # A snapshot must never overwrite an existing recovery artifact.
    prior=sha((backup/'database.sql').read_bytes())
    out=php(env,'-d','mysqli.default_socket='+str(work/'mysql.sock'),'-r',r'''
        require $argv[1].'/src/Updater/Database.php';
        $cfg=AchBot\Updater\Database::read($argv[2]);$db=$cfg->connect();
        try { $cfg->snapshot($db,$argv[3],$argv[1]);echo 'unexpected'; }
        catch (RuntimeException $e) { echo $e->getMessage(); }
    ''',str(ROOT),str(instance),str(backup))
    assert out=='database_dump_create_failed' and sha((backup/'database.sql').read_bytes())==prior
    checks.append('failed_snapshot_preserves_prior_recovery')
    assert receipt['schema']!=receipt['schema_after'] and not receipt['rollback']
    assert set(p.name for p in backup.iterdir())=={'database.sql'}
    assert receipt['backup']['sha256']==sha((backup/'database.sql').read_bytes())
    restore(work,env,backup/'database.sql')
    assert digest_rows(work,env,'updater_restore_fixture')==before
    assert sql(work,env,db,'SELECT COUNT(*) FROM users WHERE updater_fixture_mark<>1')=='0'
    assert sql(work,env,db,'SELECT userid,wallet FROM users ORDER BY userid')==sql(work,env,'updater_restore_fixture','SELECT userid,wallet FROM users ORDER BY userid')
    checks.extend(['actual_adjacent_ddl_dml','actual_private_snapshot_restore','incompatible_rollback_unavailable'])
    owned.restore_empty_fixture(work,env,db)
    owned.sql_command(work,env,'DROP DATABASE updater_restore_fixture')

@contextlib.contextmanager
def web_host(work,env):
    d=work/'webhost';d.mkdir();www=d/'www';www.mkdir()
    nginx=shutil.which('nginx') or '/usr/sbin/nginx'
    fpm=shutil.which('php-fpm'+php(env,'-r','echo PHP_MAJOR_VERSION.".".PHP_MINOR_VERSION;')) or '/usr/sbin/php-fpm8.5'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'https://127.0.0.1:{port}'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes',
        '-keyout',str(d/'key.pem'),'-out',str(d/'cert.pem'),'-subj','/CN=localhost',
        '-addext','subjectAltName=IP:127.0.0.1,DNS:localhost','-days','1'],
        check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    (d/'ca.pem').write_bytes(Path('/etc/ssl/certs/ca-certificates.crt').read_bytes()+b'\n'+(d/'cert.pem').read_bytes())
    ini=d/'ini';ini.mkdir()
    (ini/'99-owned-fixture.ini').write_text(f'mysqli.default_socket="{work}/mysql.sock"\ncurl.cainfo="{d}/ca.pem"\n')
    env=dict(env,PHP_INI_SCAN_DIR=':'+str(ini),NO_PROXY='127.0.0.1,localhost',no_proxy='127.0.0.1,localhost')
    for name in ('sessions','client','proxy','fastcgi','uwsgi','scgi'):(d/name).mkdir(mode=0o700)
    (d/'fpm.conf').write_text(f"""[global]
pid = {d}/fpm.pid
error_log = {d}/fpm.log
daemonize = no
[fixture]
listen = {d}/php.sock
listen.mode = 0600
pm = static
pm.max_children = 4
catch_workers_output = yes
clear_env = no
php_admin_value[session.save_path] = {d}/sessions
php_admin_value[curl.cainfo] = {d}/ca.pem
php_admin_value[mysqli.default_socket] = {work}/mysql.sock
php_admin_value[opcache.enable] = 1
php_admin_value[opcache.validate_timestamps] = 0
php_admin_value[opcache.file_update_protection] = 0
php_admin_value[display_errors] = 0
""")
    (d/'nginx.conf').write_text(f"""worker_processes 1;
pid {d}/nginx.pid;
error_log {d}/nginx.log notice;
events {{ worker_connections 64; }}
http {{
    access_log {d}/access.log;
    client_body_temp_path {d}/client;
    proxy_temp_path {d}/proxy;
    fastcgi_temp_path {d}/fastcgi;
    uwsgi_temp_path {d}/uwsgi;
    scgi_temp_path {d}/scgi;
    server {{
        listen 127.0.0.1:{port} ssl;
        server_name localhost;
        ssl_certificate {d}/cert.pem;
        ssl_certificate_key {d}/key.pem;
        root {www};
        index index.php;
        location ~ /\\. {{ deny all; }}
        location ~ \\.php$ {{
            include /etc/nginx/fastcgi_params;
            fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
            fastcgi_param HTTPS on;
            fastcgi_pass unix:{d}/php.sock;
        }}
        location / {{ try_files $uri $uri/ =404; }}
    }}
}}
""")
    procs=[]
    try:
        with (d/'launch.log').open('w') as log:
            procs.append(subprocess.Popen([fpm,'-F','-y',str(d/'fpm.conf')],env=env,stdout=log,stderr=log))
            procs.append(subprocess.Popen([nginx,'-p',str(d),'-c',str(d/'nginx.conf'),'-g','daemon off;'],env=env,stdout=log,stderr=log))
            for _ in range(100):
                if any(p.poll() is not None for p in procs):
                    raise RuntimeError('Owned handler failed: '+(d/'launch.log').read_text()[-1000:])
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2):break
                except OSError:time.sleep(.05)
            else:raise RuntimeError('Owned handler unavailable')
            yield www,base,env,ssl.create_default_context(cafile=str(d/'cert.pem'))
    finally:
        for p in reversed(procs):
            if p.poll() is None:p.terminate()
        for p in procs:
            try:p.wait(timeout=8)
            except subprocess.TimeoutExpired:p.kill();p.wait()

def identify(manifest,revision):
    manifest['candidate']=sha(revision.encode())[:40]
    manifest['tree']=sha(('tree:'+revision).encode())[:40]
    manifest['files'][package_current.IDENTITY_MEMBER]=package_current.runtime_identity_record(
        manifest['candidate'],manifest['tree'])
    return package_current.runtime_identity(manifest['candidate'],manifest['tree'])

def no_migration_target(manifest,predecessor):
    # A synthetic same-schema transition is not a replay of the migration
    # bundled with the installed source release. Only migration-specific
    # scenarios may add a fresh transition payload.
    m=copy.deepcopy(manifest)
    m['update'].update(migration=None,rollback_compatible=True,
        target_schema_sha256=predecessor['update']['target_schema_sha256'],
        predecessor_schema_sha256=predecessor['update']['target_schema_sha256'])
    m['schema_migration_included']=False
    m['files'].pop('update/migration.php',None)
    m['file_count']=len(m['files'])
    return m

def fixture_zip(source,manifest):
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in manifest['files']:
            item=zipfile.ZipInfo(name);item.create_system=3;item.external_attr=0o100644<<16
            archive.writestr(item,source(name))
    return output.getvalue()

def qualify_cron(env,root):
    result=php(env,str(root/'settings/cronRunner.php'),'--updater-doctor')
    assert 'participation qualified' in result
    proof=json.loads((root/'.achbot-updater/cron-qualified.json').read_text())
    assert proof['uid']==os.geteuid() and proof['gate']['ino']==str((root/'.achbot-updater/activation.lock').stat().st_ino)

def ordinary_update(work,env,www,base,ctx,zipped,source,checks,predecessor=None):
    """Substitute only the external response transport in a disposable copy.
    The exact production catalog, pinning, checksum, ZIP staging, panel, CLI
    and activation logic must consume these synthetic adjacent releases.
    No fixture release is published; actual official TLS delivery is separate.
    """
    root=www/'ordinary';root.mkdir()
    prior_zip,prior_source=predecessor or (zipped,source)
    with zipfile.ZipFile(io.BytesIO(prior_zip)) as archive:archive.extractall(root)
    (root/'update/.user.ini').write_text('fixture local setting')
    config(root,base+'/ordinary',owned.NAMES[0])
    fixture=work/'release-responses';fixture.mkdir()
    mapping=fixture/'responses.json'
    transport=root/'src/Updater/Releases.php'
    code=transport.read_text()
    start=code.index('    private static function request(')
    end=code.index('    private static function json(',start)
    substitute=r"""
    private static function request(string $url, $output, ?int $expectedSize = null): void
    {
        $responses=json_decode(file_get_contents(FIXTURE_MAP),true,512,JSON_THROW_ON_ERROR);
        if (!self::trustedUrl($url) || !isset($responses[$url]))
            throw new \RuntimeException('github_unavailable:http_0:curl_7');
        $bytes=file_get_contents($responses[$url]);
        if ($bytes===false || ($expectedSize!==null && strlen($bytes)!==$expectedSize))
            throw new \RuntimeException('release_asset_size_mismatch');
        if (fwrite($output,$bytes)!==strlen($bytes) || !fflush($output))
            throw new \RuntimeException('download_storage_unavailable');
    }

""".replace('FIXTURE_MAP',json.dumps(str(mapping)))
    transport.write_text(code[:start]+substitute+code[end:])
    prior=copy.deepcopy(prior_source)
    assert prior['update']['target_schema_sha256']==source['update']['target_schema_sha256'], 'ordinary fixture requires equal schemas'
    target=no_migration_target(source,prior)
    rows=[];responses={}
    api='https://api.github.com/repositories/1414837380'
    downloads='https://github.com/owned-fixture/before-rename/releases/download/'
    def response(url,body):
        filename=fixture/('response-'+sha(url.encode()))
        filename.write_bytes(body)
        responses[url]=str(filename)
        return filename
    def release(tag,rid,manifest,runtime):
        manifest['zip_sha256']=sha(runtime)
        manifest['update']['predecessor']='v98.9.9' if rid==9900 else 'v99.0.0'
        manifest['update']['predecessor_schema_sha256']=source['update']['target_schema_sha256']
        name='achbot-'+tag+'-runtime.zip'
        metadata=json.dumps(manifest,ensure_ascii=False).encode()
        payloads={name:runtime,name+'.manifest.json':metadata,
            'SHA256SUMS':(sha(runtime)+'  '+name+'\n'+sha(metadata)+'  '+name+'.manifest.json\n').encode()}
        assets=[]
        for i,(n,body) in enumerate(payloads.items()):
            asset_id=rid*10+i+1
            response(api+'/releases/assets/'+str(asset_id),body)
            assets.append(dict(id=asset_id,name=n,size=len(body),browser_download_url=downloads+tag+'/'+n,
                digest='sha256:'+sha(body),state='uploaded'))
        row=dict(id=rid,tag_name=tag,draft=False,prerelease=False,
            published_at='2026-12-12T00:00:00Z',body='Owned fixture release',assets=assets)
        rows.append(row)
        response(api+'/releases/'+str(rid),json.dumps(row).encode())
        response(api+'/git/ref/tags/'+tag,json.dumps({'object':{'type':'commit','sha':manifest['candidate']}}).encode())
        return api+'/releases/assets/'+str(rid*10+1)
    # Rebuild only the synthetic prior package after substituting the
    # transport boundary. Its manifest describes every actual fixture byte.
    path='src/Updater/Releases.php';data=transport.read_bytes()
    prior['files'][path].update(size=len(data),sha256=sha(data))
    (root/package_current.IDENTITY_MEMBER).write_bytes(identify(prior,'v99.0.0'))
    release('v99.0.0',9900,prior,fixture_zip(lambda name:(root/name).read_bytes(),prior))
    identity=identify(target,'v99.0.1')
    with zipfile.ZipFile(io.BytesIO(zipped)) as original:
        target_zip=fixture_zip(lambda name:identity if name==package_current.IDENTITY_MEMBER else original.read(name),target)
    archive_url=release('v99.0.1',9901,target,target_zip)
    catalog_url=api+'/releases?per_page=100&page=1'
    response(catalog_url,json.dumps(rows).encode())
    # The catalog and subsequent pinned-release read may straddle an
    # owner/name change. Neither metadata URL nor browser path is identity.
    for row in rows:
        renamed=copy.deepcopy(row)
        for asset in renamed['assets']:
            asset['browser_download_url']=asset['browser_download_url'].replace(
                'owned-fixture/before-rename','new-owner/after-rename')
        response(api+'/releases/'+str(row['id']),json.dumps(renamed).encode())
    mapping.write_text(json.dumps(responses))
    original_data=digest_rows(work,env,owned.NAMES[0])
    # The actual coordinator, not the web worker, must qualify its lease.
    rejected=subprocess.run(['php',str(root/'update/cli.php'),'adopt','v99.0.0'],
        env=env,capture_output=True,text=True,timeout=30)
    assert rejected.returncode!=0 and 'cron_activation_participation_unproven' in rejected.stderr,rejected.stderr
    assert not (root/'.achbot-updater/installed.json').exists()
    qualify_cron(env,root)
    assert json.loads(php(env,str(root/'update/cli.php'),'adopt','v99.0.0'))['tag']=='v99.0.0'
    checks.append('adoption_requires_actual_cron_qualification')
    storage=root/'.achbot-updater'
    installed=lambda:json.loads((storage/'installed.json').read_text())
    assert installed()['manifest']['candidate']==prior['candidate']
    # The first failed attempt remains diagnostic; successful adoption adds
    # no second redundant package directory.
    assert len(list(storage.glob('operation-*/adoption')))==1
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(data=None):
        request=urllib.request.Request(base+'/ordinary/update/',
            data=urllib.parse.urlencode(data).encode() if data else None)
        with opener.open(request,timeout=25) as result:return result.read().decode()
    def token():
        return re.search(r'name="csrf" value="([^"]+)"',req()).group(1)
    login_html=req()
    assert 'lang="en" dir="ltr"' in login_html and 'Sign in' in login_html
    assert 'name="username"' in login_html and 'name="password"' in login_html
    assert not re.search(r'[\u0600-\u06ff]',login_html)
    try:
        req({'action':'login','csrf':token(),'username':'fixture-owner','password':'invalid-fixture-password'})
        raise AssertionError('invalid credentials accepted')
    except urllib.error.HTTPError as rejected:
        assert rejected.code==401 and 'Incorrect username or password.' in rejected.read().decode()
    dashboard=req({'action':'login','csrf':token(),
        'username':'fixture-owner','password':'owned-updater-password'})
    assert 'name="username"' not in dashboard
    assert 'Software updates' in dashboard and 'Check for updates' in dashboard
    assert 'lang="en" dir="ltr"' in dashboard and not re.search(r'[\u0600-\u06ff]',dashboard)
    assert 'No update in progress' in dashboard
    checks.append('english_login_and_dashboard_real_https')
    # No release response may not launch an operation or change the runtime.
    missing=dict(responses);missing.pop(catalog_url)
    mapping.write_text(json.dumps(missing))
    assert 'github_unavailable' in req({'action':'check','csrf':token()})
    assert not (storage/'operation.json').exists() and not (storage/'activation.pending').exists()
    # Current release only: exercise the up-to-date presentation without
    # allowing the later real transport to contact an external catalog.
    prior_only=response(catalog_url,json.dumps(rows[:1]).encode())
    mapping.write_text(json.dumps(responses))
    html=req({'action':'check','csrf':token()})
    assert 'Up to date' in html and 'value="update"' not in html
    prior_only.write_bytes(json.dumps(rows).encode())
    html=req({'action':'check','csrf':token()})
    assert 'v99.0.1' in html and 'value="9901"' in html
    assert 'Update available' in html and 'Update to <bdi>v99.0.1</bdi>' in html
    assert 'Next stable version' in html and 'value="update"' in html
    assert 'Release notes' in html
    def wait(phases):
        deadline=time.monotonic()+55
        while time.monotonic()<deadline:
            if (storage/'operation.json').exists():
                op=json.loads((storage/'operation.json').read_text())
                if op['phase'] in phases and not (storage/'activation.pending').exists():
                    # Wait for the detached worker's operation lease too.
                    with (storage/'operation.lock').open('rb') as lease:
                        try:
                            fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            return op
                        except BlockingIOError:pass
                if op['phase']=='recovery_required':raise AssertionError(op['error'])
            time.sleep(.05)
        raise AssertionError(json.loads((storage/'operation.json').read_text()).get('error'))
    # Same-size corrupt archive reaches real asset checksum verification.
    corrupted=fixture/'corrupt.zip';corrupted.write_bytes(bytes([target_zip[0]^1])+target_zip[1:])
    bad=dict(responses);bad[archive_url]=str(corrupted)
    mapping.write_text(json.dumps(bad))
    req({'action':'update','csrf':token(),'release_id':'9901'})
    failed=wait({'failed_before_activation'})
    assert failed['error']=='release_asset_digest_mismatch',failed.get('error')
    assert installed()['manifest']['candidate']==prior['candidate']
    assert digest_rows(work,env,owned.NAMES[0])==original_data
    preserved=None
    if predecessor:
        # An installed predecessor is normally not freshly adopted: it has
        # a retained completed recovery point. Model a previously verified
        # adjacent activation, including unique local and migration evidence.
        rid='c'*32;rd=storage/('operation-'+rid);rd.mkdir(mode=0o700)
        previous=copy.deepcopy(prior)
        previous_identity=identify(previous,'v98.9.9')
        previous_zip=fixture_zip(lambda name:previous_identity if name==package_current.IDENTITY_MEMBER
            else (root/name).read_bytes(),previous)
        previous['zip_sha256']=sha(previous_zip)
        for folder,payload in [('backup',previous_zip),('stage',fixture_zip(
                lambda name:(root/name).read_bytes(),prior))]:
            dest=rd/folder;dest.mkdir(mode=0o700)
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:archive.extractall(dest)
        (rd/'worker.log').write_bytes(b'predecessor diagnostic evidence')
        (rd/'backup/operator-note.txt').write_bytes(b'unmanaged predecessor evidence')
        dbdir='database-'+'d'*24;(rd/dbdir).mkdir(mode=0o700)
        dump=b'-- representative prior migration recovery evidence\n'
        (rd/dbdir/'database.sql').write_bytes(dump)
        (rd/'stage/operator-note.txt').write_bytes(b'unclassified local evidence')
        # Both managed identities remain exact before the predecessor's
        # recursive retirement. The migration dump is representative evidence.
        for folder,manifest in [('backup',previous),('stage',prior)]:
            assert all(sha((rd/folder/name).read_bytes())==record['sha256']
                for name,record in manifest['files'].items())
        rec={'id':rid,'phase':'complete','direction':'forward','target':'v99.0.0',
            'before':{'tag':'v98.9.9','manifest':previous,'legacy':False},
            'after':{'tag':'v99.0.0','manifest':prior},'error':None,
            'serving':{'candidate':prior['candidate'],'tree':prior['tree']},
            'database_backup':{'directory':dbdir,'sha256':sha(dump)},
            'updated_at':'2026-12-12T00:00:00Z'}
        recpath=storage/'recovery.json'
        recpath.write_text(json.dumps(rec));recpath.chmod(0o600)
        opbytes=(storage/'operation.json').read_bytes()
        recbytes=recpath.read_bytes()
        receipt=json.loads(php(env,str(ROOT/'tools/preserve_updater_predecessor.php'),str(root)))
        preserved=storage/receipt['preserved'];evidence=preserved/('operation-'+rid)
        assert receipt['recovery_id']==rid and receipt['operation_id']==failed['id']
        assert recpath.read_bytes()==recbytes and (storage/'operation.json').read_bytes()==opbytes
        assert (rd/'backup/update/cli.php').is_file() and (rd/'stage/update/cli.php').is_file()
        assert (evidence/'worker.log').read_bytes()==b'predecessor diagnostic evidence'
        assert (evidence/'backup/operator-note.txt').read_bytes()==b'unmanaged predecessor evidence'
        assert (evidence/dbdir/'database.sql').read_bytes()==dump
        assert (evidence/'stage/operator-note.txt').read_bytes()==b'unclassified local evidence'
        assert not (evidence/'backup/update/cli.php').exists() and not (evidence/'stage/update/cli.php').exists()
        assert json.loads((preserved/'operation.json').read_text())['error']==failed['error']
        checks.append('actual_predecessor_preserves_existing_recovery_evidence_before_transition')
    mapping.write_text(json.dumps(responses))
    req({'action':'update','csrf':token(),'release_id':'9901'})
    # The completed POST can disappear; the actual detached operation
    # continues without browser polling or another management action.
    done=wait({'complete'})
    assert done['id']!=failed['id']
    assert installed()['manifest']['candidate']==target['candidate']
    assert done['serving']['candidate']==target['candidate'] and done['serving']['tree']==target['tree']
    assert transport.read_bytes()==zipfile.ZipFile(io.BytesIO(zipped)).read(path)
    dashboard=req()
    assert 'Update completed' in dashboard and 'value="rollback"' in dashboard
    assert 'value="update"' not in dashboard
    assert dashboard.index('id="operation-heading"')<dashboard.index('id="version-heading"')<dashboard.index('Technical details')
    opdir=storage/('operation-'+done['id'])
    assert not (opdir/'stage').exists() and not (opdir/'download').exists()
    assert (opdir/'backup/update/cli.php').is_file()
    assert json.loads((storage/'recovery.json').read_text())['artifact_retirement']=='retired'
    assert (root/'update/.user.ini').read_text()=='fixture local setting'
    if predecessor:
        # The v0.18.2 worker removed its obsolete recovery directory; the
        # separately verified evidence copy survives, without the redundant
        # executable stage/backup. New recovery remains available.
        assert preserved is not None and not rd.exists()
        assert (evidence/'worker.log').read_bytes()==b'predecessor diagnostic evidence'
        assert (evidence/dbdir/'database.sql').read_bytes()==dump
        assert (evidence/'stage/operator-note.txt').read_bytes()==b'unclassified local evidence'
        checks.append('actual_old_worker_retirement_keeps_preserved_unique_evidence')
        # A startup failure before worker.log, and a blocked optional receipt,
        # must not prevent a valid rollback or lose the original error.
        displaced='e'*32;displacedDir=storage/('operation-'+displaced)
        displacedDir.mkdir(mode=0o700)
        (displacedDir/'retirement.json').symlink_to(preserved/'receipt.json')
        failedLaunch={'id':displaced,'phase':'failed_before_activation','target':'v99.0.2',
            'from_tag':'v99.0.1','from_commit':target['candidate'],
            'error':'worker_php_cli_unavailable','updated_at':'2026-12-12T00:00:00Z'}
        (storage/'operation.json').write_text(json.dumps(failedLaunch))
        assert not (displacedDir/'worker.log').exists()
        # Direct authenticated rollback request uses the new runtime; the
        # restored stage allows the exact prior worker to execute unchanged.
        req({'action':'rollback','csrf':token()})
        rollback=wait({'rolled_back'})
        assert displaced in rollback['deferred_diagnostics']
        assert any(d['error']=='worker_php_cli_unavailable' for d in
            rollback['deferred_diagnostics'][displaced].values())
        assert rollback['cleanup_warning']=='retirement_record_failed:'+displaced
        assert (displacedDir/'retirement.json').is_symlink()
        checks.append('actual_rollback_preserves_displaced_launch_error_when_receipt_write_fails')
        assert rollback['id']==done['id'] and installed()['manifest']['candidate']==prior['candidate']
        assert (root/'update/.user.ini').read_text()=='fixture local setting'
        assert digest_rows(work,env,owned.NAMES[0])==original_data
        checks.append('actual_predecessor_worker_new_panel_cleanup_and_old_engine_rollback')
    checks.append('actual_completed_stage_and_download_retirement_status_first')
    signed_out=req({'action':'logout','csrf':token()})
    assert 'name="username"' in signed_out and 'Software updates' not in signed_out
    checks.append('english_terminal_and_up_to_date_and_logout')
    assert digest_rows(work,env,owned.NAMES[0])==original_data
    checks.extend(['actual_panel_check_adopt_and_one_click_update_with_fixture_release_transport',
        'unavailable_release_and_corrupt_download_no_activation',
        'detached_update_completes_without_browser_polling'])

def web_cases(work,env,checks,predecessor=None):
    zipped,before=package_current.build()
    before_file=work/'before.json';before_file.write_text(json.dumps(before))
    with web_host(work,env) as (www,base,env,ctx):
        env['ACHBOT_CRON_LOCK_DIR']=str(work/'cron-locks')
        ordinary_update(work,env,www,base,ctx,zipped,before,checks,predecessor)
        roots={};openers={}
        def add_root(name,db,user='root',password=''):
            r=www/name;r.mkdir();roots[name]=r
            with zipfile.ZipFile(io.BytesIO(zipped)) as archive:archive.extractall(r)
            config(r,base+'/'+name,db,user,password)
            (r/'custom.php').write_text('<?php /* private fixture custom file */')
            openers[name]=urllib.request.build_opener(urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=ctx),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            return r
        for name,db in zip(('alpha','beta'),owned.NAMES):add_root(name,db)
        def req(name,path,data=None,headers=None):
            if isinstance(data,dict):data=urllib.parse.urlencode(data).encode()
            request=urllib.request.Request(base+'/'+name+'/'+path,data=data,headers=headers or {})
            try:
                with openers[name].open(request,timeout=15) as response:return response.status,response.read().decode()
            except urllib.error.HTTPError as e:return e.code,e.read().decode()
        def token(name):
            code,html=req(name,'update/')
            assert code==200,(name,code)
            match=re.search(r'name="csrf" value="([^"]+)"',html)
            assert match is not None,(name,"login/status form unavailable",html[:1200])
            return match.group(1)
        def login(name):
            code,html=req(name,'update/',{'action':'login','csrf':token(name),'username':'fixture-owner','password':'owned-updater-password'})
            assert code==200 and 'name="username"' not in html,(name,code)
        def action(name,action):
            return req(name,'update/',{'action':action,'csrf':token(name)})
        def state(name,filename='operation.json'):
            return json.loads((roots[name]/'.achbot-updater'/filename).read_text())
        def wait(name,phases):
            deadline=time.monotonic()+55
            while time.monotonic()<deadline:
                op=state(name)
                if op['phase'] in phases:
                    if op['phase'] in ('complete','rolled_back') and (roots[name]/'.achbot-updater/activation.pending').exists():
                        time.sleep(.05);continue
                    with (roots[name]/'.achbot-updater/operation.lock').open('rb') as lease:
                        try:fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        except BlockingIOError:time.sleep(.05);continue
                        return op
                if op['phase'] in ('recovery_required','failed_before_activation'):
                    raise AssertionError((name,op['phase'],op.get('error')))
                time.sleep(.05)
            raise AssertionError((name,'phase timeout',state(name)['phase']))
        def prepare(name,kind='plain',revision=None,prior=None,prior_file=None,fixture_edit=None,predecessor_tag='v99.0.0',target_tag='v99.0.1'):
            r=roots[name];identifier=os.urandom(16).hex()
            revision=revision or identifier
            prior=prior or before
            prior_file=prior_file or before_file
            stage=work/('stage-'+identifier);stage.mkdir()
            with zipfile.ZipFile(io.BytesIO(zipped)) as archive:archive.extractall(stage)
            # A fixture-only source revision makes stale OPcache observable.
            hp=stage/'health.php'
            text=hp.read_text();hp.write_text(text.replace("'app' => $ready ?", "'fixture_revision' => '"+revision+"',\n    'app' => $ready ?"))
            panel=stage/'src/Updater/Panel.php'
            panel_source=panel.read_text()
            marker='<title>Freedom Shop | Updater</title>'
            assert panel_source.count(marker)==1
            panel.write_text(panel_source.replace(marker,'<title>Freedom Shop | Updater '+revision+'</title>'))
            m=no_migration_target(prior,prior)
            (stage/'update/migration.php').unlink(missing_ok=True)
            (stage/package_current.IDENTITY_MEMBER).write_bytes(identify(m,revision))
            m['update']['predecessor']=predecessor_tag
            m['update']['predecessor_schema_sha256']=prior['update']['target_schema_sha256']
            if kind=='postflight_failure':
                hp.write_text('<?php http_response_code(503);echo "owned fixture failed health";')
            if kind in ('migration','partial','compatible'):
                payload=stage/'update/migration.php'
                migration=MIGRATION.replace('/* FIXTURE_EFFECT */',"throw new RuntimeException('fixture_partial_ddl');" if kind=='partial' else '')
                if kind=='compatible':
                    migration=migration.replace('DEFAULT 0','DEFAULT 1').replace("    'apply'=>","    'rollbackCompatible'=>static fn(mysqli $db):bool => true,\n    'apply'=>")
                payload.write_text(migration)
                m['update']['migration']='update/migration.php'
                m['update']['rollback_compatible']=kind=='compatible'
                m['update']['target_schema_sha256']=sha(payload.read_bytes())
                m['schema_migration_included']=True
                m['files']['update/migration.php']={}
            if fixture_edit:fixture_edit(stage,m)
            for file in m['files']:
                p=stage/file;raw=p.read_bytes()
                m['files'][file].update(size=len(raw),sha256=sha(raw))
            m['file_count']=len(m['files'])
            target={'tag':target_tag,'release_id':9900+int(target_tag.rsplit('.',1)[1]),'manifest':m}
            mf=work/('manifest-'+revision+'.json');mf.write_text(json.dumps(target))
            assert php(env,'-r',PREPARE,str(ROOT),str(r),str(prior_file),str(mf),str(stage),identifier)=='prepared'
            qualify_cron(env,r)
            return identifier,m
        # Real original merchant reservation and a signed first IPN. The
        # fixture stops before any provider dispatch.
        alpha,beta=owned.NAMES
        sql(work,env,alpha,"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,checkout_draft_context,draft_expires_at) VALUES ('updater-first-ipn',1001,'INCREASE_WALLET',205,UNIX_TIMESTAMP(),'pending',JSON_OBJECT('version',1),UNIX_TIMESTAMP()+1800)")
        assert php(env,'-r',RESERVE,str(ROOT),str(roots['alpha']),MERCHANT)=='reserved'
        baseline={n:digest_rows(work,env,db) for n,db in zip(roots,owned.NAMES)}
        private={n:sha((r/'baseInfo.php').read_bytes()) for n,r in roots.items()}
        a,am=prepare('alpha');b,bm=prepare('beta')
        for n in roots:
            assert req(n,'health.php')[0]==200
            assert req(n,'health.php')[0]==200
            login(n)
        for path in ('botRuntime.php','pay/Return.php','pay/Checkout.php','settings/CronExecution.php','update/identity.php'):
            assert req('alpha',path)[0]==404,path
        checks.append('internal_compositions_and_identity_not_public_endpoints')
        raw=json.dumps(dict(payment_id='owned-child',invoice_id='owned-invoice',order_id='updater-first-ipn',
            price_amount='2.05',price_currency='usd',payment_status='finished'),sort_keys=True,separators=(',',':')).encode()
        sig=hmac.new(MERCHANT.encode(),raw,hashlib.sha512).hexdigest()
        with (roots['alpha']/'.achbot-updater/activation.lock').open('rb') as lease:
            fcntl.flock(lease,fcntl.LOCK_SH)
            assert action('alpha','recover')[0]==200
            marker=roots['alpha']/'.achbot-updater/activation.pending'
            deadline=time.monotonic()+20
            while not marker.exists() and time.monotonic()<deadline:time.sleep(.05)
            assert marker.exists(),(state('alpha')['phase'],state('alpha').get('error'),
                (roots['alpha']/'.achbot-updater'/('operation-'+a)/'worker.log').read_text()[-2000:],
                (work/'webhost'/'fpm.log').read_text()[-2000:])
            assert req('alpha','bot.php',b'{}',{'X-Telegram-Bot-Api-Secret-Token':SECRET})[0]==503
            assert req('alpha','pay/back.php?nowpayment_ipn=1',raw,{'X-NOWPAYMENTS-SIG':sig})[0]==503
            assert req('alpha','pay/checkout.php')[0]==503
            assert sql(work,env,alpha,'SELECT COUNT(*) FROM payment_transactions')=='0'
            assert 'fencing' in req('alpha','update/')[1]
            # A second click while this worker owns the operation does not
            # create another worker or operation. Then interrupt the owned
            # worker at the durable fence, not a real host process.
            assert action('alpha','recover')[0]==200
            assert state('alpha')['id']==a
            entry=str(roots['alpha']/'.achbot-updater'/('operation-'+a)/'backup/update/cli.php').encode()
            workers=[]
            for proc in Path('/proc').iterdir():
                if not proc.name.isdecimal():continue
                try:
                    cmd=(proc/'cmdline').read_bytes().split(b'\0')
                    if entry in cmd and b'recover-worker' in cmd and a.encode() in cmd and proc.stat().st_uid==os.getuid():
                        workers.append(int(proc.name))
                except (FileNotFoundError,PermissionError,ProcessLookupError):pass
            assert len(workers)==1,workers
            os.kill(workers[0],signal.SIGKILL)
            lock=roots['alpha']/'.achbot-updater/operation.lock'
            with lock.open('rb') as operation_lease:
                deadline=time.monotonic()+10
                while True:
                    try:
                        fcntl.flock(operation_lease,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                    except BlockingIOError:
                        assert time.monotonic()<deadline
                        time.sleep(.05)
                assert marker.exists() and state('alpha')['id']==a
                fcntl.flock(operation_lease,fcntl.LOCK_UN)
            assert req('alpha','pay/back.php?nowpayment_ipn=1',raw,{'X-NOWPAYMENTS-SIG':sig})[0]==503
            assert action('alpha','recover')[0]==200
            checks.append('actual_worker_interruption_and_same_operation_recovery')
            # Second installation completes while the first is still draining.
            assert action('beta','recover')[0]==200
            assert wait('beta',{'complete'})['serving']['opcache_enabled']
            assert json.loads(req('beta','health.php')[1])['fixture_revision']==b
            assert marker.exists()
        assert wait('alpha',{'complete'})['serving']['opcache_enabled']
        assert json.loads(req('alpha','health.php')[1])['fixture_revision']==a
        assert a in req('alpha','update/')[1]
        assert all(digest_rows(work,env,db)==baseline[n] for n,db in zip(roots,owned.NAMES))
        for _ in range(2):
            code,body=req('alpha','pay/back.php?nowpayment_ipn=1',raw,{'X-NOWPAYMENTS-SIG':sig})
            assert code==200 and json.loads(body)['accepted'],(code,body)
        assert sql(work,env,alpha,'SELECT COUNT(*) FROM payment_transactions')=='1'
        assert sql(work,env,alpha,'SELECT wallet FROM users WHERE userid=1001')=='50000'
        after_ipn=digest_rows(work,env,alpha)
        checks.extend(['actual_shared_gate_payment_and_webhook','parallel_independent_instances','actual_fpm_opcache_self_update',
            'first_signed_ipn_retry_after_fence_once','exact_populated_data_unchanged_on_runtime_update'])
        for n in roots:
            op=state(n)
            directory=roots[n]/'.achbot-updater'/('operation-'+op['id'])
            assert not (directory/'stage').exists()
            assert (directory/'backup/update/cli.php').exists()
            if n=='alpha':
                # Interrupt a real rollback after the fence, proving the
                # retired target was rebuilt before the old runtime changes.
                with (roots[n]/'.achbot-updater/activation.lock').open('rb') as lease:
                    fcntl.flock(lease,fcntl.LOCK_SH)
                    assert action(n,'rollback')[0]==200
                    marker=roots[n]/'.achbot-updater/activation.pending'
                    deadline=time.monotonic()+20
                    while not marker.exists():
                        assert time.monotonic()<deadline
                        time.sleep(.05)
                    assert (directory/'stage/update/cli.php').is_file()
                    dashboard=req(n,'update/')[1]
                    assert 'Rollback in progress' in dashboard and 'role="progressbar"' in dashboard
                    assert dashboard.index('id="operation-heading"')<dashboard.index('id="version-heading"')
                    workers=[];entry=str(directory/'backup/update/cli.php').encode()
                    for proc in Path('/proc').iterdir():
                        if not proc.name.isdigit():continue
                        try:
                            cmd=(proc/'cmdline').read_bytes().split(b'\0')
                            if entry in cmd and b'rollback-worker' in cmd and op['id'].encode() in cmd and proc.stat().st_uid==os.getuid():
                                workers.append(int(proc.name))
                        except (FileNotFoundError,PermissionError,ProcessLookupError):pass
                    assert len(workers)==1,workers
                    os.kill(workers[0],signal.SIGKILL)
                    with (roots[n]/'.achbot-updater/operation.lock').open('rb') as operation_lease:
                        deadline=time.monotonic()+10
                        while True:
                            try:fcntl.flock(operation_lease,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                            except BlockingIOError:
                                assert time.monotonic()<deadline
                                time.sleep(.05)
                    assert marker.exists()
                    assert (directory/'stage/update/cli.php').is_file()
                assert action(n,'recover')[0]==200
                checks.append('interrupted_rollback_after_stage_retirement_recovers')
            else:
                assert action(n,'rollback')[0]==200
            wait(n,{'rolled_back'})
            assert 'fixture_revision' not in json.loads(req(n,'health.php')[1])
            assert sha((roots[n]/'baseInfo.php').read_bytes())==private[n]
            assert (roots[n]/'custom.php').is_file()
        assert digest_rows(work,env,alpha)==after_ipn
        checks.append('actual_compatible_rollback_without_stale_database_restore')
        # A real serving postflight failure must not publish an installed
        # identity or release ingress. Recover by compatible runtime rollback.
        a,am=prepare('alpha','postflight_failure')
        assert action('alpha','recover')[0]==200
        failed=wait('alpha',{'recovery_required'})
        assert failed['error']=='serving_http_failed:http_503',failed.get('error')
        assert state('alpha','installed.json')['manifest']['candidate']==before['candidate']
        assert (roots['alpha']/'.achbot-updater/activation.pending').exists()
        assert action('alpha','rollback')[0]==200
        wait('alpha',{'rolled_back'})
        assert req('alpha','health.php')[0]==200
        assert digest_rows(work,env,alpha)==after_ipn
        checks.append('actual_failed_postflight_and_compatible_recovery')
        # Prove that the actual PHP handler identity is not supplied by the
        # manifest. The deliberately inconsistent fixture must not reopen.
        def wrong_identity(stage,m):
            (stage/package_current.IDENTITY_MEMBER).write_bytes(package_current.runtime_identity(before['candidate'],before['tree']))
        a,am=prepare('alpha',fixture_edit=wrong_identity)
        assert action('alpha','recover')[0]==200
        failed=wait('alpha',{'recovery_required'})
        assert failed['error']=='serving_storage_readiness_failed',failed.get('error')
        assert state('alpha','installed.json')['manifest']['candidate']==before['candidate']
        assert action('alpha','rollback')[0]==200
        wait('alpha',{'rolled_back'})
        checks.append('actual_executing_identity_mismatch_refuses_activation')
        # Full adjacent migration with actual backup and restore evidence,
        # plus interruption after implicit-commit DDL on the other instance.
        a,am=prepare('alpha','migration');b,bm=prepare('beta','partial')
        assert action('alpha','recover')[0]==200
        done=wait('alpha',{'complete'})
        migration_dir=roots['alpha']/'.achbot-updater'/('operation-'+a)
        dump=migration_dir/done['database_backup']['directory']/'database.sql'
        assert not (migration_dir/'stage').exists() and dump.is_file()
        restore(work,env,dump)
        checks.append('migration_dump_preserved_after_target_stage_retirement')
        assert digest_rows(work,env,'updater_restore_fixture')==after_ipn
        assert sql(work,env,alpha,'SELECT COUNT(*) FROM users WHERE updater_fixture_mark<>1')=='0'
        assert sql(work,env,alpha,'SELECT wallet FROM users WHERE userid=1001')=='50000'
        assert 'value="rollback"' not in req('alpha','update/')[1]
        assert action('beta','recover')[0]==200
        partial=wait('beta',{'recovery_required'})
        assert partial['error']=='migration_apply_failed'
        assert (roots['beta']/'.achbot-updater/activation.pending').exists()
        assert state('beta','installed.json')['manifest']['candidate']==before['candidate']
        assert action('beta','recover')[0]==200
        assert wait('beta',{'recovery_required'})['error']=='migration_state_requires_recovery'
        assert sql(work,env,beta,'SELECT COUNT(*) FROM users WHERE updater_fixture_mark<>0')=='0'
        # The release-specific operator repair is confined to this synthetic
        # DB. Recovery recognizes the fully applied state, never replays DDL.
        sql(work,env,beta,'UPDATE users SET updater_fixture_mark=1')
        assert action('beta','recover')[0]==200
        wait('beta',{'complete'})
        assert json.loads(req('beta','health.php')[1])['fixture_revision']==b
        checks.extend(['actual_fpm_migration_and_restore','implicit_commit_partial_migration_retains_fence',
            'verified_after_state_recovers_without_replay','private_configuration_and_custom_files_preserved'])
        # R3: actual insufficient snapshot privileges after fencing. The
        # predecessor is still exact and the incompatible migration never ran.
        owned.restore_empty_fixture(work,env,alpha)
        owned.sql_command(work,env,"CREATE USER 'updater_fixture_reader'@'localhost' IDENTIFIED BY 'fixture-only'; GRANT SELECT ON `"+alpha+"`.* TO 'updater_fixture_reader'@'localhost'")
        add_root('abort',alpha,'updater_fixture_reader','fixture-only')
        initial=digest_rows(work,env,alpha)
        aid,am=prepare('abort','migration')
        login('abort')
        assert action('abort','recover')[0]==200
        failed=wait('abort',{'recovery_required'})
        assert failed['error']=='database_dump_failed' and not failed.get('migration_started'),failed
        assert 'value="rollback"' in req('abort','update/')[1]
        assert action('abort','rollback')[0]==200
        wait('abort',{'rolled_back'})
        assert req('abort','health.php')[0]==200 and digest_rows(work,env,alpha)==initial
        assert sql(work,env,alpha,"SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='updater_fixture_mark'")=='0'
        checks.append('failed_incompatible_migration_snapshot_can_reopen_exact_predecessor')

        # R4: actual compatible migration, legitimate new payment evidence,
        # runtime-only rollback and ordinary re-activation of the same target.
        r=add_root('compatible',alpha)
        revision='owned-compatible-adjacent-target'
        cid,cm=prepare('compatible','compatible',revision=revision)
        login('compatible')
        assert action('compatible','recover')[0]==200
        completed=wait('compatible',{'complete'})
        assert completed['migration_started'] and completed['serving']['candidate']==cm['candidate']
        sql(work,env,alpha,"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,checkout_draft_context,draft_expires_at) VALUES ('updater-first-ipn',1001,'INCREASE_WALLET',205,UNIX_TIMESTAMP(),'pending',JSON_OBJECT('version',1),UNIX_TIMESTAMP()+1800)")
        assert php(env,'-r',RESERVE,str(ROOT),str(r),MERCHANT)=='reserved'
        code,body=req('compatible','pay/back.php?nowpayment_ipn=1',raw,{'X-NOWPAYMENTS-SIG':sig})
        assert code==200 and json.loads(body)['accepted'],(code,body)
        newer=digest_rows(work,env,alpha)
        assert action('compatible','rollback')[0]==200
        wait('compatible',{'rolled_back'})
        prior=state('compatible','installed.json')
        assert prior['retained_migration']['target']==cm['candidate']
        assert digest_rows(work,env,alpha)==newer
        # A separate installation with no historical effect receipt cannot
        # assume that an already-after DB was migrated by this operation.
        add_root('unexplained',alpha)
        uid,um=prepare('unexplained','compatible',revision=revision)
        login('unexplained')
        assert action('unexplained','recover')[0]==200
        denied=wait('unexplained',{'failed_before_activation'})
        assert denied['error']=='migration_state_requires_recovery' and not (roots['unexplained']/'.achbot-updater/activation.pending').exists()
        rid,rm=prepare('compatible','compatible',revision=revision)
        assert rid!=cid and rm==cm
        assert action('compatible','recover')[0]==200
        replay=wait('compatible',{'complete'})
        assert not replay.get('migration_started') and not replay.get('database_backup')
        assert replay['serving']['candidate']==cm['candidate'] and replay['serving']['tree']==cm['tree']
        assert digest_rows(work,env,alpha)==newer
        checks.extend(['compatible_migrated_rollback_forward_preserves_new_payment_and_native_data',
            'unexplained_after_state_refused_before_fence'])

        # A second adjacent activation retires only the superseded point.
        chain=add_root('chain',alpha)
        first,first_manifest=prepare('chain')
        login('chain')
        assert action('chain','recover')[0]==200
        wait('chain',{'complete'})
        first_dir=chain/'.achbot-updater'/('operation-'+first)
        assert (first_dir/'backup').is_dir() and not (first_dir/'stage').exists()
        first_file=work/'chain-prior.json';first_file.write_text(json.dumps(first_manifest))
        second,second_manifest=prepare('chain',prior=first_manifest,prior_file=first_file,
            predecessor_tag='v99.0.1',target_tag='v99.0.2')
        assert action('chain','recover')[0]==200
        wait('chain',{'complete'})
        second_dir=chain/'.achbot-updater'/('operation-'+second)
        assert not (first_dir/'backup').exists() and (second_dir/'backup').is_dir()
        assert not (second_dir/'stage').exists()
        assert state('chain','recovery.json')['id']==second
        assert action('chain','rollback')[0]==200
        wait('chain',{'rolled_back'})
        assert state('chain','installed.json')['manifest']['candidate']==first_manifest['candidate']
        checks.append('next_adjacent_activation_retires_only_superseded_recovery')

        # R1: hold an actual predecessor dispatcher before shared admission.
        # Both fixture generations have identical admission bytes, but their
        # business compositions require different actual DB structures.
        owned.restore_empty_fixture(work,env,beta)
        r=add_root('generation',beta)
        source=copy.deepcopy(before)
        wrapper=(r/'bot.php').read_text()
        admission="require_once __DIR__.'/src/Updater/Gate.php';"
        pause=r"""$fixture=__DIR__.'/.achbot-updater/';
if (is_file($fixture.'pause-fixture')) {
    file_put_contents($fixture.'entered-fixture','entered');
    $deadline=microtime(true)+30;
    while (!is_file($fixture.'release-fixture') && microtime(true)<$deadline) usleep(10000);
    if (!is_file($fixture.'release-fixture')) {http_response_code(500);exit;}
}
"""
        assert wrapper.count(admission)==1
        wrapper=wrapper.replace(admission,pause+admission)
        def business(target):
            return r'''<?php
            require_once __DIR__.'/baseInfo.php';
            $db=new mysqli('localhost',$dbUserName,$dbPassword,$dbName);
            $n=(int)$db->query("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='updater_fixture_mark'")->fetch_row()[0];
            if ($n!==EXPECTED) {http_response_code(500);echo 'wrong-generation';exit;}
            echo 'LABEL';'''.replace('EXPECTED','1' if target else '0').replace('LABEL','target' if target else 'predecessor')
        (r/'bot.php').write_text(wrapper)
        (r/'botRuntime.php').write_text(business(False))
        (r/package_current.IDENTITY_MEMBER).write_bytes(identify(source,'owned-pre-admission-predecessor'))
        for path in ('bot.php','botRuntime.php'):
            data=(r/path).read_bytes();source['files'][path].update(size=len(data),sha256=sha(data))
        source_file=work/'generation-predecessor.json';source_file.write_text(json.dumps(source))
        def target_body(stage,m):
            (stage/'bot.php').write_text(wrapper)
            (stage/'botRuntime.php').write_text(business(True))
        gid,gm=prepare('generation','migration',prior=source,prior_file=source_file,fixture_edit=target_body)
        login('generation')
        auth={'X-Telegram-Bot-Api-Secret-Token':SECRET}
        assert req('generation','bot.php',b'{}',auth)==(200,'predecessor')
        private=r/'.achbot-updater'
        (private/'pause-fixture').touch()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(req,'generation','bot.php',b'{}',auth)
            try:
                deadline=time.monotonic()+10
                while not (private/'entered-fixture').exists() and time.monotonic()<deadline:time.sleep(.02)
                assert (private/'entered-fixture').exists() and not pending.done()
                assert action('generation','recover')[0]==200
                completed=wait('generation',{'complete'})
                assert completed['serving']['candidate']==gm['candidate'] and not pending.done()
            finally:(private/'release-fixture').touch()
            assert pending.result(timeout=10)==(200,'target')
        checks.append('pre_admission_predecessor_dispatch_executes_only_target_after_incompatible_migration')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--http',action='store_true')
    p.add_argument('--report',type=Path)
    p.add_argument('--predecessor-runtime',type=Path)
    p.add_argument('--predecessor-manifest',type=Path)
    args=p.parse_args()
    if bool(args.predecessor_runtime)!=bool(args.predecessor_manifest) or (args.predecessor_runtime and not args.http):
        p.error('provide both predecessor assets with --http')
    predecessor=None
    if args.predecessor_runtime:
        archive=args.predecessor_runtime.read_bytes()
        manifest=json.loads(args.predecessor_manifest.read_text())
        assert sha(archive)==manifest['zip_sha256']
        with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
            assert set(zipped.namelist())==set(manifest['files'])
            assert all(len(zipped.read(name))==record['size'] and sha(zipped.read(name))==record['sha256']
                for name,record in manifest['files'].items())
        predecessor=(archive,manifest)
    checks=[]
    with owned.owned_database(databases=tuple(owned.NAMES) if args.http else (owned.NAMES[0],)) as (work,env):
        database_cases(work,env,checks)
        if args.http:web_cases(work,env,checks,predecessor)
    result={'complete':True,'cases':len(checks),'checks':checks,'owned_database':True,
        'actual_nginx_php_fpm':args.http,'production_mutations':0,'external_provider_calls':0}
    raw=json.dumps(result)
    if args.report:args.report.write_text(raw+'\n')
    print(raw)
if __name__=='__main__':main()
