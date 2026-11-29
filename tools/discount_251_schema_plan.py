#!/usr/bin/env python3
"""Print the reviewed additive #251 DDL; never connect to or mutate a database.

Only for a separately authorized transfer from the verified v0.12.5 shape.
The fresh-install schema remains the single source of table definitions.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def statements() -> list[str]:
    source = (ROOT / "database/current-schema.sql").read_text()
    def table(name: str) -> str:
        m = re.search(r"^CREATE TABLE `" + re.escape(name) + r"` \(\n.*?^\) ENGINE=.*?;", source, re.M | re.S)
        if not m:
            raise ValueError("missing canonical table: " + name)
        return m.group()
    rule = table("discounts")
    column = re.search(r"^  (`archived_at` [^\n]+),$", rule, re.M)
    index = re.search(r"^  (KEY `idx_discount_code` [^\n]+)$", rule, re.M)
    if column is None or index is None:
        raise ValueError("missing canonical discount addition")
    return ["ALTER TABLE `discounts` ADD COLUMN " + column[1] + ", ADD " + index[1] + ";",
            table("discount_redemptions"), table("discount_allowance_adjustments")]


if __name__ == "__main__":
    print("-- Review only; apply separately after preflight/backup/maintenance approval.")
    print("\n\n".join(statements()))
