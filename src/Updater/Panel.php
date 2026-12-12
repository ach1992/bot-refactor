<?php
declare(strict_types=1);

// The management surface deliberately does not load bot/config.php, messages,
// Telegram, or the database. It must remain usable when the bot is unavailable.
if (!isset($root,$codeRoot) || realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {
    http_response_code(404);exit;
}
require_once $codeRoot.'/src/Updater/Preparation.php';

use AchBot\Updater\Instance;
use AchBot\Updater\Storage;
use AchBot\Updater\Preparation;
use AchBot\Updater\Releases;
use AchBot\Updater\ArtifactLifecycle;

header('Cache-Control: no-store, max-age=0');
header('Referrer-Policy: no-referrer');
header('X-Content-Type-Options: nosniff');
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'");
header('Content-Type: text/html; charset=utf-8');
if (!in_array(strtolower((string)($_SERVER['HTTPS']??'')),['on','1'],true)) {
    http_response_code(403);
    echo 'HTTPS required.';
    exit;
}
$method=$_SERVER['REQUEST_METHOD']??'GET';
if (!in_array($method,['GET','POST','HEAD'],true)) {
    header('Allow: GET, HEAD, POST');
    http_response_code(405);
    exit;
}
function achbotUpdaterEscape(mixed $value): string {
    return htmlspecialchars((string)$value,ENT_QUOTES|ENT_SUBSTITUTE,'UTF-8');
}
function achbotUpdaterSafeError(Throwable $e): string {
    $value=$e->getMessage();
    return $e instanceof RuntimeException &&
        preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$value)
        ? $value : 'updater_operation_unavailable';
}
try {
    $instance=Instance::read($root);
} catch (Throwable) {
    http_response_code(503);
    echo 'Updater configuration unavailable.';
    exit;
}
$cookiePath=rtrim((string)(parse_url($instance->url,PHP_URL_PATH)??''),'/').'/update/';
session_name('ACHBOT_UPDATE_'.substr(hash('sha256',$root),0,24));
session_set_cookie_params(['lifetime'=>0,'path'=>$cookiePath,'secure'=>true,'httponly'=>true,'samesite'=>'Strict']);
ini_set('session.use_strict_mode','1');
ini_set('session.use_only_cookies','1');
if (!session_start()) {
    http_response_code(503);
    exit;
}
$_SESSION['csrf']??=bin2hex(random_bytes(32));
$authorized=$instance->configured() && is_string($_SESSION['identity']??null) &&
    hash_equals($instance->credentialIdentity(),$_SESSION['identity']);
$error=null;
$check=null;
$status=['installed'=>null,'commit'=>null,'legacy'=>null,'operation'=>null];
if ($method==='POST') {
    $action=$_POST['action']??null;
    $csrf=$_POST['csrf']??null;
    if (!is_string($csrf) || !hash_equals($_SESSION['csrf'],$csrf)) {
        http_response_code(403);
        $error='Invalid request. Refresh the page and try again.';
    } elseif ($action==='login') {
        $username=$_POST['username']??null;
        $password=$_POST['password']??null;
        if (is_string($username) && is_string($password) && $instance->authenticated($username,$password)) {
            session_regenerate_id(true);
            $_SESSION=['identity'=>$instance->credentialIdentity(),'csrf'=>bin2hex(random_bytes(32))];
            $authorized=true;
            header('Location: ./',true,303);
            exit;
        }
        http_response_code(401);
        $error='Incorrect username or password.';
    } elseif (!$authorized) {
        http_response_code(403);
        $error='Sign in to continue.';
    } elseif ($action==='logout') {
        $_SESSION=[];
        setcookie(session_name(),'', ['expires'=>time()-3600,'path'=>$cookiePath,'secure'=>true,
            'httponly'=>true,'samesite'=>'Strict']);
        session_destroy();
        header('Location: ./',true,303);
        exit;
    } elseif (!in_array($action,['check','update','recover','rollback'],true)) {
        http_response_code(400);
        $error='Unknown request.';
    }
}
$csrf=(string)$_SESSION['csrf'];
session_write_close();
if ($authorized) {
    try {
        $storage=new Storage($root);
        $engine=new Preparation($instance,$storage);
        // The first transition into this release may have been performed
        // by its older predecessor worker. Reconcile on the first normal
        // authenticated panel load, never from the pending backup panel.
        if ($method==='GET' && $codeRoot===$root)
            (new ArtifactLifecycle($storage))->reconcile();
        $check=$storage->read('check.json');
        $status=$engine->status();
        if ($method==='POST' && $error===null) {
            $action=$_POST['action']??null;
            if ($action==='check') {$check=$engine->check();$status=$engine->status();}
            elseif (in_array($action,['update','recover','rollback'],true)) {
                if ($action==='update') {
                    if ($codeRoot!==$root) { header('Location: ./',true,303);exit; }
                    $releaseId=$_POST['release_id']??null;
                    if (!is_string($releaseId) || !ctype_digit($releaseId) ||
                        (string)(int)$releaseId!==$releaseId || (int)$releaseId!==($check['next_release_id']??null))
                        throw new RuntimeException('release_selection_changed_check_again');
                    $engine->start((int)$releaseId);
                }
                else $engine->requestRecovery($action==='rollback');
                header('Location: ./',true,303);exit;
            }
        }
    } catch (Throwable $e) {
        $error??=achbotUpdaterSafeError($e);
    }
}
if ($method==='HEAD') exit;
function achbotUpdaterCsrf(string $csrf): void {
    echo '<input type="hidden" name="csrf" value="'.achbotUpdaterEscape($csrf).'">';
}

function achbotUpdaterPhaseLabel(string $phase): string {
    return match ($phase) {
        'queued'=>'Queued',
        'download'=>'Downloading release',
        'stage'=>'Verifying and staging release',
        'prepared'=>'Release prepared',
        'fencing'=>'Pausing application traffic',
        'fenced'=>'Application traffic paused',
        'backup_database'=>'Backing up database',
        'migration_ready'=>'Migration ready',
        'migrating'=>'Applying migration',
        'activating'=>'Installing release',
        'postflight'=>'Verifying installation',
        'recover_queued'=>'Recovery queued',
        'rollback_queued'=>'Rollback queued',
        'failed_before_activation'=>'Failed before activation',
        'recovery_required'=>'Recovery required',
        'complete'=>'Installation verified',
        'rolled_back'=>'Previous installation verified',
        default=>'Operation status unavailable',
    };
}

function achbotUpdaterErrorAdvice(string $error,bool $pending): string {
    $code=explode(':',$error,2)[0];
    return match($code) {
        'worker_php_cli_unavailable','worker_process_unavailable','worker_detach_unavailable','worker_launch_failed'
            =>'The update worker could not start. Verify the PHP CLI and Updater host setup before retrying.',
        'github_unavailable','release_assets_changed','release_selection_changed_check_again'
            =>'The release information could not be confirmed. Check for updates again before retrying.',
        'release_asset_digest_mismatch','release_asset_size_mismatch','archive_digest_mismatch','manifest_digest_mismatch'
            =>'The downloaded release could not be verified. Check for updates and retry with the official release.',
        'private_storage_http_unproven','private_storage_unsafe','private_storage_file_unsafe'
            =>'Updater private storage could not be verified. Check the host privacy and file permissions before retrying.',
        'cron_activation_participation_unproven'
            =>'The scheduler participation is not verified. Complete the Updater and Cron doctor checks.',
        'installed_member_mismatch','managed_member_unknown','managed_member_missing','stage_restore_identity_changed','stage_restore_member_mismatch'
            =>'Managed files do not match the expected release. Verify the installation before continuing.',
        'interrupted_preparation'
            =>'Preparation was interrupted before activation. Check for updates and retry when ready.',
        'database_dump_failed','database_dump_incomplete','migration_backup_unverified'
            =>'The database backup could not be verified. Check the backup setup before continuing.',
        'rollback_incompatible','rollback_data_compatibility_unproven','rollback_unavailable'
            =>'Rollback could not be verified for the current installation and data. Review the recovery details.',
        'migration_state_requires_recovery','migration_apply_failed','migration_after_state_unproven'
            =>'The migration state needs attention. Follow the release-specific recovery instructions; do not replay the migration blindly.',
        default=>$pending
            ?'The operation could not finish. Review the recovery details and use an available recovery action.'
            :'The request could not finish. Review the technical details before trying again.',
    };
}

$installed=$status['installed']??null;
$matchingCheck=is_array($check) && ($check['installed']??null)===$installed;
$latest=$matchingCheck?($check['latest']??null):null;
$next=$matchingCheck?($check['next']??null):null;
$canUpdate=!empty($status['can_update']) && $matchingCheck && $next!==null;
$op=is_array($status['operation']??null)?$status['operation']:null;
$phase=$op['phase']??null;
$active=!empty($op['operation_lease_held']);
$canRecover=!empty($status['can_recover']);
$canRollback=!empty($status['can_rollback']);
$pending=!empty($status['activation_pending']);
$terminal=in_array($phase,['complete','rolled_back','failed_before_activation'],true);
$direction=$op['direction']??'forward';
$destination=$op['destination']??$op['target']??null;
$operationError=is_string($op['error']??null)?$op['error']:null;
$cleanupWarning=is_string($op['cleanup_warning']??null)?$op['cleanup_warning']:null;
$requestCode=is_string($error)&&preg_match('/\A[a-z][a-z0-9_]*(?::[A-Za-z0-9_.\/-]+){0,3}\z/D',$error)?$error:null;
$tone='neutral';
$phaseLabel=$op===null?($installed!==null?'No update in progress':'Operation status not verified')
    :achbotUpdaterPhaseLabel((string)$phase);
if ($active) {
    $headline=$direction==='rollback'?'Rollback in progress':($pending&&$phase==='recover_queued'?'Recovery in progress':'Update in progress');
    if ($pending&&$terminal) $phaseLabel='Finalizing activation';
    $description='The operation is running. You may safely close this page; status refreshes automatically.';
    $tone='accent';
} elseif ($pending || $phase==='recovery_required') {
    $headline='Recovery required';
    $description='Activation is not complete. Use an available recovery action before normal service resumes.';
    $tone='warning';
} elseif ($op!==null && !$terminal) {
    $headline='Operation awaiting continuation';
    $description='No active worker was observed. Refresh the status or use an available recovery action.';
    $tone='warning';
} elseif ($phase==='failed_before_activation') {
    $headline=$direction==='rollback'?'Rollback failed':'Update failed';
    $description='The operation failed before activation. The existing installation was not replaced by this operation.';
    $tone='danger';
} elseif ($phase==='complete') {
    $headline='Update completed';
    $description='The new release has been installed and verified.';
    $tone='success';
} elseif ($phase==='rolled_back') {
    $headline='Rollback completed';
    $description='The previous release has been restored and verified.';
    $tone='success';
} elseif (($status['legacy']??null)===true) {
    $headline='Local setup required';
    $description='Complete the initial Updater adoption on the server before installing updates.';
    $tone='warning';
} elseif ($installed===null) {
    $headline='Installed version not verified';
    $description='Verify the installation and complete local Updater setup.';
} elseif ($canUpdate) {
    $headline='Update available';
    $description='Install the next stable release for this installation.';
    $tone='accent';
} elseif ($matchingCheck && $latest===$installed && $next===null) {
    $headline='Up to date';
    $description='The installed version matches the latest checked stable release.';
    $tone='success';
} else {
    $headline='Check for updates';
    $description='Check the stable release channel to see the next available update.';
}
?>
<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<?php if($method==='GET' && $authorized && $active):?><meta http-equiv="refresh" content="3"><?php endif;?>
<title>Freedom Shop | Updater</title>
<style>
:root{color-scheme:light;--ink:#182235;--muted:#5c6b80;--border:#e0e5ee;--accent:#305acf;--accent-hover:#244bb7;--bg:#f6f8fb;--surface:#fff;--soft:#f1f5fb;--danger:#9b2424;--warning:#8b5410;--success:#23734c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;min-height:100vh;min-width:0}
h1,h2,p{margin:0}h1{font-size:clamp(1.45rem,3vw,1.75rem);font-weight:720;letter-spacing:-.035em;line-height:1.25}h2{font-size:1rem;font-weight:680;line-height:1.4;letter-spacing:-.01em}
small,.muted{color:var(--muted);font-size:.86rem}bdi,code{overflow-wrap:anywhere}code{font: .85rem/1.5 ui-monospace,SFMono-Regular,Consolas,monospace}
.topbar{background:var(--surface);border-bottom:1px solid var(--border)}
.topbar-inner{max-width:1040px;min-height:68px;margin:auto;padding:12px 28px;display:flex;justify-content:space-between;align-items:center;gap:16px}
.brand{display:flex;gap:11px;align-items:center;font-weight:720;letter-spacing:-.025em;min-width:0}
.brand-mark{width:34px;height:34px;flex:0 0 34px;background:#263e67;border-radius:9px;color:#fff;display:grid;place-items:center}
.brand-mark svg{width:22px;height:22px}
.brand-meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap;min-width:0}.brand-meta .muted{font-weight:500;letter-spacing:0}
main{width:min(100%,960px);margin:0 auto;padding:44px 28px 56px}
.login-area{min-height:calc(100vh - 69px);display:grid;place-items:center;padding:28px 20px 64px}
.login-card{width:min(100%,420px);padding:32px;background:var(--surface);border:1px solid var(--border);border-radius:16px;box-shadow:0 12px 36px #142d5210}
.login-card .intro{margin-top:9px;margin-bottom:24px}
.field{margin-bottom:18px}.field label{display:block;font-size:.87rem;font-weight:650;margin-bottom:7px}
input,button{font:inherit}input:not([type=hidden]){display:block;width:100%;min-height:46px;padding:11px 13px;border:1px solid #aeb9ca;border-radius:8px;background:#fff;color:var(--ink)}
input::placeholder{color:#657389}
button,.button{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:42px;padding:10px 16px;border:1px solid var(--accent);border-radius:8px;color:#fff;background:var(--accent);font-size:.88rem;font-weight:650;line-height:1.3;text-align:center;text-decoration:none;cursor:pointer}
button:hover,.button:hover{background:var(--accent-hover);border-color:var(--accent-hover)}
button.secondary,.button.secondary{background:#fff;color:#34455d;border-color:#cbd4e2}
button.secondary:hover,.button.secondary:hover{background:var(--soft);border-color:#aeb9ca}
button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid #769cf8;outline-offset:3px}
.login-card button{width:100%;margin-top:5px}.owner-note{margin-top:20px;display:flex;align-items:center;justify-content:center;gap:7px;text-align:center}
.page-heading{display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap;margin-bottom:25px}
.page-heading p{margin-top:7px;overflow-wrap:anywhere}
.stack{display:grid;gap:16px}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:14px;min-width:0;overflow:hidden}
.panel-body{padding:24px}.panel h2{margin-bottom:10px}
.state{display:flex;align-items:center;gap:8px;font-size:.88rem;font-weight:680;color:var(--muted);margin-bottom:15px}
.state::before{content:"";display:block;width:9px;height:9px;border-radius:50%;background:currentColor;flex:0 0 9px}
.state.accent{color:#2854b8}.state.success{color:var(--success)}.state.warning{color:var(--warning)}.state.danger{color:var(--danger)}
.versions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px;align-items:start;margin:18px 0 4px}
.version-label{font-size:.84rem;color:var(--muted);margin-bottom:6px}
.version-value{font-size:clamp(1.3rem,4vw,1.9rem);line-height:1.2;letter-spacing:-.045em;font-weight:740;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.actions form,.topbar form,.page-heading form{margin:0}
.status-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap}
.status-heading h2{margin-bottom:5px;font-size:1.22rem;line-height:1.35}.status-copy{margin:14px 0 17px}.status-copy p+p{margin-top:7px}.status-copy .notice{margin-top:12px;margin-bottom:0}.status-phase{font-weight:650;color:var(--ink)}.progress{height:6px;background:#e3eaf4;border-radius:99px;overflow:hidden;margin-top:15px}.progress span{display:block;width:34%;height:100%;background:var(--accent);border-radius:99px;animation:updater-progress 1.8s ease-in-out infinite alternate}@keyframes updater-progress{from{transform:translateX(0)}to{transform:translateX(194%)}}@media(prefers-reduced-motion:reduce){.progress span{animation:none;width:100%;background:repeating-linear-gradient(135deg,var(--accent),var(--accent) 8px,#9eb5eb 8px,#9eb5eb 15px)}}
.facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 24px;margin:20px 0}
.facts dt{color:var(--muted);font-size:.82rem;margin-bottom:4px}.facts dd{margin:0;font-size:.91rem;font-weight:560;overflow-wrap:anywhere}
.release-notes{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;color:#34455d;font:inherit;font-size:.9rem}
.notice{border:1px solid #edc9c9;background:#fff5f5;color:var(--danger);padding:12px 15px;border-radius:9px;overflow-wrap:anywhere;margin-bottom:16px;font-size:.88rem}
.notice p+p{margin-top:4px}
.panel .notice{margin:0 0 16px}.login-card .notice{margin:0 0 20px}
.warning-note{color:var(--warning);font-size:.85rem;margin:12px 0}.disclosure summary{padding:18px 24px;cursor:pointer;font-weight:680;list-style-position:inside;overflow-wrap:anywhere}.disclosure summary:focus-visible{outline:3px solid #769cf8;outline-offset:-4px}.disclosure[open] summary{border-bottom:1px solid var(--border)}.disclosure .panel-body{padding-top:16px}.disclosure .facts{margin:0}.footer-note{font-size:.78rem;color:var(--muted);overflow-wrap:anywhere;margin-top:17px}
@media(max-width:520px){
.topbar-inner{padding:12px 16px;min-height:64px}.brand-meta{gap:2px 10px}.brand-mark{width:30px;height:30px;flex-basis:30px}
main{padding:28px 16px 40px}.login-area{padding:22px 16px 40px}.login-card{padding:24px}
.panel-body{padding:18px}.versions{grid-template-columns:minmax(0,1fr);gap:12px}.versions>div{display:flex;justify-content:space-between;align-items:center;gap:16px}.version-label{margin:0}.version-value{font-size:1.2rem;text-align:right}.disclosure summary{padding:16px 18px}.actions form,.actions .button{max-width:100%}
.facts{grid-template-columns:minmax(0,1fr);gap:12px}.page-heading{margin-bottom:18px}
}
@media(max-width:340px){.versions>div{align-items:flex-start;flex-direction:column;gap:4px}.version-value{text-align:left}.brand-meta .muted{display:none}}
</style>
</head>
<body>
<header class="topbar"><div class="topbar-inner">
<div class="brand">
<span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg></span>
<div class="brand-meta"><span>Freedom Shop</span><span class="muted">Updater</span></div>
</div>
<?php if($authorized):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="secondary" name="action" value="logout">Sign out</button></form><?php endif;?>
</div></header>

<?php if(!$authorized):?>
<main class="login-area">
<section class="login-card" aria-labelledby="login-title">
<h1 id="login-title">Sign in</h1>
<p class="intro muted">Manage software updates for your installation.</p>
<?php if($error!==null):?><div class="notice" role="alert"><?=achbotUpdaterEscape($error)?></div><?php endif;?>
<?php if(!$instance->configured()):?><p class="muted">Configure the Updater username and password hash in the private installation settings before signing in.</p>
<?php else:?>
<form method="post"><?php achbotUpdaterCsrf($csrf);?>
<div class="field"><label for="username">Username</label><input id="username" name="username" autocomplete="username" placeholder="Enter your username" required></div>
<div class="field"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" placeholder="Enter your password" required></div>
<button name="action" value="login">Sign in</button></form>
<?php endif;?>
<p class="owner-note muted"><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>Owner access only</p>
</section>
</main>
<?php else:?>
<main>
<div class="page-heading"><div><h1>Software updates</h1><p class="muted">Installation: <bdi><?=achbotUpdaterEscape($instance->identity)?></bdi></p></div></div>
<div class="stack">
<section class="panel" aria-labelledby="operation-heading"><div class="panel-body">
<div class="status-heading"><div>
<h2 id="operation-heading" class="state <?=$tone?>"><?=achbotUpdaterEscape($headline)?></h2>
<p class="status-phase"><?=achbotUpdaterEscape($phaseLabel)?><?php if($destination!==null && ($active || !$terminal || $pending)):?> &middot; <bdi><?=achbotUpdaterEscape($destination)?></bdi><?php endif;?></p>
</div></div>
<?php if($active):?><div class="progress" role="progressbar" aria-label="Operation in progress"><span></span></div><?php endif;?>
<div class="status-copy"><p><?=achbotUpdaterEscape($description)?></p>
<?php if($operationError!==null):?><div class="notice" role="alert"><p><?=achbotUpdaterEscape(achbotUpdaterErrorAdvice($operationError,$pending))?></p></div><?php endif;?>
<?php if($error!==null):?><div class="notice" role="alert"><p><?=achbotUpdaterEscape($requestCode!==null?achbotUpdaterErrorAdvice($requestCode,$pending):$error)?></p></div><?php endif;?>
<?php if($cleanupWarning!==null):?><p class="warning-note">Artifact cleanup is incomplete. The recorded operation result is unchanged; details are available below.</p><?php endif;?>
<?php if($canUpdate && $terminal):?><p class="muted">The next stable release is available to install.</p><?php endif;?>
</div>
<div class="actions">
<?php if($canRecover):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button name="action" value="recover">Resume / recover</button></form><?php endif;?>
<?php if($canUpdate):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><input type="hidden" name="release_id" value="<?=achbotUpdaterEscape($check['next_release_id'])?>"><button name="action" value="update">Update to <bdi><?=achbotUpdaterEscape($next)?></bdi></button></form><?php endif;?>
<?php if($canRollback):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="secondary" name="action" value="rollback">Rollback to previous version</button></form><?php endif;?>
<a class="button <?=$active?'':'secondary'?>" href="./">Refresh status</a>
<form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="<?=!$active&&!$canRecover&&!$canUpdate?'':'secondary'?>" name="action" value="check">Check for updates</button></form>
</div>
<?php if($canRollback && !empty($status['rollback_requires_data_check'])):?><p class="footer-note">Database compatibility is checked before rollback.</p><?php endif;?>
</div></section>
<section class="panel" aria-labelledby="version-heading"><div class="panel-body">
<div class="status-heading"><h2 id="version-heading">Versions</h2><span class="muted">Stable channel</span></div>
<div class="versions">
<div><div class="version-label">Installed version</div><div class="version-value"><bdi><?=achbotUpdaterEscape($installed??'Not verified')?></bdi></div></div>
<div><div class="version-label">Next stable version</div><div class="version-value"><bdi><?=achbotUpdaterEscape($next??($matchingCheck?'None':'Not checked'))?></bdi></div></div>
<div><div class="version-label">Latest stable version</div><div class="version-value"><bdi><?=achbotUpdaterEscape($latest??'Not checked')?></bdi></div></div>
</div>
</div></section>
<?php if($op!==null || $requestCode!==null):?>
<details class="panel disclosure"><summary>Technical details</summary><div class="panel-body">
<dl class="facts">
<?php if($op!==null):?><div><dt>Phase</dt><dd><code><?=achbotUpdaterEscape($phase)?></code></dd></div>
<div><dt>Target version</dt><dd><bdi><?=achbotUpdaterEscape($destination??'Not available')?></bdi></dd></div>
<div><dt>Operation ID</dt><dd><code><?=achbotUpdaterEscape($op['id'])?></code></dd></div>
<div><dt>Last activity (UTC)</dt><dd><bdi><?=achbotUpdaterEscape($op['updated_at'])?></bdi></dd></div><?php endif;?>
<?php if($operationError!==null):?><div><dt>Operation error</dt><dd><code><?=achbotUpdaterEscape($operationError)?></code></dd></div><?php endif;?>
<?php if($requestCode!==null):?><div><dt>Request error</dt><dd><code><?=achbotUpdaterEscape($requestCode)?></code></dd></div><?php endif;?>
<?php if($cleanupWarning!==null):?><div><dt>Cleanup warning</dt><dd><code><?=achbotUpdaterEscape($cleanupWarning)?></code></dd></div><?php endif;?>
</dl></div></details>
<?php endif;?>
<?php if($matchingCheck && is_string($check['notes']??null)&&$check['notes']!==''):?>
<details class="panel disclosure"><summary>Release notes<?php if($next!==null):?> &middot; <bdi><?=achbotUpdaterEscape($next)?></bdi><?php endif;?></summary><div class="panel-body"><pre class="release-notes" dir="auto"><?=achbotUpdaterEscape($check['notes'])?></pre></div></details>
<?php endif;?>
</div>
<p class="footer-note">Stable channel &middot; Last checked: <?php if($matchingCheck && is_string($check['checked_at']??null)):?><bdi><?=achbotUpdaterEscape($check['checked_at'])?></bdi><?php else:?>Not checked<?php endif;?></p>
</main>
<?php endif;?>
</body></html>
