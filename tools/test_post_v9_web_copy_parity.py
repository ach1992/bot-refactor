#!/usr/bin/env python3
"""Current login forms, CSRF and response semantics; wording comes from the catalog."""
from __future__ import annotations

import json
from html import escape
from pathlib import Path
import subprocess
import tempfile
from catalog_fixture import message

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


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="achbot-current-browser-") as tmp:
        root = Path(tmp)
        source = ROOT / "index.php"
        page = render(source, root, None, False).decode()
        for form in ("login", "register", "forgot"):
            check('id="' + form + '"' in page, "missing_form:" + form)
        check('name="csrf_token" value="stable_fixture"' in page, "csrf_token_missing")
        check("<script>" in page, "login_script_missing")
        check(escape(message("web_login.page_title")) in page, "page_title_missing")
        for action, valid, status, key in SAMPLES:
            actual = json.loads(render(source, root, action, valid))
            check(actual == {"status": status, "message": message("web_login." + key)},
                  "browser_response:" + action)
    print(json.dumps({"complete": True, "status": "PASS",
                      "cases": 1 + len(SAMPLES), "network_calls": 0}))


if __name__ == "__main__":
    main()
