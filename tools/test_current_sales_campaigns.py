#!/usr/bin/env python3
"""Source-real explicit-save campaign UX, using the existing isolated route fixture."""
import itertools
import json
import subprocess
from pathlib import Path
import database_fixture as owned
from customer_route_driver import DRIVER,write_route_driver
from catalog_fixture import message
from rich_presentation_fixture import visible_body, promotion_section_group

ROOT=Path(__file__).resolve().parents[1]
DB=owned.NAMES[1]

def verify_campaigns():
    cases=[]
    with owned.owned_database(databases=(DB,)) as (w,env):
        def sql(q):return owned.sql_command(w,env,q,DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','{}'),('PAYMENT_KEYS','{}') ON DUPLICATE KEY UPDATE value=VALUES(value)")
        sql("""INSERT INTO customer_segments(title,definition,revision) VALUES ('Group one','{"kind":"users","ids":[1001]}',REPEAT('a',32)),('Group two','{"kind":"everyone"}',REPEAT('b',32))""")
        sql("INSERT INTO server_info(id,title,ucount,remark,flag,active) VALUES (1,'Fixture server','10','','',1),(2,'Second server','10','','',1);"
            "INSERT INTO server_categories(id,title,active) VALUES (1,'Fixture category',1);"
            "INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date) VALUES (1,1,1,'Fixture plan',86400,1073741824,1000,'',1,'fixture')")
        driver=w/'campaign-routes.php'
        probe="""case 'audience_probe':
    require_once $root.'/src/Finance/PromotionRules.php';
    $now=time();
    $rule=achbotProviderRow($connection,'SELECT * FROM discounts WHERE id=?','i',[(int)$spec['rule']]);
    $policy=achbotPromotionAudienceDefinition($connection,$rule,json_decode($rule['rule_config'],true,512,JSON_THROW_ON_ERROR),$now);
    if ($policy===null) {$events[]=['probe',null];break;}
    $facts=[];
    foreach ($spec['uids'] as $uid) {
        $id=(int)achbotProviderRow($connection,'SELECT id FROM users WHERE userid=?','i',[$uid])['id'];
        $facts[]=achbotAudienceMatchFact($connection,$id,$policy['definition'],$now);
    }
    $events[]=['probe',$facts];break;

case 'commercial_quote_probe':
    require_once $root.'/src/Finance/CommercialQuote.php';
    $events[]=['quote',achbotCommercialQuoteRead($connection,$admin,$spec['request'],$spec['scenario']??null,[])];break;
"""
        write_route_driver(driver,DRIVER.replace("case 'promotion_report':",probe+"case 'promotion_report':"))
        updates=itertools.count(970000)
        def run(op="promotion_admin",**kw):
            kw.setdefault('actor',9001)
            p=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,update_id=next(updates),**kw))],env=env,capture_output=True,text=True,timeout=25)
            assert p.returncode==0,(kw,p.stdout[-2500:],p.stderr[-2500:])
            return json.loads(p.stdout)
        def controls(r):
            return [b for ev in r['events'] if ev[0] in ('send','edit') and ev[2]
                for row in json.loads(ev[2]).get('inline_keyboard',[]) for b in row if 'callback_data' in b]
        def body(r):
            return json.dumps([ev[1] for ev in r['events'] if ev[0] in ('send','edit')],ensure_ascii=False)
        def rich_payload(r):
            payload=next((ev[1] for ev in reversed(r['events']) if ev[0] in ('send','edit')),None)
            assert isinstance(payload,dict),r
            return payload
        def rich(r):
            return visible_body(rich_payload(r))
        def saved_facts(r):
            payload=rich_payload(r)
            visible_body(payload)  # RTL, literal content and cell shape
            tables=[b for b in payload['blocks'] if b['type']=='table']
            assert tables, 'saved campaign requires native fact tables'
            return {row[1]['text']:row[0]['text'] for table in tables for row in table['cells'][1:]}
        def actions(r):
            return {b['callback_data'].split('_',2)[2]:b for b in controls(r) if b['callback_data'].startswith(('promoSC_','promoSG_'))}
        def tap(r,*aa):
            for a in aa:
                group=promotion_section_group(a)
                if a not in actions(r) and group in actions(r):
                    r=run(callback=actions(r)[group]['callback_data'])
                assert a in actions(r),(a,list(actions(r)),r)
                r=run(callback=actions(r)[a]['callback_data'])
            return r
        def state():return json.loads(sql("SELECT temp FROM users WHERE userid=9001"))
        def business():return sql("CHECKSUM TABLE customer_segments,promotion_admin_drafts,discounts,pays,wallet_entries")
        def open_campaign(title):
            r=run(callback='promoEdit_campaign_0')
            assert list(actions(r))==['return'],r
            return run(text=title)
        before=business()
        r=run(callback='promoList_campaign_0')
        assert message('payment.campaigns.list_empty') in body(r)
        r=run(callback='promoSearch_campaign');r=run(text='no fixture matches')
        assert message('payment.campaigns.list_no_match') in body(r)
        assert message('payment.campaigns.list_empty') not in body(r)
        run(callback='promoList_campaign_0')
        r=open_campaign('Campaign one')
        assert list(actions(r))==['section_benefits','group_conditions','group_timing','group_advanced','section_stages','preview','save','exit'],r
        assert business()==before
        assert state()['draft']['config']=={'routes':['standard','custom','renew'],'stack':False}
        # The four native settings views must be complete even when no
        # benefits are configured. Literal customer copy is not HTML.
        r=tap(r,'section_scope')
        scope=rich(r)
        for key in ('route_standard','route_renew','all_servers','all_categories','all_plans'):
            assert message('payment.campaigns.'+key) in scope,scope
        r=tap(r,'home','section_schedule')
        assert message('payment.campaigns.schedule_help') in rich(r)
        r=tap(r,'field_start','choose_exact')
        r=tap(r,'previous','return')
        assert state()['draft']['config']=={'routes':['standard','custom','renew'],'stack':False}
        r=tap(r,'home','section_limits')
        assert message('payment.campaigns.quota_total') in rich(r)
        assert message('payment.campaigns.stack_help') in rich(r)
        r=tap(r,'home','section_copy')
        assert rich(r).count(message('payment.campaigns.copy_unset'))==2
        long_copy=('توضیح <A> & 😀 café | '*180)+'END'
        r=tap(r,'field_publicdescription','choose_text');r=run(text=long_copy)
        r=tap(r,'home','section_copy')
        assert long_copy in rich(r)
        r=tap(r,'field_publicdescription')
        assert long_copy in rich(r)
        r=tap(r,'choose_clear','home','section_copy')
        assert rich(r).count(message('payment.campaigns.copy_unset'))==2
        r=tap(r,'home')
        assert business()==before
        cases.append('campaign_rich_settings_incomplete_copy_and_list_states')
        r=tap(r,'section_eligibility','toggle_1')
        assert 'segments' not in state()['draft']['config'] and state()['guide']['selection']==[1]
        r=tap(r,'return')
        assert 'segments' not in state()['draft']['config']
        r=tap(r,'section_eligibility','toggle_1','toggle_2','confirm_selection')
        assert state()['draft']['config']['segments']==[1,2]
        r=tap(r,'section_scope','field_routes','toggle_volume','return','home')
        assert state()['draft']['config']['routes']==['standard','custom','renew']
        r=tap(r,'section_scope','field_servers','toggle_2','confirm_selection')
        assert 'Second server' in rich(r)
        r=tap(r,'home')
        assert state()['draft']['config']['scope']=={'servers':[2]}
        assert business()==before
        cases.append('campaign_working_only_confirmed_selection_and_rollback')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۳۵')
        r=tap(r,'field_volume','choose_fixed');r=run(text='۲')
        r=tap(r,'home','section_limits','field_stack','choose_yes','home')
        r=tap(r,'section_copy','field_publictitle','choose_text');r=run(text='عنوان <literal>')
        r=tap(r,'field_publicdescription','choose_text');r=run(text=long_copy)
        r=tap(r,'home','section_schedule','field_end','choose_hours');r=run(text='۷۲')
        r=tap(r,'home')
        assert state()['draft']['amount']==35
        assert state()['draft']['config']['stack'] is True
        assert business()==before
        key=state()['working_key']
        r=tap(r,'save')
        original=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        assert original and sql("SELECT COUNT(*) FROM discounts")=='0'
        r=run(callback='promoCampaignDrafts')
        assert message('payment.campaigns.draft_list') in body(r),r
        assert message('payment.customer_groups.draft_list') not in body(r),r
        r=tap(r,'draft_'+key,'resume')
        r=tap(r,'section_name');r=run(text='Changed')
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        cb=actions(r)['exit']['callback_data']
        first=run(callback=cb);assert ['alert',message('payment.customer_groups.unsaved_exit'),True] in first['events'],first
        r=run(callback=cb)
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==original
        cases.append('campaign_explicit_save_resume_dirty_exit')
        r=tap(r,'draft_'+key,'resume','section_eligibility','create_group')
        r=run(text='Created in campaign');r=tap(r,'conditions','add','customer_type','users','numeric_add')
        r=run(text='1001');r=tap(r,'confirm')
        selected={'kind':'users','ids':[1001]}
        assert state()['draft']['definition']==selected
        r=tap(r,'combination')
        assert state()['draft']['definition']=={'kind':'any','conditions':[selected]}
        r=tap(r,'subgroup')
        assert state()['stages'][-1]['tree']=={'kind':'all','conditions':[]}
        r=tap(r,'combination','add','customer_type','users','numeric_add')
        r=run(text='1002');r=tap(r,'confirm','group_confirm')
        assert state()['draft']['definition']=={'kind':'any','conditions':[selected,{'kind':'any','conditions':[{'kind':'users','ids':[1002]}]}]}
        r=tap(r,'back')
        cb=actions(r)['back']['callback_data']
        first=run(callback=cb);assert ['alert',message('payment.customer_groups.unsaved_exit'),True] in first['events'],first
        r=run(callback=cb)
        assert state()['guide']['selection']==[1,2] and sql("SELECT COUNT(*) FROM customer_segments")== '2'
        r=tap(r,'create_group')
        r=run(text='Created in campaign');r=tap(r,'preview','confirm')
        assert state()['guide']['selection']==[1,2,3],state()
        assert state()['draft']['config']['segments']==[1,2]
        r=tap(r,'confirm_selection')
        assert state()['draft']['config']['segments']==[1,2,3]
        r=tap(r,'section_scope','field_servers','all','confirm_selection','home')
        saved=sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")
        r=tap(r,'preview')
        assert 'confirm' in actions(r),r
        assert sql(f"SELECT revision,payload FROM promotion_admin_drafts WHERE draft_key='{key}'")==saved
        cb=actions(r)['confirm']['callback_data']
        sql("UPDATE customer_segments SET title='Changed group',revision=REPEAT('c',32) WHERE id=3")
        assert not controls(run(callback=cb))
        assert sql("SELECT COUNT(*) FROM discounts")=='0'
        r=tap(r,'preview_back','preview','confirm')
        assert sql("SELECT COUNT(*) FROM discounts WHERE rule_mode='campaign' AND is_active=1")=='1',r
        assert sql(f"SELECT state FROM promotion_admin_drafts WHERE draft_key='{key}'")=='applied'
        assert sql("SELECT JSON_EXTRACT(rule_config,'$.segments') FROM discounts WHERE rule_mode='campaign'").replace(' ','')=='[1,2,3]'
        cases.append('campaign_nested_group_stale_preview_and_atomic_activation')
        # Exercise the committed result through actual lifecycle controls.
        def follow(r,prefix):
            b=next(b for b in controls(r) if b['callback_data'].startswith(prefix))
            return run(callback=b['callback_data'])
        before=business()
        r=follow(r,'promoView_campaign_')
        ident=sql("SELECT id FROM discounts WHERE rule_mode='campaign'")
        facts=saved_facts(r)
        assert facts[message('payment.promotions.title')]=='Campaign one'
        assert facts[message('admin_rich.id')]=='#'+ident
        assert facts[message('admin_rich.status')]==message('payment.promotions.active')
        assert facts[message('payment.promotions.money')]=='35%'
        assert facts[message('payment.promotions.remaining')]==message('payment.promotions.none')
        assert facts[message('payment.promotions.stack')]==message('payment.promotions.guide_on')
        assert facts[message('payment.promotions.volume')]==message('payment.promotions.extra_fixed',value=message('plan_units.gb',value='2'))
        assert facts[message('payment.promotions.days')]==message('payment.promotions.guide_no_gift')
        assert facts[message('payment.promotions.min')]==message('payment.promotions.guide_no_min')
        assert facts[message('payment.promotions.cap')]==message('payment.promotions.guide_no_cap')
        assert facts[message('payment.promotions.servers')]==message('payment.promotions.all')
        assert facts[message('payment.promotions.categories')]==message('payment.promotions.all')
        assert facts[message('payment.promotions.plans')]==message('payment.promotions.all')
        assert all(k in facts for k in [message('payment.promotions.start'),message('payment.promotions.end'),message('payment.promotions.priority'),message('payment.promotions.limit'),message('payment.promotions.routes')])
        assert all(x in rich(r) for x in ['زمان باقی‌مانده تا پایان','عنوان <literal>',long_copy,'Group one','Group two','Changed group'])
        assert [b['callback_data'].split('_')[0] for b in controls(r)]==['promoReport','promoEdit','promoState','promoAsk','promoCopy','promoBack'],controls(r)
        assert business()==before
        original=sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")
        # The fixture changes only its stored start to exercise a future
        # schedule through the same saved-detail route, then restores it.
        start,end,_=original.split('\t')
        sql(f"UPDATE discounts SET starts_at=UNIX_TIMESTAMP()+3600 WHERE id={ident}")
        before=business()
        scheduled=run(callback=f'promoView_campaign_{ident}')
        assert saved_facts(scheduled)[message('admin_rich.status')]==message('payment.promotions.scheduled')
        assert business()==before
        sql(f"UPDATE discounts SET starts_at={start} WHERE id={ident}")
        r=run(callback=f'promoView_campaign_{ident}')
        back=next(b['callback_data'] for b in controls(r) if b['callback_data'].startswith('promoBack_'))
        r=run(callback=back)
        assert state()['screen']=='draft_list' and state()['query']=='',r
        assert message('payment.campaigns.draft_empty') in body(r),r
        assert any(b['callback_data'].startswith('promoO_campaign_') for b in controls(tap(r,'back')))
        r=run(callback=f'promoView_campaign_{ident}')
        r=follow(r,'promoState_pause_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='0'
        assert saved_facts(r)[message('admin_rich.status')]==message('payment.promotions.paused')
        r=follow(r,'promoState_enable_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='0'
        r=tap(r,'confirm')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='1'
        assert sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")==original
        r=follow(r,'promoView_campaign_')
        r=follow(r,'promoAsk_campaign_end_')
        assert sql(f"SELECT is_active FROM discounts WHERE id={ident}")=='1'
        r=follow(r,'promoState_end_')
        assert sql(f"SELECT is_active,ended_at IS NOT NULL FROM discounts WHERE id={ident}")=='0\t1'
        assert saved_facts(r)[message('admin_rich.status')]==message('payment.promotions.ended')
        assert not any(b['callback_data'].startswith(('promoEdit_','promoState_enable_','promoState_pause_')) for b in controls(r))
        r=follow(r,'promoAsk_campaign_archive_')
        r=follow(r,'promoState_archive_')
        assert sql(f"SELECT archived_at IS NOT NULL FROM discounts WHERE id={ident}")=='1'
        assert saved_facts(r)[message('admin_rich.status')]==message('payment.promotions.archived')
        assert not any(b['callback_data'].startswith(('promoEdit_','promoState_','promoAsk_')) for b in controls(r))
        r=follow(r,'promoReport_')
        assert controls(r)
        assert sql(f"SELECT starts_at,ends_at,expire_count FROM discounts WHERE id={ident}")==original
        cases.append('campaign_explicit_resume_end_archive_and_retained_report')
        # A historical rule can seed a new private working draft. Its live
        # remaining capacity is deliberately not the original total.
        r=run(callback=f'promoView_campaign_{ident}')
        clone_cb=next(b['callback_data'] for b in controls(r) if b['callback_data'].startswith('promoCopy_campaign_'))
        before=business()
        r=run(callback=clone_cb)
        d=state()['draft']
        assert d['remaining']==-1 and d['start']==0 and d['end'] is None and d['relative_duration']==259200,d
        assert 'authoring' not in d['config'] and business()==before
        cb=actions(r)['exit']['callback_data'];run(callback=cb);r=run(callback=cb)
        assert business()==before
        cases.append('campaign_copy_known_original_quota_and_relative_schedule')
        # A pre-upgrade source lacks authoring provenance; do not infer it.
        sql(f"UPDATE discounts SET rule_config=JSON_REMOVE(rule_config,'$.authoring') WHERE id={ident}")
        assert not controls(run(callback=clone_cb))
        r=run(callback=f'promoView_campaign_{ident}')
        clone_cb=next(b['callback_data'] for b in controls(r) if b['callback_data'].startswith('promoCopy_campaign_'))
        before=business();source=sql(f"SELECT * FROM discounts WHERE id={ident}")
        r=run(callback=clone_cb)
        e=state();d=e['draft'];clone_key=e['working_key']
        assert d['id'] is None and d['revision'] is None and d['remaining'] is None
        assert d['title']==message('payment.promotions.copy_title',title='Campaign one')
        assert d['config']['segments']==[1,2,3] and d['amount']==35 and d['limit']==-1,d
        assert d['copy_new'] is True and e['saved_revision'] is None
        assert message('payment.promotions.copy_quota_unknown') in rich(r)
        assert business()==before
        r=tap(r,'preview')
        assert not controls(r) and business()==before,r
        # The incomplete copy can be explicitly saved and resumed.
        r=run(callback='promoSC_'+state()['token']+'_save')
        payload=json.loads(sql(f"SELECT payload FROM promotion_admin_drafts WHERE draft_key='{clone_key}'"))
        assert payload==d and sql(f"SELECT * FROM discounts WHERE id={ident}")==source
        r=run(callback='promoCampaignDrafts')
        r=tap(r,'draft_'+clone_key,'resume')
        assert state()['working_key']==clone_key and state()['draft']==d
        r=tap(r,'section_limits','field_remaining','choose_unlimited','home')
        assert state()['draft']['remaining']==-1
        r=tap(r,'preview')
        assert 'confirm' in actions(r),r
        # Discard the pending edit, then remove only the saved copy.
        r=tap(r,'preview_back','exit')
        r=run(callback='promoSC_'+state()['token']+'_exit')
        assert state()['screen']=='draft_list',r
        r=tap(r,'draft_'+clone_key,'delete','delete_confirm')
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{clone_key}'")=='0'
        assert business()==before
        cases.append('campaign_copy_archived_source_fresh_identity_unknown_quota_save_resume')

        # Deletion is explicit and never changes the saved campaign.
        assert message('payment.campaigns.draft_empty') in body(r),r
        r=tap(r,'back')
        r=follow(r,'promoEdit_campaign_0_');r=run(text='Temporary deletion fixture')
        temporary=state()['working_key'];r=tap(r,'save')
        r=run(callback='promoCampaignDrafts');r=tap(r,'draft_'+temporary,'delete')
        assert message('payment.campaigns.draft_delete_confirm') in body(r),r
        assert sql(f"SELECT state FROM promotion_admin_drafts WHERE draft_key='{temporary}'")=='open'
        rule=sql("CHECKSUM TABLE discounts,pays,wallet_entries")
        r=tap(r,'delete_confirm')
        assert sql("CHECKSUM TABLE discounts,pays,wallet_entries")==rule
        assert sql(f"SELECT COUNT(*) FROM promotion_admin_drafts WHERE draft_key='{temporary}' AND state='open'")=='0'
        assert message('payment.campaigns.draft_empty') in body(r),r
        # Two individually valid groups whose combined parameter count
        # exceeds the native prepared-statement protocol boundary.
        def sql_input(q):
            subprocess.run(['mariadb','--no-defaults','--default-character-set=utf8mb4','--protocol=SOCKET','--socket='+str(w/'mysql.sock'),'-uroot',DB],
                input=q,text=True,env=env,check=True,timeout=30)
        ids=[2001,2002,2003,2004]+list(range(200000,204100))
        sql_input("INSERT INTO users(userid,name,username,wallet,date,first_start) VALUES "+
            ','.join(f"({uid},'Fixture','fixture',50000,'{'' if uid==2004 else '1700000000'}','sent')" for uid in ids)+";")
        a=list(range(100000,132997))+[1001,9001,2001]
        b=list(range(200000,232996))+[1001,9002,2002,2004]
        for title,definition,rev in [('Large A',{'kind':'users','ids':a},'a'),('Large B',
            {'kind':'all','conditions':[{'kind':'users','ids':b},{'kind':'registered','operator':'at_least','days':1}]},'b')]:
            definition=json.dumps(definition,separators=(',',':'))
            sql_input(f"INSERT INTO customer_segments(title,definition,revision) VALUES ('{title}','{definition}',REPEAT('{rev}',32));")
        a_id=int(sql("SELECT id FROM customer_segments WHERE title='Large A'"))
        b_id=int(sql("SELECT id FROM customer_segments WHERE title='Large B'"))
        r=tap(r,'back');r=follow(r,'promoEdit_campaign_0_');r=run(text='Large combined fixture')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='10');r=tap(r,'home')
        r=tap(r,'section_eligibility','toggle_'+str(a_id),'toggle_'+str(b_id),'confirm_selection')
        r=tap(r,'section_limits','field_remaining','choose_number');r=run(text='3');r=tap(r,'home')
        before=business()
        r=tap(r,'preview')
        assert 'confirm' in actions(r),r
        expected=4105
        assert state()['preview']['count']==expected,state()['preview']
        assert business()==before
        r=tap(r,'confirm')
        assert sql("SELECT COUNT(*) FROM discounts WHERE title='Large combined fixture' AND is_active=1")=='1'
        rid=int(sql("SELECT id FROM discounts WHERE title='Large combined fixture'"))
        assert run('audience_probe',rule=rid,uids=[1001,2001,2002,2003,2004])['events'][0]==['probe',[True,True,True,False,None]]
        # Exercise normal catalogue, checkout and admission using the real
        # source routes; only the owned socket fixture has synthetic rows.
        settings=dict(sellState='on',walletState='on',remark='digits',agencyState='on',agencyPlanDiscount='off',plandelkhahState='on',gbPrice=10,dayPrice=20,individualExistence='on',renewAccountState='on',increaseTimeState='on',increaseVolumeState='on',cartToCartState='on')
        sql("UPDATE setting SET value='"+json.dumps(settings)+"' WHERE type='BOT_STATES'")
        sql("""UPDATE setting SET value='{"bankAccount":"fixture-bank","holderName":"fixture-holder"}' WHERE type='PAYMENT_KEYS';
            UPDATE server_info SET state=1,ucount='100',remark='fixture' WHERE id=2;
            INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled)
            VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1);
            INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids)
            VALUES (7,1,2,'Large fixture plan',2592000,2147483648,100,'description',1,'fixture','[1]');""")
        def plan_label(uid):
            result=run('catalogue',actor=uid,callback='selectCategory1_2_none')
            return next(b['text'] for b in controls(result) if b['callback_data']=='catalogueDetail7_1_none_standard_0')
        assert '🎁' in plan_label(2001)
        assert '🎁' in plan_label(2002)
        assert '🎁' not in plan_label(2003)
        assert '🎁' not in plan_label(2004)
        def checkout(uid,expected_price):
            r=run('standard',actor=uid,callback='selectPlan7_1_none')
            pay,h,price=sql(f"SELECT id,hash_id,price FROM pays WHERE user_id={uid} ORDER BY id DESC LIMIT 1").split('\t')
            assert int(price)==expected_price,r
            return int(pay),h
        pay,h=checkout(1001,90)
        issued=run('discount_issue_fixture',actor=1001,pay=pay,hash=h)['events'][0]
        assert issued==['issue','issued'],issued
        op=int(sql(f"SELECT checkout_operation_id FROM pays WHERE id={pay}"))
        original_quote=sql(f"SELECT quote_payload FROM service_operations WHERE id={op}")
        quote=json.loads(original_quote)
        attr=quote['request']['policy']['promotion_audience'][0]
        assert attr['rule_id']==rid and [x['id'] for x in attr['segments']]==[a_id,b_id],attr
        assert all(len(x['revision'])==64 for x in attr['segments'])
        assert {x['id']:x['revision'] for x in attr['segments']}=={x['id']:x['revision'] for x in quote['request']['policy']['campaign']['segments']}
        assert sql(f"SELECT state FROM discount_redemptions WHERE discount_id={rid}")=='held'
        before=business()
        r=run(callback=f'promoEdit_campaign_{rid}');r=tap(r,'section_limits')
        live=rich(r)
        assert message('payment.campaigns.quota_reserved')+': 1' in live,live
        assert message('payment.campaigns.quota_available')+': 2' in live,live
        r=tap(r,'field_remaining','choose_number');r=run(text='7')
        proposed=rich(r)
        assert message('payment.campaigns.quota_proposed')+': 7' in proposed,proposed
        assert message('payment.campaigns.quota_available')+': 2' in proposed,proposed
        r=tap(r,'home')
        cb=actions(r)['exit']['callback_data'];run(callback=cb);run(callback=cb)
        assert business()==before
        assert sql(f"SELECT expire_count FROM discounts WHERE id={rid}")=='3'
        # A saved campaign's mixed native projection must preserve all IDs
        # across actual navigation, and reject a changed saved definition.
        before=business()
        r=run(callback=f'promoView_campaign_{rid}')
        assert saved_facts(r)[message('payment.promotions.remaining')]=='3'
        nav=next(b['callback_data'] for b in controls(r) if b['callback_data'].startswith('promoV_'))
        assert len(nav.encode())<=64
        # The full detail pages use numeric runs of ten IDs, never an excerpt.
        import re
        collected=[]
        pages=0
        while True:
            payload=rich_payload(r)
            chars=units=0
            for block in payload['blocks']:
                units+=1
                if block['type']=='table':
                    units+=len(block['cells'])
                    chars+=sum(len(c['text']) for row in block['cells'] for c in row)
                else:
                    chars+=len(block['text'])
                    if payload['blocks'][0]['text']==message('payment.promotions.full_user_ids') and block['type']=='paragraph':
                        literal=block['text']
                        if literal.startswith('\u2066') and literal.endswith('\u2069'):
                            collected.extend(int(x) for x in re.findall(r'\d+',literal))
            assert chars<=32768 and units<=500,(chars,units)
            pages+=1
            forward=[b['callback_data'] for b in controls(r) if b['callback_data'].startswith('promoV_') and int(b['callback_data'].split('_')[-3])==pages]
            if not forward:break
            assert len(forward)==1 and len(forward[0].encode())<=64
            r=run(callback=forward[0])
        assert pages>2
        assert collected==a+b,(len(collected),len(a)+len(b))
        assert business()==before
        sql(f"UPDATE customer_segments SET archived_at=UTC_TIMESTAMP() WHERE id={b_id}")
        before=business()
        assert not controls(run(callback=nav))
        r=run(callback=f'promoView_campaign_{rid}')
        assert message('payment.promotions.health_unavailable_group') in rich(r)
        assert message('payment.promotions.preview_estimate_unavailable') in rich(r)
        assert not any(b['callback_data'].startswith('promoState_enable_') for b in controls(r))
        assert business()==before
        assert run('audience_probe',rule=rid,uids=[1001])['events'][0]==['probe',None]
        assert '🎁' not in plan_label(2001)
        assert sql(f"SELECT quote_payload FROM service_operations WHERE id={op}")==original_quote
        for group in (a_id,b_id):
            report=run('promotion_report',rule=rid,filter={'audience':group})['events'][0][1]
            assert report['held']==1,report
        assert run('discount_issue_fixture',actor=1001,pay=pay,hash=h)['events'][0]==['issue','issued']
        cases.append('campaign_large_composed_group_union_preview_and_activation')
        cases.append('campaign_large_catalogue_admission_historical_attribution_and_live_quota')
        # A malformed historical configuration has no truthful decoded policy.
        # Retain known saved identity/quota and correction controls in Rich.
        sql(f"UPDATE discounts SET rule_config=JSON_SET(rule_config,'$.routes',JSON_ARRAY('not_a_route')) WHERE id={rid}")
        before=business()
        r=run(callback=f'promoView_campaign_{rid}')
        assert saved_facts(r)[message('payment.promotions.remaining')]=='3'
        assert message('payment.promotions.invalid') in rich(r)
        assert message('payment.promotions.health_invalid_policy') in rich(r)
        assert not any(b['callback_data'].startswith('promoState_enable_') for b in controls(r))
        assert business()==before
        # Inventory is read-only even with both obsolete audience forms.
        sql("""UPDATE discounts SET audience_type='user',audience_user_id=1001,
        rule_config=JSON_SET(rule_config,'$.audience',JSON_OBJECT('kind','everyone'))
        WHERE rule_mode='campaign'""")
        before=business()
        inv=sql((ROOT/'tools/sales_campaign_252_inventory.sql').read_text())
        assert '\t1\t1\t' in inv,inv
        assert business()==before
        cases.append('campaign_upgrade_inventory_readonly_legacy_classification_and_inline')
        # Actual native authoring uses the same typed draft/approval owner.
        # A failed duplicate or invalid ceiling cannot mutate the draft.
        r=open_campaign('Tiered campaign fixture')
        before=business()
        r=tap(r,'section_benefits','field_pattern','pattern_metric_price','pattern_compact')
        r=run(text='۵۰۰ | ۵% | ۰ | ۱')
        r=tap(r,'pattern_add','pattern_compact');r=run(text='1000 | 20% 150 | 2 | 0')
        pattern=state()['draft']['config']['benefit_pattern']
        expected=dict(kind='tiers',metric='price',tiers=[
            dict(threshold=500,effects=dict(money=dict(type='percent',amount=5),volume=dict(kind='fixed',value=1))),
            dict(threshold=1000,effects=dict(money=dict(type='percent',amount=20,cap=150),days=dict(kind='fixed',value=2)))])
        assert pattern==expected,(pattern,expected)
        # Re-enter through the guided form, not the compact parser.
        # Staging the new row must not change the draft or persistent rules.
        r=tap(r,'pattern_edit_1','pattern_effect_money','pattern_type_percent');r=run(text='۲۰')
        r=tap(r,'pattern_effect_money','pattern_effect_cap');r=run(text='۱۵۰')
        assert state()['draft']['config']['benefit_pattern']==expected and business()==before
        r=tap(r,'pattern_save_row')
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'pattern_add','pattern_threshold');r=run(text='۱۲۵۰')
        r=tap(r,'pattern_effect_money','pattern_type_fixed');r=run(text='۱۰۰')
        r=tap(r,'pattern_effect_volume','pattern_type_fixed');r=run(text='۲')
        stale=actions(r)['pattern_save_row']['callback_data']
        assert state()['draft']['config']['benefit_pattern']==expected and business()==before
        r=tap(r,'pattern_back')
        assert state()['draft']['config']['benefit_pattern']==expected
        assert not controls(run(callback=stale))
        r=tap(r,'pattern_add','pattern_threshold');r=run(text='۱۲۵۰')
        r=tap(r,'pattern_effect_money','pattern_type_fixed');r=run(text='۱۰۰')
        r=tap(r,'pattern_effect_volume','pattern_type_fixed');r=run(text='۲')
        r=tap(r,'pattern_save_row')
        assert state()['draft']['config']['benefit_pattern']['tiers'][-1]==dict(threshold=1250,effects=dict(money=dict(type='amount',amount=100),volume=dict(kind='fixed',value=2)))
        r=tap(r,'pattern_remove_2')
        assert state()['draft']['config']['benefit_pattern']==expected and business()==before
        cases.append('campaign_guided_tier_threshold_effect_cap_cancel_remove_exact_parity')
        prompt=tap(r,'pattern_add','pattern_compact');r=run(text='1000 | 30% | 0 | 0')
        assert state()['draft']['config']['benefit_pattern']==expected,r
        assert message('payment.promotions.pattern_duplicate_threshold') in body(r),r
        # The existing editor keeps the original prompt and token on invalid
        # input; the error notice does not replace its keyboard.
        r=tap(prompt,'pattern_back','pattern_max');r=run(text='999')
        assert state()['draft']['config']['benefit_pattern']==expected,r
        assert message('payment.promotions.pattern_maximum_below_tier') in body(r),r
        r=run(text='1500');expected['maximum']=1500
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'pattern_edit_0','pattern_compact');r=run(text='500 | 10% | 0 | 1')
        expected['tiers'][0]['effects']['money']['amount']=10
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'return','home','preview')
        assert business()==before
        assert 'confirm' in actions(r),r
        assert '500' in rich(r) and '1,000' in rich(r) and '1,500' in rich(r),rich(r)
        r=tap(r,'confirm')
        tier_id=int(sql("SELECT id FROM discounts WHERE title='Tiered campaign fixture'"))
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={tier_id}"))['benefit_pattern']==expected
        # Editing and discarding simple/tier mode cannot mutate saved terms.
        r=run(callback=f'promoEdit_campaign_{tier_id}')
        r=tap(r,'section_benefits','field_pattern','pattern_clear','return')
        assert 'benefit_pattern' not in state()['draft']['config']
        assert 'field_money' in actions(r)
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={tier_id}"))['benefit_pattern']==expected
        r=tap(r,'home')
        exit=actions(r)['exit']['callback_data']
        run(callback=exit);run(callback=exit)
        cases.append('campaign_native_tier_editor_exact_validation_preview_and_save')

        r=open_campaign('History tier fixture')
        before=business()
        r=tap(r,'section_benefits','field_pattern','pattern_history_activity')
        assert 'rich_operator' not in actions(r) and 'rich_value' not in actions(r)
        r=tap(r,'rich_measure','rich_pick_count','rich_metrics','rich_pick_success_buy','rich_done')
        assert 'rich_confirm' in actions(r),r
        r=tap(r,'rich_confirm','pattern_compact')
        assert 'benefit_pattern' not in state()['draft']['config']
        r=run(text='۱ | ۵% | ۰ | ۰')
        expected=dict(kind='tiers',metric='history',
            history=dict(kind='activity',metrics=['success_buy'],measure='count'),
            tiers=[dict(threshold=1,effects=dict(money=dict(type='percent',amount=5)))])
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'pattern_history_edit','rich_measure','rich_pick_sum','rich_back')
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'return','home','preview')
        assert business()==before and 'confirm' in actions(r),r
        assert message('payment.promotions.pattern_history_help') in rich(r),rich(r)
        r=tap(r,'confirm')
        rid=int(sql("SELECT id FROM discounts WHERE title='History tier fixture'"))
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={rid}"))['benefit_pattern']==expected
        cases.append('campaign_native_verified_history_basis_tier_editor')

        r=run(callback=f'promoEdit_campaign_{rid}')
        r=tap(r,'section_benefits','field_pattern','pattern_candidate','pattern_every')
        r=run(text='۳')
        expected['candidate']=True
        expected['cadence']=dict(kind='every',interval=3)
        assert state()['draft']['config']['benefit_pattern']==expected,r
        prompt=tap(r,'pattern_cycle','pattern_compact_cycle');r=run(text='2026-12-01 09:00 | 0d')
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=run(text='2026-12-01 09:00 | 30d')
        cycle=state()['draft']['config']['benefit_pattern']['cadence']['cycle']
        assert cycle['seconds']==30*86400 and cycle['anchor']>0,cycle
        expected['cadence']['cycle']=cycle
        r=tap(r,'pattern_cycle','pattern_cycle_anchor');r=run(text='2026-12-01 09:00')
        r=tap(r,'pattern_cycle_days');r=run(text='۳۰')
        assert state()['draft']['config']['benefit_pattern']==expected
        r=tap(r,'pattern_save_cycle')
        assert state()['draft']['config']['benefit_pattern']==expected
        r=tap(r,'pattern_cycle','pattern_cycle_hours');r=run(text='۲')
        assert state()['draft']['config']['benefit_pattern']==expected
        r=tap(r,'pattern_back')
        assert state()['draft']['config']['benefit_pattern']==expected
        cases.append('campaign_guided_cycle_anchor_duration_cancel_exact_parity')
        r=tap(r,'pattern_milestones')
        expected['cadence']=dict(kind='milestones',cycle=cycle)
        assert state()['draft']['config']['benefit_pattern']==expected,r
        r=tap(r,'return','home','preview')
        assert 'confirm' in actions(r),r
        assert message('payment.promotions.pattern_candidate_on') in rich(r),rich(r)
        r=tap(r,'confirm')
        assert json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={rid}"))['benefit_pattern']==expected
        cases.append('campaign_native_candidate_cadence_cycle_editor')

        # The service reward uses the same draft, condition and tier editor.
        r=run(callback='promoList_reward_0');r=follow(r,'promoEdit_reward_0_')
        r=run(text='Service reward fixture')
        before=business()
        r=tap(r,'section_benefits','field_pattern','pattern_metric_price','pattern_compact')
        r=run(text='1000 | 12% 200')
        pattern=dict(kind='tiers',metric='price',tiers=[dict(threshold=1000,effects=dict(money=dict(type='percent',amount=12,cap=200)))])
        assert state()['draft']['config']['benefit_pattern']==pattern,r
        r=tap(r,'return','field_rewarddelivery','choose_item','home','section_limits','field_subjectlimit','choose_number')
        r=run(text='۲')
        assert state()['draft']['config']['reward_delivery']=='per_item',r
        assert state()['draft']['config']['subject_limit']==2,r
        r=tap(r,'home','preview')
        assert business()==before and 'confirm' in actions(r),r
        assert message('payment.promotions.reward_policy_help') in rich(r),rich(r)
        r=tap(r,'confirm')
        reward_id=int(sql("SELECT id FROM discounts WHERE title='Service reward fixture' AND rule_mode='reward' AND is_active=1"))
        saved=json.loads(sql(f"SELECT rule_config FROM discounts WHERE id={reward_id}"))
        assert saved['benefit_pattern']==pattern and saved['reward_delivery']=='per_item' and saved['subject_limit']==2,saved
        r=run(callback=f'promoView_reward_{reward_id}')
        r=follow(r,'promoReport_')
        assert controls(r),r
        assert message('admin_rich.promised_bonus') in rich(r),rich(r)
        assert message('admin_rich.pending_reward') in rich(r) and message('payment.campaigns.filter_time_basis') in rich(r),rich(r)
        assert saved_facts(r)[message('admin_rich.pending_reward')]=='0'
        cases.append('reward_native_tier_editor_activation_and_empty_report')



        # Optional Native preview evaluation uses the actual working draft and
        # shared read contract. Only this disposable fixture's rules are paused.
        sql("UPDATE discounts SET is_active=0; UPDATE server_plans SET price=1000 WHERE id=7")
        def evaluation_snapshot():
            return (sql("CHECKSUM TABLE customer_segments,promotion_admin_drafts,discounts,pays,wallet_entries,discount_redemptions,discount_allowance_adjustments,service_operations,service_effects,service_mutations,orders_list,send_list,broadcast_automations,payment_attempts"),sql("SELECT userid,wallet FROM users WHERE userid IN (1001,9001) ORDER BY userid"))
        def result_facts(r):
            payload=rich_payload(r)
            visible_body(payload)
            tables=[b for b in payload['blocks'] if b['type']=='table']
            assert len(tables)==2,payload
            return [{row[1]['text']:row[0]['text'] for row in t['cells'][1:]} for t in tables]
        def eval_form(r):
            r=tap(r,'eval_open','eval_input_customer_id');r=run(text='۱۰۰۱')
            r=tap(r,'eval_routes','eval_route_standard','eval_input_plan_id');r=run(text='7')
            return r
        def assert_quote(r,request,scenario):
            expected=run('commercial_quote_probe',request=request,scenario=scenario)['events'][0][1]
            tables=result_facts(r)
            for table,key in zip(tables,('ordinary','prospective')):
                q=expected[key]
                if 'base_toman' in q:
                    for field,label in [('base_toman','evaluation_base'),('final_price_toman','evaluation_price'),('conditional_price_toman','evaluation_conditional_price')]:
                        if field=='conditional_price_toman' and q[field] is None:continue
                        value=message('payment.promotions.evaluation_unknown') if q[field] is None else f"{q[field]:,}"+message('labels.currency_toman_suffix')
                        assert table[message('payment.promotions.'+label)]==value,(key,field,q,table)
                    if q['reward_qualification']=='known_under_stated_terms':
                        value=f"{q['reward']['maximum_reward_toman']:,}"+message('labels.currency_toman_suffix')
                        assert table[message('payment.promotions.evaluation_reward')]==value,(key,q,table)
                else:
                    assert message('payment.promotions.evaluation_reason') in table,(q,table)
            return expected
        r=open_campaign('Evaluation campaign')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۲۰')
        r=tap(r,'home','preview')
        original=state();before=evaluation_snapshot()
        request=dict(customer_id=1001,route='standard',plan_id=7,quantity=1)
        d=original['draft']
        scenario=dict(mode='campaign',terms={k:d[k] for k in ('title','config','type','amount','min','cap','start','end','priority','remaining','limit')})
        old_confirm=actions(r)['confirm']['callback_data']
        r=eval_form(r)
        assert not controls(run(callback=old_confirm))
        assert not controls(run(actor=1001,callback=actions(r)['eval_run']['callback_data']))
        r=tap(r,'eval_run')
        q=assert_quote(r,request,scenario)
        assert q['ordinary']['final_price_toman']==1000 and q['prospective']['final_price_toman']==800,q
        assert state()['draft']==original['draft'] and state()['preview']==original['preview'] and evaluation_snapshot()==before
        r=tap(r,'eval_form','eval_payment')
        wallet=next(b['callback_data'] for b in controls(r) if b['text']==message('legacy_buttons.pay_with_wallet'))
        r=run(callback=wallet);r=tap(r,'eval_run')
        q=assert_quote(r,dict(request,payment=dict(method='wallet',network=None)),scenario)
        assert q['prospective']['payment']['selected_availability']=='available',q
        assert message('legacy_buttons.pay_with_wallet') in rich(r)
        assert evaluation_snapshot()==before
        r=tap(r,'eval_form','eval_input_plan_id');r=run(text='2147483647');r=tap(r,'eval_run')
        q=assert_quote(r,dict(request,plan_id=2147483647,payment=dict(method='wallet',network=None)),scenario)
        assert q['prospective']['status'] in ('unavailable','ineligible'),q
        assert evaluation_snapshot()==before
        r=tap(r,'eval_back')
        assert 'confirm' in actions(r) and state()['preview']==original['preview']
        r=tap(r,'preview_back')
        r=tap(r,'section_eligibility','toggle_1','confirm_selection','preview')
        r=eval_form(r);old_run=actions(r)['eval_run']['callback_data']
        sql("UPDATE customer_segments SET revision=REPEAT('9',32) WHERE id=1")
        stale_before=evaluation_snapshot()
        assert not controls(run(callback=old_run))
        assert evaluation_snapshot()==stale_before
        r=tap(r,'eval_back')
        assert 'confirm' not in actions(r) and 'preview' in actions(r)
        r=tap(r,'preview')
        assert 'confirm' in actions(r)
        r=tap(r,'preview_back')
        cb=actions(r)['exit']['callback_data'];run(callback=cb);run(callback=cb)
        assert evaluation_snapshot()==stale_before
        cases.append('commercial_native_evaluation_current_proposed_selected_stale_authorization_readonly')

        for mode,title in [('coupon','Evaluation_Coupon'),('reward','Evaluation reward')]:
            if mode=='coupon':r=run(callback='promoEdit_coupon_0')
            else:
                r=run(callback='promoList_reward_0');r=follow(r,'promoEdit_reward_0_')
            r=run(text=title)
            r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۱۰')
            r=tap(r,'home','preview')
            original=state();d=original['draft'];before=evaluation_snapshot()
            terms={k:d[k] for k in ('title','config','type','amount','min','cap','start','end','priority','remaining','limit')}
            req=dict(request)
            if mode=='coupon':
                terms['code']=d['code'];req['coupon_code']=d['code']
            r=eval_form(r);r=tap(r,'eval_run')
            q=assert_quote(r,req,dict(mode=mode,terms=terms))
            assert q['prospective']['offer_outcome']['status']=='applied',q
            if mode=='reward':
                assert q['prospective']['reward']['maximum_reward_toman']==100
                assert q['prospective']['reward']['credit_status']=='not_earned'
            else:assert q['prospective']['final_price_toman']==900
            assert evaluation_snapshot()==before and state()['draft']==d
            r=tap(r,'eval_back')
            assert 'confirm' in actions(r)
            r=tap(r,'preview_back')
            cb=actions(r)['exit']['callback_data'];run(callback=cb);run(callback=cb)
            assert evaluation_snapshot()==before
        cases.append('commercial_native_coupon_reward_evaluation_readonly')

        # Every supported service route reaches the same native read owner.
        # Seed an owned local linkage, never invoke the remote provider.
        settings['renewAutoState']='on'
        sql("UPDATE setting SET value='"+json.dumps(settings)+"' WHERE type='BOT_STATES'")
        oid=run('seed_order',actor=1001)['events'][0][1]
        sql(f"UPDATE orders_list SET autoRenew='on' WHERE id={oid}")
        sql("INSERT INTO increase_day(id,volume,price) VALUES (7,5,40); INSERT INTO increase_plan(id,volume,price) VALUES (8,3,60)")
        r=open_campaign('Managed evaluation')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۲۰')
        r=tap(r,'home','section_scope','field_routes','toggle_auto_renew','toggle_day','toggle_volume','confirm_selection','home','preview')
        original=state();d=original['draft']
        scenario=dict(mode='campaign',terms={k:d[k] for k in ('title','config','type','amount','min','cap','start','end','priority','remaining','limit')})
        before=evaluation_snapshot()
        r=tap(r,'eval_open','eval_input_customer_id');r=run(text='1001')
        def evaluate_route(r,route,**fields):
            r=tap(r,'eval_routes','eval_route_'+route)
            for key,val in fields.items():
                r=tap(r,'eval_input_'+key);r=run(text=str(val))
            assert 'eval_run' in actions(r),(route,r)
            return r
        def result_label(r,key,idx=1):
            return result_facts(r)[idx][message('payment.promotions.'+key)]
        req=dict(customer_id=1001,route='custom',plan_id=7,days=3,volume=2,quantity=1)
        r=evaluate_route(r,'custom',plan_id=7,days=3,volume=2)
        assert 'eval_input_quantity' not in actions(r)
        r=tap(r,'eval_run')
        q=assert_quote(r,req,scenario)
        assert q['ordinary']['base_toman']==80 and q['prospective']['final_price_toman']==64,q
        assert result_label(r,'evaluation_result_days')==message('payment.promotions.duration_days',value=3)
        assert result_label(r,'evaluation_result_volume')==message('plan_units.gb_short',value=2)
        assert evaluation_snapshot()==before and state()['draft']==d
        r=evaluate_route(tap(r,'eval_form'),'renew',order_id=oid)
        assert 'eval_input_plan_id' not in actions(r)
        r=tap(r,'eval_run')
        q=assert_quote(r,dict(customer_id=1001,route='renew',order_id=oid),scenario)
        assert q['ordinary']['final_price_toman']==1000 and q['prospective']['final_price_toman']==800,q
        assert evaluation_snapshot()==before
        # Automatic renewal is a Wallet-only conditional local observation.
        r=evaluate_route(tap(r,'eval_form'),'auto_renew',order_id=oid)
        r=tap(r,'eval_payment')
        assert set(actions(r))=={'eval_pay_any','eval_pay_0','eval_form'},r
        r=tap(r,'eval_pay_0','eval_input_coupon_code');r=run(text='NOT_VALID_FOR_AUTO')
        r=tap(r,'eval_run')
        req=dict(customer_id=1001,route='auto_renew',order_id=oid,payment=dict(method='wallet',network=None),coupon_code='NOT_VALID_FOR_AUTO')
        q=assert_quote(r,req,scenario)
        assert q['ordinary']['status']=='conditional' and q['prospective']['payment']['wallet_sufficient'],q
        assert result_label(r,'evaluation_coupon_result')==message('payment.promotions.evaluation_auto_coupon')
        assert message('payment.promotions.evaluation_native_reason') in rich(r)
        assert 'NOT_VALID_FOR_AUTO' not in rich(r)
        assert evaluation_snapshot()==before
        # The form's coupon is optional; removal and route changes must
        # neither persist a code nor reuse a previous route's target/payment.
        r=tap(r,'eval_form','eval_input_coupon_code');r=run(text='-')
        for route,offer,base,price,field,value in [('day',7,40,32,'evaluation_added_days',message('payment.promotions.duration_days',value=5)),
                ('volume',8,60,48,'evaluation_added_volume',message('plan_units.gb_short',value=3))]:
            r=evaluate_route(r,route,order_id=oid,offer_id=offer)
            assert set(state()['guide']['request'])=={'customer_id','route','order_id','offer_id'}
            r=tap(r,'eval_run')
            q=assert_quote(r,dict(customer_id=1001,route=route,order_id=oid,offer_id=offer),scenario)
            assert q['ordinary']['base_toman']==base and q['prospective']['final_price_toman']==price,q
            assert q['prospective']['status']=='conditional' and result_label(r,field)==value,q
            assert message('payment.promotions.evaluation_result_volume') not in rich(r)
            assert evaluation_snapshot()==before
            r=tap(r,'eval_form')
        # Unlimited renewal must not display zero finite volume. The
        # price may remain known while the automatic trigger is unobserved.
        sql("UPDATE server_plans SET volume_bytes=0,price=1000000 WHERE id=7")
        before=evaluation_snapshot()
        # A plan edit can change preview sample/target evidence. Re-enter
        # the current revision instead of evaluating against an old preview.
        r=tap(r,'eval_back')
        if 'preview_back' in actions(r):r=tap(r,'preview_back')
        r=tap(r,'preview')
        assert message('operational_reports.unlimited_volume') in rich(r),r
        r=tap(r,'eval_open','eval_input_customer_id');r=run(text='1001')
        r=evaluate_route(r,'auto_renew',order_id=oid)
        r=tap(r,'eval_run')
        q=assert_quote(r,dict(customer_id=1001,route='auto_renew',order_id=oid),scenario)
        assert q['prospective']['unlimited_volume'] and not q['prospective']['payment']['wallet_sufficient'],q
        assert result_label(r,'evaluation_result_volume')==message('operational_reports.unlimited_volume')
        assert result_label(r,'evaluation_payment')==message('payment.promotions.evaluation_payment_unavailable')
        assert evaluation_snapshot()==before
        r=tap(r,'eval_back','preview_back')
        assert evaluation_snapshot()==before
        sql("UPDATE server_plans SET volume_bytes=2147483648,price=1000 WHERE id=7")
        # A cross-dimensional grant on a duration add-on cannot be treated
        # as known without a live entitlement. Display conditional money
        # separately, without authorizing any write or remote access.
        r=tap(r,'section_benefits','field_volume','choose_fixed');r=run(text='2')
        r=tap(r,'home','preview')
        d=state()['draft']
        scenario=dict(mode='campaign',terms={k:d[k] for k in ('title','config','type','amount','min','cap','start','end','priority','remaining','limit')})
        before=evaluation_snapshot()
        r=tap(r,'eval_open','eval_input_customer_id');r=run(text='1001')
        r=evaluate_route(r,'day',order_id=oid,offer_id=7)
        r=tap(r,'eval_run')
        q=assert_quote(r,dict(customer_id=1001,route='day',order_id=oid,offer_id=7),scenario)
        assert q['prospective']['final_price_toman'] is None and q['prospective']['conditional_price_toman']==40,q
        assert 'promotion_cross_addon_native_unavailable' in q['prospective']['conditional_reasons'],q
        assert message('payment.promotions.evaluation_native_reason') in rich(r)
        assert result_label(r,'evaluation_price')==message('payment.promotions.evaluation_unknown')
        assert evaluation_snapshot()==before and state()['draft']==d
        r=tap(r,'eval_back','preview_back')
        cb=actions(r)['exit']['callback_data'];run(callback=cb);run(callback=cb)
        assert evaluation_snapshot()==before
        cases.append('commercial_native_all_service_routes_conditional_units_and_wallet_readonly')

        # Stale original policy (not just a changed named group) throws
        # during preview revalidation. The read-only navigation must still
        # allow return to the editor, never retain a confirm token.
        r=open_campaign('Evaluation stale source')
        r=tap(r,'section_benefits','field_money','choose_percent');r=run(text='۱۰')
        r=tap(r,'home','preview','confirm')
        sid=int(sql("SELECT id FROM discounts WHERE title='Evaluation stale source'"))
        r=run(callback=f'promoEdit_campaign_{sid}')
        r=tap(r,'preview')
        r=eval_form(r)
        d=state()['draft'];run_cb=actions(r)['eval_run']['callback_data']
        sql(f"UPDATE discounts SET title='Evaluation stale source revised' WHERE id={sid}")
        before=evaluation_snapshot()
        assert not controls(run(callback=run_cb))
        r=tap(r,'eval_back')
        assert 'confirm' not in actions(r) and 'exit' in actions(r) and state()['draft']==d
        assert 'preview' not in state()
        assert evaluation_snapshot()==before
        r=tap(r,'exit')
        assert evaluation_snapshot()==before
        # A stale resume preview returns to saved detail rather than turning
        # into a mutable editor or silently authorizing a different revision.
        r=run(callback=f'promoView_campaign_{sid}')
        r=follow(r,'promoState_pause_')
        r=follow(r,'promoState_enable_')
        assert state()['resume']
        r=eval_form(r)
        sql(f"UPDATE discounts SET title='Evaluation stale resume revised' WHERE id={sid}")
        before=evaluation_snapshot()
        r=tap(r,'eval_back')
        assert not actions(r) and any(b['callback_data'].startswith('promoState_enable_') for b in controls(r)),r
        assert sql(f"SELECT is_active FROM discounts WHERE id={sid}")=='0'
        assert evaluation_snapshot()==before
        cases.append('commercial_native_evaluation_stale_original_returns_without_approval')

    return cases

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--run-disposable',action='store_true',required=True);parser.parse_args()
    print(json.dumps({'cases':verify_campaigns()},ensure_ascii=False))
