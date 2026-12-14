#!/usr/bin/env python3
"""Actual sales keyboard, date report and discount redemption on current schema.

Shape-valid local history fixtures distinguish receipt, operation and ledger
facts. No production, merchant, provider or Telegram calls.
"""
from catalog_fixture import message as catalog_message
import argparse
import json
from pathlib import Path
import subprocess
import time
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import database_fixture as owned
from source_fixture import write_extracted_driver
from database_fixture import sql_command

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]
DRIVER=r'''<?php
declare(strict_types=1);
$root=$argv[1];
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
set_error_handler(static function($n,$s){throw new ErrorException($s,0,$n);});
$connection=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$connection->set_charset('utf8mb4');
date_default_timezone_set('Asia/Tehran');
$connection->query("SET time_zone='+03:30'");
require $root.'/src/Finance/PaymentLifecycle.php';
require_once $root.'/src/Finance/Discounts.php';
require_once $root.'/tools/source_scan.php';
$botState=['walletState'=>'on'];
$cancelKey=$removeKeyboard='{}';
$from_id=$admin=9001;$events=[];
function sendMessage(...$a){$GLOBALS['events'][]=$a;return (object)['ok'=>true];}
function editText($mid,$body,$keys,$parse='HTML',$actor=null){
    return \AchBot\Telegram\Messages\editText('bot',$GLOBALS['from_id'],$mid,$body,$keys,$parse,$actor);
}
function bot($method,$args=[]) {
    if ($method==='editMessageText' && in_array($GLOBALS['x']['op']??null,['stats_route','exclusions_route'],true)) {
        $GLOBALS['events'][]=[$method,$args];
        return (object)['ok'=>true,'result'=>(object)['chat'=>(object)['id'=>$args['chat_id']],'message_id'=>$args['message_id']]];
    }
    if ($method!=='getChat') throw new RuntimeException('unexpected_transport');
    return (object)['ok'=>true,'result'=>(object)['first_name'=>'Fixture','username'=>'fixture']];
}
function achbotNotifyAdmins(...$a){$GLOBALS['events'][]=$a;return true;}
require_once $root.'/src/Finance/ReceiptHelpers.php';
foreach (['fetchData','sendRankingReport','getBotReportKeys','calculateSalesBetweenDates','getPaymentSumInRange','getOrderCountInRange','getUserInfoKeys','achbotMutateBotStates','achbotBotToggleDefinitions','setSettings'] as $name)
{
    $function=str_replace('__DIR__',var_export($root,true),achbotExtractFunction($root.'/config.php',$name));
    // Pin only the report's request-time dependency, including real route
    // calls. All production SQL, rendering and other clocks stay unchanged.
    if ($name==='getBotReportKeys') $function=str_replace('function getBotReportKeys(', 'function fixtureReportKeys(', $function);
    eval($function);
}
function getBotReportKeys($data=null,string|array|null &$body=null,int $page=0) {
    return fixtureReportKeys($data,$body,$page,(int)$GLOBALS['x']['report_now']);
}
$x=json_decode($argv[4],true,512,JSON_THROW_ON_ERROR);
if (in_array($x['op'],['report','stats_menu','stats_route','range','payments','scheduled','exclusions_route'],true))
    $botState=json_decode(achbotProviderRow($connection,"SELECT value FROM setting WHERE type='BOT_STATES'")['value'],true,512,JSON_THROW_ON_ERROR);

if ($x['op']==='report') {
    $body=$again=achbotMessage('labels.admin_sales_stats');
    $r=json_decode(getBotReportKeys('stats_sales',$body),true,512,JSON_THROW_ON_ERROR);
    if ($r!==json_decode(getBotReportKeys('stats_sales',$again),true,512,JSON_THROW_ON_ERROR) || $body!==$again)
        throw new RuntimeException('unstable report');
    $r['body']=$body;
} elseif ($x['op']==='receipt_stats') {
    $r=json_decode(buildAdminKeyboardWithStats($connection,'approve','decline','fixture',$x['owner']),true,512,JSON_THROW_ON_ERROR);
} elseif ($x['op']==='user_info') {
    $r=getUserInfoKeys($x['owner']);
} elseif ($x['op']==='ranking_rows') {
    sendRankingReport($x['rows'],'Fixture');
    $r=$events;
} elseif ($x['op']==='stats_menu') {
    $titles=['stats_users'=>achbotMessage('bot.bot.webhook_ingress_authenticated.text.d4b423ba4f'),
        'stats_orders'=>achbotMessage('labels.admin_subscription_stats'),
        'stats_sales'=>achbotMessage('labels.admin_sales_stats')];
    $body=$titles[$x['menu']]??'';
    $keys=getBotReportKeys($x['menu'],$body,(int)($x['page']??0));
    $r=$keys===false?$events:json_decode($keys,true,512,JSON_THROW_ON_ERROR)+['body'=>$body];
} elseif ($x['op']==='stats_route') {
    require_once $root.'/src/Admin/Access.php';
    require_once $root.'/src/Telegram/Conversation.php';
    require_once $root.'/src/Telegram/Messages.php';
    $from_id=(int)$x['actor'];
    $userInfo=fetchData("SELECT * FROM users WHERE userid=?",['i',$from_id])->fetch_assoc();
    $message_id=81;$data=$x['callback'];$botToken='7000000001:fixture';
    $sourceMessage=['message_id'=>$x['source_id']??81,'chat'=>['type'=>'private','id'=>$x['chat']??$from_id],
        'from'=>['is_bot'=>true,'id'=>$x['bot_id']??7000000001],
        'reply_markup'=>['inline_keyboard'=>$x['keys']]];
    $sourceMessage+=($x['rich']??false)?['rich_message'=>['blocks'=>[]]]:['text'=>'Fixture'];
    $update=json_decode(json_encode(['callback_query'=>['data'=>$data,'from'=>['id'=>$from_id,'is_bot'=>false],
        'message'=>$sourceMessage]],JSON_THROW_ON_ERROR));
    $source=file_get_contents($root.'/botRuntime.php');
    $start=strpos($source,'$statOptions = [');$end=strpos($source,"require __DIR__ . '/src/Admin/Roles.php';",$start);
    if ($start===false || $end===false) throw new RuntimeException('stats_route_boundary');
    register_shutdown_function(static function(){echo json_encode(['result'=>$GLOBALS['events']],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);});
    eval(substr($source,$start,$end-$start));
    exit;
 } elseif ($x['op']==='exclusions_route') {
    require_once $root.'/src/Database/Lock.php';
    require_once $root.'/src/Admin/StatisticsSettings.php';
    require_once $root.'/src/Telegram/Messages.php';
    $from_id=(int)$x['actor'];$botToken='7000000001:fixture';
    $userInfo=fetchData("SELECT * FROM users WHERE userid=?",['i',$from_id])->fetch_assoc();
    $actor=['id'=>$from_id,'is_bot'=>false];$chat=['type'=>'private','id'=>$x['chat']??$from_id];
    $message=['message_id'=>81,'chat'=>$chat,'date'=>time()];
    if (isset($x['callback'])) {
        $message+=['from'=>['id'=>$x['bot_id']??7000000001,'is_bot'=>true],
            'reply_markup'=>['inline_keyboard'=>$x['keys']]];
        $frame=['callback_query'=>['data'=>$x['callback'],'from'=>$actor,'message'=>$message]];
    } else $frame=['message'=>$message+['from'=>$actor,'text'=>$x['text']]];
    $update=json_decode(json_encode(['update_id'=>$x['update']]+$frame,JSON_THROW_ON_ERROR));
    $handled=achbotStatisticsExclusionsRoute($connection,$from_id,$update,$userInfo,$cancelKey);
    $r=['handled'=>$handled,'events'=>$events,'state'=>$botState];
} elseif ($x['op']==='range') {
    calculateSalesBetweenDates($x['start'],$x['end']);$r=$events;
} elseif ($x['op']==='payments') {
    getBotReportKeys('top_50_pays');$r=$events;
 } elseif ($x['op']==='scheduled') {
    require_once $root.'/src/Database/Lock.php';
    $botState=['rewaredTime'=>24,'rewardChannel'=>'@fixture','lastRewardMessage'=>0]+$botState;
    $channelLock='Fixture';
    $source=file_get_contents($root.'/settings/rewardReport.php');
    $start=strpos($source,'$rewaredTime =');$end=strpos($source,'// AChBot backup:',$start);
    if ($start===false || $end===false) throw new RuntimeException('report_source_boundary');
    eval(str_replace('__DIR__',var_export($root.'/settings',true),substr($source,$start,$end-$start)));
    $r=$events;
} elseif ($x['op']==='payment_sum') {
    $r=getPaymentSumInRange($connection,$x['owner'],0);
} elseif ($x['op']==='pin') {
    require_once $root.'/src/Finance/CheckoutAdmission.php';
    $connection->begin_transaction();
    achbotProviderPinPayment($connection,$x['pay']);
    $p=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$x['pay']]);
    $plan=achbotProviderRow($connection,'SELECT duration_seconds,volume_bytes FROM server_plans WHERE id=?','i',[(int)$p['plan_id']]);
    achbotCheckoutSealDraftLocked($connection,$x['pay'],$p,$plan,['remark'=>'digits']);
    $connection->commit();$r=true;
} elseif ($x['op']==='discount') {
    $from_id=$x['owner'];
    $r=achbotDiscountApplyCode($connection,$x['pay'],$x['code'],$from_id,$botState,$x['editor']??null);
} elseif ($x['op']==='audience_facts') {
    require_once $root.'/src/Customers/Audience.php';
    $r=[];
    foreach ($x['definitions'] as $definition) {
        $facts=[];
        achbotAudienceVisit($connection,$definition,$x['now'],[],static function(array $page)use(&$facts):bool {
            foreach ($page as $row) $facts[$row['userid']]=$row['matched'];
            return true;
        });
        $connection->begin_transaction();
        try {
            foreach ($x['users'] as $uid) {
                $row=achbotProviderRow($connection,'SELECT id FROM users WHERE userid=?','i',[$uid]);
                if (achbotAudienceMatchFact($connection,(int)$row['id'],$definition,$x['now'],true)!==$facts[$uid])
                    throw new RuntimeException('native_activity_locked_parity');
            }
        } finally {$connection->rollback();}
        $r[]=array_map(static fn($uid)=>$facts[$uid],$x['users']);
    }
} elseif ($x['op']==='history') {
    $r=achbotCustomerHistoryCount($connection,$x['owner'],'buy',0,'older',false,time());
} else throw new RuntimeException('unknown fixture operation');
echo json_encode(['result'=>$r,'events'=>$events],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
'''

# Separate connection holds the real owner lock across preview and final
# redemption. Release only after the competing process is waiting on it.
LOCKER=r'''<?php
$db=new mysqli('localhost','root','',$argv[2],0,$argv[1]);
$db->begin_transaction();
$db->query("SELECT id FROM users WHERE userid=2009 FOR UPDATE");
file_put_contents($argv[3],'ready');
$deadline=microtime(true)+20;
while (!is_file($argv[4]) && microtime(true)<$deadline) usleep(10000);
if (!is_file($argv[4])) {$db->rollback();exit(7);}
$db->query("UPDATE service_operations SET stage='completed' WHERE userid=2009 AND command_kind='checkout'");
$db->commit();
'''

def overview(body):
    assert body['is_rtl'] is True and body['skip_entity_detection'] is True, body
    assert set(body)=={'blocks','is_rtl','skip_entity_detection'}
    blocks=body['blocks']
    assert blocks[0]['type']=='heading' and blocks[0]['size']==1 and blocks[0]['text']
    def measure(blocks):
        chars=units=0
        for block in blocks:
            units+=1
            if block['type']=='table':
                units+=len(block['cells'])
                for row in block['cells']:
                    for cell in row:
                        t=cell['text']
                        chars+=len(t['text'] if isinstance(t,dict) else t)
            elif block['type']=='details':
                chars+=len(block['summary'])
                c,u=measure(block['blocks'])
                chars+=c;units+=u
            else:
                chars+=len(block['text'])
        return chars,units
    chars,units=measure(blocks)
    assert chars<=32768 and units<=500,(chars,units)
    groups=[];heading='';collapsed=False
    for node in blocks[1:]:
        if node['type']=='heading':
            assert node['size']==3
            heading=node['text'];collapsed=False
            continue
        if node['type']=='details':
            assert not node.get('is_open')
            heading=node['summary'];collapsed=True
            assert len(node['blocks'])==1
            node=node['blocks'][0]
        if node['type']=='paragraph':
            assert node['text']==catalog_message('admin_settings.config.stats.empty')
            groups.append((heading,collapsed,[]))
            heading='';collapsed=False
            continue
        assert node['type']=='table'
        assert all(node[k] is True for k in ('is_bordered','is_striped','is_compact'))
        assert node['cells'][0]==[
            {'text':catalog_message('admin_settings.config.stats.value'),'align':'center','valign':'middle','is_header':True},
            {'text':catalog_message('admin_settings.config.stats.metric'),'align':'center','valign':'middle','is_header':True}]
        rows=[]
        for row in node['cells'][1:]:
            assert len(row)==2
            value,label=row
            assert all(c['align']=='center' and c['valign']=='middle' and not c.get('is_header') for c in row)
            assert value['text']['type']=='bold' and isinstance(label['text'],str)
            rows.append((label['text'],value['text']['text']))
        groups.append((heading,collapsed,rows))
        heading='';collapsed=False
    return groups

def facts(groups):
    return dict(pair for _,_,rows in groups for pair in rows)

def actions(view):
    return [b['callback_data'] for row in view['inline_keyboard'] for b in row]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-disposable',action='store_true',required=True)
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    cases=[]
    now=int(time.time())
    tehran=ZoneInfo('Asia/Tehran')
    day=datetime.fromtimestamp(now,tehran).replace(hour=0,minute=0,second=0,microsecond=0)
    today=day.date().isoformat()
    next_midnight=int((day+timedelta(days=1)).timestamp())
    with owned.owned_database(databases=(DB,)) as (w,e):
        def sql(q):return sql_command(w,e,"SET time_zone='+03:30'; "+q,DB).strip()
        driver=w/'sales-discount.php';write_extracted_driver(driver, DRIVER, ROOT, {
            'config.php': ['fetchData','sendRankingReport','getBotReportKeys','calculateSalesBetweenDates',
                           'getPaymentSumInRange','getOrderCountInRange','getUserInfoKeys','achbotMutateBotStates','achbotBotToggleDefinitions','setSettings'],
        })
        def command(spec):
            return ['php','-n','-d','extension=mysqlnd','-d','extension=mysqli','-d','extension=tokenizer',
                '-d','allow_url_fopen=0','-d','disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail',
                str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps({'report_now':now,**spec})]
        def invoke(op,**kw):
            p=subprocess.run(command(dict(op=op,**kw)),env=e,text=True,capture_output=True,timeout=25)
            assert p.returncode==0 and not p.stderr,(op,p.returncode,p.stdout[-1000:],p.stderr[-1000:])
            return json.loads(p.stdout)['result']
        def literal(value):return "'"+str(value).replace("'","''")+"'"
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"walletState\":\"on\",\"sellState\":\"on\"}')")
        for uid in range(2001,2012):
            sql(f"INSERT INTO users(userid,name,username,wallet,date,is_agent) VALUES({uid},'Fixture','fixture{uid}',1000000,'1700000000',{int(uid==2003)})")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Fixture A','100','a','',1,1),(3,'Fixture B','100','b','',1,1),(4,'Fixture Empty','100','c','',1,1)")
        sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (7,1,2,'Plan A',2592000,2147483648,100,'',1,'fixture','[1]'),(8,1,3,'Plan B',2592000,2147483648,100,'',1,'fixture','[1]')")
        sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Fixture category',0,1)")
        sql("INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES(2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1)")
        def pay(uid,tag,price,state,typ='BUY_SUB',server=2,plan=7,stamp=None,context=None):
            ctx='NULL'
            sql(f"INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id,checkout_draft_context,draft_expires_at) VALUES ('{tag}',{uid},'{typ}',{price},{now if stamp is None else stamp},'{state}',{server},{plan},{ctx},{(now if stamp is None else stamp)+1800 if ctx!='NULL' else 'NULL'})")
            pid=int(sql(f"SELECT id FROM pays WHERE hash_id='{tag}'"))
            if context is not None: assert invoke('pin',pay=pid)
            return pid
        def operation(uid,tag,price,stage,*,pid=None,kind='BUY',refund=0,server=2,plan=7,age=0,quantity=1):
            command_kind='checkout' if pid else 'automatic_renewal'
            ref=str(pid) if pid else tag
            row=int(sql(f"SELECT id FROM users WHERE userid={uid}"))
            payload=literal(json.dumps({'request':{'order_id':0 if kind=='BUY' else 99,'server_id':server,
                'plan_id':plan,'price':price,'quantity':quantity,'kind':kind}},separators=(',',':')))
            # Issue first, then bind the original debit/refund evidence.
            sql(f"INSERT INTO service_operations(command_kind,command_ref,user_row_id,userid,kind,quote_payload,quote_sha256,price_toman,created_at,updated_at) VALUES ('{command_kind}','{ref}',{row},{uid},'{kind}',{payload},SHA2({payload},256),{price},FROM_UNIXTIME({now-age}),NOW(6))")
            op=int(sql(f"SELECT id FROM service_operations WHERE command_kind='{command_kind}' AND command_ref='{ref}'"))
            debit='NULL';credit='NULL'
            if price and stage not in ('awaiting_funds',):
                sql(f"INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at) VALUES ('service_debit','{op}',0,{row},{uid},-{price},1000000,{1000000-price},0,NOW(6))")
                debit=sql(f"SELECT id FROM wallet_entries WHERE source_kind='service_debit' AND source_ref='{op}'")
            if refund:
                sql(f"INSERT INTO wallet_entries(source_kind,source_ref,leg,user_row_id,userid,delta_toman,balance_before,balance_after,actor_userid,created_at) VALUES ('service_refund','{op}',0,{row},{uid},{refund},{1000000-price},{1000000-price+refund},9001,NOW(6))")
                credit=sql(f"SELECT id FROM wallet_entries WHERE source_kind='service_refund' AND source_ref='{op}'")
            resolution=f",resolution_kind='refunded',resolved_by=9001,resolved_at=NOW(6),refund_entry_id={credit},cancelled_count=1" if refund else ''
            sql(f"UPDATE service_operations SET stage='{stage}',debit_entry_id={debit},reserved_count={quantity if kind=='BUY' and stage!='awaiting_funds' else 0}{resolution} WHERE id={op}")
            if pid:sql(f"UPDATE pays SET checkout_operation_id={op} WHERE id={pid}")
            return op
        # A credited but cancelled original and a funded-only command are
        # not sales; external and direct Wallet completion each count once.
        p=pay(2001,'invalidated',100000,'paid')
        operation(2001,'invalidated',100000,'cancelled',pid=p,refund=100000)
        p=pay(2002,'funded',200000,'paid_with_wallet')
        operation(2002,'funded',200000,'funded',pid=p)
        p=pay(2003,'external-complete',300000,'paid')
        operation(2003,'external-complete',300000,'completed',pid=p)
        p=pay(2004,'wallet-complete',400000,'paid_with_wallet',server=3,plan=8)
        operation(2004,'wallet-complete',400000,'completed',pid=p,server=3,plan=8)
        operation(2004,'auto-cycle',50000,'completed',kind='RENEW',server=3,plan=8)
        p=pay(2005,'full-refund',600000,'paid_with_wallet')
        operation(2005,'full-refund',600000,'cancelled',pid=p,refund=600000)
        p=pay(2006,'partial',100000,'paid_with_wallet')
        operation(2006,'partial',100000,'completed',pid=p,refund=50000,quantity=2)
        pay(2007,'historical',70000,'approved',stamp=now-60*86400)
        pay(2008,'topup',800000,'paid',typ='INCREASE_WALLET',server=0,plan=0)
        pay(2008,'abandoned',900000,'expired')
        # Credited receipt with no service debit at all (late invalidation).
        p=pay(2010,'late-credit',110000,'paid')
        op=operation(2010,'late-credit',110000,'awaiting_funds',pid=p)
        sql(f"UPDATE service_operations SET stage='cancelled',failure_code='service_subject_superseded' WHERE id={op}")
        # Reuse the same Native originals and ledger evidence as reporting.
        # Count operations separately from retained quantities and net money.
        def activity(metrics,measure,value,**extra):
            return dict(kind='activity',metrics=metrics,measure=measure,operator='exactly',value=value,**extra)
        def af(definitions,users):
            return invoke('audience_facts',definitions=definitions,users=users,now=now)
        scope={'servers':[3],'plans':[8],'categories':[1]}
        window={'kind':'absolute','from':now,'to':now}
        owners=[2001,2002,2003,2004,2005,2006,2007,2008]
        actual=af([activity(['buy'],'count',1),activity(['buy'],'quantity',1),
            activity(['buy','renew'],'sum',450000),activity(['buy','renew'],'count',2,scope=scope,period=window),
            activity(['buy','renew'],'mean',225000,scope=scope),
            activity(['buy','renew'],'last_gap',0,scope=scope),
            activity(['buy'],'sum',50000),activity(['topup'],'sum',800000)],owners)
        assert actual==[
            [False,False,True,True,False,True,True,False],
            [False,False,True,True,False,True,True,False],
            [False,False,False,True,False,False,False,False],
            [False,False,False,True,False,False,False,False],
            [None,None,None,True,None,None,None,None],
            [None,None,None,True,None,None,None,None],
            [False,False,False,False,False,True,False,False],
            [False,False,False,False,False,False,False,True]],actual
        # Journal states have distinct semantics: a reservation or released
        # benefit is not consumption; a restored use remains historical.
        sql("""INSERT INTO discounts(id,hash_id,type,amount,expire_date,expire_count,used_by)
            VALUES (991,'audience-journal-fixture','percent',5,0,10,'[2007]');
            INSERT INTO discount_redemptions(discount_id,service_operation_id,userid,state,held_at,consumed_at,released_at,restored_at,terminal_reason)
            SELECT 991,id,userid,
              CASE userid WHEN 2001 THEN 'restored' WHEN 2002 THEN 'held' WHEN 2003 THEN 'consumed' ELSE 'released' END,
              created_at,CASE WHEN userid IN (2001,2003) THEN created_at END,
              CASE WHEN userid=2005 THEN created_at END,CASE WHEN userid=2001 THEN created_at END,
              CASE WHEN userid IN (2001,2005) THEN 'fixture' END
            FROM service_operations WHERE userid IN (2001,2002,2003,2005)""")
        def used(status,**extra):
            return dict(kind='promotion_use',rules=[991],status=status,operator='at_least',value=1,**extra)
        actual=af([used('consumed'),used('ever_consumed'),used('restored'),used('ever_consumed',period=window),
            dict(used('consumed'),negated=True)],[2001,2002,2003,2005,2007])
        assert actual==[
            [False,False,True,False,True],[True,False,True,False,True],
            [True,False,False,False,False],[True,False,True,False,None],[True,True,False,True,False]],actual
        sql("DELETE FROM discount_redemptions WHERE discount_id=991; DELETE FROM discounts WHERE id=991")
        # Incomplete ledger proof cannot be substituted with receipt value.
        op=int(sql("SELECT id FROM service_operations WHERE userid=2006 AND stage='completed'"))
        sql(f"UPDATE wallet_entries SET delta_toman=-90000,balance_after=910000 WHERE source_kind='service_debit' AND source_ref='{op}'")
        assert af([activity(['buy'],'count',1),activity(['buy'],'quantity',1),activity(['buy'],'sum',50000),
            dict(activity(['buy'],'sum',50000),negated=True)],[2006])==[[True],[True],[None],[None]]
        sql(f"UPDATE wallet_entries SET delta_toman=-100000,balance_after=900000 WHERE source_kind='service_debit' AND source_ref='{op}'")
        cases.append('advanced_audience_native_refund_automatic_renewal_and_journal_evidence')
        # Distinct report date windows and original plan/server ownership.
        report=invoke('report')
        body=report['body']
        groups=overview(body)
        assert len(groups)==8 and [g[1] for g in groups]==[False,False]+[True]*6,groups
        assert groups[0][2][0][0]=='📈 فروش کل' and groups[0][2][1][0]==catalog_message('admin_settings.config.sales_operation_count')
        assert groups[1][0]==catalog_message('admin_settings.config.stats.sales_periods')
        assert groups[2][0]==catalog_message('admin_settings.config.stats.wallet_abandoned')
        by_label=facts(groups)
        expected={
            '📈 فروش کل':870000,'فروش ماه':800000,'ماه':300000,
            'مجموع فروش با کیف پول':500000,
        }
        for label,amount in expected.items():
            assert by_label[label].startswith(f'{amount:,} '),(label,by_label.get(label),body)
        assert by_label[catalog_message('admin_settings.config.sales_operation_count')]=='5',body
        assert by_label['تعداد فروش با کیف پول']=='3 عملیات',body
        assert '4' in by_label['کاربران با خرید رها شده'],body
        assert groups[3][0]==catalog_message('admin_settings.config.get_plan_title.button.ec06326997')
        def section(key):
            title=catalog_message('admin_settings.config.get_plan_title.button.'+key)
            return dict(next(rows for heading,_,rows in groups if heading==title))
        for section_key,label,amount in [('e24c37f91d','Fixture A (#2)',420000),('e24c37f91d','Fixture B (#3)',450000),
                ('b5fda480a4','Fixture A (#2)',350000),('b5fda480a4','Fixture B (#3)',450000),
                ('e24c37f91d','Fixture Empty (#4)',0),('ee3938f6be','Plan A (#7)',420000),('ee3938f6be','Plan B (#8)',450000)]:
            assert section(section_key)[label].startswith(f'{amount:,} '),(section_key,label,body)
        assert {b['callback_data'] for row in report['inline_keyboard'] for b in row}=={
            'top_50_pays','top_50_pays_month','top_50_pays_week','top_50_pays_24h','custom_sales_date','show_stats_menu'}
        cases.append('actual_sales_body_net_completed_value_wallet_origin_and_original_windows')
        assert [row[0]['text'] for row in report['inline_keyboard'][:4]]==[
            '📈 50 بیشترین مبلغ پرداختی تا امروز','📅 50 بیشترین مبلغ پرداختی ماه گذشته',
            '🗓 50 بیشترین مبلغ پرداختی 7 روز گذشته','⏱ 50 بیشترین مبلغ پرداختی 24 ساعت گذشته']
        cases.append('approved_sales_rich_grouping_and_rank_buttons')
        # Exercise the real route, existing capability and source-proof checks,
        # and native wire adapters together without a real Telegram request.
        menu=invoke('stats_menu',menu='show_stats_menu')
        def navigate(actor,callback,source,**extra):
            return invoke('stats_route',actor=actor,callback=callback,keys=source['inline_keyboard'],**extra)
        for view in ('stats_users','stats_orders','stats_sales'):
            events=navigate(9001,view,menu)
            assert len(events)==1 and events[0][0]=='editMessageText',events
            wire=events[0][1]
            assert wire['chat_id']==9001 and wire['message_id']==81 and 'text' not in wire
            overview(wire['rich_message'])
            current=json.loads(wire['reply_markup'])
            back=navigate(9001,'show_stats_menu',current,rich=True)
            assert len(back)==1 and back[0][0]=='editMessageText'
            assert back[0][1]['message_id']==81 and 'rich_message' not in back[0][1]
            assert json.loads(back[0][1]['reply_markup'])=={'inline_keyboard':menu['inline_keyboard']}
        assert not navigate(1001,'stats_sales',menu)
        assert not navigate(9002,'stats_sales',menu)
        sql("INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','manager')")
        assert navigate(9002,'stats_sales',menu)[0][1]['chat_id']==9002
        assert not navigate(9002,'stats_sales',menu,bot_id=7000000002)
        assert not navigate(9002,'stats_sales',menu,source_id=82)
        assert not navigate(9002,'stats_sales',menu,chat=9001)
        assert not navigate(9002,'stats_sales_p1',menu)
        sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_9002'")
        assert not navigate(9002,'show_stats_menu',report,rich=True)
        sql("DELETE FROM setting WHERE type='ADMIN_ROLE_9002'")
        cases.append('stats_route_native_edit_back_and_existing_role_boundary')

        # Exercise the actual character limit with maximum-sized stored names,
        # including ampersands, markup-like content and leading operator emoji.
        # A second pass uses short labels to exercise the independent block limit.
        for long in (True,False):
            name='🧑‍💻 &<fixture> '+('آ'*150 if long else 'A')
            for sid in range(100,400):
                sql(f"INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES ({sid},{literal(name)},'100','x','',1,1)")
            for menu,multiplicity in [('stats_sales',2),('stats_orders',1)]:
                seen=[];page=0;pages=[]
                while True:
                    v=invoke('stats_menu',menu=menu,page=page)
                    groups_page=overview(v['body'])
                    pages.append(v)
                    seen.extend(label for _,_,rows in groups_page for label,_ in rows)
                    nav=actions(v)
                    if page: assert f'{menu}_p{page-1}' in nav
                    if page==0 and f'{menu}_p1' in nav:
                        events=navigate(9001,f'{menu}_p1',v,rich=True)
                        assert len(events)==1 and events[0][1]['rich_message']==invoke('stats_menu',menu=menu,page=1)['body']

                    assert 'show_stats_menu' in nav
                    if f'{menu}_p{page+1}' not in nav:break
                    page+=1
                    assert page<20
                if long or multiplicity==2: assert len(pages)>1
                for sid in range(100,400):
                    assert seen.count(f'{name} (#{sid})')==multiplicity
                assert any('&<fixture>' in label for label in seen) and not any('&amp;' in label for label in seen)
                assert invoke('stats_menu',menu=menu,page=9999)==pages[-1]
                assert invoke('stats_menu',menu=menu,page=-1)==pages[0]
            sql('DELETE FROM server_info WHERE id BETWEEN 100 AND 399')
        cases.append('report_native_length_pagination_and_literal_server_labels')
        # Sales empty dynamic server/plan groups remain collapsed and explicit.
        sql("DELETE FROM server_info WHERE id IN (2,3,4)")
        empty_view=overview(invoke('stats_menu',menu='stats_sales')['body'])
        assert empty_view[4][1:] == (True,[]) and empty_view[5][1:] == (True,[])
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Fixture A','100','a','',1,1),(3,'Fixture B','100','b','',1,1),(4,'Fixture Empty','100','c','',1,1)")
        cases.append('report_empty_collapsed_server_groups')
        # Explicit payment history remains receipt-based, including incoming
        # money credited despite invalidated services and independent topups.
        assert invoke('payment_sum',owner=2010).startswith('110,000 ')
        payment_views=[x[0] for x in invoke('payments')]
        assert all(v['is_rtl'] and v['skip_entity_detection'] for v in payment_views),payment_views
        payment_text=' '.join(c['text'] for v in payment_views for b in v['blocks'] if b['type']=='table' for row in b['cells'][1:] for c in row)
        assert '800,000' in payment_text and '110,000' in payment_text and '400,000' not in payment_text,payment_text
        cases.append('actual_payment_reports_preserve_incoming_receipts')
        txt=invoke('range',start=today,end=today)[0][0]
        assert '800,000' in txt and '<b>4</b>' in txt,txt
        cases.append('actual_custom_date_sales_and_receipt_count_are_distinct')
        scheduled=invoke('scheduled')
        assert scheduled[0][0]=='sendMessage' and '800,000' in scheduled[0][1]['text'],scheduled
        assert json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))['lastRewardMessage']>now
        cases.append('actual_scheduled_sales_report_uses_same_completed_value')

        # Actual discount application, not just a pure predicate. Each code
        # has its own counter and a fresh sealed draft; rejected applications
        # must leave both original amount and counter unchanged.
        buyers={2003,2004,2006,2007}
        group_ids={}
        for audience in ('buyers','non_buyers'):
            definition=json.dumps(dict(kind='history',metric='buy',operator='at_least' if audience=='buyers' else 'exactly',count=1 if audience=='buyers' else 0))
            sql(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('{audience}','{definition}',REPEAT('a',32))")
            group_ids[audience]=int(sql(f"SELECT id FROM customer_segments WHERE title='{audience}'"))
        def coupon_group_config(audience):
            return json.dumps(dict(routes=['standard','custom','renew'],stack=False,segments=[group_ids[audience]]))
        for uid in range(2001,2009):
            assert (invoke('history',owner=uid)>0)==(uid in buyers)
            for audience in ('buyers','non_buyers'):
                code=f'disc-{uid}-{audience}'
                pid=pay(uid,f'draft-{uid}-{audience}',100,'pending',context={'version':1})
                config=coupon_group_config(audience)
                sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,rule_config) VALUES ('{code}','percent',20,0,2,1,'{config}')")
                result=invoke('discount',owner=uid,pay=pid,code=code)
                wanted=(uid in buyers)==(audience=='buyers')
                assert result['success']==wanted,(uid,audience,result)
                assert sql(f"SELECT price FROM pays WHERE id={pid}")==('80' if wanted else '100')
                assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
        cases.append('actual_discount_buyer_inverse_matches_completed_history_and_no_ineligible_consumption')
        for target,target_id,wanted in [('server',2,True),('server',3,False),
                ('category',1,True),('category',99,False),('plan',7,True),('plan',8,False)]:
            code=f'target-{target}-{target_id}'
            pid=pay(2011,'draft-'+code,100,'pending',context={'version':1})
            config=json.dumps(dict(routes=['standard','custom','renew'],stack=False,scope={target+'s' if target!='category' else 'categories':[target_id]}))
            sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,rule_config) VALUES ('{code}','percent',20,0,2,1,'{config}')")
            result=invoke('discount',owner=2011,pay=pid,code=code)
            assert result['success']==wanted,(target,target_id,result)
            assert sql(f"SELECT price FROM pays WHERE id={pid}")==('80' if wanted else '100')
            assert sql(f"SELECT expire_count FROM discounts WHERE hash_id='{code}'")=='2'
        cases.append('actual_discount_target_policy_preserved_at_consumption')
        # Every boundary runs through the actual application route, not a
        # pure arithmetic helper. Neither success nor rejection consumes.
        matrix=[
            ('percent-cap','percent',50,100,0,20,2,1,None,80),
            ('fixed-cap','amount',50,100,0,20,2,1,None,80),
            ('percent-no-cap','percent',10,100,0,20,2,1,None,90),
            ('min-exact','amount',10,100,100,0,2,1,None,90),
            ('min-below','amount',10,100,101,0,2,1,None,None),
            ('fixed-over-price','amount',150,100,0,0,2,1,None,0),
            ('full-with-cap','percent',100,100,0,20,2,1,None,80),
            ('null-cap','percent',20,100,0,None,2,1,None,80),
            ('zero-cap','percent',20,100,0,0,2,1,None,80),
            ('exhausted','amount',10,100,0,0,0,1,None,None),
            ('per-user-exhausted','amount',10,100,0,0,2,1,'[2011]',None),
            ('per-user-open','amount',10,100,0,0,2,2,'[2011]',90),
            ('unlimited','percent',20,100,0,0,-1,-1,None,80),
            ('zero-fixed','amount',0,100,0,0,2,1,None,None),
            ('negative-fixed','amount',-1,100,0,0,2,1,None,None),
            ('zero-percent','percent',0,100,0,0,2,1,None,None),
            ('invalid-percent','percent',150,100,0,0,2,1,None,None),
            ('negative-cap','percent',20,100,0,-1,2,1,None,None),
            ('rounded-zero','percent',1,1,0,0,2,1,None,None),
            ('zero-user-limit','amount',10,100,0,0,2,0,None,None),
            ('malformed-type','unknown',10,100,0,0,2,1,None,None),
        ]
        for label,typ,amount,price,minimum,cap,remaining,limit,history,want in matrix:
            code='boundary-'+label
            pid=pay(2011,'quote-'+code,price,'pending',context={'version':1})
            cap_sql='NULL' if cap is None else str(cap)
            history_sql='NULL' if history is None else literal(history)
            sql(f"INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use,min_price,max_discount,used_by) VALUES ('{{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}}','{code}','{typ}',{amount},0,{remaining},{limit},{minimum},{cap_sql},{history_sql})")
            before=sql(f"SELECT expire_count,COALESCE(used_by,'NULL') FROM discounts WHERE hash_id='{code}'")
            before_draft=sql(f"SELECT hash_id,price,checkout_draft_context FROM pays WHERE id={pid}")
            result=invoke('discount',owner=2011,pay=pid,code=code)
            assert result['success']==(want is not None),(label,result)
            assert sql(f"SELECT price FROM pays WHERE id={pid}")==str(price if want is None else want),(label,result)
            assert sql(f"SELECT expire_count,COALESCE(used_by,'NULL') FROM discounts WHERE hash_id='{code}'")==before,label
            assert sql(f"SELECT COUNT(*) FROM discount_redemptions r JOIN discounts d ON d.id=r.discount_id WHERE d.hash_id='{code}'")=='0',label
            if want is None: assert sql(f"SELECT hash_id,price,checkout_draft_context FROM pays WHERE id={pid}")==before_draft,label
            cases.append('boundary:'+label)


        # The owner-lock handoff makes the initially valid non-buyer code
        # invalid before consumption, while the draft itself is unchanged.
        p=pay(2009,'race-funded',100,'paid_with_wallet')
        operation(2009,'race-funded',100,'funded',pid=p)
        pid=pay(2009,'race-draft',100,'pending',context={'version':1})
        config=coupon_group_config('non_buyers')
        sql(f"INSERT INTO discounts(hash_id,type,amount,expire_date,expire_count,can_use,rule_config) VALUES ('race-code','percent',20,0,2,1,'{config}')")
        locker=w/'locker.php';locker.write_text(LOCKER);ready=w/'ready';release=w/'release'
        first=subprocess.Popen(['php',str(locker),str(w/'mysql.sock'),DB,str(ready),str(release)],env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        second=None
        try:
            deadline=time.monotonic()+8
            while not ready.exists() and time.monotonic()<deadline:time.sleep(.03)
            assert ready.exists()
            second=subprocess.Popen(command(dict(op='discount',owner=2009,pay=pid,code='race-code')),env=e,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                processes=sql("SHOW FULL PROCESSLIST")
                if any('idx_users_userid_v1' in line and 'FOR UPDATE' in line
                       for line in processes.splitlines()):
                    break
                if second.poll() is not None:
                    raise AssertionError(('discount exited before owner lock',second.communicate()))
                time.sleep(.04)
            else:raise AssertionError(('actual discount did not reach owner lock',processes))
            release.touch()
            out,err=second.communicate(timeout=15)
            assert second.returncode==0 and not err,(out,err)
            assert not json.loads(out)['result']['success'],out
            assert sql(f"SELECT price FROM pays WHERE id={pid}")=='100'
            assert sql("SELECT expire_count FROM discounts WHERE hash_id='race-code'")=='2'
            assert invoke('history',owner=2009)==1
        finally:
            release.touch()
            out,err=first.communicate(timeout=10)
            assert first.returncode==0,(out,err)
            if second and second.poll() is None:second.terminate();second.wait(timeout=5)
        cases.append('actual_discount_revalidates_buyer_history_under_owner_lock')
        # The same shared code can be consumed by two eligible owners.
        # Hold one owner before redemption while the other uses the code.
        a=pay(2010,'shared-discount-a',100,'pending',context={'version':1})
        b=pay(2011,'shared-discount-b',100,'pending',context={'version':1})
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','shared-code','percent',20,0,2,1)")
        locker.write_text(LOCKER.replace('WHERE userid=2009 FOR UPDATE','FORCE INDEX (idx_users_userid_v1) WHERE userid=2010 FOR UPDATE').replace('$db->query("UPDATE service_operations SET stage=\'completed\' WHERE userid=2009 AND command_kind=\'checkout\'");',''))
        ready.unlink();release.unlink()
        first=subprocess.Popen(['php',str(locker),str(w/'mysql.sock'),DB,str(ready),str(release)],env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        second=None
        try:
            deadline=time.monotonic()+8
            while not ready.exists() and time.monotonic()<deadline:time.sleep(.03)
            assert ready.exists()
            second=subprocess.Popen(command(dict(op='discount',owner=2010,pay=a,code='shared-code')),env=e,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                if any('idx_users_userid_v1' in line and 'FOR UPDATE' in line for line in sql("SHOW FULL PROCESSLIST").splitlines()):break
                if second.poll() is not None:raise AssertionError(second.communicate())
                time.sleep(.04)
            else:raise AssertionError('first redemption never reached owner lock')
            assert invoke('discount',owner=2011,pay=b,code='shared-code')['success']
            release.touch()
            out,err=second.communicate(timeout=15)
            assert second.returncode==0 and not err and json.loads(out)['result']['success'],(out,err)
            assert sql(f"SELECT SUM(price) FROM pays WHERE id IN ({a},{b})")=='160'
            assert sql("SELECT expire_count FROM discounts WHERE hash_id='shared-code'")=='2'
            assert sql("SELECT used_by IS NULL FROM discounts WHERE hash_id='shared-code'")=="1"
        finally:
            release.touch()
            out,err=first.communicate(timeout=10)
            assert first.returncode==0,(out,err)
            if second and second.poll() is None:second.terminate();second.wait(timeout=5)
        cases.append('actual_shared_discount_concurrent_owners_both_eligible')
        # A superseded editor cannot mutate the draft; failure closing the
        # current editor must roll back its counter and price as well.
        pid=pay(2010,'editor-atomic-draft',100,'pending',context={'version':1})
        sql("INSERT INTO discounts(rule_config,hash_id,type,amount,expire_date,expire_count,can_use) VALUES ('{\"routes\":[\"standard\",\"custom\",\"renew\"],\"stack\":false}','editor-code','percent',20,0,2,1)")
        editor=dict(id=int(sql("SELECT id FROM users WHERE userid=2010")),userid=2010,step=f'discountCheckout_{pid}',temp=None)
        sql("UPDATE users SET step='searchAgentConfig_81',temp=NULL WHERE userid=2010")
        r=invoke('discount',owner=2010,pay=pid,code='editor-code',editor=editor)
        assert r['reason']=='stale_editor',r
        assert sql("SELECT step FROM users WHERE userid=2010")=='searchAgentConfig_81'
        assert sql(f"SELECT price FROM pays WHERE id={pid}")=='100'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='editor-code'")=='2'
        sql(f"UPDATE users SET step='discountCheckout_{pid}',temp=NULL WHERE userid=2010")
        sql("CREATE TRIGGER reject_editor_close BEFORE UPDATE ON users FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture editor close failure'")
        try:
            p=subprocess.run(command(dict(op='discount',owner=2010,pay=pid,code='editor-code',editor=editor)),env=e,text=True,capture_output=True,timeout=25)
            assert p.returncode==0 and json.loads(p.stdout)['result']['reason']=='unconfirmed',(p.stdout,p.stderr)
            assert sql(f"SELECT price FROM pays WHERE id={pid}")=='100'
            assert sql("SELECT expire_count FROM discounts WHERE hash_id='editor-code'")=='2'
            assert sql("SELECT step FROM users WHERE userid=2010")==editor['step']
        finally:sql("DROP TRIGGER reject_editor_close")
        assert invoke('discount',owner=2010,pay=pid,code='editor-code',editor=editor)['success']
        assert sql(f"SELECT price FROM pays WHERE id={pid}")=='80'
        assert sql("SELECT expire_count FROM discounts WHERE hash_id='editor-code'")=='2'
        assert sql("SELECT step FROM users WHERE userid=2010")=='none'
        cases.append('actual_discount_editor_stale_and_atomic_rollback')

        # One incoming receipt fact per invoice, regardless of payment era or
        # method. Wallet spending and unconfirmed requests are not incoming
        # funds. The receipt and customer report must agree.
        for tag,state,amount in [
            ('report-paid','paid',300),('report-approved','approved',500),
            ('report-auto','auto_cart_approved',700),('report-declined','declined',1100),
            ('report-wallet','paid_with_wallet',1300),('report-pending','pending',1700),
            ('report-expired','expired',1900),('report-have-sent','have_sent',2300),
            ('report-low','low_wallet',2900),('report-superseded','service_superseded',3100),
            ('report-expired-sent','expired_have_sent',3700),
        ]:
            pay(2011,tag,amount,state,typ='INCREASE_WALLET',server=0,plan=0)
        receipt=invoke('receipt_stats',owner=2011)['inline_keyboard']
        assert receipt[1][0]['text']=='3 عدد' and receipt[2][0]['text']=='1 عدد',receipt
        assert receipt[3][0]['text']=='1,500 تومان',receipt
        empty=invoke('receipt_stats',owner=1001)['inline_keyboard']
        assert empty[1][0]['text']=='0 عدد' and empty[2][0]['text']=='0 عدد' and empty[3][0]['text']=='0 تومان',empty
        info=invoke('user_info',owner=2011)['inline_keyboard']
        labels={row[1]['text']:row[0]['text'] for row in info if len(row)==2}
        assert int(labels[catalog_message('admin_settings.config.get_user_info_keys.button.3c25eb15a8')])==3,info
        assert labels[catalog_message('admin_settings.config.get_user_info_keys.button.513b143e10')]=='1,500 تومان',info
        assert invoke('payment_sum',owner=2011)=='1,500 تومان'
        cases.append('receipt_and_user_history_count_legacy_current_success_decline_once')

        # Early ordinary customer IDs are not reserved; exclude actual
        # primary and delegated staff from customer Wallet rankings.
        sql("UPDATE users SET wallet=9000000 WHERE userid=1001; UPDATE users SET wallet=8000000 WHERE userid=9001; UPDATE users SET wallet=7000000 WHERE userid=9002")
        sql(f"INSERT INTO orders_list(userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES (1001,'',0,2,'fixture-import','',0,'[]',0,1,'{now}'),(99999,'',0,2,'fixture-orphan','',0,'[]',0,1,'{now}')")
        view=invoke('stats_menu',menu='stats_users')
        keys=view['inline_keyboard']
        user_groups=overview(view['body'])
        assert [g[1] for g in user_groups]==[False,False] and len(user_groups[0][2])==6 and len(user_groups[1][2])==4
        assert user_groups[1][0]==catalog_message('admin_settings.config.stats.new_users')
        assert all(re.match(r'[^\w\s]',label) for _,_,rows in user_groups for label,_ in rows)
        assert [row[0]['text'] for row in keys[:4]]==['📈 50 بیشترین موجودی','📦 50 بیشترین تعداد اشتراک','🛍 50 بیشترین حجم خرید','🧑‍💼 کاربران همکار']
        assert actions(view)==['top_50_wallet','top_50_orders','top_50_users_pays','agent_users_list','show_stats_menu']
        labels=facts(user_groups)
        assert int(labels[catalog_message('admin_settings.config.get_bot_report_keys.button.1dec5ab169')])==1,keys
        assert int(labels[catalog_message('admin_settings.config.get_bot_report_keys.button.31f6ac9005')])==int(sql("SELECT COUNT(*) FROM users WHERE isAdmin!=1 AND userid<>9001"))-1,keys
        expected=int(sql("SELECT SUM(wallet) FROM users WHERE isAdmin!=1 AND userid<>9001"))
        assert f'{expected:,} تومان' in labels[catalog_message('admin_settings.config.get_bot_report_keys.button.c86863d416')],keys
        wallet_views=[e[0] for e in invoke('stats_menu',menu='top_50_wallet')]
        assert all(v['is_rtl'] and v['skip_entity_detection'] for v in wallet_views),wallet_views
        wallets=' '.join(c['text'] for v in wallet_views for b in v['blocks'] if b['type']=='table' for row in b['cells'][1:] for c in row)
        assert '9,000,000' in wallets and '8,000,000' not in wallets and '7,000,000' not in wallets,wallets
        cases.append('customer_inventory_and_wallet_stats_exclude_staff_not_early_customer_ids')

        # Successful history counts purchased subscriptions, not current
        # stored references; preserve bulk and partial-refund quantities.
        historical=pay(2011,'historical-bulk-stats',3000,'auto_cart_approved')
        sql(f"UPDATE pays SET agent_count=3 WHERE id={historical}")
        free=pay(2011,'zero-commercial-stats',0,'paid_with_wallet')
        operation(2011,'zero-commercial-stats',0,'completed',pid=free)
        sql(f"INSERT INTO increase_order(userid,server_id,remark,amount,date,volume,day) VALUES (1001,2,'renew-old',10,'{now}',NULL,NULL),(1001,2,'renew-new',20,'{now}',0,0),(1001,2,'volume-only',30,'{now}',3,NULL),(1001,2,'day-only',40,'{now}',NULL,2),(1001,2,'cross-addon',50,'{now}',3,2),(1001,2,'future-renew',60,'{next_midnight}',NULL,NULL)")
        view=invoke('stats_menu',menu='stats_orders')
        keys=view['inline_keyboard']
        order_groups=overview(view['body'])
        assert [g[1] for g in order_groups]==[False,False,True,True]
        assert all(re.match(r'[^\w\s]',label) for label,_ in order_groups[0][2])
        assert all(label[0].isalpha() for _,_,rows in order_groups[1:3] for label,_ in rows)
        assert actions(view)==['plan_sales','show_stats_menu']
        labels=facts(order_groups)
        # External complete 1 + Wallet complete 1 + retained 1 +
        # the buyer-race operation completed above 1 + historical bulk 3
        # + free commercial 1. No import or orphan.
        assert invoke('history',owner=2009)==1
        assert '8 اشتراک'==labels['تعداد خرید جدید امروز'],labels
        assert '9 اشتراک'==labels['تعداد خرید جدید سه ماه'],labels
        assert '2 اشتراک'==labels['تعداد تمدیدهای امروز'],labels
        cases.append('purchase_quantities_and_renewal_audits_exclude_noncommercial_and_addon_rows')
        # Exercise the real report at both sides of the local day boundary.
        # The exact-midnight renewal is still future on the preceding day.
        before=facts(overview(invoke('stats_menu',menu='stats_orders',report_now=next_midnight-1)['body']))
        after=facts(overview(invoke('stats_menu',menu='stats_orders',report_now=next_midnight)['body']))
        assert before['تعداد خرید جدید امروز']=='8 اشتراک' and before['تعداد تمدیدهای امروز']=='2 اشتراک',before
        assert after['تعداد خرید جدید امروز']=='0 اشتراک' and after['تعداد تمدیدهای امروز']=='1 اشتراک',after
        assert after['تعداد خرید جدید سه ماه']=='9 اشتراک',after
        cases.append('report_request_clock_tehran_midnight_inclusive_boundary')

        # Verify real report send counts, exact table order/values, and
        # both native budget crossings on actual report routes.
        def report_rows(menu, pages=None):
            events=invoke('stats_menu',menu=menu)
            if pages is not None: assert len(events)==pages,(menu,len(events))
            rows=[]
            for event in events:
                doc=event[0]
                assert doc['is_rtl'] and doc['skip_entity_detection'],menu
                assert len(doc['blocks'])==2 and doc['blocks'][1]['type']=='table',menu
                cells=doc['blocks'][1]['cells']
                assert len(cells)+2<=500
                assert sum(len(c['text']) for row in cells for c in row)+len(doc['blocks'][0]['text'])<=32768
                for row in cells[1:]:
                    assert all(c['valign']=='middle' for c in row)
                    rows.append([c['text'] for c in row])
            return rows
        for n in (0,1,15,16,49,50):
            for kind in ('wallet','total_orders','total_paid'):
                rows=[{'userid':870000000+i,kind:i*1000} for i in range(1,n+1)]
                events=invoke('ranking_rows',rows=rows)
                assert len(events)==int(n>0),(n,kind,events)
                if n:
                    assert [[c['text'] for c in row] for row in events[0][0]['blocks'][1]['cells'][1:]]==[[f'{i*1000:,}',str(870000000+i)] for i in range(1,n+1)]
        # More than 50 distinct customers with distinct high receipt and
        # wallet amounts, all in every original time window.
        count=510
        stamp=now-60
        sql("INSERT INTO users(userid,name,username,wallet,date,is_agent,agent_date) VALUES "+
            ",".join(f"({870000000+i},'Fixture','fixture',{10000000+i},'1700000000',1,{stamp})" for i in range(1,count+1)))
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state,server_id,plan_id) VALUES "+
            ",".join(f"('rich-rank-{i}',{870000000+i},'INCREASE_WALLET',{10000000+i},{stamp},'paid',0,0)" for i in range(1,61)))
        for start in range(1,count+1,50):
            sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES "+
                ",".join(f"({10000+i},1,2,{literal('QA <plan> & '+str(i)+' '+('آ'*120))},2592000,2147483648,100,'',1,'fixture','[1]')" for i in range(start,min(start+50,count+1))))
        sql("INSERT INTO orders_list(userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES "+
            ",".join(f"({870000000+i},'',{10000+i},2,'fixture-rich-{i}','',0,'[]',0,1,'{stamp}')" for i in range(1,count+1)))
        for route,query in [
            ('top_50_wallet',"SELECT wallet,userid FROM users WHERE isAdmin!=1 AND userid<>9001 ORDER BY wallet DESC LIMIT 50"),
            ('top_50_orders',"SELECT COUNT(*),userid FROM orders_list GROUP BY userid ORDER BY COUNT(*) DESC"),
            ('top_50_users_pays',"SELECT SUM(price),user_id FROM pays WHERE state IN ('paid','approved','auto_cart_approved') GROUP BY user_id ORDER BY SUM(price) DESC LIMIT 50")]:
            got=report_rows(route,1)
            expected=[[f'{int(v):,}',uid] for v,uid in (line.split('\t') for line in sql(query).splitlines())]
            if route=='top_50_orders':
                # The existing SQL does not specify an order between ties.
                # Verify the selected counts, valid IDs and uniqueness without
                # imposing a new business ordering or a query-plan dependency.
                assert [r[0] for r in got]==[r[0] for r in expected[:50]],(route,got)
                assert len({r[1] for r in got})==50 and all(r in expected for r in got),(route,got)
            else:
                assert got==expected,(route,got,expected)
            assert len(got)==50
        for route in ('top_50_pays','top_50_pays_month','top_50_pays_week','top_50_pays_24h'):
            rows=report_rows(route,1)
            assert len(rows)==50
            assert [(row[1],row[2]) for row in rows]==[(str(870000000+i),f'{10000000+i:,}') for i in range(60,10,-1)],route
            assert all('\n' in row[0] for row in rows)
        agents=report_rows('agent_users_list',2)
        expected_ids=set(sql("SELECT userid FROM users WHERE is_agent=1").splitlines())
        assert len(agents)==len(expected_ids) and {r[-1] for r in agents}==expected_ids and all('\n' in r[0] for r in agents)
        plans=report_rows('plan_sales',3)
        assert len(plans)==int(sql("SELECT COUNT(DISTINCT fileid) FROM orders_list"))
        assert all(any(r[1]=='QA <plan> & '+str(i)+' '+('آ'*120) for r in plans) for i in range(1,count+1))
        cases.append('coherent_rankings_all_periods_and_lossless_native_agent_plan_boundaries')

        # Actual editor + reporting scope; preserve all business facts.
        staff_pay=pay(9001,'staff-stat-only',77777777,'paid')
        test_id=870000060
        hidden_pay=pay(test_id,'test-stat-only',88888888,'paid')
        sql(f"INSERT INTO increase_order(userid,server_id,remark,amount,date,volume,day) VALUES ('{test_id}',2,'test-renew',12,'{now}',0,0)")
        sql(f"INSERT INTO orders_list(userid,token,fileid,server_id,remark,uuid,expire_date,link,amount,status,date) VALUES (9001,'',7,2,'staff-only','',0,'[]',0,1,'{now}')")
        immutable={t:sql(f'SELECT * FROM {t} ORDER BY id') for t in ('pays','orders_list','wallet_entries','service_operations','increase_order')}
        def exclusions(actor=9001,**kw):
            return invoke('exclusions_route',actor=actor,**kw)
        menu=invoke('stats_menu',menu='show_stats_menu')
        assert actions(menu)==['stats_users','stats_orders','stats_sales','stats_exclusions','managePanel']
        before=invoke('report')['body']
        scheduled_before=invoke('scheduled')
        assert '77,777,777' not in str(before)
        assert not exclusions(9002,callback='stats_exclusions',keys=menu['inline_keyboard'],update=100)['events']
        opened=exclusions(callback='stats_exclusions',keys=menu['inline_keyboard'],update=101)
        edit_keys=json.loads(opened['events'][0][1]['reply_markup'])['inline_keyboard']
        assert [row[0]['callback_data'] for row in edit_keys]==['stats_exclusions_edit','show_stats_menu']
        assert not exclusions(callback='stats_exclusions_edit',keys=edit_keys,update=102,bot_id=7000000002)['events']
        exclusions(callback='stats_exclusions_edit',keys=edit_keys,update=103)
        assert sql("SELECT step FROM users WHERE userid=9001")=='stats_exclusions_input'
        stale=exclusions(text=str(test_id),update=102)
        assert not stale['events'] and 'statisticsExcludedUserIds' not in stale['state']
        invalid=exclusions(text=f'{test_id}, bad',update=104)
        assert invalid['events'] and 'statisticsExcludedUserIds' not in invalid['state']
        saved=exclusions(text=f'{test_id}, {test_id}، ۹۲۲۳۳۷۲۰۳۶۸۵۴۷۷۵۸۰۷',update=105)
        assert saved['state']['statisticsExcludedUserIds']==[str(test_id),'9223372036854775807'],saved
        assert saved['state']['sellState']=='on' and sql("SELECT step FROM users WHERE userid=9001")=='none'
        assert 'statisticsExcludedUserIds' in sql("SELECT value FROM setting WHERE type='BOT_STATES'")
        after=facts(overview(invoke('report')['body']))
        prev=facts(overview(before))
        assert int(prev['📈 فروش کل'].split()[0].replace(',',''))-int(after['📈 فروش کل'].split()[0].replace(',',''))==88888888
        for route in ('top_50_wallet','top_50_orders','top_50_users_pays','top_50_pays','top_50_pays_month','top_50_pays_week','top_50_pays_24h','agent_users_list'):
            rows=report_rows(route)
            assert not any(str(test_id) in row or '9001' in row or '9002' in row for row in rows),(route,rows[:3])
        assert len(report_rows('top_50_pays'))==50
        assert '2 اشتراک'==facts(overview(invoke('stats_menu',menu='stats_orders')['body']))['تعداد تمدیدهای امروز']
        assert '88,888,888' not in invoke('range',start=today,end=today)[0][0]
        assert invoke('scheduled')==scheduled_before
        assert invoke('payment_sum',owner=test_id).startswith('98,888,948 '),invoke('payment_sum',owner=test_id)
        # Re-open and clear the explicit list; staff remain automatic.
        exclusions(callback='stats_exclusions_edit',keys=edit_keys,update=106)
        cleared=exclusions(text='0',update=107)
        assert cleared['state']['statisticsExcludedUserIds']==[]
        assert facts(overview(invoke('report')['body']))['📈 فروش کل']==prev['📈 فروش کل']
        assert all(sql(f'SELECT * FROM {t} ORDER BY id')==v for t,v in immutable.items())
        cases.append('statistics_exclusions_editor_and_reports_preserve_original_facts')
        # A malformed exclusion value is a recoverable Statistics setting,
        # not a dependency of the scheduled reward/backup/merchant worker.
        # Execute the real reward prelude and its real locked settings writer;
        # the unchanged worker tail remains independently owned.
        sql("UPDATE setting SET value=JSON_SET(value,'$.statisticsExcludedUserIds','invalid-list') WHERE type='BOT_STATES'")
        malformed_before=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
        assert invoke('scheduled')==scheduled_before
        malformed_after=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
        assert malformed_after['lastRewardMessage']>=malformed_before['lastRewardMessage']
        assert {k:v for k,v in malformed_after.items() if k!='lastRewardMessage'}=={
            k:v for k,v in malformed_before.items() if k!='lastRewardMessage'}
        cases.append('scheduled_reward_report_independent_of_statistics_exclusions')



    report={'status':'PASS','complete':True,'cases':len(cases),'scenarios':cases,
        'external_requests':0,'production_mutations':0}
    if args.report:args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))

if __name__=='__main__':main()
