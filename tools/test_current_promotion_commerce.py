#!/usr/bin/env python3
"""Real current Telegram admin/checkout routes, DB and financial journal.
No production data, network, or legacy checkout engine."""
from catalog_fixture import message as catalog_message
from rich_presentation_fixture import visible_body
from test_current_customer_groups import verify_groups
from test_current_sales_campaigns import verify_campaigns
import argparse
import html
import re
import itertools
from datetime import datetime
from zoneinfo import ZoneInfo
import time
import json
from pathlib import Path
import subprocess
from concurrent.futures import ThreadPoolExecutor
import database_fixture as owned
from customer_route_driver import DRIVER, write_route_driver

# Test-only seam: commit B using a second SQL session after the actual
# route has compiled the count from segment revision A.
DRIVER=DRIVER.replace("$connection=new mysqli('localhost','root','',$dbName,0,$argv[2]);",r'''
class PromotionPreviewRaceConnection extends mysqli {
    private bool $edited=false;
    private int $projectionAcquisitions=0;
    public function prepare(string $query): mysqli_stmt|false {
        if (str_starts_with($query,'SELECT GET_LOCK(?,@@session.lock_wait_timeout)')) {
            if (++$this->projectionAcquisitions!==1)
                throw new RuntimeException('fixture_projection_reacquired_by_owner');
            if ((int)achbotProviderRow($this,'SELECT @@in_transaction AS active')['active']!==0)
                throw new RuntimeException('fixture_projection_wait_in_transaction');
            if (isset($GLOBALS['spec']['projection_wait'])) {
                $registration=achbotDatabaseLockName($this,'start:'.(int)$GLOBALS['from_id']);
                $held=achbotProviderRow($this,'SELECT IS_USED_LOCK(?)=CONNECTION_ID() AS owned','s',[$registration]);
                if ((int)($held['owned']??0)===1)
                    throw new RuntimeException('fixture_projection_wait_with_registration_lock');
                file_put_contents(dirname($GLOBALS['argv'][2]).'/projection_'.$GLOBALS['spec']['projection_wait'].'.waiting','waiting');
            }
        }
        $gate=$GLOBALS['spec']['coupon_detail_gate']??null;
        if (!$this->edited && $gate && str_starts_with($query,'SELECT r.expire_count,r.can_use,')) {
            $this->edited=true;
            $path=dirname($GLOBALS['argv'][2]).'/coupon_detail_'.$gate;
            file_put_contents($path.'.ready','rule already read');
            $until=microtime(true)+14;
            while (!is_file($path.'.go') && microtime(true)<$until) usleep(20000);
            if (!is_file($path.'.go')) throw new RuntimeException('fixture_coupon_detail_gate_timeout');
        }
        $edit=$GLOBALS['spec']['preview_segment_edit']??null;
        if (!$this->edited && $edit && str_starts_with($query,'SELECT COUNT(*) AS n FROM users u WHERE')) {
            $this->edited=true;
            $other=new mysqli('localhost','root','',$GLOBALS['dbName'],0,$GLOBALS['argv'][2]);
            $s=$other->prepare('UPDATE customer_segments SET definition=? WHERE id=?');
            $definition=json_encode($edit['definition'],JSON_THROW_ON_ERROR);$id=(int)$edit['id'];
            $s->bind_param('si',$definition,$id);$s->execute();
            if ($s->affected_rows!==1) throw new RuntimeException('fixture_preview_edit_not_committed');
            $s->close();$other->close();
        }
        return parent::prepare($query);
    }
}
$connection=new PromotionPreviewRaceConnection('localhost','root','',$dbName,0,$argv[2]);
''',1)

# Pause after the real conditional admission of an initially idle snapshot,
# before the actual registration route can adopt a different row.
DRIVER=DRIVER.replace("$fixtureStaleProjection=$userInfo===null;",r'''
$fixtureStaleProjection=$userInfo===null;
if (isset($spec['projection_bootstrap_gate'])) {
    if (($userInfo['step']??null)!=='none' ||
        \AchBot\Telegram\Conversation\ownsBroadcastProjection($connection,$from_id) ||
        (int)achbotProviderRow($connection,'SELECT @@in_transaction AS active')['active']!==0)
        throw new RuntimeException('fixture_bootstrap_not_idle');
    $path=dirname($argv[2]).'/projection_'.$spec['projection_bootstrap_gate'];
    file_put_contents($path.'.ready','idle');
    $until=microtime(true)+14;
    while (!is_file($path.'.go') && microtime(true)<$until) usleep(20000);
    if (!is_file($path.'.go')) throw new RuntimeException('fixture_bootstrap_gate_timeout');
}
''',1)

# Pause source-real bound prompt transport with its lease held and no
# row transaction; a second fixture session can inject a lost binding.
DRIVER=DRIVER.replace("function fixtureTransportGate(string $action): void {",r'''
function fixtureTransportGate(string $action): void {
    $spec=$GLOBALS['spec'];$db=$GLOBALS['connection'];
    if (!empty($spec['projection_assert_lease'])) {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,(int)$GLOBALS['from_id']))
            throw new RuntimeException('fixture_late_projection_without_lease');
        if (isset($spec['projection_after']) &&
            !is_file(dirname($GLOBALS['argv'][2]).'/projection_'.$spec['projection_after'].'.transport_done'))
            throw new RuntimeException('fixture_late_projection_before_previous_transport');
    }
    $phase=$spec['projection_gate_phase']??'edit';
    if (isset($spec['projection_gate']) && $action===$phase) {
        if ((int)achbotProviderRow($db,'SELECT @@in_transaction AS active')['active']!==0 ||
            !\AchBot\Telegram\Conversation\ownsBroadcastProjection($db,(int)$GLOBALS['from_id']))
            throw new RuntimeException('fixture_projection_not_serialized');
        $path=dirname($GLOBALS['argv'][2]).'/projection_'.$spec['projection_gate'];
        file_put_contents($path.'.ready','ready');
        $until=microtime(true)+14;
        while (!is_file($path.'.go') && microtime(true)<$until) usleep(20000);
        if (!is_file($path.'.go')) throw new RuntimeException('fixture_projection_gate_timeout');
        file_put_contents($path.'.transport_done','done');
    }
    if ($action==='send' && isset($spec['projection_binding_fault'])) {
        $other=new mysqli('localhost','root','',$GLOBALS['dbName'],0,$GLOBALS['argv'][2]);
        $fault=$spec['projection_binding_fault'];
        $q=$other->prepare('UPDATE users SET step=?,temp=? WHERE userid=?');
        $q->bind_param('ssi',$fault['step'],$fault['temp'],$GLOBALS['from_id']);$q->execute();
        if ($q->affected_rows!==1) throw new RuntimeException('fixture_binding_fault_not_committed');
        $q->close();$other->close();
    }
    if ($action==='delete' && isset($spec['projection_expect_bound'])) {
        $actual=achbotProviderRow($db,'SELECT step,temp FROM users WHERE userid=?','i',[$GLOBALS['from_id']]);
        if (\AchBot\Telegram\Conversation\broadcastEditorPrompt($actual)!==(int)$spec['projection_expect_bound'])
            throw new RuntimeException('fixture_retired_before_binding');
        $GLOBALS['events'][]=['bound_before_delete',$spec['projection_expect_bound']];
    }
''',1)

# Markup retirement must obey the same transport ordering as edit/send.
DRIVER=DRIVER.replace("if ($method==='editMessageReplyMarkup') {$GLOBALS['events'][]",
    "if ($method==='editMessageReplyMarkup') {fixtureTransportGate('markup');$GLOBALS['events'][]",1)

# Actual advertising route transport: record explicit destinations and
# exact method/payload, including unknown or wrong-recipient ACK.
DRIVER=DRIVER.replace("function sendMessage($text,$keys=null,$mode=null,$uid=null){",
    "function sendMessage($text,$keys=null,$mode=null,$uid=null,$replyTo=null){",1)
DRIVER=DRIVER.replace("    $GLOBALS['events'][]=['send',$text,$keys,$mode];",r"""
    if (($GLOBALS['spec']['op']??'')==='automation_admin' && $replyTo!==null)
        $GLOBALS['events'][]=['ad_reply',(int)($uid??$GLOBALS['from_id']),$replyTo,$text,$keys];
    $GLOBALS['events'][]=['send',$text,$keys,$mode];
    if (($GLOBALS['spec']['op']??'')==='automation_admin' && !empty($GLOBALS['fixture_ad_content'])) {
        $GLOBALS['events'][]=['ad_transport','sendMessage',['chat_id'=>(int)($uid??$GLOBALS['from_id']),'text'=>$text,'reply_markup'=>$keys]];
        // Both content sends can overlap before either approval is emitted.
        if (isset($GLOBALS['spec']['ad_preview_gate'])) {
            $key=$GLOBALS['spec']['ad_preview_gate'];
            if (!in_array($key,['a','b'],true)) throw new RuntimeException('fixture_ad_gate');
            $path=dirname($GLOBALS['argv'][2]).'/ad_preview_'.$key;
            file_put_contents($path.'.ready','content');
            $until=microtime(true)+10;
            while (!is_file($path.'.go') && microtime(true)<$until) usleep(20000);
            if (!is_file($path.'.go')) throw new RuntimeException('fixture_ad_gate_timeout');
        }
    }
""",1)
DRIVER=DRIVER.replace("function bot($method,$data=[]){",r"""
function forwardmessage($uid,$chat,$message){return bot('forwardMessage',['chat_id'=>$uid,'from_chat_id'=>$chat,'message_id'=>$message]);}
function bot($method,$data=[]){
    if (($GLOBALS['spec']['op']??'')==='automation_admin' && $method==='sendMessage') {
        $GLOBALS['fixture_ad_content']=true;
        try {return sendMessage($data['text'],$data['reply_markup']??null,$data['parse_mode']??null,(int)$data['chat_id']);}
        finally {unset($GLOBALS['fixture_ad_content']);}
    }
    if (($GLOBALS['spec']['op']??'')==='automation_admin' && in_array($method,['sendPhoto','sendVideo','sendVoice','sendAudio','sendDocument','forwardMessage','copyMessage'],true)) {
        $GLOBALS['events'][]=['ad_transport',$method,$data];
        return json_decode(json_encode(array_key_exists('ad_ack',$GLOBALS['spec'])?$GLOBALS['spec']['ad_ack']:['ok'=>true,'result'=>['chat'=>['id'=>(int)$data['chat_id']],'message_id'=>333]]));
    }
""",1)
# The interleaving is between the initial draft lookup and the authoritative
# transaction, not inside a held row lock. The second session changes only
# tracking, so the schedule equality test cannot accidentally catch it.
DRIVER=DRIVER.replace("    public function prepare(string $query): mysqli_stmt|false {",r"""
    public function prepare(string $query): mysqli_stmt|false {
        // Both the first read and the subsequent recovery lookup may be
        // unavailable. The existing Back-to-drafts path must still render.
        if (!empty($GLOBALS['spec']['ad_db_unavailable']) &&
            (str_starts_with($query,'SELECT * FROM send_list WHERE id=? AND state=0') ||
             str_starts_with($query,'SELECT state,automation_id,edit_automation_id FROM send_list WHERE id=?')))
            throw new RuntimeException('fixture_ad_read_failed');
        $change=$GLOBALS['spec']['preview_tracking_edit']??null;
        if (!$this->edited && $change && str_starts_with($query,'SELECT id,isAdmin,step FROM users WHERE userid=?')) {
            // Wait until the authoritative automation preview is entered.
            $frames=debug_backtrace(DEBUG_BACKTRACE_IGNORE_ARGS);
            if (in_array('achbotAutomationFacts',array_column($frames,'function'),true)) {
                $this->edited=true;
                $other=new mysqli('localhost','root','',$GLOBALS['dbName'],0,$GLOBALS['argv'][2]);
                require_once $GLOBALS['root'].'/src/Broadcast/Attribution.php';
                $other->begin_transaction();
                achbotAdConfigureLocked($other,9001,9001,(int)$change['id'],(int)$change['track'],(int)$change['attribute'],time());
                $other->commit();$other->close();
            }
        }
""",1)

DRIVER=DRIVER.replace("case 'promotion_report':",r'''
case 'promotion_domain':
    // Use the paired, independently seeded socket-only fixture instance;
    // this command test must not change the Telegram-route test state.
    require_once $root.'/src/Finance/PromotionDrafts.php';
    $db=new mysqli('localhost','root','','achbot_v4_old',0,$argv[2]);
    $db->set_charset('utf8mb4');$actor=9002;$primary=9001;$now=time();
    $verify=static function(bool $ok,string $reason):void {if (!$ok) throw new RuntimeException($reason);};
    require_once $root.'/src/Finance/PromotionEditor.php';
    $guide=achbotPromotionAudienceGuide();
    $verify($guide['is_rtl']===true && $guide['skip_entity_detection']===true,'audience_guide_native');
    $examples=[];
    foreach ($guide['blocks'] as $block) {
        if ($block['type']==='pre') $examples[]=$block['text'];
        if ($block['type']!=='table') continue;
        foreach (array_slice($block['cells'],1) as $row) {
            $code=$row[1]['text'];
            $verify($code['type']==='code','audience_guide_copyable_code');
            if (in_array($code['text'],['ALL … END','ANY … END','>=','<=','='],true)) continue;
            $examples[]=$code['text'];
        }
    }
    $verify(count($examples)===25,'audience_guide_examples_complete');
    foreach ($examples as $example) {
        $definition=achbotPromotionInputAudience($example,$now);
        $verify(achbotPromotionAudienceInputText($definition)===$example,'audience_guide_example_roundtrip');
    }
    foreach (['volume >= 2','time <= 3','net >= 0','abandoned'] as $predicate) {
        $all=achbotPromotionInputAudience($predicate,$now);
        $zero=achbotPromotionInputAudience($predicate.' 0',$now);
        $recent=achbotPromotionInputAudience($predicate.' 30',$now);
        foreach ([false,true] as $locked)
            $verify(achbotAudienceCompile($all,$now,$locked)===achbotAudienceCompile($zero,$now,$locked) &&
                achbotAudienceCompile($all,$now,$locked)!==achbotAudienceCompile($recent,$now,$locked),'exact_all_history_window');
    }
    $verify(achbotPromotionEditorPrompt('audience')===$guide &&
        achbotPromotionEditorPrompt('definition','segment')===$guide,'audience_guide_shared');
    $tx=static function(callable $fn) use($db) {
        $db->begin_transaction();
        try {$v=$fn();$db->commit();return $v;}
        catch(Throwable $e) {$db->rollback();throw $e;}
    };
    $denied=static function(callable $fn,string $reason) use($verify):void {
        try {$fn();} catch(DomainException $e) {$verify($e->getMessage()===$reason,$e->getMessage());return;}
        throw new RuntimeException('expected_'.$reason);
    };
    $key=bin2hex(random_bytes(16));$rev=bin2hex(random_bytes(16));$new=bin2hex(random_bytes(16));
    $segment=['mode'=>'segment','id'=>null,'revision'=>null,'title'=>'Typed segment','definition'=>['kind'=>'users','ids'=>[1001]]];
    $tx(fn()=>achbotPromotionDraftWriteLocked($db,$actor,$primary,$key,null,$rev,$segment));
    $old=achbotPromotionDraftPreview($db,$actor,$primary,$key,'apply',$now);
    $verify($old['count']===1,'typed_segment_count');
    $verify(achbotPromotionDraftRead($db,$primary,$primary,$key)===null,'typed_other_actor');
    $verify(achbotPromotionDraftRead($connection,$actor,$primary,$key)===null,'typed_instance_isolation');
    $segment['title']='Typed segment reviewed';
    $tx(fn()=>achbotPromotionDraftWriteLocked($db,$actor,$primary,$key,$rev,$new,$segment));
    $denied(fn()=>$tx(fn()=>achbotPromotionDraftWriteLocked($db,$actor,$primary,$key,$rev,bin2hex(random_bytes(16)),$segment)),'promotion_draft_stale');
    $denied(fn()=>$tx(fn()=>achbotPromotionDraftApplyLocked($db,$actor,$primary,$key,'apply',$old['token'],$now)),'promotion_preview_stale');
    $ready=achbotPromotionDraftPreview($db,$actor,$primary,$key,'apply',$now);
    $db->query("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','support')");
    $denied(fn()=>$tx(fn()=>achbotPromotionDraftApplyLocked($db,$actor,$primary,$key,'apply',$ready['token'],$now)),'promotion_admin_unauthorized');
    $db->query("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_9002'");
    $sid=$tx(fn()=>achbotPromotionDraftApplyLocked($db,$actor,$primary,$key,'apply',$ready['token'],$now));
    $verify($sid===$tx(fn()=>achbotPromotionDraftApplyLocked($db,$actor,$primary,$key,'apply',$ready['token'],$now)),'typed_segment_replay');
    $verify(achbotSegmentRead($db,$sid,$now)['title']===$segment['title'],'typed_segment_saved');
    foreach (['coupon','campaign'] as $mode) {
        $key=bin2hex(random_bytes(16));$rev=bin2hex(random_bytes(16));
        $draft=achbotPromotionAdminDraft(null,$mode,$now);
        $draft['title']='Typed '.$mode;$draft['code']='typed_coupon';$draft['amount']=10;
        $draft['config']['segments']=[$sid];
        $tx(fn()=>achbotPromotionDraftWriteLocked($db,$actor,$primary,$key,null,$rev,$draft));
        $p=achbotPromotionDraftPreview($db,$actor,$primary,$key,'activate',$now);
        $verify($p['count']===1,'typed_rule_count');
        $apply=fn()=>$tx(fn()=>achbotPromotionDraftApplyLocked($db,$actor,$primary,$key,'activate',$p['token'],$now));
        $lease=null;
        if ($mode==='coupon') {
            $denied($apply,'discount_code_lease_required');
            $lease=achbotDiscountCodeLease($db,$draft['code']);
            $verify((int)achbotProviderRow($db,'SELECT GET_LOCK(?,0) AS acquired','s',[$lease])['acquired']===1,'typed_code_lease');
        }
        try {$id=$apply();$verify($apply()===$id,'typed_rule_replay');}
        finally {if ($lease!==null) achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$lease]);}
        $r=achbotPromotionAdminRule($db,$id,$mode);
        $verify((int)$r['is_active']===1 && (int)$r['amount']===10,'typed_rule_activated');
    }
    $verify((int)achbotProviderRow($db,'SELECT COUNT(*) AS n FROM discounts')['n']===2,'typed_duplicate_activation');
    $db->close();$events[]=['typed_domain',true];break;
case 'abandoned_audience':
    require_once $root.'/src/Customers/Audience.php';
    $d=['kind'=>'all','conditions'=>[['kind'=>'users','ids'=>$spec['ids']],['kind'=>'abandoned_buy','days'=>$spec['days']??0]]];
    $clock=(int)($spec['clock']??time());
    require_once $root.'/tools/fixtures/audience_recipients.php';
    $set=\AchBotFixture\frozenServiceRecipients($connection,$d,$clock,2);
    $individual=[];
    foreach ($spec['ids'] as $id) {
        $connection->begin_transaction();
        if (achbotAudienceMatches($connection,$id,$d,$clock,true)) $individual[]=$id;
        $connection->rollback();
    }
    sort($set);sort($individual);
    $events[]=['audience',['set'=>$set,'individual'=>$individual,'count'=>achbotAudienceCount($connection,$d,$clock,0,true)]];
    break;
case 'freeze_abandoned_fixture':
    require_once $root.'/src/Broadcast/Storage.php';
    $id=(int)$spec['broadcast'];
    $result=achbotBroadcastConfirm($connection,$from_id,9001,$id,$spec['token'],$update);
    $events[]=['freeze',$result];break;
case 'preview_broadcast_fixture':
    require_once $root.'/src/Broadcast/Storage.php';
    $preview=achbotBroadcastPreviewDraft($connection,$from_id,9001,(int)$spec['broadcast']);
    $events[]=['preview',$preview];break;
case 'expire_draft_fixture':
    $events[]=['expire',achbotPayUxExpireDraft($connection,(int)$spec['pay'],(int)$spec['clock'])];break;
case 'cancel_draft_fixture':
    $ref=achbotProviderRow($connection,"SELECT * FROM payment_message_refs WHERE pay_row_id=? AND purpose='selector' AND retired_reason IS NULL LIMIT 1",'i',[(int)$spec['pay']]);
    $events[]=['cancel',achbotPayUxCancelDraft($connection,$ref,$spec['hash'])];break;
case 'reject_original_fixture':
    require_once $root.'/src/Finance/CheckoutRoutes.php';
    $connection->begin_transaction();
    $r=achbotCheckoutRejectReceiptLocked($connection,(int)$spec['pay'],(int)$spec['uid'],9001,9001,$spec['hash']);
    $connection->commit();
    $events[]=['reject',$r['state']];break;
case 'bound_prompt_replay':
    require_once $root.'/src/Broadcast/HistoryCleanupRoutes.php';
    $old=$spec['old_prompt'];
    $events[]=['bound_replay',achbotBroadcastEmitBoundPrompt($connection,$from_id,(int)$userInfo['id'],
        $old['step'],$old['event'],$old['message'],'obsolete fixture prompt',[])];
    break;
case 'automation_admin':
    require_once $root.'/src/Presentation/Labels.php';
    function groupFa($g) {return \AchBot\Presentation\Labels\audience($g);}
    function stateFa($s) {return \AchBot\Presentation\Labels\broadcastState($s);}
    require_once $root.'/src/Broadcast/AutomationRoutes.php';
    if (isset($update->message)) {
        $update->message->message_id=$update->update_id;
        foreach (($spec['ad_message']??[]) as $k=>$v) $update->message->$k=json_decode(json_encode($v));
    }
    if (!empty($spec['ad_full_route'])) require $root.'/src/Broadcast/Routes.php';
    else {
        require_once $root.'/src/Broadcast/ButtonRoutes.php';
        if (!achbotBroadcastButtonHandle($connection,$from_id,9001,$userInfo,$update))
            achbotAutomationHandle($connection,$from_id,9001,$userInfo,$update);
    }break;
case 'automation_approval_fixture':
    require_once $root.'/src/Broadcast/Automation.php';
    $id=(int)$spec['broadcast'];$job=achbotAutomationReadDraft($connection,$id);
    $f=achbotAutomationPreview($connection,$from_id,9001,$id,achbotAutomationDraftConfig($job),time());
    $events[]=['automation_token',$f['token']];break;
case 'automation_slice':
    require_once $root.'/src/Broadcast/Automation.php';
    $events[]=['slice',achbotAutomationSlice($connection,9001,$spec['clock'])];break;
case 'ad_fixture_ack':
    require_once $root.'/src/Broadcast/Storage.php';
    $id=(int)$spec['broadcast'];$uid=(int)$spec['uid'];
    $row=(int)achbotProviderRow($connection,'SELECT id FROM users WHERE userid=?','i',[$uid])['id'];
    $job=achbotProviderRow($connection,'SELECT * FROM send_list WHERE id=?','i',[$id]);
    if (!achbotBroadcastClaimRecipient($connection,$job,(int)$job['offset'],$row,$uid)) throw new RuntimeException('fixture_claim');
    achbotBroadcastResolveRecipient($connection,$id,$row,$uid,'acknowledged',null,123456,0,$spec['token'],$spec['clock']);
    $events[]=['ack',true];break;
case 'ad_fixture_configure':
    require_once $root.'/src/Broadcast/Storage.php';
    $id=(int)$spec['broadcast'];
    $connection->begin_transaction();
    achbotAdConfigureLocked($connection,9001,9001,$id,$spec['track'],$spec['attribute'],$spec['clock']);
    $connection->commit();
    $p=achbotBroadcastPreviewDraft($connection,9001,9001,$id,'marketing');
    $events[]=['configure',achbotBroadcastConfirmDraft($connection,9001,9001,$id,$p['token'])];break;
case 'ad_touch':
    require_once $root.'/src/Broadcast/Attribution.php';
    $events[]=['touch',achbotAdTouch($connection,$from_id,$spec['token'],$spec['message'],$spec['clock'],$spec['now'])];break;
case 'ad_report':
    require_once $root.'/src/Broadcast/AdvertisingReports.php';
    $events[]=['report',achbotAdReport($connection,$spec['broadcast'])];break;
case 'draft_retention_preview':
    require_once $root.'/src/Finance/DraftRetention.php';
    $events[]=['draft_retention',achbotDraftRetentionPreview($connection,(int)$spec['pay'],(int)$spec['cutoff'])];break;
case 'draft_retention_compact':
    require_once $root.'/src/Finance/DraftRetention.php';
    $id=(int)$spec['pay'];
    $r=achbotPayUxWithLease($connection,$id,function() use($connection,$id,$spec) {
        $connection->begin_transaction();
        try {
            $result=achbotDraftRetentionCompactLocked($connection,$id,(int)$spec['cutoff']);
            if (!empty($spec['rollback'])) $connection->rollback(); else $connection->commit();
            return $result;
        } catch (Throwable $e) {$connection->rollback();throw $e;}
    },['busy'=>true]);
    $events[]=['draft_retention',$r];break;
case 'draft_retention_facts':
    require_once $root.'/src/Finance/DraftRetention.php';
    require_once $root.'/src/Customers/Audience.php';
    $id=(int)$spec['pay'];$clock=(int)$spec['clock'];
    [$pay,$attempt]=achbotPayUxProjectionSource($connection,$id);
    $uid=(int)$pay['user_id'];
    $old=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[(int)$spec['older']]);
    $events[]=['facts',[
        'state'=>achbotPayUxState($pay,$attempt),
        'projection'=>achbotPayUxProjection($connection,$pay,$attempt,'selector'),
        'newer'=>achbotPayUxHasNewer($connection,$old),
        'older_usable'=>achbotPayUxUnclaimedDraftUsable($connection,$old),
        'current_usable'=>achbotPayUxUnclaimedDraftUsable($connection,$pay),
        'abandoned'=>achbotAudienceMatches($connection,$uid,['kind'=>'abandoned_buy'],$clock),
        'recent'=>achbotAudienceMatches($connection,$uid,['kind'=>'abandoned_buy','days'=>30],$clock),
        'incoming'=>achbotIncomingPaymentSummary($connection,$uid,1,$clock),
        'sales'=>achbotServiceSalesSummary($connection,['month'=>$clock-30*86400],$clock),
        'topups'=>achbotCustomerHistoryCount($connection,$uid,'topup',0,'recent',false,$clock),
        'buy'=>achbotCustomerHistoryCount($connection,$uid,'buy',0,'recent',false,$clock),
    ]];break;
case 'ad_retention_slice':
    require_once $root.'/src/Broadcast/Retention.php';
    $connection->begin_transaction();
    try {
        $result=achbotAdRetentionSliceLocked($connection,(int)$spec['broadcast'],(int)$spec['cutoff'],0,1000);
        $connection->commit();
    } catch (Throwable $e) {$connection->rollback();throw $e;}
    $events[]=['retention',$result];break;
case 'ad_cleanup':
    require_once $root.'/src/Broadcast/HistoryCleanup.php';
    $p=achbotBroadcastCleanupPreview($connection,9001,9001,2,'j'.$spec['broadcast']);
    $c=achbotBroadcastCleanupConfirm($connection,9001,9001,2,'j'.$spec['broadcast'],$p['token']);
    while(achbotBroadcastCleanupSlice($connection,9001,2)) {}
    $events[]=['cleanup',$p,$c];break;
case 'promotion_report':
''',1)

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]

# Actual automation re-review: force READ COMMITTED at the connection
# default, and deterministically change a synthetic wallet between
# predicate partitions. Record owned transaction calls/failure boundaries.
DRIVER=DRIVER.replace("    private bool $edited=false;",r'''
    private bool $edited=false;
    private int $reviewPartitions=0;
    private bool $reviewStarted=false;
    public function begin_transaction(int $flags=0,?string $name=null): bool {
        if (!empty($GLOBALS['spec']['review_snapshot_fixture'])) {
            $GLOBALS['events'][]=['review_begin',$flags];
            if (($GLOBALS['spec']['review_fault']??null)==='begin') return false;
            $this->reviewStarted=true;
        }
        return parent::begin_transaction($flags,$name);
    }
    public function commit(int $flags=0,?string $name=null): bool {
        if ($this->reviewStarted) {
            $GLOBALS['events'][]=['review_commit'];
            if (($GLOBALS['spec']['review_fault']??null)==='commit') return false;
        }
        $ok=parent::commit($flags,$name);$this->reviewStarted=false;return $ok;
    }
    public function rollback(int $flags=0,?string $name=null): bool {
        if ($this->reviewStarted) $GLOBALS['events'][]=['review_rollback'];
        $ok=parent::rollback($flags,$name);$this->reviewStarted=false;return $ok;
    }
''',1)
DRIVER=DRIVER.replace("    public function prepare(string $query): mysqli_stmt|false {",r'''
    public function prepare(string $query): mysqli_stmt|false {
        if (!empty($GLOBALS['spec']['review_snapshot_fixture']) &&
            str_starts_with($query,'SELECT u.id,u.userid,') && str_contains($query,' AS matched')) {
            $GLOBALS['events'][]=['review_partition',++$this->reviewPartitions];
            if ($this->reviewPartitions===2) {
                if (($GLOBALS['spec']['review_fault']??null)==='read')
                    throw new RuntimeException('fixture_review_read_failure');
                if (!empty($GLOBALS['spec']['review_wallet_change'])) {
                    $other=new mysqli('localhost','root','',$GLOBALS['dbName'],0,$GLOBALS['argv'][2]);
                    $other->query("UPDATE users SET wallet=-10 WHERE userid=1001");
                    if ($other->affected_rows!==1) throw new RuntimeException('fixture_wallet_not_changed');
                    $other->close();
                    $GLOBALS['events'][]=['review_concurrent_commit'];
                }
            }
        }
''',1)
DRIVER=DRIVER.replace("    if (!empty($spec['ad_full_route'])) require",r'''
    if (!empty($spec['review_snapshot_fixture'])) {
        $connection->query('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED');
        if (($spec['review_fault']??null)==='active') {
            // The route must neither commit nor roll back its caller's transaction.
            $connection->query('START TRANSACTION');
            $connection->query("UPDATE users SET wallet=123 WHERE userid=9002");
        }
    }
    if (!empty($spec['ad_full_route'])) require''',1)
DRIVER=DRIVER.replace("    }break;\ncase 'automation_approval_fixture':",r'''
    }
    if (!empty($spec['review_snapshot_fixture'])) {
        $active=(int)achbotProviderRow($connection,'SELECT @@in_transaction AS active')['active'];
        $wallet=(int)achbotProviderRow($connection,'SELECT wallet FROM users WHERE userid=9002')['wallet'];
        $events[]=['review_after',$active,$wallet];
        if (($spec['review_fault']??null)==='active' && $active===1) $connection->query('ROLLBACK');
    }
    break;
case 'automation_approval_fixture':''',1)

def verify_automation_review_snapshot():
    # Reuse the exact typed domain fixture for constructing a real paused
    # rule; the affected read/approval route below is the recording route.
    from test_broadcast_automation import DRIVER as AUTOMATION_DRIVER
    with owned.owned_database(databases=(DB,)) as (w,env):
        sql=lambda q:owned.sql_command(w,env,q,DB).strip()
        driver=w/'review-route.php';write_route_driver(driver,DRIVER)
        domain=w/'review-setup.php';domain.write_text(AUTOMATION_DRIVER)
        def call(op,**kw):
            p=subprocess.run(['php',str(domain),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],
                env=env,text=True,capture_output=True,timeout=90)
            assert p.returncode==0,(p.stdout[-1000:],p.stderr[-2000:])
            return json.loads(p.stdout)
        def route(callback,**kw):
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
                str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op='automation_admin',actor=kw.pop('actor',9001),callback=callback,**kw))],
                env=env,text=True,capture_output=True,timeout=90)
            assert p.returncode==0,(p.stdout[-1000:],p.stderr[-2000:])
            return json.loads(p.stdout)
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def review(rule,**kw):
            return route(f'broadcastAutoReview_{rule}',review_snapshot_fixture=True,**kw)
        def preserved():
            return sql('CHECKSUM TABLE send_list,broadcast_automations,broadcast_automation_members,broadcast_recipients,discounts,wallet_entries,pays')
        def count_and_token(r,rule,n):
            replies=[e for e in r['events'] if e[0]=='ad_reply']
            assert len(replies)==1,r
            assert catalog_message('admin_rich.broadcast_eligible')+': '+str(n) in visible_body(replies[0][3]),r
            assert ['review_after',0,0] in r['events'],r
            return next(b for b in buttons(r) if b.startswith(f'broadcastAutoResume_{rule}_'))
        # Two individually valid branches force separate native statements.
        # 4100 real selected rows force a second physical page. The wallet
        # predicates cannot both be true at any single instant.
        bulk=list(range(300000,304100))
        a=[1001]+bulk+list(range(400000,428899))
        b=[1001]+bulk+list(range(500000,528899))
        assert len(a)==len(b)==33000
        definition={'kind':'all','conditions':[
            {'kind':'all','conditions':[{'kind':'users','ids':a},{'kind':'wallet','operator':'at_least','amount':1}]},
            {'kind':'all','conditions':[{'kind':'users','ids':b},{'kind':'wallet','operator':'at_most','amount':0}]}]}
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}')")
        sql("UPDATE users SET step='none',marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6); UPDATE users SET wallet=10 WHERE userid=1001")
        p=subprocess.run(['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot','--batch',DB],
            input="INSERT INTO users(userid,name,username,refcode,wallet,date,step,marketing_consent,marketing_revision,marketing_changed_at) VALUES "+
                ','.join(f"({u},'Fixture','fixture','0',10,'1700000000','none',1,1,UTC_TIMESTAMP(6))" for u in bulk)+";\n"+
                "INSERT INTO customer_segments(id,title,definition,revision) VALUES (1,'Large review','"+json.dumps(definition,separators=(',',':'))+"',REPEAT('a',32));",
            env=env,text=True,capture_output=True,timeout=45)
        assert p.returncode==0,p.stderr[-1000:]
        sql("INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Review fixture','fixture','fixture',0,'seg_1','marketing')")
        j=int(sql('SELECT MAX(id) FROM send_list'))
        assert call('draft_preview',id=j)['count']==0
        t=int(time.time());c=dict(mode='condition',start_at=t,period_seconds=0,grace_seconds=0,cooldown_seconds=0)
        f=call('preview',id=j,config=c,now=t);assert f['count']==0
        rule=call('confirm',id=j,config=c,token=f['token'],now=t)
        assert isinstance(rule,int),rule
        assert call('state',id=rule,revision=sql(f'SELECT revision FROM broadcast_automations WHERE id={rule}'),action='pause',now=t) is True
        before=preserved()
        r=review(rule,review_wallet_change=True)
        assert ['review_concurrent_commit'] in r['events'],r
        assert [e[1] for e in r['events'] if e[0]=='review_partition']==[1,2,3,4],r
        # Before the fix READ COMMITTED combines positive observations
        # from two different committed versions and displays count=1.
        resume=count_and_token(r,rule,0)
        assert sql('SELECT wallet FROM users WHERE userid=1001')=='-10' and preserved()==before
        # Stale approval still cannot resume the changed group.
        sql("UPDATE customer_segments SET revision=REPEAT('b',32) WHERE id=1")
        route(resume)
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')=='paused'
        before=preserved()
        for fault in ('begin','read','commit','active'):
            r=review(rule,review_fault=fault)
            assert not any(b.startswith('broadcastAutoResume_') for b in buttons(r)),(fault,r)
            assert not any(e[0]=='ad_reply' for e in r['events']),(fault,r)
            assert f'broadcastAutoRule_{rule}' in buttons(r),(fault,r)
            assert ['review_after',1,123] in r['events'] if fault=='active' else ['review_after',0,0] in r['events'],(fault,r)
            assert sql('SELECT wallet FROM users WHERE userid=9002')=='0' and preserved()==before,(fault,r)
            names=[e[0] for e in r['events']]
            if fault=='active':assert not any(k in names for k in ('review_begin','review_commit','review_rollback')),(fault,r)
            elif fault=='begin':assert names.count('review_begin')==1 and 'review_partition' not in names and 'review_commit' not in names and 'review_rollback' not in names,(fault,r)
            else:assert names.count('review_begin')==names.count('review_rollback')==1,(fault,r)
        r=review(rule,actor=1001)
        assert not any(b.startswith('broadcastAutoResume_') for b in buttons(r)) and preserved()==before
        resume=count_and_token(review(rule),rule,0)
        route(resume)
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')=='active'
        assert sql(f'SELECT COUNT(*) FROM send_list WHERE automation_id={rule}')=='0'
    return ['actual_oversized_automation_review_repeatable_snapshot_and_failure_ownership']


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--run-disposable',required=True,action='store_true')
    ap.add_argument('--report',type=Path)
    args=ap.parse_args();cases=verify_groups()+verify_campaigns()+verify_automation_review_snapshot()
    with owned.owned_database(ROOT/'database/current-schema.sql') as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        driver=w/'promotion-routes.php';write_route_driver(driver, DRIVER)
        events=itertools.count(900000)
        def run(op,**kw):
            kw.setdefault('update_id',next(events))
            if op=='discount' and kw.get('callback','').startswith(('dsc_','dsr_')) and 'message_id' not in kw:
                h=kw['callback'][4:]
                assert all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in h)
                mid=sql(f"SELECT r.message_id FROM payment_message_refs r JOIN pays p ON p.id=r.pay_row_id WHERE p.hash_id='{h}' AND p.user_id={int(kw.get('actor',2001))} AND r.purpose='selector' AND r.retired_reason IS NULL ORDER BY r.id DESC LIMIT 1")
                if mid:kw['message_id']=int(mid)
            php=['php']
            if op=='browser_issue':
                php+=['-n']+[arg for extension in ('mysqlnd','mysqli','mbstring','ctype','iconv','tokenizer')
                    for arg in ('-d','extension='+extension)]
            result=subprocess.run(php+['-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,text=True,capture_output=True,timeout=25)
            assert result.returncode==0,(op,kw,result.stdout[-3000:],result.stderr[-3000:])
            return json.loads(result.stdout)
        def buttons(r):
            return [b['callback_data'] for e in r['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def admin(**kw):return run('promotion_admin',actor=kw.pop('actor',9001),**kw)
        def next_button(r,suffix):return next(x for x in buttons(r) if x.endswith('_'+suffix))
        def guide(r,tail):
            target=next((x for x in buttons(r) if x.startswith(('promoG_','promoSC_')) and x.split('_',2)[2]==tail),None)
            assert target is not None,(tail,buttons(r),r)
            return admin(callback=target)
        def group_action(r,tail):
            target=next((x for x in buttons(r) if x.startswith('promoSG_') and x.split('_',2)[2]==tail),None)
            assert target is not None,(tail,buttons(r),r)
            return admin(callback=target)
        def working():
            return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def group_definition():
            return working()['draft']['definition']
        def group_path(r,*actions):
            for action in actions:r=group_action(r,action)
            return r
        def group_exit(r,dirty=True):
            b=next_button(r,'back')
            first=admin(callback=b)
            if not dirty:return first
            assert ['alert',catalog_message('payment.customer_groups.unsaved_exit'),True] in first['events'],first
            return admin(callback=b)
        def set_group_name(r,name):
            if any(b.endswith('_name') for b in buttons(r)):r=group_action(r,'name')
            return admin(text=name)
        def group_add_users(r,ids):
            r=group_path(r,'add','customer_type','users','numeric_add')
            r=admin(text=','.join(map(str,ids)))
            return group_action(r,'confirm')
        def group_add_metric(r,category,metric,op,value,period=None):
            r=group_action(r,'add')
            if category:r=group_action(r,category)
            r=group_path(r,metric,op)
            r=admin(text=str(value))
            if period is not None:r=group_action(r,period)
            return r
        def guide_home(r):
            return guide(r,'home') if any(x.startswith(('promoG_','promoSC_')) and x.endswith('_home') for x in buttons(r)) else r
        def guide_open(r,name):
            r=guide_home(r)
            if working().get('commercial_session'):
                if name in ('title','segments','code'):
                    return r,next_button(r,{'title':'section_name','segments':'section_eligibility','code':'section_code'}[name])
                section=next(k for k,fields in {
                    'copy':['publictitle','publicdescription'],'benefits':['money','volume','days'],
                    'scope':['routes','servers','categories','plans'],'schedule':['start','end'],
                    'limits':['remaining','limit','min','cap','priority','stack']}.items() if name in fields)
                r=guide(r,'section_'+section)
                return r,next_button(r,'field_'+name)
            section=next(k for k,fields in {
                'identity':['title','code','publictitle','publicdescription'],
                'benefit':['money','volume','days','min','cap'],
                'scope':['routes','servers','categories','plans','segments','audience','definition'],
                'schedule':['start','end'],'limits':['remaining','limit','priority','stack']}.items() if name in fields)
            r=guide(r,'section_'+section)
            return r,next(x for x in buttons(r) if x.startswith('promoG_') and x.endswith('_field_'+name))
        def field(r,name,value):
            if any(b.startswith('promoSG_') for b in buttons(r)):
                assert name=='title',name
                return set_group_name(r,value)
            r,target=guide_open(r,name);r=admin(callback=target)
            assert r['user']['step']=='promoEdit',r
            campaign_editor=working().get('commercial_session',False)
            if name=='stack':return guide_home(guide(r,'choose_'+value) if campaign_editor else r)
            if name in ('definition','audience'):
                r=guide(r,'advanced_'+name)
                event=next(e for e in reversed(r['events']) if e[0] in ('send','edit'))
                payload=event[1]
                assert isinstance(payload,dict) and payload['is_rtl'] and payload['skip_entity_detection'],r
                assert payload['blocks'][0]['type']=='heading' and payload['blocks'][0]['text']==catalog_message('payment.promotions.input_audience'),r
                assert {b['text'] for b in payload['blocks'] if b['type']=='pre'}=={
                    'subscription valid servers=2,3 plans=4 categories=5',
                    'ALL\nbuy >= 1\nANY\nsubscription expired\nwallet >= 50000\nEND\nEND'},r
                assert any(b.startswith('promoG_') and b.endswith(('_tree','_return')) for b in buttons(r)),r
            elif name in ('segments','plans','servers','categories','routes'):
                if campaign_editor:
                    r=guide(r,'all')
                    if value!='all':
                        if name=='routes':
                            for item in ['standard','custom','renew','volume','day']+([] if working()['draft']['mode']=='coupon' else ['auto_renew']):
                                if item not in value.split(','):r=guide(r,'toggle_'+item)
                        else:
                            for item in value.split(','):r=guide(r,'toggle_'+item)
                    return guide_home(guide(r,'confirm_selection'))
                if value=='all':r=guide(r,'all')
                else:
                    r=guide(r,'none')
                    for item in value.split(','):r=guide(r,'toggle_'+item)
                return guide_home(guide(r,'return'))
            elif name in ('title','priority','code'):pass
            elif name in ('publictitle','publicdescription'):
                r=guide(r,'choose_clear' if value=='-' else 'choose_text')
                if value=='-':return guide_home(r)
            elif name in ('money','volume','days'):
                if value=='0':return guide_home(guide(r,'choose_zero'))
                option='percent' if value.endswith('%') else 'multiplier' if value.endswith('x') else 'fixed'
                if option!='fixed':value=value[:-1]
                value=value.lstrip('+')
                r=guide(r,'choose_'+option)
            elif name in ('start','end'):
                if value in ('now','none'):return guide_home(guide(r,'choose_'+('now' if value=='now' else 'unlimited')))
                option={'d':'days','h':'hours'}.get(value[-1],'exact')
                if option!='exact':value=value[:-1]
                r=guide(r,'choose_'+option)
            else:
                if value=='-1':return guide_home(guide(r,'choose_unlimited'))
                r=guide(r,'choose_number')
            r=admin(text=value)
            assert any(b.startswith(('promoG_','promoSC_')) for b in buttons(r)),(name,value,r)
            if name in ('definition','audience'):r=guide(r,'return')
            return guide_home(r)
        def open_edit(mode,id=0):
            r=admin(callback=f'promoEdit_{mode}_{id}')
            if mode=='campaign' and id==0:r=admin(text='Campaign fixture')
            return r
        def campaign_discard(r):
            r=guide_home(r)
            b=next_button(r,'exit');first=admin(callback=b)
            if first['events']==[['alert',catalog_message('payment.customer_groups.unsaved_exit'),True]]:
                return admin(callback=b)
            return first
        def save(r):
            if any(b.startswith('promoSC_') for b in buttons(r)):
                if not any(b.startswith('promoSC_') and b.endswith('_confirm') for b in buttons(r)):r=guide(r,'preview')
                return guide(r,'confirm')
            if any(b.startswith('promoSG_') for b in buttons(r)):
                if not any(b.endswith('_confirm') for b in buttons(r)):r=group_action(r,'preview')
                return group_action(r,'confirm')
            if not any(b.startswith('promoA_') for b in buttons(r)):
                r=admin(callback=next_button(r,'preview'))
            return admin(callback=next(b for b in buttons(r) if b.startswith('promoA_')))
        def enable(r):
            result=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_enable_')))
            if any(b.startswith('promoSC_') and b.endswith('_confirm') for b in buttons(result)):
                result=guide(result,'confirm')
                if any(b.startswith('promoView_campaign_') for b in buttons(result)):
                    result=admin(callback=next(b for b in buttons(result) if b.startswith('promoView_campaign_')))
            return result
        def latest(uid=2001):
            pid,h,price=sql(f"SELECT id,hash_id,price FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1").split('\t')
            return int(pid),h,int(price)
        def draft(uid=2001,callback='selectPlan7_1_none'):
            r=run('standard',actor=uid,callback=callback)
            pid,h,p=latest(uid)
            assert 'pw_'+h in buttons(r),(r,pid)
            return r,pid,h,p
        def policy(pid):
            return json.loads(sql(f"SELECT checkout_draft_context FROM pays WHERE id={pid}"))
        def fund(h,uid=2001,**kw):return run('wallet',actor=uid,hash=h,**kw)['events'][0]
        def q(op):return json.loads(sql(f"SELECT quote_payload FROM service_operations WHERE id={op}"))['request']
        def rule_config(routes,stack=False,**kw):return json.dumps(dict(routes=routes,stack=stack,**kw),separators=(',',':'))
        def campaign(name,config,amount=0,kind='amount',priority=0,remaining=-1,limit=-1,start='0',end='NULL',active=1):
            sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,is_active,starts_at,ends_at,priority) VALUES ('{name}','campaign','{name}','{config}','{kind}',{amount},0,{remaining},{limit},{active},{start},{end},{priority})")
            return int(sql(f"SELECT id FROM discounts WHERE hash_id='{name}'"))
        state=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',plandelkhahState='on',gbPrice=10,dayPrice=20,individualExistence='on',renewAccountState='on',increaseTimeState='on',increaseVolumeState='on',cartToCartState='on')
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','"+json.dumps(state)+"'),('PAYMENT_KEYS','{\"bankAccount\":\"fixture-bank\",\"holderName\":\"fixture-holder\"}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        for uid,agent,staff in [(2001,0,0),(2002,1,0),(2003,0,1)]:
            sql(f"""INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',{staff},{agent},'{{"normal":0}}','sent')""")
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_2003','support')")
        sql("""INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1);
            INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Server','100','fixture','',1,1);
            INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
            VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1);
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES (7,1,2,'Plan',2592000,2147483648,100,'description',1,'fixture','[1]');""")
        assert run('promotion_domain')['events']==[['typed_domain',True]]
        cases.append('typed_promotion_commands_actor_instance_revision_replay_and_role')
        home=admin(callback='promoHome')
        assert set(buttons(home))=={'discount_codes','promoList_campaign_0','promoList_gift_0','promoList_topup_0','promoList_segment_0','promoList_report_0','promoDrafts_0','managePanel','broadcastRootMarketing'},home
        assert not buttons(admin(actor=2003,callback='promoEdit_campaign_0'))
        # A valid maximum-length public value must remain fully inspectable and
        # editable. Search keeps the original predicate and message budget.
        def body(r):
            return next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit'))
        def preview_text(r):
            b=next(e[1] for e in reversed(r["events"]) if e[0] in ("send","edit"))
            assert isinstance(b,dict) and b['is_rtl'] is True and b['skip_entity_detection'] is True,b
            return visible_body(b)
        def rich_payload(r):
            payload=next(e[1] for e in reversed(r['events']) if e[0] in ('send','edit'))
            assert isinstance(payload,dict) and payload['is_rtl'] and payload['skip_entity_detection'],r
            return payload
        def read_preview(r,prefix='promoP_',approval='promoA_',reverse=True):
            """Collect actual Rich route pages; continuation headings are not policy content."""
            if any(b.startswith('promoSC_') for b in buttons(r)):prefix='promoCP_';approval='promoSC_'
            def approvals(result):return [b for b in buttons(result) if b.startswith(approval) and (approval!='promoSC_' or b.endswith('_confirm'))]
            views=[r];actions=approvals(r)
            def navigation(result,index):
                return [b for b in buttons(result) if b.startswith(prefix) and int(b.split('_')[-3])==index]
            while (forward:=navigation(views[-1],len(views))):
                assert len(forward)==1 and len(forward[0].encode())<=64,forward
                views.append(admin(callback=forward[0]))
                assert approvals(views[-1])==actions,views[-1]
            result=views[-1];sections={};heading=None
            for index,view in enumerate(views):
                blocks=rich_payload(view)['blocks']
                if len(views)>1:
                    assert blocks[-1]=={'type':'paragraph','text':catalog_message('phone_admin.page',page=index+1,pages=len(views))},blocks[-1]
                    blocks=blocks[:-1]
                for block in blocks:
                    if block['type']=='heading':
                        name=block['text']
                        if name!=heading:
                            assert name not in sections,(name,sections)
                            sections[name]=[];heading=name
                    else:
                        assert block['type'] in ('paragraph','table') and heading is not None,block
                        sections[heading].append(visible_body(dict(rich_payload(view),blocks=[block])))
            if reverse:
                for index in reversed(range(len(views)-1)):
                    back=navigation(result,index)
                    assert len(back)==1,buttons(result)
                    result=admin(callback=back[0])
                    assert rich_payload(result)==rich_payload(views[index]),(index,result)
                    assert approvals(result)==actions,result
            return result,{k:'\n'.join(v) for k,v in sections.items()},views
        def message_field(key,value):
            return catalog_message('payment.promotions.'+key)+': '+str(value)
        def visible(r):
            value=body(r)
            return visible_body(value) if isinstance(value,dict) else html.unescape(re.sub(r'<[^>]*>','',value))
        r=open_edit('campaign')
        assert catalog_message('payment.promotions.guide_no_gift') in visible(r) and catalog_message('payment.promotions.guide_no_expiry') in visible(r) and 'تنظیم نشده' in visible(r),r
        long=('توضیحات <ویژه> & بستهٔ اینترنت پاییزی. '*200)[:4096]
        r=field(r,'publicdescription',long)
        r,target=guide_open(r,'publicdescription');r=admin(callback=target)
        assert long in visible(r) and isinstance(body(r),dict),r
        nav=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        key=nav['working_key']
        def stored():return working()['draft']
        assert stored()['config']['public_description']==long
        r=guide(r,'choose_text')
        r=admin(text='x'*4097)
        assert '4096' in visible(r) and 'مقدار قبلی حفظ شده است' in visible(r),r
        assert stored()['config']['public_description']==long
        r=admin(text='توضیحات اصلاح‌شده')
        assert stored()['config']['public_description']=='توضیحات اصلاح‌شده'
        r=campaign_discard(r)
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        r=admin(callback='promoSearch_campaign')
        r=admin(text=long)
        assert len(visible(r))==4096 and visible(r).endswith('…') and '&lt;ویژه&gt;' in body(r),r
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['query']==long
        admin(callback='promoHome')
        cases.append('actual_guided_long_text_and_search_display_budget_exact_storage_error_retry')
        # The new group editor owns only ephemeral working content until
        # explicit save or final confirmation. All these are actual callbacks.
        assert not buttons(admin(actor=2003,callback='promoEdit_segment_0'))
        before=sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")
        r=open_edit('segment')
        assert catalog_message('payment.customer_groups.name_prompt') in visible(r)
        r=set_group_name(r,'Target customers')
        assert catalog_message('payment.customer_groups.default') in visible(r)
        r=group_action(r,'conditions')
        assert [b.split('_',2)[2] for b in buttons(r)]==['add','back'],r
        r=group_add_users(r,[2001,2002])
        r=group_add_metric(r,'finance','wallet','at_least',2000000)
        r=group_action(r,'combination')
        assert group_definition()=={'kind':'any','conditions':[{'kind':'users','ids':[2001,2002]},{'kind':'wallet','operator':'at_least','amount':2000000}]}
        r=group_path(r,'back','preview')
        assert catalog_message('payment.customer_groups.members_count',count=2) in preview_text(r),r
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==before
        r=save(r)
        sid=int(sql("SELECT id FROM customer_segments WHERE title='Target customers'"))
        assert sid>0 and f'promoView_segment_{sid}' in buttons(r),r
        cases.append('actual_admin_group_builder_nested_conditions_and_permissions')
        r=set_group_name(open_edit('segment'),'Rich paging fixture')
        ids=list(range(300001,300551))
        r=group_action(r,'conditions');r=group_add_users(r,ids+[2001])
        r=group_add_metric(r,'finance','wallet','at_least',0)
        r=group_path(r,'combination','back','preview')
        first=r;pages=[preview_text(r)]
        count=working()['preview']['stats']['proposed_count']
        original_preview=working()['preview']
        # Membership changes do not replace a captured preview count.
        sql("INSERT INTO users(userid,name,username,refcode,date,first_start) VALUES (309999,'New fixture','fixture','0','1700000000','sent')")
        page_no=0
        while any(b.endswith('_contentpage_'+str(page_no+1)) for b in buttons(r)):
            r=group_action(r,'contentpage_'+str(page_no+1));page_no+=1
            assert working()['preview']==original_preview
            pages.append(preview_text(r))
        joined=''.join(pages)
        assert len(pages)>1 and all(re.search(r'(?<!\\d)'+str(i)+r'(?!\\d)',joined) for i in ids),joined
        assert all(str(i) not in pages[0] for i in ids[:-10]),pages[0]
        assert 'Fixture | fixture' not in joined and catalog_message('payment.promotions.full_user_ids') in joined,joined
        assert catalog_message('payment.customer_groups.members_count',count=f'{count:,}') in joined,joined
        sql("UPDATE users SET name='Changed fixture label' WHERE userid=2001")
        r=group_action(r,'contentpage_0');assert preview_text(r)==pages[0],r
        sql("UPDATE users SET name='Fixture' WHERE userid=2001")
        sql("DELETE FROM users WHERE userid=309999")
        r=group_action(r,'back');r=save(r)
        sid2=int(sql("SELECT id FROM customer_segments WHERE title='Rich paging fixture'"))
        listing=admin(callback='promoList_segment_0')
        detail=admin(callback=next(b for b in buttons(listing) if b.startswith(f'promoO_segment_{sid2}_')))
        detail_nav=next(b for b in buttons(detail) if b.startswith('promoV_'))
        return_list=next(b for b in buttons(detail) if b.startswith('promoBack_'))
        page=admin(callback=detail_nav)
        assert isinstance(body(page),dict) and return_list in buttons(page)
        sql("UPDATE users SET name='Changed fixture label' WHERE userid=2001")
        unchanged=admin(callback=detail_nav)
        assert return_list in buttons(unchanged) and preview_text(unchanged)==preview_text(page)
        sql("UPDATE users SET name='Fixture' WHERE userid=2001")
        r=admin(callback=return_list)
        assert any(b.startswith(f'promoO_segment_{sid2}_') for b in buttons(r)),r
        cases.append('rich_full_audience_paging_captured_count_stale_label_and_saved_detail')

        r=open_edit('campaign')
        r,target=guide_open(r,'routes');r=admin(callback=target)
        def label(r,suffix):
            return next(b['text'] for e in r['events'] if e[0] in ('send','edit') and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
                if b.get('callback_data','').endswith(suffix))
        # Named reference choices must have stable numeric identities in
        # both list modes, even for two active plans sharing the same name.
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (7006,1,2,'Plan',2592000,2147483648,200,'duplicate-name fixture',1,'fixture','[1]')")
        r=guide_home(guide(r,'return'))
        r,target=guide_open(r,'plans');r=admin(callback=target)
        assert label(r,'_toggle_7')=='⬜ #7 — Plan' and label(r,'_toggle_7006')=='⬜ #7006 — Plan',r
        r=guide(r,'all');r=guide(r,'toggle_7006');r=guide(r,'selected')
        assert label(r,'_toggle_7006')=='✅ #7006 — Plan' and not any(b.endswith('_toggle_7') for b in buttons(r)),r
        r=guide_home(guide(r,'confirm_selection'))
        r,target=guide_open(r,'end');r=admin(callback=target);r=guide(r,'choose_days')
        assert all(catalog_message('payment.promotions.'+key) in visible(r) for key in ('end','guide_duration_days','guide_relative_duration_help','guide_numeric_input')),r
        r=admin(text='۷')
        assert catalog_message('payment.promotions.duration_from_start_days',duration='7') in visible(r) or catalog_message('payment.promotions.duration_from_start_days',duration='7') in label(r,'_field_end'),r
        r=guide_home(r)
        r,target=guide_open(r,'end');r=admin(callback=target);r=guide(r,'choose_hours')
        assert catalog_message('payment.promotions.guide_hours') in visible(r),r
        r=admin(text='12');r=guide_home(r)
        r,target=guide_open(r,'money');r=admin(callback=target);r=guide(r,'choose_fixed')
        assert catalog_message('payment.promotions.money') in visible(r) and catalog_message('payment.promotions.wallet_fixed') in visible(r),r
        r=admin(text='50000');r=guide_home(r)
        r,target=guide_open(r,'volume');r=admin(callback=target);r=guide(r,'choose_multiplier')
        assert catalog_message('payment.promotions.volume') in visible(r) and catalog_message('payment.promotions.guide_multiplier') in visible(r),r
        r=admin(text='2');r=guide_home(r)
        payload=working()['draft']
        assert payload['config']['scope']['plans']==[7006] and payload['relative_duration']==43200 and payload['amount']==50000 and payload['config']['volume']=={'kind':'ratio','numerator':1,'denominator':1},payload
        r,target=guide_open(r,'routes');r=admin(callback=target)
        assert catalog_message('payment.promotions.guide_renew') in label(r,'_toggle_renew'),r
        r=campaign_discard(guide(r,'return'))
        sql("DELETE FROM server_plans WHERE id=7006")
        cases.append('shared_reference_identity_and_contextual_numeric_prompts')
        r=set_group_name(open_edit('segment'),'Guided nested group')
        r=group_action(r,'conditions')
        r=group_path(r,'add','customer_type','agents')
        r=group_path(r,'subgroup','combination')
        assert not any(b.endswith('_group_confirm') for b in buttons(r)),r
        r=group_add_metric(r,'finance','wallet','at_least','۵۰۰۰۰')
        r=group_path(r,'add','customer_type','users','search')
        r=admin(text='2002');r=group_path(r,'toggle_2002','back','confirm')
        assert group_definition()=={'kind':'agent','value':True} # nested edits remain local
        r=group_path(r,'group_confirm','back');r=save(r)
        guided=json.loads(sql("SELECT definition FROM customer_segments WHERE title='Guided nested group'"))
        assert guided=={'kind':'all','conditions':[{'kind':'agent','value':True},{'kind':'any','conditions':[{'kind':'wallet','operator':'at_least','amount':50000},{'kind':'users','ids':[2002]}]}]},guided
        cases.append('actual_guided_nested_group_named_customer_and_persian_numeric')
        guided_id=int(sql("SELECT id FROM customer_segments WHERE title='Guided nested group'"))
        r=open_edit('segment',guided_id)
        before=sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")
        r=group_path(r,'conditions','condition_1','nested','condition_1','selection','numeric_add')
        r=admin(text='\u2066۸۷۰۰۰۰۰۰۱، ۲۰۰۱\u2069')
        r=group_action(r,'selected')
        assert label(r,'_toggle_870000001')=='❌ 870000001',r
        r=group_path(r,'back','numeric_remove');r=admin(text='2002')
        r=group_path(r,'confirm','condition_0','value');r=admin(text='2000000')
        r=group_path(r,'group_confirm','back')
        modified=group_definition()
        assert modified=={'kind':'all','conditions':[{'kind':'agent','value':True},{'kind':'any','conditions':[{'kind':'wallet','operator':'at_least','amount':2000000},{'kind':'users','ids':[870000001,2001]}]}]},modified
        r=group_action(r,'check');r=admin(text='۲۰۰۲')
        current=catalog_message('payment.promotions.check_current')
        proposed=catalog_message('payment.promotions.check_proposed')
        assert all(k in visible(r) for k in [current,proposed,catalog_message('payment.customer_groups.check_yes'),catalog_message('payment.customer_groups.check_no')]),r
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==before
        r=group_action(r,'again');r=admin(text='870000001')
        assert catalog_message('payment.promotions.check_identity_unknown') in visible(r),r
        r=group_path(r,'back','conditions','subgroup','back','back')
        assert group_definition()==modified
        r=group_exit(r)
        assert sql("CHECKSUM TABLE promotion_admin_drafts,customer_segments")==before
        cases.append('direct_leaf_edits_unavailable_selection_readonly_customer_check_discard')
        r=open_edit('segment',guided_id)
        r=group_path(r,'conditions','condition_1','type','finance','wallet','at_least')
        assert group_definition()==guided
        r=group_path(r,'back','back','back','back','back')
        assert group_definition()==guided
        r=group_path(r,'condition_1','type','customer_type','nonagents')
        assert group_definition()=={'kind':'all','conditions':[guided['conditions'][0],{'kind':'agent','value':False}]}
        r=group_path(r,'condition_1','remove','confirm_remove','condition_0','remove','confirm_remove')
        assert group_definition()=={'kind':'everyone'}
        r=group_add_metric(r,None,'age','at_least',30)
        r=group_path(r,'back','check')
        original_date=sql("SELECT date FROM users WHERE userid=2002")
        sql("UPDATE users SET date='0' WHERE userid=2002")
        r=admin(text='2002')
        assert catalog_message('payment.customer_groups.check_unknown') in visible(r),r
        sql(f"UPDATE users SET date='{original_date}' WHERE userid=2002")
        r=group_action(r,'back');group_exit(r)
        assert json.loads(sql(f"SELECT definition FROM customer_segments WHERE id={guided_id}"))==guided
        cases.append('guided_nested_replace_cancel_remove_last_unknown_and_saved_invariance')

        # A dependency is not deleted or silently disabled when its group is
        # archived. Restoration changes group availability, not rule policy.
        dependency=campaign('group-dependency-fixture',rule_config(['standard'],segments=[guided_id]),amount=10)
        r=admin(callback='promoList_segment_0')
        r=admin(callback=next(b for b in buttons(r) if b.startswith(f'promoO_segment_{guided_id}_')))
        parent_back=next(b for b in buttons(r) if b.startswith('promoBack_'))
        dep=next(b for b in buttons(r) if b.startswith('promoDep_'))
        r=admin(callback=dep)
        child=f'promoDO_{guided_id}_0_campaign_{dependency}'
        assert 'group-dependency-fixture' in visible(r) and child in buttons(r),r
        r=admin(callback=child)
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoBack_')))
        assert child in buttons(r),r
        r=admin(callback=f'promoView_segment_{guided_id}')
        assert parent_back in buttons(r),r
        r=admin(callback=parent_back)
        assert any(b.startswith(f'promoO_segment_{guided_id}_') for b in buttons(r)),r
        r=admin(callback=f'promoView_segment_{guided_id}')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_segment_archive_')))
        assert catalog_message('payment.promotions.archive_group_note') in visible(r),r
        archive=next(b for b in buttons(r) if b.startswith('promoSegmentArchive_'))
        r=admin(callback=archive)
        assert sql(f"SELECT archived_at IS NOT NULL FROM customer_segments WHERE id={guided_id}")=='1'
        assert sql(f"SELECT is_active FROM discounts WHERE id={dependency}")=='1'
        detail=admin(callback=f'promoView_campaign_{dependency}')
        assert catalog_message('payment.promotions.health_unavailable_group') in visible(detail),detail
        listing=admin(callback='promoArchive_segment_0')
        assert f'promoO_segment_{guided_id}_0_a' in buttons(listing),listing
        r=admin(callback=f'promoView_segment_{guided_id}')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_segment_restore_')))
        assert catalog_message('payment.promotions.restore_group_note') in visible(r),r
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoSegmentRestore_')))
        assert sql(f"SELECT archived_at IS NULL FROM customer_segments WHERE id={guided_id}")=='1'
        admin(callback=archive)
        assert sql(f"SELECT archived_at IS NULL FROM customer_segments WHERE id={guided_id}")=='1'
        detail=admin(callback=f'promoView_campaign_{dependency}')
        assert catalog_message('payment.promotions.health_unavailable_group') not in visible(detail),detail
        r=open_edit('campaign',dependency)
        r=field(r,'segments',f'{guided_id},{sid2}')
        sql(f"UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id={sid2}")
        before=sql("CHECKSUM TABLE discounts,promotion_admin_drafts,customer_segments,discount_redemptions,wallet_entries,pays,send_list")
        r=guide(r,'preview')
        r,invalid,_=read_preview(r)
        assert not any(b.endswith('_confirm') for b in buttons(r)),r
        assert f'#{sid2} — ' in invalid[catalog_message('payment.campaigns.preview_eligibility')],invalid
        assert sql("CHECKSUM TABLE discounts,promotion_admin_drafts,customer_segments,discount_redemptions,wallet_entries,pays,send_list")==before
        r=campaign_discard(guide(r,'preview_back'))
        sql(f"UPDATE customer_segments SET archived_at=NULL WHERE id={sid2}")
        sql(f"DELETE FROM discounts WHERE id={dependency}")
        cases.append('read_only_unavailable_proposed_group_keeps_saved_result')
        cases.append('segment_dependency_archive_restore_and_stale_revision')
        # One representative commercial projection covers the complete
        # policy, including literal long text and all reference dimensions.
        # Use real guided route entry, not a parallel renderer or test writer.
        group_name=('گروه منتخب <VIP> & '+('نام طولانی '*17)).strip()
        plan_name=('Plan <selected> & '+('Long literal '*9)).strip()
        sql(f"""INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (702,'Server <two> &','100','fixture','',1,1);
            INSERT INTO server_categories(id,title,parent,active) VALUES (701,'Category <two> &',0,1);
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
                VALUES (7007,701,702,'{plan_name}',2592000,2147483648,200,'fixture',1,'fixture','[1]');
            INSERT INTO customer_segments(title,definition,revision) VALUES ('{group_name}','{{"kind":"users","ids":[2002]}}',REPEAT('d',32))""")
        named=int(sql(f"SELECT id FROM customer_segments WHERE title='{group_name}'"))
        long_desc=('توضیحات <ویژه> & 🧪\nبستهٔ اینترنت. '*200)[:4090]+' END!'
        extra_ids=list(range(310001,310481))
        expression='ALL\nusers '+','.join(map(str,[2001,2002,300001]+extra_ids))+'\nwallet >= 1000000\nANY\nbuy >= 0\nvolume >= 2 0\ntime <= 3 30\nnet >= 0 0\nabandoned 0\nsubscription expiring 7 servers=2,702 plans=7,7007,7999 categories=1,701\nEND\nEND'
        expected_audience={'kind':'all','conditions':[
            {'kind':'users','ids':[2001,2002,300001]+extra_ids}, {'kind':'wallet','operator':'at_least','amount':1000000},
            {'kind':'any','conditions':[
                {'kind':'history','metric':'buy','operator':'at_least','count':0},
                {'kind':'history','metric':'volume','operator':'at_least','count':2,'days':0},
                {'kind':'history','metric':'time','operator':'at_most','count':3,'days':30},
                {'kind':'net_spend','operator':'at_least','amount':0,'days':0},
                {'kind':'abandoned_buy','days':0},
                {'kind':'subscription','status':'expiring','days':7,'scope':{'servers':[2,702],'plans':[7,7007,7999],'categories':[1,701]}}]}]}
        sql(f"UPDATE customer_segments SET definition='{json.dumps(expected_audience,separators=(',',':'))}' WHERE id={named}")
        r=open_edit('campaign')
        for field_name,value in [('title','Rich complex fixture'),('publictitle','Public <literal> &'),('publicdescription',long_desc),
            ('money','20%'),('volume','2x'),('days','+5'),('min','10'),('cap','15'),
            ('routes','standard,renew'),('servers','2,702'),('categories','1,701'),('plans','7,7007'),
            ('segments',f'{sid},{named}'),('remaining','3'),('limit','2'),('priority','7'),('stack','yes'),('end','3d')]:
            r=field(r,field_name,value)
        key=working()['working_key'];payload=working()['draft'];cfg=payload['config']
        assert 'audience' not in cfg and cfg['scope']=={'servers':[2,702],'categories':[1,701],'plans':[7,7007]} and cfg['segments']==[sid,named],cfg
        assert cfg['public_description']==long_desc and cfg['volume']=={'kind':'ratio','numerator':1,'denominator':1} and cfg['days']=={'kind':'fixed','value':5},cfg
        assert payload['start']==0 and payload['relative_duration']==259200,payload
        def business_snapshot():
            return sql("CHECKSUM TABLE discounts,promotion_admin_drafts,discount_redemptions,discount_allowance_adjustments,wallet_entries,pays")
        before=business_snapshot();first=guide(r,'preview')
        old_action=next_button(first,'confirm');old_nav=next(b for b in buttons(first) if b.startswith('promoCP_'))
        sql("UPDATE users SET wallet=999999 WHERE userid=2002")
        r,sections,views=read_preview(first)
        assert len(views)>=2 and business_snapshot()==before,sections
        msg=lambda key,**kw:catalog_message('payment.promotions.'+key,**kw)
        cm=lambda key:catalog_message('payment.campaigns.'+key)
        h_all=msg('guide_all_conditions');h_any=msg('guide_any_condition')
        scope_and=catalog_message('phone_admin.scope_and');missing=msg('preview_missing_reference')
        selected_users=msg('guide_users');all_help=msg('group_all_help');any_help=msg('group_any_help')
        def selected_summary(ids):
            return catalog_message('admin_rich.selected_count')+': '+str(len(ids))+'\n'+catalog_message('admin_rich.last_ids')+':\n'+'\n'.join(map(str,ids[-10:]))
        def coordinate(path,label):return '\u2002'*path.count('.')+'\u2066'+path+'\u2069 — '+label
        assert sections[cm('preview_copy')]=='\n'.join([message_field('public_title','Public <literal> &'),message_field('public_description',long_desc)]),sections
        assert sections[cm('preview_benefits')]=='\n'.join([message_field('money','20%'),message_field('volume',msg('extra_percent',percent='100')),message_field('days',msg('extra_fixed',value=catalog_message('plan_units.days',value='5')))]),sections
        scope=sections[cm('preview_scope')]
        for line in ['#2 — Server','#702 — Server <two> &','#1 — Category','#701 — Category <two> &','#7 — Plan','#7007 — '+plan_name,scope_and]:
            assert line in scope,(line,scope)
        eligibility=sections[cm('preview_eligibility')]
        for line in [f'#{sid} — Target customers',f'#{named} — '+group_name,msg('preview_any_named_group'),
            msg('guide_wallet')+' '+msg('guide_at_least')+' 1000000',msg('preview_volume_count')+' '+msg('guide_at_least')+' 2',
            msg('preview_time_count')+' '+msg('guide_at_most')+' 3',msg('preview_missing_reference'),'#7999']:
            assert line in eligibility,(line,eligibility)
        detail=sections[msg('full_user_ids')]
        assert all(re.search(r'(?<!\d)'+str(i)+r'(?!\d)',detail) for i in extra_ids),detail
        assert 'در 0 روز گذشته' not in eligibility
        sample=msg('plan_sample',plan='Plan',route=msg('guide_standard'),base='100',final='85',
            volume=catalog_message('plan_units.gb',value='2 → 4'),days=catalog_message('plan_units.days',value='30 → 35'))
        assert sections[cm('preview_sample')]==msg('estimate',count='2')+'\n'+sample,sections
        assert working()['draft']==payload and sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        cases.append('rich_nested_exact_history_windows_activity_counts_and_subscription_scope')
        sql("UPDATE server_plans SET price=200 WHERE id=7")
        stale=admin(callback=old_nav);assert not buttons(stale),stale
        sql("UPDATE server_plans SET price=100 WHERE id=7; UPDATE users SET wallet=1000000 WHERE userid=2002")
        r=guide(first,'preview_back');r=guide(r,'preview');r,again,_=read_preview(r)
        assert again==sections,(again,sections)
        cases.append('rich_commercial_full_literal_policy_forward_backward_sample_and_approval')
        old_action=next_button(r,'confirm');old_nav=next(b for b in buttons(r) if b.startswith('promoCP_'))
        sql(f"UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id={named}")
        before=business_snapshot()
        assert not buttons(admin(callback=old_nav))
        admin(callback=old_action);assert business_snapshot()==before
        r=guide(r,'preview_back');r=guide(r,'preview');r,invalid,_=read_preview(r)
        assert not any(b.endswith('_confirm') for b in buttons(r)),r
        assert msg('preview_unavailable') in invalid[cm('preview')]
        assert msg('preview_estimate_unavailable') in invalid[cm('preview_sample')]
        assert f'#{named} — {group_name} — '+msg('preview_unavailable_reference') in invalid[cm('preview_eligibility')]
        assert f'#{sid} — Target customers' in invalid[cm('preview_eligibility')] and '#7007 — '+plan_name in invalid[cm('preview_scope')]
        assert invalid[cm('preview_copy')]==sections[cm('preview_copy')] and invalid[cm('preview_benefits')]==sections[cm('preview_benefits')]
        assert business_snapshot()==before
        sql(f"DELETE FROM customer_segments WHERE id={named}")
        r=guide(r,'preview_back');r=guide(r,'preview');r,invalid,_=read_preview(r)
        assert f'#{named} — '+missing in invalid[cm('preview_eligibility')] and not any(b.endswith('_confirm') for b in buttons(r)),r
        r=guide(r,'preview_back');r=field(r,'segments',str(sid))
        sql("UPDATE server_plans SET active=0 WHERE id=7007")
        before=business_snapshot();r=guide(r,'preview');r,invalid,_=read_preview(r)
        assert '#7007 — '+plan_name+' — '+msg('preview_unavailable_reference') in invalid[cm('preview_scope')]
        assert msg('estimate',count='2') in invalid[cm('preview_sample')] and msg('sample_unavailable') in invalid[cm('preview_sample')]
        assert not any(b.endswith('_confirm') for b in buttons(r)) and business_snapshot()==before
        sql("UPDATE server_plans SET active=1 WHERE id=7007")
        r=guide(r,'preview_back');r=save(r)
        complex_id=int(sql("SELECT id FROM discounts WHERE title='Rich complex fixture'"))
        assert sql(f"SELECT is_active FROM discounts WHERE id={complex_id}")=='1'
        r=admin(callback=f'promoView_campaign_{complex_id}')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_pause_')))
        enabled=next(b for b in buttons(r) if b.startswith('promoState_enable_'))
        sql("UPDATE server_plans SET active=0 WHERE id=7007")
        before=business_snapshot();r=admin(callback=f'promoView_campaign_{complex_id}')
        r,invalid,_=read_preview(r,'promoV_','promoState_enable_')
        assert '#7007 — '+plan_name+' — '+msg('preview_unavailable_reference') in invalid[cm('preview_scope')]
        assert not any(b.startswith('promoState_enable_') for b in buttons(r)) and f'promoEdit_campaign_{complex_id}' in buttons(r),r
        admin(callback=enabled);assert business_snapshot()==before
        sql("DELETE FROM server_plans WHERE id=7007")
        r=admin(callback=f'promoView_campaign_{complex_id}');r,invalid,_=read_preview(r,'promoV_','promoState_enable_')
        assert '#7007 — '+missing in invalid[cm('preview_scope')] and not any(b.startswith('promoState_enable_') for b in buttons(r)),r
        r=open_edit('campaign',complex_id);r=field(r,'plans','7');r=save(r)
        r=admin(callback=f'promoView_campaign_{complex_id}');r,repaired,_=read_preview(r,'promoV_','promoState_enable_')
        assert msg('preview_unavailable') not in repaired[cm('saved_title')]
        enable(r);assert sql(f"SELECT is_active FROM discounts WHERE id={complex_id}")=='1'
        r=admin(callback=f'promoView_campaign_{complex_id}')
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_campaign_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_end_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_campaign_archive_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoState_archive_')))
        assert sql(f"SELECT archived_at IS NOT NULL FROM discounts WHERE id={complex_id}")=='1'
        sql("DELETE FROM server_categories WHERE id=701; DELETE FROM server_info WHERE id=702")
        cases.append('rich_unavailable_group_and_commercial_target_inspection_repair_no_mutation')

        # Coupon creation uses the same explicit-save working owner, with
        # the actual coupon identity and group-only future eligibility.
        r=admin(callback='promoEdit_coupon_0')
        assert len(buttons(r))==1 and buttons(r)[0].endswith('_return'),r
        before=business_snapshot()
        bad=admin(text='invalid code')
        assert not buttons(bad) and working()['draft']['code']==''
        r=admin(text='Guided_Coupon_252')
        assert working()['draft']['title']=='Guided_Coupon_252'
        assert working()['draft']['config']=={'routes':['standard','custom','renew'],'stack':False}
        assert business_snapshot()==before
        r=field(r,'volume','+2')
        r=field(r,'remaining','10');r=field(r,'limit','1')
        for field_name,value in [('servers','2'),('categories','1'),('plans','7'),('segments',str(sid))]:
            r=field(r,field_name,value)
        assert sql("SELECT COUNT(*) FROM discounts WHERE hash_id='Guided_Coupon_252'")=='0'
        key=working()['working_key']
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        r=guide(r,'save')
        original=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        assert original and sql("SELECT COUNT(*) FROM discounts WHERE hash_id='Guided_Coupon_252'")=='0'
        r=admin(callback='promoCouponDrafts')
        r=group_action(r,'search');r=admin(text='Guided_Coupon_252')
        r=group_path(r,'draft_'+key,'resume')
        r=guide(r,'preview')
        r,coupon_view,_=read_preview(r)
        assert message_field('guide_code','Guided_Coupon_252') in coupon_view[catalog_message('payment.coupons.preview')]
        assert message_field('money',msg('guide_no_discount')) in coupon_view[catalog_message('payment.coupons.preview_benefits')]
        assert message_field('volume',msg('extra_fixed',value=catalog_message('plan_units.gb',value='2'))) in coupon_view[catalog_message('payment.coupons.preview_benefits')]
        assert f'#{sid} — Target customers' in coupon_view[cm('preview_eligibility')]
        assert all(x in coupon_view[cm('preview_scope')] for x in ('#2 — Server','#1 — Category','#7 — Plan'))
        assert message_field('limit','1') in coupon_view[cm('preview_limits')]
        assert msg('estimate',count='2') in coupon_view[cm('preview_sample')]
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        r=save(r)
        assert sql("SELECT CONCAT(amount,':',expire_count,':',can_use,':',is_active) FROM discounts WHERE hash_id='Guided_Coupon_252'")=='0:10:1:1',r
        created=int(sql("SELECT id FROM discounts WHERE hash_id='Guided_Coupon_252'"))
        back=next(b for b in buttons(r) if b.startswith('promoBack_'))
        r=admin(callback=f'promoView_coupon_{created}')
        assert back in buttons(r),r
        r=admin(callback=back)
        assert working()['screen']=='draft_list' and working()['query']=='Guided_Coupon_252'
        assert not any(b.split('_',2)[-1].startswith('draft_') for b in buttons(r)),r
        r=group_action(r,'back')
        r=open_edit('coupon');r=admin(text='guided_coupon_252')
        assert not buttons(r) and working()['draft']['code']=='',r
        assert sql("SELECT COUNT(*) FROM discounts WHERE LOWER(hash_id)='guided_coupon_252'")=='1'
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        cases.append('guided_coupon_creation_unit_only_resume_and_case_insensitive_duplicate')

        # Legacy service targets are reconciled manually before live use.
        # The approved manual customer migration must precede new writes.
        expiry=int(time.time())+86400
        sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,audience_type,target_type,target_id) VALUES ('legacy-guided','amount',10,{expiry},12,2,'agents','plan',7)")
        legacy_id=int(sql("SELECT id FROM discounts WHERE hash_id='legacy-guided'"))
        r=admin(callback=f'promoView_coupon_{legacy_id}')
        assert msg('invalid') in preview_text(r),r
        before=business_snapshot()
        assert not buttons(open_edit('coupon',legacy_id)) and business_snapshot()==before
        sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('Migrated agents','{\"kind\":\"agent\",\"value\":true}',REPEAT('d',32))")
        migrated=int(sql("SELECT id FROM customer_segments WHERE title='Migrated agents'"))
        config=json.dumps(dict(routes=['standard','custom','renew'],stack=False,segments=[migrated],scope={'plans':[7]}),separators=(',',':'))
        sql(f"UPDATE discounts SET audience_type='all',audience_user_id=NULL,target_type='all',target_id=NULL,rule_config='{config}',admin_state_token=REPEAT('f',16) WHERE id={legacy_id}")
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=9001")
        r=open_edit('coupon',legacy_id);r=field(r,'money','15')
        assert sql(f"SELECT amount FROM discounts WHERE id={legacy_id}")=='10'
        r=guide(r,'preview');r,legacy_view,_=read_preview(r)
        assert message_field('money','15'+catalog_message('labels.currency_toman_suffix')) in legacy_view[catalog_message('payment.coupons.preview_benefits')]
        assert msg('change_inline',before='10'+catalog_message('labels.currency_toman_suffix'),after='15'+catalog_message('labels.currency_toman_suffix')) in legacy_view[msg('changed_fields')],legacy_view
        assert msg('guide_agents') in legacy_view[cm('preview_eligibility')] and '#7 — Plan' in legacy_view[cm('preview_scope')]
        r=save(r)
        assert sql(f"SELECT CONCAT(amount,':',expire_date,':',expire_count,':',can_use,':',audience_type,':',target_type,':',COALESCE(target_id,0)) FROM discounts WHERE id={legacy_id}")==f'15:{expiry}:12:2:all:all:0',r
        r=open_edit('coupon',legacy_id);r=field(r,'remaining','9');r=field(r,'limit','3')
        r=field(r,'end','none')
        assert sql(f"SELECT CONCAT(expire_date,':',expire_count) FROM discounts WHERE id={legacy_id}")==f'{expiry}:12'
        r=save(r)
        assert sql(f"SELECT CONCAT(expire_date,':',ends_at IS NULL,':',expire_count,':',can_use,':',audience_type,':',target_type,':',COALESCE(target_id,0)) FROM discounts WHERE id={legacy_id}")=='0:1:9:3:all:all:0',r
        cases.append('existing_coupon_staged_edit_preserves_legacy_scope_and_explicitly_changes_quota')
        cases.append('rich_coupon_mode_specific_financial_scope_and_legacy_projection')

        r=open_edit('campaign')
        r,old=guide_open(r,'title')
        r=admin(callback=old);r=guide_home(admin(text='Winter gift'))
        original_editor=sql("SELECT temp FROM users WHERE userid=9001")
        stale=admin(callback=old)
        assert sql("SELECT temp FROM users WHERE userid=9001")==original_editor,stale
        r=field(r,'publictitle','Public <winter>')
        r=field(r,'publicdescription','Public & welcome')
        r=field(r,'money','20%')
        r=field(r,'volume','2x')
        r=field(r,'days','+5')
        r=field(r,'segments',str(sid))
        r=field(r,'plans','7')
        r=field(r,'remaining','2')
        r=field(r,'stack','yes')
        r=field(r,'end','3d')
        nav=working();key=nav['working_key']
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        r=guide(r,'save')
        assert sql("SELECT COUNT(*) FROM discounts WHERE title='Winter gift'")=='0'
        assert r['user']['step']=='none' and 'promoCampaignDrafts' in buttons(r),r
        r=admin(callback='promoCampaignDrafts');r=group_action(r,'search');r=admin(text='Winter gift')
        r=group_path(r,'draft_'+key,'resume')
        r=guide(r,'preview');old_apply=next_button(r,'confirm')
        sql(f"UPDATE customer_segments SET revision=REPEAT('e',32) WHERE id={sid}")
        admin(callback=old_apply)
        assert sql("SELECT COUNT(*) FROM discounts WHERE title='Winter gift'")=='0'
        r=guide(r,'preview_back');r=save(r)
        rid=int(sql("SELECT id FROM discounts WHERE title='Winter gift'"))
        assert rid>0 and sql(f"SELECT is_active,enabled_at IS NOT NULL FROM discounts WHERE id={rid}")=='1\t1',r
        assert sql(f"SELECT state FROM promotion_admin_drafts WHERE draft_key='{key}'")=='applied'
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoBack_')))
        assert working()['screen']=='draft_list' and working()['query']=='Winter gift',r
        admin(callback=old_apply)
        assert sql("SELECT COUNT(*) FROM discounts WHERE title='Winter gift'")=='1'
        r=group_action(r,'back')
        cases.append('actual_admin_campaign_draft_preview_explicit_enable_and_stale_editor')
        before=sql('SELECT COUNT(*) FROM pays')
        cat=run('catalogue',callback='selectCategory1_2_none')
        def plan_label(result,cb):
            return next(b['text'] for e in result['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if b.get('callback_data')==cb)
        label=plan_label(cat,'catalogueDetail7_1_none_standard_0')
        def detail_body(result):
            return ' '.join(e[1] for e in result['events'] if e[0] in ('send','edit'))
        assert '🎁' in label and '80' in label and '100' not in label and '+2' not in label,label
        rows=next(json.loads(e[2])['inline_keyboard'] for e in cat['events'] if e[0]=='edit' and e[2])
        assert rows[0]==[{'text':'Server | Category','callback_data':'wizwizch'}],rows
        assert all(len(row)==1 for row in rows),rows
        assert 'selectPlan7_1_none' not in buttons(cat),rows
        detail=run('catalogue',callback='catalogueDetail7_1_none_standard_0')
        body=detail_body(detail)
        assert 'Public &lt;winter&gt;' in body and 'Public &amp; welcome' in body and 'Winter gift' not in body,body
        assert '80' in body and '100' in body and catalog_message('purchase.catalogue.offer_volume',volume=2) in body and catalog_message('purchase.catalogue.offer_days',days=5) in body,body
        assert plan_label(detail,'selectPlan7_1_none') and plan_label(detail,'selectCategory1_2_none')
        catbulk=run('catalogue',actor=2002,callback='selectCategory1_2_much')
        label=plan_label(catbulk,'catalogueDetail7_1_much_standard_0')
        assert label.startswith('📃 ') and '80' not in label,label
        body=detail_body(run('catalogue',actor=2002,callback='catalogueDetail7_1_much_standard_0'))
        assert 'پیشنهاد وابسته به مشخصات سفارش' in body and '80' not in body,body
        label=plan_label(run('catalogue',actor=2003,callback='selectCategory1_2_none'),'catalogueDetail7_1_none_standard_0')
        assert label.startswith('📃 ') and '🎁' not in label,label
        # A description-only plan opens details; no details or eligible offer
        # means direct admission. Preserve the stored name and exact context.
        sql("UPDATE server_plans SET descr='' WHERE id=7")
        plain=run('catalogue',actor=2003,callback='selectCategory1_2_none')
        assert not plan_label(plain,'selectPlan7_1_none').startswith(('🎁','📃','⭐')),plain
        assert 'catalogueDetail7_1_none_standard_0' not in buttons(plain),plain
        sql("UPDATE server_plans SET descr='description' WHERE id=7")
        assert sql('SELECT COUNT(*) FROM pays')==before and sql('SELECT COUNT(*) FROM discount_redemptions')=='0'
        # Preserve literal admin names and all description text through real
        # catalogue pagination, with a single passive contextual header.
        long_piece='توضیح <A> & 😀 '
        literal_name='پلن 10 گیگ <QA>'
        sql(f"UPDATE server_plans SET title='{literal_name}',descr=REPEAT('{long_piece}',500) WHERE id=7")
        long_cat=run('catalogue',actor=2003,callback='selectCategory1_2_none')
        assert literal_name in plan_label(long_cat,'catalogueDetail7_1_none_standard_0'),long_cat
        pages=[]
        page=0
        while True:
            cb=f'catalogueDetail7_1_none_standard_{page}'
            detail=run('catalogue',actor=2003,callback=cb)
            wire=detail_body(detail)
            plain_text=html.unescape(re.sub(r'<[^>]+>','',wire))
            assert len(plain_text.encode('utf-16-le'))//2<=4096
            assert '<A>' not in wire and '<QA>' not in wire,wire[:200]
            assert 'selectPlan7_1_none' in buttons(detail) and 'selectCategory1_2_none' in buttons(detail)
            if page:
                assert f'catalogueDetail7_1_none_standard_{page-1}' in buttons(detail)
            pages.append(plain_text)
            if f'catalogueDetail7_1_none_standard_{page+1}' not in buttons(detail): break
            page+=1
            assert page<10,'unexpected pagination loop'
        assert len(pages)>1 and ''.join(pages).endswith((long_piece*500).rstrip())
        assert sql('SELECT COUNT(*) FROM pays')==before and sql('SELECT COUNT(*) FROM discount_redemptions')=='0'
        sql("UPDATE server_plans SET title='Plan',descr='description' WHERE id=7")
        r,pid,h,price=draft()
        assert price==80 and policy(pid)['campaign']['id']==rid and policy(pid)['campaign']['volume']==4 and policy(pid)['campaign']['days']==35,(r,policy(pid))
        body=r['events'][-1][1]
        assert 'Public &lt;winter&gt;' in body and 'Public &amp; welcome' in body and 'Winter gift' not in body and '35' in body,r
        assert body.count('مبلغ قابل پرداخت:')==1 and catalog_message('payment.discounts.card_payable',amount='80 تومان') in body and catalog_message('payment.discounts.card_base_volume',total='4 گیگابایت') in body and catalog_message('purchase.catalogue.offer_volume',volume=2) in body,body
        purchase_prompt=catalog_message('payment.discounts.card_purchase_method')
        assert catalog_message('purchase.catalogue.detail_description',description='description\nPublic &amp; welcome')+'\n\n'+purchase_prompt in body,body
        assert body.count(purchase_prompt)==1,body
        cases.append('catalogue_shared_eligible_projection_conditional_and_public_copy_without_holds')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','stack-code','amount',10,0,3,-1)")
        cid=int(sql("SELECT id FROM discounts WHERE hash_id='stack-code'"))
        run('discount',callback='dsc_'+h)
        denied=run('discount',text='stack-code')
        assert latest()[2]==80 and policy(pid).get('discounts') is None,denied
        # Configure the same coupon using its actual advanced editor.
        r=open_edit('coupon',cid);r=field(r,'stack','yes');r=field(r,'publictitle','Coupon <offer>')
        r=field(r,'publicdescription','Coupon & public');r=field(r,'title','Private coupon title');r=save(r)
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={cid}"))['stack'] is True,r
        run('discount',callback='dsc_'+h)
        applied=run('discount',text='stack-code')
        _,h,price=latest()
        assert price==70 and 'pw_'+h in buttons(applied),applied
        body=' '.join(e[1] for e in applied['events'] if e[0] in ('send','edit'))
        assert 'Coupon &lt;offer&gt;' in body and 'Coupon &amp; public' in body and 'Private coupon title' not in body,body
        assert catalog_message('purchase.catalogue.detail_description',description='description\nPublic &amp; welcome\nCoupon &amp; public')+'\n\n'+purchase_prompt in body,body
        browsing=run('catalogue',actor=2001,callback='selectCategory1_2_none')
        assert 'Coupon &lt;offer&gt;' not in str(browsing['events']) and 'Coupon &amp; public' not in str(browsing['events']),browsing
        assert sql("SELECT COUNT(*) FROM discount_redemptions")=='0'
        result=fund(h)[1];assert result['status']=='funded',result;op=result['operation']
        assert (q(op)['price'],q(op)['days'],q(op)['volume'])==(70,35,4),q(op)
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='consumed,consumed'
        assert fund(h)[1]['status']=='already_funded'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='1'
        rep=run('promotion_report',rule=rid)['events'][0][1]
        assert (rep['funded'],rep['paid'],rep['saving'],rep['recorded'],rep['unknown'])==(1,70,20,0,0),rep
        assert rep['volume']==2 and rep['days']==5
        cases.append('actual_checkout_stacked_coupon_campaign_one_funding_and_report')
        def report_click(r,tail):
            target=next((b for b in buttons(r) if b.startswith('promoRF_') and b.endswith('_'+tail)),None)
            assert target,(tail,r)
            return admin(callback=target)
        def report_reset_labels(r):
            return [b['text'] for e in r['events'] if e[0] in ('send','edit') and e[2]
                    for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
                    if b.get('callback_data','').startswith('promoRF_') and b['callback_data'].endswith('_reset')]
        rv=admin(callback=f'promoReport_{rid}')
        assert not report_reset_labels(rv),rv
        assert catalog_message('payment.promotions.report_reset') in visible_body(rv['events'][-1][1]),rv
        rv=report_click(rv,'filters')
        stale=next(b for b in buttons(rv) if b.endswith('_field_route'))
        rv=report_click(rv,'field_route');rv=report_click(rv,'pick_standard')
        rv=report_click(rv,'field_server');rv=report_click(rv,'pick_2')
        rv=report_click(rv,'field_plan');rv=report_click(rv,'pick_7')
        rv=report_click(rv,'field_time');rv=report_click(rv,'custom')
        rv=report_click(rv,'field_time');assert any(b.endswith('_days_7') for b in buttons(rv)),rv
        rv=report_click(rv,'days_7')
        # Search cancellation preserves the exact immediate group selector.
        before_filter=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']
        rv=report_click(rv,'field_audience');rv=report_click(rv,'groups')
        rv=report_click(rv,'search');rv=report_click(rv,'searchback')
        nav=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        assert nav['report']['groups'] and nav['report']['screen']=='select' and nav['draft']['filter']==before_filter,nav
        rv=report_click(rv,'field_audience')
        assert any(b.endswith('_groups') for b in buttons(rv)),rv
        rv=report_click(rv,'filters')
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']==before_filter
        rv=report_click(rv,'result')
        assert 'سفارش تأمین‌وجه‌شده: 1' in visible_body(rv['events'][-1][1]),rv
        assert report_reset_labels(rv)==[catalog_message('payment.campaigns.report_reset')],rv
        nav=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        assert nav['draft']['filter']['route']=='standard' and nav['draft']['filter']['server']==2 and nav['draft']['filter']['plan']==7,nav
        admin(callback=stale)
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']==nav['draft']['filter']
        rv=report_click(rv,'filters');rv=report_click(rv,'field_time');rv=report_click(rv,'clear')
        rv=report_click(rv,'result')
        assert 'since' not in json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']
        # Back preserves filter and list context, with and without search.
        original_filter=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']
        rv=report_click(rv,'list')
        rv=admin(callback=next(b for b in buttons(rv) if b.startswith(f'promoReport_{rid}_')))
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']==original_filter
        rv=report_click(rv,'list');rv=admin(callback='promoSearch_report');rv=admin(text='Winter')
        search_back=next(b for b in buttons(rv) if b.startswith(f'promoReport_{rid}_'))
        rv=admin(callback=search_back);rv=report_click(rv,'list')
        assert any(b.startswith(f'promoReport_{rid}_') for b in buttons(rv)),rv
        rv=admin(callback=next(b for b in buttons(rv) if b.startswith(f'promoReport_{rid}_')))
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']==original_filter
        rv=report_click(rv,'reset')
        assert json.loads(sql("SELECT temp FROM users WHERE userid=9001"))['draft']['filter']==[]
        assert not report_reset_labels(rv) and catalog_message('payment.promotions.report_reset') in visible_body(rv['events'][-1][1]),rv
        cases.append('campaign_actual_report_filters')
        # Interleave the actual authorized refund between the saved coupon
        # rule read and the quota query. The rendered view must remain at
        # its original observation, then a fresh view sees the refund.
        assert sql(f"SELECT expire_count FROM discounts WHERE id={cid}")=='2'
        old_detail=admin(callback=f'promoView_coupon_{cid}')
        gate=w/'coupon_detail_refund'
        with ThreadPoolExecutor(1) as pool:
            f=pool.submit(admin,callback=f'promoView_coupon_{cid}',coupon_detail_gate='refund')
            try:
                deadline=time.monotonic()+10
                while not gate.with_suffix('.ready').exists() and time.monotonic()<deadline and not f.done():time.sleep(.02)
                assert gate.with_suffix('.ready').exists(),'coupon detail did not reach quota read'
                rr=run('discount_refund_fixture',operation=op)['events'][0][1]
                assert rr['status']=='refunded' and rr['retained']==0,rr
                assert sql(f"SELECT expire_count FROM discounts WHERE id={cid}")=='3'
                after_refund=business_snapshot()
            finally:gate.with_suffix('.go').write_text('go')
            during=f.result()
        assert rich_payload(during)==rich_payload(old_detail),(during,old_detail)
        assert business_snapshot()==after_refund
        fresh=admin(callback=f'promoView_coupon_{cid}')
        assert rich_payload(fresh)!=rich_payload(old_detail)
        assert not any(b.startswith('promoV_') for b in buttons(old_detail)+buttons(fresh))
        quota_heading=catalog_message('payment.coupons.quota_current')
        _,old_sections,_=read_preview(old_detail,'promoV_',reverse=False)
        _,new_sections,_=read_preview(fresh,'promoV_',reverse=False)
        assert message_field('remaining','2') in old_sections[quota_heading],old_sections
        assert message_field('remaining','3') in new_sections[quota_heading],new_sections
        assert business_snapshot()==after_refund
        cases.append('coupon_saved_detail_consistent_snapshot_across_actual_refund')
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='restored,restored'
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='2'
        rep=run('promotion_report',rule=rid)['events'][0][1]
        assert (rep['restored'],rep['refunded'],rep['net'],rep['unknown'])==(1,70,0,0),rep
        # Set the remaining count through the actual CAS editor so the last
        # slot test below still has precisely one reservation available.
        r=open_edit('campaign',rid);r=field(r,'remaining','1');r=save(r)
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='1',r
        assert sql(f"SELECT CONCAT(kind,':',amount,':',previous_remaining) FROM discount_allowance_adjustments WHERE discount_id={rid}")=='remaining_edit:1:2'
        cases.append('campaign_full_refund_restores_both_rules_and_remaining_edit')

        # Last slot: two actors see the quote but only one original holds it.
        a=draft(2001);b=draft(2002,'selectPlan7_1_one')
        assert a[3]==b[3]==80,(a,b)
        def issue(item,uid):
            return run('discount_issue_fixture',actor=uid,pay=item[1],hash=item[2])['events'][0]
        with ThreadPoolExecutor(2) as pool:
            results=[f.result() for f in [pool.submit(issue,a,2001),pool.submit(issue,b,2002)]]
        assert sum(x==['issue','issued'] for x in results)==1,results
        winner=a if results[0]==['issue','issued'] else b;uid=2001 if winner is a else 2002
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={rid} AND state='held'")=='1'
        pause=admin(callback=f'promoView_campaign_{rid}')
        admin(callback=next(x for x in buttons(pause) if x.startswith('promoState_pause_')))
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='0'
        assert issue(winner,uid)==['issue','issued']
        cases.append('campaign_last_slot_concurrent_hold_and_pause_preserves_issued')
        # Changing the group revision invalidates an old enable button,
        # even if the new definition happens to admit the same people.
        preview=admin(callback=f'promoView_campaign_{rid}')
        enable_cb=next(x for x in buttons(preview) if x.startswith('promoState_enable_'))
        r=open_edit('segment',sid);r=field(r,'title','Updated customers');save(r)
        admin(callback=enable_cb)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='0'
        r=admin(callback=f'promoView_campaign_{rid}');enable(r)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rid}")=='1'
        r=admin(callback=f'promoView_campaign_{rid}')
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoAsk_campaign_end_')))
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoState_end_')))
        assert sql(f"SELECT ended_at IS NOT NULL AND is_active=0 FROM discounts WHERE id={rid}")=='1'
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoAsk_campaign_archive_')))
        r=admin(callback=next(x for x in buttons(r) if x.startswith('promoState_archive_')))
        assert sql(f"SELECT archived_at IS NOT NULL FROM discounts WHERE id={rid}")=='1'
        # Archiving never destroys an already issued reservation.
        assert issue(winner,uid)==['issue','issued']
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={winner[1]}"))+3600
        assert run('discount_expire_fixture',pay=winner[1],clock=clock)['events'][0]==['expire',True]
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id=(SELECT checkout_operation_id FROM pays WHERE id={winner[1]}) AND discount_id={rid}")=='released'
        cases.append('campaign_segment_revision_resume_end_archive_and_original_expiry')

        # Expired, future, exhausted and higher-priority ineligible candidates
        # cannot suppress the next eligible one. Stable equal priority ID tie.
        config=rule_config(['standard'],volume={'kind':'fixed','value':1})
        campaign('future',config,priority=100,start='UNIX_TIMESTAMP()+3600')
        campaign('expired',config,priority=99,start='1',end='UNIX_TIMESTAMP()-1')
        campaign('exhausted',config,priority=98,remaining=0)
        campaign('other-target',rule_config(['standard'],scope={'plans':[999]},volume={'kind':'fixed','value':1}),priority=97)
        low=campaign('tie-first',config,priority=10)
        campaign('tie-second',rule_config(['standard'],volume={'kind':'fixed','value':2}),priority=10)
        r,pid,h,price=draft()
        assert policy(pid)['campaign']['id']==low and price==100 and policy(pid)['campaign']['volume']==3
        sql(f"UPDATE discounts SET is_active=0 WHERE id={low}")
        assert fund(h,expect_denied=True)==['denied','discount_quote_changed']
        cases.append('campaign_priority_schedule_capacity_scope_and_no_silent_reprice')
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        z=campaign('free-campaign',rule_config(['standard']),amount=100,remaining=1)
        r,pid,h,price=draft()
        assert price==0 and 'pw_'+h in buttons(r),r
        free_body=r['events'][-1][1]
        assert catalog_message('purchase.catalogue.detail_description',description='description') in free_body and purchase_prompt not in free_body,free_body
        assert catalog_message('payment.discounts.card_confirm') in free_body,free_body
        op=fund(h)[1]['operation']
        assert q(op)['price']==0 and sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
        assert sql(f"SELECT state FROM discount_redemptions WHERE service_operation_id={op} AND discount_id={z}")=='consumed'
        cases.append('campaign_full_saving_zero_money_commercial_order')
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        custom=campaign('custom-only',rule_config(['custom'],days={'kind':'fixed','value':2},volume={'kind':'fixed','value':3}),amount=20,kind='percent')
        sql("""UPDATE users SET discount_percent='{"normal":25}' WHERE userid=2002""")
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        r=run('catalogue',actor=2002,text='campaign12345')
        pid,h,price=latest(2002);assert price==49,(price,r)
        assert policy(pid)['campaign']['base']==61 and policy(pid)['campaign']['id']==custom
        op=fund(h,2002)[1]['operation']
        assert (q(op)['price'],q(op)['volume'],q(op)['days'],q(op)['variant'])==(49,5,5,'custom')
        assert draft()[3]==100
        cases.append('campaign_custom_agent_price_stage_and_route_exclusion')
        r=admin(callback='promoSearch_campaign')
        assert r['user']['step']=='promoEdit'
        r=admin(text='custom-only')
        found=[b for b in buttons(r) if b.startswith('promoO_campaign_')]
        assert len(found)==1 and found[0].startswith(f'promoO_campaign_{custom}_0_'),found
        detail=admin(callback=found[0])
        back=next(b for b in buttons(detail) if b.startswith('promoBack_'))
        report=admin(callback=f'promoReport_{custom}')
        detail=admin(callback=next(b for b in buttons(report) if b.startswith('promoRF_') and b.endswith('_list')))
        assert back in buttons(detail),detail
        r=admin(callback=back)
        found=[b for b in buttons(r) if b.startswith('promoO_campaign_')]
        assert len(found)==1 and found[0].startswith(f'promoO_campaign_{custom}_0_'),r
        admin(callback='promoSearch_campaign')
        r=admin(text='%')
        assert not any(b.startswith('promoO_campaign_') for b in buttons(r)),r
        r=admin(callback=back)
        assert not any(b.startswith('promoO_campaign_') for b in buttons(r)),r
        r=admin(callback='promoList_campaign_0')
        assert r['user']['step']=='none'
        cases.append('campaign_search_literal_term_and_current_editor')
        # F1: current commercial pricing, all first payment owners, no new
        # journal or remote merchant call for stale displayed prices.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        stale_rule=campaign('stale-base',rule_config(['standard','custom']),amount=20,kind='percent')
        before_keys=json.loads(sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'"))
        sql("UPDATE setting SET value='"+json.dumps(before_keys|{'zarinpal':'fixture-merchant'})+"' WHERE type='PAYMENT_KEYS'")
        state['zarinpal']='on'
        def save_state():sql("UPDATE setting SET value='"+json.dumps(state)+"' WHERE type='BOT_STATES'")
        save_state()
        def totals():
            return tuple(sql('SELECT COUNT(*) FROM '+table) for table in ('service_operations','wallet_entries','payment_attempts','discount_redemptions','service_effects'))
        for method in ('wallet','manual','hosted'):
            sql("UPDATE server_plans SET price=100 WHERE id=7")
            _,p,h,price=draft()
            assert price==80
            before=totals()
            sql("UPDATE server_plans SET price=200 WHERE id=7")
            if method=='wallet': assert fund(h,expect_denied=True)==['denied','discount_quote_changed']
            elif method=='manual': assert run('discount_issue_fixture',pay=p,hash=h)['events'][0]==['denied','discount_quote_changed']
            else:
                refused=run('browser_issue',pay=p,hash=h)
                assert refused['http']!=302 and not any(e[0]=='merchant' for e in refused['events']),refused
            assert totals()==before and sql(f"SELECT price FROM pays WHERE id={p}")=='80'
        sql("UPDATE server_plans SET price=100 WHERE id=7")
        sql("""UPDATE users SET discount_percent='{"normal":25}' WHERE userid=2002""")
        _,p,h,price=draft(2002,'selectPlan7_1_one')
        assert price==60
        before=totals()
        sql("""UPDATE users SET discount_percent='{"normal":35}' WHERE userid=2002""")
        assert fund(h,2002,expect_denied=True)==['denied','discount_quote_changed'] and totals()==before
        sql("""UPDATE users SET discount_percent='{"normal":25}',step='selectPlan7_1_much' WHERE userid=2002""")
        run('standard',actor=2002,text='3');p,h,price=latest(2002)
        assert price==180 and policy(p)['campaign']['base']==225
        before=totals()
        sql("UPDATE server_plans SET price=101 WHERE id=7")
        assert fund(h,2002,expect_denied=True)==['denied','discount_quote_changed'] and totals()==before
        sql("UPDATE server_plans SET price=100 WHERE id=7")
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        run('catalogue',actor=2002,text='campaign54321');p,h,price=latest(2002)
        assert price==49
        before=totals();state['gbPrice']=11;save_state()
        assert fund(h,2002,expect_denied=True)==['denied','discount_quote_changed'] and totals()==before
        state['gbPrice']=10;save_state()
        _,p,h,price=draft()
        assert run('discount_issue_fixture',pay=p,hash=h)['events'][0]==['issue','issued']
        op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={p}"));original=q(op)
        sql("UPDATE server_plans SET price=200 WHERE id=7")
        assert run('discount_issue_fixture',pay=p,hash=h)['events'][0]==['issue','issued'] and q(op)==original
        sql("UPDATE server_plans SET price=100 WHERE id=7")
        cases.append('promotion_first_admission_rechecks_standard_agency_bulk_custom_and_methods')

        # F2: count is derived from A, while B commits in another session.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('race-group','{\"kind\":\"users\",\"ids\":[2001,2002]}',REPEAT('b',32))")
        group=int(sql("SELECT id FROM customer_segments WHERE title='race-group'"))
        rr=campaign('race-preview',rule_config(['standard'],segments=[group],volume={'kind':'fixed','value':1}),active=0)
        old=admin(callback=f'promoView_campaign_{rr}',preview_segment_edit={'id':group,'definition':{'kind':'users','ids':[2002]}})
        assert 'مطابق شروط در این لحظه: 2' in preview_text(old),old
        enable(old)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rr}")=='0'
        fresh=admin(callback=f'promoView_campaign_{rr}')
        assert 'مطابق شروط در این لحظه: 1' in preview_text(fresh),fresh
        sql("UPDATE server_plans SET price=0 WHERE id=7")
        trial=admin(callback=f'promoView_campaign_{rr}')
        assert 'نمونه محاسباتی' in preview_text(trial) and 'نمونه پلن' not in preview_text(trial),trial
        sql("UPDATE server_plans SET price=100 WHERE id=7")
        enable(fresh)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rr}")=='1'
        # Ordinary changes in membership, unlike a definition edit, do not
        # invalidate an activation token for the same captured definition.
        sql(f"UPDATE discounts SET is_active=0 WHERE id={rr}")
        sql(f'''UPDATE customer_segments SET definition='{{"kind":"agent","value":true}}' WHERE id={group}''')
        dynamic=admin(callback=f'promoView_campaign_{rr}')
        assert 'مطابق شروط در این لحظه: 1' in preview_text(dynamic),dynamic
        sql("UPDATE users SET is_agent=0 WHERE userid=2002")
        enable(dynamic)
        assert sql(f"SELECT is_active FROM discounts WHERE id={rr}")=='1'
        sql("UPDATE users SET is_agent=1 WHERE userid=2002")
        cases.append('promotion_preview_revision_race_and_trial_only_fallback')

        # F5: distinguish overlapping actually matched groups from all
        # configured groups, and never recompute historical membership.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('overlap','{\"kind\":\"users\",\"ids\":[2001,2002]}',REPEAT('c',32))")
        other=int(sql("SELECT id FROM customer_segments WHERE title='overlap'"))
        sql(f'''UPDATE customer_segments SET definition='{{"kind":"agent","value":true}}' WHERE id={group}''')
        attrib=campaign('attribution',rule_config(['standard'],segments=[group,other]),amount=20,kind='percent',remaining=8,limit=3)
        for uid,mode in ((2001,'none'),(2002,'one')):
            _,p,h,price=draft(uid,'selectPlan7_1_'+mode)
            op=fund(h,uid)[1]['operation']
            evidence=q(op)['policy']['promotion_audience'][0]
            assert evidence['rule_id']==attrib and {x['id'] for x in evidence['segments']}==({other} if uid==2001 else {group,other})
            assert all(len(x['revision'])==64 for x in evidence['segments'])
        def report(**f):return run('promotion_report',rule=attrib,filter=f)['events'][0][1]
        assert report(audience=group)['funded']==1 and report(audience=other)['funded']==2
        assert report(audience=group,route='standard',server=2,plan=7,since=1)['unique']==1
        sql("UPDATE users SET is_agent=0 WHERE userid=2002")
        assert report(audience=group)['funded']==1 and report(audience=other)['funded']==2
        sql(f"""UPDATE customer_segments SET definition='{{"kind":"users","ids":[2001]}}' WHERE id={group}""")
        assert report(audience=group)['funded']==1 and report(audience=other)['funded']==2
        assert (report()['remaining'],report()['available'],report()['user_limit'],report()['audience_unknown'])==(6,6,3,0)
        view=admin(callback=f'promoReportFilter_{attrib}')
        view=report_click(view,'field_audience');view=report_click(view,'groups')
        view=report_click(view,f'pick_{group}')
        view=report_click(view,'field_route');view=report_click(view,'pick_standard')
        view=report_click(view,'field_server');view=report_click(view,'pick_2')
        view=report_click(view,'field_plan');view=report_click(view,'pick_7')
        view=report_click(view,'field_time');view=report_click(view,'days_7')
        view=report_click(view,'result')
        assert 'سقف مصرف هر کاربر: 3' in visible_body(view['events'][-1][1]) and 'سفارش تأمین‌وجه‌شده: 1' in visible_body(view['events'][-1][1]),view
        # Simulate pre-attribution immutable evidence ONLY in the fixture.
        sql(f"UPDATE service_operations SET quote_payload=JSON_REMOVE(quote_payload,'$.request.policy.promotion_audience'),quote_sha256=SHA2(JSON_REMOVE(quote_payload,'$.request.policy.promotion_audience'),256) WHERE id={op}")
        assert report(audience='unknown')['funded']==1 and report(audience=group)['funded']==0
        assert report()['audience_unknown']==1
        cases.append('promotion_original_audience_attribution_overlap_history_limits_and_actual_report')

        # F4: actual canonical cancellation, expiry and rejection, including
        # contradictory later evidence and the request-time recency boundary.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        actors=list(range(2010,2016))
        for uid in actors:
            sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,'sent')")
        drafts={uid:draft(uid)[1:] for uid in actors}
        def issue_actor(uid):
            p,h,_=drafts[uid]
            assert run('discount_issue_fixture',actor=uid,pay=p,hash=h)['events'][0]==['issue','issued']
        p,h,_=drafts[2010]
        assert run('expire_draft_fixture',pay=p,clock=int(sql(f"SELECT draft_expires_at FROM pays WHERE id={p}"))+1)['events'][0]==['expire',True]
        p,h,_=drafts[2011]
        assert run('cancel_draft_fixture',actor=2011,pay=p,hash=h)['events'][0]==['cancel',True]
        issue_actor(2012)
        p,h,_=drafts[2012]
        clock=int(sql(f"SELECT invoice_expires_at FROM payment_attempts WHERE pay_row_id={p}"))+3600
        assert run('discount_expire_fixture',pay=p,clock=clock)['events'][0]==['expire',True]
        issue_actor(2013)
        p,h,_=drafts[2013]
        assert run('discount_evidence_fixture',actor=2013,pay=p)['events'][0]==['admit',True]
        assert run('reject_original_fixture',pay=p,uid=2013,hash=h)['events'][0]==['reject','declined']
        issue_actor(2014)
        p,h,_=drafts[2015]
        assert fund(h,2015)[1]['status']=='funded'
        def cohort(**kw):return run('abandoned_audience',ids=actors,**kw)['events'][0][1]
        assert cohort()=={'set':[2010,2011,2012,2013],'individual':[2010,2011,2012,2013],'count':4},cohort()
        p,h,_=drafts[2012]
        sql(f"UPDATE payment_attempts SET evidence_state='uncertain' WHERE pay_row_id={p}")
        assert cohort()['set']==[2010,2011,2013]
        sql(f"UPDATE pays SET request_date=1 WHERE id={drafts[2010][0]}")
        assert cohort(days=1)['set']==[2011,2013]
        # Synthetic users explicitly consented; no installed users are opted in.
        sql("UPDATE users SET marketing_consent=1,marketing_revision=1,marketing_changed_at=UTC_TIMESTAMP(6) WHERE userid IN (2011,2013)")
        # The actual broadcast confirmation freezes the same shared set.
        definition=json.dumps(dict(kind='all',conditions=[dict(kind='users',ids=actors),dict(kind='abandoned_buy',days=1)]))
        sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('abandoned-cohort','"+definition+"',REPEAT('d',32))")
        segment=int(sql("SELECT id FROM customer_segments WHERE title='abandoned-cohort'"))
        snapshot=json.dumps(dict(kind='segment',id=segment,definition=json.loads(definition)))
        sql("INSERT INTO send_list(type,text,text_html,state,target_group,audience_snapshot) VALUES ('text','fixture','fixture',0,'segment','"+snapshot+"')")
        job=int(sql("SELECT MAX(id) FROM send_list"))
        preview=run('preview_broadcast_fixture',actor=9001,broadcast=job,callback=f'fixturePreview{job}')['events'][0][1]
        assert preview['count']==2,preview
        token=preview['token']
        assert run('freeze_abandoned_fixture',actor=9001,broadcast=job,token=token,callback=f'yesSend2All{job}_{token}')['events'][0]==['freeze','confirmed']
        assert sql(f"SELECT userid FROM broadcast_recipients WHERE broadcast_id={job} ORDER BY userid")=='2011\n2013'
        sql(f"UPDATE customer_segments SET definition='{{\"kind\":\"everyone\"}}' WHERE id={segment}")
        assert sql(f"SELECT userid FROM broadcast_recipients WHERE broadcast_id={job} ORDER BY userid")=='2011\n2013'
        cases.append('abandoned_purchase_original_terminal_nonfunding_and_shared_membership')



        # #281: actual terminal cancelled successor is a compact
        # in-place fact, not a removed invoice. Preserve the precise
        # stale-selector, audience and reporting contract under real routes.
        uid=2016
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,'sent')")
        _,older,oldhash,_=draft(uid)
        _,compact,h,_=draft(uid)
        mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={compact} AND purpose='selector' AND retired_reason IS NULL"))
        assert run('cancel_draft_fixture',actor=uid,pay=compact,hash=h)['events'][0]==['cancel',True]
        now=int(time.time())
        # Fixture-only historical clock and large redundant description.
        sql(f"UPDATE pays SET request_date={now-10*86400},updated_at=FROM_UNIXTIME({now-8*86400}),description=REPEAT('x',4000) WHERE id={compact}")
        cutoff=now-7*86400
        def compact_call(op='draft_retention_compact',pay=compact,**kw):
            return run(op,actor=uid,pay=pay,cutoff=cutoff,**kw)['events'][0][1]
        original=run('draft_retention_facts',actor=uid,pay=compact,older=older,clock=now)['events'][0][1]
        assert original['newer'] and not original['older_usable'] and original['abandoned'] and original['state']=='draft_closed',original
        dims='id,hash_id,user_id,type,server_id,plan_id,price,request_date,state,order_id,day,volume,agent_bought,agent_count,draft_expires_at,updated_at'
        old_dims=sql(f"SELECT {dims} FROM pays WHERE id={compact}")
        refs=sql(f"SELECT * FROM payment_message_refs WHERE pay_row_id={compact} ORDER BY id")
        old_payload=sql(f"SELECT description,provider_snapshot,addon_scope_snapshot,checkout_draft_context FROM pays WHERE id={compact}")
        preview=compact_call('draft_retention_preview')
        assert preview['eligible'] and preview['payload_bytes']>4000,preview
        assert not compact_call('draft_retention_preview',pay=older)['eligible']
        assert not compact_call('draft_retention_preview',pay=drafts[2012][0])['eligible']
        assert not compact_call('draft_retention_preview',pay=drafts[2013][0])['eligible']
        assert not compact_call('draft_retention_preview',pay=drafts[2015][0])['eligible']
        r=compact_call(rollback=True)
        assert r['compacted'] and r['payload_bytes']==preview['payload_bytes'],r
        assert sql(f"SELECT description,provider_snapshot,addon_scope_snapshot,checkout_draft_context FROM pays WHERE id={compact}")==old_payload
        with ThreadPoolExecutor(max_workers=2) as pool:
            parallel_results=[f.result() for f in [pool.submit(compact_call),pool.submit(compact_call)]]
        assert sum(r.get('compacted',False) for r in parallel_results)==1,parallel_results
        assert sql(f"SELECT {dims} FROM pays WHERE id={compact}")==old_dims
        assert sql(f"SELECT * FROM payment_message_refs WHERE pay_row_id={compact} ORDER BY id")==refs
        assert sql(f"SELECT checkout_draft_context FROM pays WHERE id={compact}")=='{"version":1,"retention":"closed_draft"}'
        assert compact_call('draft_retention_preview')=={'eligible':False,'payload_bytes':0}
        assert compact_call()=={'compacted':False,'payload_bytes':0}
        assert run('draft_retention_facts',actor=uid,pay=compact,older=older,clock=now)['events'][0][1]==original
        for callback in ['dc_'+h,'pm_b_'+h]:
            repeat=run('manual_checkout',actor=uid,callback=callback,message_id=mid)
            assert [e[0] for e in repeat['events']]==['alert'],repeat
        assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id IN ({older},{compact})")=='0'
        assert sql(f"SELECT COUNT(*) FROM wallet_entries WHERE userid={uid}")=='0'
        cases.append('draft_retention_preserves_terminal_successor_statistics_projection_and_atomic_replay')

        # Expanded #252: both rules use original purchased units. A coupon
        # replacement/removal cannot retain the preceding coupon's grant.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        both=campaign('combined-units-fixture',rule_config(['standard'],stack=True,
            volume=dict(kind='ratio',numerator=1,denominator=1),
            days=dict(kind='fixed',value=5)),amount=20,kind='percent')
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','gift-code','amount',10,0,4,-1),('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','gift-replace','amount',10,0,4,-1)")
        gift=int(sql("SELECT id FROM discounts WHERE hash_id='gift-code'"))
        replacement=int(sql("SELECT id FROM discounts WHERE hash_id='gift-replace'"))
        r=open_edit('coupon',gift)
        r=field(r,'stack','yes');r=field(r,'volume','50%');r=field(r,'days','+7')
        r=field(r,'money','0');r=save(r)
        assert sql(f"SELECT amount FROM discounts WHERE id={gift}")=='0',r
        cfg=rule_config(['standard'],stack=True,volume=dict(kind='fixed',value=3))
        sql(f"UPDATE discounts SET rule_config='{cfg}' WHERE id={replacement}")
        # Distinct customer avoids test fixture dependence on earlier drafts.
        uid=2020
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,'sent')")
        _,p,h,price=draft(uid)
        assert price==80
        run('discount',actor=uid,callback='dsc_'+h)
        applied=run('discount',actor=uid,text='gift-code')
        _,h,price=latest(uid)
        f=policy(p)['discounts'][0]
        assert (price,f['saving'],f['base_volume'],f['volume'],f['base_days'],f['days'])==(80,0,2,3,30,37),(applied,f)
        assert any('42' in e[1] and '5' in e[1] for e in applied['events'] if e[0]=='send'),applied
        assert sql(f"SELECT COUNT(*) FROM discount_redemptions WHERE discount_id={gift}")=='0'
        run('discount',actor=uid,callback='dsc_'+h)
        applied=run('discount',actor=uid,text='gift-replace')
        _,h,price=latest(uid)
        f=policy(p)['discounts'][0]
        assert (price,f['base_volume'],f['volume'],f['days'])==(70,2,5,30),applied
        removed=run('discount',actor=uid,callback='dsr_'+h)
        _,h,price=latest(uid)
        assert price==80 and 'discounts' not in policy(p),removed
        assert policy(p)['campaign']['volume']==4 and policy(p)['campaign']['days']==35
        run('discount',actor=uid,callback='dsc_'+h)
        run('discount',actor=uid,text='gift-code')
        _,h,_=latest(uid)
        r=fund(h,uid)[1]
        assert r['status']=='funded',r
        op=r['operation'];req=q(op)
        assert (req['price'],req['days'],req['volume'])==(80,42,5),req
        assert sql(f"SELECT GROUP_CONCAT(state ORDER BY discount_id) FROM discount_redemptions WHERE service_operation_id={op}")=='consumed,consumed'
        assert fund(h,uid)[1]['status']=='already_funded'
        rep=run('promotion_report',rule=gift)['events'][0][1]
        assert (rep['funded'],rep['saving'],rep['volume'],rep['days'],rep['unknown'])==(1,0,1,7,0),rep
        cases.append('coupon_unit_grants_independent_base_replace_remove_funding_and_report')

        # A valid zero-price commercial order remains eligible for an
        # explicitly compatible extra-unit coupon; no fake debit.
        sql(f"UPDATE discounts SET amount=100 WHERE id={both}")
        uid=2021
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,'sent')")
        r,p,h,price=draft(uid)
        assert price==0 and 'dsc_'+h in buttons(r),r
        run('discount',actor=uid,callback='dsc_'+h)
        applied=run('discount',actor=uid,text='gift-code')
        _,h,price=latest(uid)
        assert price==0 and policy(p)['discounts'][0]['saving']==0,applied
        wallet=sql(f"SELECT wallet FROM users WHERE userid={uid}")
        result=fund(h,uid)[1]
        assert result['status']=='funded',result
        op=result['operation'];req=q(op)
        assert (req['price'],req['days'],req['volume'])==(0,42,5),req
        assert sql(f"SELECT wallet FROM users WHERE userid={uid}")==wallet
        assert sql(f"SELECT debit_entry_id IS NULL FROM service_operations WHERE id={op}")=='1'
        cases.append('compatible_unit_coupon_on_zero_commercial_quote_no_debit')
        # Actual custom checkout and cancellation through the Telegram
        # adapter. The retired clicked selector never becomes Cron-owned
        # Home or a target of a replayed payment/cancel callback.
        sql("UPDATE discounts SET is_active=0 WHERE rule_mode='campaign'")
        for uid,opts,expected in [
            (2022,{},['edit','ack']),
            (2023,{'edit_result':None},['edit','alert']),
            (2024,{'edit_result':{'ok':False,'error_code':400,'description':'Bad Request: can not parse entities'}},['edit','markup','alert']),
            (2025,{'edit_result':{'ok':False,'error_code':400,'description':"Bad Request: message can't be edited"},'delete_result':None},['edit','send','delete','markup','ack']),
            (2026,{'edit_result':{'ok':False,'error_code':429,'description':'Too Many Requests','parameters':{'retry_after':10}}},['edit','alert']),
        ]:
            sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,is_agent,first_start,step) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,'sent','enterCustomPlanName7_1_2_3_none')")
            r=run('catalogue',actor=uid,text=f'cancel{uid}')
            p,h,price=latest(uid)
            assert 'dc_'+h in buttons(r),r
            mid=int(sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={p} AND purpose='selector' AND retired_reason IS NULL"))
            r=run('manual_checkout',actor=uid,callback='dc_'+h,message_id=mid,**opts)
            assert [e[0] for e in r['events']]==expected,(uid,r)
            assert sql(f"SELECT state FROM pays WHERE id={p}")=='expired'
            assert sql(f"SELECT CONCAT(purpose,':',retired_reason) FROM payment_message_refs WHERE pay_row_id={p} AND message_id={mid}")=='cancelled:cancelled'
            for callback in ['dc_'+h,'pm_b_'+h]:
                repeat=run('manual_checkout',actor=uid,callback=callback,message_id=mid)
                assert [e[0] for e in repeat['events']]==['alert'],repeat
                assert 'لغو شده' in repeat['events'][0][1],repeat
            repeat=run('discount',actor=uid,callback='dsc_'+h,message_id=mid)
            assert [e[0] for e in repeat['events']]==['alert'] and 'لغو شده' in repeat['events'][0][1],repeat
            assert sql(f"SELECT COUNT(*) FROM payment_attempts WHERE pay_row_id={p}")=='0'
            assert sql(f"SELECT checkout_operation_id IS NULL FROM pays WHERE id={p}")=='1'
            assert sql(f"SELECT wallet FROM users WHERE userid={uid}")=='1000000'
        cases.append('cancelled_custom_draft_exact_cleanup_unknown_ack_and_truthful_replay')

        # Real ad admission and ACK commands; only synthetic Telegram evidence.
        uid=2030
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,first_start,marketing_consent,marketing_revision,marketing_changed_at) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000','sent',1,1,UTC_TIMESTAMP(6))")
        definition=json.dumps({'kind':'users','ids':[uid]})
        sql("INSERT INTO customer_segments(title,definition,revision) VALUES ('ad fixture','"+definition+"',REPEAT('a',32))")
        seg=int(sql("SELECT MAX(id) FROM customer_segments"))
        sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','ad','ad','ad',0,'seg_{seg}','marketing')")
        job=int(sql("SELECT MAX(id) FROM send_list"))
        clock=int(time.time())-3
        tok='ab'*16
        assert run('ad_fixture_configure',broadcast=job,track=3600,attribute=60,clock=clock)['events'][0]==['configure','confirmed']
        sql(f"UPDATE send_list SET state=2 WHERE id={job}")
        assert run('ad_fixture_ack',broadcast=job,uid=uid,token=tok,clock=clock)['events'][0]==['ack',True]
        sql(f"UPDATE send_list SET state=3 WHERE id={job}")
        def touch(actor,token,mid,event,now):
            return run('ad_touch',actor=actor,token=token,message=mid,clock=event,now=now)['events'][0][1]
        def report():return run('ad_report',broadcast=job)['events'][0][1]
        assert not touch(2001,tok,900,clock+1,clock+1)
        assert not touch(uid,'cd'*16,900,clock+1,clock+1)
        assert not touch(uid,tok,900,clock-1,clock+1)
        now=int(time.time())
        assert touch(uid,tok,901,now,now)
        assert not touch(uid,tok,901,now,now+1)
        assert not touch(uid,tok,902,clock+3600,clock+3600)
        assert report()['unique_entry']==1 and report()['tracked_ack']==1
        _,pid,h,price=draft(uid)
        assert run('discount_issue_fixture',actor=uid,pay=pid,hash=h)['events'][0]==['issue','issued']
        op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pid}"))
        assert sql(f"SELECT broadcast_id FROM broadcast_ad_attributions WHERE service_operation_id={op}")==str(job)
        r=report()['conversion'];assert (r['admitted'],r['funded'],r['paid'])==(1,0,0),r
        assert run('discount_evidence_fixture',actor=uid,pay=pid)['events'][0]==['admit',True]
        cleanup=run('ad_cleanup',broadcast=job)['events'][0]
        assert cleanup[1]['tracked_entries']==1 and cleanup[2]['status']=='queued',cleanup
        assert sql(f"SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={job}")=='0'
        assert sql(f"SELECT COUNT(*) FROM bc_messages WHERE broadcast_id={job}")=='0'
        assert report()['unique_entry']==1 and report()['conversion']['admitted']==1
        # Even after both synthetic retention windows, an attributed
        # original must remain for real late settlement and refunds below.
        prior=report()
        r=run('ad_retention_slice',broadcast=job,cutoff=clock+3600+30*86400)['events'][0][1]
        assert r['scanned']==1 and r['removed']==0 and r['reason'] is None,r
        assert report()==prior
        # Keep the actual 60-second attribution window and original admitted
        # operation intact. Exercise independent admin routes while it elapses,
        # then settle the original receipt after the real deadline.
        late_funding_at=now+61


        # Telegram adapter: actual buttons, persisted config and stale revisions.
        sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Automated draft','fixture','fixture',0,'seg_{seg}','marketing')")
        j=int(sql('SELECT MAX(id) FROM send_list'))
        run('preview_broadcast_fixture',actor=9001,broadcast=j,callback=f'broadcastPreview_{j}')
        def auto(**kw):return run('automation_admin',actor=kw.pop('actor',9001),**kw)
        def cb(r,prefix):return next(b for b in buttons(r) if b.startswith(prefix))
        def discard_confirmation(r):
            ask=cb(r,'broadcastDraftDiscard_')
            ident=int(ask.split('_')[1])
            before=sql(f'SELECT * FROM send_list WHERE id={ident}')
            confirm=auto(callback=ask)
            assert sql(f'SELECT * FROM send_list WHERE id={ident}')==before
            return cb(confirm,'noDontSend2all')

        def approval(r,ident,action_label,summary,mid=773,method='sendMessage',actor=9001):
            # Check the actual reply to the exact original content ACK, not
            # a generic preview card or a source-only string assertion.
            replies=[e for e in r['events'] if e[0]=='ad_reply']
            assert len(replies)==1 and replies[0][1:3]==[actor,mid],r
            _,_,_,text,keys=replies[0]
            expected=catalog_message('admin_rich.broadcast_buttons')+': '+summary
            assert isinstance(text,dict) and expected in visible_body(text),r
            controls=[b for row in json.loads(keys)['inline_keyboard'] for b in row]
            token=run('automation_approval_fixture',actor=actor,broadcast=ident)['events'][0][1]
            assert controls==[
                {'text':catalog_message(action_label),'callback_data':f'broadcastAutoGo_{ident}_{token}'},
                {'text':catalog_message('legacy_buttons.back_button'),'callback_data':f'broadcastAutoDraft_{ident}'}],r
            transports=[e for e in r['events'] if e[0]=='ad_transport']
            assert len(transports)==1 and transports[0][1]==method and transports[0][2]['chat_id']==actor,r
            assert not any(x.startswith('yesSend2All') for x in buttons(r)),r
            return visible_body(text),transports[0][2],controls[0]['callback_data']

        def verify_scheduled_cta_modes(ident,action_label,staged=False):
            # All three authored modes, real CTA controls and real Back
            # callback, followed by the actual automated approval path.
            schedule=sql(f"SELECT automation_draft_config FROM send_list WHERE id={ident}")
            before_rule=sql(f"SELECT COALESCE(edit_automation_id,0) FROM send_list WHERE id={ident}")
            r=auto(callback=f'broadcastAutoDraft_{ident}')
            r=auto(callback=cb(r,'broadcastCtaOpen_'))
            prior_token=None
            for mode in ('default','none','custom'):
                if mode=='custom':
                    r=auto(callback=cb(r,'broadcastCtaChoose_'))
                    auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_subs')))
                    r=auto(text='Fixture custom')
                    summary=catalog_message('broadcast.cta.count_custom',count=1)
                else:
                    r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaMode_') and x.endswith('_'+mode)))
                    summary=catalog_message('broadcast.cta.count_default' if mode=='default' else 'broadcast.cta.none')
                if prior_token is not None:
                    auto(callback=prior_token)
                    assert sql(f"SELECT state FROM send_list WHERE id={ident}")=='0'
                revision=sql(f"SELECT draft_revision FROM send_list WHERE id={ident}")
                back=next(b for b in buttons(r) if b==f'broadcastAutoDraft_{ident}')
                returned=auto(callback=back,sent_ids=[769,770])
                assert not any(e[0] in ('ad_reply','ad_transport') for e in returned['events']),returned
                text=next(e[1] for e in reversed(returned['events']) if e[0] in ('send','edit'))
                assert summary in visible_body(text),returned
                assert not any(b.startswith(('yesSend2All','broadcastAutoGo_')) for b in buttons(returned)),returned
                if staged:
                    assert catalog_message('broadcast.auto.future_edit_note') in visible_body(text),returned
                    assert not any(b.startswith('broadcastPurpose_') for b in buttons(returned)),returned
                menu=auto(callback=cb(returned,'broadcastAutoSchedule_'))
                assert any(b.startswith('broadcastAutoMode_now_') for b in buttons(menu))== (not staged),menu
                actual=auto(callback=cb(menu,'broadcastAutoPreview_'),sent_ids=[773,774])
                text,payload,prior_token=approval(actual,ident,action_label,summary)
                layout=json.loads(payload['reply_markup'])['inline_keyboard']
                if mode=='default':
                    assert len(layout)==1 and layout[0][0]['url'].endswith('?start=buy'),payload
                elif mode=='none':
                    assert layout==[],payload
                else:
                    assert len(layout)==1 and layout[0][0]['text']=='Fixture custom' and layout[0][0]['url'].endswith('?start=mysubs'),payload
                assert sql(f"SELECT draft_revision FROM send_list WHERE id={ident}")==revision
                assert sql(f"SELECT automation_draft_config FROM send_list WHERE id={ident}")==schedule
                assert sql(f"SELECT COALESCE(edit_automation_id,0) FROM send_list WHERE id={ident}")==before_rule
                assert sql(f"SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={ident}")=='0'
                assert sql(f"SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={ident}")=='0'
                r=auto(callback=f'broadcastAutoDraft_{ident}')
                r=auto(callback=cb(r,'broadcastCtaOpen_'))
            # Restore inherited CTA so the existing end-to-end admission
            # and staged edit assertions retain their original fixtures.
            r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaMode_') and x.endswith('_default')))
            auto(callback=prior_token)
            assert sql(f"SELECT state FROM send_list WHERE id={ident}")=='0'
            r=auto(callback=f'broadcastAutoDraft_{ident}')
            return r

        r=auto(callback=f'broadcastPreview_{j}')
        assert cb(r,'yesSend2All') and cb(r,'broadcastAutoDraft_')
        assert cb(r,'broadcastAutoSchedule_') and cb(r,'broadcastAutoTracking_')
        assert not any(b.startswith(('broadcastAutoMode_','broadcastAutoTrack_')) for b in buttons(r))
        assert any(catalog_message('admin_rich.broadcast_mode')+': '+catalog_message('broadcast.auto.immediate') in visible_body(e[1]) and catalog_message('admin_rich.broadcast_buttons')+':' in visible_body(e[1]) for e in r['events'] if e[0] in ('send','edit')),r
        home=auto(callback=cb(r,'broadcastAutoDraft_'))
        assert cb(home,'broadcastDraftTitle_') and cb(home,'broadcastDraftContent_') and cb(home,'broadcastDraftAudience_')
        assert not any(b.startswith(('broadcastAutoMode_','broadcastAutoTrack_')) for b in buttons(home))
        r=auto(callback=cb(home,'broadcastAutoSchedule_'))
        assert not any(b.startswith('broadcastAutoTrack_') for b in buttons(r))
        mode=cb(r,'broadcastAutoMode_repeat_')
        assert not buttons(auto(actor=2003,callback=mode))
        assert not buttons(auto(callback=mode,unproven_button=True))
        r=auto(callback=mode)
        saved=json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))
        assert saved['period_seconds']==86400 and saved['start_at']==0,saved
        r=auto(callback=cb(r,'broadcastAutoMode_now_'))
        assert sql(f"SELECT automation_draft_config IS NULL FROM send_list WHERE id={j}")=='1'
        r=auto(callback=cb(r,'broadcastAutoMode_repeat_'))
        mode=cb(r,'broadcastAutoMode_repeat_')
        saved=json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))

        assert not any(b.startswith('broadcastAutoPreview_') for b in buttons(r))
        opened=auto(callback=cb(r,'broadcastAutoInput_date_'),message_id=720)
        assert opened['events'][-1][0]=='edit' and opened['events'][-1][4]==720,opened
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='720'
        r=auto(text='2026-02-30 19:00',message_id=721)
        assert any(e[0]=='edit' and e[4]==720 for e in r['events']),r
        assert json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))==saved,r
        r=auto(text='۲۰۳۰-۰۱-۰۱ ۱۸:۳۰',message_id=722)
        assert any(e[0]=='edit' and e[4]==720 for e in r['events']),r
        assert not any(e[0]=='delete' for e in r['events']),r
        saved=json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))
        assert saved['start_at']>0
        assert cb(r,'broadcastAutoPreview_')
        auto(callback=mode) # stale old revision
        assert json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))==saved
        r=auto(callback=f'broadcastAutoSchedule_{j}')
        # Target-specific edit failure may yield a new ACKed prompt. Reuse
        # its exact ID, not the original or the operator's authored input.
        opened=auto(callback=cb(r,'broadcastAutoInput_period_'),message_id=723,sent_id=724,
            edit_result=dict(ok=False,error_code=400,description="Bad Request: message to edit not found"))
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='724',opened
        r=auto(text='۱۲۰',message_id=725)
        assert any(e[0]=='edit' and e[4]==724 for e in r['events']),r
        assert json.loads(sql(f"SELECT automation_draft_config FROM send_list WHERE id={j}"))['period_seconds']==7200
        cases.append('actual_inline_broadcast_prompt_generation_reuse_and_replacement_ack')

        # The actual request lease covers transition, Telegram projection,
        # binding and retirement without keeping a row transaction open.
        period_action=cb(r,'broadcastAutoInput_period_')
        date_action=cb(r,'broadcastAutoInput_date_')
        def wait_projection(key,suffix,future):
            deadline=time.monotonic()+8
            while not (w/f'projection_{key}.{suffix}').exists():
                assert not future.done(),future.result()
                assert time.monotonic()<deadline,(key,suffix)
                time.sleep(.02)
        def prompt_state():
            step,temp=sql("SELECT step,COALESCE(temp,'NULL') FROM users WHERE userid=9001").split('\t')
            return step,temp
        def race_projection(label,old_action,new_op,**new_args):
            old_event=next(events);new_event=next(events)
            mid=740
            with ThreadPoolExecutor(2) as pool:
                old=pool.submit(auto,callback=old_action,message_id=mid,update_id=old_event,
                    projection_gate=label+'_old')
                wait_projection(label+'_old','ready',old)
                assert prompt_state()[0]==old_action
                new=pool.submit(run,new_op,actor=9001,update_id=new_event,
                    projection_wait=label+'_new',**new_args)
                wait_projection(label+'_new','waiting',new)
                assert not new.done() and prompt_state()[0]==old_action
                (w/f'projection_{label}_old.go').touch()
                first=old.result(timeout=15);second=new.result(timeout=15)
            assert [e[4] for e in first['events'] if e[0]=='edit']==[mid],first
            return old_event,second
        def replay(action,event,mid=740):
            return run('bound_prompt_replay',actor=9001,callback=action,message_id=mid,
                old_prompt=dict(step=action,event=event,message=mid))
        old_event,new=race_projection('newer_editor',date_action,'automation_admin',
            callback=period_action,message_id=740)
        assert prompt_state()[0]==period_action and prompt_state()[1].endswith(':740')
        assert [e[4] for e in new['events'] if e[0]=='edit']==[740],new
        assert replay(date_action,old_event)['events']==[['bound_replay',None]]
        stale=auto(callback=date_action,message_id=740,update_id=old_event)
        assert not stale['events'] and prompt_state()[0]==period_action,stale
        cases.append('bound_prompt_serialized_newer_editor_and_stale_projection')

        old_event,back=race_projection('back',date_action,'automation_admin',
            callback=f'broadcastAutoDraft_{j}',message_id=740)
        assert prompt_state()[0]=='none' and any(e[0]=='edit' and e[4]==740 for e in back['events']),back
        assert replay(date_action,old_event)['events']==[['bound_replay',None]]
        old_event,home=race_projection('home',date_action,'shortcut',callback='mainMenu',message_id=740)
        assert prompt_state()[0]=='none' and any(e[0]=='send' for e in home['events']),home
        assert replay(date_action,old_event)['events']==[['bound_replay',None]]
        old_event,cancel=race_projection('cancel',date_action,'cancel_idle',
            text=catalog_message('legacy_buttons.cancel'),message_id=741)
        assert prompt_state()[0]=='none' and any(e[0]=='send' for e in cancel['events']),cancel
        assert replay(date_action,old_event)['events']==[['bound_replay',None]]
        cases.append('bound_prompt_serialized_back_home_cancel_and_stale_publication')

        # The newer /start initially sees idle and owns no lease. An older
        # opener commits its generation and pauses at the real transport.
        # Registration now adopts that generation.
        def race_late_adoption(label,actor,**old_args):
            old_event=next(events);new_event=next(events);mid=748
            early=label+'_bootstrap';opening=label+'_old';late=label+'_new'
            assert sql(f"SELECT step FROM users WHERE userid={actor}")=='none'
            args=dict(text='/start')
            with ThreadPoolExecutor(3) as pool:
                consumer=pool.submit(run,'shortcut',actor=actor,update_id=new_event,
                    projection_bootstrap_gate=early,projection_wait=late,
                    projection_assert_lease=True,projection_after=opening,**args)
                try:
                    wait_projection(early,'ready',consumer)
                    opener=pool.submit(auto,actor=actor,callback=date_action,message_id=mid,
                        update_id=old_event,projection_gate=opening,**old_args)
                    wait_projection(opening,'ready',opener)
                    assert sql(f"SELECT CONCAT(step,':',SUBSTRING_INDEX(temp,':',-1)) FROM users WHERE userid={actor}")==date_action+':748'
                    (w/f'projection_{early}.go').touch()
                    wait_projection(late,'waiting',consumer)
                    assert not consumer.done()
                    assert sql(f"SELECT step FROM users WHERE userid={actor}")==date_action
                    other=9002 if actor==9001 else 9001
                    independent=pool.submit(run,'shortcut',actor=other,text='/start')
                    assert any(e[0]=='send' for e in independent.result(timeout=8)['events'])
                    assert not opener.done() and not consumer.done()
                finally:
                    (w/f'projection_{early}.go').touch()
                    (w/f'projection_{opening}.go').touch()
                first=opener.result(timeout=15);second=consumer.result(timeout=15)
            assert [e[0] for e in first['events']]==['edit'],first
            assert first['events'][0][4]==mid,first
            assert sql(f"SELECT CONCAT(step,':',COALESCE(temp,'NULL')) FROM users WHERE userid={actor}")=='none:NULL'
            assert [e for e in second['events'] if e[0]=='markup']==[['markup',mid,'{"inline_keyboard":[]}']],second
            assert [e[0] for e in second['events']]==['markup','send'],second
            assert not any(e[0] in ('edit','delete') for e in second['events']),second
            assert any(e[0]=='send' and catalog_message('legacy_messages.operation_canceled') in e[1] for e in second['events']),second
            return second

        race_late_adoption('start_late',9001)
        # An already-admitted active editor also passes through registration.
        # The fixture rejects a second GET_LOCK on the same request/session.
        auto(callback=date_action,message_id=749)
        reentrant=run('shortcut',actor=9001,text='/start',projection_assert_lease=True)
        assert [e[0] for e in reentrant['events']]==['markup','send'],reentrant
        assert reentrant['events'][0][1]==749 and prompt_state()==('none','NULL'),reentrant
        cases.append('bound_prompt_late_start_registration_and_reentrant_admission')

        # Force a zero-row conditional binding after a real replacement ACK.
        missing=dict(ok=False,error_code=400,description='Bad Request: message to edit not found')
        auto(callback=date_action,message_id=742)
        fault_event=next(events)+100
        fault_temp=f'{fault_event}:{int(time.time())}:745'
        lost=auto(callback=period_action,message_id=743,sent_id=744,edit_result=missing,
            record_delete=True,projection_binding_fault=dict(step=date_action,temp=fault_temp))
        assert prompt_state()==(date_action,fault_temp),lost
        assert [e[0] for e in lost['events']]==['edit','send'],lost
        recovered=auto(callback=period_action,message_id=746,sent_id=747,edit_result=missing,
            record_delete=True,projection_expect_bound=747,update_id=fault_event+1)
        assert prompt_state()[0]==period_action and prompt_state()[1].endswith(':747'),recovered
        assert [e for e in recovered['events'] if e[0]=='bound_before_delete']==[['bound_before_delete',747]],recovered
        assert [e for e in recovered['events'] if e[0]=='delete']==[['delete',746,9001]],recovered
        assert [e for e in recovered['events'] if e[0]=='markup']==[['markup',745,'{"inline_keyboard":[]}']],recovered
        cases.append('bound_prompt_lost_binding_and_exact_previous_retirement')

        while next(events)<=fault_event+1: pass
        unknown=auto(callback=date_action,message_id=747,edit_result=None,record_delete=True)
        assert [e[0] for e in unknown['events']]==['edit'],unknown
        assert prompt_state()[0]==date_action and prompt_state()[1].endswith(':747')
        unknown=auto(callback=period_action,message_id=747,edit_result=missing,send_result=None,record_delete=True)
        assert [e[0] for e in unknown['events']]==['edit','send'],unknown
        assert prompt_state()[0]==period_action and prompt_state()[1].endswith(':747')
        r=auto(callback=f'broadcastAutoDraft_{j}',message_id=747)
        assert prompt_state()[0]=='none'
        cases.append('bound_prompt_unknown_edit_send_no_duplicate_or_retirement')
        r=auto(callback=cb(r,'broadcastAutoTracking_'))
        assert not any(b.startswith('broadcastAutoMode_') for b in buttons(r))
        r=auto(callback=cb(r,'broadcastAutoTrack_on_'))
        assert not any(b.startswith('broadcastAutoMode_') for b in buttons(r))
        assert sql(f"SELECT CONCAT(tracking_seconds,':',attribution_seconds) FROM send_list WHERE id={j}")=='604800:604800'
        r=verify_scheduled_cta_modes(j,'broadcast.auto.register_schedule')
        r=auto(callback=cb(r,'broadcastAutoPreview_'));old_go=cb(r,'broadcastAutoGo_')
        r=auto(callback=f'broadcastAutoTracking_{j}')
        r=auto(callback=cb(r,'broadcastAutoTrack_off_'))
        auto(callback=old_go)
        assert sql(f"SELECT COUNT(*) FROM broadcast_automations WHERE template_job_id={j}")=='0'
        r=auto(callback=f'broadcastAutoDraft_{j}')
        r=auto(callback=cb(r,'broadcastAutoPreview_'))
        go=cb(r,'broadcastAutoGo_');r=auto(callback=go)
        rule=int(sql(f"SELECT id FROM broadcast_automations WHERE template_job_id={j}"))
        assert sql(f"SELECT state FROM send_list WHERE id={j}")=='5'
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='active'
        # This rule still has the selected segment at this point; later
        # coverage changes it to all customers intentionally.
        dep=admin(callback=f'promoO_segment_{seg}_0_n')
        dep=admin(callback=f'promoDep_{seg}_0')
        rule_action=f'promoDO_{seg}_0_automation_{rule}'
        assert rule_action in buttons(dep),dep
        r=admin(callback=rule_action)
        back=cb(r,'promoDepReturn_')
        r=admin(callback=back)
        assert rule_action in buttons(r),r
        r=admin(callback=f'promoView_segment_{seg}')
        assert any(x.startswith('promoBack_') for x in buttons(r)),r
        r=admin(callback='promoHome')
        r=auto(callback=f'broadcastAutoRule_{rule}')
        cases.append('automation_dependency_return_to_exact_group')
        auto(callback=go)
        assert sql(f"SELECT COUNT(*) FROM broadcast_automations WHERE template_job_id={j}")=='1'
        r=auto(callback=cb(r,'broadcastAutoPause_'))
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='paused'
        r=auto(callback=cb(r,'broadcastAutoReview_'),sent_ids=[761,762]);resume=cb(r,'broadcastAutoResume_')
        assert any(e[0]=='ad_reply' and e[1:3]==[9001,761] and resume in e[4] for e in r['events']),r
        # Material group edit invalidates the reapproval; same rule can recover.
        sql(f"UPDATE customer_segments SET revision=REPEAT('d',32) WHERE id={seg}")
        auto(callback=resume)
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='paused'
        r=auto(callback=f'broadcastAutoReview_{rule}');r=auto(callback=cb(r,'broadcastAutoResume_'))
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='active'
        assert sql(f"SELECT COUNT(*) FROM send_list WHERE automation_id={rule}")=='0'
        assert run('automation_slice',clock=int(saved['start_at']))['events'][0]==['slice',True]
        occurrence=int(sql(f"SELECT id FROM send_list WHERE automation_id={rule}"))
        r=auto(callback=f'broadcastAdReport_{occurrence}_r{rule}')
        r=auto(callback=cb(r,'broadcastAutoStopAsk_'))
        assert sql(f"SELECT state FROM send_list WHERE id={occurrence}")=='1'
        stop=cb(r,'broadcastAutoStop_')
        r=auto(callback=stop)
        assert sql(f"SELECT state FROM send_list WHERE id={occurrence}")=='4'
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='active'
        auto(callback=stop)
        assert sql(f"SELECT state FROM send_list WHERE id={occurrence}")=='4'
        cases.append('actual_stop_current_dispatch_preserves_automation_rule')
        # Staged edit retains stable rule identity, occurrence and recipient
        # evidence. A new preview must use exactly the displayed revision.
        r=auto(callback=f'broadcastAutoRule_{rule}')
        padding=[]
        for i in range(21):
            name='Same long dependency title '+('x'*100)+str(i)
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose,audience_snapshot) SELECT 'text','{name}','fixture','fixture',0,target_group,'marketing',audience_snapshot FROM send_list WHERE id={j}")
            padding.append(int(sql('SELECT MAX(id) FROM send_list')))
        edit=cb(r,'broadcastAutoEdit_');r=auto(callback=edit)
        stage=int(sql(f"SELECT id FROM send_list WHERE edit_automation_id={rule}"))
        assert stage!=j and sql(f"SELECT text FROM send_list WHERE id={j}")=='fixture'
        assert f'broadcastAutoRule_{rule}' in buttons(r)
        dep=admin(callback=f'promoO_segment_{seg}_0_n')
        dep=admin(callback=f'promoDep_{seg}_0')
        dep_labels=[b['text'] for e in dep['events'] if e[0] in ('send','edit') and e[2]
            for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row
            if b['callback_data'].startswith(f'promoDO_{seg}_0_broadcast_draft_')]
        assert len(dep_labels)>1 and len(dep_labels)==len(set(dep_labels)),dep_labels
        assert all(x.startswith('#') for x in dep_labels),dep_labels
        page=1
        dep=admin(callback=f'promoDep_{seg}_{page}')
        target=f'promoDO_{seg}_{page}_broadcast_draft_{stage}'
        assert target in buttons(dep),dep
        r=admin(callback=target);back=cb(r,'promoDepReturn_')
        original_title=sql(f"SELECT title FROM send_list WHERE id={stage}")
        r=auto(callback=cb(r,'broadcastDraftTitle_'));r=auto(text=original_title)
        assert back in buttons(r) and f'broadcastAutoRule_{rule}' not in buttons(r),r
        r=admin(callback=back)
        assert target in buttons(r) and f'promoDep_{seg}_0' in buttons(r),r
        r=admin(callback=f'promoView_segment_{seg}')
        assert any(x.startswith('promoBack_') for x in buttons(r)),r
        r=admin(callback='promoHome')
        sql("DELETE FROM send_list WHERE id IN ("+','.join(map(str,padding))+") AND state=0")
        r=auto(callback=f'broadcastAutoDraft_{stage}')
        assert f'broadcastAutoRule_{rule}' in buttons(r) and not any(b.startswith('promoDepReturn_') for b in buttons(r)),r
        cases.append('staged_automation_dependency_back_nonfirst_page_and_normal_rule_fallback')
        old=cb(r,'broadcastDraftContent_')
        auto(callback=old)
        r=auto(text='Revised advertising content')
        assert sql(f"SELECT text FROM send_list WHERE id={stage}")=='Revised advertising content'
        assert sql(f"SELECT text FROM send_list WHERE id={j}")=='fixture'
        r=auto(callback=f'broadcastAutoDraft_{stage}')
        auto(callback=old)
        assert not sql("SELECT step FROM users WHERE userid=9001").startswith('s2a_msg_')
        r=auto(callback=cb(r,'broadcastDraftAudience_'))
        r=auto(callback=next(b for b in buttons(r) if b.startswith('broadcastDraftG_') and b.endswith('_all')))
        original_rule=sql(f"SELECT * FROM broadcast_automations WHERE id={rule}")
        original_template=sql(f"SELECT * FROM send_list WHERE id={j}")
        original_occurrence=sql(f"SELECT * FROM send_list WHERE id={occurrence}")
        r=verify_scheduled_cta_modes(stage,'broadcast.auto.apply_future',staged=True)
        assert sql(f"SELECT * FROM broadcast_automations WHERE id={rule}")==original_rule
        assert sql(f"SELECT * FROM send_list WHERE id={j}")==original_template
        assert sql(f"SELECT * FROM send_list WHERE id={occurrence}")==original_occurrence
        r=auto(callback=cb(r,'broadcastAutoPreview_'))
        first=cb(r,'broadcastAutoGo_')
        assert any(e[0]=='ad_transport' and e[1]=='sendMessage' and e[2]['text']=='Revised advertising content' and e[2]['chat_id']==9001 and json.loads(e[2]['reply_markup'])['inline_keyboard'][0][0]['url'].endswith('?start=buy') for e in r['events']),r
        r=auto(callback=f'broadcastAutoTracking_{stage}')
        auto(callback=cb(r,'broadcastAutoTrack_on_'))
        auto(callback=first)
        assert sql(f"SELECT text FROM send_list WHERE id={j}")=='fixture'
        # Another authorized administrator previews the already saved draft.
        # A second connection commits a tracking change between route read and
        # authoritative capture; the displayed windows and token must match.
        sql("UPDATE users SET isAdmin=1 WHERE userid=9002")
        r=auto(actor=9002,callback=f'broadcastAutoPreview_{stage}',preview_tracking_edit=dict(id=stage,track=7200,attribute=10800))
        go2=cb(r,'broadcastAutoGo_')
        assert any(e[0]=='ad_transport' and e[2]['chat_id']==9002 and e[2].get('text')=='Revised advertising content' for e in r['events']),r
        assert sql(f"SELECT CONCAT(tracking_seconds,':',attribution_seconds) FROM send_list WHERE id={stage}")=='7200:10800'
        assert any(e[0]=='ad_reply' and '120 دقیقه' in visible_body(e[3]) and '180 دقیقه' in visible_body(e[3]) and go2 in e[4] for e in r['events']),r
        auto(callback=go2)
        assert sql(f"SELECT text FROM send_list WHERE id={j}")=='fixture'
        r=auto(actor=9002,callback=go2)
        assert sql(f"SELECT text FROM send_list WHERE id={j}")=='Revised advertising content',r
        assert sql(f"SELECT COUNT(*) FROM broadcast_automations WHERE id={rule} AND template_job_id={j}")=='1'
        assert sql(f"SELECT text FROM send_list WHERE id={occurrence}")=='fixture'
        assert sql(f"SELECT state FROM send_list WHERE id={occurrence}")=='4'
        assert sql(f"SELECT COUNT(*) FROM send_list WHERE edit_automation_id={rule}")=='0'
        assert sql(f"SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={stage}")=='0'
        auto(actor=9002,callback=go2)
        assert sql(f"SELECT COUNT(*) FROM broadcast_automations WHERE id={rule}")=='1'
        cases.append('actual_staged_future_edit_and_concurrent_preview_keeps_admitted_occurrence')

        # Initial menu, group picker, title and content share one exact
        # transient card. Back abandons only the editor, never a saved draft.
        before=sql("SELECT COUNT(*) FROM send_list")
        def entry(callback,mid=840,**kw):
            return auto(callback=callback,message_id=mid,ad_full_route=True,**kw)
        def exact_edit(r,mid):
            assert len(r['events'])==1 and r['events'][0][0]=='edit' and r['events'][0][4]==mid,r
        # Marketing entry and direct administration entry have distinct
        # return locations, including after an inline input is abandoned.
        r=entry('broadcastRootMarketing');exact_edit(r,840)
        assert 'promoHome' in buttons(r) and 'managePanel' not in buttons(r)
        r=entry('broadcastStart');exact_edit(r,840)
        assert 'broadcastRootMarketing' in buttons(r)
        r=entry('chooseSendGroup_all');exact_edit(r,840)
        origin=json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        assert origin['broadcast_origin']=={'kind':'marketing'} and origin['prompt']==840,origin
        r=entry('broadcastStart');exact_edit(r,840)
        assert 'broadcastRootMarketing' in buttons(r)
        r=entry('broadcastRootMarketing');exact_edit(r,840)
        assert 'promoHome' in buttons(r)
        r=admin(callback='promoHome')
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        cases.append('marketing_broadcast_entry_preserves_root_through_input')
        r=entry('message2All');exact_edit(r,840)
        assert 'managePanel' in buttons(r)
        # A dedicated open draft names the group. This test does not
        # admit a send or change recipients.
        sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Dependency navigation fixture','fixture','fixture',0,'seg_{seg}','marketing')")
        ident=int(sql("SELECT MAX(id) FROM send_list"))
        run('preview_broadcast_fixture',actor=9001,broadcast=ident)
        before=sql("SELECT COUNT(*) FROM send_list")
        dep=admin(callback=f'promoO_segment_{seg}_0_n')
        dep=admin(callback=f'promoDep_{seg}_0')
        dep_action=f'promoDO_{seg}_0_broadcast_draft_{ident}'
        assert dep_action in buttons(dep),dep
        r=admin(callback=dep_action)
        back=cb(r,'promoDepReturn_')
        r=auto(callback=cb(r,'broadcastDraftTitle_'))
        r=auto(text='Contextual draft fixture')
        assert back in buttons(r),r
        assert sql(f"SELECT title FROM send_list WHERE id={ident}")=='Contextual draft fixture'
        r=admin(callback=back)
        assert dep_action in buttons(r),r
        r=admin(callback=f'promoView_segment_{seg}')
        assert any(x.startswith('promoBack_') for x in buttons(r)),r
        cases.append('broadcast_dependency_back_after_title_edit')
        # Distinct same-name groups and two names that truncate to the
        # same visible suffix. Verify actual callback/selection identity.
        duplicate_ids=[]
        for title in ['QA duplicate group','QA duplicate group','L'*100+' A','L'*100+' B']:
            sql(f"INSERT INTO customer_segments(title,definition,revision) SELECT '{title}',definition,REPEAT('b',32) FROM customer_segments WHERE id={seg}")
            duplicate_ids.append(int(sql('SELECT MAX(id) FROM customer_segments')))
        def callback_labels(result):
            return {b['callback_data']:b['text'] for e in result['events'] if e[0] in ('send','edit') and e[2]
                for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b}
        r=entry('message2All');exact_edit(r,840);r=entry('broadcastSegments_0');exact_edit(r,840)
        labels=callback_labels(r)
        for gid in duplicate_ids:
            assert labels[f'chooseSendGroup_seg_{gid}'].startswith(f'#{gid} — '),labels
        assert len({labels[f'chooseSendGroup_seg_{gid}'] for gid in duplicate_ids})==4
        target=duplicate_ids[1]
        r=entry(f'chooseSendGroup_seg_{target}');exact_edit(r,840)
        r=auto(text='QA named reference fixture',ad_full_route=True,message_id=841)
        created=int(sql('SELECT MAX(id) FROM send_list'))
        assert sql(f"SELECT target_group FROM send_list WHERE id={created}")=='segment',r
        assert sql(f"SELECT JSON_VALUE(audience_snapshot,'$.id') FROM send_list WHERE id={created}")==str(target),r
        r=auto(text='QA named reference content',ad_full_route=True,message_id=842)
        assert sql(f"SELECT JSON_VALUE(audience_snapshot,'$.id') FROM send_list WHERE id={created}")==str(target)
        r=auto(callback=f'broadcastAutoDraft_{created}');r=auto(callback=cb(r,'broadcastDraftAudience_'))
        labels=callback_labels(r)
        for gid in duplicate_ids:
            key=next(x for x in labels if x.startswith('broadcastDraftG_') and x.endswith(f'_seg_{gid}'))
            assert labels[key].startswith(('✅ ' if gid==target else '')+f'#{gid} — '),labels
        key=next(x for x in labels if x.startswith('broadcastDraftG_') and x.endswith(f'_seg_{duplicate_ids[0]}'))
        r=auto(callback=key)
        assert sql(f"SELECT JSON_VALUE(audience_snapshot,'$.id') FROM send_list WHERE id={created}")==str(duplicate_ids[0])
        assert sql(f"SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={created}")=='0'
        auto(callback=discard_confirmation(r))
        r=entry('broadcastMarketingGroups_0');exact_edit(r,840)
        labels=callback_labels(r)
        assert all(labels[f'broadcastMarketingPreview_{gid}'].startswith(f'#{gid} — ') for gid in duplicate_ids),labels
        r=entry(f'broadcastMarketingPreview_{duplicate_ids[0]}');exact_edit(r,840)
        assert f'#{duplicate_ids[0]} — QA duplicate group' in visible_body(r['events'][0][1]),r
        sql("DELETE FROM customer_segments WHERE id IN ("+','.join(map(str,duplicate_ids))+")")
        cases.append('named_group_reference_identity_creation_edit_preference_no_dispatch')
        # Confirmed discard retains the minimal replay identity; subsequent
        # no-new-draft checks use the resulting current row baseline.
        before=sql("SELECT COUNT(*) FROM send_list")
        r=entry('message2All');exact_edit(r,840)
        r=entry(cb(r,'broadcastStart'));exact_edit(r,840)
        assert 'message2All' in buttons(r)
        r=entry('broadcastSegments_0');exact_edit(r,840)
        group=next(x for x in buttons(r) if x.startswith('chooseSendGroup_seg_'))
        r=entry(group);exact_edit(r,840)
        assert 'broadcastSegments_0' in buttons(r)
        r=entry('broadcastSegments_0');exact_edit(r,840)
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        r=entry('broadcastStart');exact_edit(r,840)
        r=entry('chooseSendGroup_all');exact_edit(r,840)
        assert 'broadcastStart' in buttons(r)
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='840'
        r=auto(text='آ'*256,ad_full_route=True,message_id=841)
        exact_edit(r,840)
        assert catalog_message('broadcast.routes.broadcast_start.message.adb061a104').strip() in r['events'][0][1]
        r=auto(text='آ'*256,ad_full_route=True,message_id=841,sent_id=842,record_delete=True,
            edit_result=dict(ok=False,error_code=400,description='Bad Request: message to edit not found'))
        assert [e[0] for e in r['events']]==['edit','send','delete'],r
        assert r['events'][0][4]==840 and r['events'][-1][1]==840,r
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='842'
        r=entry('broadcastStart',842);exact_edit(r,842)
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        assert sql("SELECT COUNT(*) FROM send_list")==before
        # A callback with unavailable original markup still permits navigation,
        # but must not edit or delete an unproven source message.
        r=entry('chooseSendGroup_all',842,unproven_button=True,sent_id=843)
        assert [e[0] for e in r['events']]==['send'],r
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='843'
        r=auto(text='Resumable draft',ad_full_route=True)
        exact_edit(r,843)
        d=int(sql("SELECT id FROM send_list WHERE title='Resumable draft'"))
        assert sql(f"SELECT type FROM send_list WHERE id={d}")=='draft'
        assert sql("SELECT SUBSTRING_INDEX(temp,':',-1) FROM users WHERE userid=9001")=='843'
        assert f'broadcastAutoDraft_{d}' in buttons(r)
        r=entry(f'broadcastAutoDraft_{d}',843);exact_edit(r,843)
        assert sql("SELECT step FROM users WHERE userid=9001")=='none'
        assert sql(f"SELECT type FROM send_list WHERE id={d}")=='draft'
        assert f'broadcastAutoDraft_{d}' in buttons(auto(callback='broadcastAutoDrafts_0'))
        r=auto(callback=f'broadcastAutoDraft_{d}')
        auto(callback=cb(r,'broadcastDraftTitle_'))
        r=auto(text='Revised draft title')
        assert sql(f"SELECT title FROM send_list WHERE id={d}")=='Revised draft title'
        auto(callback=cb(r,'broadcastDraftContent_'))
        r=auto(text='Exact caption',ad_message=dict(photo=[dict(file_id='synthetic-photo')],caption='Exact caption'))
        approve=cb(r,'yesSend2All')
        discard=discard_confirmation(r)
        assert any(e[0]=='ad_transport' and e[1]=='sendPhoto' and e[2]['photo']=='synthetic-photo' and e[2]['caption']=='Exact caption' and e[2]['chat_id']==9001 and json.loads(e[2]['reply_markup'])['inline_keyboard'][0][0]['url'].endswith('?start=buy') for e in r['events']),r
        assert not any(b.startswith('yesSend2All') for b in buttons(auto(callback=f'broadcastPreview_{d}',ad_ack=dict(ok=True,result=dict(chat=dict(id=2001),message_id=1)))))
        r=auto(callback=f'broadcastAutoDraft_{d}')
        auto(callback=cb(r,'broadcastDraftContent_'))
        r=auto(text='Forwarded fixture',ad_message=dict(forward_origin=dict(type='hidden_user',sender_user_name='Fixture',date=1)))
        assert any(e[0]=='ad_transport' and e[1]=='forwardMessage' and e[2]['chat_id']==9001 and e[2]['from_chat_id']==9001 for e in r['events']),r
        auto(callback=approve);auto(callback=discard)
        assert sql(f"SELECT state FROM send_list WHERE id={d}")=='0'
        r=auto(callback=f'broadcastPreview_{d}')
        new_approve=cb(r,'yesSend2All');new_discard=discard_confirmation(r)
        domain_preview=run('preview_broadcast_fixture',actor=9001,broadcast=d)['events'][0][1]
        assert new_approve==f"yesSend2All{d}_{domain_preview['token']}"
        auto(callback=new_approve)
        assert sql(f"SELECT state FROM send_list WHERE id={d}")=='1'
        auto(callback=new_discard);auto(callback=f'noDontSend2all{d}')
        assert sql(f"SELECT state FROM send_list WHERE id={d}")=='1'
        assert sql(f"SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={d}")=='0'
        r=auto(callback=f'broadcastAdReport_{d}_h0');r=auto(callback=cb(r,'broadcastAutoStopAsk_'))
        auto(callback=cb(r,'broadcastAutoStop_'))
        assert sql(f"SELECT state FROM send_list WHERE id={d}")=='4'
        cases.append('actual_resumable_draft_text_media_forward_and_stale_discard_boundary')
        # The same actual Telegram editor governs immediate and future drafts.
        sql("INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','CTA fixture','fixture','fixture',0,'all','marketing')")
        cta=int(sql('SELECT MAX(id) FROM send_list'))
        def definition(i=cta):
            raw=sql(f"SELECT COALESCE(button_definition,'NULL') FROM send_list WHERE id={i}")
            return None if raw=='NULL' else json.loads(raw)
        def cta_home(i=cta):
            return auto(callback=cb(auto(callback=f'broadcastAutoDraft_{i}'),'broadcastCtaOpen_'))
        r=cta_home()
        def controls(result):
            return [b for e in result['events'] if e[0] in ('send','edit') and e[2] for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        def body(result):
            return next(e[1] for e in reversed(result['events']) if e[0] in ('send','edit'))
        assert definition() is None
        assert '۱ دکمه پیش‌فرض خرید' in body(r) and '<b>متن:</b>' in body(r) and '<b>عملکرد:</b>' in body(r)
        assert any(b['text']=='✏️ ویرایش «🛍 خرید اشتراک»' for b in controls(r)),r
        assert any(b['text']=='🔄 بازگردانی دکمه پیش‌فرض' for b in controls(r))
        assert any(b['text']=='🗑 حذف همه دکمه‌ها' for b in controls(r))
        assert f'broadcastAutoDraft_{cta}' in buttons(r) and f'broadcastPreview_{cta}' not in buttons(r)
        r=auto(callback=f'broadcastAutoDraft_{cta}')
        r=auto(callback=next(x for x in buttons(r) if x==f'broadcastPreview_{cta}'),sent_ids=[765,766])
        assert any(e[0]=='ad_reply' and e[1:3]==[9001,765] and catalog_message('admin_rich.broadcast_mode')+': '+catalog_message('broadcast.auto.immediate') in visible_body(e[3]) and
            catalog_message('admin_rich.broadcast_buttons')+': '+catalog_message('broadcast.cta.count_default') in visible_body(e[3]) for e in r['events']),r
        assert cb(r,'yesSend2All') and cb(r,'broadcastAutoSchedule_')
        assert not any(b.startswith('broadcastAutoGo_') for b in buttons(r))
        r=auto(callback=cb(r,'broadcastCtaOpen_'))

        none=next(x for x in buttons(r) if x.startswith('broadcastCtaMode_') and x.endswith('_none'))
        assert not buttons(auto(actor=2003,callback=none))
        assert not buttons(auto(callback=none,unproven_button=True))
        r=auto(callback=none)
        assert definition()==[]
        assert 'بدون دکمه' in body(r)
        for kind,label in [('buy','خرید ویژه'),('subs','اشتراک ها'),('wallet','شارژ کیف پول'),('referral','دعوت دوستان'),('url','راهنما\nhttps://example.invalid/help?q=%DB%B1%DB%B2%DB%B3')]:
            r=auto(callback=cb(r,'broadcastCtaChoose_'))
            action=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_'+kind))
            auto(callback=action)
            if kind=='url':
                old=definition()
                bad=auto(text='Bad\n javascript:alert(1)')
                assert any('لینک' in str(e) for e in bad['events']),bad
                assert definition()==old
                auto(callback=action)
            r=auto(text=label)
            assert definition()[-1][0]['kind']==kind,(kind,r,definition())
            if kind=='url': assert definition()[-1][0]['url']==label.split('\n',1)[1]
        old=definition()
        assert '<b>متن:</b> خرید ویژه' in body(r)
        assert '<b>عملکرد:</b>' in body(r)
        assert any(b['text']=='✏️ ویرایش «خرید ویژه»' for b in controls(r)),r
        # Labels may be identical; positions disambiguate without rewriting the
        # authored keyboard or changing the target callback.
        sql(f"UPDATE send_list SET button_definition=JSON_SET(button_definition,'$[1][0].text','خرید ویژه'),draft_revision=REPEAT('a',32) WHERE id={cta}")
        r=cta_home()
        edit_labels=[b['text'] for b in controls(r) if b.get('callback_data','').startswith('broadcastCtaItem_')]
        assert edit_labels[:2]==['✏️ ویرایش «خرید ویژه» (1)','✏️ ویرایش «خرید ویژه» (2)'],edit_labels
        # Restore the original label through the actual editor, not a parallel
        # display-only mutation.
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_1')))
        auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_label')))
        r=auto(text='اشتراک ها')
        assert definition()==old
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_4')))
        auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_link')))
        r=auto(text='https://example.invalid/revised')
        expected=json.loads(json.dumps(old));expected[4][0]['url']='https://example.invalid/revised'
        assert definition()==expected
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_4')))
        auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_link')))
        r=auto(text=old[4][0]['url'])
        assert definition()==old
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_1')))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaMove_') and x.endswith('_up')))
        assert definition()[0]==old[1] and definition()[1]==old[0]
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_4')))
        r=auto(callback=cb(r,'broadcastCtaRemove_'))
        assert len(definition())==4
        auto(callback=none) # stale mode must not remove the new layout
        assert len(definition())==4
        r=auto(callback=f'broadcastPreview_{cta}')
        markup=json.loads(next(e[2]['reply_markup'] for e in r['events'] if e[0]=='ad_transport' and e[1]=='sendMessage'))['inline_keyboard']
        assert [row[0]['text'] for row in markup]==['اشتراک ها','خرید ویژه','شارژ کیف پول','دعوت دوستان'],markup
        assert markup[0][0]['url'].endswith('?start=mysubs') and markup[1][0]['url'].endswith('?start=buy')
        assert markup[2][0]['callback_data']=='increaseMyWallet' and markup[3][0]['callback_data']=='inviteFriendsEvidence'
        assert sql(f"SELECT COUNT(*) FROM broadcast_ad_entries WHERE broadcast_id={cta}")=='0'
        r=cta_home()
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaMode_') and x.endswith('_default')))
        assert definition() is None
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaMode_') and x.endswith('_none')))
        assert definition()==[]
        r=auto(callback=f'broadcastPreview_{cta}')
        assert json.loads(next(e[2]['reply_markup'] for e in r['events'] if e[0]=='ad_transport'))=={'inline_keyboard':[]}
        cases.append('actual_shared_cta_editor_modes_order_preview_and_stale_role_checks')
        # Exercise both entry contexts and the second CTA page, not only
        # the underlying layout mutation or a synthetic navigation state.
        multi=[[{'kind':'buy','text':f'Fixture {i}'}] for i in range(6)]+[[{'kind':'url','text':'Fixture link','url':'https://example.invalid/original'}]]
        encoded=json.dumps(multi,separators=(',',':')).encode().hex()
        sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose,button_definition) VALUES ('text','CTA context fixture','fixture','fixture',0,'all','marketing',CONVERT(UNHEX('{encoded}') USING utf8mb4))")
        contextual=int(sql('SELECT MAX(id) FROM send_list'))
        r=auto(callback=f'broadcastPreview_{contextual}',sent_ids=[765,766])
        old_approval=cb(r,'yesSend2All');start_revision=sql(f"SELECT draft_revision FROM send_list WHERE id={contextual}")
        r=auto(callback=cb(r,'broadcastCtaOpen_'))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCta_') and x.endswith('_1')))
        item=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_6'))
        r=auto(callback=item);r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_link')))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCta_') and x.endswith('_1')))
        assert item in buttons(r) and definition(contextual)==multi
        r=auto(callback=cb(r,'broadcastCtaReturn_'))
        assert catalog_message('broadcast.cta.review_return') in visible_body(body(r))
        assert f'broadcastPreview_{contextual}' in buttons(r) and not any(x.startswith(('yesSend2All','broadcastAutoGo_')) for x in buttons(r))
        assert not any(e[0] in ('ad_reply','ad_transport') for e in r['events']),r
        assert sql(f"SELECT draft_revision FROM send_list WHERE id={contextual}")==start_revision
        # Return still opens review without generating content when an edit
        # changes the revision. The old actual approval cannot admit it.
        r=auto(callback=cb(r,'broadcastCtaOpen_'))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCta_') and x.endswith('_1')))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_6')))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_label')))
        r=auto(text='New fixture link')
        assert any(x.startswith('broadcastCtaItem_') and x.endswith('_6') for x in buttons(r)),r
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaItem_') and x.endswith('_6')))
        r=auto(callback=next(x for x in buttons(r) if x.startswith('broadcastCtaInput_') and x.endswith('_link')))
        r=auto(text='https://example.invalid/revised')
        expected=json.loads(json.dumps(multi));expected[6][0]={'kind':'url','text':'New fixture link','url':'https://example.invalid/revised'}
        assert definition(contextual)==expected
        r=auto(callback=cb(r,'broadcastCtaReturn_'))
        assert catalog_message('broadcast.cta.review_return') in visible_body(body(r))
        assert not any(e[0] in ('ad_reply','ad_transport') for e in r['events']) and not any(x.startswith(('yesSend2All','broadcastAutoGo_')) for x in buttons(r)),r
        stale=auto(callback=old_approval)
        assert sql(f"SELECT state FROM send_list WHERE id={contextual}")=='0'
        assert sql(f"SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={contextual}")=='0'
        r=auto(callback=f'broadcastPreview_{contextual}',sent_ids=[765,766]);assert cb(r,'yesSend2All')!=old_approval
        assert any(e[0]=='ad_transport' for e in r['events'])
        r=cta_home(contextual)
        assert f'broadcastAutoDraft_{contextual}' in buttons(r) and not any(x.startswith('broadcastCtaReturn_') for x in buttons(r))
        r=auto(callback=f'broadcastAutoDraft_{contextual}')
        assert not any(e[0] in ('ad_reply','ad_transport') for e in r['events'])
        auto(callback=discard_confirmation(r))
        cases.append('cta_review_origin_nested_page_cancel_revision_and_no_implicit_preview')
        # Forward stays native unless the owner explicitly selects copy.
        for protected in (False,True):
            r=auto(callback='chooseSendGroup_all',ad_full_route=True)
            r=auto(text='CTA copy '+str(protected),ad_full_route=True)
            copy_draft=int(sql('SELECT MAX(id) FROM send_list'))
            r=auto(text='Forwarded native content',ad_message=dict(forward_origin=dict(type='hidden_user',sender_user_name='Fixture',date=1),has_protected_content=protected))
            r=auto(callback=f'broadcastAutoDraft_{copy_draft}')
            copy=[x for x in buttons(r) if x.startswith('broadcastAutoCopy_')]
            assert bool(copy)==(not protected),r
            # Native forward stays non-trackable at the actual scheduled
            # approval; a copied draft gains only its supported controls.
            r=auto(callback=cb(r,'broadcastAutoSchedule_'))
            r=auto(callback=cb(r,'broadcastAutoMode_condition_'))
            r=auto(callback=cb(r,'broadcastAutoPreview_'))
            forward_summary=catalog_message('broadcast.cta.none')
            text,payload,forward_token=approval(r,copy_draft,'broadcast.auto.activate',forward_summary,mid=333,method='forwardMessage')
            assert catalog_message('broadcast.auto.forward_unmeasurable') in text,r
            assert payload['from_chat_id']==9001 and 'reply_markup' not in payload,payload
            assert sql(f"SELECT tracking_seconds IS NULL AND attribution_seconds IS NULL FROM send_list WHERE id={copy_draft}")=='1'
            bad=auto(callback=f'broadcastAutoPreview_{copy_draft}',ad_ack=dict(ok=True,result=dict(chat=dict(id=9002),message_id=333)))
            assert not any(e[0]=='ad_reply' for e in bad['events']) and not any(b.startswith('broadcastAutoGo_') for b in buttons(bad)),bad
            r=auto(callback=f'broadcastAutoDraft_{copy_draft}')
            copy=[x for x in buttons(r) if x.startswith('broadcastAutoCopy_')]
            if copy:
                r=auto(callback=copy[0])
                assert sql(f"SELECT type FROM send_list WHERE id={copy_draft}")=='text'
                r=auto(callback=f'broadcastPreview_{copy_draft}')
                payload=next(e[2] for e in r['events'] if e[0]=='ad_transport' and e[1]=='copyMessage')
                assert payload['from_chat_id']==9001 and payload['chat_id']==9001 and json.loads(payload['reply_markup'])['inline_keyboard'],payload
                r=auto(callback=f'broadcastAutoPreview_{copy_draft}')
                text,payload,copy_token=approval(r,copy_draft,'broadcast.auto.activate',
                    catalog_message('broadcast.cta.count_default'),mid=333,method='copyMessage')
                assert catalog_message('broadcast.auto.forward_unmeasurable') not in text,r
                assert copy_token!=forward_token and json.loads(payload['reply_markup'])['inline_keyboard'],r
                auto(callback=forward_token)
                assert sql(f"SELECT state FROM send_list WHERE id={copy_draft}")=='0'

            else:
                assert sql(f"SELECT type FROM send_list WHERE id={copy_draft}")=='forwardall'
        cases.append('explicit_native_forward_copy_and_protected_source_exclusion')

        # Condition and once modes use the same exact operator-only preview.
        # Also exercise service-only resume and incomplete discard.
        for typ in ('condition','once','service','incomplete'):
            auto(callback='chooseSendGroup_all',ad_full_route=True)
            auto(text='Extra '+typ,ad_full_route=True)
            extra=int(sql(f"SELECT id FROM send_list WHERE title='Extra {typ}'"))
            r=auto(callback=f'broadcastAutoDraft_{extra}')
            if typ=='incomplete':
                auto(callback=discard_confirmation(r))
                assert sql(f'SELECT state FROM send_list WHERE id={extra}')=='4'
                continue
            auto(callback=cb(r,'broadcastDraftContent_'))
            r=auto(text='Extra exact payload')
            r=auto(callback=f'broadcastAutoDraft_{extra}')
            if typ=='service':
                r=auto(callback=cb(r,'broadcastPurpose_service_'))
                assert sql(f'SELECT delivery_purpose FROM send_list WHERE id={extra}')=='service'
                assert f'broadcastAutoDraft_{extra}' in buttons(auto(callback='broadcastAutoDrafts_0'))
                r=auto(callback=f'broadcastAutoDraft_{extra}')
                assert not any(b.startswith(('broadcastAutoMode_','broadcastAutoSchedule_','broadcastAutoTracking_')) for b in buttons(r))
                r=auto(callback=cb(r,'broadcastPreview_'),sent_ids=[771,772])
                assert cb(r,'yesSend2All')
                assert any(e[0]=='ad_reply' and e[1:3]==[9001,771] and cb(r,'yesSend2All') in e[4] for e in r['events']),r
            else:
                r=auto(callback=cb(r,'broadcastAutoSchedule_'))
                r=auto(callback=cb(r,'broadcastAutoMode_'+typ+'_'))
                if typ=='once':
                    auto(callback=cb(r,'broadcastAutoInput_date_'))
                    r=auto(text='۲۰۳۰-۰۱-۰۱ ۱۸:۳۰')
                r=verify_scheduled_cta_modes(extra,'broadcast.auto.activate' if typ=='condition' else 'broadcast.auto.register_schedule')
                r=auto(callback=cb(r,'broadcastAutoPreview_'),sent_ids=[773,774])
                assert cb(r,'broadcastAutoGo_')
                assert any(e[0]=='ad_reply' and e[1:3]==[9001,773] and cb(r,'broadcastAutoGo_') in e[4] for e in r['events']),r
            assert any(e[0]=='ad_transport' and e[2].get('chat_id')==9001 and e[2].get('text')=='Extra exact payload' for e in r['events']),r
            if typ=='once':
                old=cb(r,'broadcastAutoGo_')
                r=auto(callback=f'broadcastAutoDraft_{extra}')
                r=auto(callback=cb(r,'broadcastCtaOpen_'))
                r=auto(callback=f'broadcastAutoDraft_{extra}')
                r=auto(callback=cb(r,'broadcastAutoSchedule_'))
                r=auto(callback=cb(r,'broadcastAutoMode_now_'))
                assert sql(f"SELECT automation_draft_config IS NULL FROM send_list WHERE id={extra}")=='1'
                auto(callback=old)
                r=auto(callback=f'broadcastPreview_{extra}')
                assert cb(r,'yesSend2All') and not any(x.startswith('broadcastAutoGo_') for x in buttons(r)),r
                assert sql(f"SELECT state FROM send_list WHERE id={extra}")=='0'

            r=auto(callback=f'broadcastAutoDraft_{extra}')
            auto(callback=discard_confirmation(r))
            assert sql(f'SELECT state FROM send_list WHERE id={extra}')=='4'
            assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={extra}')=='0'
        cases.append('actual_all_delivery_modes_private_preview_and_resumable_service_incomplete_discard')
        # Normal Persian half-spaces, decomposed accents and emoji sequences
        # must work in both original creation and the saved editor.
        auto(callback='chooseSendGroup_all',ad_full_route=True)
        invalid='\u200c\u200d'
        auto(text=invalid,ad_full_route=True)
        assert sql("SELECT step FROM users WHERE userid=9001")=='s2a_title_all'
        title='فروش ویژه‌ی اشتراک 👩‍💻 Café'
        auto(text=title,ad_full_route=True)
        unicode_id=int(sql('SELECT MAX(id) FROM send_list'))
        assert sql(f'SELECT HEX(title) FROM send_list WHERE id={unicode_id}')==title.encode().hex().upper()
        r=auto(callback=f'broadcastAutoDraft_{unicode_id}')
        auto(callback=cb(r,'broadcastDraftTitle_'))
        step=sql("SELECT step FROM users WHERE userid=9001")
        r=auto(text='آ'*256)
        assert catalog_message('broadcast.routes.broadcast_start.message.adb061a104').strip() in r['events'][-1][1],r
        assert sql("SELECT step FROM users WHERE userid=9001")==step
        r=auto(text='آ'*255)
        assert sql(f'SELECT CHAR_LENGTH(title) FROM send_list WHERE id={unicode_id}')=='255'
        auto(callback=cb(r,'broadcastDraftTitle_'))
        revised='پیام‌رسانی 👨‍👩‍👧‍👦'
        r=auto(text=revised)
        stored=sql(f'SELECT title FROM send_list WHERE id={unicode_id}')
        encoded=sql(f'SELECT HEX(title) FROM send_list WHERE id={unicode_id}')
        assert encoded==revised.encode().hex().upper(),(encoded,revised)
        assert stored==revised,(stored,revised)
        assert revised in r['events'][-1][1],r
        cases.append('actual_unicode_title_create_edit_storage_boundary_and_retry')
        # The same original content adapter must handle all supported media
        # and reject unknown/definite/wrong-chat preview ACKs without admission.
        for media_field,method in [('document','sendDocument'),('audio','sendAudio'),('video','sendVideo'),('voice','sendVoice')]:
            r=auto(callback=f'broadcastAutoDraft_{unicode_id}')
            auto(callback=cb(r,'broadcastDraftContent_'))
            r=auto(text='',ad_message={media_field:{'file_id':'fixture-'+media_field},'caption':'متن <&> 😀'})
            assert cb(r,'yesSend2All')
            assert any(e[0]=='ad_transport' and e[1]==method and e[2][media_field]=='fixture-'+media_field and e[2]['caption']=='متن &lt;&amp;&gt; 😀' and e[2]['chat_id']==9001 for e in r['events']),r
            for ack in (None,dict(ok=False,error_code=429),dict(ok=False,error_code=400),dict(ok=True,result=dict(chat=dict(id=9002),message_id=1))):
                failed=auto(callback=f'broadcastPreview_{unicode_id}',ad_ack=ack)
                assert not any(x.startswith('yesSend2All') for x in buttons(failed)),failed
                assert f'broadcastAutoDraft_{unicode_id}' in buttons(failed),failed
                assert sql(f'SELECT state FROM send_list WHERE id={unicode_id}')=='0'
            r=auto(callback=f'broadcastPreview_{unicode_id}')
            assert cb(r,'yesSend2All')
        r=auto(callback=f'broadcastAutoDraft_{unicode_id}')
        auto(callback=cb(r,'broadcastDraftContent_'))
        r=auto(text='',ad_message=dict(sticker=dict(file_id='fixture-sticker')))
        assert sql(f'SELECT type FROM send_list WHERE id={unicode_id}')=='voice'
        assert not any(x.startswith('yesSend2All') for x in buttons(r)),r
        r=auto(text='Recovered text')
        assert cb(r,'yesSend2All')
        r=auto(callback=f'broadcastAutoSchedule_{unicode_id}')
        auto(callback=cb(r,'broadcastAutoMode_repeat_'))
        r=auto(callback=f'broadcastAutoSchedule_{unicode_id}')
        auto(callback=cb(r,'broadcastAutoInput_date_'))
        r=auto(text='2030-02-30 10:00')
        assert '2026-12-01 18:30' in r['events'][-1][1],r
        r=auto(text='۲۰۳۰-۰۳-۰۱ ۱۰:۰۰')
        auto(callback=cb(r,'broadcastAutoInput_period_'))
        r=auto(text='0')
        assert catalog_message('broadcast.auto.minutes_positive').strip() in r['events'][-1][1],r
        r=auto(text='۱۰۰۸۰')
        assert 'broadcastAutoPreview_' in ' '.join(buttons(r)),r
        r=auto(callback=f'broadcastAutoDraft_{unicode_id}')
        auto(callback=discard_confirmation(r))
        assert sql(f'SELECT state FROM send_list WHERE id={unicode_id}')=='4'
        assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id={unicode_id}')=='0'
        cases.append('actual_supported_media_ack_failures_retry_and_schedule_input_recovery')
        failed=auto(callback=f'broadcastAutoDraft_{unicode_id}',ad_db_unavailable=True)
        assert 'broadcastAutoDrafts_0' in buttons(failed),failed
        assert not any(b.startswith('yesSend2All') for b in buttons(failed)),failed
        cases.append('actual_database_read_failure_has_safe_recovery_navigation')
        # Interleave two distinct real private preview requests from the same
        # actor. Both original contents are sent before either summary.
        for label in ('A','B'):
            sql(f"INSERT INTO send_list(type,title,text,text_html,state,target_group,delivery_purpose) VALUES ('text','Overlap {label}','Content {label}','Content {label}',0,'all','marketing')")
        a,b=map(int,sql("SELECT id FROM send_list WHERE title IN ('Overlap A','Overlap B') ORDER BY id").splitlines())
        def wait_preview(key,future):
            deadline=time.monotonic()+8
            while not (w/f'ad_preview_{key}.ready').exists():
                assert not future.done(),future.result()
                assert time.monotonic()<deadline,key
                time.sleep(.02)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(auto,callback=f'broadcastPreview_{a}',sent_ids=[781,783],ad_preview_gate='a')
            wait_preview('a',f1)
            f2=pool.submit(auto,callback=f'broadcastPreview_{b}',sent_ids=[782,784],ad_preview_gate='b')
            wait_preview('b',f2)
            (w/'ad_preview_a.go').touch()
            r1=f1.result(timeout=10)
            assert not f2.done()
            (w/'ad_preview_b.go').touch()
            r2=f2.result(timeout=10)
        for result,ident,label,mid in [(r1,a,'A',781),(r2,b,'B',782)]:
            token=cb(result,'yesSend2All')
            assert token.startswith(f'yesSend2All{ident}_'),result
            reply=[e for e in result['events'] if e[0]=='ad_reply']
            assert len(reply)==1 and reply[0][1:3]==[9001,mid] and f'Overlap {label}' in visible_body(reply[0][3]) and token in reply[0][4],result
            assert any(e[0]=='ad_transport' and e[2].get('text')==f'Content {label}' for e in result['events']),result
        assert sql(f'SELECT COUNT(*) FROM broadcast_recipients WHERE broadcast_id IN ({a},{b})')=='0'
        bad=auto(callback=f'broadcastPreview_{a}',send_results=[None])
        assert not any(e[0]=='ad_reply' for e in bad['events']) and not any(x.startswith('yesSend2All') for x in buttons(bad)),bad
        for approval in (None,dict(ok=False,error_code=429),dict(ok=True,result=dict(chat=dict(id=9002),message_id=787))):
            uncertain=auto(callback=f'broadcastPreview_{a}',message_id=785,sent_ids=[786,787],send_results={1:approval})
            assert not any(e[0]=='markup' for e in uncertain['events']),uncertain
        good=auto(callback=f'broadcastPreview_{a}',message_id=785,sent_ids=[786,787])
        assert [e for e in good['events'] if e[0]=='markup']==[['markup',785,'{"inline_keyboard":[]}']],good
        assert any(e[0]=='ad_reply' and e[2]==786 for e in good['events'])
        assert not any(e[0]=='delete' for e in good['events'])
        cases.append('actual_preview_retires_only_exact_old_controls_after_verified_new_approval')
        cases.append('actual_interleaved_same_actor_preview_approval_replies_exact_content')
        # Finish the original advertising journey after the actual window.
        time.sleep(max(0,late_funding_at-time.time()))
        assert time.time()>=late_funding_at
        assert run('settle_fixture',actor=uid,pay=pid)['events'][0][1]['funding']=='funded'
        r=report()['conversion'];assert (r['admitted'],r['funded'],r['paid'],r['net'],r['unknown'])==(1,1,price,price,0),r
        rr=run('discount_refund_fixture',operation=op)['events'][0][1]
        assert rr['status']=='refunded',rr
        r=report()['conversion'];assert (r['paid'],r['refunded'],r['net'],r['unknown'])==(price,price,0,0),r
        assert run('settle_fixture',actor=uid,pay=pid)['events'][0][1]['funding']=='funded'
        assert report()['conversion']==r
        _,pid,h,_=draft(uid)
        assert fund(h,uid)[1]['status']=='funded'
        assert report()['conversion']==r
        cases.append('ad_ack_actor_replay_expiry_first_admission_deep_cleanup_late_funding_refund')

        # Retain both the creation identity and an explicit discarded
        # revision. Include a previously incomplete legacy draft.
        sql("INSERT INTO send_list(type,title,text,state,target_group) VALUES ('draft','Old incomplete','',0,'all')")
        incomplete=int(sql('SELECT MAX(id) FROM send_list'))
        r=auto(callback=f'broadcastAutoDraft_{incomplete}')
        auto(callback=discard_confirmation(r))
        assert sql(f'SELECT draft_revision IS NOT NULL FROM send_list WHERE id={incomplete}')=='1'
        r=auto(callback=f'broadcastAutoRule_{rule}')
        r=auto(callback=cb(r,'broadcastAutoEdit_'))
        discarded_stage=int(sql(f'SELECT id FROM send_list WHERE edit_automation_id={rule}'))
        auto(callback=discard_confirmation(r))
        assert sql(f'SELECT state FROM broadcast_automations WHERE id={rule}')=='active'
        assert sql(f'SELECT COUNT(*) FROM send_list WHERE edit_automation_id={rule}')=='0'
        assert sql(f'SELECT text FROM send_list WHERE id={j}')=='Revised advertising content'
        r=auto(callback=f'broadcastPreview_{a}')
        old_approval=cb(r,'yesSend2All')
        auto(callback=discard_confirmation(r))
        r=auto(callback=old_approval)
        assert catalog_message('broadcast.routes.state_discarded') in r['events'][-1][1],r
        sql("INSERT INTO send_list(type,title,text,text_html,state,target_group) VALUES ('text','Legacy cancelled','legacy','legacy',4,'all'),('text','Legacy complete','legacy','legacy',3,'all')")
        legacy,completed=map(int,sql("SELECT id FROM send_list WHERE title IN ('Legacy cancelled','Legacy complete') ORDER BY id").splitlines())
        sql(f'INSERT INTO bc_messages(broadcast_id,userid,message_id) VALUES ({legacy},9001,991)')
        excluded=(a,incomplete,discarded_stage,unicode_id)
        r=auto(callback='broadcastHistory_0',ad_full_route=True)
        history=body(r)
        assert history['is_rtl'] and history['skip_entity_detection']
        record=next(i for i,b in enumerate(history['blocks']) if b['type']=='heading' and b['text']==f'#{legacy} — Legacy cancelled')
        cells=history['blocks'][record+2]['cells']
        facts={row[1]['text']:row[0]['text'] for row in cells[1:]}
        assert facts[catalog_message('admin_rich.telegram_ack')]=='1' and facts[catalog_message('admin_rich.last_processed')]=='0',facts
        assert '\n' in facts[catalog_message('admin_rich.date')],facts
        visible=buttons(r)
        assert all(f'broadcastOutcome_{ident}_0' not in visible for ident in excluded),r
        assert all(f'broadcastOutcome_{ident}_0' in visible for ident in (legacy,completed,occurrence,job)),r
        for ident in excluded:
            r=auto(callback=f'broadcastOutcome_{ident}_0',ad_full_route=True)
            assert any(e[0]=='alert' and catalog_message('broadcast.routes.state_discarded').strip() in e[1] for e in r['events']),r
            r=auto(callback=f'broadcastAdReport_{ident}_h0')
            assert 'broadcastHistory_0' in buttons(r) and not any(catalog_message('broadcast.routes.outcome_legacy_note').strip() in str(e) for e in r['events']),r
        for ident in (legacy,completed):
            r=auto(callback=f'broadcastOutcome_{ident}_0',ad_full_route=True)
            assert catalog_message('broadcast.routes.outcome_legacy_note').strip() in visible_body(r['events'][-1][1]),r
        for ident in (occurrence,job):
            r=auto(callback=f'broadcastOutcome_{ident}_0',ad_full_route=True)
            assert catalog_message('broadcast.routes.outcome_legacy_note').strip() not in visible_body(r['events'][-1][1]),r
        assert sql(f'SELECT COUNT(*) FROM send_list WHERE id IN ({",".join(map(str,excluded))}) AND state=4 AND draft_revision IS NOT NULL AND audience_frozen_at IS NULL')==str(len(excluded))
        cases.append('actual_discarded_drafts_excluded_from_history_and_stale_report_links')





        r=auto(callback=f'broadcastAdReport_{job}_h0')
        assert catalog_message('admin_rich.net')+': 0' in visible_body(r['events'][-1][1]),r
        assert 'مشتریان یکتای تأمین مالی‌شده: 1' in visible_body(r['events'][-1][1]),r
        assert 'مشتریان یکتای دارای سفارش تکمیل‌شده: 0' in visible_body(r['events'][-1][1]),r
        assert 'broadcastHistory_0' in buttons(r),r
        cases.append('actual_automation_draft_buttons_tehran_input_stale_confirm_pause_review_and_report')
        r=auto(callback=f'broadcastAutoRule_{rule}')
        r=auto(callback=cb(r,'broadcastAutoA_e_'))
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='active'
        end_button=cb(r,'broadcastAutoD_e_');r=auto(callback=end_button)
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='ended'
        auto(callback=end_button)
        r=auto(callback=f'broadcastAutoRule_{rule}')
        r=auto(callback=cb(r,'broadcastAutoA_a_'))
        r=auto(callback=cb(r,'broadcastAutoD_a_'))
        assert sql(f"SELECT state FROM broadcast_automations WHERE id={rule}")=='archived'
        assert not any(b.startswith('broadcastAutoReview_') for b in buttons(r))
        assert f'broadcastAutoRule_{rule}' in buttons(auto(callback='broadcastAutoArchived_0'))
        assert f'broadcastAutoRule_{rule}' not in buttons(auto(callback='broadcastAutoList_0'))
        cases.append('actual_automation_end_archive_confirmation_and_replay')





        # Navigation retains the actual cursor and search, including when
        # a committed new subject only becomes known inside the transaction.
        def back_button(r):
            return next(b for b in buttons(r) if b.startswith('promoBack_'))
        def opens(r,mode):
            return [b for b in buttons(r) if b.startswith('promoO_'+mode+'_')]
        def stable_rows(r,mode):
            return [b.rsplit('_',1)[0] for b in opens(r,mode)]
        for i in range(25):
            sql(f"""INSERT INTO customer_segments(title,definition,revision) VALUES ('nav-fixture-{i}','{{"kind":"everyone"}}',REPLACE(UUID(),'-',''))""")
        ordinary=admin(callback='promoList_segment_0')
        cursor=next(b for b in buttons(ordinary) if b.startswith('promoList_segment_') and not b.endswith('_0'))
        ordinary=admin(callback=cursor)
        expected=stable_rows(ordinary,'segment')
        assert expected and all(len(b.encode())<=64 for b in buttons(ordinary))
        r=admin(callback=opens(ordinary,'segment')[0])
        back=back_button(r)
        r=admin(callback=back)
        assert stable_rows(r,'segment')==expected and r['user']['step']=='none',r
        assert not buttons(admin(callback=back))
        admin(callback='promoSearch_segment')
        r=admin(text='nav-fixture-')
        cursor=next(b for b in buttons(r) if b.startswith('promoSearchPage_'))
        second=admin(callback=cursor)
        expected=stable_rows(second,'segment')
        assert len(expected)==5,expected
        r=admin(callback=opens(second,'segment')[0])
        target=int(opens(second,'segment')[0].split('_')[2])
        back=back_button(r)
        # Back discards only the unsaved working changes after the native
        # warning. A separate explicit save produces an actor-private snapshot.
        r=admin(callback=f'promoEdit_segment_{target}')
        key=working()['working_key']
        title=sql(f'SELECT title FROM customer_segments WHERE id={target}')
        r=set_group_name(r,'nav-fixture-discard');r=group_path(r,'preview','back')
        r=group_exit(r)
        assert back in buttons(r) and sql(f'SELECT title FROM customer_segments WHERE id={target}')==title
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        r=admin(callback=f'promoEdit_segment_{target}');r=set_group_name(r,'nav-fixture-applied')
        r=save(r)
        assert back in buttons(r) and sql(f'SELECT title FROM customer_segments WHERE id={target}')=='nav-fixture-applied'
        r=admin(callback=back)
        assert stable_rows(r,'segment')==expected,r
        create=next(b for b in buttons(r) if b.startswith('promoEdit_segment_0_'))
        r=admin(callback=create);key=working()['working_key'];r=set_group_name(r,'nav-fixture-never-committed')
        r=group_exit(r)
        assert stable_rows(r,'segment')==expected and sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0',r
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoEdit_segment_0_')))
        r=set_group_name(r,'nav-fixture-created');r=save(r)
        created=int(sql("SELECT id FROM customer_segments WHERE title='nav-fixture-created'"))
        state=working()
        assert state['nav']['id']==created,r
        r=admin(callback=back_button(r))
        assert stable_rows(r,'segment')==expected+[f'promoO_segment_{created}_'+cursor.rsplit('_',1)[1]],r
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoEdit_segment_0_')))
        r=set_group_name(r,'nav-fixture-saved-draft');key=working()['working_key'];r=group_action(r,'save')
        assert 'promoGroupDrafts' in buttons(r) and r['user']['step']=='none'
        snapshot=sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        r=admin(callback='promoGroupDrafts')
        r=group_action(r,'search');r=admin(text='nav-fixture-saved-draft')
        r=group_action(r,'draft_'+key);r=group_action(r,'resume')
        assert working()['draft']==json.loads(snapshot)
        r=group_exit(r,False)
        r=group_action(r,'draft_'+key);r=group_action(r,'resume')
        r=set_group_name(r,'discard resumed changes');r=group_exit(r)
        assert sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==snapshot
        r=group_action(r,'draft_'+key);r=group_path(r,'delete','delete_confirm')
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{key}'")=='0'
        assert working()['screen']=='draft_list' and working()['query']=='nav-fixture-saved-draft',r
        r=group_action(r,'back')
        cases.append('navigation_keyset_search_create_apply_resume_discard_save_exit')

        # Archive restores the original archived keyset even when the row
        # is no longer a member of that list after successful restoration.
        sql("UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE title LIKE 'nav-fixture-%'")
        r=admin(callback='promoArchive_segment_0')
        cursor=next(b for b in buttons(r) if b.startswith('promoArchive_segment_') and not b.endswith('_0'))
        r=admin(callback=cursor)
        expected=stable_rows(r,'segment')
        opened=opens(r,'segment')[0];target=int(opened.split('_')[2])
        r=admin(callback=opened);back=back_button(r)
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoAsk_segment_restore_')))
        r=admin(callback=next(b for b in buttons(r) if b.startswith('promoSegmentRestore_')))
        assert back in buttons(r) and sql(f'SELECT archived_at IS NULL FROM customer_segments WHERE id={target}')=='1'
        r=admin(callback=back)
        assert stable_rows(r,'segment')==expected[1:],r
        # Actor-specific search tokens and currently authorized roles only.
        sql("UPDATE setting SET value='operator' WHERE type='ADMIN_ROLE_2003'")
        r=admin(actor=2003,callback='promoSearch_archived_segment')
        r=admin(actor=2003,text='nav-fixture')
        cb=opens(r,'segment')[0]
        assert not buttons(admin(callback=cb))
        r=admin(actor=2003,callback=cb);back=back_button(r)
        sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_2003'")
        assert not buttons(admin(actor=2003,callback=back))
        sql("UPDATE users SET step='none',temp=NULL WHERE userid=2003")
        cases.append('navigation_archive_restore_cursor_actor_role_and_stale_return')

        # Coupon pagination uses its existing descending offset list owner.
        # The detail links share the same return state with independent
        # grant and archive operations, retaining their own write guards.
        def disc(**kw):return run('discount_admin',actor=9001,**kw)
        for i in range(22):
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,is_active) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','nav-coupon-{i}','percent',10,0,50,1,1)")
        second=disc(callback='discount_codes_2')
        opened=next(b for b in opens(second,'coupon') if sql(f"SELECT hash_id FROM discounts WHERE id={int(b.split('_')[2])}").startswith('nav-coupon-'))
        target=int(opened.split('_')[2])
        assert opened.endswith('_2_n')
        toggle=next(b for b in buttons(second) if b.startswith(f'toggleDiscount{target}_'))
        r=disc(callback=toggle)
        assert opened in buttons(r) and sql(f'SELECT is_active FROM discounts WHERE id={target}')=='0'
        r=admin(callback=opened);back=back_button(r)
        r=disc(callback=next(b for b in buttons(r) if b.startswith(f'toggleDiscount{target}_')))
        assert back in buttons(r) and sql(f'SELECT is_active FROM discounts WHERE id={target}')=='1'
        r=disc(callback=f'editDGrantUser{target}')
        assert r['user']['step']==f'grantDiscountUser{target}',r
        r=disc(text='2001 2')
        assert back in buttons(r) and r['user']['step']=='promoEdit',r
        assert sql(f'SELECT COUNT(*) FROM discount_allowance_adjustments WHERE discount_id={target}')=='1'
        r=disc(callback=f'delDiscountConfirm{target}')
        assert f'promoView_coupon_{target}' in buttons(r),r
        r=admin(callback=f'promoView_coupon_{target}')
        assert back in buttons(r),r
        r=disc(callback=f'delDiscountConfirm{target}')
        confirm=next(b for b in buttons(r) if b.startswith(f'delDiscount{target}_'))
        r=disc(callback=confirm)
        assert back in buttons(r) and sql(f'SELECT archived_at IS NOT NULL FROM discounts WHERE id={target}')=='1',r
        r=admin(callback=back)
        assert opened not in buttons(r) and all(b.endswith('_2_n') for b in opens(r,'coupon')),r
        r=disc(callback='discount_codes_archived')
        r=admin(callback=next(b for b in opens(r,'coupon') if b.startswith(f'promoO_coupon_{target}_')))
        r=admin(callback=back_button(r))
        assert any(b.startswith(f'promoO_coupon_{target}_') and b.endswith('_a') for b in buttons(r)),r
        cases.append('navigation_coupon_page_detail_toggle_grant_archive_cancel_and_back')

        # Three bottom drafts are authored through the actual editor.
        # Newer synthetic drafts supply the page boundary without repeating
        # the same native input workflow twenty times.
        existing=int(sql("SELECT id FROM discounts WHERE hash_id='nav-coupon-0'"))
        r=open_edit('coupon');r=admin(text='DRAFT_ORIGIN_NEW');r=field(r,'money','10')
        new_key=working()['working_key'];r=guide(r,'save')
        r=open_edit('coupon',existing);r=field(r,'title','DRAFT_ORIGIN_EDIT')
        edit_key=working()['working_key'];r=guide(r,'save')
        r=open_edit('coupon');r=admin(text='DRAFT_ORIGIN_DELETE');r=field(r,'money','11')
        delete_key=working()['working_key'];r=guide(r,'save')
        for i in range(20):
            name=f'DRAFT_ORIGIN_PAGE_{i:02}'
            sql(f"""INSERT INTO promotion_admin_drafts(draft_key,revision,actor,actor_row_id,mode,subject_id,payload)
                SELECT REPLACE(UUID(),'-',''),REPLACE(UUID(),'-',''),actor,actor_row_id,mode,subject_id,
                JSON_SET(payload,'$.code','{name}','$.title','{name}') FROM promotion_admin_drafts WHERE draft_key='{new_key}'""")
        r=admin(callback='promoCouponDrafts');r=group_action(r,'search');r=admin(text='DRAFT_ORIGIN')
        next_action=next(b.split('_',2)[-1] for b in buttons(r) if b.split('_',2)[-1].startswith('next_'))
        r=group_action(r,next_action);origin=working()
        assert origin['after']['draft_key']==next_action[5:] and origin['history']==[None]
        assert all(any(b.endswith('_draft_'+k) for b in buttons(r)) for k in (new_key,edit_key,delete_key))
        # A different task-owned synthetic draft at the previous page
        # boundary disappears. The captured position must remain usable.
        sql(f"DELETE FROM promotion_admin_drafts WHERE draft_key='{origin['after']['draft_key']}' AND state='open'")
        r=group_path(r,'draft_'+new_key,'resume');r=save(r)
        new_id=int(sql("SELECT id FROM discounts WHERE hash_id='DRAFT_ORIGIN_NEW'"))
        r=admin(callback=f'promoView_coupon_{new_id}')
        r=admin(callback=back_button(r));state=working()
        assert state['query']==origin['query'] and state['after']==origin['after'] and state['history']==origin['history']
        assert not any(b.endswith('_draft_'+new_key) for b in buttons(r))
        r=group_path(r,'draft_'+edit_key,'resume');r=save(r)
        assert sql(f"SELECT title FROM discounts WHERE id={existing}")=='DRAFT_ORIGIN_EDIT'
        r=admin(callback=back_button(r));state=working()
        assert state['after']==origin['after'] and state['query']==origin['query']
        assert any(b.endswith('_draft_'+delete_key) for b in buttons(r))
        r=group_path(r,'draft_'+delete_key,'delete','delete_confirm');state=working()
        assert state['after'] is None and not state['history'] and state['query']==origin['query']
        assert 'selected_key' not in state and 'selected_revision' not in state
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{delete_key}'")=='0'
        assert len([b for b in buttons(r) if b.split('_',2)[-1].startswith('draft_')])==19,r
        cases.append('shared_draft_origin_search_page_apply_delete_and_missing_cursor')


    result=dict(status='PASS',complete=True,cases=len(cases),scenarios=cases,external_requests=0,production_mutations=0)
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))

if __name__=='__main__':main()
