#!/usr/bin/env python3
"""Guard audited static Telegram presentation producers without contacting Telegram.

A source-level contract, not a PHP/Telegram parser: only calls whose first
argument is a direct zero-parameter achbotMessage('catalog.key') are in scope.
Other dynamic text, persisted broadcasts and customizable templates retain
their own parse modes. The current default HTML and explicit plain text are accepted.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    "src/Finance/Routes/PromotionAdministration.php",
    "src/Finance/Routes/DiscountAdministration.php",
    "src/Plans/Intervals.php",
    "src/Plans/Administration.php",
    "src/Plans/AddonAdmin.php",
    "src/Plans/Categories.php",
    "botRuntime.php",
    "config.php",
    "src/Subscription/CustomerRoutes.php",
    "src/Purchase/Catalogue.php",
    "src/Purchase/EntryAndBulk.php",
    "src/Purchase/SelectPlan.php",
    "src/Admin/Bans.php",
    "src/Admin/Roles.php",
    "src/Admin/Unban.php",
    "src/Admin/ReferralSettings.php",
    "src/Admin/RenewalSettings.php",
    "src/Agent/Applications.php",
    "src/Agent/Discounts.php",
    "src/Broadcast/Routes.php",
    "src/Broadcast/AutomationRoutes.php",
    "src/Finance/Discounts.php",
    "src/Finance/ReceiptHelpers.php",
    "src/Finance/ManualCheckoutPresentation.php",
    "src/Finance/Routes/ManualCheckout.php",
    "src/Finance/Routes/WalletGift.php",
    "src/Finance/Routes/AdminWallet.php",
    "src/Finance/Routes/DiscountEntry.php",
    "src/Finance/Routes/Checkout.php",
    "src/Finance/Routes/Extensions.php",
    "src/Subscription/ChangePlan.php",
    "src/Finance/Routes/ManualReceipts.php",
    "src/Finance/Routes/PrePayment.php",
    "src/Finance/Routes/RenewalCheckout.php",
    "src/Finance/Routes/WalletRecharge.php",
    "src/Finance/Routes/WalletTransfer.php",
    "src/Panel/ProviderAdmin.php",
    "src/Subscription/ExternalAccounts.php",
    "src/Subscription/ManualAccounts.php",
    "src/Subscription/ServerDisplaySettings.php",
    "src/Support/Categories.php",
    "src/Support/Routes.php",
    "src/Support/Presentation.php",
    "src/Support/QueueAndHistory.php",
)
DIRECT_SEND = re.compile(
    r"""(?<![A-Za-z0-9_])sendMessage\s*\(\s*\\?achbotMessage\s*\(\s*(['"])([^'"]+)\1\s*\)""",
)
DIRECT_FIRST_ARG = re.compile(r"""\\?achbotMessage\s*\(\s*(['"])([^'"]+)\1\s*\)\Z""")

# PHP's lexer, not a regular expression, determines which sendMessage tokens
# are actual PHP code. T_STRING excludes comments, quoted strings, heredocs
# and non-PHP text. Python still checks the audited direct-call shape below.
# PHP byte offsets are converted to Unicode source indices after tokenizing.
PHP_SEND_TOKENS = r"""
$source = file_get_contents('php://stdin');
if ($source === false) { throw new RuntimeException('php_source_unreadable'); }
if (!function_exists('token_get_all')) {
    throw new RuntimeException('php_tokenizer_extension_required');
}
$offset = 0;
$positions = [];
$previous = null;
$tokens = token_get_all($source);
$trivia = [T_WHITESPACE, T_COMMENT, T_DOC_COMMENT];
foreach ($tokens as $index => $token) {
    $part = is_array($token) ? $token[1] : $token;
    $type = is_array($token) ? $token[0] : null;
    if ($type === T_STRING && strcasecmp($part, 'sendMessage') === 0 &&
        !in_array($previous, [T_FUNCTION, T_OBJECT_OPERATOR,
                              T_NULLSAFE_OBJECT_OPERATOR, T_DOUBLE_COLON], true)) {
        $next = $index + 1;
        while (isset($tokens[$next]) && is_array($tokens[$next]) &&
               in_array($tokens[$next][0], $trivia, true)) {
            $next++;
        }
        if (($tokens[$next] ?? null) === '(') {
            $positions[] = $offset;
        }
    }
    $offset += strlen($part);
    if ($type === null || !in_array($type, $trivia, true)) {
        $previous = $type ?? $part;
    }
}
echo json_encode($positions, JSON_THROW_ON_ERROR);
"""
UNSAFE_HTML = re.compile(r"[<>&]")
HTML = re.compile(r"""\A(['"])HTML\1\Z""", re.I)
MARKDOWN = re.compile(r"""\A(['"])MarkDown\1\Z""", re.I)
PLAIN = re.compile(r"""\Anull\Z""", re.I)

# Audited source/keyboard/copy contract, independent of source line numbers.
# To update for an intentional change, review the effective source diff first,
# then use --print-audit to propose the new digest for an independent review.
# A changed count, key order, parsed argument, or literal catalog text fails CI.
def canonical_expression(source: str) -> str:
    """Ignore insignificant PHP source whitespace, never quoted string bytes."""
    normalized = []
    quote: str | None = None
    escaped = False
    for char in source:
        if quote is not None:
            normalized.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
            normalized.append(char)
        elif not char.isspace():
            normalized.append(char)
    if quote is not None:
        raise ValueError("unterminated PHP literal in audited argument")
    expression = "".join(normalized)
    # The original reviewed keyboards read catalog-derived $buttonValues.
    # A direct lookup of the *same immutable catalog key* has identical text.
    # This canonical form retains the established goldens, including each
    # callback/parse-mode argument, instead of accepting new fingerprints.
    return re.sub(
        r"""\\achbotMessage\(['"]legacy_buttons\.([a-z0-9_]+)['"]\)""",
        lambda hit: "$buttonValues['" + hit.group(1) + "']",
        expression,
    )


def audit_digest(records: list, data: dict[str, tuple[str, bool]]) -> str:
    payload = [
        [name, [canonical_expression(arg) for arg in args], data[name][0]]
        for name, _, args, _ in records
    ]
    packed = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(packed.encode("utf-8")).hexdigest()


def parse_arguments(source: str, opening: int) -> tuple[int, list[str]]:
    """Parse a PHP function's argument expressions, respecting nested arrays."""
    if source[opening] != "(":
        raise ValueError("not a function opening parenthesis")
    braces: list[str] = []
    quote: str | None = None
    escaped = False
    start = opening + 1
    args: list[str] = []
    matching = {")": "(", "]": "[", "}": "{"}
    for at in range(start, len(source)):
        char = source[at]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
        elif char in "([{":
            braces.append(char)
        elif char in ")]}":
            if braces:
                if braces.pop() != matching[char]:
                    raise ValueError(f"mismatched delimiter at {at}")
            elif char == ")":
                args.append(source[start:at].strip())
                return at, args
            else:
                raise ValueError(f"unexpected delimiter at {at}")
        elif char == "," and not braces:
            args.append(source[start:at].strip())
            start = at + 1
    raise ValueError("unterminated sendMessage call")


def catalog() -> dict[str, tuple[str, bool]]:
    command = (
        "require 'messages/loader.php';"
        "echo json_encode(achbotMessageCatalog(), "
        "JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);"
    )
    decoded = json.loads(subprocess.check_output(
        ["php", "-n", "-r", command], cwd=ROOT, text=True,
    ))
    data: dict[str, tuple[str, bool]] = {}
    for group, entries in decoded.items():
        for name, entry in entries.items():
            if isinstance(entry, str):
                data[f"{group}.{name}"] = (entry, True)
            elif isinstance(entry, dict):
                data[f"{group}.{name}"] = (
                    entry.get("text", ""), not bool(entry.get("parameters", [])),
                )
    return data


def eligible(text: str, no_parameters: bool) -> bool:
    return (no_parameters and isinstance(text, str)
            and not UNSAFE_HTML.search(text)
            and "{" not in text and "}" not in text)


def executable_send_starts(source: str):
    """Return character offsets only for PHP-tokenized sendMessage names.

    PHP token_get_all() reports UTF-8 byte offsets. Convert incrementally so
    Persian text and other multi-byte source characters do not shift the
    positions used by the Python expression parser. Tokenization failure is
    fatal rather than silently reducing audited coverage.
    """
    encoded = source.encode("utf-8")
    offsets = json.loads(subprocess.check_output(
        ["php", "-r", PHP_SEND_TOKENS],  # requires PHP tokenizer extension
        cwd=ROOT, input=encoded,
    ))
    if not isinstance(offsets, list):
        raise ValueError("PHP token scanner did not return an offset list")
    last_byte = 0
    last_character = 0
    for byte_position in offsets:
        if (type(byte_position) is not int or
                byte_position < last_byte or byte_position > len(encoded)):
            raise ValueError("PHP token scanner returned invalid offsets")
        last_character += len(encoded[last_byte:byte_position].decode("utf-8"))
        last_byte = byte_position
        yield last_character


def inventory(source: str, data: dict[str, tuple[str, bool]]):
    for start in executable_send_starts(source):
        hit = DIRECT_SEND.match(source, start)
        if hit is None:
            continue
        name = hit.group(2)
        if name not in data:
            raise AssertionError(f"unknown catalog key: {name}")
        opening = source.index("(", hit.start())
        closing, arguments = parse_arguments(source, opening)
        if not DIRECT_FIRST_ARG.fullmatch(arguments[0]):
            # Another achbotMessage, user value or HTML may be concatenated
            # into the first argument; no first-fragment safety inference.
            continue
        if not eligible(*data[name]):
            continue
        yield name, closing, arguments, source.count("\n", 0, hit.start()) + 1


def test_source_scanner_regressions(data: dict[str, tuple[str, bool]]) -> None:
    """Prove code-vs-comment detection against a real audited bot send.

    All variants are constructed in memory. No runtime PHP, customer fixture
    or source file is modified. The baseline fingerprints stay unchanged.
    """
    source = (ROOT / "botRuntime.php").read_text()
    baseline = list(inventory(source, data))
    baseline_digest = audit_digest(baseline, data)
    selected = None
    for start in executable_send_starts(source):
        match = DIRECT_SEND.match(source, start)
        if match is None:
            continue
        closing, args = parse_arguments(source, source.index("(", start))
        if not DIRECT_FIRST_ARG.fullmatch(args[0]):
            continue
        name = match.group(2)
        if name.startswith("legacy_messages."):
            continue
        if not eligible(*data[name]):
            continue
        line_start = source.rfind("\n", 0, start) + 1
        line_end = source.find("\n", closing)
        if line_end < 0:
            line_end = len(source)
        # A complete one-line statement permits valid PHP comment/delete
        # mutations without accidentally swallowing neighboring code.
        if (len(args) >= 2 and args[1] != "null" and
                not source[line_start:start].strip() and
                source[closing + 1:line_end].strip() == ";" and
                "\n" not in source[start:closing]):
            selected = (start, closing, line_start, line_end, args)
            break
    if selected is None:
        raise AssertionError("no isolated audited call with a keyboard")
    start, closing, line_start, line_end, args = selected

    def expect_changed(label: str, edited: str, expected_count: int) -> None:
        records = list(inventory(edited, data))
        if len(records) != expected_count or audit_digest(records, data) == baseline_digest:
            raise AssertionError(label + ": disabled or changed call escaped audit")

    def expect_unchanged(label: str, edited: str) -> None:
        records = list(inventory(edited, data))
        if len(records) != len(baseline) or audit_digest(records, data) != baseline_digest:
            raise AssertionError(label + ": harmless source formatting broke audit")

    # Removed statements and both PHP comment forms must *reduce* the
    # executable-call inventory; previously // passed the raw-regex audit.
    expect_changed("physically removed send",
                   source[:line_start] + source[line_end + 1:], len(baseline) - 1)
    expect_changed("single-line commented-out send",
                   source[:start] + "// " + source[start:], len(baseline) - 1)
    expect_changed("block-commented send",
                   source[:start] + "/*" + source[start:closing + 1] + "*/" +
                   source[closing + 1:], len(baseline) - 1)

    call = source[start:closing + 1]
    if args[1] not in call:
        raise AssertionError("audited keyboard not found in original call")
    changed_call = call.replace(args[1], "null", 1)
    if changed_call == call:
        raise AssertionError("keyboard mutation was inert")
    expect_changed("changed keyboard argument",
                   source[:start] + changed_call + source[closing + 1:], len(baseline))

    # Moving a line or changing spacing outside string literals is harmless.
    expect_unchanged("moved source line", source[:line_start] + "\n" + source[line_start:])
    expect_unchanged("insignificant indentation", source[:start] + "  \t" + source[start:])
    expect_unchanged("call whitespace", source[:start] + source[start:].replace(
        "sendMessage(", "sendMessage   (", 1))

    # Non-code lookalikes in PHP comments, a quoted string and inline HTML
    # must never create a phantom executable notification.
    sample = r"sendMessage(\achbotMessage('bot.bootstrap.unavailable'), null, 'HTML')"
    fake = ("<?php\n// " + sample + ";\n# " + sample + ";\n/* " + sample +
            "; */\n$ignored = \"" + sample + "\";\n?>\n" + sample + ";\n")
    if list(inventory(fake, data)):
        raise AssertionError("non-code lookalike counted as executable send")


def main() -> None:
    data = catalog()
    test_source_scanner_regressions(data)
    statistics = {}
    failures = []
    for file in TARGETS:
        counts = {"html": 0, "explicit_plain": 0}
        for name, _, arguments, line in inventory((ROOT / file).read_text(), data):
            if len(arguments) <= 2 or HTML.fullmatch(arguments[2]):
                counts["html"] += 1
            elif len(arguments) >= 3 and PLAIN.fullmatch(arguments[2]):
                counts["explicit_plain"] += 1
            else:
                failures.append(f"{file}:{line}: {name}: unexpected parse mode")
        statistics[file] = counts
    if failures:
        raise AssertionError("\n".join(failures[:40]))
    print(json.dumps({"complete": True, "status": "PASS", "files": statistics,
                      "network_calls": 0}))


if __name__ == "__main__":
    main()
