#!/usr/bin/env python3
"""Native commercial quotation: real Checkout oracle and isolated read-only SQL.
No production data, provider transport, or new payment/discount implementation."""
from __future__ import annotations
import itertools
import html
import re
import hashlib
import json
import subprocess
import time
from pathlib import Path
import database_fixture as owned
from customer_route_driver import write_route_driver
from catalog_fixture import message

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];$x=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
mysqli_report(($x['mode']??'strict')==='strict'?MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT:MYSQLI_REPORT_OFF);
set_error_handler(static function($n,$s){throw new ErrorException($s,0,$n);});
$reader=$x['reader']??false;
$db=new mysqli('localhost',$reader==='partial'?'quote_partial':($reader?'quote_reader':'root'),'',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
$admin=9001;
require_once $root.'/src/Finance/CommercialQuote.php';
$op=$x['op'];
if ($op==='read' || $op==='batch') {
    $scenario=$x['scenario']??null;
    if ($op==='read')
        $out=achbotCommercialQuoteRead($db,$admin,$x['request'],$scenario,[]);
    else {
        $counts=[];$sum=0;$digest=hash_init('sha256');$full=hash_init('sha256');$bytes=0;
        $before=mysqli_get_connection_stats($db);$cpuBefore=getrusage();$start=hrtime(true);
        $requests=(static function()use($x):iterable {foreach ($x['requests'] as $request) yield $request;})();
        $summary=achbotCommercialQuoteVisit($db,$admin,$requests,
            static function(array $row)use(&$counts,&$sum,$digest,$full,&$bytes):void{
                $v=$row['ordinary']['final_price_toman']??null;
                if ($v!==null) $sum+=$v;
                $status=$row['ordinary']['status'];$counts[$status]=($counts[$status]??0)+1;
                hash_update($digest,$row['customer_id'].':'.$status.':'.($v===null?'null':$v)."\n");
                $bytes+=strlen(json_encode($row,JSON_THROW_ON_ERROR));
                // The clock-dependent locator is tested separately. All
                // substantive price, eligibility, units and evidence fields
                // must otherwise remain identical across implementations.
                unset($row['observed_at'],$row['evaluated_at'],$row['scenario_revision']);
                hash_update($full,json_encode($row,JSON_THROW_ON_ERROR)."\n");
            },$scenario,[]);
        $elapsed=(hrtime(true)-$start)/1e9;$after=mysqli_get_connection_stats($db);$cpuAfter=getrusage();
        $cpu=0;
        foreach (['utime','stime'] as $kind)
            $cpu+=($cpuAfter['ru_'.$kind.'.tv_sec']-$cpuBefore['ru_'.$kind.'.tv_sec'])+
                ($cpuAfter['ru_'.$kind.'.tv_usec']-$cpuBefore['ru_'.$kind.'.tv_usec'])/1e6;
        $traffic=[];
        foreach (['com_stmt_execute','com_query','com_stmt_prepare','bytes_sent','bytes_received'] as $key)
            $traffic[$key]=(int)$after[$key]-(int)$before[$key];
        $out=['summary'=>$summary,'observed'=>$counts,'sum'=>$sum,'seconds'=>$elapsed,'php_cpu_seconds'=>$cpu,
            'peak_bytes'=>memory_get_peak_usage(true),'digest'=>hash_final($digest),'full_digest'=>hash_final($full),
            'result_bytes'=>$bytes,'sql'=>$traffic];
    }
} elseif ($op==='registry_observation') {
    $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=?','i',[$x['order_id']]);
    $pid=$x['plan_id']??7;$server=$x['server_id']??2;
    $checks=[
        'catalogue'=>static fn($strict)=>achbotAvailablePlans($db,null,null,'standard',$pid,$strict)!==[],
        'plan'=>static fn($strict)=>achbotSupportsPlan($db,$pid,$server,false,false,$strict),
        'managed'=>static fn($strict)=>achbotSelectedPaidPlan($db,$order,false,$strict)!==null,
        'order'=>static fn($strict)=>achbotSupportsOrder($db,$x['order_id'],$x['order_plan_id']??7,$x['user_id']??1001,false,$strict),
        'same_panel'=>static fn($strict)=>achbotSameProviderPanel($db,$server,$x['other_server_id']??$server,$strict)
    ];
    $out=[];
    foreach ($checks as $name=>$check) {
        $out[$name]=['boolean'=>$check(false),'strict'=>null];
        try {$out[$name]['strict']=$check(true)?'supported':'rejected';}
        catch (RuntimeException $e) {
            if ($e instanceof AchbotProviderStorageException) throw $e;
            $out[$name]['strict']='unavailable';
        }
    }
} elseif ($op==='support_failure') {
    // The default boolean support contract still refuses a failed read;
    // the strict consumer receives the same actual storage exception.
    $out=[];
    $checks=[
        'plan'=>static fn($strict)=>achbotSupportsPlan($db,7,2,false,false,$strict),
        'order'=>static fn($strict)=>achbotSupportsOrder($db,$x['order_id'],7,1001,false,$strict),
        'same_panel'=>static fn($strict)=>achbotSameProviderPanel($db,2,2,$strict)
    ];
    foreach ($checks as $name=>$check) {
        $out[$name]=['boolean'=>$check(false),'sql_errno'=>null];
        try {$check(true);}
        catch (AchbotProviderStorageException $e) {$out[$name]['sql_errno']=$e->sqlErrno;}
    }
} elseif ($op==='storage_failure') {
    $out=['count'=>0,'storage_failure'=>false,'summary'=>null,'sql_errno'=>null];
    try {
        $out['summary']=achbotCommercialQuoteVisit($db,$admin,$x['requests'],
            static function(array $row)use(&$out):void {++$out['count'];},$x['scenario']??null,[]);
    } catch (AchbotProviderStorageException $e) {
        $out['storage_failure']=true;$out['sql_errno']=$e->sqlErrno;
    }
} elseif ($op==='capacity_parity') {
    $db->begin_transaction();
    try {
        $rule=achbotProviderRow($db,'SELECT * FROM discounts WHERE id=? FOR UPDATE','i',[$x['rule_id']]);
        $held=achbotDiscountHeldLocked($db,$x['rule_id'],true);
        $facts=achbotDiscountCapacityPage($db,$rule,$x['users'],$held);
        $out=[];
        foreach ($x['users'] as $uid) {
            $single=achbotDiscountCapacityLocked($db,$rule,$uid,true);
            if ($facts[$uid]!==$single) throw new RuntimeException('capacity_page_single_mismatch');
            $out[]=$single;
        }
    } finally {$db->rollback();}
} elseif ($op==='parity') {
    $scenario=$x['scenario']??null;
    $out=achbotAudienceConsistent($db,false,static function()use($db,$admin,$x,$scenario):array {
        $i=0;
        achbotCommercialQuoteVisit($db,$admin,$x['requests'],static function(array $row)use($db,$admin,$x,$scenario,&$i):void {
            // Exercise observations on opposite sides of a second boundary.
            // A prospective start-on-activation is evaluated at the supplied
            // common instant, not at the individual PHP call's wall clock.
            if (!empty($x['cross_second'])&&$i===0) sleep(1);
            $single=achbotCommercialQuoteRead($db,$admin,$x['requests'][$i++],$scenario,[]);
            if (!empty($x['cross_second'])&&$i===1&&$single['observed_at']<=$row['observed_at'])
                throw new RuntimeException('quote_clock_boundary_not_exercised');
            foreach (['observed_at','evaluated_at','scenario_revision'] as $key) {unset($single[$key],$row[$key]);}
            if ($single!==$row) throw new RuntimeException('quote_page_single_mismatch');
        },$scenario,[]);
        return ['count'=>$i];
    });
} elseif ($op==='iterator_failure') {
    $requests=(static function()use($x):iterable {
        foreach ($x['requests'] as $request) yield $request;
        throw new RuntimeException('fixture_iterator_failed');
    })();
    $out=['count'=>0,'reason'=>null];
    try {
        achbotCommercialQuoteVisit($db,$admin,$requests,static function(array $row)use(&$out):void {++$out['count'];},null,[]);
    } catch (RuntimeException $e) {$out['reason']=$e->getMessage();}
} elseif ($op==='activate_oracle') {
    // Separate disposable-fixture operation, never part of the read contract.
    $s=$x['scenario'];$now=time();$draft=array_replace(achbotPromotionAdminDraft(null,'campaign',$now),$s['terms']);
    $db->begin_transaction();
    try {
        $g=achbotSegmentWriteLocked($db,$admin,$admin,null,null,'Fixture oracle group',$s['prospective_group'],$now);
        $draft['config']['segments'][]=$g['id'];
        $id=achbotPromotionAdminSaveLocked($db,$admin,$admin,$draft,$now,'fixture','activation-oracle');
        $row=achbotPromotionAdminRule($db,$id,'campaign',true);
        $preview=achbotPromotionAdminPreview($db,$row,$now,true);
        achbotPromotionAdminStateLocked($db,$admin,$admin,$id,'enable',$preview['token'],$now);
        $db->commit();$out=['id'=>$id,'group'=>$g['id']];
    } catch (Throwable $e) {$db->rollback();throw $e;}
} elseif ($op==='edit_oracle') {
    // Existing rule edit through Native authoring, independent of simulation.
    $s=$x['scenario'];$now=time();$db->begin_transaction();
    try {
        $row=achbotPromotionAdminRule($db,$s['rule_id'],$s['mode'],true);
        $draft=array_replace(achbotPromotionAdminDraft($row,$s['mode'],$now),$s['terms']);
        $draft['remaining_changed']=array_key_exists('remaining',$s['terms']);
        $draft['schedule_changed']=array_key_exists('start',$s['terms'])||array_key_exists('end',$s['terms']);
        $id=achbotPromotionAdminSaveLocked($db,$admin,$admin,$draft,$now,
            hash('sha256','fixture-edit:'.json_encode($s)),hash('sha256','fixture-input:'.json_encode($s)));
        $db->commit();$out=['id'=>$id];
    } catch (Throwable $e) {$db->rollback();throw $e;}
} elseif ($op==='actual') {
    $id=$x['pay'];$uid=$x['uid'];$states=achbotPayUxCurrentDocument($db,'BOT_STATES',false);
    if (isset($x['code'])) {
        $result=achbotDiscountApplyCode($db,$id,$x['code'],$uid,$states);
        if (!$result['success']) throw new RuntimeException('fixture_coupon_'.$result['reason']);
    }
    $db->begin_transaction();
    try {
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$id]);
        $view=achbotCheckoutDraftViewLocked($db,$pay,$uid,$states);$q=$view['quote'];
        $units=achbotPromotionOriginalQuoteUnits($q);
        $offerRewards=[];
        foreach (achbotServicePaymentDraftOffers($pay)??[] as $key=>$offer)
            $offerRewards[$key]=isset($offer['reward'])?['id'=>$offer['reward']['id'],'reward'=>$offer['reward']['reward']]:null;
        $reward=$view['context']['service_reward']??null;
        $out=['price'=>$q['price'],'quantity'=>$q['quantity'],'base'=>achbotPromotionBasePrice($view['context'],$q['price']),
            'campaign'=>$view['context']['campaign']['id']??null,'coupon'=>$view['context']['discounts'][0]['id']??null,
            'reward'=>$reward===null?null:['id'=>$reward['id'],'reward'=>$reward['reward']],
            'method_rewards'=>$offerRewards,
            'reward_progress'=>achbotServiceRewardCheckoutProgress($db,$view),
            'days'=>achbotUnitNative($q['days'],'days'),'volume'=>achbotUnitNative($q['volume'],'volume'),
            'base_days'=>achbotUnitNative($units['days'],'days'),'base_volume'=>achbotUnitNative($units['volume'],'volume')];
    } finally {$db->rollback();}
} else throw new LogicException('fixture_operation');
echo json_encode($out,JSON_THROW_ON_ERROR);
'''
def verify_quotes():
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q): return owned.sql_command(w,env,q,DB).strip()
        def js(o):return json.dumps(o,separators=(',',':'),ensure_ascii=False)
        states=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',
                    plandelkhahState='on',gbPrice=11,dayPrice=21,individualExistence='on',
                    renewAccountState='on',increaseTimeState='on',increaseVolumeState='on',renewAutoState='on',
                    cartToCartState='on')
        sql(f"""INSERT INTO setting(type,value) VALUES ('BOT_STATES','{js(states)}'),('PAYMENT_KEYS','{{"bankAccount":"fixture-bank","holderName":"fixture-holder"}}');
            INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Fixture server','100','fixture','',1,1);
            INSERT INTO server_categories(id,title,active) VALUES (1,'Fixture category',1);
            INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
                VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture-key',2,REPEAT('a',32),'5.5.1',1);
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
                VALUES (7,1,2,'Fixture plan',2592000,2147483648,101,'description',1,'fixture','[1]');
            INSERT INTO users(userid,name,username,wallet,date,is_agent,discount_percent,first_start)
                VALUES (2002,'Fixture agent','fixture_agent',50000,'1700000000',1,'{{"normal":25}}','sent');
            CREATE USER 'quote_reader'@'localhost'; GRANT SELECT ON {DB}.* TO 'quote_reader'@'localhost';
        """)
        config={'routes':['standard','custom','renew','auto_renew','day','volume'],'stack':True,
                'volume':{'kind':'fixed','value':1}}
        coupon={'routes':['standard','custom','renew'],'stack':True,'days':{'kind':'fixed','value':2}}
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,title,rule_config,priority,max_discount)
             VALUES (11,'campaign_test','percent',20,0,-1,-1,'campaign','Current', '{js(config)}',20,15),
                    (12,'campaign_later','percent',50,0,-1,-1,'campaign','Lower priority','{js(config)}',20,0),
                    (21,'QUOTE_CODE','percent',10,0,-1,-1,'coupon','Explicit coupon','{js(coupon)}',0,0);""")
        # Real MariaDB permission failure after structural plan selection:
        # the schema identity columns are visible, but SELECT c.* cannot
        # read one non-schema-probe column. No provider/network is involved.
        sql("CREATE USER 'quote_partial'@'localhost'")
        for table in sql("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()").splitlines():
            if table!='server_config':
                sql(f"GRANT SELECT ON {DB}.`{table}` TO 'quote_partial'@'localhost'")
        columns=sql("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='server_config' AND COLUMN_NAME<>'username'").splitlines()
        sql(f"GRANT SELECT ({','.join(columns)}) ON {DB}.server_config TO 'quote_partial'@'localhost'")
        driver=w/'quote-read.php';driver.write_text(DRIVER)
        routes=w/'quote-routes.php';write_route_driver(routes)
        updates=itertools.count(710000)
        disable='curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open'
        def execute(path,req):
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions='+disable,
                str(path),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(req)],env=env,capture_output=True,text=True,timeout=90)
            assert p.returncode==0,(req,p.stdout[-2000:],p.stderr[-2000:])
            return json.loads(p.stdout)
        def call(op,**kw):return execute(driver,dict(op=op,**kw))
        def run(op,**kw):return execute(routes,dict(op=op,update_id=next(updates),**kw))
        def read(r,**kw):return call('read',request=r,**kw)
        def checksum():return sql("CHECKSUM TABLE users,setting,server_config,server_info,server_categories,server_plans,increase_day,increase_plan,orders_list,pays,discounts,discount_redemptions,discount_allowance_adjustments,service_operations,service_effects,wallet_entries,promotion_admin_drafts,customer_segments,send_list,payment_attempts")
        def request(uid=1001,**kw):return dict(customer_id=uid,route='standard',plan_id=7,**kw)
        def checkout_body(result):
            payload=next(e[1] for e in reversed(result['events']) if e[0] in ('send','edit') and isinstance(e[1],str) and e[2])
            # Telegram's text budget is measured after formatting/entity
            # decoding. Literal operator copy must never become HTML markup.
            plain=html.unescape(re.sub(r'<[^>]+>','',payload))
            assert len(plain.encode('utf-16-le'))//2<=4096,(len(plain),payload)
            return payload,plain
        def oracle(r,actor,op,public_reward=None,**route_input):
            before=checksum()
            observed=read(r,reader=True)['ordinary']
            assert observed['status']=='qualified',observed
            assert read(r)['ordinary']==observed
            assert checksum()==before
            rendered=run(op,actor=actor,**route_input)
            if public_reward is not None:
                raw,plain=checkout_body(rendered)
                title,description=public_reward
                assert title in plain and description in plain,(raw,public_reward)
                assert html.escape(title,quote=False) in raw and title not in raw,raw
                assert 'Net debit Cashback' not in plain,plain
                assert message('wallet_promotion.service_reward_promised',bonus=30) in plain,plain
            pid=int(sql(f"SELECT id FROM pays WHERE user_id={actor} ORDER BY id DESC LIMIT 1").split('\t')[-1])
            real=call('actual',pay=pid,uid=actor,**({'code':r['coupon_code']} if 'coupon_code' in r else {}))
            assert observed['final_price_toman']==real['price'],(observed,real)
            assert observed['base_toman']==real['base'] and observed['quantity']==real['quantity']
            assert (observed['campaign'] or {}).get('rule_id')==real['campaign']
            assert (observed['coupon'] or {}).get('rule_id')==real['coupon']
            reward=observed['reward']
            assert (None if reward is None else dict(id=reward['rule_id'],reward=reward['maximum_reward_toman']))==real['reward'],(observed,real)
            for k,field in [('days','duration_seconds'),('volume','volume_bytes')]:
                assert observed['units'][field]['effective_per_item']==real[k],(observed,real)
                assert observed['units'][field]['purchased_per_item']==real['base_'+k],(observed,real)
            return observed
        first=oracle(request(coupon_code='QUOTE_CODE'),1001,'standard',callback='selectPlan7_1_none')
        assert first['final_price_toman']==78 and first['campaign']['rule_id']==11 and first['coupon']['rule_id']==21
        assert first['campaign']['capped_fields']==['price']
        assert 'code' not in first['coupon']['terms']
        for title in ('NULL',"'QUOTE_CODE'","'quote_code'"):
            sql("UPDATE discounts SET title="+title+" WHERE id=21")
            before=checksum()
            observed=read(request(coupon_code='quote_code'),reader=True)['ordinary']
            assert observed['final_price_toman']==78 and observed['coupon']['rule_id']==21,observed
            assert observed['coupon']['terms']['title']=='' and 'quote_code' not in js(observed).lower(),observed
            assert checksum()==before
        sql("UPDATE discounts SET title='Explicit coupon' WHERE id=21")
        cases.append('commercial_quote_actual_checkout_coupon_cap_priority_original_units_and_select_only')
        cases.append('commercial_quote_legacy_coupon_fallback_does_not_echo_private_code')
        # The current selected reward is independent of price and uses the
        # original final post-discount debit. Exercise the real selector and
        # a SELECT-only reader, including a transient authoring scenario.
        public_title='پاداش <ویژه> & خانواده'
        public_description='توضیح <معتبر> & شرایط پاداش'
        reward_config={'routes':['standard','renew','auto_renew'],'stack':True,
            'public_title':public_title,'public_description':public_description}
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,title,rule_config,priority,max_discount)
             VALUES (31,'fixture_reward','percent',50,0,-1,-1,'reward','Net debit Cashback','{js(reward_config)}',20,30)""")
        earned=oracle(request(coupon_code='QUOTE_CODE'),1001,'standard',
            public_reward=(public_title,public_description),callback='selectPlan7_1_none')
        assert earned['final_price_toman']==78 and earned['reward_qualification']=='known_under_stated_terms',earned
        assert earned['reward']['net_debit_basis_toman']==78 and earned['reward']['maximum_reward_toman']==30,earned
        assert earned['reward']['capped_fields']==['reward'] and earned['reward']['credit_status']=='not_earned',earned
        assert 'code' not in earned['reward']['terms']
        before=checksum()
        proposal_reward={'mode':'reward','terms':{'title':'Prospective Cashback','type':'amount','amount':55,
            'priority':25,'config':reward_config}}
        v=read(request(coupon_code='QUOTE_CODE'),scenario=proposal_reward,reader=True)
        assert v['ordinary']['reward']['rule_id']==31 and v['prospective']['reward']['rule_id'] is None,v
        assert v['prospective']['reward']['maximum_reward_toman']==55 and v['incremental_maximum_reward_toman']==25,v
        assert v['incremental_saving_toman']==0 and v['prospective']['offer_outcome']['status']=='applied',v
        d=read(request(),scenario=dict(proposal_reward,terms=dict(proposal_reward['terms'],priority=20)),reader=True)
        assert d['prospective']['offer_outcome']['status']=='displaced' and d['prospective']['reward']['rule_id']==31,d
        edited=read(request(),scenario={'mode':'reward','rule_id':31,'terms':{'amount':25,'cap':0}},reader=True)
        assert edited['prospective']['reward']['maximum_reward_toman']==21 and edited['prospective']['reward']['prospective'],edited
        assert v['prospective']['reward']['terms']['start']==v['evaluated_at'],v
        fixed=int(time.time())+60
        assert call('parity',requests=[request(),request(coupon_code='QUOTE_CODE')],
                    scenario=dict(proposal_reward,evaluation_at=fixed),reader=True,cross_second=True)=={'count':2}
        assert checksum()==before
        cases.append('commercial_quote_cashback_net_debit_cap_checkout_and_scenario_parity')
        # No selected method: optional reward is conditional, but the price
        # stays exact. Selection with the actual method must match the
        # Checkout's mutually exclusive choices, without issuing a receipt.
        method_title='پاداش <Wallet> & خرید'
        method_description=('توضیح روش پرداخت <کیف پول> & شرایط 😀 '*150)[:4096]
        method_rule=dict(reward_config,public_title=method_title,public_description=method_description,
            transaction_conditions={'kind':'transaction_method','value':['wallet']})
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,title,rule_config,priority)
             VALUES (32,'fixture_method_reward','amount',70,0,-1,-1,'reward','Wallet Cashback','{js(method_rule)}',25)""")
        before=checksum()
        uncertain=read(request(),reader=True)['ordinary']
        assert uncertain['reward_qualification']=='conditional' and uncertain['reward']['rule_id']==31,uncertain
        assert uncertain['reward']['application_status']=='conditional_candidate' and uncertain['final_price_toman']==86,uncertain
        selected=read(request(payment={'method':'wallet','network':None}),reader=True)['ordinary']
        assert selected['reward']['rule_id']==32 and selected['reward']['maximum_reward_toman']==70,selected
        assert checksum()==before
        rendered=run('standard',actor=1001,callback='selectPlan7_1_none')
        raw,plain=checkout_body(rendered)
        assert method_title in plain and html.escape(method_title,quote=False) in raw and method_title not in raw,raw
        assert method_description[:40] in plain and 'Wallet Cashback' not in plain,plain
        assert message('payment.discounts.method_offer_reward',bonus=70) in plain,plain
        pid=int(sql("SELECT id FROM pays WHERE user_id=1001 ORDER BY id DESC LIMIT 1").split('\t')[-1])
        actual=call('actual',pay=pid,uid=1001)
        assert actual['method_rewards']['wallet:']=={'id':32,'reward':70},actual
        cases.append('commercial_quote_method_cashback_conditional_without_repricing')
        # Stacking is explicit. The fixed per-item award is capped on the
        # original whole purchase; agent/bulk is an actual supported route.
        sql(f"UPDATE discounts SET rule_config='{js(dict(reward_config,stack=False))}' WHERE id=32")
        fixed=read(request(payment={'method':'wallet','network':None}),reader=True)['ordinary']
        assert fixed['reward']['rule_id']==31 and fixed['reward']['maximum_reward_toman']==30,fixed
        sql(f"UPDATE discounts SET rule_config='{js(dict(reward_config,reward_delivery='per_item'))}',type='amount',amount=20,max_discount=45 WHERE id=32")
        before=checksum()
        item=read(request(2002,quantity=3,purchase_mode='much',payment={'method':'wallet','network':None}),reader=True)['ordinary']
        assert item['reward']['rule_id']==32 and item['reward']['maximum_reward_toman']==45 and item['reward']['delivery']=='per_item',item
        assert item['reward']['capped_fields']==['reward'],item
        assert checksum()==before
        sql("UPDATE discounts SET is_active=0 WHERE id IN (31,32)")
        cases.append('commercial_quote_cashback_stacking_and_retained_item_maximum')
        # A qualifying history count is an observation, not a success or
        # a claim. The existing read and checkout use the same evaluator.
        progress_pattern=dict(kind='tiers',metric='history',history=dict(kind='activity',metrics=['success_buy'],measure='count'),
            candidate=True,cadence=dict(kind='every',interval=3),tiers=[dict(threshold=3,effects=dict(money=dict(type='amount',amount=7)))])
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,title,rule_config,priority)
             VALUES (33,'fixture_progress','amount',0,0,-1,-1,'reward','Progress','{js(dict(reward_config,benefit_pattern=progress_pattern))}',30)""")
        before=checksum();projection=read(request(),reader=True)['ordinary']
        assert projection['reward'] is None and projection['reward_progress']['verified_count']==0,projection
        assert projection['reward_progress']['next_threshold']==3 and projection['reward_progress']['scope']=='customer',projection
        assert checksum()==before
        rendered=run('standard',actor=1001,callback='selectPlan7_1_none')
        raw,plain=checkout_body(rendered)
        expected_progress=message('wallet_promotion.progress_verified',
            scope=message('wallet_promotion.progress_customer'),metric=message('wallet_promotion.progress_buy'),
            count=0,threshold=3,basis=message('wallet_promotion.progress_count'))
        assert expected_progress in plain and public_title in plain,plain
        assert html.escape(public_title,quote=False) in raw and public_title not in raw,raw
        assert message('wallet_promotion.service_reward_promised',bonus=7) not in plain,plain
        pid=int(sql("SELECT id FROM pays WHERE user_id=1001 ORDER BY id DESC LIMIT 1").split('\t')[-1])
        real=call('actual',pay=pid,uid=1001)
        assert real['reward_progress']==projection['reward_progress'],(real,projection)
        sql("UPDATE discounts SET expire_count=0 WHERE id=33")
        assert read(request(),reader=True)['ordinary']['reward_progress'] is None
        sql("UPDATE discounts SET is_active=0 WHERE id=33")
        cases.append('commercial_quote_and_checkout_observed_progress_without_award_or_capacity_mutation')

        oracle(request(2002,purchase_mode='one'),2002,'standard',callback='selectPlan7_1_one')
        sql("UPDATE users SET step='selectPlan7_1_much' WHERE userid=2002")
        bulk=oracle(request(2002,quantity=3,purchase_mode='much'),2002,'standard',text='3')
        assert bulk['base_toman']==228,bulk
        assert bulk['units']['volume_bytes']['effective_total']==str(3*3*1073741824),bulk
        sql("UPDATE users SET step='enterCustomPlanName7_1_2_3_one' WHERE userid=2002")
        custom=oracle(dict(customer_id=2002,route='custom',plan_id=7,days=3,volume=2,purchase_mode='one'),2002,'catalogue',text='fixture54321')
        assert custom['base_toman']==66,custom
        cases.append('commercial_quote_actual_agency_bulk_custom_rounding')
        # A source-real existing paid Native order is seeded only in this
        # disposable fixture. Quote does not perform any provider requests.
        oid=run('seed_order',actor=1001)['events'][0][1]
        renew=oracle(dict(customer_id=1001,route='renew',order_id=oid),1001,'renew',callback=f'renewAccount{oid}')
        sql(f"UPDATE orders_list SET autoRenew='on' WHERE id={oid}")
        sql("INSERT INTO increase_day(id,volume,price) VALUES (7,5,40); INSERT INTO increase_plan(id,volume,price) VALUES (8,3,60)")
        before=checksum()
        auto=read(dict(customer_id=1001,route='auto_renew',order_id=oid),reader=True)['ordinary']
        assert auto['status']=='conditional' and auto['final_price_toman']==renew['final_price_toman'],auto
        # A cross-dimensional gift still needs Native entitlement. An
        # unambiguous local offer with same-dimension units has a known price.
        day=read(dict(customer_id=1001,route='day',order_id=oid,offer_id=7),reader=True)['ordinary']
        assert day['status']=='conditional' and day['final_price_toman'] is None,day
        assert 'promotion_cross_addon_native_unavailable' in day['conditional_reasons'],day
        def volume_quote(offer):
            return read(dict(customer_id=1001,route='volume',order_id=oid,offer_id=offer),reader=True)['ordinary']
        q=volume_quote(8)
        assert q['status']=='conditional' and q['final_price_toman']==48,q
        assert 'addon_current_native_entitlement_unobserved' in q['conditional_reasons'],q
        assert q['offer']['scope_qualification']=='known_under_stated_terms',q
        assert checksum()==before
        sql("INSERT INTO increase_plan(id,volume,price,server_id) VALUES (9,3,70,2)")
        before=checksum()
        assert volume_quote(8)['status']=='ineligible'
        assert volume_quote(9)['final_price_toman']==56
        assert checksum()==before
        sql("INSERT INTO increase_plan(id,volume,price,server_id,group_ids) VALUES (10,3,80,2,'[1]')")
        before=checksum()
        q=volume_quote(9)
        assert q['final_price_toman'] is None and q['conditional_price_toman']==56,q
        assert 'addon_current_native_scope_unobserved' in q['conditional_reasons'],q
        q=volume_quote(10)
        assert q['final_price_toman'] is None and q['conditional_price_toman']==65,q
        assert checksum()==before
        # Known structural exclusions differ from unresolved Native facts.
        renew_request=dict(customer_id=1001,route='renew',order_id=oid)
        for mode in ('strict','off'):
            sql("UPDATE server_info SET state=0 WHERE id=2")
            before=checksum()
            for spec in (request(),renew_request):
                assert read(spec,reader=True,mode=mode)['ordinary']['status']=='ineligible'
            assert checksum()==before
            sql("UPDATE server_info SET state=1 WHERE id=2")
            sql("UPDATE server_config SET provider_instance_key=NULL WHERE id=2")
            before=checksum()
            for spec in (request(),renew_request):
                assert read(spec,reader=True,mode=mode)['ordinary']['status']=='unavailable'
            assert checksum()==before
            sql("UPDATE server_config SET provider_instance_key=REPEAT('a',32) WHERE id=2")
            effect=sql(f"SELECT provider_effect_id FROM orders_list WHERE id={oid}")
            sql(f"UPDATE orders_list SET provider_effect_id=NULL WHERE id={oid}")
            before=checksum()
            assert read(renew_request,reader=True,mode=mode)['ordinary']['status']=='unavailable'
            assert checksum()==before
            sql(f"UPDATE orders_list SET provider_effect_id={effect} WHERE id={oid}")
            before=checksum()
            support=call('support_failure',order_id=oid,reader='partial',mode=mode)
            assert set(support)=={'plan','order','same_panel'} and all(
                v['boolean'] is False and v['sql_errno'] in (1142,1143) for v in support.values()),support
            for spec in (request(),renew_request):
                outcome=call('storage_failure',requests=[dict(request(),plan_id=999),spec],
                             reader='partial',mode=mode)
                assert outcome['count']==1 and outcome['storage_failure'] and outcome['summary'] is None,outcome
                assert outcome['sql_errno'] in (1142,1143),outcome
                assert read(spec,reader=True,mode=mode)['ordinary']['status']=='qualified'
            assert checksum()==before
        # Registry absence must not be confused with a known unsupported
        # or disabled offering. Exercise all commercial routes in the real
        # nullable schema, on both reporting modes, with no write authority.
        custom_request=dict(customer_id=2002,route='custom',plan_id=7,days=3,volume=2,purchase_mode='one')
        managed_requests=[renew_request,dict(customer_id=1001,route='auto_renew',order_id=oid),
            dict(customer_id=1001,route='day',order_id=oid,offer_id=7),
            dict(customer_id=1001,route='volume',order_id=oid,offer_id=10)]
        registry_cases=[
            ('absent_config','UPDATE server_config SET id=900002 WHERE id=2',
             'UPDATE server_config SET id=2 WHERE id=900002','unavailable'),
            ('null_type','UPDATE server_config SET type=NULL WHERE id=2',
             "UPDATE server_config SET type='pasarguard' WHERE id=2",'unavailable'),
            ('blank_type',"UPDATE server_config SET type='' WHERE id=2",
             "UPDATE server_config SET type='pasarguard' WHERE id=2",'unavailable'),
            ('whitespace_type',"UPDATE server_config SET type='   ' WHERE id=2",
             "UPDATE server_config SET type='pasarguard' WHERE id=2",'unavailable'),
            ('absent_server','UPDATE server_info SET id=900002 WHERE id=2',
             'UPDATE server_info SET id=2 WHERE id=900002','unavailable'),
            ('unsupported_type',"UPDATE server_config SET type='fixture-unsupported' WHERE id=2",
             "UPDATE server_config SET type='pasarguard' WHERE id=2",'ineligible'),
            ('disabled_server','UPDATE server_info SET state=0 WHERE id=2',
             'UPDATE server_info SET state=1 WHERE id=2','ineligible'),
            ('disabled_without_registry','UPDATE server_info SET state=0 WHERE id=2; UPDATE server_config SET type=NULL WHERE id=2',
             "UPDATE server_info SET state=1 WHERE id=2; UPDATE server_config SET type='pasarguard' WHERE id=2",'ineligible'),
        ]
        registry_batch_metrics={}
        for mode in ('strict','off'):
            before=checksum()
            for spec in (dict(request(),plan_id=999),dict(custom_request,plan_id=999)):
                assert read(spec,reader=True,mode=mode)['ordinary']['status']=='ineligible'
            assert checksum()==before
            for label,damage,restore,status in registry_cases:
                sql(damage)
                try:
                    before=checksum()
                    for spec in [request(),custom_request,*managed_requests]:
                        result=read(spec,reader=True,mode=mode)['ordinary']
                        assert result['status']==status,(mode,label,spec,result)
                    observed=call('registry_observation',order_id=oid,reader=True,mode=mode)
                    for name in ('catalogue','managed'):
                        assert observed[name]=={'boolean':False,'strict':'unavailable' if status=='unavailable' else 'rejected'},(mode,label,name,observed)
                    if label in ('absent_config','null_type','blank_type','whitespace_type','absent_server','unsupported_type'):
                        for name in ('plan','order','same_panel'):
                            assert observed[name]=={'boolean':False,'strict':'unavailable' if status=='unavailable' else 'rejected'},(mode,label,name,observed)
                    assert checksum()==before
                finally:sql(restore)
            # A nonexistent plan or a wrong explicit selector remains a
            # known negative even if an unrelated registry row is unresolved.
            sql('UPDATE server_config SET type=NULL WHERE id=2')
            try:
                before=checksum()
                for spec in (dict(request(),plan_id=999),dict(request(),server_id=999),dict(request(),category_id=999),
                             dict(renew_request,customer_id=2002),dict(renew_request,order_id=999)):
                    assert read(spec,reader=True,mode=mode)['ordinary']['status']=='ineligible'
                rejected={'boolean':False,'strict':'rejected'}
                for selectors in (dict(plan_id=999,order_plan_id=999),dict(server_id=999,user_id=2002)):
                    observed=call('registry_observation',order_id=oid,reader=True,mode=mode,**selectors)
                    assert observed['plan']==observed['order']==rejected,observed
                # A valid prospective offer cannot turn an unknown shared
                # base into a known negative or a fabricated saving.
                proposal={'mode':'campaign','terms':{'title':'Registry observation','type':'percent','amount':40,
                    'priority':30,'config':{'routes':['standard'],'stack':True}}}
                unavailable=read(request(),scenario=proposal,mode=mode)
                assert unavailable['ordinary']==unavailable['prospective'] and unavailable['ordinary']['status']=='unavailable',unavailable
                assert unavailable['incremental_saving_toman'] is None,unavailable
                mixed=call('batch',requests=[request(),dict(request(),plan_id=999),request()],scenario=proposal,reader=True,mode=mode)
                assert mixed['summary']['count']==3 and mixed['observed']=={'unavailable':2,'ineligible':1},mixed
                assert mixed['summary']['scenario_counts']['outcomes']=={'unknown':2,'ineligible':1},mixed
                # Missing evidence is also stable within the read-only
                # work page. Repeated selectors must not turn it into N+1.
                repeated=call('batch',requests=[request(),dict(request(),plan_id=999),request()]*50,
                              scenario=proposal,reader=True,mode=mode)
                assert repeated['summary']['count']==150 and repeated['observed']=={'unavailable':100,'ineligible':50},repeated
                assert repeated['summary']['scenario_counts']['outcomes']=={'unknown':100,'ineligible':50},repeated
                assert repeated['sql']['com_stmt_execute']==mixed['sql']['com_stmt_execute'],(mode,mixed,repeated)
                registry_batch_metrics[mode]={'small':mixed['sql']['com_stmt_execute'],
                    'repeated':repeated['sql']['com_stmt_execute'],'count':repeated['summary']['count'],
                    'digest':repeated['full_digest']}
                assert checksum()==before
            finally:sql("UPDATE server_config SET type='pasarguard' WHERE id=2")
            # A disabled plan is a known catalogue rejection even if its
            # provider identity cannot be observed. Historical renewal may
            # still use its current inactive plan by the established policy.
            sql("UPDATE server_plans SET active=0 WHERE id=7; UPDATE server_config SET type=NULL WHERE id=2")
            try:
                before=checksum()
                assert read(request(),reader=True,mode=mode)['ordinary']['status']=='ineligible'
                observed=call('registry_observation',order_id=oid,reader=True,mode=mode)
                assert observed['catalogue']==observed['plan']==rejected,observed
                assert observed['managed']=={'boolean':False,'strict':'unavailable'},observed
                assert checksum()==before
            finally:sql("UPDATE server_plans SET active=1 WHERE id=7; UPDATE server_config SET type='pasarguard' WHERE id=2")
        # A transferred logical reference keeps its original paid plan on
        # the same physical connection. Exercise both sides independently.
        sql('''INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (3,'Relocated fixture','100','fixture','',1,1);
            INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
                SELECT 3,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled FROM server_config WHERE id=2;
            UPDATE increase_plan SET server_id=3 WHERE id IN (9,10)''')
        sql(f"UPDATE orders_list SET server_id=3 WHERE id={oid}")
        try:
            for mode in ('strict','off'):
                before=checksum()
                for spec in managed_requests:
                    baseline=read(spec,reader=True,mode=mode)['ordinary']
                    assert baseline['status'] in ('qualified','conditional'),(mode,spec,baseline)
                observed=call('registry_observation',order_id=oid,other_server_id=3,reader=True,mode=mode)
                assert all(v=={'boolean':True,'strict':'supported'} for v in observed.values()),observed
                assert checksum()==before
                for sid in (2,3):
                    for label,damage,restore,status in registry_cases:
                        damage=damage.replace('900002',str(900000+sid)).replace('id=2',f'id={sid}')
                        restore=restore.replace('900002',str(900000+sid)).replace('id=2',f'id={sid}')
                        sql(damage)
                        try:
                            before=checksum()
                            for spec in managed_requests:
                                outcome=read(spec,reader=True,mode=mode)['ordinary']
                                assert outcome['status']==status,(mode,sid,label,spec,outcome)
                            observed=call('registry_observation',order_id=oid,other_server_id=3,reader=True,mode=mode)
                            assert observed['managed']=={'boolean':False,'strict':'unavailable' if status=='unavailable' else 'rejected'},observed
                            if label not in ('disabled_server','disabled_without_registry'):
                                for name in ('order','same_panel'):
                                    assert observed[name]=={'boolean':False,'strict':'unavailable' if status=='unavailable' else 'rejected'},(mode,sid,label,name,observed)
                            assert checksum()==before
                        finally:sql(restore)
        finally:
            sql(f"UPDATE orders_list SET server_id=2 WHERE id={oid}; UPDATE increase_plan SET server_id=2 WHERE id IN (9,10); DELETE FROM server_config WHERE id=3; DELETE FROM server_info WHERE id=3")
        cases.append('commercial_quote_strict_observation_identity_and_storage_failure_both_modes')
        cases.append('commercial_quote_missing_registry_identity_vs_known_rejection_both_modes')
        cases.append('commercial_quote_actual_renewal_conditional_auto_and_addon_no_provider')
        cases.append('commercial_quote_addon_scope_precedence_and_price_qualification')
        # Scenario has an explicit hypothetical group, no persisted ID,
        # and a higher priority. Compare against the actual normal coupon.
        proposal=dict(mode='campaign',terms=dict(title='Prospective',type='percent',amount=40,priority=30,remaining=1,limit=1,
                                  config={'routes':['standard'],'stack':True}),
                      prospective_group={'kind':'users','ids':[1001]})
        before=checksum()
        v=read(request(coupon_code='QUOTE_CODE'),scenario=proposal,reader=True)
        assert v['ordinary']['final_price_toman']==78,v
        assert v['prospective']['campaign']['rule_id'] is None and v['prospective']['campaign']['prospective'],v
        assert v['prospective']['campaign']['capacity']['available']==1
        assert v['prospective']['final_price_toman']==55 and v['incremental_saving_toman']==23,v
        other=read(request(2002),scenario=proposal,reader=True)['prospective']
        assert other['campaign']['rule_id']==11 and other['offer_outcome']['status']=='ineligible',other
        assert v['prospective']['offer_outcome']['status']=='applied',v
        displaced=dict(proposal,terms=dict(proposal['terms'],priority=20))
        d=read(request(),scenario=displaced,reader=True)['prospective']
        assert d['campaign']['rule_id']==11 and d['offer_outcome']['status']=='displaced',d
        assert d['offer_outcome']['eligible'] is True and d['final_price_toman']==86,d
        batch=call('batch',requests=[request(),request(2002)],scenario=proposal,reader=True)
        assert batch['summary']['scenario_counts']['outcomes']=={'applied':1,'ineligible':1},batch
        cp={'mode':'coupon','terms':{'title':'Prospective coupon','code':'NEW_CODE','amount':50,
            'type':'percent','config':{'routes':['standard'],'stack':True,'days':{'kind':'fixed','value':4,'cap':2}}}}
        c=read(request(coupon_code='new_code'),scenario=cp,reader=True)
        assert c['ordinary']['coupon_reason']=='discount_not_found',c
        assert c['prospective']['final_price_toman']==43 and c['prospective']['offer_outcome']['status']=='applied',c
        assert c['prospective']['coupon']['capped_fields']==['days'],c
        assert read(request(),scenario=cp,reader=True)['prospective']['offer_outcome']['status']=='not_requested'
        future=dict(proposal,evaluation_at=int(time.time())+86400)
        f=read(request(),scenario=future,reader=True)
        assert f['prospective']['status']=='conditional' and 'future_current_facts_assumption' in f['ordinary']['conditional_reasons'],f
        assert checksum()==before
        cases.append('commercial_offer_transient_group_and_virtual_capacity_no_write')
        # Real authoring, activation and Checkout on the disposable fixture
        # provide an independent oracle for the previously uncreated offer.
        activated=call('activate_oracle',scenario=proposal)
        live=oracle(request(coupon_code='QUOTE_CODE'),1001,'standard',callback='selectPlan7_1_none')
        assert live['campaign']['rule_id']==activated['id']
        assert live['final_price_toman']==v['prospective']['final_price_toman'] and live['units']==v['prospective']['units'],live
        sql(f"UPDATE discounts SET is_active=0 WHERE id={activated['id']}")
        cases.append('commercial_offer_matches_real_native_activation_and_checkout')
        # Existing-rule simulation must not erase legacy usage or admit
        # an exhausted customer under an edited title/discount.
        sql("UPDATE discounts SET used_by='[1001]',can_use=1 WHERE id=11")
        before=checksum()
        edit={'mode':'campaign','rule_id':11,'terms':{'title':'Edited terms','amount':30,'priority':30}}
        e=read(request(),scenario=edit,reader=True)['prospective']
        assert e['offer_outcome']['reason']=='discount_user_limit' and e['campaign']['rule_id']==12,e
        assert checksum()==before
        sql("UPDATE discounts SET used_by=NULL,can_use=-1 WHERE id=11")
        sql("UPDATE discounts SET expire_count=0 WHERE id=21")
        before=checksum()
        z=read(request(coupon_code='QUOTE_CODE'),reader=True)['ordinary']
        assert z['coupon_reason']=='discount_not_found' and z['final_price_toman']==86,z
        assert checksum()==before
        sql("UPDATE discounts SET expire_count=-1 WHERE id=21")
        cases.append('commercial_quote_scenario_priority_explicit_coupon_legacy_usage_and_cap_explanations')
        # Edit the actual existing rule, then compare a fresh real Checkout
        # with the preceding read-only hypothetical result. No new rule ID.
        coupon_edit={'mode':'coupon','rule_id':21,'terms':{'title':'Edited coupon','amount':35,'cap':12}}
        before=checksum()
        hypothetical=read(request(coupon_code='QUOTE_CODE'),scenario=coupon_edit,reader=True)['prospective']
        assert hypothetical['coupon']['rule_id']==21 and hypothetical['coupon']['prospective'],hypothetical
        assert checksum()==before
        assert call('edit_oracle',scenario=coupon_edit)=={'id':21}
        actual=oracle(request(coupon_code='QUOTE_CODE'),1001,'standard',callback='selectPlan7_1_none')
        assert actual['final_price_toman']==hypothetical['final_price_toman'] and actual['units']==hypothetical['units']
        assert actual['coupon']['rule_id']==21 and actual['coupon']['capped_fields']==hypothetical['coupon']['capped_fields']
        # Existing ambiguous codes do not acquire a winner merely because
        # one of their definitions is edited in a hypothetical scenario.
        sql(f"""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,can_use,rule_mode,title,rule_config)
            VALUES (91,'quote_code','percent',15,0,-1,-1,'coupon','Collision','{js(coupon)}')""")
        before=checksum()
        ambiguous=read(request(coupon_code='QUOTE_CODE'),scenario=coupon_edit,reader=True)
        assert ambiguous['ordinary']['coupon_reason']=='discount_not_found',ambiguous
        assert ambiguous['prospective']['coupon_reason']=='discount_not_found' and ambiguous['prospective']['offer_outcome']['status']=='ineligible',ambiguous
        assert checksum()==before
        assert call('edit_oracle',scenario=coupon_edit)=={'id':21}
        assert read(request(coupon_code='QUOTE_CODE'),reader=True)['ordinary']['coupon_reason']=='discount_not_found'
        sql("DELETE FROM discounts WHERE id=91; UPDATE discounts SET amount=10,max_discount=0,title='Explicit coupon' WHERE id=21")
        campaign_edit={'mode':'campaign','rule_id':11,'terms':{'title':'Edited campaign','amount':30,'cap':0,'priority':21}}
        before=checksum()
        hypothetical=read(request(),scenario=campaign_edit,reader=True)['prospective']
        assert checksum()==before and hypothetical['campaign']['rule_id']==11,hypothetical
        assert call('edit_oracle',scenario=campaign_edit)=={'id':11}
        actual=oracle(request(),1001,'standard',callback='selectPlan7_1_none')
        assert actual['final_price_toman']==hypothetical['final_price_toman'] and actual['units']==hypothetical['units']
        sql("UPDATE discounts SET amount=20,max_discount=15,priority=20,title='Current' WHERE id=11")
        cases.append('commercial_quote_existing_rule_edit_native_checkout_and_ambiguous_code_parity')

        # Resolve the common base before independently evaluating policies.
        # A malformed legacy usage list is not zero usage; a proposed route
        # change can nevertheless remove dependence on that evidence.
        sql("UPDATE discounts SET used_by='{}',can_use=1 WHERE id=11")
        before=checksum()
        route_edit={'mode':'campaign','rule_id':11,'terms':{'config':{'routes':['renew'],'stack':True}}}
        v=read(request(),scenario=route_edit,reader=True)
        assert v['ordinary']=={'status':'unavailable','reason':'discount_history_invalid'},v
        assert v['prospective']['campaign']['rule_id']==12 and v['prospective']['final_price_toman']==51,v
        assert v['prospective']['offer_outcome']['status']=='ineligible' and v['incremental_saving_toman'] is None,v
        assert v['prospective']['units']['volume_bytes']['effective_per_item']==3*1073741824,v
        applied=read(request(),scenario=proposal,reader=True)
        assert applied['ordinary']['status']=='unavailable' and applied['prospective']['offer_outcome']['status']=='applied',applied
        assert applied['prospective']['final_price_toman']==61 and applied['incremental_saving_toman'] is None,applied
        outcomes=call('batch',requests=[request(),request(2002)],scenario=proposal,reader=True)
        assert outcomes['summary']['scenario_counts']['outcomes']=={'applied':1,'unknown':1},outcomes
        batch=call('batch',requests=[request(),dict(request(),plan_id=999),request(2002)],scenario=route_edit,reader=True)
        assert batch['summary']['count']==3 and batch['observed']=={'unavailable':2,'ineligible':1},batch
        assert batch['summary']['scenario_counts']['outcomes']=={'ineligible':3},batch
        assert checksum()==before
        missing=read(dict(request(),plan_id=999),scenario=route_edit,reader=True)
        assert missing['ordinary']==missing['prospective'] and missing['ordinary']['status']=='ineligible',missing
        sql("UPDATE discounts SET can_use=-1 WHERE id=11")
        before=checksum()
        limit_edit={'mode':'campaign','rule_id':11,'terms':{'limit':1}}
        v=read(request(),scenario=limit_edit,reader=True)
        assert v['ordinary']['final_price_toman']==86 and v['prospective']['status']=='unavailable',v
        assert v['incremental_saving_toman'] is None,v
        outcome=call('storage_failure',requests=[request()],scenario=limit_edit,reader='partial')
        assert outcome['count']==0 and outcome['storage_failure'] and outcome['summary'] is None,outcome
        assert checksum()==before
        sql("UPDATE discounts SET used_by=NULL,can_use=-1 WHERE id=11")
        cases.append('commercial_quote_independent_policy_failures_and_shared_base')
        # Unknown original timestamp cannot become a negative audience fact.
        sql("""INSERT INTO customer_segments(id,title,definition,revision) VALUES
            (71,'Unknown history','{"kind":"history","metric":"buy","operator":"at_least","count":1,"days":30}',REPEAT('a',32));
            INSERT INTO pays(hash_id,user_id,type,price,request_date,state,plan_id,server_id)
            VALUES ('unknown-paid',2002,'BUY_SUB',100,0,'paid',7,2);
            UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.segments',JSON_ARRAY(71)),priority=99 WHERE id=12;""")
        q=read(request(2002),reader=True)['ordinary']
        assert q['status']=='conditional' and q['final_price_toman'] is None,q
        assert 'promotion_audience_unknown' in q['conditional_reasons'],q
        cases.append('commercial_quote_unknown_higher_priority_not_exact_lower_price')
        sql("UPDATE discounts SET expire_count=0 WHERE id=12")
        before=checksum()
        q=read(request(2002),reader=True)['ordinary']
        assert q['status']=='qualified' and q['campaign']['rule_id']==11,q
        assert checksum()==before
        cases.append('commercial_quote_exhausted_unknown_audience_not_price_critical')
        sql("UPDATE discounts SET is_active=0 WHERE id=12")
        # Pin synthetic authoring tokens after the real edit/activation
        # tests so complete benchmark digests are comparable across runs.
        sql("UPDATE discounts SET admin_state_token='fixture-perf' WHERE id IN (11,12,21)")
        # Bounded stream with one source snapshot; no implicit row limit.
        requests=[request(1001) for _ in range(100)]
        before=checksum()
        batch=call('batch',requests=requests,reader=True)
        assert batch['summary']['count']==100 and batch['observed']=={'qualified':100},batch
        assert batch['sum']==8600 and checksum()==before,batch
        cases.append('commercial_quote_stream_complete_read_only')
        sql("INSERT INTO users(userid,name,username,wallet,date,first_start) VALUES "+",".join(
            f"({uid},'Fixture','',50000,'1700000000','sent')" for uid in range(3000,4000)))
        before=checksum()
        large=call('batch',requests=[request(uid) for uid in range(3000,4000)],reader=True)
        assert large['summary']['count']==1000 and large['observed']=={'qualified':1000},large
        assert large['sum']==86000 and checksum()==before,large
        cases.append('commercial_quote_stream_distinct_customers_no_mutation')
        # Distinct scoped history, positive/negative/unknown membership.
        # Match each streamed result to an independent expected digest.
        sql("""INSERT INTO customer_segments(id,title,definition,revision) VALUES
            (72,'Scoped history','{"kind":"all","conditions":[{"kind":"history","metric":"buy","operator":"at_least","count":6,"days":30},{"kind":"net_spend","operator":"at_least","amount":600,"days":30}]}',REPEAT('a',32));
            UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.segments',JSON_ARRAY(72)) WHERE id=11""")
        stamp=int(time.time())
        for start in range(3000,4000,100):
            rows=[]
            for uid in range(start,start+100):
                for i in range(8):
                    ts=0 if uid%3==2 and i<4 else stamp-(i+1)*86400
                    rows.append(f"('quote-scale-{uid}-{i}',{uid},'BUY_SUB',{100 if uid%3!=1 else 25},{ts},'paid',7,2)")
            sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,plan_id,server_id) VALUES "+",".join(rows))
        before=checksum()
        rich=call('batch',requests=[request(uid) for uid in range(3000,4000)],reader=True)
        counts={};total=0;digest=hashlib.sha256()
        for uid in range(3000,4000):
            status='conditional' if uid%3==2 else 'qualified'
            price=86 if uid%3==0 else (101 if uid%3==1 else None)
            counts[status]=counts.get(status,0)+1
            total+=price or 0
            digest.update(f"{uid}:{status}:{price if price is not None else 'null'}\n".encode())
        assert rich['summary']['count']==1000 and rich['observed']==counts and rich['sum']==total,rich
        assert rich['digest']==digest.hexdigest() and checksum()==before,rich
        cases.append('commercial_quote_complex_history_stream_complete_digest')
        # Multi-rule finite allowance, explicitly entered coupons, varying
        # plans, ordinary/prospective comparisons and duplicate requests.
        # All reads must preserve the independently observed complete result.
        sql(f"""INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES (8,1,2,'Second plan',1296000,1073741824,201,'description',1,'fixture','[1]');
            UPDATE discounts SET expire_count=500,can_use=1,used_by='[3000,3001,3003]' WHERE id=11;
            UPDATE discounts SET is_active=1,priority=30,expire_count=100,can_use=1,used_by='[3000,3002]',
                rule_config=JSON_SET(rule_config,'$.segments',JSON_ARRAY(72)) WHERE id=12;
            INSERT INTO discount_allowance_adjustments(discount_id,userid,actor_userid,kind,source_ref,input_ref,amount,created_at)
            VALUES (11,3000,9001,'user_grant',SHA2('perf-grant-11',256),SHA2('perf-input-11',256),1,NOW(6)),
                   (12,3000,9001,'user_grant',SHA2('perf-grant-12',256),SHA2('perf-input-12',256),1,NOW(6))""")
        nested={'kind':'all','conditions':[{'kind':'history','metric':'buy','operator':'at_least','count':6,'days':30},
            {'kind':'net_spend','operator':'at_least','amount':600,'days':30}]}
        if (ROOT/"src/Customers/HistoryFacts.php").is_file():
            nested={'kind':'all','conditions':[{'kind':'segment_ref','segments':[72]},
                {'kind':'activity','metrics':['buy'],'measure':'median_gap','operator':'exactly','value':86400}]}
        sql(f"""INSERT INTO customer_segments(id,title,definition,revision) VALUES
            (73,'Nested workload','{js(nested)}',REPEAT('c',32))""")
        edit={'mode':'campaign','rule_id':11,'terms':{'title':'Performance scenario','priority':40,'amount':30,
            'config':dict(config,segments=[73])}}
        requests=[dict(customer_id=uid,route='standard',plan_id=7+uid%2,**({'coupon_code':'QUOTE_CODE'} if uid%2==0 else {}))
            for uid in range(3000,3300)]
        requests+=requests[:20]+[request(999999)]
        before=checksum()
        complex_stream=call('batch',requests=requests,scenario=edit,reader=True)
        assert complex_stream['summary']['count']==len(requests),complex_stream
        assert sum(complex_stream['summary']['scenario_counts']['outcomes'].values())==len(requests),complex_stream
        assert complex_stream['observed']['unavailable']==1 and complex_stream['observed']['conditional']>0,complex_stream
        assert checksum()==before
        cases.append('commercial_quote_multi_rule_finite_quota_scenario_varied_plan_complete_stream')
        # Batch only the actual explicit-code owners, including exact
        # strings that are equivalent under Native SQL collation.
        sql("UPDATE discounts SET expire_count=500,can_use=1,used_by='[3000,3002]' WHERE id=21")
        variants=[request(uid,coupon_code=code) for uid,code in [
            (3000,'QUOTE_CODE'),(3002,'QUOTE_CODE'),(3004,'QUOTE_CODE'),
            (3000,'quote_code'),(3006,'quote_code'),(3004,'MISSING_CODE'),
            (3005,'MISSING_CODE'),(3006,'NEW_CODE'),(3009,'NEW_CODE'),
            (3000,'QUOTE_CODE'),(3004,'new_code')]]
        variants+=[request(3000),request(3006)]
        before=checksum()
        fixed=int(time.time())+60
        assert call('parity',requests=variants,scenario=dict(coupon_edit,evaluation_at=fixed),reader=True)=={'count':len(variants)}
        assert call('parity',requests=variants,scenario=dict(cp,evaluation_at=fixed),reader=True)=={'count':len(variants)}
        assert checksum()==before
        assert read(request(3000,coupon_code='QUOTE_CODE'),reader=True)['ordinary']['coupon_reason']=='discount_user_limit'
        sql("UPDATE discounts SET expire_count=-1,can_use=-1,used_by=NULL WHERE id=21")
        cases.append('commercial_quote_explicit_coupon_page_collation_quota_and_scenario_parity')
        # Exercise the real indexed journal, not just legacy usage and
        # grant-only arithmetic. Shape-valid rows in this private fixture.
        payload=js({'request':{'order_id':0,'server_id':2,'plan_id':7,'quantity':1,'price':0,'kind':'BUY'}})
        sql(f"""INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,stage,created_at,updated_at)
            SELECT 'checkout',CONCAT('quote-capacity-',userid),id,userid,'BUY','{payload}',SHA2('{payload}',256),0,
                CASE WHEN userid=3000 THEN 'funded' WHEN userid=3003 THEN 'cancelled' ELSE 'completed' END,NOW(6),NOW(6)
            FROM users WHERE userid IN (3000,3001,3002,3003);
            INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason)
            SELECT 11,id,userid,CASE userid WHEN 3000 THEN 'held' WHEN 3001 THEN 'consumed' WHEN 3002 THEN 'restored' ELSE 'released' END,
                created_at,CASE WHEN userid IN (3001,3002) THEN created_at END,
                CASE WHEN userid=3003 THEN created_at END,CASE WHEN userid=3002 THEN created_at END,
                CASE WHEN userid IN (3002,3003) THEN 'fixture' END
            FROM service_operations WHERE command_kind='checkout' AND command_ref LIKE 'quote-capacity-%'""")
        before=checksum()
        owners=[3000,3001,3002,3003,3004,3005]
        assert call('capacity_parity',rule_id=11,users=owners)==[
            'discount_user_limit','discount_user_limit',None,'discount_user_limit',None,None]
        # The observed hold counts against global remaining even with
        # user grants. Restored/released do not count as live holds.
        sql("UPDATE discounts SET expire_count=1 WHERE id=11")
        assert call('capacity_parity',rule_id=11,users=owners)==['discount_not_found']*len(owners)
        sql("UPDATE discounts SET expire_count=500 WHERE id=11")
        before=checksum()
        sample=requests[:12]+requests[254:259]+requests[-3:]
        assert call('parity',requests=sample,scenario=dict(edit,evaluation_at=int(time.time())+60),reader=True)=={'count':len(sample)}
        assert checksum()==before
        sql("""DELETE FROM discount_redemptions WHERE service_operation_id IN
                (SELECT id FROM service_operations WHERE command_kind='checkout' AND command_ref LIKE 'quote-capacity-%');
            DELETE FROM service_operations WHERE command_kind='checkout' AND command_ref LIKE 'quote-capacity-%'""")
        cases.append('commercial_quote_page_capacity_matches_locked_journal_and_individual')
        # Restore the ordinary audience/capacity for the integrated harness.
        sql("""UPDATE discounts SET rule_config=JSON_REMOVE(rule_config,'$.segments'),expire_count=-1,can_use=-1,used_by=NULL WHERE id=11;
            UPDATE discounts SET is_active=0,expire_count=0,can_use=-1,used_by=NULL WHERE id=12;
            DELETE FROM discount_allowance_adjustments WHERE source_ref IN (SHA2('perf-grant-11',256),SHA2('perf-grant-12',256))""")

        # The advanced fact module is introduced by the separate #321 package.
        if (ROOT/"src/Customers/HistoryFacts.php").is_file():
            # Effective combined candidate: native graph and commercial reads.
            sql("""INSERT INTO customer_segments(id,title,definition,revision) VALUES
                (81,'Native leaf','{"kind":"users","ids":[1001]}',REPEAT('a',32)),
                (82,'Native parent','{"kind":"segment_ref","segments":[81]}',REPEAT('b',32)),
                (83,'Extra group','{"kind":"users","ids":[2002]}',REPEAT('c',32));
                UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.segments',JSON_ARRAY(82)) WHERE id=11;""")
            before=checksum()
            q=read(request(),reader=True)['ordinary']
            assert q['status']=='qualified' and q['campaign']['rule_id']==11,q
            original_revision=q['campaign']['group_revisions'][0]['revision']
            p2=dict(proposal,terms=dict(proposal['terms'],config={'routes':['standard'],'stack':True,'segments':[82]}),
                    prospective_group={'kind':'segment_ref','segments':[83]})
            for uid in (1001,2002):
                result=read(request(uid),scenario=p2,reader=True)
                q=result['prospective']
                assert q['offer_outcome']['status']=='applied',q
                assert result['prospective_group_revisions'][0]['id']==83
                assert result['prospective_group_revisions'][0]['revision']
            assert checksum()==before
            at=int(time.time())+60
            versioned=dict(p2,evaluation_at=at)
            before=checksum()
            original=read(request(2002),scenario=versioned,reader=True)
            assert checksum()==before
            sql('''UPDATE customer_segments SET definition='{"kind":"users","ids":[1001]}' WHERE id=83''')
            before=checksum()
            changed=read(request(2002),scenario=versioned,reader=True)
            assert changed['scenario_revision']!=original['scenario_revision']
            assert changed['prospective_group_revisions']!=original['prospective_group_revisions']
            assert changed['prospective']['offer_outcome']['status']=='ineligible',changed
            assert checksum()==before
            sql("""UPDATE customer_segments SET definition='{"kind":"users","ids":[2002]}' WHERE id=81""")
            before=checksum()
            q=read(request(2002),reader=True)['ordinary']
            assert q['campaign']['group_revisions'][0]['revision']!=original_revision,q
            assert checksum()==before
            sql("UPDATE customer_segments SET archived_at=UTC_TIMESTAMP(6) WHERE id=81")
            before=checksum()
            q=read(request(2002),reader=True)['ordinary']
            assert q['final_price_toman'] is None and 'promotion_audience_unknown' in q['conditional_reasons'],q
            assert checksum()==before
            cases.append('combined_native_graph_commercial_revision_unknown_and_prospective_reference')
        # Duplicate owner identity and mid-page iterator failure cannot
        # silently become an admitted customer or a complete batch.
        sql("ALTER TABLE users DROP INDEX idx_users_userid_v1, ADD INDEX idx_users_userid_v1(userid)")
        sql("INSERT INTO users(userid,name,username,date) VALUES (3000,'Duplicate','','1700000000')")
        before=checksum()
        duplicate=call('batch',requests=[request(3000),request(3001),request(3000)],reader=True)
        assert duplicate['summary']['count']==3 and duplicate['observed']['unavailable']==2,duplicate
        assert read(request(3000),reader=True)['ordinary']['reason']=='commercial_customer_identity_unavailable'
        assert call('iterator_failure',requests=[request(3001),request(3002)],reader=True)=={'count':2,'reason':'fixture_iterator_failed'}
        assert checksum()==before
        cases.append('commercial_quote_duplicate_identity_and_failing_iterator_prefix')
        print(json.dumps({'measurement_repeated':batch,'measurement_distinct':large,'measurement_history':rich,'measurement_scenario':complex_stream,'measurement_registry_batch':registry_batch_metrics},separators=(',',':')))
    return cases

if __name__=='__main__':
    print(json.dumps({'status':'PASS','scenarios':verify_quotes(),'external_requests':0,'production_mutations':0}))
