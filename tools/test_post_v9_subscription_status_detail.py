#!/usr/bin/env python3
"""Current-source customer/admin subscription labels with real PHP + disposable SQL.

Uses the real catalogs and the current AccountDetails functions, not synthetic
status buttons. Local stub remote observations; no provider/Telegram writes.
"""
from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import subprocess

from catalog_fixture import message
import database_fixture as owned
import subscription_status_fixture as existing
import database_fixture as native
import database_fixture as purchase

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    checks: list[str] = []
    with owned.owned_database() as (work, env):
        purchase.init(work, env, "http://127.0.0.1:9")
        db = purchase.SIDE[1]
        script = work / "subscription-status-current.php"
        script.write_text(existing.PHP)
        source = (ROOT / "src/Panel/ProviderRuntime.php").read_bytes()
        start = source.index(b"function achbotWholeServiceUnits(")
        end = source.index(b"function achbotPinnedAddonUnits(", start)
        (work / "actual-service-unit-helpers.php").write_bytes(
            b"<?php\n" + source[start:end])

        def sql(query: str) -> str:
            return native.sql(work, env, query, db)

        sql("INSERT INTO orders_list("
            "id,userid,token,transid,fileid,server_id,remark,"
            "uuid,expire_date,link,amount,status,date)"
            " VALUES(91,1001,'fixture','','7',2,'fixture_user',"
            "'fixture',1900000000,'[]',100,1,'1700000000')")
        category = "دسته QA & A"
        plan = "پلن QA <Mixed> " + "الف" * 40
        sql(f"UPDATE server_categories SET title='{category}' WHERE id=1")
        sql(f"UPDATE server_plans SET title='{plan}' WHERE id=7")
        original = sql("SELECT * FROM orders_list WHERE id=91")
        expected = {"active": message("legacy_buttons.active"), "disabled": message("legacy_buttons.deactive")}
        for provider in ("pasarguard",):
            sql("UPDATE server_config SET type='" + provider + "' WHERE id=2")
            for status, label in expected.items():
                remote = {
                    "username": "fixture_user", "status": status,
                    "expire": 1800000000, "data_limit": 2147483648,
                    "used_traffic": 1073741824,
                }
                for audience, actor in (("view", 1001), ("admin", 9001)):
                    before = sql("SELECT * FROM orders_list WHERE id=91")
                    request = json.dumps({
                        "op": audience, "actor": actor, "remote": remote})
                    result = subprocess.run(
                        ["php", "-d", "display_errors=stderr", "-d", "log_errors=1",
                         str(script), str(ROOT), str(work / "mysql.sock"), db,
                         request],
                        capture_output=True, text=True, timeout=25, check=False)
                    if result.returncode or result.stderr:
                        raise AssertionError(
                            (provider, status, audience, result.returncode,
                             result.stderr[-1200:], result.stdout[-600:]))
                    response = json.loads(result.stdout)["out"]
                    if label not in response["msg"]:
                        raise AssertionError("status_label_changed:" +
                                             provider + ":" + status + ":" + audience)
                    if before != sql("SELECT * FROM orders_list WHERE id=91"):
                        raise AssertionError("status_detail_modified_order")
                    checks.append(provider + ":" + status + ":" + audience)
        if original != sql("SELECT * FROM orders_list WHERE id=91"):
            raise AssertionError("subscription_detail_changed_order")
        # Existing consent remains withdrawable when Native observation is
        # unknown or the global offer is off. Preserve the staff canonical
        # ID versus the customer's original passed ID, and exact row order.
        observations=[]
        for local_status, consent, offer, remote_status in (
            (1,'on','off','active'),(1,'on','off','unknown'),
            (1,'off','off','active'),(0,'on','on','active'),
            (1,'off','on','active'),(1,'off','on','unknown'),
        ):
            sql(f"UPDATE orders_list SET status={local_status},autoRenew='{consent}' WHERE id=91")
            before=sql("SELECT * FROM orders_list WHERE id=91")
            for audience,actor in (("view",1001),("admin",9001),("admin",9002)):
                remote=dict(username='fixture_user',status=remote_status,expire=1800000000,
                            data_limit=2147483648,used_traffic=1073741824)
                spec=dict(op=audience,actor=actor,remote=remote,order_id='00091',renew_auto_state=offer)
                result=subprocess.run(
                    ["php","-d","display_errors=stderr","-d","log_errors=1",str(script),str(ROOT),
                     str(work/"mysql.sock"),db,json.dumps(spec)],
                    capture_output=True,text=True,timeout=25,check=False)
                assert result.returncode==0 and not result.stderr,(spec,result.stderr,result.stdout)
                response=json.loads(result.stdout)
                rows=json.loads(response['out']['keyboard'])['inline_keyboard']
                body=response['out']['msg']
                labels=['plan_name','buy_date','expire_date','volume_left'] if audience=='admin' else ['plan_name']
                for label in labels:
                    assert '<b>'+escape(message('legacy_buttons.'+label))+'</b>' in body,(spec,label,body)
                assert message('purchase.catalogue.context_category',category=escape(category)) in body,(spec,body)
                assert escape(plan) in body,(spec,body)
                assert escape(category+' '+plan) not in body,(spec,body)
                assert '<b>سرویس:</b>' in body,(spec,body)
                assert ('changePlan_' in str(rows)) == (message('subscription.presentation.config_message.text.359fef2e2b') in body),(spec,body,rows)
                if audience=='admin':
                    assert not any(button['callback_data']=='wizwizch' for row in rows for button in row),(spec,rows)
                else:
                    assert len(rows[0])==len(rows[1])==2 and all(b['callback_data']=='wizwizch' for row in rows[:2] for b in row),(spec,rows)
                    assert rows[0][1]['text']==message('subscription.account_details.remaining_time'),(spec,rows)
                    assert rows[1][1]['text']==message('legacy_buttons.volume_left'),(spec,rows)
                if audience=='admin':
                    assert "1001" in body and "Fixture" in body,(spec,body)
                else:
                    assert escape(message('labels.customer_name')) not in body,(spec,body)
                if remote_status=='active':
                    assert message('subscription.account_details.remaining_traffic',remaining_gib=1) in (body if audience=='admin' else rows[1][0]['text']),(spec,body,rows)
                # A destructive action has a dedicated row, never paired with
                # a state switch or another routine operation.
                for row in rows:
                    if any(button['callback_data'].startswith(('delUserConfig','deleteMyConfig')) for button in row):
                        assert len(row)==1,(spec,row)
                consent_rows=[(index,row) for index,row in enumerate(rows) if any(
                    b['callback_data'].lower().startswith(('toggleautorenew','admintoggleautorenew')) for b in row)]
                if local_status==1 and consent=='on':
                    callback='adminToggleAutoRenew91' if audience=='admin' else 'toggleAutoRenew00091'
                    assert consent_rows==[((1 if audience=='admin' else 2),
                        [{'text':message('subscription.account_details.get_user_order_detail_keys.text.ed76444585'),
                          'callback_data':callback}])],(spec,consent_rows)
                elif local_status==0 or offer=='off' or remote_status=='unknown':
                    assert not consent_rows,(spec,consent_rows)
                assert before==sql("SELECT * FROM orders_list WHERE id=91")
                observations.append([spec,response])
                checks.append(f"consent:{local_status}:{consent}:{offer}:{remote_status}:{audience}:{actor}")
        wire_sha256=hashlib.sha256(json.dumps(observations,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    result = {
        "complete": True, "status": "PASS", "checks": checks, "cases": len(checks),
        "actual_catalog": True, "real_php_account_details": True,
        "disposable_sql": True, "network_calls": 0,
        "consent_wire_sha256": wire_sha256,
    }
    if args.report:
        args.report.write_text(json.dumps(result, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
