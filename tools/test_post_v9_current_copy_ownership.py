#!/usr/bin/env python3
"""Current-only PHP message ownership audit; no bot/bootstrap/DB/network.

The standalone browser-login copy and source-owned Telegram/admin/financial
text must live in the two existing audience catalogs. An isolated PHP CLI
reads only declarative payment-field metadata and catalog values; runtime
business flows, stored user content and native provider effects are not run.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
import re
import subprocess

import package_current

ROOT = Path(__file__).resolve().parents[1]
AUDIENCES = ("messages/fa/user.php", "messages/fa/admin.php")
DYNAMIC_PREFIXES = {
    "payment_settings.api.",
    "payment_settings.api.field.",
    "payment_settings.api.hint.",
    "legacy_messages.",
    "legacy_buttons.",
    "broadcast.auto.",
    "broadcast.composer.",
    "broadcast.composer.type_",
    "broadcast.composer.unit_",
    "payment.promotions.pattern_preset_",
}
KNOWN_NONCOPY = {
    # Locale-specific numeric input parsing, never user-facing copy.
    # Exact plan input grammar: only the recognized Persian unit suffixes.
    *(("src/Plans/Units.php", repr(suffix)) for suffix in
      ("روز","ساعت","گیگ","گیگابایت","گیگ بایت","مگ","مگابایت","مگ بایت")),
    ("src/Finance/GatewayRuleAdmin.php", "'۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'"),
    ("src/Finance/GatewayRuleAdmin.php", r"'/\A[0-9]{1,3}(?:[,٬][0-9]{3})+\z/uD'"),
    ("src/Finance/GatewayRuleAdmin.php", "'٬'"),
    ("settings/jdf.php", "'٫'"),  # PHP date locale decimal separator
    ("src/Finance/GatewayRuleAdmin.php", r"'/[\\s,،]+/u'"),  # separator regex
}
LITERAL = re.compile(r"""(?<![A-Za-z0-9_])\\?achbotMessage(?:Html)?\s*\(\s*(['"])([^'"]+)\1""")
MAIN_KEY = re.compile(r"""\$mainValues\[['"]([^'"]+)['"]\]""")
BUTTON_KEY = re.compile(r"""\$buttonValues\[['"]([^'"]+)['"]\]""")
PERSIAN = re.compile(r"[\u0600-\u06ff]")


def check(value: bool, name: str) -> None:
    if not value:
        raise AssertionError(name)


def loaded_catalog() -> dict[str, dict]:
    raw = subprocess.check_output(
        ["php", "-n", "-r",
         'require "messages/loader.php";echo json_encode(achbotMessageCatalog(),'
         "JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);"],
        cwd=ROOT,
    )
    return json.loads(raw)


def assert_no_duplicate_source_keys(path: Path) -> None:
    source = path.read_text()
    topics = re.finditer(
        r"(?ms)^    '([^']+)' => \[\n(.*?)^    \],\n", source
    )
    for topic in topics:
        keys = re.findall(r"^        '([^']+)'\s*=>", topic.group(2), re.M)
        check(len(keys) == len(set(keys)),
              "duplicate_topic_key:" + path.name + ":" + topic.group(1))


def classify_keys(source: str) -> tuple[set[str], set[str]]:
    literal = set()
    dynamic = set()
    for match in LITERAL.finditer(source):
        key = match.group(2)
        if source[match.end():].lstrip().startswith("."):
            dynamic.add(key)
        else:
            literal.add(key)
    return literal, dynamic


def classify_unowned_copy(tokens: list[dict]) -> tuple[list[str], int]:
    violations = []
    standalone_web = 0
    for item in tokens:
        if item.get("kind") not in ("T_CONSTANT_ENCAPSED_STRING", "interpolated"):
            continue
        raw = item.get("raw", "")
        if not PERSIAN.search(raw):
            continue
        path = item["path"]
        if path == "index.php":
            standalone_web += 1
        elif path == "src/Updater/Panel.php":
            # The independent recovery surface explicitly owns its minimal
            # copy (AGENTS.md); it must work without a bot catalog/bootstrap.
            continue
        elif (path, raw) not in KNOWN_NONCOPY:
            violations.append(f"{path}:{item['line']}:{raw[:120]}")
    return violations, standalone_web


def assert_bound(literal: set[str], all_keys: set[str]) -> None:
    check(literal <= all_keys,
          "missing_literal_copy:" + str(sorted(literal - all_keys)[:12]))



def php_function(source: str, name: str) -> str:
    match = re.search(r"(?ms)^function " + re.escape(name) +
                      r"\([^;]*\)\s*(?::\s*\??[A-Za-z0-9_\\]+)?\s*\{.*?^\}", source)
    check(match is not None, "unresolved_php_function:" + name)
    return match.group(0)


def php_literals(source: str) -> set[str]:
    return set(re.findall(r"""['"]([a-zA-Z0-9_]+)['"]""", source))


def finite_dynamic_keys(sources: dict[str, str]) -> set[str]:
    """Follow source-proven finite producer domains, never prefix wildcards."""
    bot_toggles=php_function(sources["config.php"],"achbotBotToggleDefinitions")
    labels=re.findall(r"'label'\s*=>\s*'([^']+)'",bot_toggles)
    check(len(labels)==18 and len(set(labels))==18,"current_bot_toggle_labels")
    # API receipt labels are now literal catalog references.
    keys: set[str] = set(labels)

    admin = sources["src/Finance/PaymentApiAdmin.php"]
    rows = php_function(admin, "achbotPaymentApiAdminRows")
    page = php_function(admin, "achbotPaymentApiAdminPage")
    prompt = php_function(admin, "achbotPaymentApiAdminPrompt")
    for fn in (rows, page):
        check(re.search(r"\$suffix\s*=\s*\$sms\s*\?\s*'sms'\s*:\s*'gift'", fn)
              is not None, "payment_api_method_suffix_not_finite")
        check("bank_transfer" in fn and "gift_card" in fn,
              "payment_api_method_guard_changed")
    suffixes = re.findall(
        r"""achbotMessage\(\s*'payment_settings\.api\.'\s*\.\s*\$suffix"""
        r"""\s*\.\s*'_([a-z_]+)'""", rows + page)
    check(len(suffixes) == 4 and len(set(suffixes)) == 4,
          "payment_api_dynamic_suffix_inventory_changed")
    keys |= {"payment_settings.api." + method + "_" + suffix
             for method in ("sms", "gift") for suffix in suffixes}

    # Both functions are source-only declarative/validation code. Read the
    # actual field map and schema-supported fields, not unrelated identifiers.
    check("achbotPaymentApiAdminIsField($field)" in page and
          "achbotPaymentApiAdminIsField($field)" in prompt,
          "payment_api_field_reachability_guard_missing")
    check("achbotMessage('payment_settings.api.field.'.$urlField)" in page and
          "achbotMessage('payment_settings.api.field.'.$field)" in page and
          "achbotMessage('payment_settings.api.field.'.$field)" in prompt and
          "achbotMessage('payment_settings.api.hint.'.$field)" in prompt,
          "payment_api_field_or_hint_dispatch_changed")
    php = ('require "src/Finance/PaymentApiAdmin.php";'
           'echo json_encode([achbotPaymentApiAdminFieldMap(),'
           'achbotPaymentEvidenceSettingFields()],JSON_THROW_ON_ERROR);')
    field_map, eligible = json.loads(subprocess.check_output(
        ["php", "-n", "-r", php], cwd=ROOT
    ))
    fields = set(field_map) & set(eligible)
    check(fields and all(meta[0] in ("bank_transfer", "gift_card")
                         for key, meta in field_map.items() if key in fields),
          "payment_api_field_mapping_invalid")
    keys |= {"payment_settings.api." + prefix + field
             for prefix in ("field.", "hint.") for field in fields}
    composer = sources["src/Broadcast/ComposerRoutes.php"]
    view=php_function(composer,"achbotBroadcastWorkingView")
    check("achbotMessage('broadcast.composer.'.$key)" in view,"broadcast_field_label_sink")
    keys |= {"broadcast.composer."+field for field in re.findall(r"\$msg\('([a-z_]+)'\)",view)}
    modes=re.search(r"foreach \(\[(.*?)\] as \$choice=>\$label\)",view,re.S)
    check(modes is not None and "achbotMessage('broadcast.auto.'.$label)" in view,"broadcast_mode_label_sink")
    keys |= {"broadcast.auto."+field for field in re.findall(r"=>'([a-z_]+)'",modes.group(1))}
    duration=php_function(composer,"achbotBroadcastWorkingDurations")
    check("achbotMessage('broadcast.composer.unit_'.$unit)" in view and
          "achbotMessage('broadcast.composer.unit_'.$e['unit'])" in view,"broadcast_unit_label_sinks")
    keys |= {"broadcast.composer.unit_"+unit for unit in re.findall(r"'([a-z_]+)'\s*=>\s*[0-9]+",duration)}
    content=sources["src/Broadcast/Content.php"]
    normal=php_function(content,"achbotBroadcastContentFields")
    copy=php_function(content,"achbotBroadcastCopyCandidate")
    types=re.search(r"in_array\(\$type,\[(.*?)\],true\)",normal,re.S)
    copies=re.search(r"in_array\(\$candidate\['kind'\]\?\?null,\[(.*?)\],true\)",copy,re.S)
    check(types is not None and copies is not None and
          "achbotMessage('broadcast.composer.type_'.$job['type'])" in composer,
          "broadcast_content_type_label_sink")
    keys |= {"broadcast.composer.type_"+kind for kind in php_literals(types.group(1))|php_literals(copies.group(1))}
    registry=php_function(sources["src/Broadcast/Buttons.php"],"achbotBroadcastButtonRegistry")
    check("achbotMessage($descriptor['label'])" in view and
          "achbotMessage(achbotBroadcastButtonRegistry()[$button['kind']]['label'])" in composer,
          "broadcast_button_registry_label_sinks")
    keys |= set(re.findall(r"'label'\s*=>\s*'([^']+)'",registry))
    # The preset editor derives callback IDs and catalog labels from the
    # same finite, pure authoring function. Evaluate that actual producer
    # across its supported modes; do not accept arbitrary prefix matches.
    preset_view=php_function(sources["src/Finance/PromotionPatternEditor.php"],
                             "achbotPromoPatternView")
    check("foreach (achbotPromotionPatternPresets($d) as $name=>$preset)" in preset_view and
          "achbotMessage('payment.promotions.pattern_preset_'.$name)" in preset_view,
          "promotion_preset_label_sink_changed")
    presets=php_function(sources["src/Finance/PromotionEditor.php"],
                         "achbotPromotionPatternPresets")
    modes=json.loads(subprocess.check_output([
        "php", "-n", "-r", presets + "\n" +
        "foreach (['campaign','coupon','reward','topup','gift','segment'] as $mode) "
        "$result[$mode]=array_keys(achbotPromotionPatternPresets(['mode'=>$mode]));"
        "echo json_encode($result,JSON_THROW_ON_ERROR);"],cwd=ROOT))
    check(all(modes[mode] for mode in ('campaign','coupon','reward','topup')) and
          not modes['gift'] and not modes['segment'],"promotion_preset_modes")
    names={name for values in modes.values() for name in values}
    check(all(re.fullmatch(r"[a-z_]+",name) for name in names),
          "promotion_preset_callback_identity")
    keys |= {"payment.promotions.pattern_preset_"+name for name in names}
    return keys


def indirect_legacy_keys(sources: dict[str, str],
                         scans: dict[str, dict] | None = None) -> dict[str, set[str]]:
    """Resolve finite producer domains for dynamic *direct* catalog consumers.

    No global mutable message/button maps are read by the current runtime.
    A coincidental quoted short name does not prove a catalog consumer.
    """
    if scans is None:
        scans = source_call_inventory(sources)
    config = php_function(scans["config.php"]["clean"], "getAdminKeys")
    mapping = re.search(r"\$rows\s*=\s*\[(.*?)\];\s*\$keyboard", config, re.S)
    check(mapping is not None and
          "achbotMessage('legacy_buttons.'.$key)" in config,
          "admin_button_menu_key_binding_changed")
    admin_buttons = set(re.findall(
        r"""\[\s*'([a-z_]+)'\s*,\s*'[^']+'\s*\]""", mapping.group(1)))
    admin_buttons -= {"__review", "gateway_rules_settings"}
    check(admin_buttons, "admin_button_menu_empty")

    # The actual finite prompt selector is in the route body, not the
    # report helper. Verify the route sink and its source-local producer.
    wallet_route = scans["src/Finance/Routes/AdminWallet.php"]["clean"]
    modes = re.search(r"\$achbotWalletModes\s*=\s*\[(.*?)\];", wallet_route, re.S)
    check(modes is not None and
          "sendMessage(\\achbotMessage('legacy_messages.'.$prompt), null, 'HTML')" in wallet_route,
          "admin_wallet_prompt_binding_changed")
    wallet_prompts = set(re.findall(
        r"""'[^']+'\s*=>\s*\[\s*'[^']+'\s*,\s*'[^']+'\s*,\s*'([^']+)'\s*\]""",
        modes.group(1)))
    check(wallet_prompts, "admin_wallet_prompt_set_empty")

    receipts = scans["src/Finance/ReceiptHelpers.php"]["clean"]
    manual = php_function(receipts, "achbotManualReceiptPrompt")
    match = re.search(r"\$key\s*=\s*match\s*\(\s*\$method\s*\)\s*\{(.*?)\};",
                      manual, re.S)
    check(match is not None and
          "return \\achbotMessage('legacy_messages.'.$key)" in manual,
          "manual_receipt_prompt_binding_changed")
    receipt_prompts = set(re.findall(
        r"""=>\s*'([a-z_]+)'""", match.group(1)))
    check(receipt_prompts, "manual_receipt_prompt_set_empty")

    # Both manual payment quote branches are finite and source-typed.
    quote = php_function(receipts, "achbotManualInvoiceText")
    templates = re.findall(
        r"""\?\s*'([^']+)'\s*:\s*'([^']+)'\s*\)\s*\)""",
        quote)
    check("achbotMessage('legacy_messages.'.($method === 'manual_trx'" in quote
          and "achbotMessage('legacy_messages.'.($method === 'gift_card'" in quote
          and len(templates) == 2,
          "manual_receipt_invoice_templates_changed")
    for pair in templates:
        receipt_prompts.update(pair)

    # A pure formatting routine takes a *local* map argument. No runtime
    # legacy mutable globals, indexed reads or writes may creep back.
    for path, code in sources.items():
        check(not scans[path]["global_aliases"],
              "legacy_global_alias_reintroduced:" + path)
        if path == "src/Presentation/Text.php":
            continue
        check(re.search(r"\$(?:mainValues|buttonValues|mainVAlues)\b",
                        scans[path]["clean"]) is None,
              "global_legacy_map_reintroduced:" + path)
    render = sources["src/Presentation/Text.php"]
    check("$mainValues[$key] = $value;" in render and
          "$mainValues[$key] = replacePlaceholders(" in render,
          "pure_presentation_map_changed")

    status = php_function(scans["src/Subscription/AccountDetails.php"]["clean"],
                          "getOrderStatusText")
    detail = scans["src/Subscription/AccountDetails.php"]["clean"]
    external = scans["src/Subscription/ExternalAccounts.php"]["clean"]
    check("array $traffic,string $serverType): string" in status and
          "achbotMessage('legacy_buttons.active')" in status and
          "achbotMessage('legacy_buttons.deactive')" in status and
          detail.count("getOrderStatusText($traffic,$serverType)") == 1 and
          detail.count("prepareOrderDetail($GLOBALS['connection'],$order,$botState,$provenRemote,$facts,false)") == 1 and
          detail.count("prepareOrderDetail($GLOBALS['connection'],$order,$botState,$provenRemote,[],true)") == 1 and
          re.search(r"getOrderStatusText\(\s*\$observation.{0,160}?\$match\['type'\]\)",
                    external, re.S) is not None,
          "subscription_status_direct_catalog_binding_changed")

    return {"legacy_buttons": admin_buttons | {"active", "deactive"},
            "legacy_messages": wallet_prompts | receipt_prompts}


@lru_cache(maxsize=4)
def _scan_php_calls(payload: bytes) -> dict[str, dict]:
    # PHP's tokenizer distinguishes executable calls from comments and strings.
    return json.loads(subprocess.check_output(
        ["php", "tools/catalog_message_calls.php"], input=payload, cwd=ROOT))


def source_call_inventory(sources: dict[str, str]) -> dict[str, dict]:
    payload = json.dumps(sources, ensure_ascii=False, sort_keys=True).encode()
    scans = _scan_php_calls(payload)
    check(set(scans) == set(sources), "source_call_inventory_incomplete")
    expected_indirect = {
        ("botRuntime.php", "$label"),
        ("messages/loader.php", "$key"),
        ("src/Finance/ReceiptHelpers.php", "$codeKey"),
        ("src/Finance/ReceiptHelpers.php", "$key"),
        ("src/Finance/AttentionMessages.php", "$key"),
        ("src/Broadcast/ComposerRoutes.php", "$key"),
        ("src/Broadcast/ComposerRoutes.php", "$label"),
        ("src/Purchase/Core.php", "$label"),
        ("src/Subscription/AccountDeletion.php", "$key"),
        ("src/Subscription/OrderManagement.php", "$key"),
    }
    actual_indirect = {(path, var) for path, row in scans.items()
                       for var in row["variables"]}
    check(actual_indirect == expected_indirect,
          "untraced_variable_message_sinks:" +
          str(sorted(actual_indirect ^ expected_indirect)))
    return scans


QUALIFIED = re.compile(r"""['"]([a-z][a-z0-9_]*\.[A-Za-z0-9_.]+)['"]""")


def finite_indirect_qualified_keys(scans: dict[str, dict]) -> set[str]:
    """Only values produced for actual achbotMessage($variable) consumers."""
    result = set()

    def assigned(code: str, variable: str, expected: int = 1) -> set[str]:
        expressions = re.findall(
            r"\$" + re.escape(variable) + r"\s*=\s*(.*?);", code, re.S)
        check(len(expressions) == expected,
              "qualified_key_producer_changed:" + variable)
        values = set().union(*(set(QUALIFIED.findall(expr))
                               for expr in expressions))
        check(bool(values), "qualified_key_producer_empty:" + variable)
        return values

    receipts = scans["src/Finance/ReceiptHelpers.php"]["clean"]
    for fn, var, consumer in (
        ("achbotManualGiftReviewText", "codeKey", "achbotMessageHtml($codeKey,"),
        ("achbotManualGiftRetryMessage", "key", "achbotMessage($key)"),
    ):
        body = php_function(receipts, fn)
        check(consumer in body, "qualified_receipt_key_sink_changed:" + fn)
        result.update(assigned(body, var))

    deletion = scans["src/Subscription/AccountDeletion.php"]["clean"]
    check(deletion.count("alert(\\achbotMessage($key),true)") == 2,
          "qualified_delete_key_sink_changed")
    matches = re.findall(
        r"\$key\s*=\s*match\(\$deleteOutcome\)\s*\{.*?\}\s*;",
        deletion, re.S)
    check(len(matches) == 2, "qualified_delete_producers_changed")
    for expression in matches:
        result.update(QUALIFIED.findall(expression))

    management = scans["src/Subscription/OrderManagement.php"]["clean"]
    check("alert(\\achbotMessage($key),true)" in management,
          "qualified_management_key_sink_changed")
    producer = re.search(r"\$key\s*=\s*\$correct\s*&&.*?;", management, re.S)
    check(producer is not None, "qualified_management_producer_changed")
    result.update(QUALIFIED.findall(producer.group()))

    composer = scans["src/Broadcast/ComposerRoutes.php"]["clean"]
    approval = php_function(composer,"achbotBroadcastWorkingPreviewView")
    check("achbotMessage($label)" in approval,"broadcast_approval_label_sink")
    result.update(assigned(approval,"label"))
    handler = php_function(composer,"achbotBroadcastWorkingHandle")
    check(handler.count("achbotMessage($key)")==2,"broadcast_error_key_sinks")
    result.update(assigned(handler,"key"))
    shortcut=php_function(scans["src/Purchase/Core.php"]["clean"],"achbotCataloguePlanShortcut")
    check("achbotMessage($label)" in shortcut,"direct_plan_label_sink")
    modes=re.search(r"foreach \(\[(.*?)\] as \$m=>\$label\)",shortcut,re.S)
    check(modes is not None,"direct_plan_mode_producer")
    result.update(QUALIFIED.findall(modes.group(1)))

    gateway = scans["src/Finance/AttentionMessages.php"]["clean"]
    check("foreach ($optional as [$key,$param,$value])" in gateway and
          "achbotMessageHtml($key," in gateway and
          "$gatewayFitCase($body,$optional,$footer)" in gateway,
          "qualified_gateway_optional_sink_changed")
    optional = re.search(r"\$optional\s*=\s*\[(.*?)\];", gateway, re.S)
    check(optional is not None, "qualified_gateway_optional_producer_changed")
    result.update(re.findall(
        r"""\[\s*['"]([a-z][a-z0-9_]*\.[A-Za-z0-9_.]+)['"]\s*,""",
        optional.group(1)))
    check({"automatic_gateway_review.plan",
           "payment.api_payment.code_used_retry",
           "subscription.account_deletion.no_dont_delete.alert.9347ccc8b0",
           "subscription.service_plan_correction.get_only"} <= result,
          "qualified_indirect_source_reachability_lost")
    return result


def unresolved_copy_orphans(groups: dict[str, dict],
                            sources: dict[str, str]) -> list[str]:
    scans = source_call_inventory(sources)
    finite = finite_dynamic_keys(sources)
    indirect = indirect_legacy_keys(sources, scans)
    qualified = set().union(*(set(row["literal"]) for row in scans.values()))
    qualified.update(finite_indirect_qualified_keys(scans))
    qualified.update(finite)
    contexts = set().union(*(set(row["context"]) for row in scans.values()))
    check(contexts == {
        "start_message", "user_welcome_message", "reached_main_menu",
        "banned", "join_channel_message", "send_config_uuid",
        "agency_request_declined", "new_member_joined",
    }, "context_message_producer_inventory_changed:" + str(sorted(contexts)))
    helper = php_function(scans["src/Admin/InstanceContent.php"]["clean"],
                          "achbotInstanceContextMessage")
    check("achbotMessage('legacy_messages.'.$key)" in helper and
          "achbotInstanceMessage($state,$key,$actor)" in helper and
          "replacePlaceholders(" in helper and
          "achbotInstanceContextMessage($key)" in
          scans["messages/loader.php"]["clean"],
          "context_message_bindings_changed")
    qualified.update("legacy_messages." + key for key in contexts
                     if key not in ("start_message", "user_welcome_message",
                                    "reached_main_menu"))
    # Per-instance fields are not global editable catalog keys.
    orphans = []
    for topic, entries in groups.items():
        for key in entries:
            name = topic + "." + key
            used = name in qualified or key in indirect.get(topic, set())
            if not used:
                orphans.append(name)
    return sorted(orphans)


def main() -> None:
    check(sorted(path.relative_to(ROOT).as_posix() for path in
                 (ROOT / "messages/fa").glob("*.php")) == sorted(AUDIENCES),
          "two_editable_audience_files")
    for file in AUDIENCES:
        assert_no_duplicate_source_keys(ROOT / file)
    groups = loaded_catalog()
    all_keys = {topic + "." + key for topic, entries in groups.items()
                for key in entries}
    sources = {
        file: (ROOT / file).read_text()
        for file in package_current.members()
        if file.endswith(".php") and file not in AUDIENCES
    }
    scans = source_call_inventory(sources)
    literal = set().union(*(set(row["literal"]) for row in scans.values()))
    dynamic = set().union(*(set(row["dynamic"]) for row in scans.values()))
    finite_proof = finite_dynamic_keys(sources)
    assert_bound(literal | finite_proof, all_keys)
    # These source-owned administrative topics are fully statically bound;
    # a new orphan here should be treated as retired rather than stockpiled.
    for topic in ("admin_settings", "plans"):
        orphans = {topic + "." + key for key in groups[topic]} - literal - finite_proof
        check(not orphans, "orphan_static_catalog:" + str(sorted(orphans)[:12]))
    check(dynamic == DYNAMIC_PREFIXES, "unexpected_dynamic_copy_key:" +
          str(sorted(dynamic ^ DYNAMIC_PREFIXES)))
    check(all(any(key.startswith(prefix) for key in all_keys)
              for prefix in DYNAMIC_PREFIXES), "dynamic_prefix_no_catalog_entries")
    main_keys = set().union(*(set(row["main_indexes"]) for row in scans.values()))
    button_keys = set().union(*(set(row["button_indexes"]) for row in scans.values()))
    missing_main = main_keys - set(groups["legacy_messages"])
    check(not main_keys and not button_keys,
          "global_legacy_catalog_index_reintroduced:" +
          str(sorted(main_keys | button_keys)))
    check(button_keys <= set(groups["legacy_buttons"]),
          "buttonValues_unknown_source")
    check({"manual_payment.api_payment.status_review",
           "manual_payment.api_payment.code_used"} <= set(scans["src/Finance/ApiPayments.php"]["literal"]),
          "manual_status_literal_provenance_lost")
    check({"payment_settings.api.sms_verify",
           "payment_settings.api.gift_guidance",
           "payment_settings.api.field.smsApiUrl",
           "payment_settings.api.hint.giftApiSecret"} <= finite_proof,
          "legitimate_dynamic_source_provenance_lost")
    check({"payment.promotions.pattern_preset_order_value",
           "payment.promotions.pattern_preset_renew_every",
           "payment.promotions.pattern_preset_early_streak",
           "payment.promotions.pattern_preset_topup_repeat"} <= finite_proof,
          "promotion_preset_source_provenance_lost")
    legacy_proof = indirect_legacy_keys(sources, scans)
    check({"increase_wallet", "create_account", "active", "deactive"} <=
          legacy_proof["legacy_buttons"] and
          {"enter_increase_amount", "please_send_usdt_image",
           "brw_cart_to_cart_trx"} <= legacy_proof["legacy_messages"],
          "legitimate_indirect_source_provenance_lost")
    orphans = unresolved_copy_orphans(groups, sources)
    check(not orphans, "unused_current_catalog_keys:" + str(orphans[:15]))
    fake_groups = {**groups, "fake_topic": {"ghost_message": "کپی قدیمی"}}
    check(unresolved_copy_orphans(fake_groups, sources) ==
          ["fake_topic.ghost_message"], "orphan_copy_negative")
    # The previous auditor treated arbitrary keys under accepted prefixes as
    # used and confused unrelated payment-method/SQL field names with UI copy.
    prefix_probe = {**groups, "payment_settings": {
        **groups["payment_settings"],
        "api.zz_fake_never_referenced_9271": "موجود نیست"}}
    check(unresolved_copy_orphans(prefix_probe, sources) ==
          ["payment_settings.api.zz_fake_never_referenced_9271"],
          "dynamic_prefix_orphan_negative")
    preset_probe = {**groups, "payment": {
        **groups["payment"], "promotions.pattern_preset_zz_fake": "موجود نیست"}}
    check(unresolved_copy_orphans(preset_probe, sources) ==
          ["payment.promotions.pattern_preset_zz_fake"],
          "promotion_preset_orphan_negative")
    try:
        assert_bound(finite_proof, all_keys - {"payment.promotions.pattern_preset_renew_every"})
    except AssertionError as error:
        check("pattern_preset_renew_every" in str(error),"promotion_preset_missing_key_wrong_failure")
    else:
        raise AssertionError("promotion_preset_missing_key_not_rejected")
    unit_probe = {**groups, "plan_units": {
        **groups["plan_units"], "not_a_unit": "موجود نیست"}}
    check(unresolved_copy_orphans(unit_probe, sources) ==
          ["plan_units.not_a_unit"], "plan_unit_orphan_negative")
    alias_probe = {**groups, "legacy_buttons": {
        **groups["legacy_buttons"], "spam_info": "موجود نیست"}}
    check(unresolved_copy_orphans(alias_probe, sources) ==
          ["legacy_buttons.spam_info"], "unrelated_alias_orphan_negative")
    restored_monitoring = {**groups, "manual_payment": {
        **groups["manual_payment"],
        "api_payment.status_monitoring": "تست"}}
    expected_orphan = ["manual_payment.api_payment.status_monitoring"]
    check(unresolved_copy_orphans(restored_monitoring, sources) == expected_orphan,
          "qualified_orphan_current_negative")
    shadow_alias = dict(sources)
    shadow_alias["src/Admin/Access.php"] += (
        "\n$GLOBALS['mainValues']['cancel'] ?? null;\n")
    try:
        unresolved_copy_orphans(groups, shadow_alias)
    except AssertionError as error:
        check("legacy_global_alias_reintroduced" in str(error),
              "legacy_alias_negative_wrong_failure")
    else:
        raise AssertionError("legacy_global_alias_escaped_detection")
    comment_only = dict(sources)
    comment_only["src/Admin/Access.php"] += (
        "\n// $GLOBALS['mainValues']['cancel'] is not executable.\n")
    check(not unresolved_copy_orphans(groups, comment_only),
          "legacy_global_alias_comment_false_positive")

    for injected in (
        "// unrelated: 'manual_payment.api_payment.status_monitoring'\n",
        "$unused = 'manual_payment.api_payment.status_monitoring';\n",
    ):
        unrelated = dict(sources)
        unrelated["src/Finance/ReceiptHelpers.php"] += "\n" + injected
        check(unresolved_copy_orphans(restored_monitoring, unrelated) == expected_orphan,
              "unrelated_qualified_reference_false_negative")
    plan_menu = sources["config.php"].split("function getPlanDetailsKeys(", 1)[1].split(
        "// BEGIN create user and admin get order detail", 1
    )[0]
    check("pgPlanGroups" in plan_menu,
          "native_plan_selector_missing")
    paths = sorted(sources)
    tokens = json.loads(subprocess.check_output(
        ["php", "tools/catalog_tokens.php", "--all"], cwd=ROOT,
        input=json.dumps(paths).encode(),
    ))
    exceptions, web_literal_count = classify_unowned_copy(tokens)
    check(not exceptions, "uncatalogued_owned_PHP_copy:" + str(exceptions[:8]))
    # Verify the gate is sensitive to introduced copy/callback/missing-key.
    fake = [{"kind": "T_CONSTANT_ENCAPSED_STRING", "path": "src/Plans/Administration.php",
             "line": 1, "raw": "'متن خارج از کاتالوگ'"}]
    check(len(classify_unowned_copy(fake)[0]) == 1, "hardcoded_copy_negative")
    try:
        assert_bound(literal | {"bot.nonexistent_test_key"}, all_keys)
    except AssertionError:
        pass
    else:
        raise AssertionError("missing_key_negative_not_rejected")
    check(web_literal_count == 0, "uncatalogued_standalone_web_copy")
    recovery_panel=sources["src/Updater/Panel.php"]
    check("messages/loader.php" not in recovery_panel and
          "achbotMessage(" not in recovery_panel and
          "src/Updater/Preparation.php" in recovery_panel,
          "updater_panel_coupled_to_bot_catalog")
    check(len(classify_unowned_copy([dict(fake[0],path="src/Updater/Package.php")])[0])==1,
          "updater_nonpanel_copy_negative")
    check(not PERSIAN.search(sources["index.php"]),
          "index_inline_HTML_or_JS_copy_outside_catalog")
    check('placeholder="example@email.com"' not in sources["index.php"] and
          '<div class="logo">A</div>' not in sources["index.php"],
          "browser_ASCII_copy_not_catalogued")
    check({"web_login.page_title", "web_login.action_unknown",
           "web_login.email_example", "web_login.logo"} <= literal,
          "web_page_catalog_binding_missing")
    print(json.dumps({
        "complete": True, "status": "PASS",
        "scope": "current_bot_and_financial_php_source_owned_copy",
        "source_runtime_files": len(paths),
        "catalog_topics": len(groups),
        "catalog_entries": len(all_keys),
        "resolved_static_calls": len(literal),
        "dynamic_prefixes": len(dynamic),
        "legacy_main_keys": len(main_keys),
        "legacy_button_keys": len(button_keys),
        "uncatalogued_owned_php_literals": len(exceptions),
        "unreferenced_current_catalog_keys": len(orphans),
        "root_browser_login_php_literals_pending": 0,
        "standalone_browser_login_included": True,
        "network_calls": 0,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
