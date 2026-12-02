"""Classify PHP trivia and declarative catalog changes without running application code."""
from __future__ import annotations

from collections import Counter
import json
import re
import subprocess

CATALOGS = ("messages/fa/user.php", "messages/fa/admin.php")

# PHP tokenization parses input, never executes it. In CI the runner's
# preinstalled PHP is enough for this inspection. Missing parser / unfamiliar
# syntax means normal validation, not a successful skip.
TOKENIZER = r"""
$files=json_decode(stream_get_contents(STDIN),true,512,JSON_THROW_ON_ERROR);
$result=[];
foreach($files as $name=>$source){
    try {
        $rows=[];
        foreach(token_get_all($source,TOKEN_PARSE) as $t){
            if(is_array($t)){
                if($argv[1]!=='comments' && in_array($t[0],[T_WHITESPACE,T_COMMENT,T_DOC_COMMENT],true))continue;
                $rows[]=[token_name($t[0]),$argv[1]!=='comments' && $t[0]===T_OPEN_TAG?trim($t[1]):$t[1]];
            }else $rows[]=['punct',$t];
        }
        $result[$name]=$rows;
    }catch(ParseError $e){$result[$name]=null;}
}
echo json_encode($result,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
"""


def tokenize(sources, *, comments=False):
    if not sources:
        return {}
    try:
        raw = subprocess.check_output(["php", "-r", TOKENIZER, "comments" if comments else "code"],
                                      input=json.dumps(sources).encode(),
                                      stderr=subprocess.DEVNULL, timeout=30)
        return json.loads(raw)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {name: None for name in sources}


def decode(token):
    kind, raw = token
    if kind != "T_CONSTANT_ENCAPSED_STRING":
        raise ValueError("not a literal string")
    quote, value = raw[0], raw[1:-1]
    if quote == "'":
        return re.sub(r"\\(['\\])", lambda m: m[1], value)
    if quote != '"':
        raise ValueError("unknown PHP string syntax")
    # The current declarative files use literal strings, escapes and
    # concatenation. Do not guess about unfamiliar escape syntax.
    simple = {"n": "\n", "r": "\r", "t": "\t", "v": "\v", "e": "\x1b",
              "f": "\f", '"': '"', "\\": "\\", "$": "$"}
    def unescape(m):
        char = m[1]
        if char in simple:
            return simple[char]
        if char in "01234567xu":
            raise ValueError("unhandled escape")
        return m[0]  # PHP preserves a backslash before other characters.
    return re.sub(r"\\(.)", unescape, value, flags=re.S)


def catalog(tokens):
    """Parse only the constant return array after an unchanged ingress guard.

    Returns a strict shape and decoded values. Duplicate keys, expressions,
    interpolation and extra executable statements are not classified as copy.
    """
    if not tokens:
        raise ValueError("PHP source could not be parsed")
    start = next(i for i, t in enumerate(tokens) if t == ["T_RETURN", "return"])
    prefix = tokens[:start]
    index = start + 1
    def take():
        nonlocal index
        value = tokens[index]
        index += 1
        return value
    def peek():
        return tokens[index][1]
    def expect(text):
        if take()[1] != text:
            raise ValueError("unexpected catalog token")
    def expression():
        nonlocal index
        if peek() != "[":
            value = decode(take())
            while peek() == ".":
                take()
                value += decode(take())
            return value
        expect("[")
        entries = []
        keyed = None
        while peek() != "]":
            value = expression()
            if peek() == "=>":
                take()
                if not isinstance(value, str) or keyed is False:
                    raise ValueError("unexpected map key")
                keyed = True
                if any(key == value for key, _ in entries):
                    raise ValueError("duplicate catalog key")
                entries.append((value, expression()))
            else:
                if keyed:
                    raise ValueError("mixed catalog list")
                keyed = False
                entries.append(value)
            if peek() == "]":
                break
            expect(",")
        expect("]")
        return dict(entries) if keyed else entries
    groups = expression()
    expect(";")
    if index != len(tokens) or not isinstance(groups, dict):
        raise ValueError("extra executable catalog content")
    entries = {}
    for topic, group in groups.items():
        if not isinstance(group, dict):
            raise ValueError("invalid catalog topic")
        for key, entry in group.items():
            if isinstance(entry, str):
                text, params = entry, None
            elif (isinstance(entry, dict) and set(entry) == {"text", "parameters"}
                  and isinstance(entry["text"], str) and isinstance(entry["parameters"], list)
                  and all(isinstance(p, str) for p in entry["parameters"])):
                text, params = entry["text"], entry["parameters"]
            else:
                raise ValueError("invalid catalog entry")
            name = topic + "." + key
            if name in entries:
                raise ValueError("duplicate qualified key")
            entries[name] = (text, params)
    return prefix, entries


# Preserve placeholder count and markup/URL structure, not the wording.
# Old source uses upper-case replacement tokens as well as named slots.
# Legacy markers are the actual replacement names used by the current
# callers. Ordinary acronyms such as API, QR, JSON and USDT are wording.
LEGACY_PLACEHOLDERS = (
    "ACCOUNT-COUNT", "ACCOUNT-NUMBER", "AGENT-NAME", "AMOUNT", "CHANNEL-ID",
    "CONNECT-LINK", "COOPERATIONURL", "DAY-PRICE", "DAYS", "DESCRIPTION",
    "FULLNAME", "HELPCHANNEL", "HOLDER-NAME", "INCREASE", "INVITE_AMOUNT",
    "INVITE_REWARD", "LINK", "LOCKCHANNEL", "MINPRICE", "NAME",
    "PAYMENT-DEADLINE", "PLAN-NAME", "PRICE", "PRICE-RIAL", "PRICE-TOMAN",
    "PRICE-TOMAN-ROUND", "PRICE-TRX", "PRICE-USDT", "REMARK", "SERVERNAME",
    "STATE", "SUB-LINK", "SUPPORTID", "TOTAL-PRICE", "TRX-WALLET", "TYPE",
    "USDT-NETWORK", "USDT-WALLET", "USER-ID", "USERID", "USERNAME", "VOLUME",
    "VOLUME-PRICE", "userid",
)
PLACEHOLDER = re.compile(
    r"\{[A-Za-z_][A-Za-z_0-9.-]*\}|(?<![\w-])(?:"
    + "|".join(re.escape(x) for x in sorted(LEGACY_PLACEHOLDERS,key=len,reverse=True))
    + r")(?![\w-])"
)
MARKUP = re.compile(r"<[^<>]*>|&(?:#[0-9]+|#x[0-9A-Fa-f]+|[a-zA-Z][a-zA-Z0-9]+);|https?://[^\s<>]+|tg://[^\s<>]+")
SPECIAL = re.compile(r"[<>&{}]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def structure(entry):
    text, params = entry
    # Preserve visible literal markers that carry routing/data/HTML syntax.
    # Do not demand a particular human language, spelling or button caption.
    plain = MARKUP.sub("", text)
    plain = PLACEHOLDER.sub("", plain)
    return (params, Counter(PLACEHOLDER.findall(text)),
            tuple(MARKUP.findall(text)), Counter(SPECIAL.findall(plain)),
            bool(text.strip()))


def compare_catalog(before, after):
    try:
        old_prefix, old = catalog(before)
        new_prefix, new = catalog(after)
        if old_prefix != new_prefix or list(old) != list(new):
            return None
        changed = []
        for key, entry in old.items():
            if entry == new[key]:
                continue
            if structure(entry) != structure(new[key]):
                return None
            changed.append(key)
        return sorted(changed)
    except (ValueError, IndexError, StopIteration, TypeError):
        return None


# A few labels are also input commands or business selectors. Treat their
# text changes as behavioral (targeted relevant tests), not translation-only.
# Discover direct text/input comparisons; the two shared command labels are
# explicit because their routing is also indirect through conversation helpers.
def input_keys(sources):
    result = {"legacy_buttons.cancel", "legacy_buttons.back_to_main"}
    # Direct comparisons against $text, including null coalescing and casts.
    for source in sources.values():
        for match in re.finditer(r"\$(?:text|input)\b[^;{}]{0,100}?(?:===|!==|==|!=)\s*\(?\s*\\?achbotMessage\(\s*['\"]([^'\"]+)['\"]", source):
            result.add(match[1])
        for match in re.finditer(r"\\?achbotMessage\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\)?\s*(?:===|!==|==|!=)[^;{}]{0,100}?\$(?:text|input)\b", source):
            result.add(match[1])
    return result


def presentation_signature(tokens):
    """Conservative signature of catalog/Telegram call expressions and UI literals.

    Changes outside these expressions still run their behavioral owner suites.
    They do not need to repeat the independent whole-catalog source audits.
    """
    calls = {"achbotmessage", "achbotmessagehtml", "achbotcurrentmessage",
             "achbotmessages", "achbotmessagetopics", "sendmessage", "sendphoto",
             "editmessagetext", "editmessagecaption", "answercallbackquery"}
    signature = []
    for i, (kind, raw) in enumerate(tokens):
        if kind in {"T_CONSTANT_ENCAPSED_STRING", "T_ENCAPSED_AND_WHITESPACE"}:
            if (re.search(r"[\u0600-\u06ff]", raw) or
                re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+", raw[1:-1])
                or raw.strip("'\"").lower() in {"html", "markdown", "markdownv2", "callback_data", "text"}):
                signature.append((kind, raw))
        if raw.lstrip("\\").lower() not in calls or i+1 >= len(tokens) or tokens[i+1][1] != "(":
            continue
        depth = 0
        for j in range(i+1, len(tokens)):
            if tokens[j] == ["punct", "("]:
                depth += 1
            elif tokens[j] == ["punct", ")"]:
                depth -= 1
                if depth == 0:
                    signature.append(tokens[i:j+1])
                    break
    return signature


COMMENT_KINDS = {"T_COMMENT", "T_DOC_COMMENT"}


def fixture_markers(sources):
    """Find literal, single-line PHP comment boundaries read by test tools.

    Current fixtures use quoted comment prefixes for route slicing. A
    marker's presence and position relative to code are part of that
    fixture contract, unlike ordinary explanatory prose. Only current
    tracked tool source is inspected; no application code is executed.
    """
    pattern = re.compile(r"""([\x27\x22])((?:\\n[ \t]*)?(?://|/\*)[^\r\n]*?)\1""")
    markers = set()
    for source in sources.values():
        for match in pattern.finditer(source):
            marker = match.group(2)
            # Existing fixture literals may require a newline immediately
            # before the comment (including an exact indentation, if any).
            # Decode only this observed prefix, not arbitrary source escapes.
            marker = re.sub(r"^\\n", "\n", marker)
            comment = marker.lstrip("\n \t")
            if comment[2:].strip():
                markers.add(marker)
    return markers


def comment_marker_signature(tokens, markers):
    result = []
    position = 0
    previous = ""
    ordered = sorted(markers)
    for kind, value in tokens:
        if kind in COMMENT_KINDS:
            for marker in ordered:
                # A fixture slices raw source, not just executable tokens.
                # Distinguish a boundary at the start of a comment token
                # from the same literal embedded in a surrounding comment.
                # Anchored markers can span preceding whitespace/open tags.
                comment = marker.lstrip("\n \t")
                prefix = marker[:len(marker) - len(comment)]
                count = value.count(marker)
                if value.startswith(comment) and previous.endswith(prefix):
                    # A line-comment prefix may retain harmless trailing prose.
                    # A consumed block comment has its own lexical extent.
                    result.append((position, marker, kind, "start",
                                   value if value.startswith("/*") else None))
                    if not prefix:
                        count -= 1
                # Embedded occurrences are unusual. Retain their actual
                # enclosing token, since a raw slice can start or end inside
                # that comment even when the executable position is unchanged.
                if count:
                    result.append((position, marker, kind, "embedded", count, value))
        elif kind != "T_WHITESPACE":
            position += 1
        previous = value
    return result


def executable_tokens(tokens):
    return [[kind, value.strip(" \t\n\r\0\x0b") if kind == "T_OPEN_TAG" else value]
            for kind, value in tokens
            if kind not in COMMENT_KINDS and kind != "T_WHITESPACE"]


def classify(changed, get_before, get_after, runtime, *, fixture_sources=None):
    """Return proven inert edits and catalog-only literal changes.

    New/deleted files, parse failures or changed structure remain normal
    impact changes. No application PHP is evaluated by the classifier.
    """
    candidates = [(status, p) for status, p in changed or []
                  if status == "M" and p in runtime and p.endswith(".php")]
    if not candidates:
        return {}, {}, set()
    payload = {}
    for _, p in candidates:
        payload["old:" + p] = get_before(p)
        payload["new:" + p] = get_after(p)
    markers = fixture_markers(fixture_sources or {})
    tokens = tokenize(payload, comments=bool(markers))
    inert = {}
    copy = {}
    presentation = set()
    for _, p in candidates:
        old, new = tokens.get("old:" + p), tokens.get("new:" + p)
        if old is None or new is None:
            presentation.add(p)
            continue
        marker_changed = comment_marker_signature(old, markers) != comment_marker_signature(new, markers)
        old = executable_tokens(old)
        new = executable_tokens(new)
        if old == new and not marker_changed and not any(t[0] == "T_LINE" for t in old):
            inert[p] = "php_trivia"
        elif p in CATALOGS and not marker_changed:
            keys = compare_catalog(old, new)
            if keys is not None:
                copy[p] = keys
        elif presentation_signature(old) != presentation_signature(new):
            presentation.add(p)
    return inert, copy, presentation
