#!/usr/bin/env python3
"""Emit the additive lifecycle transition from the exact v0.13.4 schema.

No database connection. Deployment of the reviewed plan is separately
authorized. Older instances first require their own verified migration.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def statements() -> list[str]:
    source = (ROOT / "database/current-schema.sql").read_text()
    ddl = re.search(r"^CREATE TABLE `send_list` \(\n.*?^\) ENGINE=.*?;", source, re.M | re.S)
    if not ddl:
        raise ValueError("missing canonical send_list")
    clauses = []
    for name in ("ad_compacted_ack", "ad_compacted_touched", "discarded_not_after", "ck_broadcast_ad_compacted"):
        match = re.search(r"^  ((?:CONSTRAINT )?`" + name + r"` [^\n]+?)(?:,)?$", ddl[0], re.M)
        if not match:
            raise ValueError("missing canonical addition: " + name)
        line = match[1]
        clauses.append("ADD " + ("" if line.startswith("CONSTRAINT ") else "COLUMN ") + line)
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
    return ["ALTER TABLE `send_list` " + ", ".join(clauses) + ";", queue[0], observe]

if __name__ == "__main__":
    print("-- Review only; separately authorized additive transition from v0.13.4.")
    print("\n\n".join(statements()))
