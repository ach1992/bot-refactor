#!/usr/bin/env python3
"""Review-only v0.13.6 phone transition for the approved legacy-OFF mapping.

Requires a separately authorized writer fence and a verified exact backup.
No DB connection, runtime fallback, or production execution. DDL autocommits;
stop on any failure, restore the verified backup before resuming old code.
"""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
# The installed legacy flags were both OFF; no inferred mapping for ON,
# unknown or contradictory configuration. Missing flags were default OFF.
# Source-owned method registry is verified by the migration/decoder tests.
METHODS = ("nowpayments", "zarinpal", "nextpay", "bank_transfer", "gift_card",
           "manual_usdt", "manual_trx", "wallet")


def statements() -> list[str]:
    schema = (ROOT / "database/current-schema.sql").read_text()
    ddl = re.search(r"^CREATE TABLE " + chr(96) + r"users" + chr(96) + r" \(\n.*?^\) ENGINE=.*?;", schema, re.M | re.S)
    if ddl is None:
        raise ValueError("missing canonical users table")
    fields = {}
    for name in ("phone", "phone_verification_source", "phone_verified_at", "ck_users_phone_verification"):
        match = re.search(r"^  ((?:CONSTRAINT )?" + chr(96) + name + chr(96) + r" [^\n]+?)(?:,)?$", ddl[0], re.M)
        if not match:
            raise ValueError("missing canonical phone field: " + name)
        fields[name] = match[1]
    guard = """DELIMITER //
BEGIN NOT ATOMIC
  IF (SELECT COUNT(*) FROM setting WHERE type='BOT_STATES')>1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='phone_286_ambiguous_settings';
  END IF;
  IF EXISTS (SELECT 1 FROM setting WHERE type='BOT_STATES' AND
      (NOT JSON_VALID(value) OR JSON_TYPE(value)<>'OBJECT')) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='phone_286_malformed_settings';
  END IF;
  IF EXISTS (SELECT 1 FROM setting WHERE type='BOT_STATES' AND
      (JSON_CONTAINS_PATH(value,'one','$.gatewayPhoneAssurance')=1
       OR JSON_CONTAINS_PATH(JSON_REMOVE(value,'$.requirePhone'),'one','$.requirePhone')=1
       OR JSON_CONTAINS_PATH(JSON_REMOVE(value,'$.requireIranPhone'),'one','$.requireIranPhone')=1
       OR (JSON_CONTAINS_PATH(value,'one','$.requirePhone')=1
          AND COALESCE(BINARY JSON_UNQUOTE(JSON_EXTRACT(value,'$.requirePhone'))=BINARY 'off',0)=0)
       OR (JSON_CONTAINS_PATH(value,'one','$.requireIranPhone')=1
          AND COALESCE(BINARY JSON_UNQUOTE(JSON_EXTRACT(value,'$.requireIranPhone'))=BINARY 'off',0)=0))) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='phone_286_mapping_requires_owner';
  END IF;
END//
DELIMITER ;"""
    doc = json.dumps({"version": 1, "methods": {
        method: {"mode": "off", "exemption": None, "exempt_users": []}
        for method in METHODS}}, separators=(",", ":"))
    return [
        guard,
        "ALTER TABLE users MODIFY COLUMN " + fields["phone"] +
        ", ADD COLUMN " + fields["phone_verification_source"] + " AFTER phone" +
        ", ADD COLUMN " + fields["phone_verified_at"] + " AFTER phone_verification_source" +
        ", ADD " + fields["ck_users_phone_verification"] + ";",
        # This is only the observed, unambiguous international representation.
        # Do not classify from its prefix; retain all other historical bytes.
        # New provenance stays NULL for every historical record.
        "UPDATE users SET phone=CONCAT('+',phone) WHERE phone REGEXP '^98[0-9]{10}$';",
        "UPDATE setting SET value=JSON_SET(JSON_REMOVE(value,'$.requirePhone','$.requireIranPhone'),"
        "'$.gatewayPhoneAssurance',JSON_EXTRACT('" + doc + "','$')) WHERE type='BOT_STATES';",
        "INSERT INTO setting (type,value) SELECT 'BOT_STATES','" +
        json.dumps({"gatewayPhoneAssurance": json.loads(doc)}, separators=(",", ":")) +
        "' WHERE NOT EXISTS (SELECT 1 FROM setting WHERE type='BOT_STATES');",
    ]


if __name__ == "__main__":
    print("-- Review only. Exact v0.13.6 schema, verified backup, writer fence and separately authorized OFF mapping.")
    print("-- Other installed phone-policy baselines require their own Owner decision. No verification evidence is inferred.")
    print("-- Execute in MariaDB batch mode without --force; on error stop and reconcile from backup.")
    print("\n\n".join(statements()))
