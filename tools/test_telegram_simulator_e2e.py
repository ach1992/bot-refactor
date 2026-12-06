#!/usr/bin/env python3
"""Optional stateful Telegram simulation against the real AChBot entrypoint.

Starts a fresh tgfake process and disposable canonical-schema MariaDB;
stages only tracked runtime files. No real Telegram/merchant/provider,
production configuration, customer database or external webhook.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request

import database_fixture as owned
import package_current
from telegram_e2e import View, load_steps

ROOT = Path(__file__).resolve().parents[1]
DB = owned.NAMES[1]
TOKEN = "7000000001:synthetic-test-only"
SECRET = "Synthetic_AChBot_Webhook_252"
OWNER = 9001
CUSTOMER = 1001


def require(condition, name):
    if not condition:
        raise AssertionError(name)


def request(url, payload=None, headers=None):
    req = urllib.request.Request(
        url, data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as result:
            return result.status, result.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def json_call(base, path, payload=None, *, ok=True):
    status, data = request(base + path, payload)
    result = json.loads(data)
    if ok and status != 200:
        raise AssertionError(f"simulator_http_{status}:{path.rsplit('/', 1)[-1]}")
    return result


def api(base, method, payload=None):
    result = json_call(base, "/bot" + TOKEN + "/" + method, payload)
    require(result.get("ok") is True, "bot_api_rejected_" + method)
    return result["result"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def server(command, cwd, env, port, log_path):
    with log_path.open("wb") as log:
        process = subprocess.Popen(command, cwd=cwd, env=env,
                                   stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 10
            while True:
                require(process.poll() is None, "owned_process_exited")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.2):
                        break
                except OSError:
                    require(time.monotonic() < deadline, "owned_listener_timeout")
                    time.sleep(.05)
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def private_config(runtime, base, web, *, sources=None, invalid=False):
    # All values here are test-owned literals or local port identities.
    values = (
        "<?php\n$botToken='" + TOKEN + "';\n"
        "$dbUserName='root';$dbPassword='';$dbName='" + DB + "';\n"
        "$botUrl='" + web + "/';$admin=" + str(OWNER) + ";\n"
        "$botUsername='tgfake_bot';$joinLink='';\n"
        "$telegramWebhookSecret='" + SECRET + "';\n"
        "$achbotTelegramTransport=['api_base_url'=>'" +
        ("invalid" if invalid else base) + "'" +
        (", 'webhook_source_cidrs'=>[" +
         ",".join("'" + item + "'" for item in sources) + "]"
         if sources is not None else "") + "];\n")
    file = runtime / "baseInfo.php"
    file.write_text(values)
    file.chmod(0o600)


def views(transcript):
    return {
        m["message_id"]: View(
            m["message_id"],
            html.unescape(re.sub(r"<[^>]*>", "", m.get("text") or m.get("caption") or "")),
            tuple(tuple((b["text"], "inline" if "callback_data" in b else "other",
                         b.get("callback_data")) for b in row)
                  for row in (m.get("keyboard") or []) if row),
        )
        for m in (transcript.get("messages") or [])
        if m.get("from") == "bot" and not m.get("deleted")
    }


def run_journey(base, actor, scenario, timeout):
    steps = load_steps(json.loads(scenario.read_text()))
    last = None
    matched = []
    path = "/sim/chat/" + str(actor)
    identity = {"user_id": actor, "chat_id": actor,
                "first_name": "Fixture", "username": "fixture_" + str(actor)}
    for n, step in enumerate(steps, 1):
        before = json_call(base, path, ok=False)
        old = views(before)
        floor = max((m["message_id"] for m in before.get("messages", [])), default=0)
        if last is not None:
            require(old.get(last.message_id) == last, f"{scenario.stem}:{n}:screen_changed")
        if step.action == "send":
            result = json_call(base, "/sim/message", {**identity, "text": step.value})
            floor = max(floor, result["message_id"])
        else:
            require(last is not None, "no_previous_message")
            buttons = [b for row in last.keys for b in row if b[0] == step.value]
            require(len(buttons) == 1 and buttons[0][1] == "inline",
                    f"{scenario.stem}:{n}:missing_or_ambiguous_inline_button")
            result = json_call(base, "/sim/callback", {
                **identity, "message_id": last.message_id, "label": step.value})
        require(isinstance(result.get("update_id"), int), "missing_update_id")
        deadline = time.monotonic() + timeout
        response = None
        kind = None
        while time.monotonic() < deadline:
            transcript = json_call(base, path)
            current = views(transcript)
            if step.mode == "callback":
                answers = [c for c in transcript.get("callbacks", [])
                           if c.get("id") == result.get("callback_query_id") and
                           isinstance(c.get("text"), str) and
                           all(term in c["text"] for term in step.text)]
                if answers:
                    response = last
                    kind = "callback"
            elif step.mode in ("edit", "either") and last is not None:
                edit = current.get(last.message_id)
                if edit is not None and edit != last and step.matches(edit):
                    response, kind = edit, "edit"
            if response is None and step.mode in ("new", "either"):
                for mid, view in sorted(current.items()):
                    if mid > floor and step.matches(view):
                        response, kind = view, "new"
                        break
            if response is not None and api(base, "getWebhookInfo")["pending_update_count"] == 0:
                if step.action == "click":
                    callbacks = [c for c in transcript.get("callbacks", [])
                                 if c.get("id") == result.get("callback_query_id")]
                    require(len(callbacks) == 1, f"{scenario.stem}:{n}:callback_answer_not_once")
                last = response
                matched.append({"step": n, "update_id": result["update_id"],
                                "message_id": last.message_id, "response": kind})
                break
            time.sleep(.1)
        else:
            raise AssertionError(f"{scenario.stem}:{n}:expected_response_missing; "
                                 f"last_buttons={list(current[max(current)].labels) if current else []}; "
                                 f"pending={api(base, 'getWebhookInfo')['pending_update_count']}")
    return matched


def exercise_transport_faults(base, sql, timeout):
    """Real webhook/HTTP faults only in the owned loopback simulator.

    An applied edit/answer with a lost response is distinct from a rejected
    request. Do not infer delivery from the PHP response or replay a write.
    """
    path = f"/sim/chat/{CUSTOMER}"
    identity = {"user_id": CUSTOMER, "chat_id": CUSTOMER,
                "first_name": "Fixture", "username": f"fixture_{CUSTOMER}"}
    baseline = sql("SELECT userid,wallet FROM users ORDER BY userid; "
                   "SELECT COUNT(*) FROM wallet_entries; SELECT COUNT(*) FROM pays; "
                   "SELECT COUNT(*) FROM orders_list; SELECT COUNT(*) FROM payment_transactions")
    checks = []

    def wait_for(predicate, label):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            result = predicate()
            if result and api(base, "getWebhookInfo")["pending_update_count"] == 0:
                return result
            time.sleep(.1)
        raise AssertionError(label)

    def home():
        before = views(json_call(base, path))
        sent = json_call(base, "/sim/message", {**identity, "text": "/start"})
        floor = max([sent["message_id"], *before])
        return wait_for(lambda: next((v for mid,v in views(json_call(base,path)).items()
                                     if mid > floor and "🔐 حساب کاربری" in v.labels
                                     and "🔄 مشاهده اشتراک‌ها" in v.labels), None),
                        "transport_fresh_home_missing")

    for name, method, fault, applied, alert in (
        ("edit_disconnect_before_apply", "editMessageText", {"disconnect": True}, False, False),
        ("edit_disconnect_after_apply", "editMessageText",
         {"disconnect": True, "after_apply": True}, True, False),
        ("edit_rate_limit_no_immediate_retry", "editMessageText",
         {"code": 429, "retry_after": 3}, False, False),
        ("fallback_answer_disconnect_before_apply", "answerCallbackQuery",
         {"disconnect": True}, False, False),
        ("fallback_answer_disconnect_after_apply", "answerCallbackQuery",
         {"disconnect": True, "after_apply": True}, True, False),
        ("explicit_alert_disconnect_after_apply", "answerCallbackQuery",
         {"disconnect": True, "after_apply": True}, True, True),
    ):
        original = home()
        calls = json_call(base, "/sim/outbox").get("calls", [])
        since = max((c["seq"] for c in calls), default=0)
        scheduled = json_call(base, "/sim/fault",
                              {"method": method, **fault, "times": 1})
        require(scheduled.get("ok") is True, name + ":fault_not_scheduled")
        click = json_call(base, "/sim/callback", {**identity,
                          "message_id": original.message_id,
                          "label": "🔄 مشاهده اشتراک‌ها" if alert else "🔐 حساب کاربری"})
        cbid = click["callback_query_id"]

        def completed():
            calls = json_call(base, f"/sim/outbox?since={since}").get("calls", [])
            answers = [c for c in calls if c["method"] == "answerCallbackQuery"
                       and c.get("params", {}).get("callback_query_id") == cbid]
            faults = [c for c in calls if c["method"] == method and c.get("fault")]
            return (calls, answers, faults) if answers and faults else None

        calls, answers, faults = wait_for(completed, name + ":outcome_missing")
        require(len(faults) == 1, name + ":fault_count")
        effected = faults[0]
        require(len([c for c in calls if c["method"] == method]) == 1,
                name + ":unexpected_transport_replay")
        if fault.get("disconnect"):
            require(effected["status"] == 0 and effected.get("response_sent") is False
                    and effected.get("applied") is applied, name + ":disconnect_semantics")
        else:
            require(effected["status"] == 429 and effected["response"]["parameters"]["retry_after"] == 3,
                    name + ":rate_limit_semantics")
        require(len(answers) == 1, name + ":duplicate_callback_answer")
        transcript = json_call(base, path)
        actual = views(transcript).get(original.message_id)
        require(actual is not None, name + ":original_screen_missing")
        if alert or (method == "editMessageText" and not applied):
            require(actual == original, name + ":unexpected_edit")
        else:
            require("اطلاعات حساب شما" in actual.text, name + ":edit_not_observed")
        observed = [c for c in transcript.get("callbacks", []) if c.get("id") == cbid]
        answer_applied = method != "answerCallbackQuery" or applied
        require(len(observed) == int(answer_applied), name + ":answer_observation")
        if alert:
            require("هیچ سفارشی ندارید" in observed[0].get("text", ""), name + ":explicit_alert_lost")
        require(sql("SELECT userid,wallet FROM users ORDER BY userid; "
                    "SELECT COUNT(*) FROM wallet_entries; SELECT COUNT(*) FROM pays; "
                    "SELECT COUNT(*) FROM orders_list; SELECT COUNT(*) FROM payment_transactions")
                == baseline, name + ":unrelated_financial_state_changed")
        checks.append("actual_webhook_" + name)
    # Recovery must be a fresh user action, not an automatic repeat of the
    # original callback with an unknown acknowledgement.
    home()
    checks.append("actual_webhook_fresh_home_after_transport_faults")
    return checks



def exercise_attention(base, sql, php_cmd, runtime, env, work, timeout):
    """Seed two admitted originals through the real financial owner, then
    drive actual staff decisions via secret-authenticated Telegram webhooks.
    The fixture setup is not a claim that customer checkout is qualified.
    """
    photo = work / "receipt.png"
    photo.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jG1sAAAAASUVORK5CYII="))
    sql("UPDATE setting SET value='{\"bankAccount\":\"fixture-bank\",\"holderName\":\"Fixture Holder\"}' WHERE type='PAYMENT_KEYS'")
    script = r"""require 'config.php';
require_once 'src/Finance/ManualReceipt.php';
require_once $argv[2];
require_once 'src/Finance/ReceiptNotices.php';
$r=\AchBot\Telegram\Transport\sendFileOnce($botToken,__DIR__,'sendPhoto',
    ['chat_id'=>9910,'photo'=>new CURLFile($argv[1],'image/png','receipt.png')]);
if (($r['ok']??false)!==true) throw new RuntimeException('fixture_photo_upload');
$file=$r['result']['photo'][0]['file_id'];
foreach (['approve','reject'] as $decision) {
    $hash='sim-attention-'.$decision;
    $q=achbotProviderStatement($connection,"INSERT INTO pays(hash_id,user_id,type,price,request_date,state)
      VALUES (?,1001,'INCREASE_WALLET',1000,UNIX_TIMESTAMP()-1,'pending')",'s',[$hash]);
    $pid=(int)$q->insert_id;$q->close();
    $issue=fixtureManualReceiptIssue($connection,$pid,1001,'bank_transfer',null);
    if ($issue['status']!=='issued') throw new RuntimeException('fixture_invoice');
    $pay=achbotProviderRow($connection,'SELECT * FROM pays WHERE id=?','i',[$pid]);
    if (!achbotManualAdmitReceipt($connection,$pay,'bank_transfer',1001,$file,
        'Fixture original receipt',inlineKeyboard([[['text'=>'approve','callback_data'=>achbotManualApprovalCallbackData($pay)]]])))
        throw new RuntimeException('fixture_admission');
}
"""
    proc = subprocess.run(php_cmd + ["-r", script, str(photo), str(ROOT / "tools/admitted_receipt_fixture.php")], env=env,
                          cwd=runtime, capture_output=True, timeout=20)
    require(proc.returncode == 0, "attention_fixture_admission:" + proc.stderr.decode(errors="replace")[-1800:])
    def wait_for(predicate, label):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = predicate()
            if value and api(base, "getWebhookInfo")["pending_update_count"] == 0:
                return value
            time.sleep(.1)
        raise AssertionError(label)
    def state(actor):
        return views(json_call(base, f"/sim/chat/{actor}"))
    def keys(view):
        return {b[2] for row in view.keys for b in row}
    def click(actor, mid, action):
        current = state(actor)[mid]
        labels = [b[0] for row in current.keys for b in row if b[2] == action]
        require(len(labels) == 1, "attention_missing_action:" + action)
        json_call(base, "/sim/callback", {"user_id":actor,"chat_id":actor,
                  "message_id":mid,"data":action})
    checks = []
    for decision in ("approve", "reject"):
        h = "sim-attention-" + decision
        pid = int(sql(f"SELECT id FROM pays WHERE hash_id='{h}'"))
        mids = {}
        for actor in (OWNER, 9002):
            entry = api(base, "sendMessage", {"chat_id":actor,"text":"Fixture attention entry",
                "reply_markup":{"inline_keyboard":[[{"text":"Review","callback_data":"attentionInbox"}]]}})
            mid = entry["message_id"]
            mids[actor] = mid
            click(actor, mid, "attentionInbox")
            wait_for(lambda: f"attentionCase_{pid}" in keys(state(actor)[mid]), "attention_inbox_missing")
            click(actor, mid, f"attentionCase_{pid}")
            wait_for(lambda: {"pa_"+h,"declineAction_"+h,f"attentionReceipt_{pid}"} <= keys(state(actor)[mid]),
                     "attention_review_missing")
        require(sql(f"SELECT COUNT(*) FROM payment_message_refs WHERE pay_row_id={pid} AND purpose='attention' AND retired_reason IS NULL") == "2",
                "attention_exact_registry")
        before = int(sql("SELECT wallet FROM users WHERE userid=1001"))
        ledger = int(sql("SELECT COUNT(*) FROM wallet_entries"))
        if decision == "approve":
            click(9002, mids[9002], "pa_"+h)
            expected = "paid"
        else:
            click(9002, mids[9002], "declineAction_"+h)
            wait_for(lambda: sql("SELECT step FROM users WHERE userid=9002").startswith("declineActionReason_"), "attention_reason_editor")
            json_call(base, "/sim/message", {"user_id":9002,"chat_id":9002,"text":"Fixture rejection reason"})
            expected = "declined"
        wait_for(lambda: sql(f"SELECT state FROM pays WHERE id={pid}") == expected, "attention_decision_not_committed")
        for actor, mid in mids.items():
            def converged():
                view=state(actor).get(mid)
                return view and not ({"pa_"+h,"declineAction_"+h} & keys(view)) and {"attentionInbox",f"attentionReceipt_{pid}"} <= keys(view)
            wait_for(converged, "attention_original_card_not_converged")
        delta = 1000 if decision == "approve" else 0
        require(int(sql("SELECT wallet FROM users WHERE userid=1001")) == before + delta, "attention_wallet_delta")
        require(int(sql("SELECT COUNT(*) FROM wallet_entries")) == ledger + bool(delta), "attention_ledger_once")
        # The previous inbox message is not a different/new decision card.
        click(OWNER,mids[OWNER],"attentionInbox")
        wait_for(lambda: "managePanel" in keys(state(OWNER)[mids[OWNER]]), "attention_back_not_inbox")
        require(sql(f"SELECT retired_reason FROM payment_message_refs WHERE chat_id={OWNER} AND message_id={mids[OWNER]}")=="navigation",
                "attention_navigation_not_retired")
        checks.append("actual_webhook_multi_admin_attention_"+decision)
    return checks


def exercise(args):
    with owned.owned_database() as (work, env):
        runtime = work / "runtime"
        runtime.mkdir()
        for name in package_current.members():
            dest = runtime / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        fixture_state = json.dumps({
            "botState": "on", "sellState": "on",
            "agencyState": "off", "testAccount": "off", "lockChannel": "",
            "rewardChannel": None, "supportID": "", "helpChannel": "",
        }, separators=(",", ":"))
        def sql(query):
            return owned.sql_command(work, env, query, DB).strip()
        sql("INSERT INTO setting(type,value) VALUES ('BOT_STATES','" + fixture_state +
            "'),('PAYMENT_KEYS','{}')")
        def money_and_rules():
            return sql("SELECT userid,wallet FROM users ORDER BY userid; "
                       "SELECT COUNT(*) FROM wallet_entries; "
                       "SELECT COUNT(*) FROM payment_transactions; "
                       "SELECT COUNT(*) FROM orders_list; "
                       "SELECT COUNT(*) FROM discounts;")
        baseline = money_and_rules()
        sim_port, web_port = free_port(), free_port()
        base = f"http://127.0.0.1:{sim_port}"
        web = f"http://127.0.0.1:{web_port}"
        config = runtime / "baseInfo.php"
        php_cmd = ["php", "-d", "display_errors=0", "-d", "log_errors=1",
                   "-d", "mysqli.default_socket=" + str(work / "mysql.sock"),
                   "-d", "date.timezone=Asia/Tehran"]
        header = {"X-Telegram-Bot-Api-Secret-Token": SECRET}
        checks = []
        private_config(runtime, base, web)
        with server([str(args.simulator_binary), "--addr", f"127.0.0.1:{sim_port}",
                     "--token", TOKEN], work, env, sim_port, work / "simulator.log"):
            with server(php_cmd + ["-S", f"127.0.0.1:{web_port}", "-t", str(runtime)],
                        runtime, env, web_port, work / "web.log"):
                # Default production source list still denies loopback; headers
                # supplied by an HTTP caller cannot impersonate a trusted peer.
                require(request(web + "/bot.php", {}, {**header,
                    "X-Forwarded-For": "149.154.160.1"})[0] == 403,
                    "default_rejected_loopback")
                private_config(runtime, base, web, sources=["127.0.0.1/32"], invalid=True)
                require(request(web + "/bot.php", {}, header)[0] == 503,
                        "invalid_endpoint_rejected")
                private_config(runtime, base, web, sources=["127.0.0.1/32"])
                require(request(web + "/bot.php", {})[0] == 403, "missing_secret")
                require(request(web + "/bot.php", {}, {
                    "X-Telegram-Bot-Api-Secret-Token": "wrong"})[0] == 403, "wrong_secret")
                require(request(web + "/bot.php", headers=header)[0] == 403, "non_post")
                require(money_and_rules() == baseline, "denied_webhook_changed_state")
                checks.append("actual_ingress_default_custom_secret_and_invalid_config")
                api(base, "setWebhook", {"url": web + "/bot.php", "secret_token": SECRET,
                                        "allowed_updates": ["message", "callback_query"]})
                info = api(base, "getWebhookInfo")
                require(info["url"] == web + "/bot.php", "wrong_webhook")
                checks.append("registered_simulator_webhook")
                try:
                    journeys = {
                        name: run_journey(base, actor, ROOT / "tools/fixtures" /
                                          ("telegram_e2e_" + name + ".json"), args.timeout)
                        for name, actor in [("customer_home", CUSTOMER), ("wallet_input_recovery", CUSTOMER), ("admin_draft", OWNER)]
                    }
                    draft = sql("SELECT actor,mode,state,JSON_UNQUOTE(JSON_EXTRACT(payload,'$.title')), "
                                "IF(result_id IS NULL,'not_applied','applied') FROM promotion_admin_drafts;")
                    require(draft == "9001\tcampaign\topen\tACCEPT-E2E-DRAFT\tnot_applied",
                            "draft_database_readback")
                    require(money_and_rules() == baseline, "journey_changed_financial_or_rule_state")
                    checks.append("real_draft_save_resume_and_unchanged_financial_state")
                    checks.extend(exercise_transport_faults(base,sql,args.timeout))
                    # Real PHP multipart + getFile + download through the same
                    # endpoint. Bytes are a test literal, never private data.
                    sample = work / "fixture.txt"
                    sample.write_bytes(b"owned telegram simulator document\n")
                    script = r"""require $argv[1].'/baseInfo.php';
require $argv[1].'/src/Telegram/Transport.php';
require $argv[1].'/src/Telegram/Messages.php';
$r=\AchBot\Telegram\Transport\sendFileOnce($botToken,$argv[1],'sendDocument',
    ['chat_id'=>9910,'document'=>new CURLFile($argv[2],'text/plain','fixture.txt')]);
if (!is_array($r)||($r['ok']??false)!==true) throw new RuntimeException('upload_failed');
$id=$r['result']['document']['file_id'];
$url=\AchBot\Telegram\Messages\getFileUrl(
    fn($method,$data)=>\AchBot\Telegram\Transport\requestOnce($botToken,$argv[1],$method,$data),
    $botToken,$id);
if ($url===null) throw new RuntimeException('file_url_missing');
echo file_get_contents($url);"""
                    proc = subprocess.run(php_cmd + ["-r", script, str(runtime), str(sample)],
                                          env=env, cwd=runtime, capture_output=True, timeout=20, check=True)
                    require(proc.stdout == sample.read_bytes(), "file_download_byte_mismatch")
                    checks.append("real_php_multipart_getfile_download")
                    checks.extend(exercise_attention(base,sql,php_cmd,runtime,env,work,args.timeout))
                    require(api(base, "getWebhookInfo")["pending_update_count"] == 0, "undelivered_updates")
                except Exception:
                    # Logs contain only synthetic fixtures. Return bounded
                    # local errors and recent simulator calls for diagnosis.
                    print((work / "web.log").read_text(errors="replace")[-7000:], flush=True)
                    outbox = json_call(base, "/sim/outbox").get("calls", [])
                    print(json.dumps([{"seq": c.get("seq"), "method": c.get("method"),
                                       "status": c.get("status"),
                                       "response": c.get("response", {})}
                                      for c in outbox[-8:]], ensure_ascii=False), flush=True)
                    raise
        return {"status": "PASS", "cases": len(checks) + sum(map(len, journeys.values())),
                "checks": checks, "journeys": journeys, "simulated_telegram": True,
                "real_webhook_php_and_db": True, "real_telegram": "not_run",
                "production_mutations": 0, "external_provider_calls": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--simulator-binary", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    args.simulator_binary = args.simulator_binary.resolve(strict=True)
    require(os.access(args.simulator_binary, os.X_OK), "simulator_binary_not_executable")
    require(args.timeout > 0, "invalid_timeout")
    print(json.dumps(exercise(args), ensure_ascii=False))


if __name__ == "__main__":
    main()
