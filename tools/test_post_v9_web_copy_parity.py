#!/usr/bin/env python3
"""Current login forms, CSRF and response semantics; wording comes from the catalog."""
from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import shutil
import tempfile
from catalog_fixture import catalog

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = (
    ("login", False, "error", "csrf_invalid"),
    ("login", True, "error", "login_denied"),
    ("register", True, "success", "register_received"),
    ("forgot", True, "info", "forgot_received"),
    ("unknown", True, "error", "action_unknown"),
)


def check(value: bool, message: str) -> None:
    if not value:
        raise AssertionError(message)


def render(source: Path, sessions: Path, action: str | None,
           valid_csrf: bool) -> bytes:
    php = ('session_id("fixture");session_start();'
           '$_SESSION["csrf_token"]="stable_fixture";session_write_close();')
    if action is None:
        php += '$_SERVER["REQUEST_METHOD"]="GET";'
    else:
        php += ('$_SERVER["REQUEST_METHOD"]="POST";'
                '$_SERVER["HTTP_X_REQUESTED_WITH"]="XMLHttpRequest";'
                '$_POST=["action"=>' + json.dumps(action) +
                ',"csrf_token"=>' +
                json.dumps("stable_fixture" if valid_csrf else "invalid") +
                '];')
    php += 'require ' + json.dumps(str(source)) + ';'
    result = subprocess.run([
        "php", "-n", "-d", "display_errors=0",
        "-d", "session.save_path=" + str(sessions), "-r", php
    ], cwd=ROOT, capture_output=True, timeout=20)
    check(result.returncode == 0 and result.stderr == b"",
          "PHP_login_runtime_failed:" + str(result.returncode) + ":" +
          result.stderr.decode(errors="replace")[-350:])
    return result.stdout


class Page(HTMLParser):
    """Extract actual rendered elements/attributes and script, not a snapshot."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.root = self.node("document", {})
        self.stack = [self.root]
        self.feed(page)
        self.close()

    @staticmethod
    def node(tag, attrs):
        return {"tag": tag, "attrs": dict(attrs), "text": "", "children": []}

    def handle_starttag(self, tag, attrs):
        child = self.node(tag, attrs)
        self.stack[-1]["children"].append(child)
        if tag not in self.VOID:
            self.stack.append(child)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1]["text"] += data

    def elements(self, tag, node=None):
        if node is None:
            node = self.root
        return ([node] if node["tag"] == tag else []) + [
            match for child in node["children"] for match in self.elements(tag, child)]


def browser_cases(page, copy, responses):
    dom = Page(page)
    scripts = dom.elements("script")
    check(len(scripts) == 1, "expected_current_login_script")
    check(len(dom.elements("title")) == 1 and
          dom.elements("title")[0]["text"] == copy["page_title"], "page_title_context")
    inputs = dom.elements("input")
    email = [item["attrs"] for item in inputs if item["attrs"].get("name") == "email"]
    check(len(email) == 3 and all(item.get("placeholder") == copy["email_example"]
                                  for item in email), "email_placeholder_context")
    check(not dom.elements("fixture-copy"), "catalog_text_became_HTML")
    result = subprocess.run(["node", str(ROOT / "tools/web_login_fixture.js")],
        input=json.dumps({"dom": dom.root, "script": scripts[0]["text"],
                          "copy": copy, "responses": responses}),
        text=True, capture_output=True, timeout=20)
    check(result.returncode == 0, "login_browser_fixture_failed:" + result.stderr[-2000:])
    return json.loads(result.stdout)


def run_cases(source, sessions, copy):
    page = render(source, sessions, None, False).decode()
    responses = {}
    for action, valid, status, key in SAMPLES:
        actual = json.loads(render(source, sessions, action, valid))
        check(actual == {"status": status, "message": copy[key]},
              "browser_response:" + action)
        if valid:
            responses[action] = actual
    interactions = browser_cases(page, copy, responses)
    return page, ["html_context"] + ["response_" + key for _, _, _, key in SAMPLES] + interactions


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="achbot-current-browser-") as tmp:
        root = Path(tmp)
        copy = catalog()["web_login"]
        _, interactions = run_cases(ROOT / "index.php", root, copy)
        # Exercise the same source with a synthetic catalog in a private
        # fixture. Quotes, angle brackets and ampersands must survive as
        # literal text in HTML attributes, HTML text and rendered JS.
        fixture = root / "copy"
        fixture.mkdir()
        shutil.copy2(ROOT / "index.php", fixture / "index.php")
        shutil.copytree(ROOT / "messages", fixture / "messages")
        overrides = {key: key + " Fixture <fixture-copy> & \" ' </script>"
            for key in ("page_title", "email_example", "login_title",
                        "password_show", "password_hide", "processing",
                        "processed", "unavailable", "login_denied")}
        subprocess.run(["php", "-n", "-r",
            '$p=$argv[1];$groups=require $p;'
            'foreach(json_decode($argv[2],true,512,JSON_THROW_ON_ERROR) as $k=>$v)'
            '{$groups["web_login"][$k]=$v;}'
            'file_put_contents($p,"<?php return ".var_export($groups,true).";");',
            str(fixture / "messages/fa/user.php"), json.dumps(overrides)], check=True)
        page, variant = run_cases(fixture / "index.php", root, {**copy, **overrides})
        check("<fixture-copy>" not in page, "unescaped_catalog_context")
        check(variant == interactions, "copy_independent_browser_scenarios")
    scenarios = [kind + ":" + case for kind in ("current", "synthetic")
                 for case in interactions]
    print(json.dumps({"complete": True, "status": "PASS",
        "cases": len(scenarios), "scenarios": scenarios,
        "synthetic_copy_contexts": True, "network_calls": 0}))


if __name__ == "__main__":
    main()
