#!/usr/bin/env python3
"""Exact approved current catalog values; no historical source replay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def check(ok: bool, name: str) -> None:
    if not ok:
        raise AssertionError(name)


def load(files: dict[str, Path]) -> dict[str, object]:
    result = {}
    for audience, file in files.items():
        script = ("$d=require " + json.dumps(str(file)) +
                  ";echo json_encode($d,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);")
        groups = json.loads(subprocess.check_output(
            ["php", "-n", "-r", script], cwd=ROOT,
        ))
        for topic, entries in groups.items():
            for key, value in entries.items():
                name = topic + "." + key
                check(name not in result, "duplicate_cross_audience_key:" + name)
                result[name] = value
    return result


def fingerprint(values):
    return {k: hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest() for k, v in values.items()}


def verify(expected, actual):
    changed = sorted(k for k in expected.keys() | actual.keys()
                     if expected.get(k) != actual.get(k))
    check(not changed, "unapproved_copy_delta:" + repr(changed))


def main():
    expected = json.loads((ROOT / "tools/current_presentation_contract.json").read_text())["copy"]
    values = load({a: ROOT / "messages/fa" / (a + ".php") for a in ("user", "admin")})
    verify(expected, fingerprint(values))
    key = next(iter(values))
    for mutation in ({**values, key: "changed fixture copy"},
                     {k: v for k, v in values.items() if k != key},
                     {**values, "fixture.new": "fixture copy"}):
        try:
            verify(expected, fingerprint(mutation))
        except AssertionError as error:
            assert "unapproved_copy_delta:" in str(error)
        else:
            raise AssertionError("copy_mutation_not_detected")
    print(json.dumps({"complete": True, "status": "PASS", "cases": len(values),
                      "negative_fixtures": 3}, ensure_ascii=False))


if __name__ == "__main__":
    main()
