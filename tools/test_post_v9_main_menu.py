#!/usr/bin/env python3
"""Current main-menu roles, feature gates, callback identities and grouping."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
from catalog_fixture import message

ROOT = Path(__file__).resolve().parents[1]

PHP = r'''<?php
error_reporting(E_ALL);
set_error_handler(static function($level,$message) { throw new ErrorException($message,0,$level); });
$root=$argv[1];
$spec=json_decode($argv[2],true,512,JSON_THROW_ON_ERROR);
require_once $root.'/src/Presentation/Text.php';
require_once $root.'/src/Purchase/AgentPricing.php';
require_once $root.'/messages/loader.php';
$admin=9001;
$from_id=!empty($spec['admin'])?9001:2002;
$userInfo=['is_agent'=>array_key_exists('agent_status',$spec)?(int)$spec['agent_status']:(empty($spec['agent'])?0:1),
           'isAdmin'=>!empty($spec['admin'])||!empty($spec['secondary_admin']),
           'freetrial'=>!empty($spec['trial_eligible'])?'not_used':'used'];
$botState=['agencyState'=>'on','sellState'=>!empty($spec['sales_off'])?'off':'on',
           'testAccount'=>!empty($spec['trial_on'])?'on':'off',
           'sharedExistence'=>'off','individualExistence'=>'off',
           'searchState'=>!empty($spec['search_on'])?'on':'off','supportID'=>'',
           'cooperationUrl'=>!empty($spec['extra'])?'@fixture_partners':'',
           'helpChannel'=>'@fixture_help'];
$botState=array_replace($botState,$spec['state']??[]);
if (!empty($spec['legacy_contact'])) unset($botState['cooperationUrl']);
class Result {
    public int $num_rows;
    private int $index=0;
    public function __construct(private array $rows){$this->num_rows=count($rows);}
    public function fetch_assoc(){return $this->rows[$this->index++]??null;}
}
class Statement {
    public function __construct(private string $kind='custom'){}
    public function execute():bool {return true;}
    public function get_result():Result {
        global $spec;
        if ($this->kind==='banner') return new Result(!empty($spec['no_referral'])?[]:[["value"=>json_encode(["type"=>"text","text"=>"fixture LINK"])]]);
        if ($this->kind==='apps') return new Result(!empty($spec['no_apps'])?[]:[['link'=>'https://fixture.invalid/app','title'=>'Fixture app']]);
        $buttons=[
            ['id'=>7,'type'=>'MAIN_BUTTONSسؤال متداول'],
            ['id'=>8,'type'=>'MAIN_BUTTONSپیگیری سفارش'],
            ['id'=>9,'type'=>'MAIN_BUTTONSراهنمای پرداخت'],
        ];
        $count=$spec['custom_buttons']??(!empty($spec['extra'])?1:0);
        if (!is_int($count) || $count<0 || $count>count($buttons))
            throw new RuntimeException('invalid_fixture_button_count');
        return new Result(array_slice($buttons,0,$count));
    }
    public function close():void {}
}
class DB {
    public function prepare($query):Statement {
        $sql=str_replace(chr(96),'',trim($query));
        if ($sql==="SELECT value FROM setting WHERE type='INVITE_BANNER_TEXT'") return new Statement('banner');
        if ($sql==="SELECT * FROM needed_sofwares WHERE status=1") return new Statement('apps');
        if ($sql!=="SELECT * FROM setting WHERE BINARY LEFT(type,12)=BINARY 'MAIN_BUTTONS' AND CHAR_LENGTH(type)>12")
            throw new RuntimeException('unexpected_custom_button_query');
        return new Statement();
    }
}
$connection=new DB();
require_once $root.'/src/Presentation/MainMenu.php';
require_once $root.'/tools/source_scan.php';
eval(achbotExtractFunction($root.'/config.php','getMainKeys'));
$rows=json_decode(getMainKeys(),true,512,JSON_THROW_ON_ERROR)['inline_keyboard'];
function editText($messageId,$body,$keys,$mode) {
    $GLOBALS['education']=['body'=>$body,'rows'=>json_decode($keys,true,512,JSON_THROW_ON_ERROR)['inline_keyboard'],'mode'=>$mode];
}
$education=null;
$data='reciveApplications';$message_id=100;$supportID=$botState['supportID']??'';
$source=file_get_contents($root.'/botRuntime.php');
$start=strpos($source,"if(\$data == 'reciveApplications')");
$end=strpos($source,'// Final ordinary-editor cancellation',$start);
if ($start===false || $end===false) throw new RuntimeException('fixture_education_source_missing');
eval(substr($source,$start,$end-$start));
echo json_encode(['home'=>$rows,'education'=>$education],JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
'''


def check(root: Path = ROOT) -> dict:
    def button(callback, key):
        return {"callback_data": callback, "text": message(key)}
    def legacy(callback, key):
        return button(callback, "legacy_buttons." + key)
    agency = [legacy("requestAgency", "request_agency")]
    agency_settings = [legacy("agencySettings", "agency_setting")]
    charge = legacy("increaseMyWallet", "sharj")
    buy = legacy("buySubscription", "buy_subscriptions")
    bulk = [legacy("agentOneBuy", "agent_one_buy"), legacy("agentMuchBuy", "agent_much_buy")]
    trial = [legacy("getTestAccount", "test_account")]
    account = [legacy("myInfo", "my_info"), legacy("mySubscriptions", "my_subscriptions")]
    agent_account = [legacy("myInfo", "my_info"), legacy("agentConfigsList", "my_subscriptions")]
    referral = [legacy("inviteFriends", "invite_friends"), legacy("reciveApplications", "application_links")]
    add = legacy("showUUIDLeft", "search_config")
    search = legacy("searchUsersConfig", "search_agent_config")
    manage = [button("managePanel", "admin_settings.config.get_main_keys.button.d9c51cced4")]
    help_row = [{"url": "https://t.me/fixture_help", "text": message("instance_content.help_button")}]
    education = [legacy("reciveApplications", "application_links")]
    ticket = [button("supportSection","instance_content.support_button")]
    legacy_contact = [{"url":"https://t.me/legacy_contact","text":message("admin_settings.config.get_main_keys.button.b7d6aa7173")}]
    partner = [{"url": "https://t.me/fixture_partners", "text": message("admin_settings.config.get_main_keys.button.b7d6aa7173")}]
    assert ticket[0]["text"]=="🎫 تیکت پشتیبانی"
    assert partner[0]["text"]==legacy_contact[0]["text"]=="💬 پشتیبانی مستقیم"
    stock = [legacy("availableServers2", "individual_existence")]
    custom = [
        [{"text":"سؤال متداول","callback_data":"showMainButtonAns7"},
         {"text":"پیگیری سفارش","callback_data":"showMainButtonAns8"}],
        [{"text":"راهنمای پرداخت","callback_data":"showMainButtonAns9"}],
    ]
    customer = [agency, [charge,buy], account, referral]
    agent = [agency_settings,[charge],bulk,agent_account,referral]
    staff = [agency,[charge,buy],account,[add,search],education,manage]
    cases = [
        ("ordinary", {}, customer),
        ("no_referral", {"no_referral":True}, customer[:3]+[referral[1:]]),
        ("customer_support", {"state":{"supportButtonState":"on"}}, customer+[ticket]),
        ("agent_support", {"agent":True,"state":{"supportButtonState":"on"}}, agent+[ticket]),
        ("staff_support_hidden", {"admin":True,"state":{"supportButtonState":"on"}}, staff),
        ("eligible_trial", {"trial_on":True,"trial_eligible":True}, customer[:2]+[trial]+customer[2:]),
        ("used_trial", {"trial_on":True}, customer),
        ("agent", {"agent":True}, agent),
        ("agent_trial", {"agent":True,"trial_on":True,"trial_eligible":True}, agent[:3]+[trial]+agent[3:]),
        ("owner", {"admin":True,"trial_on":True}, staff[:2]+[trial]+staff[2:]),
        ("staff_sales_closed", {"secondary_admin":True,"sales_off":True}, [agency,[charge],account,[add,search],education,manage]),
        ("staff_agent_sales_closed", {"secondary_admin":True,"agent":True,"sales_off":True}, [agency_settings,[charge],agent_account,[add,search],education,manage]),
        ("owner_sales_closed", {"admin":True,"sales_off":True}, staff),
        ("owner_nonagent", {"admin":True,"agent_status":-1}, staff[1:]),
        ("customer_sales_closed", {"sales_off":True}, [agency,[charge],account,referral]),
        ("customer_search", {"search_on":True,"extra":True,"custom_buttons":3}, customer+custom+[[add],partner]),
        ("agent_without_import", {"agent":True,"extra":True,"custom_buttons":0}, agent+[partner]),
        ("customer_stock_hidden", {"state":{"individualExistence":"on","sharedExistence":"on"}}, customer),
        ("agent_stock", {"agent":True,"state":{"individualExistence":"on"}}, agent+[stock]),
        ("agent_feature_off_stock_hidden", {"agent":True,"state":{"agencyState":"off","individualExistence":"on"}}, [[charge,buy],agent_account,referral]),
        ("pending_agency_stock_hidden", {"agent_status":2,"state":{"individualExistence":"on"}}, customer[1:]),
        ("rejected_agency_stock_hidden", {"agent_status":-1,"state":{"individualExistence":"on"}}, customer[1:]),
        ("direct_only", {"state":{"cooperationUrl":"@fixture_partners"}}, customer+[partner]),
        ("both_supports", {"state":{"supportButtonState":"on","cooperationUrl":"@fixture_partners"}}, customer+[ticket+partner]),
        ("agent_both_supports", {"agent":True,"state":{"supportButtonState":"on","cooperationUrl":"@fixture_partners"}}, agent+[ticket+partner]),
        ("legacy_contact_inherited", {"legacy_contact":True,"state":{"supportID":"@legacy_contact"}}, customer+[legacy_contact]),
        ("explicit_clear_keeps_legacy_contact_hidden", {"state":{"supportID":"@legacy_contact","cooperationUrl":""}}, customer),
        ("invalid_destination_keeps_legacy_contact_hidden", {"state":{"supportID":"@legacy_contact","cooperationUrl":"javascript:invalid"}}, customer),
        ("null_destination_keeps_legacy_contact_hidden", {"state":{"supportID":"@legacy_contact","cooperationUrl":None}}, customer),
        ("staff_no_help", {"secondary_admin":True,"state":{"helpChannel":""}}, staff[:4]+[manage]),
        ("staff_valid_help_with_no_apps", {"secondary_admin":True,"no_apps":True}, staff),
        ("invalid_help", {"state":{"helpChannel":"javascript:invalid"}}, customer),
        ("no_apps", {"no_apps":True}, customer),
        ("no_agency_help", {"state":{"agencyState":"off","helpChannel":""}}, customer[1:]),
    ]
    # All independent utility/support combinations, for both customer roles,
    # with and without custom buttons. Support must always be the last row,
    # with no row placeholders or changed action identities.
    from itertools import product
    for is_agent, has_stock, has_import, has_ticket, has_direct, has_custom in product((False, True), repeat=6):
        spec={"agent":is_agent,"search_on":has_import,"custom_buttons":3 if has_custom else 0,
              "state":{"individualExistence":"on" if has_stock else "off",
                       "supportButtonState":"on" if has_ticket else "off",
                       "cooperationUrl":"@fixture_partners" if has_direct else ""}}
        expected=list(agent if is_agent else customer)
        if has_custom: expected+=custom
        utilities=(stock if is_agent and has_stock else [])+([add] if has_import else [])
        support=(ticket if has_ticket else [])+(partner if has_direct else [])
        if utilities: expected.append(utilities)
        if support: expected.append(support)
        cases.append(("optional_bottom_"+''.join(str(int(x)) for x in
            (is_agent,has_stock,has_import,has_ticket,has_direct,has_custom)),spec,expected))
    cases.append(("staff_stock_and_custom_unchanged",
        {"secondary_admin":True,"custom_buttons":3,"state":{"individualExistence":"on","supportButtonState":"on","cooperationUrl":"@fixture_partners"}},
        staff[:3]+[stock, [add,search]]+custom+[education,manage]))
    with tempfile.TemporaryDirectory(prefix="achbot-main-menu-") as temp:
        driver = Path(temp)/"menu.php"
        driver.write_text(PHP)
        for name, spec, expected in cases:
            proc = subprocess.run(["php",str(driver),str(root),json.dumps(spec)],
                                  capture_output=True,text=True,timeout=10)
            assert proc.returncode == 0, (name,proc.stderr)
            result=json.loads(proc.stdout)
            assert result["home"] == expected, (name,result["home"],expected)
            assert all(result["home"]), (name,"empty rows")
            assert not any(b.get("url")=="https://t.me/fixture_help" for row in result["home"] for b in row),name
            app=[] if spec.get("no_apps") else [[{"text":"Fixture app","url":"https://fixture.invalid/app"}]]
            help_expected=help_row if spec.get("state",{}).get("helpChannel","@fixture_help")=="@fixture_help" else []
            expected_education=app+([help_expected] if help_expected else [])+[[legacy("mainMenu","back_to_main")]]
            assert result["education"]["rows"]==expected_education,(name,result["education"],expected_education)
            assert result["education"]["mode"]=="html"
    return {"complete":True,"status":"PASS","cases":len(cases),"network_calls":0}


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
