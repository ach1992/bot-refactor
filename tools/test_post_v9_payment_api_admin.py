#!/usr/bin/env python3
"""Actual API admin routes, guarded mutations and masked menus on owned socket MariaDB."""
from __future__ import annotations
from catalog_fixture import message as catalog_message
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import payment_key_admin_fixture as keys
import database_fixture as owned

ROOT=Path(__file__).resolve().parents[1]
TOKEN='SYNTHETIC_SMS_ADMIN_SECRET_2026'
SECRET='SYNTHETIC_GIFT_ADMIN_SECRET_2026'
CANCEL_COPY=json.loads(subprocess.check_output(
    ['php','-r',('require "messages/loader.php";echo json_encode('
                 'achbotMessage("legacy_buttons.cancel"),'
                 'JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);')],
    cwd=ROOT, text=True))

# The live route uses the message catalog rather than the older fixture's
# synthetic SAVED sentinel. Use the actual approved copy in assertions.
def message(key):
    return json.loads(subprocess.check_output(
        ['php','-r','require "messages/loader.php";echo json_encode(achbotMessage($argv[1]),JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);',key],
        cwd=ROOT,text=True))

SAVED_COPY=message('legacy_messages.saved_successfuly')
CHAIN_HINT=message('payment_settings.payment_key_admin.payment_key_admin_input_hint.label.ac73e2af02')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--run-disposable',required=True,action='store_true')
    parser.add_argument('--report',type=Path)
    args=parser.parse_args()
    evidence=ROOT/'src/Finance/PaymentEvidence.php'
    if not evidence.is_file():
        raise RuntimeError('PaymentEvidence source dependency is unavailable')
    evidence_bytes=evidence.read_bytes()
    evidence_sha256=hashlib.sha256(evidence_bytes).hexdigest()
    checks=[]
    bot=(ROOT/'bot.php').read_bytes()
    cfg=(ROOT/'config.php').read_bytes()
    webhook,menu,route,gateway=keys.extract(bot,cfg)
    page_start=bot.index(b'// Existing API settings use the same current private gateway authority.')
    page_stop=bot.index(b'// Privileged PAYMENT_KEYS editor:',page_start)
    gateway+=b'\n'+bot[page_start:page_stop]
    start=cfg.index(b'function achbotMutateBotStates(')
    stop=cfg.index(b'\nfunction getRejectedAgentList()',start)
    writers=b'<?php\n'+cfg[start:stop].replace(b'__DIR__',b'$GLOBALS["root"]')
    driver=keys.DRIVER.replace(
        "require $root.'/src/Finance/PaymentKeyAdmin.php';",
        "require_once $root.'/src/Finance/PaymentEvidence.php';\n"
        "require $root.'/src/Subscription/DirectGift.php';\n"
        "require $root.'/src/Finance/PaymentKeyAdmin.php';\n"
        "require $argv[9];"
    )
    driver=driver.replace("} elseif ($kind==='menu') {", """} elseif ($kind==='manual_ui') {
    require_once $root.'/src/Finance/ReceiptHelpers.php';
    require_once $root.'/src/Finance/PaymentCredit.php';
    $pay=['id'=>42,'user_id'=>1001,'hash_id'=>'owned-quote','type'=>'BUY_SUB',
        'day'=>0,'volume'=>0,'price'=>100,'state'=>'pending','payid'=>null];
    $keyboards=[];
    foreach (['bank_transfer','gift_card'] as $method) {
        $attempt=['id'=>43,'pay_row_id'=>42,'order_hash'=>'owned-quote',
            'provider'=>$method,'local_amount_toman'=>100,'quote_amount'=>'100',
            'quote_currency'=>'toman','stage'=>'pending','evidence_profile'=>null,
            'invoice_expires_at'=>time()+1000,'receipt_grace_seconds'=>900,
            'checkout_url'=>achbotManualIntentEncode(['method'=>$method,
                'account'=>'fixture-bank','holder'=>'Fixture','seller_url'=>'https://fixture.invalid/gift'])];
        $attempt['wallet_invoice_sha256']=achbotCreditInvoiceFingerprint($pay,$attempt);
        $keyboards[]=achbotManualReceiptKeyboard($pay,$attempt);
    }
    $GLOBALS['events'][]=['manual',
        achbotManualReceiptPrompt('bank_transfer'),
        achbotManualReceiptPrompt('gift_card'), ...$keyboards];
} elseif ($kind==='menu') {""")
    with owned.owned_database(databases=(keys.DB,)) as (w,env):
        keys.setup(w,env)
        # Extracted entrypoint fragments run in the disposable directory,
        # but every real runtime module must resolve from the same source tree.
        # Copying PaymentEvidence alone creates two physical PHP definitions
        # when ReceiptHelpers transitively loads the real module.
        paths={}
        for name,data in [('webhook',webhook),('menu',menu),('route',route),
                          ('gateway_menu_route',gateway),('writers',writers)]:
            paths[name]=w/(name+'.php')
            paths[name].write_bytes(data)
        (w/'api-admin.php').write_text(driver)
        seq=[100]
        def call(kind='callback',data='',text='',actor=9002,**extra):
            seq[0]+=1
            spec={'kind':kind,'data':data,'text':text,'actor':actor,
                  'update_id':seq[0],**extra}
            cmd=['php','-n','-d','extension=mysqlnd','-d','extension=mysqli',
                 '-d','display_errors=0','-d','log_errors=1',
                 '-d',f'error_log={w}/api-admin.log','-d','allow_url_fopen=0',
                 '-d','disable_functions=curl_init,curl_exec,exec,shell_exec,system,passthru,popen,proc_open,mail',
                 str(w/'api-admin.php'),str(ROOT),str(w/'mysql.sock'),keys.DB,
                 str(paths['webhook']),str(paths['menu']),str(paths['route']),
                 json.dumps(spec),str(paths['gateway_menu_route']),str(paths['writers'])]
            p=subprocess.run(cmd,cwd=w,env=env,capture_output=True,timeout=20)
            assert p.returncode==0 and p.stdout and not p.stderr,(
                p.returncode,p.stdout[-1500:],p.stderr[-1500:],
                (w/'api-admin.log').read_text()[-1500:] if (w/'api-admin.log').exists() else '')
            return json.loads(p.stdout)
        def editor(field,value=None,actor=9002,**extra):
            opened=call(data='changePaymentKeys'+field,actor=actor,**extra)
            assert keys.step(w,env,actor).startswith('achbotPaymentKey|'+field+'|'),opened
            if value is None: return opened
            result=call(kind='message',text=value,actor=actor,**extra)
            return result
        def values(): return keys.state(w,env)
        def states():
            return json.loads(keys.sql(w,env,"SELECT value FROM setting WHERE type='BOT_STATES'"))
        def toggle(flag,**extra):
            return call(kind='menu_callback',data='changeGateWays'+flag,**extra)
        def no_save(result):
            assert not any(x[0]=='send' and x[1]==SAVED_COPY for x in result['events']),result

        # Verify the real production button text, not the pre-refactor
        # synthetic $buttonValues labels in the isolated menu harness.
        off_label=json.loads(subprocess.check_output(
            ['php','-r',('require "messages/loader.php";echo json_encode('
                         'achbotMessage("legacy_buttons.off"),'
                         'JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);')],
            cwd=ROOT, text=True))
        # Absent flags are OFF and inserted immediately below their manual method.
        menu_result=call(kind='menu')
        keyboard=json.loads(menu_result['events'][0][1])['inline_keyboard']
        for manual,api in [('giftCardState','giftApiVerifyState'),('cartToCartState','smsApiVerifyState')]:
            pos=next(i for i,row in enumerate(keyboard) if row[0].get('callback_data')=='changeGateWays'+manual)
            assert keyboard[pos+1][0]=={'text':off_label,'callback_data':'changeGateWays'+api}
        assert 'cartToCartAutoAcceptState' not in str(keyboard)
        manual=call(kind='manual_ui')['events'][0]
        assert 'تصویر' in manual[1] and 'تصویر' in manual[2],manual
        assert catalog_message('telegram.markup.receipt_and_cancel.button.ae15b282fd').strip() in json.loads(manual[3])['inline_keyboard'][0][0]['text']
        assert catalog_message('telegram.markup.receipt_and_cancel.button.063f65fc8d') in json.loads(manual[4])['inline_keyboard'][0][0]['text']
        assert 'ارسال کد' not in str(manual)
        checks.append('off_existing_manual_bank_and_gift_photo_prompts_and_buttons_preserved')
        before=states()
        toggle('smsApiVerifyState')
        assert states()==before
        checks.append('absent_modes_off_adjacent_rows_incomplete_activation_denied')

        # Actual private field edits; secret is encrypted, never rendered or in step.
        editor('smsApiUrl','https://example.com/wp-json/ach-pay-manager/v1')
        secret_saved=editor('smsApiToken',TOKEN)
        assert TOKEN not in json.dumps(values()) and TOKEN not in str(secret_saved)
        assert TOKEN not in keys.step(w,env)
        assert not any(x[0]=='delete' for x in secret_saved['events'])
        assert 'smsApiHorizonHours' not in values()
        assert 'smsApiHorizonHours' not in str(call(kind='menu_callback',data='changePaymentKeysApiSms'))
        before=states()
        toggle('smsApiVerifyState');assert states()['smsApiVerifyState']=='on'
        toggle('smsApiVerifyState');assert states()['smsApiVerifyState']=='off'
        assert {k:v for k,v in states().items() if k!='smsApiVerifyState'}==before
        checks.append('encrypted_token_common_policy_guarded_enable_disable_preserves_other_flags')

        # Optional filters/time settings remain unset; no new activation prerequisite.
        assert all(not values().get(k) for k in ('smsApiProvider','smsApiSender','smsApiMobileSource',
            'smsApiRuleId','smsApiBankKey','smsApiTimezone','smsApiCalendar'))
        editor('giftApiUrl','https://example.com/wp-json/ach-gcw/v2')
        editor('giftApiKeyId','synthetic-gift-client')
        gift_saved=editor('giftApiSecret',SECRET)
        assert SECRET not in json.dumps(values()) and SECRET not in str(gift_saved)
        before=states();toggle('giftApiVerifyState');assert states()==before
        unknown=call(data='changePaymentKeysgiftApiAmountField')
        assert any(x[0]=='deny' for x in unknown['events'])
        editor('giftApiAmountUnit','toman')
        toggle('giftApiVerifyState');assert states()['giftApiVerifyState']=='on'
        assert not values().get('giftApiGameKey') and not values().get('giftApiValueId')
        checks.append('gift_canonical_amount_only_explicit_unit_required_optional_scope_unset')

        # Menus and confirmations have status labels, no raw authentication values.
        for data in ('changePaymentKeysApiSms','changePaymentKeysApiSmsAdvanced',
                     'changePaymentKeysApiGift','changePaymentKeysApiGiftAdvanced'):
            view=call(kind='menu_callback',data=data)
            assert any(x[0]=='edit' for x in view['events']),view
            assert TOKEN not in str(view) and SECRET not in str(view)
            for event in view['events']:
                if event[0]=='edit':
                    markup=json.loads(event[2])
                    for row in markup['inline_keyboard']:
                        for button in row:
                            assert len(button.get('callback_data','').encode())<=64
        checks.append('actual_private_pages_mask_secrets_and_bound_callbacks')

        # Cancellation preserves value and incoming administrator history.
        old=values()['smsApiToken']
        editor('smsApiToken')
        canceled=call(kind='message',text=CANCEL_COPY)
        assert values()['smsApiToken']==old and keys.step(w,env)=='none'
        assert not any(x[0]=='delete' for x in canceled['events'])
        assert any('تنظیمات اتصال پیامک بانکی' in str(x) for x in canceled['events'])
        checks.append('cancel_one_action_returns_to_api_page_without_deleting_admin_input')

        # Validation and clear use the real evidence normalizer.
        for field,value in [('smsApiRuleId','0'),('smsApiRuleId','1.5'),
                            ('giftApiAmountUnit','USD'),('giftApiValueId','0'),
                            ('smsApiUrl','http://example.com/wp-json/ach-pay-manager/v1')]:
            old=values().get(field)
            editor(field)
            result=call(kind='message',text=value)
            no_save(result);assert values().get(field)==old
            call(kind='message',text=CANCEL_COPY)
        editor('smsApiUrl','/clear')
        assert values()['smsApiUrl']==''
        before=states();toggle('smsApiVerifyState');assert states()==before
        editor('smsApiUrl','https://example.com/wp-json/ach-pay-manager/v1')
        checks.append('real_normalizer_rejects_bad_money_rule_id_urls_clear_blocks_enable')

        # Source/frame forgery, revoked role, lower tiers and malformed page names.
        for role in ('operator','support'):
            keys.sql(w,env,"UPDATE setting SET value='"+role+"' WHERE type='ADMIN_ROLE_9002'")
            before=values();step_before=keys.step(w,env)
            result=call(data='changePaymentKeyssmsApiToken',cached_admin=1)
            assert values()==before and keys.step(w,env)==step_before
            assert any(x[0]=='deny' for x in result['events'])
            page=call(kind='menu_callback',data='changePaymentKeysApiSms')
            assert not any(x[0]=='edit' for x in page['events'])
        keys.sql(w,env,"UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9002'")
        editor('smsApiToken')
        keys.sql(w,env,'UPDATE users SET isAdmin=0 WHERE userid=9002')
        old=values();no_save(call(kind='message',text='ATTACKER_TOKEN',cached_admin=1));assert values()==old
        keys.sql(w,env,"UPDATE users SET isAdmin=1,step='none' WHERE userid=9002")
        for invalid in ('token','group','sender','message'):
            old=values()
            result=call(data='changePaymentKeyssmsApiToken',invalid=invalid)
            assert values()==old and any(x[0]=='deny' for x in result['events']),result
        malformed=call(data='changePaymentKeysApiSmsAdvancedJunk')
        assert any(x[0]=='deny' for x in malformed['events'])
        checks.append('current_manager_authority_required_revocation_forged_frames_malformed_denied')

        # A second editor invalidates the older baseline, including same-value ABA.
        editor('smsApiRuleId',actor=9002)
        editor('smsApiRuleId','72',actor=9003)
        old=values()
        no_save(call(kind='message',text='24',actor=9002))
        assert values()==old and values()['smsApiRuleId']=='72'
        call(kind='message',text=CANCEL_COPY,actor=9002)
        opened=editor('smsApiRuleId')
        replay_seq=seq[0]
        no_save(call(kind='message',text='24',update_id=replay_seq))
        assert values()['smsApiRuleId']=='72'
        call(kind='message',text=CANCEL_COPY)
        checks.append('field_revision_conflict_and_replayed_message_cannot_overwrite')

        # Clearing protected settings does not retain plaintext or make a valid profile.
        editor('smsApiToken','/clear')
        assert values()['smsApiToken']==''
        view=call(kind='menu_callback',data='changePaymentKeysApiSms')
        assert any(button['text']==catalog_message('payment_settings.api.unset')
            for event in view['events'] if event[0]=='edit'
            for row in json.loads(event[2])['inline_keyboard'] for button in row),view
        assert TOKEN not in str(view)
        assert keys.sql(w,env,'SELECT COUNT(*) FROM pays')=='0'
        checks.append('clear_secret_unsets_status_no_payment_rows_or_external_effects')
        # A stored credential must be decryptable, not merely present.
        doc=values();doc['smsApiToken']='MALFORMED_PLAINTEXT_CREDENTIAL'
        keys.store(w,env,doc)
        view=call(kind='menu_callback',data='changePaymentKeysApiSms')
        assert 'MALFORMED_PLAINTEXT_CREDENTIAL' not in str(view)
        assert any(button['text']=='نامعتبر'
            for event in view['events'] if event[0]=='edit'
            for row in json.loads(event[2])['inline_keyboard'] for button in row)
        before=states();toggle('smsApiVerifyState');assert states()==before
        editor('smsApiToken',TOKEN,actor=9001)
        toggle('smsApiVerifyState',actor=9001)
        assert states()['smsApiVerifyState']=='on'
        current=states();old_source=seq[0]
        toggle('smsApiVerifyState',actor=9001,update_id=old_source)
        assert states()==current
        malformed=call(kind='menu_callback',data='changeGateWayssmsApiNotState')
        assert states()==current and any(x[0]=='deny' for x in malformed['events'])
        checks.append('malformed_stored_secret_invalid_owner_allowed_duplicate_toggle_unknown_flag_denied')

        # Installed upgrade: retiring a setting must not invalidate the
        # entire editor's history. Exercise every actual current callback
        # (including non-API public fields) against an existing watermark.
        retired={'smsApiHorizonHours':'12','usdtAgentRateToman':'200000',
                 'manualUsdtWallet':'historical-unscoped','tronwallet':'historical-tron'}
        original=values() | retired | {'unclassifiedFixture':'preserve'}
        keys.store(w,env,original)
        history=keys.marker(w,env)
        past={'smsApiHorizonHours':history['last_update_id']-3,
              'usdtAgentRateToman':history['last_update_id']-2,
              'previouslyEditableFixture':history['last_update_id']-1}
        history['field_versions'].update(past)
        def install_marker(doc):
            raw=json.dumps(doc,separators=(',',':')).encode().hex()
            keys.sql(w,env,"UPDATE setting SET value=UNHEX('"+raw+"') WHERE type='ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE'")
        install_marker(history)
        for field in retired:
            result=call(data='changePaymentKeys'+field)
            assert any(x[0]=='deny' for x in result['events']),result
            assert values()==original and keys.marker(w,env)==history
        sample={
            'nowpayment':'synthetic-now','nextpay':'synthetic-next','zarinpal':'synthetic-zarin',
            'bankAccount':'synthetic-bank','holderName':'Fixture holder',
            'giftCardUrl':'https://example.com/gifts',
            'manualUsdtWalletBEP20':'0x'+'a'*40,'manualUsdtWalletERC20':'0x'+'b'*40,
            'manualUsdtWalletTRC20':'TNPeeaaFB7K9cmo4uQpcU32zGK8G1NYqeL',
            'manualTrxWallet':'TJRabPrwbZy45sbavfcjinPJC18kjpRTv8',
            'manualUsdtRateToman':'270000','manualTrxRateToman':'35000','inviteReward':'1200',
            'smsApiUrl':'https://example.com/wp-json/ach-pay-manager/v1',
            'smsApiToken':TOKEN,'smsApiProvider':'BANK','smsApiSender':'fixture-sender',
            'smsApiMobileSource':'fixture-phone','smsApiRuleId':'12','smsApiBankKey':'fixture-bank',
            'smsApiTimezone':'Asia/Tehran','smsApiCalendar':'gregorian',
            'giftApiUrl':'https://example.com/wp-json/ach-gcw/v2','giftApiKeyId':'fixture-client',
            'giftApiSecret':SECRET,'giftApiAmountUnit':'toman',
            'giftApiGameKey':'fixture-game','giftApiValueId':'11',
        }
        active=json.loads(subprocess.check_output(['php','-r',
            'require "src/Finance/PaymentKeyAdmin.php";echo json_encode(achbotPaymentKeyAdminFields());'],
            cwd=ROOT,text=True))
        assert set(sample)==set(active)
        for field,value in sample.items():
            before=values();prior=keys.marker(w,env)
            editor(field)
            opened_marker=keys.marker(w,env)
            assert opened_marker['field_versions']==prior['field_versions']
            assert opened_marker['last_update_id']>prior['last_update_id']
            assert values()==before
            canceled=call(kind='message',text=CANCEL_COPY)
            assert values()==before and keys.step(w,env)=='none',canceled
            assert keys.marker(w,env)['field_versions']==prior['field_versions']
            saved=editor(field,value)
            after=values();latest=keys.marker(w,env)
            assert keys.step(w,env)=='none' and field in after,saved
            if field in ('smsApiToken','giftApiSecret'):
                assert after[field].startswith('achpe1:') and value not in str(saved)
            else: assert after[field]==value,(field,saved)
            assert {k:v for k,v in after.items() if k!=field}=={k:v for k,v in before.items() if k!=field}
            assert latest['field_versions']==(prior['field_versions'] | {field:latest['last_update_id']})
        assert all(keys.marker(w,env)['field_versions'][k]==v for k,v in past.items())
        assert all(values()[k]==v for k,v in retired.items())
        checks.append('historical_revisions_all_current_fields_start_cancel_save_preserve_peers')

        # Actual ABA and stale source protections remain intact with retired
        # history present; the old callback never becomes executable.
        editor('manualTrxRateToman',actor=9002)
        stale_step=keys.step(w,env,9002)
        editor('manualTrxRateToman','36000',actor=9003)
        editor('manualTrxRateToman','35000',actor=9003)
        before=values();prior=keys.marker(w,env)
        no_save(call(kind='message',text='37000',actor=9002))
        assert values()==before and keys.marker(w,env)==prior and keys.step(w,env,9002)==stale_step
        call(kind='message',text=CANCEL_COPY,actor=9002)
        prior=keys.marker(w,env)
        result=call(data='changePaymentKeysbankAccount',update_id=prior['last_update_id'])
        assert any(x[0]=='deny' for x in result['events'])
        assert keys.marker(w,env)==prior and values()==before and keys.step(w,env)=='none'
        checks.append('historical_revisions_preserve_aba_and_authenticated_source_watermark')

        # A bad revision document must never erase an active field baseline.
        before=values();prior=keys.marker(w,env)
        for malformed in (None,False,'bad',[1],{'0':1},{'':1},
                          {'manualTrxRateToman':0},{'manualTrxRateToman':'1'},
                          {'retiredFixture':False}):
            bad=prior | {'field_versions':malformed}
            install_marker(bad)
            result=call(data='changePaymentKeysbankAccount')
            assert any(x[0]=='deny' for x in result['events']),result
            assert values()==before and keys.marker(w,env)==bad and keys.step(w,env)=='none'
        install_marker(prior)
        keys.sql(w,env,"INSERT INTO setting(type,value) VALUES ('ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE','{}')")
        result=call(data='changePaymentKeysbankAccount')
        assert any(x[0]=='deny' for x in result['events']) and values()==before and keys.step(w,env)=='none'
        keys.sql(w,env,"DELETE FROM setting WHERE type='ACHBOT_ADMIN_PAYMENT_KEYS_SOURCE' AND value='{}'")
        assert keys.marker(w,env)==prior
        # Existing valid old markers without field_versions remain valid.
        historical=prior.copy();historical.pop('field_versions')
        install_marker(historical)
        editor('bankAccount');call(kind='message',text=CANCEL_COPY)
        assert values()==before and keys.step(w,env)=='none'
        assert keys.sql(w,env,'SELECT COUNT(*) FROM pays')=='0'
        checks.append('malformed_or_duplicate_revisions_denied_missing_legacy_map_supported')
        # The current editor must preserve the complete document, wizard and
        # source watermark on invalid destinations and actual SQL failure.
        def financial_state():
            return keys.sql(w,env,'SELECT * FROM pays ORDER BY id; SELECT userid,wallet FROM users ORDER BY id; SELECT * FROM wallet_entries ORDER BY id')
        money=financial_state()
        for field, replacement in (
            ('manualUsdtWalletBEP20','0x'+'12'*20),
            ('manualUsdtWalletERC20','0x'+'34'*20),
            ('manualUsdtWalletTRC20','TJRabPrwbZy45sbavfcjinPJC18kjpRTv8'),
            ('manualTrxWallet','TNPeeaaFB7K9cmo4uQpcU32zGK8G1NYqeL')):
            editor(field)
            previous=values(); revision=keys.marker(w,env); pending=keys.step(w,env)
            invalids=['invalid-chain-address']
            if field in ('manualUsdtWalletTRC20','manualTrxWallet'):
                original=previous[field]
                invalids.append(original[:-1]+('1' if original[-1]!='1' else '2'))
            for invalid in invalids:
                result=call(kind='message',text=invalid)
                no_save(result)
                assert any(x[0]=='send' and x[1]==CHAIN_HINT for x in result['events']),result
                assert values()==previous and keys.marker(w,env)==revision and keys.step(w,env)==pending
                assert financial_state()==money
            saved=call(kind='message',text=replacement)
            assert any(x[0]=='send' and x[1]==SAVED_COPY for x in saved['events']),saved
            assert values()==(previous | {field:replacement}) and keys.step(w,env)=='none'
            editor(field)
            cleared=call(kind='message',text='/clear')
            assert values()==(previous | {field:''}) and keys.step(w,env)=='none',cleared
            assert any(x[0]=='send' and x[1]==SAVED_COPY for x in cleared['events'])
            assert financial_state()==money
            checks.append('chain_destination_validation_and_clear_'+field)

        editor('bankAccount')
        previous=values(); revision=keys.marker(w,env); pending=keys.step(w,env)
        keys.sql(w,env,"CREATE TRIGGER fixture_payment_write_failure BEFORE UPDATE ON setting FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='fixture payment write abort'")
        try:
            failed=call(kind='message',text='fixture-new-bank')
            no_save(failed)
            assert values()==previous and keys.marker(w,env)==revision and keys.step(w,env)==pending
            assert financial_state()==money
        finally:
            keys.sql(w,env,'DROP TRIGGER fixture_payment_write_failure')
        checks.append('payment_document_sql_failure_atomic_rollback')
        saved=call(kind='message',text='fixture-new-bank')
        assert values()==(previous | {'bankAccount':'fixture-new-bank'}) and keys.step(w,env)=='none'
        assert any(x[0]=='send' and x[1]==SAVED_COPY for x in saved['events'])
        assert financial_state()==money
        checks.append('payment_document_authentic_retry_after_rollback')

        for isolation in ('READ-COMMITTED','REPEATABLE-READ'):
            previous=values()
            editor('bankAccount',actor=9002,isolation=isolation)
            editor('holderName',actor=9003,isolation=isolation)
            first=call(kind='message',actor=9003,text='Fixture '+isolation,isolation=isolation)
            second=call(kind='message',actor=9002,text='bank-'+isolation,isolation=isolation)
            assert all(any(x[0]=='send' and x[1]==SAVED_COPY for x in r['events']) for r in (first,second))
            assert values()==(previous | {'bankAccount':'bank-'+isolation,'holderName':'Fixture '+isolation})
            assert keys.step(w,env,9002)==keys.step(w,env,9003)=='none'
            assert financial_state()==money
            checks.append('independent_payment_fields_'+isolation.lower())


    report={'status':'PASS','checks':checks,'scenarios':checks,'cases':len(checks),'evidence_module':str(evidence),
            'evidence_sha256':evidence_sha256}
    if args.report: args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__': main()
