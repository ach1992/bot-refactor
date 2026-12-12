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
        $error='درخواست معتبر نیست. صفحه را دوباره باز کنید.';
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
        $error='نام کاربری یا رمز عبور صحیح نیست.';
    } elseif (!$authorized) {
        http_response_code(403);
        $error='ابتدا وارد شوید.';
    } elseif ($action==='logout') {
        $_SESSION=[];
        setcookie(session_name(),'', ['expires'=>time()-3600,'path'=>$cookiePath,'secure'=>true,
            'httponly'=>true,'samesite'=>'Strict']);
        session_destroy();
        header('Location: ./',true,303);
        exit;
    } elseif (!in_array($action,['check','update','recover','rollback'],true)) {
        http_response_code(400);
        $error='درخواست شناخته‌شده نیست.';
    }
}
$csrf=(string)$_SESSION['csrf'];
session_write_close();
if ($authorized) {
    try {
        $storage=new Storage($root);
        $engine=new Preparation($instance,$storage);
        $check=$storage->read('check.json');
        $status=$engine->status();
        if ($method==='POST' && $error===null) {
            $action=$_POST['action']??null;
            if ($action==='check') $check=$engine->check();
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
?>
<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<?php if($method==='GET' && $authorized && !empty($status['operation']['operation_lease_held'])):?><meta http-equiv="refresh" content="3"><?php endif;?>
<title>به‌روزرسانی AChBot</title>
<style>
:root{color-scheme:light;--ink:#172033;--muted:#566176;--border:#dce3eb;--accent:#2459c5;--bg:#f4f6fa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.85 Tahoma,Arial,sans-serif}
main{max-width:760px;margin:clamp(20px,6vw,64px) auto;padding:0 18px}
header{display:flex;justify-content:space-between;gap:16px;align-items:center;margin-bottom:20px;flex-wrap:wrap}
h1{font-size:1.45rem;line-height:1.5;margin:0}h2{font-size:1.05rem;margin:0 0 12px}
p{margin:0 0 12px}.muted{color:var(--muted)}.panel{background:white;border:1px solid var(--border);border-radius:14px;padding:24px;margin-bottom:16px}
.login{max-width:420px;margin:0 auto}.login label{display:block;margin-bottom:6px;font-size:.92rem;font-weight:bold}
input,button{font:inherit}input:not([type=hidden]){display:block;width:100%;padding:11px 12px;border:1px solid #aeb9ca;border-radius:8px;margin-bottom:16px;color:var(--ink);direction:ltr;text-align:left}
button{cursor:pointer;border:1px solid var(--accent);background:var(--accent);color:white;border-radius:8px;padding:9px 18px;font-weight:bold}
button.secondary{background:white;color:var(--accent)}button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid #98bcff;outline-offset:3px}
.login button{width:100%}.error{border-right:4px solid #b42318;background:#fff4f2;color:#842019;padding:12px 16px;border-radius:8px;overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:minmax(120px,1fr) 2fr;gap:8px 20px;margin:0 0 20px}dt{color:var(--muted)}dd{margin:0;font-weight:bold;overflow-wrap:anywhere}
bdi,code{font-family:ui-monospace,monospace}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:0;direction:auto}
.actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap}a{color:var(--accent)}
@media(max-width:480px){.panel{padding:18px}dl{grid-template-columns:1fr;gap:4px}dd{margin-bottom:8px}}
</style>
</head>
<body><main>
<header>
<div><h1>به‌روزرسانی AChBot</h1><?php if($authorized):?><p class="muted">ربات: <bdi><?=achbotUpdaterEscape($instance->identity)?></bdi></p><?php endif;?></div>
<?php if($authorized):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="secondary" name="action" value="logout">خروج</button></form><?php endif;?>
</header>
<?php if($error!==null):?><p class="error" role="alert"><?=achbotUpdaterEscape($error)?></p><?php endif;?>
<?php if(!$authorized):?>
<section class="panel login">
<h2>ورود به مدیریت به‌روزرسانی</h2>
<?php if(!$instance->configured()):?><p class="muted">ابتدا نام کاربری و هش رمز عبور Updater را در تنظیمات خصوصی ربات ثبت کنید.</p>
<?php else:?>
<form method="post"><?php achbotUpdaterCsrf($csrf);?>
<label for="username">نام کاربری</label><input id="username" name="username" autocomplete="username" required>
<label for="password">رمز عبور</label><input id="password" name="password" type="password" autocomplete="current-password" required>
<button name="action" value="login">ورود</button></form>
<?php endif;?>
</section>
<?php else:?>
<section class="panel">
<h2>نسخهٔ ربات</h2>
<dl><dt>نسخهٔ نصب‌شده</dt><dd><bdi><?=achbotUpdaterEscape($status['installed']??'تأیید نشده')?></bdi></dd>
<dt>آخرین نسخهٔ Stable</dt><dd><bdi><?=achbotUpdaterEscape($check['latest']??'بررسی نشده')?></bdi></dd>
<?php if(($check['next']??null)!==null):?><dt>نسخهٔ بعدی</dt><dd><bdi><?=achbotUpdaterEscape($check['next'])?></bdi></dd><?php endif;?>
</dl>
<?php if($status['legacy']===true):?><p class="muted">انتقال اولیه از نسخهٔ فعلی نیاز به راه‌اندازی محلی Updater دارد.</p><?php endif;?>
<div class="actions">
<?php if(!empty($status['can_update']) && ($check['installed']??null)===$status['installed'] && ($check['next']??null)!==null):?>
<form method="post"><?php achbotUpdaterCsrf($csrf);?><input type="hidden" name="release_id" value="<?=achbotUpdaterEscape($check['next_release_id'])?>"><button name="action" value="update">به‌روزرسانی به <bdi><?=achbotUpdaterEscape($check['next'])?></bdi></button></form>
<?php endif;?>
<form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="secondary" name="action" value="check">بررسی نسخهٔ جدید</button></form><a href="./">تازه‌سازی وضعیت</a></div>
</section>
<?php if(is_string($check['notes']??null)&&$check['notes']!==''):?>
<section class="panel"><h2>توضیحات نسخهٔ بعدی</h2><pre dir="auto"><?=achbotUpdaterEscape($check['notes'])?></pre></section>
<?php endif;?>
<?php if(is_array($status['operation'])):$op=$status['operation'];?>
<section class="panel" role="status"><h2>وضعیت عملیات</h2>
<dl><dt>مرحله</dt><dd><bdi><?=achbotUpdaterEscape($op['phase'])?></bdi></dd>
<dt>نسخهٔ مقصد</dt><dd><bdi><?=achbotUpdaterEscape($op['target']??'—')?></bdi></dd>
<dt>شناسه</dt><dd><bdi><?=achbotUpdaterEscape($op['id'])?></bdi></dd>
<dt>آخرین تغییر</dt><dd><bdi><?=achbotUpdaterEscape($op['updated_at'])?></bdi></dd></dl>
<?php if($op['error']!==null):?><p class="error"><?=achbotUpdaterEscape($op['error'])?></p><?php endif;?>
<div class="actions">
<?php if(!empty($status['can_recover'])):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button name="action" value="recover">ادامه / بازیابی عملیات</button></form><?php endif;?>
<?php if(!empty($status['can_rollback'])):?><form method="post"><?php achbotUpdaterCsrf($csrf);?><button class="secondary" name="action" value="rollback">بازگشت به نسخهٔ قبلی</button></form><?php endif;?>
</div>
</section>
<?php endif;?>
<?php endif;?>
</main></body></html>
