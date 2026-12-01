#!/usr/bin/env python3
"""Exact approved current Telegram wire contract; no historical source replay."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

import package_current
import test_post_v9_telegram_html_callsite_parity as php_args

ROOT = Path(__file__).resolve().parents[1]
PHP_TOKENS = r"""
$files = json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR);
$methods = ['sendmessage'=>'sendMessage', 'edittext'=>'editText',
            'sendphoto'=>'sendPhoto', 'answercallbackquery'=>'answerCallbackQuery'];
$out = [];
foreach ($files as $path => $source) {
    $offset = 0;
    $tokens = token_get_all($source);
    $previous = null;
    $calls = [];
    foreach ($tokens as $index => $token) {
        $word = is_array($token) ? $token[1] : $token;
        $kind = is_array($token) ? $token[0] : null;
        $name = $kind === T_STRING ? ($methods[strtolower($word)] ?? null) : null;
        if ($name !== null && !in_array($previous,
            [T_FUNCTION, T_OBJECT_OPERATOR, T_NULLSAFE_OBJECT_OPERATOR,
             T_DOUBLE_COLON], true)) {
            $next = $index + 1;
            while (isset($tokens[$next]) && is_array($tokens[$next]) &&
                   in_array($tokens[$next][0],
                            [T_WHITESPACE, T_COMMENT, T_DOC_COMMENT], true)) $next++;
            if (($tokens[$next] ?? null) === '(') $calls[] = [$name, $offset];
        }
        $offset += strlen($word);
        if (!in_array($kind, [T_WHITESPACE, T_COMMENT, T_DOC_COMMENT], true))
            $previous = $kind ?? $word;
    }
    $out[$path] = $calls;
}
echo json_encode($out, JSON_THROW_ON_ERROR);
"""
def calls(sources: dict[str, str]) -> dict[str, list[tuple[str, list[str]]]]:
    offsets = json.loads(subprocess.check_output(
        ["php", "-r", PHP_TOKENS], cwd=ROOT,
        input=json.dumps(sources, ensure_ascii=False).encode("utf-8")))
    result = {}
    for path, records in offsets.items():
        source = sources[path]
        encoded = source.encode("utf-8")
        values = []
        for method, byte_start in records:
            try:
                start = len(encoded[:byte_start].decode("utf-8"))
                opening = source.index("(", start)
                _, arguments = php_args.parse_arguments(source, opening)
            except (UnicodeError, ValueError, IndexError) as error:
                raise AssertionError("cannot_resolve_telegram_call:" + path) from error
            values.append((method, arguments))
        result[path] = values
    return result



def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False,
        separators=(",", ":")).encode()).hexdigest()


def canonical(sources):
    return {name: [[method, [php_args.canonical_expression(arg) for arg in args]]
                   for method, args in rows]
            for name, rows in calls(sources).items()}


def fingerprint(sources):
    return {name: {"count": len(rows), "sha256": digest(rows)}
            for name, rows in canonical(sources).items() if rows}


def verify(expected, actual):
    changed = sorted(k for k in expected.keys() | actual.keys()
                     if expected.get(k) != actual.get(k))
    assert not changed, ("unapproved_wire_delta", changed)


def main():
    expected = json.loads((ROOT / "tools/current_presentation_contract.json").read_text())["wire"]
    now = {name: (ROOT / name).read_text() for name in package_current.members()
           if name.endswith(".php") and not name.startswith("messages/fa/")}
    verify(expected, fingerprint(now))
    # Negative controls are static source strings; no calls are executed.
    fixture = {"src/fixture.php": "<?php sendMessage('fixture', null, 'HTML');"}
    baseline = fingerprint(fixture)
    for altered in ("<?php sendMessage('fixture', null, 'Markdown');",
                    "<?php",
                    "<?php sendMessage('fixture', null, 'HTML'); sendMessage('fixture');",
                    "<?php sendMessage('changed fixture', null, 'HTML');"):
        try:
            verify(baseline, fingerprint({"src/fixture.php": altered}))
        except AssertionError as error:
            assert error.args[0][0] == "unapproved_wire_delta"
        else:
            raise AssertionError("wire_mutation_not_detected")
    verify(baseline, fingerprint({"src/fixture.php": fixture["src/fixture.php"] +
                                  "\n// sendMessage('comment');"}))
    verify(expected, fingerprint(dict(now, **{"src/fixture.php": "<?php function fixture() {}"})))
    print(json.dumps({"complete": True, "status": "PASS",
                      "cases": sum(row["count"] for row in expected.values()),
                      "wire_paths": len(expected), "negative_fixtures": 4}))


if __name__ == "__main__":
    main()
