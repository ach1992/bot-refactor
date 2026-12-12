#!/usr/bin/env python3
"""Run policy composition and original-source migration parity on a private DB."""
from pathlib import Path
import argparse
import json
import subprocess
import shutil
import selectors
import database_fixture as owned

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    db = owned.NAMES[0]
    route_db = owned.NAMES[1]
    with owned.owned_database(databases=(db,route_db)) as (work, env):
        p = subprocess.run(
            ["php", "-n", "-d", "extension=mysqlnd", "-d", "extension=mysqli",
             "-d", "allow_url_fopen=0", "-d",
             "disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail",
             str(ROOT / "tools/test_payment_policy.php"), str(work / "mysql.sock"), db],
            cwd=work, env=env, capture_output=True, text=True, timeout=90)
        if p.returncode or p.stderr:
            raise RuntimeError(f"Policy fixture failure {p.returncode}: {p.stdout[-2000:]} {p.stderr[-2000:]}")
        result = json.loads(p.stdout)
        assert result["status"] == "PASS" and result["source_real_parity_cases"] > 0 and result["manual_mapping_cases"] == 33, result
        # Extend only source registrations in a disposable source copy.
        # The generic editor/evaluator/admission files remain byte-identical.
        extension=work/'extension-source'
        shutil.copytree(ROOT/'src',extension/'src')
        shutil.copytree(ROOT/'messages',extension/'messages')
        # Existing source-owned route and migration tools are unchanged.
        for name in ('config.php','bot.php','botRuntime.php'):
            shutil.copy2(ROOT/name,extension/name)
        (extension/'tools').mkdir()
        for name in ('source_scan.php','payment_policy_migration.php','legacy_payment_policy_parser.php'):
            shutil.copy2(ROOT/'tools'/name,extension/'tools'/name)
        baseline_file=work/'extension-baseline.json'
        php_base=['php','-d','allow_url_fopen=0','-d',
            'disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
            str(ROOT/'tools/test_payment_policy_extension.php')]
        before=subprocess.run(php_base+[str(ROOT),str(work/'mysql.sock'),db,'baseline'],
            cwd=work,env=env,capture_output=True,text=True,timeout=30)
        assert before.returncode==0 and not before.stderr,(before.stdout,before.stderr)
        baseline_file.write_text(before.stdout)
        registry=extension/'src/Finance/ReceiptMethods.php'
        source=registry.read_text()
        marker="    return [\n        'bank_transfer'=>"
        assert source.count(marker)==1
        adapter="""    return [
        'fixture_method'=>['label'=>static fn()=>'Fixture method','checkout'=>[
            'policy_since'=>2,'policy_default'=>'nobody','admin_order'=>99,'menu_order'=>99,'flags'=>['default'=>'fixtureMethodState'],
            'choices'=>['F'=>achbotCheckoutChoiceMeta(null,static fn()=>'Fixture',null)]],
            'invoice'=>'achbotCreditValidateTomanInvoice','proofs'=>['fixture_method'=>static fn()=>false],
            'additional_evidence'=>false,'hosted'=>['credential_setting'=>'fixtureCredential',
                'checkout_input'=>'achbotHostedTomanCheckoutInput','quote'=>'achbotHostedTomanQuote',
                'issue'=>static fn()=>throw new LogicException('fixture_external_issue'),
                'verify'=>static fn()=>throw new LogicException('fixture_external_verify'),
                'url'=>static fn()=>false,'reference'=>'achbotHostedExactReference','child_transactions'=>false]],
        'bank_transfer'=>"""
        registry.write_text(source.replace(marker,adapter))
        facts=extension/'src/Finance/PaymentPolicyFacts.php'
        source=facts.read_text()
        marker="    return [\n        'everyone'=>"
        assert source.count(marker)==1
        definitions="""    return [
        'fixture_condition'=>$fact(static function(array $args): array {
            achbotMethodPolicyFields($args,['minimum']);return ['minimum'=>achbotAudienceInt($args['minimum'])];
        },static fn($a,$c)=>achbotMethodPolicyBoolean($c['amount']>=$a['minimum']))+
            ['editor'=>static fn()=>['label'=>'Fixture condition','fields'=>['minimum'=>['label'=>'Minimum','int'=>0]]]],
        'fixture_proof'=>['type'=>'requirement','validate'=>static function(array $args): array {
            achbotMethodPolicyFields($args,['mode']);
            if ($args['mode']!=='contact') throw new InvalidArgumentException('fixture_proof');
            return $args;
        },'evaluate'=>static fn($a,$c)=>achbotPhoneIdentitySatisfies($c['user'],'mobile')?'ALLOW':'NEEDS_ACTION',
          'editor'=>static fn()=>['label'=>'Fixture proof','fields'=>['mode'=>['label'=>'Mode','choices'=>['contact'=>'Contact']]]]],
        'everyone'=>"""
        facts.write_text(source.replace(marker,definitions))
        probe=subprocess.run(php_base+[str(extension),str(work/'mysql.sock'),db,str(baseline_file)],
            cwd=work,env=env,capture_output=True,text=True,timeout=30)
        assert probe.returncode==0 and not probe.stderr,(probe.returncode,probe.stdout,probe.stderr)
        extension_checks=json.loads(probe.stdout)['cases']
        # Use the actual ordinary checkout route and subsequent Contact
        # route against the source extension. Only Telegram I/O is
        # recorded; all policy/selector/identity SQL is real. Isolate the
        # fixture actor from the existing parity/lock/migration cases.
        from customer_route_fixture import seed, write_route_driver
        def extension_sql(statement):
            return owned.sql_command(work,env,statement,route_db).strip()
        seed(extension_sql)
        states=json.loads(extension_sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
        keys=json.loads(extension_sql("SELECT value FROM setting WHERE type='PAYMENT_KEYS'"))
        doc=json.loads(baseline_file.read_text())['states']['gatewayPaymentPolicies']
        doc['version']=2
        doc['methods']['fixture_method']={
            'mandatory':[],
            'access':[{'id':'own_contact','name':'','enabled':True,
                       'expression':{'kind':'phone','args':{'mode':'mobile'}}}]}
        states['gatewayPaymentPolicies']=doc
        keys['fixtureCredential']='local-fixture'
        def store_state(value):
            extension_sql("UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(value).encode().hex()+"') USING utf8mb4) WHERE type='BOT_STATES'")
        extension_sql("UPDATE setting SET value=CONVERT(UNHEX('"+json.dumps(keys).encode().hex()+"') USING utf8mb4) WHERE type='PAYMENT_KEYS'")
        driver=work/'extension-customer-route.php'
        write_route_driver(driver)
        def run_route(op,seq,**kw):
            run=subprocess.run(['php','-d','allow_url_fopen=0','-d',
                'disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',
                str(driver),str(extension),str(work/'mysql.sock'),route_db,json.dumps(dict(op=op,actor=2001,update_id=seq,**kw))],
                env=env,capture_output=True,text=True,timeout=30)
            assert run.returncode==0 and not run.stderr,(op,run.stdout[-2000:],run.stderr[-2000:])
            return json.loads(run.stdout)
        def buttons(result):
            return [b for e in result['events'] if e[0] in ('send','edit') and len(e)>2 and e[2]
                    for row in json.loads(e[2]).get('inline_keyboard',[]) for b in row]
        def current_pay():
            return extension_sql("SELECT id,hash_id FROM pays WHERE user_id=2001 ORDER BY id DESC LIMIT 1").split('\t')
        def effects():
            return tuple(extension_sql("SELECT COUNT(*) FROM "+table) for table in ('payment_attempts','service_operations','wallet_entries'))
        states['fixtureMethodState']='off'
        store_state(states)
        r=run_route('standard',400001,callback='selectPlan7_1_none')
        _,h=current_pay()
        assert not any(b.get('callback_data')=='pv_F_'+h or 'fixtureCredential' in b.get('url','') for b in buttons(r)),r
        states['fixtureMethodState']='on';store_state(states)
        r=run_route('standard',400002,callback='selectPlan7_1_none')
        pid,h=current_pay()
        tag='pv_F_'+h
        assert any(b.get('callback_data')==tag for b in buttons(r)),r
        mid=int(extension_sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        markup=next(e[2] for e in r['events'] if e[0] in ('send','edit') and e[2] and tag in e[2])
        before_effects=effects()
        r=run_route('phone',400003,callback=tag,message_id=mid,unproven_button=True)
        assert r['user']['step']!='phoneCheckout' and effects()==before_effects,r
        r=run_route('phone',400004,callback=tag,message_id=mid,callback_markup=markup)
        assert r['user']['step']=='phoneCheckout' and json.loads(extension_sql('SELECT temp FROM users WHERE userid=2001'))['tag']=='F',r
        r=run_route('phone',400005,contact=dict(user_id=2001,phone_number='+989123456789'))
        assert r['user']['step']=='none' and effects()==before_effects,r
        assert any('fixtureCredential&hash_id='+h in b.get('url','') for b in buttons(r)),r
        back='pv_back_'+h
        assert any(b.get('callback_data')==back for b in buttons(r)),r
        mid=int(extension_sql(f"SELECT message_id FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='selector' AND retired_reason IS NULL ORDER BY id DESC LIMIT 1"))
        markup=next(e[2] for e in r['events'] if e[0] in ('send','edit') and e[2] and back in e[2])
        r=run_route('phone',400006,callback=back,message_id=mid,callback_markup=markup)
        assert r['user']['step']=='none' and effects()==before_effects,r
        extension_checks.append('registered_method_actual_selector_contact_and_back')

        # The operator-facing CLI is exercised against the actual private
        # socket DB. It must emit only counts/hashes and require exact preview
        # identity; the fixture cannot reach any installation.
        def sql(statement):
            return owned.sql(work,env,statement,db).strip()
        # Compare the actual legacy and canonical locked evaluation on
        # identical history and actor data. Existing unrelated rows must
        # stay writable; current actor/history/settings writes must wait.
        sql("DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES','{\"fixture_lock_marker\":1}')")
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('policy-lock-owned',1001,'BUY_SUB',100,1700000000,'paid'),('policy-lock-other',9002,'BUY_SUB',100,1700000000,'paid')")
        ids=sql("SELECT id FROM pays WHERE hash_id IN ('policy-lock-owned','policy-lock-other') ORDER BY hash_id DESC").splitlines()
        owner_pay,other_pay=map(int,ids)
        settings_id=int(sql("SELECT id FROM setting WHERE type='BOT_STATES'"))
        other_setting=int(sql("SELECT id FROM setting WHERE type='TICKETS_CATEGORY' LIMIT 1"))
        lock_checks=[]
        lock_measurement={}
        for mode in ('legacy','canonical'):
            process=subprocess.Popen(['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                str(ROOT/'tools/test_payment_policy_lock_scope.php'),str(work/'mysql.sock'),db,mode],
                cwd=work,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                with selectors.DefaultSelector() as ready:
                    ready.register(process.stdout,selectors.EVENT_READ)
                    assert ready.select(timeout=10),"policy_lock_owner_timeout"
                    assert process.stdout.readline().strip()=='LOCKED',(mode,process.poll())
                probes=[
                    ('unrelated_actor',"UPDATE users SET name='Unrelated fixture' WHERE userid=9002",False),
                    ('unrelated_history',f"UPDATE pays SET description='Unrelated fixture' WHERE id={other_pay}",False),
                    ('unrelated_setting',f"UPDATE setting SET value='Fixture' WHERE id={other_setting}",False),
                    ('current_actor',"UPDATE users SET name='Owned fixture' WHERE userid=1001",True),
                    ('current_history',f"UPDATE pays SET description='Owned fixture' WHERE id={owner_pay}",True),
                    ('current_setting',f"UPDATE setting SET value='Fixture' WHERE id={settings_id}",True)]
                measured={}
                for name,statement,expected in probes:
                    cmd=['mariadb','--no-defaults','--protocol=SOCKET','--socket='+str(work/'mysql.sock'),
                         '-uroot','--batch','--skip-column-names',db]
                    attempt=subprocess.run(cmd,input='SET innodb_lock_wait_timeout=1; START TRANSACTION; '+statement+'; ROLLBACK;',
                                           cwd=work,env=env,capture_output=True,text=True,timeout=8)
                    blocked=attempt.returncode!=0
                    assert not blocked or '1205' in attempt.stderr,(mode,name,attempt.stderr)
                    assert blocked==expected,(mode,name,expected,attempt.stderr)
                    measured[name]='blocked' if blocked else 'writable'
                lock_measurement[mode]=measured
            finally:
                output,errors=process.communicate(input='release\n',timeout=10)
            assert process.returncode==0 and output.strip()=='RELEASED' and not errors,(mode,output,errors)
            lock_checks.append('actual_'+mode+'_actor_history_and_settings_lock_scope')
        sql("DELETE FROM pays WHERE hash_id IN ('policy-lock-owned','policy-lock-other')")
        private_doc=dict(walletState='on',gatewayRuleExemptUsers={'wallet':[987654321]},
                         opaque={'secret':'SYNTHETIC_PRIVATE_FIELD'})
        sql("DELETE FROM setting WHERE type='BOT_STATES'; INSERT INTO setting(type,value) VALUES ('BOT_STATES',CONVERT(UNHEX('"+json.dumps(private_doc).encode().hex()+"') USING utf8mb4))")
        # Preserve exact private-row identity and original bytes, alongside
        # independent settings and financial evidence. Recovery is rehearsed
        # only in this isolated socket database.
        original_id=sql("SELECT id FROM setting WHERE type='BOT_STATES'")
        original_hex=sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")
        sql("INSERT INTO pays(hash_id,user_id,type,price,request_date,state) VALUES ('policy-recovery-evidence',1001,'BUY_SUB',100,1700000000,'paid')")
        evidence=lambda: sql("SELECT id,hash_id,user_id,type,price,request_date,state FROM pays ORDER BY id")
        before_evidence=evidence()
        other_settings=lambda: sql("SELECT id,type,HEX(value) FROM setting WHERE type<>'BOT_STATES' ORDER BY id")
        before_other=other_settings()
        original=sql("SELECT value FROM setting WHERE type='BOT_STATES'")
        cli_env=env|dict(ACHBOT_MIGRATION_DB_NAME=db,ACHBOT_MIGRATION_DB_USER='root',
                         ACHBOT_MIGRATION_DB_PASSWORD='',ACHBOT_MIGRATION_DB_SOCKET=str(work/'mysql.sock'))
        def migrate(*argv, expected=0):
            proc=subprocess.run(['php',str(ROOT/'tools/payment_policy_migrate.php'),*argv],
                                cwd=work,env=cli_env,capture_output=True,text=True,timeout=30)
            assert proc.returncode==expected and not proc.stderr,(proc.returncode,proc.stdout,proc.stderr)
            assert '987654321' not in proc.stdout and 'SYNTHETIC_PRIVATE_FIELD' not in proc.stdout
            return json.loads(proc.stdout)
        preview=migrate('preview')
        assert preview['status']=='PASS' and preview['settings_row_present']
        assert sql("SELECT value FROM setting WHERE type='BOT_STATES'")==original
        assert migrate('apply','0'*64,preview['after_sha256'],expected=2)['reason']=='payment_policy_migration_preview_changed'
        assert sql("SELECT value FROM setting WHERE type='BOT_STATES'")==original
        applied=migrate('apply',preview['before_sha256'],preview['after_sha256'])
        assert applied['after_sha256']==preview['after_sha256']
        actual=json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))
        assert actual['opaque']=={'secret':'SYNTHETIC_PRIVATE_FIELD'} and actual['walletState']=='on'
        assert 'gatewayRuleExemptUsers' not in actual and 'gatewayPaymentPolicies' in actual
        again=migrate('preview')
        assert again['before_sha256']==again['after_sha256']==preview['after_sha256']
        migrate('apply',again['before_sha256'],again['after_sha256'])
        assert json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))==actual
        assert evidence()==before_evidence and other_settings()==before_other
        assert sql("SELECT id FROM setting WHERE type='BOT_STATES'")==original_id
        # Rehearse the documented fenced, equivalent-only recovery (no
        # application writes or financial effects occurred in the fixture).
        assert sql("SELECT SHA2(value,256) FROM setting WHERE type='BOT_STATES'")==preview['after_sha256']
        sql("UPDATE setting SET value=CONVERT(UNHEX('"+original_hex+"') USING utf8mb4) WHERE id="+original_id+" AND type='BOT_STATES' AND SHA2(value,256)='"+preview['after_sha256']+"'")
        assert sql("SELECT HEX(value) FROM setting WHERE type='BOT_STATES'")==original_hex
        assert sql("SELECT SHA2(value,256) FROM setting WHERE type='BOT_STATES'")==preview['before_sha256']
        assert evidence()==before_evidence and other_settings()==before_other
        recovered=migrate('preview')
        assert recovered['before_sha256']==preview['before_sha256'] and recovered['after_sha256']==preview['after_sha256']
        sql("DELETE FROM setting WHERE type='BOT_STATES'")
        empty=migrate('preview')
        assert not empty['settings_row_present']
        migrate('apply',empty['before_sha256'],empty['after_sha256'])
        assert json.loads(sql("SELECT value FROM setting WHERE type='BOT_STATES'"))['gatewayPaymentPolicies']['version']==1
        migration_checks=['explicit_operator_cli_preview_apply_stale_noop_fresh_private_output_and_exact_recovery']
        proof = {**result, "complete": True, "cases": result["checks"]+len(migration_checks)+len(extension_checks)+len(lock_checks),
                 "extension_checks":extension_checks,
                 "lock_checks":lock_checks,"lock_measurement":lock_measurement,
                 "migration_checks":migration_checks,
                 "owned_database": True, "production_mutations": 0, "external_requests": 0}
        if args.report:
            args.report.write_text(json.dumps(proof))
        print(json.dumps(proof))
