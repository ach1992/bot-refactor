#!/usr/bin/env python3
"""Generate the additive schema plan for the separately authorized upgrade.
No connection to, or modification of, any database.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def statements(from_rc1: bool=False, from_qa_broadcast: bool=False) -> list[str]:
    from broadcast_252_schema_plan import pre_cutover_schema
    source = pre_cutover_schema()
    def table(name: str) -> str:
        m = re.search(r"^CREATE TABLE `" + re.escape(name) + r"` \(\n.*?^\) ENGINE=.*?;", source, re.M | re.S)
        if not m:
            raise ValueError("missing canonical table: " + name)
        return m.group()
    def additions(table_name, names):
        ddl=table(table_name)
        clauses=[]
        for name in names:
            m=re.search(r"^  ((?:(?:CONSTRAINT|UNIQUE KEY|KEY) )?`"+name+r"` [^\n]+?)(?:,)?$", ddl, re.M)
            if not m:
                raise ValueError("missing canonical addition: "+name)
            clauses.append("ADD " + ("" if m[1].startswith(("CONSTRAINT ","UNIQUE KEY ","KEY ")) else "COLUMN ") + m[1])
        return "ALTER TABLE `"+table_name+"` "+", ".join(clauses)+";"
    # The exact pre-correction QA schema already has the recipient journal.
    # Replace its check atomically while retaining all existing recipient rows.
    broadcast_delta = [
        "ALTER TABLE broadcast_recipients DROP CONSTRAINT ck_broadcast_delivery_state, " +
        additions("broadcast_recipients",["content_fidelity","ck_broadcast_delivery_state","ck_broadcast_content_fidelity"]).removeprefix("ALTER TABLE `broadcast_recipients` "),
    ]
    buttons_delta=[additions("send_list",["button_definition","copy_origin"]), additions("bc_messages",["reply_markup"]),
        additions("bc_jobs",["replacement_markup","unknown_markup_cnt"])]
    broadcast_delta+=buttons_delta
    if from_qa_broadcast:
        return broadcast_delta
    if from_rc1:
        return [additions("users",["marketing_reenabled_by","ck_users_marketing_reenabled"]), *broadcast_delta]
    return [
        table("customer_segments"),
        table("promotion_admin_drafts"),
        additions("discounts",["rule_mode","title","rule_config","starts_at","ends_at","priority","enabled_at","ended_at",
            "idx_discount_mode_active","ck_discount_mode","ck_discount_rule_config","ck_discount_schedule"]),
        # Extend the original service journal without dropping its evidence
        # or FK. Existing entries get a surrogate identity and keep their
        # original unique (rule, service) coordinates.
        "ALTER TABLE `discount_redemptions` MODIFY `service_operation_id` bigint(20) unsigned DEFAULT NULL, "
        "DROP PRIMARY KEY, ADD COLUMN `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT, ADD PRIMARY KEY (`id`);",
        additions("discount_redemptions",["wallet_pay_id","gift_message_id","wallet_owner_row_id","wallet_facts","wallet_entry_id",
            "uq_discount_service","uq_discount_wallet_pay","uq_discount_gift_message","uq_discount_wallet_entry",
            "fk_discount_redemption_wallet_pay","fk_discount_redemption_wallet_entry","ck_discount_redemption_source"]),
        additions("send_list",["audience_snapshot","audience_frozen_at","confirmed_by","delivery_purpose","history_summary","ck_broadcast_delivery_purpose","ck_broadcast_history_summary",
            "ck_broadcast_snapshot_json","ck_broadcast_frozen_owner"]),
        table("broadcast_automations"),
        table("broadcast_automation_members"),
        additions("send_list",["automation_id","occurrence_at","automation_actor_row_id","automation_draft_config","draft_revision","draft_create_key","edit_automation_id","ck_broadcast_automation_draft","tracking_seconds","attribution_seconds","ck_broadcast_tracking","uq_broadcast_occurrence","fk_broadcast_occurrence_rule","ck_broadcast_occurrence","uq_broadcast_draft_create","uq_broadcast_rule_edit","fk_broadcast_rule_edit","ck_broadcast_rule_edit"]),
        table("broadcast_ad_entries"),
        table("broadcast_ad_attributions"),
        table("broadcast_recipients"),
        table("broadcast_history_cleanup"),
        *buttons_delta,
        additions("users",["marketing_consent","marketing_revision","marketing_changed_at","marketing_reenabled_by","ck_users_marketing_preference","ck_users_marketing_reenabled"]),
    ]

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group()
    group.add_argument("--from-rc1",action="store_true",help="Additive deltas from exact installed b5d82af8 RC1")
    group.add_argument("--from-qa-broadcast",action="store_true",help="Broadcast delta from exact pre-correction QA a56c06d0")
    args=p.parse_args()
    source="a56c06d0 QA" if args.from_qa_broadcast else "b5d82af8 RC1" if args.from_rc1 else "v0.12.7"
    print("-- Review only; separately authorized migration from verified "+source+".")
    print("\n\n".join(statements(args.from_rc1,args.from_qa_broadcast)))
