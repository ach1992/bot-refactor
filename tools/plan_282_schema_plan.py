#!/usr/bin/env python3
"""Review-only catalogue migration from the verified v0.13.5 schema.

Run only under a separately authorized, backed-up writer fence. The guarded
conversion never rewrites payment, issued quote, operation, or evidence rows.
A legacy non-whole or out-of-domain value stops rather than being rounded.
DDL autocommits; on any failure stop and reconcile from the verified backup.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAD_LEGACY = (
    "days < 0 OR days <> FLOOR(days) OR CAST(days AS DOUBLE) > 24855 "
    "OR volume < 0 OR volume <> FLOOR(volume) "
    "OR CAST(volume AS DOUBLE) > 8589934591"
)
DAYS = "CAST(CAST(days AS DOUBLE) AS DECIMAL(30,0))*86400"
VOLUME = "CAST(CAST(volume AS DOUBLE) AS DECIMAL(30,0))*1073741824"

def guard(predicate: str, reason: str) -> str:
    return (
        "DELIMITER //\nBEGIN NOT ATOMIC\n"
        f"  IF EXISTS (SELECT 1 FROM server_plans WHERE {predicate}) THEN\n"
        f"    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='{reason}';\n"
        "  END IF;\nEND//\nDELIMITER ;"
    )

def statements() -> list[str]:
    schema = (ROOT / "database/current-schema.sql").read_text()
    table = schema.split("CREATE TABLE " + chr(96) + "server_plans" + chr(96) + " (",1)[1].split("\n)",1)[0]
    for col in ("duration_seconds", "volume_bytes"):
        if f"  {chr(96)}{col}{chr(96)} bigint(20) unsigned NOT NULL," not in table:
            raise ValueError("Unexpected canonical catalogue column: " + col)
    return [
        guard(BAD_LEGACY, "plan_282_unrepresentable_legacy_units"),
        "ALTER TABLE server_plans ADD COLUMN duration_seconds BIGINT(20) UNSIGNED NULL AFTER title, "
        "ADD COLUMN volume_bytes BIGINT(20) UNSIGNED NULL AFTER duration_seconds;",
        f"UPDATE server_plans SET duration_seconds={DAYS}, volume_bytes={VOLUME};",
        guard(f"duration_seconds IS NULL OR volume_bytes IS NULL OR duration_seconds <> {DAYS} OR volume_bytes <> {VOLUME} OR {BAD_LEGACY}",
              "plan_282_conversion_not_exact"),
        "ALTER TABLE server_plans MODIFY COLUMN duration_seconds BIGINT(20) UNSIGNED NOT NULL, "
        "MODIFY COLUMN volume_bytes BIGINT(20) UNSIGNED NOT NULL, DROP COLUMN days, DROP COLUMN volume;",
    ]

if __name__ == "__main__":
    print("-- Review only. Requires exact v0.13.5 schema, verified backup, writer fence and Owner authorization.")
    print("-- Execute with the MariaDB client in batch mode, without --force; stop on any error.")
    print("\n\n".join(statements()))
