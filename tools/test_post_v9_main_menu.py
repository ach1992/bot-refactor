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
class Result {
    public int $num_rows;
    private int $index=0;
    public function __construct(private array $rows){$this->num_rows=count($rows);}
    public function fetch_assoc(){return $this->rows[$this->index++]??null;}
}
class Statement {
    public function __construct(private bool $banner=false){}
    public function execute():bool {return true;}
    public function get_result():Result {
        global $spec;
        if ($this->banner) return new Result(!empty($spec['no_referral'])?[]:[["value"=>json_encode(["type"=>"text","text"=>"fixture LINK"])]]);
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
        if ($sql==="SELECT value FROM setting WHERE type='INVITE_BANNER_TEXT'") return new Statement(true);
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
echo json_encode(array_values(array_filter($rows)),JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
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
    partner = [{"url": "https://t.me/fixture_partners", "text": message("admin_settings.config.get_main_keys.button.b7d6aa7173")}]
    stock = [legacy("availableServers2", "individual_existence")]
    custom = [
        [{"text":"سؤال متداول","callback_data":"showMainButtonAns7"},
         {"text":"پیگیری سفارش","callback_data":"showMainButtonAns8"}],
        [{"text":"راهنمای پرداخت","callback_data":"showMainButtonAns9"}],
    ]
    customer = [agency, [charge,buy], account, referral]
    agent = [agency_settings,[charge],bulk,agent_account,referral]
    staff = [agency,[charge,buy],account,[add,search],manage]
    cases = [
        ("ordinary", {}, customer+[help_row]),
        ("no_referral", {"no_referral":True}, customer[:3]+[referral[1:],help_row]),
        ("customer_support", {"state":{"supportButtonState":"on"}}, customer+[[button("supportSection","instance_content.support_button")],help_row]),
        ("agent_support", {"agent":True,"state":{"supportButtonState":"on"}}, agent+[[button("supportSection","instance_content.support_button")],help_row]),
        ("staff_support_hidden", {"admin":True,"state":{"supportButtonState":"on"}}, staff+[help_row]),
        ("eligible_trial", {"trial_on":True,"trial_eligible":True}, customer[:2]+[trial]+customer[2:]+[help_row]),
        ("used_trial", {"trial_on":True}, customer+[help_row]),
        ("agent", {"agent":True}, agent+[help_row]),
        ("agent_trial", {"agent":True,"trial_on":True,"trial_eligible":True}, agent[:3]+[trial]+agent[3:]+[help_row]),
        ("owner", {"admin":True,"trial_on":True}, staff[:2]+[trial]+staff[2:]+[help_row]),
        ("staff_sales_closed", {"secondary_admin":True,"sales_off":True}, [agency,[charge],account,[add,search],manage,help_row]),
        ("staff_agent_sales_closed", {"secondary_admin":True,"agent":True,"sales_off":True}, [agency_settings,[charge],agent_account,[add,search],manage,help_row]),
        ("owner_sales_closed", {"admin":True,"sales_off":True}, staff+[help_row]),
        ("owner_nonagent", {"admin":True,"agent_status":-1}, staff[1:]+[help_row]),
        ("customer_sales_closed", {"sales_off":True}, [agency,[charge],account,referral,help_row]),
        ("customer_search", {"search_on":True,"extra":True,"custom_buttons":3}, customer+[[add],partner]+custom+[help_row]),
        ("agent_without_import", {"agent":True,"extra":True,"custom_buttons":0}, agent+[partner,help_row]),
        ("stock", {"state":{"individualExistence":"on","sharedExistence":"on"}}, customer+[stock,help_row]),
        ("no_agency_help", {"state":{"agencyState":"off","helpChannel":""}}, customer[1:]),
    ]
    with tempfile.TemporaryDirectory(prefix="achbot-main-menu-") as temp:
        driver = Path(temp)/"menu.php"
        driver.write_text(PHP)
        for name, spec, expected in cases:
            proc = subprocess.run(["php",str(driver),str(root),json.dumps(spec)],
                                  capture_output=True,text=True,timeout=10)
            assert proc.returncode == 0, (name,proc.stderr)
            assert json.loads(proc.stdout) == expected, (name,json.loads(proc.stdout),expected)
    return {"complete":True,"status":"PASS","cases":len(cases),"network_calls":0}


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
