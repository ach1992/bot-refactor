#!/usr/bin/env python3
"""Direct access to the real private backup module must fail on loopback PHP."""
from __future__ import annotations
import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="achbot-backup-http-") as temp:
    work = Path(temp)
    # Only real required modules, never the checkout or private configuration.
    shutil.copytree(ROOT / "src/Backup", work / "src/Backup")
    shutil.copytree(ROOT / "messages", work / "messages")
    assert (work / "src/Backup/Database.php").is_file()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        ["php", "-n", "-d", "display_errors=1", "-S", f"127.0.0.1:{port}", "-t", str(work)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 5
        while True:
            if process.poll() is not None:
                raise RuntimeError("Owned PHP listener exited")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError("Owned PHP listener unavailable")
                time.sleep(.03)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/src/Backup/Database.php", timeout=5):
                raise RuntimeError("Backup module unexpectedly exposed via HTTP")
        except urllib.error.HTTPError as error:
            with error:
                if error.code != 404 or error.read() != b"":
                    raise RuntimeError(f"Expected empty direct-access 404, got {error.code}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
print(json.dumps({"complete": True, "cases": 1, "direct_backup_php_status": 404,
                  "private_module_guard": True, "loopback_only": True}))
