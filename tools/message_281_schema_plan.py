#!/usr/bin/env python3
"""Review-only constraint transition from v0.16.1.

No database connection. Preserve every existing row and the original FK.
The operator must authorize the target and fence all existing writers.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]

def statements():
    schema = (ROOT / "database/current-schema.sql").read_text()
    match = re.search(r"^  (CONSTRAINT `ck_followup_body_source` [^\n]+)$", schema, re.M)
    if not match:
        raise ValueError("missing canonical body source constraint")
    return ["ALTER TABLE payment_followup_intents DROP CONSTRAINT ck_followup_body_source, ADD " + match[1] + ";"]

if __name__ == "__main__":
    print("-- Review only: exact v0.16.1 baseline and separately authorized writer fence.")
    print("\n".join(statements()))
