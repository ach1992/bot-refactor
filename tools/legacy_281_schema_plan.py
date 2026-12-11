#!/usr/bin/env python3
"""Review-only retirement of unused constant writer slots.

Apply only after the installed database's exact source version has been
reconciled, with an authorized writer fence and verified restorable backup.
DDL auto-commits. A partial application requires recovery/reconciliation.
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    'users': ('refcode', "BINARY refcode NOT IN ('','0') OR refcode IS NULL"),
    'orders_list': ('transid', "BINARY transid<>'' OR transid IS NULL"),
}

def statements() -> list[str]:
    schema = (ROOT / 'database/current-schema.sql').read_text()
    for table,(column,_) in FIELDS.items():
        ddl = re.search(r'^CREATE TABLE '+chr(96)+table+chr(96)+r' \(\n.*?^\) ENGINE=.*?;',schema,re.M|re.S)
        if not ddl or re.search(r'\b'+column+r'\b',ddl[0]):
            raise ValueError('legacy_281_target_schema_mismatch')
    # Both preconditions are evaluated before either destructive DDL.
    # No coercion/trimming of an unknown historical value is permitted.
    guard = ['DELIMITER //','BEGIN NOT ATOMIC']
    for table,(column,predicate) in FIELDS.items():
        guard += [f'  IF EXISTS (SELECT 1 FROM {table} WHERE {predicate}) THEN',
                  f"    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='legacy_281_meaningful_{column}';",
                  '  END IF;']
    guard += ['END//','DELIMITER ;']
    return ['\n'.join(guard)] + [f'ALTER TABLE {table} DROP COLUMN {column};'
                                 for table,(column,_) in FIELDS.items()]

if __name__ == '__main__':
    print('-- Review only; separately authorized, fenced and backed-up migration.')
    print('-- Stop on errors; do not use --force or run a partially migrated runtime.')
    print('\n\n'.join(statements()))
