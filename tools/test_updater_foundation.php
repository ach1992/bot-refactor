<?php
declare(strict_types=1);
require __DIR__.'/../src/Updater/Releases.php';
require __DIR__.'/../src/Updater/Gate.php';
require __DIR__.'/../src/Updater/RuntimeFiles.php';
require __DIR__.'/../src/Updater/Storage.php';
require __DIR__.'/../src/Updater/Instance.php';
require __DIR__.'/../src/Updater/Worker.php';

use AchBot\Updater\Package;
use AchBot\Updater\Releases;
use AchBot\Updater\Gate;
use AchBot\Updater\RuntimeFiles;
use AchBot\Updater\Storage;
use AchBot\Updater\Instance;
use AchBot\Updater\Worker;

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
    echo json_encode(['complete'=>true,'cases'=>count($GLOBALS['cases']),'checks'=>$GLOBALS['cases'],
        'owned_fixture'=>true,'production_mutations'=>0],JSON_THROW_ON_ERROR).PHP_EOL;

} finally { umask($oldUmask);cleanFixture($root); }
