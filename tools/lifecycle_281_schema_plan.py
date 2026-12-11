#!/usr/bin/env python3
"""Emit the additive lifecycle transition from the exact v0.13.4 schema.

No database connection. Deployment of the reviewed plan is separately
authorized. Older instances first require their own verified migration.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def statements() -> list[str]:
    from broadcast_252_schema_plan import pre_cutover_schema
    source = pre_cutover_schema()
    def add_columns(table: str, names: tuple[str, ...]) -> str:
        ddl = re.search(r"^CREATE TABLE `" + table + r"` \(\n.*?^\) ENGINE=.*?;", source, re.M | re.S)
        if not ddl:
            raise ValueError("missing canonical " + table)
        clauses = []
        for name in names:
            match = re.search(r"^  ((?:(?:CONSTRAINT|KEY) )?`" + name + r"` [^\n]+?)(?:,)?$", ddl[0], re.M)
            if not match:
                raise ValueError("missing canonical addition: " + name)
            line = match[1]
            clauses.append("ADD " + ("" if line.startswith(("CONSTRAINT ", "KEY ")) else "COLUMN ") + line)
        return "ALTER TABLE `" + table + "` " + ", ".join(clauses) + ";"
    broadcast = add_columns("send_list", ("ad_compacted_ack", "ad_compacted_touched", "discarded_not_after", "ck_broadcast_ad_compacted"))
    actions = add_columns("bc_jobs", ("body_source_action_id", "idx_bc_body_source", "fk_bc_body_source", "ck_bc_body_source"))
    reports = add_columns("payment_followup_intents", ("body_source_intent_id", "idx_followup_body_source", "fk_followup_body_source", "ck_followup_body_source"))
    queue = re.search(r"^CREATE TABLE `storage_maintenance` \(\n.*?^\) ENGINE=.*?;", source, re.M | re.S)
    if not queue:
        raise ValueError("missing storage maintenance journal")
    # Observe legacy revision-bearing never-admitted discard markers at
    # migration time, not at their unproven historical creation/closure.
    # The worker revalidates all original facts and reference absence.
    observe = ("UPDATE `send_list` SET `discarded_not_after`=UTC_TIMESTAMP(6) "
               "WHERE `state`=4 AND `draft_revision` REGEXP '^[0-9a-f]{32}$' "
               "AND `audience_frozen_at` IS NULL AND `created_at`<=CURRENT_TIMESTAMP "
               "AND `discarded_not_after` IS NULL;")
    return [broadcast, actions, reports, queue[0], observe]

if __name__ == "__main__":
    print("-- Review only; separately authorized additive transition from v0.13.4.")
    print("\n\n".join(statements()))
