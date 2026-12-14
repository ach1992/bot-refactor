#!/usr/bin/env python3
"""Shared audience facts, real MariaDB locks and exact benefit arithmetic.

Only synthetic rows in the owned socket-only fixture. Existing Gateway,
coupon and Broadcast regression suites exercise the integrated consumers.
"""
from __future__ import annotations
import argparse
import json
import hashlib
from pathlib import Path
import random
import subprocess
import time
import database_fixture as owned
from catalog_fixture import message as catalog_message
from rich_presentation_fixture import visible_body

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
set_error_handler(static function($n,$s){throw new ErrorException($s,0,$n);});
$root=$argv[1];
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
require_once $root.'/src/Customers/Audience.php';
require_once $root.'/src/Finance/PromotionBenefits.php';
require_once $root.'/src/Customers/Segments.php';
require_once $root.'/src/Finance/Discounts.php';
require_once $root.'/src/Broadcast/Storage.php';
$x=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
if (isset($x['collation'])) {
    $stmt=$db->prepare('SET collation_connection=?');$stmt->bind_param('s',$x['collation']);$stmt->execute();$stmt->close();
}
$now=$x['now'];
if ($x['op']==='sets') {
    $result=[];
    foreach ($x['definitions'] as $definition) {
        if ($x['recipients']) {
            require_once $root.'/tools/fixtures/audience_recipients.php';
            $ids=\AchBotFixture\frozenServiceRecipients($db,$definition,$now,2);
        } else {
            // Observe unmoderated business membership independently of
            // recipient admission, using the real compiled condition.
            $plan=achbotAudienceHasReferences($definition)?[]:achbotAudienceExecutionPlan($definition,$now);
            if (!isset($plan['compiled'])) {
                $ids=[];
                achbotAudienceVisit($db,$definition,$now,[],static function(array $page) use(&$ids):bool {
                    foreach ($page as $row) if ($row['matched']===true) $ids[]=$row['userid'];
                    return true;
                });
            } else {
            [$predicate,$params]=$plan['compiled'];
            $stmt=achbotProviderStatement($db,'SELECT u.userid FROM users u WHERE ('.$predicate.') ORDER BY u.id',
                str_repeat('i',count($params)),$params);
            try {$ids=array_map(static fn($r)=>(int)$r['userid'],$stmt->get_result()->fetch_all(MYSQLI_ASSOC));}
            finally {$stmt->close();}
            }
        }
        $q=$db->query('SELECT userid,step FROM users ORDER BY id');
        $matched=[];
        foreach ($q as $row) {
            $db->begin_transaction();
            $allowed=achbotAudienceMatches($db,(int)$row['userid'],$definition,$now,true);
            $db->rollback();
            if ($allowed && (!$x['recipients'] || !in_array($row['step'],['Bot_Blocked','banned'],true)))
                $matched[]=(int)$row['userid'];
        }
        $count=achbotAudienceCount($db,$definition,$now,0,$x['recipients']);
        if ($ids!==$matched || $count!==count($ids)) throw new RuntimeException('audience_individual_set_mismatch');
        sort($ids);$result[]=$ids;
    }
} elseif ($x['op']==='facts') {
    $result=[];
    foreach ($x['definitions'] as $definition) {
        $facts=[];
        achbotAudienceVisit($db,$definition,$now,[],static function(array $page)use(&$facts):bool {
            foreach ($page as $r) $facts[$r['userid']]=$r['matched'];return true;
        });
        foreach ($db->query('SELECT id,userid FROM users') as $r) {
            $db->begin_transaction();
            try {
                if (achbotAudienceMatchFact($db,(int)$r['id'],$definition,$now,true)!==$facts[(int)$r['userid']])
                    throw new RuntimeException('advanced_history_locked_mismatch');
            } finally {$db->rollback();}
        }
        $result[]=array_map(static fn($uid)=>$facts[$uid],$x['users']);
    }
} elseif ($x['op']==='history_values') {
    $result=[];
    foreach ($x['definitions'] as $definition) {
        $values=achbotAudienceActivityValues($db,$definition,$now,$x['users'],false);
        foreach ($x['users'] as $uid) {
            $db->begin_transaction();
            try {
                $db->query('SELECT id FROM users WHERE userid='.(int)$uid.' FOR UPDATE');
                $actual=achbotAudienceActivityValues($db,$definition,$now,[$uid],true);
                if ($actual[$uid]!==$values[$uid]) throw new RuntimeException('history_exact_locked_mismatch');
            } finally {$db->rollback();}
        }
        $result[]=array_map(static fn($uid)=>$values[$uid],$x['users']);
    }
} elseif ($x['op']==='lifecycle_editor') {
    require_once $root.'/src/Finance/PromotionGuidedEditor.php';
    if (!in_array('service_lifecycle',achbotPromoGuideMetricCategories()['activity'][1],true))
        throw new RuntimeException('lifecycle_metric_not_discoverable');
    $f=achbotRichConditionStart('service_lifecycle');
    $controls=static function() use($db,&$f,$now):array {
        return array_column(achbotRichConditionView($db,$f,$now)[2],1);
    };
    $act=static function(string $a,string $expected='stay')use($db,&$f,$now,$controls):void {
        if (!in_array($a,$controls(),true)||achbotRichConditionAction($db,$f,$a,$now)!==$expected)
            throw new RuntimeException('lifecycle_editor_action_'.$a);
    };
    $act('rich_basis');$act('rich_pick_event');
    $act('rich_status');$act('rich_pick_refunded');
    $act('rich_routes');$act('rich_pick_buy');$act('rich_pick_renew');$act('rich_done');
    $act('rich_operator');$act('rich_pick_at_least');$act('rich_value');
    achbotRichConditionInput($f,'2',$now);
    $act('rich_period');$act('rich_rolling');achbotRichConditionInput($f,'7d',$now);
    $act('rich_confirm','commit');
    $event=achbotRichConditionResult($f);
    $act('rich_basis');$act('rich_pick_current');
    if (array_intersect(['rich_period','rich_confirm'],$controls()))
        throw new RuntimeException('lifecycle_current_inherited_event');
    $act('rich_status');$act('rich_pick_partial_retained');$act('rich_value');
    achbotRichConditionInput($f,'1',$now);$act('rich_confirm','commit');
    $current=achbotRichConditionResult($f);
    if (!in_array('payment_lifecycle',achbotPromoGuideMetricCategories()['activity'][1],true))
        throw new RuntimeException('payment_lifecycle_metric_not_discoverable');
    $f=achbotRichConditionStart('payment_lifecycle');
    $act('rich_basis');$act('rich_pick_event');$act('rich_status');$act('rich_pick_credited');
    $act('rich_routes');$act('rich_pick_topup');$act('rich_done');
    $act('rich_payment_methods');$act('rich_payment_toggle_manual_usdt');$act('rich_done');
    $act('rich_payment_networks');$act('rich_payment_toggle_trc20');$act('rich_done');
    $act('rich_operator');$act('rich_pick_at_least');$act('rich_value');
    achbotRichConditionInput($f,'1',$now);
    $act('rich_period');$act('rich_rolling');achbotRichConditionInput($f,'7d',$now);
    $act('rich_confirm','commit');
    $result=[$event,$current,achbotRichConditionResult($f)];
} elseif ($x['op']==='roundtrip') {
    require_once $root.'/src/Finance/PromotionEditor.php';
    $result=[];
    foreach ($x['definitions'] as $definition) $result[]=achbotPromotionInputAudience(achbotPromotionAudienceInputText($definition),$now);
} elseif ($x['op']==='parse_text') {
    require_once $root.'/src/Finance/PromotionEditor.php';
    $result=[];
    foreach ($x['texts'] as $text) {
        try {$result[]=achbotPromotionInputAudience($text,$now);}
        catch (InvalidArgumentException|DomainException $e) {$result[]=['rejected'=>$e->getMessage()];}
    }
} elseif ($x['op']==='guided_check') {
    require_once $root.'/src/Finance/PromotionGuidedEditor.php';
    $rule=achbotPromotionAdminRule($db,$x['rule'],'campaign');
    $draft=achbotPromotionAdminDraft($rule,'campaign',time());
    $draft['config']['segments']=$x['proposed'];
    $e=['draft'=>$draft,'token'=>str_repeat('a',16),'guide'=>['screen'=>'tree','field'=>'audience','section'=>'scope','path'=>[]]];
    if (achbotPromoGuideAction($db,$e,'check_user',time()) ||
        achbotPromoGuideInput($e,(string)$x['uid'],time()))
        throw new RuntimeException('fixture_check_wrote');
    $result=['views'=>[],'oracle'=>[]];
    // Actual guided check view, including the existing pagination controls.
    do {
        [$body,$keyboard]=achbotPromoGuideView($db,$e);
        $result['views'][]=$body;
        $next=null;
        foreach (json_decode($keyboard,true,512,JSON_THROW_ON_ERROR)['inline_keyboard'] as $row)
            foreach ($row as $button)
                if (preg_match('/^promoG_[a-f0-9]{16}_(checkpage_([0-9]+))$/D',$button['callback_data'],$m) &&
                    (int)$m[2]>($e['guide']['after']??0)) $next=$m[1];
        if ($next!==null && achbotPromoGuideAction($db,$e,$next,time())) throw new RuntimeException('fixture_check_wrote');
    } while ($next!==null);
    // Independently evaluate each authored probe with the native single
    // condition evaluator, not the new explanatory traversal.
    $row=(int)achbotProviderRow($db,'SELECT id FROM users WHERE userid=?','i',[$x['uid']])['id'];
    $result['oracle']=achbotAudienceConsistent($db,false,static function() use($db,$row,$x):array {
        $out=[];
        foreach ($x['probes'] as $probe) {
            $matched=achbotAudienceMatchFact($db,$row,$probe['node'],time());
            $out[]=['matched'=>$matched,'line'=>\AchBot\Presentation\AdminRich\conditionPrefix($probe['prefix']).
                achbotPromoGuideNodeLabel($probe['node'],true).' — '.achbotPromoGuideCheckResult($matched)];
        }
        return $out;
    });
} elseif ($x['op']==='hold') {
    $db->begin_transaction();
    $db->query('SELECT id FROM users WHERE userid=1001 FOR UPDATE');
    if (!achbotAudienceMatches($db,1001,$x['definition'],$now,true))
        throw new RuntimeException('expected locked match');
    echo "LOCKED\n";flush();
    $deadline=microtime(true)+15;
    while (!is_file($x['release']) && microtime(true)<$deadline) usleep(10000);
    if (!is_file($x['release'])) throw new RuntimeException('fixture_release_missing');
    $db->rollback();$result=true;
} elseif ($x['op']==='invalid') {
    $result=[];
    foreach ($x['definitions'] as $definition) {
        try {achbotAudienceValidate($definition,$now);$result[]=false;}
        catch (InvalidArgumentException|TypeError|DomainException $e) {$result[]=true;}
    }
} elseif ($x['op']==='segment') {
    $db->begin_transaction();
    try {
        $result=achbotSegmentWriteLocked($db,$x['actor'],9001,$x['id']??null,$x['expected']??null,
            $x['title'],$x['definition'],$now,$x['archive']??false);
        $db->commit();
    } catch (DomainException $e) {$db->rollback();$result=['denied'=>$e->getMessage()];}
    catch (InvalidArgumentException $e) {$db->rollback();$result=['denied'=>$e->getMessage()];}
} elseif ($x['op']==='segment_read') {
    $result=achbotSegmentRead($db,$x['id'],$now);
} elseif ($x['op']==='graph_measure') {
    $result=[];
    foreach ([false,true] as $locked) {
        $before=mysqli_get_connection_stats($db);$start=hrtime(true);
        $graph=achbotAudienceConsistent($db,$locked,static fn()=>achbotSegmentResolveGraph($db,$x['definition'],$now,$locked));
        $after=mysqli_get_connection_stats($db);
        $result[]=['seconds'=>(hrtime(true)-$start)/1e9,'peak_bytes'=>memory_get_peak_usage(true),
            'queries'=>$after['com_stmt_execute']-$before['com_stmt_execute'],
            'groups'=>count($graph['definition']['groups']),
            'digest'=>hash('sha256',json_encode($graph,JSON_THROW_ON_ERROR|JSON_UNESCAPED_SLASHES|JSON_UNESCAPED_UNICODE))];
    }
} elseif ($x['op']==='segment_admin') {
    $result=achbotSegmentAdminRecord($db,$x['id'],$now);
} elseif ($x['op']==='segment_restore') {
    $db->begin_transaction();
    try {
        achbotSegmentRestoreLocked($db,9001,9001,$x['id'],$x['expected'],$now);
        $db->commit();$result=achbotSegmentRead($db,$x['id'],$now);
    } catch (DomainException $e) {$db->rollback();$result=['denied'=>$e->getMessage()];}
} elseif ($x['op']==='segment_dependencies') {
    require_once $root.'/src/Finance/PromotionAdministration.php';
    $result=achbotPromotionSegmentDependencies($db,$x['id'],$now);
} elseif ($x['op']==='segment_preview') {
    require_once $root.'/src/Finance/PromotionDrafts.php';
    $result=achbotAudienceConsistent($db,false,static fn()=>achbotPromotionDraftFacts($db,
        ['state'=>'open','draft_key'=>'fixture','revision'=>'fixture',
        'draft'=>['mode'=>'segment','id'=>null,'revision'=>null,'title'=>'Preview','definition'=>$x['definition']]],
        9001,'apply',$now,false));
} elseif ($x['op']==='large_scope') {
    // Exact compact oracle on the same fixture facts. Padding IDs have
    // no matching orders/plans. Real scope IDs lie in different partitions.
    $small=['servers'=>[2,3],'plans'=>[11,12,13],'categories'=>[5,6]];
    $big=['servers'=>array_merge([2],range(100000,132997),[3]),
        'plans'=>array_merge([11],range(200000,232996),[12,13]),'categories'=>[5,6]];
    $facts=static function(array $d,bool $locked=false) use($db,$now):array {
        $rows=[];
        achbotAudienceVisit($db,$d,$now,[],static function(array $page) use(&$rows):bool {
            foreach ($page as $r) $rows[$r['userid']]=$r['matched'];
            return true;
        },$locked);
        return $rows;
    };
    $result=[];
    foreach (['stored','no_stored','valid','no_valid','expired','expired_without_valid','expiring'] as $status) {
        $a=['kind'=>'subscription','status'=>$status,'scope'=>$small];
        $b=array_replace($a,['scope'=>$big]);
        if ($status==='expiring') {$a['days']=7;$b['days']=7;}
        if (count(achbotAudienceCompile($b,$now)[1])<=65535)
            throw new RuntimeException('fixture_scope_not_oversized');
        $oracle=$facts($a);
        $observed=$facts($b);
        if ($oracle!==$observed || achbotAudienceCount($db,$b,$now)!==count(array_filter($oracle)))
            throw new RuntimeException('fixture_scope_set_mismatch_'.$status);
        $result[$status]=array_keys(array_filter($observed));
        if ($status==='expired_without_valid') {
            $db->begin_transaction();
            try {
                if ($facts($b,true)!==$oracle ||
                    achbotAudienceMatches($db,1001,$b,$now,true) ||
                    !achbotAudienceMatches($db,2004,$b,$now,true))
                    throw new RuntimeException('fixture_scope_locked_mismatch');
            } finally {$db->rollback();}
        }
    }
} elseif ($x['op']==='large_identity') {
    $ids=array_merge([1001,2001],range(100000,165531)); // exactly 65,534 parameters
    $leaf=['kind'=>'users','ids'=>$ids];
    if (!isset(achbotAudienceExecutionPlan($leaf,$now,false,1)['compiled']) ||
        isset(achbotAudienceExecutionPlan($leaf,$now,false,2)['compiled']))
        throw new RuntimeException('fixture_parameter_overhead');
    $result=['overhead'=>achbotAudienceEligiblePage($db,$leaf,$now,0,'buyer')];
    $d=['kind'=>'all','conditions'=>[$leaf,['kind'=>'registered','operator'=>'at_least','days'=>1]]];
    $result['all']=achbotAudienceEligiblePage($db,$d,$now,0,'');
    $result['after']=achbotAudienceEligiblePage($db,$d,$now,1001,'');
    $result['search_same_row']=achbotAudienceEligiblePage($db,$d,$now,0,'needle');
    $result['search_numeric']=achbotAudienceEligiblePage($db,$d,$now,0,'۲۰۰۱');
    $d['conditions'][]=['kind'=>'agent','value'=>true];
    $result['and_no_cross_row']=achbotAudienceMatches($db,2001,$d,$now);
    $result['and_no_cross_row_page']=achbotAudienceEligiblePage($db,$d,$now,0,'2001');
} elseif ($x['op']==='measure') {
    $query=['where'=>'u.userid BETWEEN ? AND ?','params'=>[$x['first'],$x['last']]];
    $result=[];
    foreach ($x['definitions'] as $definition) {
        $digest=hash_init('sha256');$counts=['true'=>0,'false'=>0,'unknown'=>0];$pages=0;
        $before=mysqli_get_connection_stats($db);$cpuBefore=getrusage();$start=hrtime(true);
        achbotAudienceVisit($db,$definition,$now,$query,static function(array $page) use(&$counts,&$pages,$digest):bool {
            ++$pages;
            foreach ($page as $row) {
                $state=match($row['matched']) {true=>'true',false=>'false',null=>'unknown'};
                ++$counts[$state];
                hash_update($digest,$row['userid'].':'.$state."\n");
            }
            return true;
        });
        $seconds=(hrtime(true)-$start)/1e9;$after=mysqli_get_connection_stats($db);$cpuAfter=getrusage();
        $cpu=0;
        foreach (['utime','stime'] as $kind)
            $cpu+=($cpuAfter['ru_'.$kind.'.tv_sec']-$cpuBefore['ru_'.$kind.'.tv_sec'])+
                ($cpuAfter['ru_'.$kind.'.tv_usec']-$cpuBefore['ru_'.$kind.'.tv_usec'])/1e6;
        $traffic=[];
        foreach (['com_stmt_execute','com_query','bytes_sent','bytes_received'] as $key)
            $traffic[$key]=(int)$after[$key]-(int)$before[$key];
        $count=achbotAudienceCountWhere($db,$definition,$now,$query);
        if ($count!==$counts['true']) throw new RuntimeException('measure_count_mismatch');
        $result[]=['counts'=>$counts,'digest'=>hash_final($digest),'pages'=>$pages,'seconds'=>$seconds,
            'peak_bytes'=>memory_get_peak_usage(true),'php_cpu_seconds'=>$cpu,'sql'=>$traffic];
    }
} elseif ($x['op']==='ratio') {
    $result=[];
    foreach ($x['cases'] as $case) $result[]=achbotPromotionRatio(...$case);
} elseif ($x['op']==='benefits') {
    $result=[];
    foreach ($x['cases'] as $case) {
        try {$result[]=achbotPromotionBenefits($case[0],$case[1],$case[2]*86400,$case[3]*1073741824);}
        catch (DomainException|InvalidArgumentException $e) {$result[]=$e->getMessage();}
    }
} elseif ($x['op']==='benefit_patterns') {
    require_once $root.'/src/Finance/PromotionEditor.php';
    $result=[];
    foreach ($x['cases'] as [$mode,$pattern,$base,$cap]) {
        try {
            $terms=['mode'=>$mode,'config'=>['routes'=>['standard'],'benefit_pattern'=>$pattern],'max'=>$cap];
            $selected=achbotBenefitPatternResolve($terms,$base);
            $result[]=['selected'=>$selected,'money'=>achbotBenefitPatternMoney($terms,$selected)];
        } catch (DomainException|InvalidArgumentException $e) {$result[]=$e->getMessage();}
    }
    $result[]=achbotBenefitPatternThresholdLabel(PHP_INT_MAX,'quantity');
} elseif ($x['op']==='routes') {
    $result=[];
    foreach ($x['cases'] as $case) {
        try {achbotPromotionValidateRoutes(...$case);$result[]=true;}
        catch (DomainException|InvalidArgumentException $e) {$result[]=$e->getMessage();}
    }
    $result[]=[achbotPromotionRoute(['kind'=>'BUY','variant'=>'standard']),
        achbotPromotionRoute(['kind'=>'BUY','variant'=>'custom']),
        achbotPromotionRoute(['kind'=>'RENEW']),achbotPromotionRoute(['kind'=>'RENEW'],true),
        achbotPromotionRoute(['kind'=>'ADD_VOLUME']),achbotPromotionRoute(['kind'=>'ADD_TIME'])];
} else throw new RuntimeException('unknown_fixture_op');
echo json_encode($result,JSON_THROW_ON_ERROR);
'''

def activity(metrics,measure,operator,value,**kw):
    return dict(kind='activity',metrics=metrics,measure=measure,operator=operator,value=value,**kw)

def verify_full_success_activity(run,sql,now,day):
    """Independently authored original rows, including unknowns and a
    partial refund. The Native lifecycle suite separately proves real writes."""
    users=list(range(21001,21007))
    owner_list=','.join(map(str,users))
    sql("INSERT INTO users(userid,name,username,date) VALUES "+','.join(
        f"({uid},'Verified service fixture','','{now-100*day}')" for uid in users))
    def original(uid,kind,route,price,qty=1,days=1,stage='completed',old=False,partial=False,bad=None,plan=11):
        ref=f'full-fixture-{uid}-{kind}-{route}-{stage}-{bad or "valid"}-{days}-{int(old)}-{int(partial)}'
        owner=int(sql(f'SELECT id FROM users WHERE userid={uid}'))
        request=dict(kind=kind,price=price,quantity=qty,server_id=2,plan_id=plan,order_id=0 if kind=='BUY' else 987)
        quote=dict(request=request,target=dict(provider='fixture',physical='fixture-physical'))
        payload=json.dumps(quote,separators=(',',':'))
        digest=hashlib.sha256(payload.encode()).hexdigest() if bad!='hash' else '0'*64
        sql(f"""INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
            VALUES ('{route}','{ref}',{owner},{uid},'{kind}',UNHEX('{payload.encode().hex()}'),'{digest}',{price},'awaiting_funds',
            DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-100*day} SECOND),NOW(6))""")
        op=int(sql(f"SELECT id FROM service_operations WHERE command_ref='{ref}'"))
        debit='NULL';refund='NULL'
        if price:
            delta=price if bad!='debit' else price+1
            sql(f"""INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at)
                VALUES ('service_debit','{op}',0,{owner},{uid},-{delta},{delta},0,0,NOW(6))""")
            debit=sql(f"SELECT id FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")
        if partial:
            sql(f"""INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at)
                VALUES ('service_refund','{op}',0,{owner},{uid},50,0,50,9001,NOW(6))""")
            refund=sql(f"SELECT id FROM wallet_entries WHERE source_kind='service_refund' AND source_ref='{op}'")
        at='NULL' if old or partial or stage!='completed' else str((now-days*day)*1000000+987654)
        resolution=f",resolution_kind='refunded',resolved_by=9001,resolved_at=NOW(6),refund_entry_id={refund},cancelled_count=1" if partial else ''
        sql(f"UPDATE service_operations SET stage='{stage}',debit_entry_id={debit},reserved_count={qty if kind=='BUY' and stage!='cancelled' else 0},successful_at_us={at}{resolution} WHERE id={op}")
        return op
    try:
        buy=original(users[0],'BUY','checkout',300,qty=3,days=10)
        original(users[0],'RENEW','checkout',90,days=5)
        original(users[0],'RENEW','automatic_renewal',0,days=2)
        original(users[0],'ADD_VOLUME','checkout',40)
        original(users[0],'ADD_TIME','checkout',0)
        original(users[0],'BUY','checkout',100,qty=2,days=4,partial=True)
        original(users[0],'BUY','checkout',0,stage='funded')
        original(users[0],'BUY','checkout',0,stage='cancelled')
        original(users[1],'RENEW','checkout',50,old=True)
        original(users[3],'BUY','checkout',100,bad='hash')
        original(users[4],'BUY','checkout',100,bad='debit')
        sql(f"""INSERT INTO pays(hash_id,user_id,type,price,request_date,state,plan_id,server_id,agent_count,checkout_operation_id) VALUES
            ('full-original-linked',{users[0]},'BUY_SUB',300,{now-100*day},'paid_with_wallet',11,2,3,{buy}),
            ('full-unbound-legacy',{users[2]},'BUY_SUB',300,{now-20*day},'paid',11,2,1,NULL),
            ('full-unbound-renew',{users[2]},'RENEW_ACCOUNT',100,{now-20*day},'paid',11,2,1,NULL)""")
        all_types=['success_buy','success_manual_renew','success_auto_renew','success_volume','success_time']
        renew=['success_manual_renew','success_auto_renew']
        recent=dict(kind='rolling',seconds=7*day)
        def act(metrics,measure,value,op='exactly',**extra):
            return activity(metrics,measure,op,value,**extra)
        cases=[
            (act(all_types,'count',5),[True,False,None,None,None,False]),
            (act(all_types,'count',1,op='at_least'),[True,True,None,None,None,False]),
            (act(all_types,'sum',430),[True,False,None,None,None,False]),
            (act(['success_buy'],'quantity',3),[True,False,None,None,None,False]),
            (act(renew,'count',2),[True,False,None,False,False,False]),
            (act(renew,'streak',2),[True,None,None,False,False,False]),
            (act(['success_manual_renew'],'streak',1),[True,None,None,False,False,False]),
            (act(['success_manual_renew'],'streak',0,break_metrics=['success_auto_renew']),[True,None,None,True,True,True]),
            (act(['success_auto_renew'],'streak',1,break_metrics=['success_manual_renew']),[True,None,None,False,False,False]),
            (act(renew,'streak',2,max_gap_seconds=3*day),[True,None,None,False,False,False]),
            (act(renew,'streak',1,max_gap_seconds=3*day-1),[True,None,None,False,False,False]),
            (act(renew,'streak',0,max_gap_seconds=day),[True,None,None,True,True,True]),
            (act(renew,'streak',1,op='at_least',payment={'origins':['automatic']}),[True,None,None,False,False,False]),
            (act(renew,'streak',1,payment={'origins':['automatic']}),[None,None,None,False,False,False]),
            (act(renew,'count',2,calendar={'timezone':'UTC','start':0,'end':86400}),[True,None,None,False,False,False]),
            (act(['success_manual_renew'],'count',1),[True,True,None,False,False,False]),
            (act(['success_auto_renew'],'count',1),[True,False,None,False,False,False]),
            (act(renew,'count',0,period=recent),[False,None,None,True,True,True]),
            (act(renew,'last_time',now-2*day),[True,None,None,None,None,None]),
            (act(all_types,'count',4,period=recent),[True,None,None,None,None,False]),
            (act(['success_buy'],'count',1,scope={'servers':[2],'plans':[11],'categories':[5]}),[True,False,None,None,None,False]),
            (act(['success_buy'],'count',0,scope={'plans':[12]}),[True,True,True,None,None,True]),
            (act(['success_buy'],'count',1,period=dict(kind='absolute',**{'from':now-10*day,'to':now-10*day})),[True,False,None,None,None,False]),
            (act(['success_buy'],'count',0,period=recent),[True,True,None,None,None,True]),
            (dict(act(['success_buy'],'count',0),negated=True),[True,False,None,None,None,False]),
        ]

        def life(basis,status,value,**extra):
            return dict(kind='service_lifecycle',basis=basis,status=status,operator='exactly',value=value,**extra)
        cases += [
            (life('current','completed',5),[True,False,None,None,None,False]),
            (life('current','partial_retained',1),[True,False,None,None,None,False]),
            (life('current','refunded',1),[True,False,None,None,None,False]),
            (life('current','resolved',1),[True,False,None,None,None,False]),
            (life('current','funded',1),[True,False,None,None,None,False]),
            (life('event','funded',7),[True,False,None,None,None,False]),
            (life('current','unresolved',1),[True,False,None,None,None,False]),
            (life('current','cancelled',1),[True,False,None,None,None,False]),
            (life('event','cancelled',0,period=recent),[None,True,None,None,None,True]),
            (life('event','completed',4,period=recent),[True,None,None,None,None,False]),
            (life('event','completed',1,routes=['auto_renew']),[True,False,None,False,False,False]),
            (life('current','partial_retained',0,routes=['buy'],scope={'plans':[12]}),[True,True,True,None,None,True]),
        ]
        defs=[d for d,_ in cases];expected=[e for _,e in cases]
        before=sql('CHECKSUM TABLE users,pays,wallet_entries,service_operations')
        for collation in ('utf8mb4_general_ci','utf8mb4_unicode_ci','utf8mb4_bin'):
            got=run('facts',definitions=defs,users=users,collation=collation)
            assert got==expected,[(defs[i],v,expected[i]) for i,v in enumerate(got) if v!=expected[i]]
        # Exact numeric values reuse the same original-event scanner and
        # locks, not a guessed threshold or a second financial history.
        # A true lower-bound comparison must not turn UNKNOWN into a tier.
        values=[
            (act(all_types,'count',1,op='at_least'),[5,1,None,None,None,0]),
            (act(all_types,'sum',0),[430,50,None,None,None,0]),
            (act(['success_buy'],'quantity',0),[3,0,None,None,None,0]),
            (act(renew,'count',0),[2,1,None,0,0,0]),
            (act(renew,'streak',0),[2,None,None,0,0,0]),
            (act(renew,'streak',0,max_gap_seconds=day),[0,None,None,0,0,0]),
            (act(['success_manual_renew'],'streak',0,break_metrics=['success_auto_renew']),[0,None,None,0,0,0]),
            (act(renew,'streak',1,op='at_least',payment={'origins':['automatic']}),[None,None,None,0,0,0]),
            (act(renew,'count',0,period=recent),[2,None,None,0,0,0]),
            (act(['success_buy'],'count',0,scope={'plans':[12]}),[0,0,0,None,None,0]),
        ]
        for collation in ('utf8mb4_general_ci','utf8mb4_unicode_ci','utf8mb4_bin'):
            got=run('history_values',definitions=[d for d,_ in values],users=users,collation=collation)
            assert got==[e for _,e in values],[(values[i],v) for i,v in enumerate(got) if v!=values[i][1]]
        # The old history and new outcome can be independently composed,
        # not double-counted within one measure.
        assert run('invalid',definitions=[
            act(['buy','success_buy'],'count',1),
            act(['renew','success_auto_renew'],'count',1),
            act(['renew','success_manual_renew'],'count',1),
            act(['success_auto_renew'],'quantity',1),
            act(['success_buy','credited_topup'],'sum',1),
            act(['renew'],'streak',1),
            act(renew,'count',1,max_gap_seconds=day),
            act(renew,'streak',1,max_gap_seconds=0),
            life('current','funded',1,period=recent),
            life('event','dispatching',1),
            life('current','funded',1,routes=['unsupported']),
            life('event','completed',1,routes=['renew','renew']),
            act(renew,'count',1,break_metrics=['success_volume']),
            act(renew,'streak',1,break_metrics=['success_manual_renew']),
            act(renew,'streak',1,break_metrics=['renew']),
            act(['credited_topup'],'streak',1,break_metrics=['success_auto_renew']),
            act(renew,'count',1,calendar={'timezone':'not/a-zone'}),
            act(renew,'count',1,calendar={'timezone':'UTC','start':3600,'end':3600}),
            act(renew,'count',1,calendar={'timezone':'UTC','weekdays':[1,1]})
        ])==[True]*19
        assert sql('CHECKSUM TABLE users,pays,wallet_entries,service_operations')==before
        # A resolution's retained shape and its exact refund actor are
        # both original evidence, not merely a terminal-looking stage.
        sql(f"UPDATE wallet_entries SET actor_userid=9002 WHERE userid={users[0]} AND source_kind='service_refund'")
        assert run('facts',definitions=[life('current','partial_retained',1)],users=users)[0][0] is None
        sql(f"UPDATE wallet_entries SET actor_userid=9001 WHERE userid={users[0]} AND source_kind='service_refund'")
        assert sql('CHECKSUM TABLE users,pays,wallet_entries,service_operations')==before
    finally:
        sql(f"DELETE FROM pays WHERE user_id IN ({owner_list}); DELETE FROM service_operations WHERE userid IN ({owner_list}); DELETE FROM wallet_entries WHERE userid IN ({owner_list}); DELETE FROM users WHERE userid IN ({owner_list})")

def measure_history_scale(run,sql,now,day,fixture_rows):
    def h(metric,op,count,days=0):
        return dict(kind='history',metric=metric,operator=op,count=count,days=days)
    # A representative multi-page cohort and nontrivial scoped histories,
    # checked against a deterministic independent oracle, not just time.
    first=60000;size=4200;last=first+size-1
    before=fixture_rows()
    for start in range(first,last+1,80):
        uids=range(start,min(start+80,last+1))
        sql("INSERT INTO users(userid,name,username,date) VALUES "+",".join(
            f"({uid},'Scale fixture','','{now-120*day}')" for uid in uids))
        rows=[]
        for uid in uids:
            for i in range(12):
                stamp=0 if uid%3==2 and i==0 else now-(12-i)*day
                rows.append(f"('scale-{uid}-{i}',{uid},'BUY_SUB',{100 if uid%3!=1 else 50},{stamp},'paid',11,2,1)")
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,plan_id,server_id,agent_count) VALUES "+",".join(rows))
    scoped_history={'servers':[2],'plans':[11],'categories':[5]}
    simple=h('buy','exactly',12)
    rich=activity(['buy'],'count','exactly',12,scope=scoped_history)
    complex_def=dict(kind='all',conditions=[
        rich,activity(['buy'],'sum','at_least',1200,scope=scoped_history),
        activity(['buy'],'median_gap','exactly',day,scope=scoped_history),
        dict(activity(['buy'],'count','exactly',0,period={'kind':'rolling','seconds':30*day}),negated=True)])
    measured=run('measure',first=first,last=last,definitions=[simple,rich,complex_def])
    def expected(complex=False):
        counts={'true':0,'false':0,'unknown':0};digest=hashlib.sha256()
        for uid in range(first,last+1):
            state=('true' if not complex or uid%3==0 else ('false' if uid%3==1 else 'unknown'))
            counts[state]+=1;digest.update(f"{uid}:{state}\n".encode())
        return counts,digest.hexdigest()
    for i,observation in enumerate(measured):
        counts,digest=expected(i==2)
        assert observation['counts']==counts and observation['digest']==digest and observation['pages']==2,observation
    assert fixture_rows()==before
    return measured

def measure_delivery_scale(run,sql,now,fixture_rows):
    # Reuse the multi-page customer population from the history fixture.
    # Complete original jobs, retained recipient, advertising and legacy
    # ACK evidence, unknown delivery, and incomplete compacted history.
    # Recipient journals store UTC DATETIME; legacy bc_messages uses session time.
    first=60000;last=64199;ids=list(range(50000,50128));compacted=50128
    before=fixture_rows()
    sql("INSERT INTO send_list(id,type,title,state,audience_frozen_at,audience_snapshot,confirmed_by) VALUES "+",".join(
        f"({bid},'text','Scale delivery',3,FROM_UNIXTIME({now-86400}),'{{}}',9001)" for bid in ids+[compacted]))
    for bid in ids[:12]:
        if bid%3==0:
            sql(f"""INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
                SELECT {bid},id,userid,'acknowledged',DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3600} SECOND),DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3500} SECOND)
                FROM users WHERE userid BETWEEN {first} AND {last} AND MOD(userid,3)=0""")
        elif bid%3==1:
            sql(f"""INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until)
                SELECT {bid},id,userid,SHA2(CONCAT({bid},':',userid),256),{now-3500},{now}
                FROM users WHERE userid BETWEEN {first} AND {last} AND MOD(userid,3)=0""")
        else:
            sql(f"""INSERT INTO bc_messages(broadcast_id,userid,message_id,sent_at)
                SELECT {bid},userid,id,FROM_UNIXTIME({now-3500})
                FROM users WHERE userid BETWEEN {first} AND {last} AND MOD(userid,3)=0""")
    sql(f"""INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
        SELECT {ids[12]},id,userid,'unknown',DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3600} SECOND),DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3500} SECOND)
        FROM users WHERE userid BETWEEN {first} AND {last} AND MOD(userid,3)=2;
        INSERT INTO bc_messages(broadcast_id,userid,message_id,sent_at)
        SELECT {compacted},userid,id,FROM_UNIXTIME({now-3500}) FROM users
        WHERE userid BETWEEN {first} AND {last} AND MOD(userid,3)=0;
        UPDATE send_list SET history_summary='{{"total":4200,"counts":{{"pending":0,"sending":0,"deferred":0,"acknowledged":4200,"rejected":0,"unknown":0,"skipped":0,"cancelled":0}}}}' WHERE id={compacted}""")
    ordinary=dict(kind='broadcast_delivery',broadcasts=ids,operator='at_least',value=12)
    mixed=dict(ordinary,broadcasts=ids+[compacted,50129])
    timed=dict(ordinary,period={'kind':'rolling','seconds':7200})
    measured=[run('measure',first=first,last=last,definitions=[d])[0] for d in (ordinary,mixed,timed)]
    for i,observation in enumerate(measured):
        counts={'true':0,'false':0,'unknown':0};digest=hashlib.sha256()
        for uid in range(first,last+1):
            state='true' if uid%3==0 else ('false' if uid%3==1 and i!=1 else 'unknown')
            counts[state]+=1;digest.update(f"{uid}:{state}\n".encode())
        assert observation['counts']==counts and observation['digest']==digest.hexdigest() and observation['pages']==2,observation
    sql(f"""DELETE FROM broadcast_recipients WHERE broadcast_id BETWEEN {ids[0]} AND {compacted};
        DELETE FROM broadcast_ad_entries WHERE broadcast_id BETWEEN {ids[0]} AND {compacted};
        DELETE FROM bc_messages WHERE broadcast_id BETWEEN {ids[0]} AND {compacted};
        DELETE FROM send_list WHERE id BETWEEN {ids[0]} AND {compacted}""")
    assert fixture_rows()==before
    return measured

def measure_journal_scale(run,sql,now):
    # Reuse the same 4200 customers and 50400 originals; shape-valid
    # native journals, with all four outcomes, imported positive history,
    # malformed and missing rule evidence, and local subscription states.
    first=60000;last=64199;rule=53000
    tables=('discounts','discount_redemptions','service_operations','orders_list')
    def counts():return [sql(f'SELECT COUNT(*) FROM {table}') for table in tables]
    before=counts()
    payload='{"request":{"order_id":0,"server_id":2,"plan_id":11,"quantity":1,"kind":"BUY","price":0},"target":{"provider":"fixture","physical":"scale-account"}}'
    sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,used_by)
        VALUES ({rule},'scale-journal','percent',5,0,-1,'[60000,60001,60001]'),
        ({rule+1},'scale-malformed','percent',5,0,-1,'{{"unexpected":1}}');
        INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at,reserved_count,successful_at_us)
        SELECT 'checkout',CONCAT('scale-journal-',p.id),u.id,u.userid,'BUY','{payload}',SHA2('{payload}',256),0,
            CASE MOD(u.userid,4) WHEN 2 THEN 'funded' WHEN 3 THEN 'cancelled' ELSE 'completed' END,
            FROM_UNIXTIME({now-86400}),FROM_UNIXTIME({now-3600}),1,
            IF(MOD(u.userid,4)=0,{(now-3600)*1000000},NULL)
        FROM pays p JOIN users u ON u.userid=p.user_id WHERE p.user_id BETWEEN {first} AND {last};
        INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason)
        SELECT {rule},id,userid,CASE MOD(userid,4) WHEN 0 THEN 'consumed' WHEN 1 THEN 'restored' WHEN 2 THEN 'held' ELSE 'released' END,
            created_at,CASE WHEN MOD(userid,4) IN (0,1) THEN created_at END,
            CASE WHEN MOD(userid,4)=3 THEN updated_at END,CASE WHEN MOD(userid,4)=1 THEN updated_at END,
            CASE WHEN MOD(userid,4) IN (1,3) THEN 'fixture' END
        FROM service_operations WHERE command_kind='checkout' AND command_ref LIKE 'scale-journal-%';
        INSERT INTO orders_list(userid,token,fileid,server_id,remark,expire_date,link,amount,status,date)
        SELECT user_id,CONCAT('scale-sub-',id),11,2,CONCAT('scale-sub-',id),{now+86400},'',100,IF(MOD(user_id,3)=0,1,0),'fixture'
        FROM pays WHERE user_id BETWEEN {first} AND {last}""")
    def usage(status,**kw):return dict(kind='promotion_use',rules=[rule],status=status,operator='at_least',value=12,**kw)
    definitions=[usage('consumed'),dict(usage('ever_consumed'),rules=[rule,rule+1,rule+2]),
        usage('restored'),dict(usage('ever_consumed',period={'kind':'rolling','seconds':172800}),operator='exactly'),
        dict(kind='subscription_count',status='valid',operator='at_least',value=12),
        dict(kind='activity',metrics=['success_buy'],measure='count',operator='at_least',value=12,
             period={'kind':'rolling','seconds':7200})]
    seeded=counts()
    measured=[run('measure',first=first,last=last,definitions=[d])[0] for d in definitions]
    for i,observation in enumerate(measured):
        expected={'true':0,'false':0,'unknown':0};digest=hashlib.sha256()
        for uid in range(first,last+1):
            if i==0:state='true' if uid%4==0 else 'false'
            elif i==1:state='true' if uid%4 in (0,1) else 'unknown'
            elif i==2:state='true' if uid%4==1 else 'false'
            elif i==3:state='unknown' if uid in (60000,60001) else ('true' if uid%4 in (0,1) else 'false')
            elif i==4:state='true' if uid%3==0 else 'false'
            else:state='true' if uid%4==0 else 'unknown'
            expected[state]+=1;digest.update(f"{uid}:{state}\n".encode())
        assert observation['counts']==expected and observation['digest']==digest.hexdigest() and observation['pages']==2,observation
    assert counts()==seeded
    sql(f"""DELETE FROM discount_redemptions WHERE discount_id={rule};
        DELETE FROM service_operations WHERE command_kind='checkout' AND command_ref LIKE 'scale-journal-%';
        DELETE FROM discounts WHERE id IN ({rule},{rule+1});
        DELETE FROM orders_list WHERE userid BETWEEN {first} AND {last} AND token LIKE 'scale-sub-%'""")
    assert counts()==before
    return measured

def measure_graph_scale(run,sql,fixture_rows):
    # Wide nested graph with shared descendants, a forward sibling edge,
    # missing and archived dependencies. Independent source-revision oracle.
    before=fixture_rows()
    direct=list(range(50000,50600));shared=list(range(51000,51024));missing=52000
    def ref(*ids):return dict(kind='segment_ref',segments=list(ids))
    sources={sid:dict(kind='users',ids=[1001]) for sid in shared}
    for i,sid in enumerate(direct):
        sources[sid]=dict(kind='all',conditions=[ref(shared[i%24]),ref(shared[(i+1)%24])])
    sources[direct[0]]['conditions'].append(ref(direct[-1]))
    definition=ref(*reversed(direct),missing)
    archived=shared[-1]
    ordered=sorted(sources)
    def js(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
    token='fixture-graph-revision'
    for start in range(0,len(ordered),80):
        rows=[f"({sid},'Group {sid}','{js(sources[sid])}','{token}',"+
              ("FROM_UNIXTIME(1790000000)" if sid==archived else "NULL")+")"
              for sid in ordered[start:start+80]]
        sql("INSERT INTO customer_segments(id,title,definition,revision,archived_at) VALUES "+",".join(rows))
    all_ids=sorted(ordered+[missing])
    groups={str(sid):None if sid in (archived,missing) else sources[sid] for sid in all_ids}
    deps=[{'id':sid,'revision':None if sid in (archived,missing) else
        hashlib.sha256(js([sid,token,f'Group {sid}',sources[sid],None]).encode()).hexdigest()} for sid in all_ids]
    expected={'definition':{'kind':'segment_frozen','root':definition,'groups':groups},'dependencies':deps}
    digest=hashlib.sha256(js(expected).encode()).hexdigest()
    after_seed=fixture_rows()
    measured=run('graph_measure',definition=definition)
    assert all(row['groups']==len(all_ids) and row['digest']==digest for row in measured),measured
    assert fixture_rows()==after_seed
    sql(f"DELETE FROM customer_segments WHERE id BETWEEN {direct[0]} AND {shared[-1]}")
    assert fixture_rows()==before
    return measured

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    parser.add_argument('--history-scale-only',action='store_true',help='Qualify the multi-page history fixture independently of earlier scenarios')
    parser.add_argument('--graph-scale-only',action='store_true',help='Qualify the wide graph read independently')
    args=parser.parse_args()
    cases=[]
    now=1_790_000_000
    day=86400
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        driver=w/'audience.php';driver.write_text(DRIVER)
        base=['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB]
        def command(op,**kw):
            return base+[json.dumps(dict(op=op,now=now,**kw))]
        def run(op,**kw):
            p=subprocess.run(command(op,**kw),env=env,capture_output=True,text=True,timeout=120 if op in ('large_scope','large_identity') else 35)
            assert p.returncode==0,(op,p.stdout[-2000:],p.stderr[-3000:])
            return json.loads(p.stdout)
        sql("UPDATE users SET date='"+str(now-100*day)+"' WHERE userid=1001")
        sql(f"""INSERT INTO users(userid,name,username,wallet,date,is_agent,step,refered_by,freetrial) VALUES
            (2001,'buyer','buyer',90000,'{now-90*day}',0,'none',1001,NULL),
            (2002,'recent','recent',1000,'{now-2*day}',1,'none',NULL,NULL),
            (2003,'unknown','unknown',0,'not-a-date',0,'none',NULL,'used'),
            (2004,'expired','expired',-500,'{now-180*day}',0,'none',NULL,'reserved'),
            (2005,'blocked','blocked',0,'{now-80*day}',1,'banned',NULL,NULL),
            (2006,'unlimited','unlimited',0,'{now-80*day}',0,'none',NULL,NULL),
            (2007,'legacy','legacy',0,'{now-80*day}',0,'none',NULL,NULL),
            (2008,'funded','funded',0,'{now-80*day}',0,'none',NULL,NULL);
            INSERT INTO pays(hash_id,user_id,type,price,request_date,state,checkout_draft_context) VALUES
            ('older',1001,'BUY_SUB',1000,{now-90*day},'paid',NULL),
            ('older2',2001,'BUY_SUB',2000,{now-60*day},'paid',NULL),
            ('recent1',2002,'BUY_SUB',3000,{now-day},'paid',NULL),
            ('topup',2001,'INCREASE_WALLET',80000,{now-day},'paid',NULL),
            ('unknown-date',2007,'BUY_SUB',2000,0,'paid',NULL),
            ('no-fund',2004,'BUY_SUB',500,{now-day},'expired','{{"version":1}}'),
            ('merely-waiting',2003,'BUY_SUB',500,{now-day},'pending','{{"version":1}}'),
            ('uncertain',2003,'BUY_SUB',500,{now-day},'expired_have_sent','{{"version":1}}');
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES (11,5,2,'Fixture',2592000,2147483648,100,'',1,'fixture','[2]'),(12,6,3,'Other',2592000,2147483648,100,'',1,'fixture','[2]');
            INSERT INTO orders_list(id,userid,token,fileid,server_id,remark,expire_date,link,amount,status,date) VALUES
            (11,1001,'a',11,2,'old',{now-1},'',100,1,'fixture'),
            (12,2001,'b',11,2,'valid',{now+5*day},'',100,1,'fixture'),
            (13,2004,'c',12,3,'expired',{now-1},'',100,0,'fixture'),
            (14,2005,'d',11,2,'blocked',{now+2*day},'',100,1,'fixture'),
            (15,2006,'e',11,2,'unlimited',0,'',100,1,'fixture');
        """)
        def h(metric,op,count,days=0):return dict(kind='history',metric=metric,operator=op,count=count,days=days)
        def sub(status,**kw):return dict(kind='subscription',status=status,**kw)
        ids=[1001,2001,2002,2003,2004,2005,2006,2007,2008]
        scope=dict(kind='users',ids=ids)
        def scoped(definition):return dict(kind='all',conditions=[scope,definition])
        defs=[
            h('buy','at_least',1),h('buy','exactly',0,45),
            dict(kind='all',conditions=[dict(kind='registered',operator='at_least',days=30),
                h('buy','at_least',1),h('buy','exactly',0,45)]),
            dict(kind='any',conditions=[dict(kind='agent',value=True),sub('expired_without_valid')]),
            h('topup','at_least',1,10),
            sub('stored'),sub('valid'),sub('expired_without_valid'),
            sub('expiring',days=7),sub('valid',scope={'servers':[2],'categories':[5],'plans':[11]}),
            dict(kind='wallet',operator='at_most',amount=-1),dict(kind='referred',referrer=1001),
            dict(kind='trial_received'),dict(kind='abandoned_buy'),
            dict(kind='net_spend',operator='at_least',amount=2000),
            dict(kind='net_spend',operator='exactly',amount=0,days=45),
        ]
        expected=[[1001,2001,2002,2007],[1001,2001,2003,2004,2005,2006,2008],[1001,2001],
            [1001,2002,2004,2005],[2001],[1001,2001,2004,2005,2006],[2001,2005,2006],
            [1001,2004],[2001,2005],[2001,2005,2006],[2004],[2001],[],[2004],
            [2001,2002,2007],[1001,2001,2003,2004,2005,2006,2008]]
        def fixture_rows():
            return [sql(f'SELECT COUNT(*) FROM {table}') for table in
                    ('customer_segments','send_list','broadcast_recipients')]
        if args.graph_scale_only:
            print(json.dumps({'status':'PASS','complete':True,'cases':1,'graph_measurements':measure_graph_scale(run,sql,fixture_rows),
                'external_requests':0,'production_mutations':0}))
            return
        if args.history_scale_only:
            result={'status':'PASS','complete':True,'cases':3,
                'scenarios':['audience_multi_page_scoped_history_benchmark_complete_digest','audience_multi_page_delivery_benchmark_complete_digest',
                    'audience_multi_page_journal_subscription_count_benchmark_complete_digest'],
                'history_measurements':measure_history_scale(run,sql,now,day,fixture_rows),
                'delivery_measurements':measure_delivery_scale(run,sql,now,fixture_rows),
                'journal_measurements':measure_journal_scale(run,sql,now),
                'external_requests':0,'production_mutations':0}
            if args.report:args.report.write_text(json.dumps(result))
            print(json.dumps(result))
            return
        before=fixture_rows()
        all_members=run('sets',definitions=list(map(scoped,defs)),recipients=False)
        assert all_members==expected,(all_members,expected)
        service_members=run('sets',definitions=list(map(scoped,defs)),recipients=True)
        assert service_members==[[v for v in group if v!=2005] for group in expected]
        assert fixture_rows()==before
        cases.extend(['individual_locked_and_set_selection_same_facts_and_keyset','count_zero_window_unknown_and_registration_composition',
            'stored_local_valid_expiring_unlimited_and_exact_multi_scope','net_sales_excludes_topups_and_unknown_windows',
            'reserved_trial_not_delivered_and_only_proven_abandoned','recipient_moderation_independent_from_financial_membership'])
        assert run('invalid',definitions=[
            {'kind':'all','conditions':[]},{'kind':'users','ids':[]},{'kind':'users','ids':['1 OR 1']},
            {'kind':'history','metric':'buy','operator':'OR 1=1','count':0},
            {'kind':'subscription','status':'valid','scope':{'servers':[]}},
            {'kind':'history','metric':'buy','operator':'exactly','count':0,'days':2**63-1},
            {'kind':'everyone','ignore':True}])==[True]*7
        cases.append('malformed_policy_never_broadens_audience')
        # Full tri-state NOT and selected successful activity share the
        # exact native page/locked-single/admission paths.
        sql(f"""INSERT INTO pays(hash_id,user_id,type,price,request_date,state,plan_id,server_id,agent_count) VALUES
            ('renew1',1001,'RENEW_ACCOUNT',1500,{now-50*day},'paid',11,2,0),
            ('buy2',1001,'BUY_SUB',2500,{now-20*day},'paid',11,2,3),
            ('other-plan',2001,'BUY_SUB',3000,{now-20*day},'paid',12,3,1)""")
        rolling=dict(kind='rolling',seconds=70*day)
        absolute=dict(kind='absolute',**{'from':now-60*day,'to':now-20*day})
        new=[
            (dict(h('buy','exactly',0,45),negated=True),[1001,2001,2002]),
            (dict(kind='any',conditions=[h('buy','exactly',0,45),dict(kind='agent',value=True)],negated=True),[1001,2001]),
            (activity(['buy','renew'],'count','at_least',3),[1001]),
            (activity(['buy','renew'],'count','exactly',2,period=rolling),[1001,2001]),
            (activity(['buy','renew'],'count','exactly',2,period=absolute),[1001,2001]),
            (activity(['buy'],'quantity','at_least',4),[1001]),
            (activity(['buy','renew'],'sum','exactly',5000),[1001,2001]),
            (activity(['buy','renew'],'mean','at_most',2000),[1001,2007]),
            (activity(['buy','renew'],'first_age','at_least',80*day),[1001]),
            (activity(['buy','renew'],'last_age','between',20*day,upper=21*day),[1001,2001]),
            (activity(['buy','renew'],'last_gap','exactly',30*day),[1001]),
            (activity(['buy','renew'],'mean_gap','exactly',35*day),[1001]),
            (activity(['buy','renew'],'median_gap','exactly',35*day),[1001]),
            (activity(['buy'],'count','at_least',1,scope={'servers':[2],'plans':[11],'categories':[5]}),[1001]),
            (activity(['topup'],'sum','exactly',80000),[2001]),
        ]
        # 2007 has an undated historical paid original: a time-bounded
        # count/age/interval is unknown, but all-time value is retained.
        out=run('sets',definitions=[scoped(d) for d,_ in new],recipients=False)
        assert out==[v for _,v in new],(out,[v for _,v in new])
        out=run('sets',definitions=[scoped(d) for d,_ in new],recipients=True)
        assert out==[[i for i in v if i!=2005] for _,v in new],out
        assert run('invalid',definitions=[
            dict(kind='everyone',negated=False),dict(kind='everyone',negated='true'),
            activity(['buy','buy'],'count','at_least',1),
            activity(['buy','topup'],'sum','at_least',1),
            activity(['buy'],'count','between',3,upper=2),
            activity(['buy'],'count','at_least',1,period={'kind':'rolling','seconds':0})
        ])==[True]*6
        cases.append('advanced_activity_measures_and_negation_match_set_and_locked_individual')
        verify_full_success_activity(run,sql,now,day)
        cases.append('full_success_history_original_routes_scope_time_net_quantity_and_unknown')
        assert run('lifecycle_editor')==[
            dict(kind='service_lifecycle',basis='event',status='refunded',routes=['buy','renew'],
                 operator='at_least',value=2,period=dict(kind='rolling',seconds=7*day)),
            dict(kind='service_lifecycle',basis='current',status='partial_retained',routes=['buy','renew'],
                 operator='at_least',value=1),
            dict(kind='payment_lifecycle',basis='event',status='credited',routes=['topup'],
                 payment=dict(methods=['manual_usdt'],networks=['TRC20']),operator='at_least',value=1,
                 period=dict(kind='rolling',seconds=7*day)),
        ]
        cases.append('service_lifecycle_current_event_resolution_and_editor')
        assert run('invalid',definitions=[
            dict(kind='payment_lifecycle',basis='current',status='credited',operator='at_least',value=1,period=rolling),
            dict(kind='payment_lifecycle',basis='event',status='receipt_review',operator='at_least',value=1),
            dict(kind='payment_lifecycle',basis='event',status='credited',operator='at_least',value=1,payment=dict(origins=['wallet'])),
            dict(kind='payment_lifecycle',basis='event',status='credited',operator='at_least',value=1,routes=['auto_renew'])
        ])==[True]*4
        cases.append('payment_lifecycle_typed_editor_and_invalid_boundary')
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,used_by,title) VALUES
          (101,'old-history','percent',5,{now+day},10,'[1001,"1001",2001]','Old'),
          (102,'bad-history','percent',5,{now+day},10,'{{"unexpected":1}}','Invalid');
          INSERT INTO send_list(id,type,title,state,audience_frozen_at,audience_snapshot,confirmed_by) VALUES
          (101,'text','Observed',3,FROM_UNIXTIME({now-day}),'{{"kind":"everyone"}}',9001),
          (102,'text','Compacted',3,FROM_UNIXTIME({now-day}),'{{"kind":"everyone"}}',9001);
          INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
          SELECT 101,id,userid,CASE WHEN userid=1001 THEN 'acknowledged' ELSE 'unknown' END,
            DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3600} SECOND),DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3500} SECOND) FROM users WHERE userid IN (1001,2001);
          INSERT INTO bc_messages(broadcast_id,userid,message_id,sent_at) VALUES
          (102,1001,101,FROM_UNIXTIME({now-3500}));
          UPDATE send_list SET history_summary='{{"total":2,"counts":{{"pending":0,"sending":0,"deferred":0,"acknowledged":2,"rejected":0,"unknown":0,"skipped":0,"cancelled":0}}}}' WHERE id=102;
          INSERT INTO send_list(id,type,title,state,audience_frozen_at,audience_snapshot,confirmed_by) VALUES
          (103,'text','Conflicting ACK',3,FROM_UNIXTIME({now-day}),'{{"kind":"everyone"}}',9001),
          (104,'text','Historical ACK',3,FROM_UNIXTIME({now-day}),'{{"kind":"everyone"}}',9001),
          (105,'text','Complete summary',3,FROM_UNIXTIME({now-day}),'{{"kind":"everyone"}}',9001);
          INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
          SELECT 103,id,userid,'unknown',DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3600} SECOND),DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3500} SECOND) FROM users WHERE userid=1001;
          INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until)
          SELECT 103,id,userid,SHA2(CONCAT('conflict:',userid),256),{now-3500},{now}
          FROM users WHERE userid=1001;
          INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until)
          SELECT 104,id,userid,SHA2(CONCAT('source-precedence:',userid),256),{now-2*day},{now}
          FROM users WHERE userid IN (1001,2001);
          INSERT INTO broadcast_ad_entries(broadcast_id,user_row_id,userid,token_sha256,ack_at,track_until)
          SELECT 104,id+100000,userid,SHA2(CONCAT('historical-duplicate:',userid),256),{now-3600},{now}
          FROM users WHERE userid=1001;
          INSERT INTO bc_messages(broadcast_id,userid,message_id,sent_at) VALUES
          (104,1001,104,FROM_UNIXTIME({now-3500}));
          INSERT INTO broadcast_recipients(broadcast_id,user_row_id,userid,delivery_state,attempted_at,resolved_at)
          SELECT 105,id,userid,'acknowledged',DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3600} SECOND),DATE_ADD('1970-01-01 00:00:00',INTERVAL {now-3500} SECOND)
          FROM users WHERE userid=2002;
          UPDATE send_list SET history_summary='{{"total":1,"counts":{{"pending":0,"sending":0,"deferred":0,"acknowledged":1,"rejected":0,"unknown":0,"skipped":0,"cancelled":0}}}}' WHERE id=105;""")
        hist=[
            (dict(kind='subscription_count',status='valid',operator='at_least',value=1),[False,True,False,False]),
            (dict(kind='subscription_count',status='stored',operator='exactly',value=1,scope={'plans':[11]}),[True,True,False,False]),
            (dict(kind='promotion_use',rules=[101],status='consumed',operator='exactly',value=2),[True,False,False,False]),
            (dict(kind='promotion_use',rules=[101],status='ever_consumed',operator='at_least',value=1,period=rolling),[None,None,False,False]),
            (dict(kind='promotion_use',rules=[102],status='consumed',operator='at_least',value=1,negated=True),[None,None,None,None]),
            (dict(kind='broadcast_delivery',broadcasts=[101],operator='at_least',value=1),[True,None,False,False]),
            (dict(kind='broadcast_delivery',broadcasts=[101],operator='at_least',value=1,negated=True),[False,None,True,True]),
            (dict(kind='broadcast_delivery',broadcasts=[102],operator='at_least',value=1),[True,None,None,None]),
            (dict(kind='broadcast_delivery',broadcasts=[101,102],operator='at_least',value=2),[True,None,None,None]),
            (dict(kind='broadcast_delivery',broadcasts=[103],operator='at_least',value=1),[None,False,False,False]),
            (dict(kind='broadcast_delivery',broadcasts=[104],operator='at_least',value=1),[True,True,False,False]),
            (dict(kind='broadcast_delivery',broadcasts=[104],operator='at_least',value=1,period={'kind':'rolling','seconds':86400}),[False,False,False,False]),
            (dict(kind='broadcast_delivery',broadcasts=[105],operator='at_least',value=1),[False,False,True,False]),
        ]
        assert run('facts',definitions=[d for d,_ in hist],users=[1001,2001,2002,2007])==[e for _,e in hist]
        roundtrip=[d for d,_ in new+hist]
        assert run('roundtrip',definitions=roundtrip)==roundtrip
        cases.append('rich_history_tristate_compacted_delivery_and_typed_text_roundtrip')
        sql("DELETE FROM broadcast_recipients WHERE broadcast_id BETWEEN 101 AND 105; DELETE FROM broadcast_ad_entries WHERE broadcast_id BETWEEN 101 AND 105; DELETE FROM bc_messages WHERE broadcast_id BETWEEN 101 AND 105; DELETE FROM send_list WHERE id BETWEEN 101 AND 105; DELETE FROM discounts WHERE id IN (101,102);")

        # Preserve the original regression fixture below.
        sql("DELETE FROM pays WHERE hash_id IN ('renew1','buy2','other-plan')")
        release=w/'release-lock'
        proc=subprocess.Popen(command('hold',definition=h('buy','at_least',1),release=str(release)),
            env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            assert proc.stdout.readline().strip()=='LOCKED',proc.stderr.read() if proc.poll() is not None else 'missing lock signal'
            sql("SET innodb_lock_wait_timeout=1; UPDATE pays SET description='unrelated' WHERE hash_id='recent1'")
            blocked=False
            try:sql("SET innodb_lock_wait_timeout=1; UPDATE pays SET description='related' WHERE hash_id='older'")
            except RuntimeError as e:blocked='1205' in str(e) or 'Lock wait timeout' in str(e)
            assert blocked,'history subquery did not lock actual qualifying rows'
        finally:
            release.touch();out,err=proc.communicate(timeout=20)
        assert proc.returncode==0,(out,err)
        cases.append('current_indexed_history_lock_serializes_only_relevant_customer')
        definition=dict(kind='all',conditions=[dict(kind='agent',value=True),h('buy','at_least',1)])
        assert run('segment',actor=1001,title='Unauthorized',definition=definition)=={'denied':'segment_editor_unauthorized'}
        segment=run('segment',actor=9001,title='Fixture agents',definition=definition)
        sid=segment['id']
        assert segment['definition']==definition and run('segment_read',id=sid)==segment
        assert run('segment',actor=9001,id=sid,expected='stale',title='Unconfirmed',definition=definition)=={'denied':'segment_editor_stale'}
        sql(f"UPDATE customer_segments SET title='Direct edit' WHERE id={sid}")
        current=run('segment_read',id=sid)
        assert current['revision']!=segment['revision']
        assert run('segment',actor=9001,id=sid,expected=segment['revision'],title='Unconfirmed',definition=definition)=={'denied':'segment_editor_stale'}
        edited=run('segment',actor=9001,id=sid,expected=current['revision'],title='Updated',definition=dict(kind='everyone'))
        assert edited['revision']!=current['revision'] and edited['definition']=={'kind':'everyone'}
        archived=run('segment',actor=9001,id=sid,expected=edited['revision'],title=edited['title'],
            definition=edited['definition'],archive=True)
        assert archived['revision']!=edited['revision'] and run('segment_read',id=sid) is None
        cases.append('named_segment_authorized_cas_direct_edit_and_archive')
        def new_group(title,definition):
            return run('segment',actor=9001,title=title,definition=definition)
        def ref(*ids,negated=False):
            return dict(kind='segment_ref',segments=list(ids),**({'negated':True} if negated else {}))
        def fact_for(*defs):
            return run('facts',definitions=list(defs),users=[1001,2001])
        first=new_group('Graph leaf',dict(kind='users',ids=[1001]))
        second=new_group('Graph parent',ref(first['id']))
        third=new_group('Graph root',dict(kind='all',conditions=[ref(second['id']),ref(first['id'])]))
        root=third['id'];leaf=first['id']
        assert third['definition']['root']['kind']=='all' and 'source_definition' not in third
        assert third['definition']['kind']=='segment_frozen'
        assert len(third['definition']['groups'])==2 and len(third['dependencies'])==2
        assert fact_for(ref(root),ref(root,negated=True),third['definition'])==[[True,False],[False,True],[True,False]]
        assert fact_for(dict(kind='any',conditions=[ref(root),third['definition']]))==[[True,False]]
        before=fixture_rows()
        assert run('sets',definitions=[ref(root)],recipients=False)==[[1001]]
        assert run('sets',definitions=[ref(root)],recipients=True)==[[1001]]
        assert fixture_rows()==before
        assert run('roundtrip',definitions=[ref(root,negated=True)])==[ref(root,negated=True)]
        valid='FACT '+json.dumps(ref(root),separators=(',',':'))
        negated='NOT\n'+valid+'\nEND'
        malformed=['FACT '+json.dumps(dict(ref(root),negated=v),separators=(',',':'))
            for v in (False,'true',None,0,1,[],{})]
        invalid=[s for fact in malformed for s in (fact,'NOT\n'+fact+'\nEND','NOT\nNOT\n'+fact+'\nEND\nEND')]
        assert all(x=={'rejected':'audience_negation'} for x in run('parse_text',texts=invalid))
        assert run('parse_text',texts=[valid,negated,'NOT\n'+negated+'\nEND'])==[ref(root),ref(root,negated=True),ref(root)]
        cases.append('advanced_fact_invalid_negation_rejected_before_text_not')

        # The shared promotion check must display every authored condition
        # of frozen named groups, not just the aggregate wrapper result.
        # Keep transitive references as leaves and compare to native facts.
        ordinary=dict(kind='users',ids=[1001])
        advanced=dict(kind='subscription_count',status='stored',operator='at_least',value=99)
        absent=ref(987654321)
        nested=dict(kind='any',conditions=[absent,dict(kind='users',ids=[2001])],negated=True)
        inverse=ref(second['id'],negated=True)
        current_definition=dict(kind='any',conditions=[ordinary,advanced,nested,inverse])
        proposed_definition=dict(kind='all',conditions=[ordinary,advanced,nested])
        current_group=new_group('Guide check current',current_definition)
        proposed_group=new_group('Guide check proposed',proposed_definition)
        config=json.dumps(dict(routes=['standard'],stack=False,segments=[current_group['id']]),separators=(',',':'))
        sql(f"INSERT INTO discounts(hash_id,rule_mode,title,rule_config,type,amount,expire_date,expire_count,can_use,is_active,starts_at) VALUES ('graph-check','campaign','Graph check','{config}','amount',1,0,-1,-1,1,0)")
        rule=int(sql("SELECT id FROM discounts WHERE hash_id='graph-check'"))
        def check_probes(definition):
            out=[dict(node=definition,prefix='1. 1. ')]
            def walk(node,prefix):
                for i,child in enumerate(node.get('conditions',[]),1):
                    path=prefix+str(i)+'. '
                    out.append(dict(node=child,prefix=path));walk(child,path)
            walk(definition,'1. 1. ')
            return out
        probes=check_probes(current_definition)+check_probes(proposed_definition)
        def verify_check(expected):
            before=fixture_rows()
            observed=run('guided_check',rule=rule,proposed=[proposed_group['id']],uid=1001,probes=probes)
            assert fixture_rows()==before
            assert [o['matched'] for o in observed['oracle']]==expected,observed
            text='\n'.join(visible_body(v) for v in observed['views'])
            current=catalog_message('payment.promotions.check_current')
            proposed=catalog_message('payment.promotions.check_proposed')
            assert current in text and proposed in text,text
            current_text,proposed_text=text.rsplit(proposed,1)
            split=len(check_probes(current_definition))
            for o in observed['oracle'][:split]:assert o['line'] in current_text,(o,current_text)
            for o in observed['oracle'][split:]:assert o['line'] in proposed_text,(o,proposed_text)
        verify_check([True,True,False,None,None,False,False,False,True,False,None,None,False])
        sql(f"UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id={leaf}")
        verify_check([True,True,False,None,None,False,None,False,True,False,None,None,False])
        sql(f"UPDATE customer_segments SET archived_at=NULL WHERE id={leaf}; DELETE FROM discounts WHERE id={rule}; DELETE FROM customer_segments WHERE id IN ({current_group['id']},{proposed_group['id']})")
        cases.append('guided_promotion_frozen_condition_results_current_proposed_and_unknown')
        deps=run('segment_dependencies',id=leaf)
        assert {r['id'] for r in deps['references'] if r['kind']=='segment'}=={second['id'],root},deps
        preview=run('segment_preview',definition=ref(root))
        rejected=run('segment',actor=9001,id=leaf,expected=first['revision'],title='Cycle',definition=ref(root))
        assert rejected=={'denied':'segment_reference_cycle'},rejected
        leaf_now=run('segment',actor=9001,id=leaf,expected=first['revision'],title='Changed',definition=dict(kind='users',ids=[2001]))
        root_now=run('segment_read',id=root)
        assert root_now['revision']!=third['revision']
        assert fact_for(ref(root),third['definition'])==[[False,True],[True,False]]
        assert fact_for(dict(kind='any',conditions=[ref(root),third['definition']]))==[[True,True]]
        assert run('sets',definitions=[ref(root)],recipients=True)==[[2001]]
        assert run('segment_preview',definition=ref(root))['token']!=preview['token']
        stale=run('segment',actor=9001,id=root,expected=third['revision'],title='Stale',definition=third['definition']['root'])
        assert stale=={'denied':'segment_editor_stale'},stale
        arc=run('segment',actor=9001,id=leaf,expected=leaf_now['revision'],title='Changed',definition=leaf_now['definition'],archive=True)
        assert run('segment_read',id=root)['revision']!=root_now['revision']
        assert fact_for(ref(root),ref(root,negated=True),third['definition'])==[[None,None],[None,None],[True,False]]
        assert fact_for(*run('parse_text',texts=[valid,negated,'NOT\n'+negated+'\nEND']))==[[None,None]]*3
        restored=run('segment_restore',id=leaf,expected=run('segment_admin',id=leaf)['revision'])
        assert restored['revision']!=arc['revision'] and fact_for(ref(root))==[[False,True]]
        cases.append('segment_graph_transitive_revision_cycle_archive_restore_frozen_snapshot')
        # A diamond repeated over many levels must freeze each group once,
        # rather than expand exponentially or read repeated facts per path.
        tail=leaf
        for level in range(12):
            node=new_group(f'Shared graph {level}',dict(kind='all',conditions=[ref(tail),ref(tail)]))
            tail=node['id']
        assert len(node['definition']['groups'])==12
        assert len(json.dumps(node['definition']))<10000
        assert fact_for(ref(tail),node['definition'])==[[False,True],[False,True]]
        cases.append('segment_graph_compact_diamond_shared_evaluation')
        graph_measurement=measure_graph_scale(run,sql,fixture_rows)
        cases.append('segment_graph_wide_nested_source_revision_complete_digest')
        maxint=2**63-1
        rng=random.Random(252)
        ratios=[[a,b,d,limit] for a,b,d,limit in [
            (0,maxint,1,0),(maxint,maxint,maxint,maxint),(maxint,2,1,maxint),
            (1,maxint,maxint,maxint),(maxint-1,maxint-1,maxint,maxint),
            (1,1,3,0),(99,1,100,0),(100,1,100,0)]]
        ratios += [[rng.randrange(maxint),rng.randrange(maxint),rng.randrange(1,maxint),rng.randrange(maxint)] for _ in range(300)]
        expected_ratio=[a*b//d if a*b//d<=limit else None for a,b,d,limit in ratios]
        assert run('ratio',cases=ratios)==expected_ratio
        cases.append('integer_ratio_matches_unbounded_arithmetic_and_overflow')
        base_quote={'price':54000,'days':30,'volume':50}
        result=run('benefits',cases=[
            [base_quote,{'price':{'type':'amount','amount':50000},'volume':{'kind':'ratio','numerator':1,'denominator':1},'days':{'kind':'fixed','value':7}},365,1000],
            [base_quote,{'price':{'type':'percent','amount':100,'cap':1000},'volume':{'kind':'ratio','numerator':maxint,'denominator':1,'cap':10}},365,1000],
            [base_quote,{'volume':{'kind':'ratio','numerator':maxint,'denominator':1}},365,1000],
            [{'price':100,'days':30,'volume':0},{'volume':{'kind':'fixed','value':1}},365,1000],
            [base_quote,{'volume':{'kind':'ratio','numerator':1,'denominator':1000}},365,1000],
            [base_quote,{'price':{'type':'percent','amount':100}},365,1000]])
        assert result==[
            {'price':4000,'days':37,'volume':100,'saving':50000,'bonus_days':7,'bonus_volume':50},
            {'price':53000,'days':30,'volume':60,'saving':1000,'bonus_days':0,'bonus_volume':10},
            'promotion_unit_overflow','promotion_unlimited_or_absent_dimension',
            {'price':54000,'days':30,'volume':50,'saving':0,'bonus_days':0,'bonus_volume':0},
            {'price':0,'days':30,'volume':50,'saving':54000,'bonus_days':0,'bonus_volume':0}],result
        assert run('routes',cases=[
            [['standard','custom','renew','auto_renew'],{'kind':'fixed','value':1},{'kind':'fixed','value':1}],
            [['volume'],None,{'kind':'fixed','value':1}],
            [['day'],{'kind':'fixed','value':1},None],
            [['volume'],None,{'kind':'ratio','numerator':1,'denominator':2}],
            [['day'],{'kind':'ratio','numerator':1,'denominator':2},None],
            [['volume','day'],None,None]])==[True,True,True,'promotion_route_dimension_unavailable','promotion_route_dimension_unavailable',True,['standard','custom','renew','auto_renew','volume','day']]
        cross=run('benefits',cases=[
            [{'kind':'ADD_TIME','price':100,'days':7,'volume':0},{'volume':{'kind':'fixed','value':3}},365,1000],
            [{'kind':'ADD_VOLUME','price':100,'days':0,'volume':7},{'days':{'kind':'fixed','value':3}},365,1000],
            [{'kind':'ADD_TIME','price':100,'days':7,'volume':0},{'volume':{'kind':'ratio','numerator':1,'denominator':2}},365,1000]])
        assert cross==[
            {'price':100,'days':7,'volume':3,'saving':0,'bonus_days':0,'bonus_volume':3},
            {'price':100,'days':3,'volume':7,'saving':0,'bonus_days':3,'bonus_volume':0},
            'promotion_unlimited_or_absent_dimension'],cross

        sub={'price':100,'days':'s:43200','volume':'b:524288000'}
        subunits=run('benefits',cases=[
            [sub,{'price':{'type':'percent','amount':20},'volume':{'kind':'fixed','value':1},'days':{'kind':'fixed','value':1}},365,1000],
            [sub,{'volume':{'kind':'ratio','numerator':1,'denominator':1},'days':{'kind':'ratio','numerator':1,'denominator':1}},365,1000],
            [sub,{'volume':{'kind':'ratio','numerator':3,'denominator':1},'days':{'kind':'ratio','numerator':3,'denominator':1}},365,1000]])
        assert subunits==[
            {'price':80,'days':'s:129600','volume':'b:1598029824','saving':20,'bonus_days':1,'bonus_volume':1},
            {'price':100,'days':'s:43200','volume':'b:524288000','saving':0,'bonus_days':0,'bonus_volume':0},
            {'price':100,'days':'s:129600','volume':'b:1598029824','saving':0,'bonus_days':1,'bonus_volume':1}],subunits
        # The typed pattern uses exact native units and one highest row,
        # never a rounded display value or an accumulation of prior effects.
        first={'money':{'type':'amount','amount':10}}
        second={'money':{'type':'percent','amount':20,'cap':30}}
        def pattern(metric,low,high,maximum=None):
            p={'kind':'tiers','metric':metric,'tiers':[{'threshold':low,'effects':first},{'threshold':high,'effects':second}]}
            if maximum is not None: p['maximum']=maximum
            return p
        def chosen(metric,value,threshold,effects,cap):
            m=dict(effects['money'])
            m['cap']=cap
            return {'selected':{'metric':metric,'value':value,'threshold':threshold,'effects':effects},'money':m}
        q=pattern('quantity',2,5,8)
        d=pattern('days',43200,86400)
        v=pattern('volume',524288000,1073741824)
        unknown={'selected':None,'money':None}
        assert run('benefit_patterns',cases=[
            ['campaign',q,{'quantity':1},0],['campaign',q,{'quantity':2},0],
            ['campaign',q,{'quantity':5},25],['campaign',q,{'quantity':8},0],
            ['campaign',q,{'quantity':9},0],['campaign',q,{},0],
            ['coupon',d,{'days':'s:43199'},0],['coupon',d,{'days':'s:43200'},0],
            ['campaign',d,{'days':1},0],['campaign',v,{'volume':'b:524287999'},0],
            ['campaign',v,{'volume':'b:524288000'},0],['campaign',v,{'volume':1},0],
            ['campaign',pattern('quantity',2,2),{'quantity':2},0],
            ['campaign',pattern('price',2,5,4),{'price':5},0],
            ['topup',q,{'quantity':5},0],
        ])==[unknown,chosen('quantity',2,2,first,0),
            chosen('quantity',5,5,second,25),chosen('quantity',8,5,second,30),unknown,unknown,
            unknown,chosen('days',43200,43200,first,0),chosen('days',86400,86400,second,30),
            unknown,chosen('volume',524288000,524288000,first,0),
            chosen('volume',1073741824,1073741824,second,30),
            'benefit_pattern_threshold_order','benefit_pattern_maximum_below_tier',
            'benefit_pattern_shape','9,223,372,036,854,775,807']
        cases.append('current_transaction_tier_native_metric_boundaries_and_exact_labels')
        cases.append('subunit_base_preserves_existing_whole_bonus_rounding')
        cases.append('fixed_cross_addon_arithmetic_without_ratio_on_absent_dimension')
        cases.extend(['combined_money_volume_days_exact_and_per_item','explicit_caps_zero_unlimited_and_real_native_bound',
            'authoritative_commercial_routes_and_native_dimension_matrix'])
        # Oversized independent dimensions are AND on the SAME order.
        # The valid order for 1001 is in a different partition than expiry.
        sql(f"""INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES (13,7,2,'Out of category',86400,1073741824,100,'',1,'fixture','[2]');
            INSERT INTO orders_list(userid,token,fileid,server_id,remark,expire_date,link,amount,status,date) VALUES
            (1001,'extra-a',12,3,'valid-other-partition',{now+86400},'',100,1,'fixture'),
            (2002,'extra-b',999,2,'wrong-plan',{now+86400},'',100,1,'fixture'),
            (2002,'extra-c',11,99,'wrong-server',{now+86400},'',100,1,'fixture'),
            (2003,'extra-d',13,2,'wrong-category',{now+86400},'',100,1,'fixture')""")
        scope_result=run('large_scope')
        assert scope_result['expired_without_valid']==[2004],scope_result
        assert 1001 in scope_result['valid'] and 1001 in scope_result['expired']
        assert 2002 not in scope_result['stored'] and 2003 not in scope_result['stored']
        assert 2002 in scope_result['no_stored'] and 2003 in scope_result['no_valid']
        cases.append('oversized_subscription_scope_cartesian_exists_negation_and_locked_facts')
        # Exercise legacy duplicate numeric identity only on this disposable
        # fixture. A search cannot combine the name from one physical row
        # with a positive fact from another. Distinct numeric results remain
        # sorted and unique; the actual admission path stays row-aligned.
        sql("ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD INDEX idx_users_userid_v1(userid)")
        sql("INSERT INTO users(userid,name,username,date,is_agent) VALUES (2001,'needle','needle','invalid',1),(1001,'Duplicate','duplicate','1700000000',0)")
        edge=run('large_identity')
        assert edge=={'overhead':{'count':1,'ids':[2001],'more':False},
            'all':{'count':2,'ids':[1001,2001],'more':False},
            'after':{'count':2,'ids':[2001],'more':False},
            'search_same_row':{'count':0,'ids':[],'more':False},
            'search_numeric':{'count':1,'ids':[2001],'more':False},
            'and_no_cross_row':False,'and_no_cross_row_page':{'count':0,'ids':[],'more':False}},edge
        cases.append('oversized_query_overhead_and_distinct_numeric_physical_row_identity')
        measured=measure_history_scale(run,sql,now,day,fixture_rows)
        cases.append('audience_multi_page_scoped_history_benchmark_complete_digest')
        delivery=measure_delivery_scale(run,sql,now,fixture_rows)
        cases.append('audience_multi_page_delivery_benchmark_complete_digest')
        journal=measure_journal_scale(run,sql,now)
        cases.append('audience_multi_page_journal_subscription_count_benchmark_complete_digest')

    result={'status':'PASS','complete':True,'cases':len(cases),'scenarios':cases,
        'audience_sets':{'unmoderated':all_members,'service_recipients':service_members},
        'external_requests':0,'production_mutations':0,'history_measurements':measured,'delivery_measurements':delivery,'graph_measurements':graph_measurement,'journal_measurements':journal}
    if args.report:args.report.write_text(json.dumps(result))
    print(json.dumps(result))

if __name__=='__main__':main()
