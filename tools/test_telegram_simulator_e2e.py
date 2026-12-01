#!/usr/bin/env python3
"""Optional stateful Telegram simulation against the real AChBot entrypoint.

Starts a fresh tgfake process and disposable canonical-schema MariaDB;
stages only tracked runtime files. No real Telegram/merchant/provider,
production configuration, customer database or external webhook.
"""
from __future__ import annotations

import argparse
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


def exercise(args):
    with owned.owned_database() as (work, env):
        runtime = work / "runtime"
        runtime.mkdir()
        for name in package_current.members():
            dest = runtime / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        fixture_state = json.dumps({
            "botState": "on", "sellState": "on", "requirePhone": "off",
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
                        for name, actor in [("customer_home", CUSTOMER), ("admin_draft", OWNER)]
                    }
                    draft = sql("SELECT actor,mode,state,JSON_UNQUOTE(JSON_EXTRACT(payload,'$.title')), "
                                "IF(result_id IS NULL,'not_applied','applied') FROM promotion_admin_drafts;")
                    require(draft == "9001\tcampaign\topen\tACCEPT-E2E-DRAFT\tnot_applied",
                            "draft_database_readback")
                    require(money_and_rules() == baseline, "journey_changed_financial_or_rule_state")
                    checks.append("real_draft_save_resume_and_unchanged_financial_state")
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
