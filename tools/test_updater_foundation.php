<?php
declare(strict_types=1);

namespace AchBot\Updater {
    function fsync($fp): bool {
        $path=stream_get_meta_data($fp)['uri'];
        if (isset($GLOBALS['updater_sync_paths'])) $GLOBALS['updater_sync_paths'][]=$path;
        if (($GLOBALS['updater_sync_failure']??null)===$path) return false;
        return \fsync($fp);
    }
}
namespace {
require __DIR__.'/../src/Updater/Releases.php';
require __DIR__.'/../src/Updater/Gate.php';
require __DIR__.'/../src/Updater/RuntimeFiles.php';
require __DIR__.'/../src/Updater/Storage.php';
require __DIR__.'/../src/Updater/Instance.php';
require __DIR__.'/../src/Updater/Worker.php';
require __DIR__.'/../src/Updater/ArtifactLifecycle.php';

use AchBot\Updater\Package;
use AchBot\Updater\Releases;
use AchBot\Updater\Gate;
use AchBot\Updater\RuntimeFiles;
use AchBot\Updater\Storage;
use AchBot\Updater\Instance;
use AchBot\Updater\Worker;
use AchBot\Updater\ArtifactLifecycle;

function expect(bool $value, string $case): void {
    if (!$value) throw new RuntimeException($case);
    $GLOBALS['cases'][]=$case;
}
function rejected(callable $op, string $case): void {
    try { $op(); } catch (Throwable) { $GLOBALS['cases'][]=$case; return; }
    throw new RuntimeException($case);
}
function fixtureRelease(string $tag, int $id, bool $draft=false, bool $pre=false): array {
    return ['tag_name'=>$tag, 'id'=>$id, 'draft'=>$draft, 'prerelease'=>$pre,
        'published_at'=>'2026-12-12T00:00:00Z'];
}
function cleanFixture(string $path): void {
    if (is_link($path) || is_file($path)) { unlink($path); return; }
    if (!is_dir($path)) return;
    foreach (scandir($path) as $part) if ($part!=='.' && $part!=='..') cleanFixture($path.'/'.$part);
    rmdir($path);
}
$root = sys_get_temp_dir().'/achbot-updater-fixture-'.bin2hex(random_bytes(10));
if (!mkdir($root,0700)) throw new RuntimeException('fixture_create_failed');
$oldUmask=umask(0077);
try {
    $r = [fixtureRelease('v0.17.3',3),fixtureRelease('v0.17.1',1),fixtureRelease('v0.17.2',2),
        fixtureRelease('v0.17.4',4,false,true),fixtureRelease('v0.17.5',5,true)];
    $sel=Releases::selection($r,'v0.17.1');
    expect($sel['latest']['tag_name']==='v0.17.3' && $sel['next']['tag_name']==='v0.17.2','adjacent_stable');
    expect(Releases::selection($r,'v0.17.0')['next']===null,'no_invented_adoption');
    expect(Releases::selection($r,'v0.17.3')['next']===null,'latest_noop');
    rejected(fn()=>Releases::selection([$r[0],$r[0]],'v0.17.1'),'ambiguous_release');
    $release=fixtureRelease('v0.18.1',7);
    $name='achbot-v0.18.1-runtime.zip';
    foreach ([$name,$name.'.manifest.json','SHA256SUMS'] as $i=>$n) {
        $release['assets'][]=['id'=>70+$i,'name'=>$n,'size'=>100,
            'state'=>'uploaded','digest'=>'sha256:'.str_repeat('a',64),
            'browser_download_url'=>'https://github.com/owned-fixture/old/releases/download/v0.18.1/'.$n];
    }
    $pinned=Releases::assets($release);
    expect($pinned['archive']['url']==='https://api.github.com/repositories/1414837380/releases/assets/70',
        'immutable_repository_asset_endpoint');
    $renamed=$release;
    foreach ($renamed['assets'] as &$asset)
        $asset['browser_download_url']=str_replace('owned-fixture/old','new-owner/renamed',$asset['browser_download_url']);
    unset($asset);
    expect(Releases::assets($renamed)===$pinned,'rename_and_transfer_preserve_pins');
    $changed=$renamed;$changed['assets'][0]['id']=99;
    expect(Releases::assets($changed)!==$pinned,'replaced_asset_changes_pin');
    $changed=$renamed;$changed['assets'][0]['size']=101;
    expect(Releases::assets($changed)!==$pinned,'changed_asset_size_changes_pin');
    $changed=$renamed;$changed['assets'][0]['digest']='sha256:'.str_repeat('b',64);
    expect(Releases::assets($changed)!==$pinned,'changed_asset_digest_changes_pin');
    $changed=$renamed;$changed['assets'][0]['state']='new';
    rejected(fn()=>Releases::assets($changed),'unpublished_asset_rejected');
    $changed=$renamed;$changed['assets'][]=$changed['assets'][0];
    rejected(fn()=>Releases::assets($changed),'duplicate_asset_name_rejected');
    $files=['LICENSE'=>'fixture','bot.php'=>'<?php /* bot */','config.php'=>'<?php /* config */',
        'health.php'=>'<?php /* health */','baseInfo.example.php'=>'<?php /* example */',
        'src/Updater/Gate.php'=>'<?php /* gate */'];
    $records=[];
    $zip=new ZipArchive();
    expect($zip->open($root.'/runtime.zip',ZipArchive::CREATE|ZipArchive::EXCL)===true,'zip_create');
    foreach($files as $name=>$bytes){
        $zip->addFromString($name,$bytes);
        $zip->setExternalAttributesName($name,ZipArchive::OPSYS_UNIX,0100644<<16);
        $records[$name]=['size'=>strlen($bytes),'sha256'=>hash('sha256',$bytes)];
    }
    $zip->close();
    $m=['candidate'=>str_repeat('a',40),'tree'=>str_repeat('b',40),'files'=>$records,
        'file_count'=>count($records),'zip_sha256'=>hash_file('sha256',$root.'/runtime.zip'),
        'private_config_included'=>false,'sql_data_included'=>false,'schema_migration_included'=>false,
        'update'=>['protocol'=>1,'predecessor'=>'v0.17.1','predecessor_schema_sha256'=>str_repeat('c',64),
            'target_schema_sha256'=>str_repeat('c',64),'migration'=>null,'rollback_compatible'=>true]];
    $raw=json_encode($m,JSON_THROW_ON_ERROR);
    expect(Package::manifest($raw,hash('sha256',$raw))===$m,'manifest_accept');
    rejected(fn()=>Package::manifest($raw,str_repeat('d',64)),'manifest_bad_digest');
    rejected(fn()=>Package::transition($m,'v0.17.0'),'nonadjacent');
    $boundary=['files'=>[]];
    foreach (['bot.php','pay/back.php','pay/checkout.php','settings/cronRunner.php','src/Updater/Gate.php','update/index.php'] as $name)
        $boundary['files'][$name]=['sha256'=>hash('sha256',$name)];
    Package::stableBoundary($boundary,$boundary);
    $different=$boundary;$different['files']['bot.php']['sha256']=str_repeat('d',64);
    rejected(fn()=>Package::stableBoundary($boundary,$different),'changed_admission_requires_protocol_handoff');

    $changed=$m;$changed['update']['target_schema_sha256']=str_repeat('d',64);
    rejected(fn()=>Package::transition($changed),'missing_migration');
    foreach(['../baseInfo.php','baseInfo.php','update/baseInfo.php','src/.hidden.php','src//file.php','src/../../file.php','src/file.sql'] as $name)
        expect(!Package::member($name),'unsafe_member');
    mkdir($root.'/stage',0700);
    Package::stage($root.'/runtime.zip',$m,$root.'/stage');
    Package::verifyInstalled($root.'/stage',$m);
    file_put_contents($root.'/stage/config.php','drift');
    rejected(fn()=>Package::verifyInstalled($root.'/stage',$m),'installed_drift');
    mkdir($root.'/badstage',0700);
    file_put_contents($root.'/bad.zip','truncated');
    rejected(fn()=>Package::stage($root.'/bad.zip',$m,$root.'/badstage'),'corrupt_archive');
    mkdir($root.'/one',0700);mkdir($root.'/two',0700);
    expect(Gate::enter($root.'/one')===null,'unadopted_no_gate');
    $private=Gate::directory($root.'/one');
    mkdir($private,0700);touch($private.'/activation.lock');
    chmod($private.'/activation.lock',0600);
    $shared=Gate::enter($root.'/one');
    expect(is_resource($shared),'adopted_shared');
    touch($private.'/activation.pending');
    expect(Gate::enter($root.'/one')===false && Gate::enter($root.'/two')===null,'isolated_gate');
    $second=fopen($private.'/activation.lock','r');
    expect(!flock($second,LOCK_EX|LOCK_NB),'active_writer_drain');
    fclose($shared);
    expect(flock($second,LOCK_EX|LOCK_NB),'drained_writer');
    fclose($second);
    $exclusive=Gate::exclusive($root.'/one');
    expect(is_resource($exclusive),'exclusive_gate');
    unlink($private.'/activation.pending');
    expect(Gate::enter($root.'/one')===false,'lock_blocks_until_release');
    fclose($exclusive);
    $resumed=Gate::enter($root.'/one');
    expect(is_resource($resumed),'resumed_writer');
    fclose($resumed);
    // Runtime-only replacement/recovery is tested on a disposable installation.
    // Source bytes, private configuration and unknown local members remain distinct.
    $active=$root.'/active';mkdir($active,0700);
    foreach($files as $name=>$bytes) {
        $path=Package::path($active,$name,true);
        file_put_contents($path,$bytes);
    }
    chmod($active.'/src/Updater/Gate.php',0640);
    $privateBytes='<?php /* synthetic private config */';
    file_put_contents($active.'/baseInfo.php',$privateBytes);
    file_put_contents($active.'/custom.php','<?php /* keep custom */');
    $targetFiles=$files;
    $targetFiles['config.php']='<?php /* config updated */';
    $targetFiles['src/Updater/New.php']='<?php /* new module */';
    unset($targetFiles['src/Updater/Gate.php']);
    $target=$m;$target['files']=[];
    mkdir($root.'/target',0700);
    foreach($targetFiles as $name=>$bytes) {
        $target['files'][$name]=['size'=>strlen($bytes),'sha256'=>hash('sha256',$bytes)];
        file_put_contents(Package::path($root.'/target',$name,true),$bytes);
    }
    $target['file_count']=count($target['files']);
    mkdir($root.'/backup',0700);
    RuntimeFiles::prepare($active,$m,$target);
    $capacity=$target;
    $size=(int)(disk_free_space($active)*0.6);
    foreach (['src/Updater/GrowthOne.php','src/Updater/GrowthTwo.php'] as $name)
        $capacity['files'][$name]=['size'=>$size,'sha256'=>str_repeat('1',64)];
    rejected(fn()=>RuntimeFiles::prepare($active,$m,$capacity,false),'aggregate_growth_capacity_preflight');
    $modes=RuntimeFiles::backup($active,$m,$root.'/backup');
    file_put_contents($active.'/src/Updater/New.php','<?php /* unmanaged collision */');
    rejected(fn()=>RuntimeFiles::prepare($active,$m,$target),'unmanaged_collision');
    unlink($active.'/src/Updater/New.php');
    file_put_contents($active.'/config.php',$targetFiles['config.php']);
    RuntimeFiles::replace($active,$m,$target,$root.'/target');
    expect(!is_file($active.'/src/Updater/Gate.php') && is_file($active.'/src/Updater/New.php'),'interrupted_mixed_runtime_resumed');
    expect(file_get_contents($active.'/baseInfo.php')===$privateBytes &&
        file_get_contents($active.'/custom.php')==='<?php /* keep custom */','private_and_unknown_preserved');
    RuntimeFiles::replace($active,$target,$m,$root.'/backup',$modes);
    expect(!is_file($active.'/src/Updater/New.php') && is_file($active.'/src/Updater/Gate.php') &&
        (fileperms($active.'/src/Updater/Gate.php')&0777)===0640,'runtime_rollback_exact_modes');
    file_put_contents($active.'/config.php','<?php /* unknown third version */');
    rejected(fn()=>RuntimeFiles::replace($active,$m,$target,$root.'/target'),'unknown_runtime_preserved');
    expect(file_get_contents($active.'/config.php')==='<?php /* unknown third version */','third_version_not_overwritten');

    $storage=new Storage($active,true);
    $storage->write('operation.json',['id'=>'synthetic','phase'=>'download']);
    expect($storage->read('operation.json')['phase']==='download','durable_operation_readback');
    $storage->write('operation.json',['id'=>'synthetic','phase'=>'prepared']);
    expect($storage->read('operation.json')['phase']==='prepared','atomic_operation_transition');
    $first=$storage->lock('operation.lock');
    expect($storage->lock('operation.lock',false)===false,'single_operation_lease');
    fclose($first);
    $reopened=$storage->lock('operation.lock',false);
    expect(is_resource($reopened),'operation_recovery_lease');
    fclose($reopened);
    $storage->enableGate();
    $other=new Storage($root.'/two',true);
    expect($other->read('operation.json')===null && Gate::enter($root.'/two')===null,'independent_private_state');
    rejected(fn()=> $storage->remove('operation.lock'),'lock_inode_retained');
    $hash=password_hash('fixture-password',PASSWORD_DEFAULT);
    file_put_contents($active.'/baseInfo.php','<?php $botUrl="https://example.invalid/one";$botUsername="fixture";'.
        '$updaterUsername="owner";$updaterPasswordHash='.var_export($hash,true).';');
    $instance=Instance::read($active);
    expect($instance->configured() && $instance->authenticated('owner','fixture-password') &&
        !$instance->authenticated('other','fixture-password') && !$instance->authenticated('owner','wrong'),'independent_local_credentials');
    // Launch from a separate PHP request process, let it exit, then allow
    // the detached owned fixture worker to finish. No external service.
    mkdir($active.'/update',0700);
    $id=bin2hex(random_bytes(16));
    $job=$storage->operation($id,true);
    file_put_contents($active.'/update/cli.php', <<<'FIXTURE'
<?php
$dir=dirname(__DIR__).'/.achbot-updater/operation-'.$argv[2];
if ($argv[1]!=='worker') exit(1);
$deadline=microtime(true)+8;
while (!is_file($dir.'/parent-exited') && microtime(true)<$deadline) usleep(20000);
if (!is_file($dir.'/parent-exited')) exit(2);
file_put_contents($dir.'/receipt','detached-worker-completed');
FIXTURE);
    $launcher=proc_open([PHP_BINARY,'-r',
        'require $argv[1];$s=new AchBot\Updater\Storage($argv[2]);AchBot\Updater\Worker::launch($s,$argv[3]);',
        __DIR__.'/../src/Updater/Worker.php',$active,$id],
        [0=>['file','/dev/null','r'],1=>['file','/dev/null','a'],2=>['file','/dev/null','a']],$pipes);
    expect(is_resource($launcher) && proc_close($launcher)===0,'detached_launch_receipt');
    touch($job.'/parent-exited');
    $deadline=microtime(true)+8;
    while (!is_file($job.'/receipt') && microtime(true)<$deadline) usleep(20000);
    expect(is_file($job.'/receipt') && file_get_contents($job.'/receipt')==='detached-worker-completed',
        'worker_survives_launch_process_exit');
    expect((fileperms($job.'/worker.log')&0777)===0600,'worker_log_private');
    // The completed runtime, retained predecessor and stage have distinct
    // manifests. Exercise the same private lifecycle and operation lease.
    $lifeRoot=$root.'/lifecycle';mkdir($lifeRoot,0700);
    $beforeRoot=$root.'/lifecycle-before';mkdir($beforeRoot,0700);
    foreach ($files as $name=>$bytes) file_put_contents(Package::path($beforeRoot,$name,true),$bytes);
    $target['candidate']=str_repeat('e',40);$target['tree']=str_repeat('f',40);
    RuntimeFiles::backup($root.'/target',$target,$lifeRoot);
    file_put_contents($lifeRoot.'/baseInfo.php',$privateBytes);
    mkdir($lifeRoot.'/update',0700);
    file_put_contents($lifeRoot.'/update/.user.ini','fixture-local-setting');
    $ls=new Storage($lifeRoot,true);$lifecycle=new ArtifactLifecycle($ls);
    $prior=['tag'=>'v0.17.1','manifest'=>$m,'legacy'=>false];
    $live=['tag'=>'v0.17.2','manifest'=>$target,'legacy'=>false];
    $ls->write('installed.json',$live);
    $lid=bin2hex(random_bytes(16));$ld=$ls->operation($lid,true);
    mkdir($ld.'/backup',0700);mkdir($ld.'/stage',0700);mkdir($ld.'/download',0700);
    RuntimeFiles::backup($beforeRoot,$m,$ld.'/backup');
    RuntimeFiles::backup($lifeRoot,$target,$ld.'/stage');
    $artifactPins=[];
    foreach (['archive'=>'runtime.zip','manifest'=>'manifest.json','sums'=>'SHA256SUMS'] as $kind=>$name) {
        $bytes='owned artifact '.$kind;
        file_put_contents($ld.'/download/'.$name,$bytes);
        $artifactPins[$kind]=['size'=>strlen($bytes),'sha256'=>hash('sha256',$bytes)];
    }
    file_put_contents($ld.'/stage/unmanaged.txt','preserve');
    file_put_contents($ld.'/download/operator.txt','preserve');
    file_put_contents($ld.'/worker.log','useful diagnostic');
    $dbdir='database-'.str_repeat('a',24);mkdir($ld.'/'.$dbdir,0700);
    file_put_contents($ld.'/'.$dbdir.'/database.sql','synthetic backup');
    $op=['id'=>$lid,'phase'=>'complete','target'=>$live['tag'],'before'=>$prior,
        'after'=>['tag'=>$live['tag'],'manifest'=>$target,'assets'=>$artifactPins],
        'serving'=>['candidate'=>$target['candidate'],'tree'=>$target['tree']],
        'database_backup'=>['directory'=>$dbdir,'sha256'=>hash_file('sha256',$ld.'/'.$dbdir.'/database.sql')],
        'error'=>null,'updated_at'=>gmdate('c')];
    $ls->write('operation.json',$op);$ls->write('recovery.json',$op);
    // The one-time predecessor preservation runs outside the serving runtime.
    // It leaves the recovery pointer, exact backup and stage intact.
    $unprovenDownload=str_repeat('X',$artifactPins['archive']['size']);
    file_put_contents($ld.'/download/runtime.zip',$unprovenDownload);
    $preserve=__DIR__.'/preserve_updater_predecessor.php';
    $preserveProcess=proc_open([PHP_BINARY,$preserve,$lifeRoot],
        [0=>['file','/dev/null','r'],1=>['pipe','w'],2=>['pipe','w']],$pipes);
    $out=stream_get_contents($pipes[1]);$err=stream_get_contents($pipes[2]);
    fclose($pipes[1]);fclose($pipes[2]);
    if (proc_close($preserveProcess)!==0) throw new RuntimeException($err);
    $preserved=json_decode($out,true,512,JSON_THROW_ON_ERROR);
    $saved=$ls->directory.'/'.$preserved['preserved'];
    $savedDir=$saved.'/operation-'.$lid;
    $savedReceipt=json_decode(file_get_contents($saved.'/receipt.json'),true,512,JSON_THROW_ON_ERROR);
    expect($preserved['recovery_id']===$lid && $ls->read('recovery.json')===$op &&
        $ls->read('operation.json')===$op && is_file($ld.'/stage/config.php') &&
        is_file($ld.'/backup/config.php'),'predecessor_preservation_leaves_live_recovery_intact');
    expect(file_get_contents($savedDir.'/worker.log')==='useful diagnostic' &&
        file_get_contents($savedDir.'/'.$dbdir.'/database.sql')==='synthetic backup' &&
        file_get_contents($savedDir.'/stage/unmanaged.txt')==='preserve' &&
        file_get_contents($savedDir.'/download/operator.txt')==='preserve' &&
        !is_file($savedDir.'/stage/config.php') && !is_file($savedDir.'/backup/config.php') &&
        !is_file($savedDir.'/download/manifest.json') &&
        file_get_contents($savedDir.'/download/runtime.zip')===$unprovenDownload &&
        $savedReceipt['excluded_verified_duplicate_counts'][$lid]>0,
        'predecessor_preservation_copies_unique_evidence_not_verified_duplicates');
    file_put_contents($ld.'/download/runtime.zip','owned artifact archive');
    $emptyId=bin2hex(random_bytes(16));$empty=$ls->operation($emptyId,true);
    $unknownId=bin2hex(random_bytes(16));$unknown=$ls->operation($unknownId,true);
    file_put_contents($unknown.'/unknown.txt','unique evidence');
    $lease=$ls->lock('operation.lock');
    $lifecycle->reconcile();
    expect(is_file($ld.'/download/runtime.zip') && is_dir($empty),'active_lease_preserves_artifacts');
    fclose($lease);
    $ls->write('activation.pending',['id'=>$lid]);
    $lifecycle->reconcile();
    expect(is_file($ld.'/stage/config.php') && is_dir($empty),'pending_activation_preserves_artifacts');
    $ls->remove('activation.pending');
    $lifecycle->reconcile();
    expect($ls->read('recovery.json')['artifact_retirement']==='retired' &&
        !is_file($ld.'/stage/config.php') && !is_file($ld.'/download/runtime.zip') &&
        !is_dir($empty),'completed_artifacts_and_empty_orphan_retired');
    expect(is_file($ld.'/backup/config.php') && is_file($ld.'/'.$dbdir.'/database.sql') &&
        is_file($ld.'/worker.log') && is_file($ld.'/stage/unmanaged.txt') &&
        is_file($ld.'/download/operator.txt') && is_file($unknown.'/unknown.txt') &&
        file_get_contents($lifeRoot.'/update/.user.ini')==='fixture-local-setting' &&
        file_get_contents($lifeRoot.'/baseInfo.php')===$privateBytes,'recovery_diagnostics_and_unknown_files_preserved');
    $receipt=$ls->read('recovery.json');
    $lifecycle->reconcile();
    expect($ls->read('recovery.json')===$receipt,'artifact_cleanup_idempotent');
    $lease=$ls->lock('operation.lock');
    $restored=$lifecycle->prepareRollback($receipt,$live);
    Package::verifyInstalled($ld.'/stage',$target);
    expect(!isset($restored['artifact_retirement']) &&
        is_file($ld.'/stage/unmanaged.txt'),'exact_target_stage_rebuilt_before_rollback');
    $restored['artifact_retirement']='retiring';$ls->write('recovery.json',$restored);
    unlink($ld.'/stage/config.php');
    $restored=$lifecycle->prepareRollback($restored,$live);
    Package::verifyInstalled($ld.'/stage',$target);
    expect(!isset($restored['artifact_retirement']),'interrupted_stage_rebuild_resumes_exactly');
    $restored['artifact_retirement']='retiring';$ls->write('recovery.json',$restored);
    file_put_contents($ld.'/stage/config.php','unexpected staged content');
    rejected(fn()=> $lifecycle->prepareRollback($restored,$live),'stage_rebuild_refuses_unknown_member');
    expect(file_get_contents($ld.'/stage/config.php')==='unexpected staged content' &&
        !is_file($ls->directory.'/activation.pending'),'stage_rebuild_failure_preserves_unknown_and_no_fence');
    file_put_contents($ld.'/stage/config.php',$targetFiles['config.php']);
    // Model interruption after member publication, before the leaf sync.
    // Every member already exists, so no copy path can mask missing fsync.
    $GLOBALS['updater_sync_paths']=[];
    $GLOBALS['updater_sync_failure']=$ld.'/stage/src/Updater';
    rejected(fn()=> $lifecycle->prepareRollback($restored,$live),'leaf_directory_sync_failure');
    expect(in_array($ld.'/stage/src/Updater',$GLOBALS['updater_sync_paths'],true) &&
        $ls->read('recovery.json')['artifact_retirement']==='retiring' &&
        !is_file($ls->directory.'/activation.pending'),'sync_failure_preserves_intent_and_no_fence');
    unset($GLOBALS['updater_sync_failure']);
    $GLOBALS['updater_sync_paths']=[];
    $restored=$lifecycle->prepareRollback($restored,$live);
    expect(in_array($ld.'/stage/src/Updater',$GLOBALS['updater_sync_paths'],true) &&
        in_array($ld.'/stage/src',$GLOBALS['updater_sync_paths'],true) &&
        in_array($ld.'/stage',$GLOBALS['updater_sync_paths'],true) &&
        in_array($ld,$GLOBALS['updater_sync_paths'],true) &&
        !isset($restored['artifact_retirement']),'resumed_reconstruction_syncs_leaf_root_and_parent');
    unset($GLOBALS['updater_sync_paths']);
    // A later regular file at a previously managed name is not owned.
    $restored['artifact_retirement']='retiring';$ls->write('recovery.json',$restored);
    $changedStage=str_repeat('X',$target['files']['config.php']['size']);
    file_put_contents($ld.'/stage/config.php',$changedStage);
    unlink($ld.'/stage/bot.php');
    fclose($lease);
    $lifecycle->reconcile();
    expect(file_get_contents($ld.'/stage/config.php')===$changedStage &&
        !is_file($ld.'/stage/health.php') &&
        $ls->read('recovery.json')['artifact_retirement']==='retiring' &&
        $ls->read('operation.json')['cleanup_warning']==='artifact_member_unproven:stage/config.php',
        'resumed_retirement_keeps_changed_regular_member');
    unlink($ld.'/stage/config.php');
    $lifecycle->reconcile();
    expect($ls->read('recovery.json')['artifact_retirement']==='retired',
        'resumed_retirement_finishes_verified_members');
    $lease=$ls->lock('operation.lock');
    $lifecycle->prepareRollback($ls->read('recovery.json'),$live);
    fclose($lease);
    // Cleanup failure is separate from successful activation. A symlink
    // at a known artifact path must not be traversed or removed.
    symlink($unknown.'/unknown.txt',$ld.'/download/runtime.zip');
    $lifecycle->reconcile();
    expect($ls->read('operation.json')['phase']==='complete' &&
        $ls->read('operation.json')['cleanup_warning']==='artifact_member_unsafe:download/runtime.zip' &&
        $ls->read('recovery.json')['artifact_retirement']==='retiring' &&
        is_link($ld.'/download/runtime.zip') && file_get_contents($unknown.'/unknown.txt')==='unique evidence',
        'cleanup_failure_keeps_success_and_diagnostic');
    unlink($ld.'/download/runtime.zip');
    $lifecycle->reconcile();
    expect(!isset($ls->read('operation.json')['cleanup_warning']) &&
        $ls->read('recovery.json')['artifact_retirement']==='retired','cleanup_failure_retried_without_activation');
    // Replacing the recovery point preserves the old migration dump and
    // its compact identity but retires its now-redundant runtime backup.
    $lease=$ls->lock('operation.lock');
    $lifecycle->remember($ls->read('recovery.json'));
    fclose($lease);
    $lifecycle->reconcile();
    expect(is_file($ld.'/backup/config.php'),'retirement_receipt_cannot_override_recovery_pointer');
    $next=$target;$next['candidate']=str_repeat('8',40);$next['tree']=str_repeat('9',40);
    $nextLive=['tag'=>'v0.17.3','manifest'=>$next,'legacy'=>false];
    $nid=bin2hex(random_bytes(16));$nd=$ls->operation($nid,true);
    mkdir($nd.'/backup',0700);mkdir($nd.'/stage',0700);
    RuntimeFiles::backup($lifeRoot,$target,$nd.'/backup');
    RuntimeFiles::backup($lifeRoot,$next,$nd.'/stage');
    $newOp=['id'=>$nid,'phase'=>'complete','target'=>$nextLive['tag'],'before'=>$live,
        'after'=>['tag'=>$nextLive['tag'],'manifest'=>$next],
        'serving'=>['candidate'=>$next['candidate'],'tree'=>$next['tree']],
        'error'=>null,'updated_at'=>gmdate('c')];
    $ls->write('installed.json',$nextLive);$ls->write('operation.json',$newOp);$ls->write('recovery.json',$newOp);
    $changedBackup=str_repeat('X',$m['files']['config.php']['size']);
    file_put_contents($ld.'/backup/config.php',$changedBackup);
    $lifecycle->reconcile();
    expect(file_get_contents($ld.'/backup/config.php')===$changedBackup &&
        !is_file($ld.'/backup/health.php') &&
        $ls->read('operation.json')['cleanup_warning']==='artifact_member_unproven:backup/config.php',
        'superseded_retirement_keeps_changed_regular_member');
    unlink($ld.'/backup/config.php');
    $lifecycle->reconcile();
    expect(!is_dir($ld.'/backup') && is_file($ld.'/'.$dbdir.'/database.sql') &&
        $ls->retirement($lid)['retired']===true && is_dir($nd.'/backup') &&
        $ls->read('recovery.json')['id']===$nid,'superseded_recovery_retired_preserving_migration_evidence');
    // A stopped preparation is distinguishable from a worker merely
    // queued for launch, and from an interrupted activation.
    $fid=bin2hex(random_bytes(16));$fd=$ls->operation($fid,true);
    mkdir($fd.'/download',0700);mkdir($fd.'/stage',0700);
    file_put_contents($fd.'/download/runtime.zip','partial archive');
    file_put_contents(Package::path($fd.'/stage','config.php',true),'partial file');
    file_put_contents(Package::path($fd.'/stage','health.php',true),file_get_contents($lifeRoot.'/health.php'));
    file_put_contents($fd.'/download/manifest.json','owned artifact manifest');
    $failed=['id'=>$fid,'phase'=>'stage','target'=>'v0.17.4','from_commit'=>$next['candidate'],
        'from_tag'=>$nextLive['tag'],'before'=>$nextLive,
        'after'=>['manifest'=>$next,'assets'=>$artifactPins],'updated_at'=>gmdate('c')];
    $ls->write('operation.json',$failed);
    $lifecycle->reconcile();
    expect($ls->read('operation.json')['phase']==='failed_before_activation' &&
        $ls->read('operation.json')['error']==='interrupted_preparation' &&
        $ls->read('recovery.json')['id']===$nid,'abandoned_preparation_reconciled_without_losing_recovery');
    expect(!is_file($fd.'/stage/health.php') && !is_file($fd.'/download/manifest.json') &&
        file_get_contents($fd.'/stage/config.php')==='partial file' &&
        file_get_contents($fd.'/download/runtime.zip')==='partial archive' &&
        str_starts_with($ls->read('operation.json')['cleanup_warning'],'artifact_member_unproven:'),
        'abandoned_partial_operation_retires_only_proven_members');
    $qid=bin2hex(random_bytes(16));$qd=$ls->operation($qid,true);
    $ls->write('operation.json',['id'=>$qid,'phase'=>'queued','from_commit'=>$next['candidate'],'updated_at'=>gmdate('c')]);
    $lifecycle->reconcile();
    expect($ls->read('operation.json')['phase']==='queued' && is_dir($qd),'queued_worker_not_mistaken_for_abandonment');
    $ls->write('operation.json',$newOp);
    $lifecycle->reconcile();
    expect($ls->retirement($fid)['error']==='interrupted_preparation' &&
        file_get_contents($fd.'/stage/config.php')==='partial file','failed_operation_diagnostic_survives_pointer_replacement');
    // Launch may fail before worker.log exists; selecting another recovery
    // still preserves the exact terminal failure before pointer replacement.
    $launchId=bin2hex(random_bytes(16));$launchDir=$ls->operation($launchId,true);
    $launch=['id'=>$launchId,'phase'=>'failed_before_activation','target'=>'v0.17.4',
        'from_commit'=>$next['candidate'],'updated_at'=>gmdate('c'),'error'=>'worker_php_cli_unavailable'];
    $lease=$ls->lock('operation.lock');
    $nextOp=$lifecycle->preserveBeforeReplacement($launch,$newOp);
    expect(!is_file($launchDir.'/worker.log') &&
        $ls->retirement($launchId)['error']==='worker_php_cli_unavailable' &&
        $nextOp['id']===$nid,'pre_log_launch_error_retained_before_pointer_replacement');
    $rollbackFailure=$newOp;
    $rollbackFailure['phase']='failed_before_activation';
    $rollbackFailure['direction']='rollback';
    $rollbackFailure['error']='rollback_schema_changed';
    $lifecycle->remember($newOp);
    $lifecycle->remember($rollbackFailure);
    $lifecycle->remember($newOp,true);
    expect($ls->retirement($nid)['error']==='rollback_schema_changed' &&
        $ls->retirement($nid)['direction']==='rollback','historical_recovery_does_not_overwrite_later_failure');
    $rollbackSuccess=$rollbackFailure;$rollbackSuccess['phase']='rolled_back';$rollbackSuccess['error']=null;
    $lifecycle->remember($rollbackSuccess);
    $record=$ls->retirement($nid);
    expect($record['phase']==='rolled_back' && $record['error']===null &&
        in_array('rollback_schema_changed',array_column($record['diagnostics'],'error'),true),
        'receipt_updates_terminal_outcome_preserving_earlier_error');
    // A failed retirement receipt cannot prevent queuing a valid rollback.
    $deferredId=bin2hex(random_bytes(16));$deferredDir=$ls->operation($deferredId,true);
    $deferred=$launch;$deferred['id']=$deferredId;
    symlink($unknown.'/unknown.txt',$deferredDir.'/retirement.json');
    $queued=$lifecycle->preserveBeforeReplacement($deferred,$newOp);
    expect($queued['cleanup_warning']==='retirement_record_failed:'.$deferredId &&
        in_array('worker_php_cli_unavailable',array_column($queued['deferred_diagnostics'][$deferredId],'error'),true) &&
        is_link($deferredDir.'/retirement.json'),'receipt_failure_carries_exact_diagnostic_without_veto');
    $ls->write('operation.json',$queued);
    fclose($lease);
    $lifecycle->reconcile();
    expect(isset($ls->read('operation.json')['deferred_diagnostics'][$deferredId]),
        'deferred_diagnostic_survives_failed_retry');
    unlink($deferredDir.'/retirement.json');
    $lifecycle->reconcile();
    expect(!isset($ls->read('operation.json')['deferred_diagnostics']) &&
        in_array('worker_php_cli_unavailable',array_column($ls->retirement($deferredId)['diagnostics'],'error'),true) &&
        $ls->retirement($deferredId)['preservation_only']===true &&
        $ls->retirement($deferredId)['phase']==='failed_before_activation' &&
        $ls->retirement($deferredId)['error']==='worker_php_cli_unavailable',
        'deferred_diagnostic_durably_reconciled_without_cleanup_authority');
    echo json_encode(['complete'=>true,'cases'=>count($GLOBALS['cases']),'checks'=>$GLOBALS['cases'],
        'owned_fixture'=>true,'production_mutations'=>0],JSON_THROW_ON_ERROR).PHP_EOL;

} finally { umask($oldUmask);cleanFixture($root); }
}
