#!/usr/bin/env python3
"""Review-only customer-group conversation-capacity migration (#252).

Requires a separately authorized writer fence and verified exact backup.
Does not connect to a database or update any stored business definition.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def statements() -> list[str]:
    schema = (ROOT / 'database/current-schema.sql').read_text()
    ddl = re.search(r'CREATE TABLE `users` \(.*?\n\) ENGINE=.*?;', schema, re.S)
    field = re.search(r'^  (`temp` longtext DEFAULT NULL),$', ddl[0], re.M) if ddl else None
    if field is None:
        raise ValueError('customer_group_canonical_temp')
    # Require the exact old nullable text column and its inherited character
    # semantics. Never convert an unexpected installed schema implicitly.
    guard = """DELIMITER //
BEGIN NOT ATOMIC
  IF (SELECT COUNT(*) FROM information_schema.COLUMNS
      WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' AND COLUMN_NAME='temp'
        AND DATA_TYPE='text' AND IS_NULLABLE='YES'
        AND (COLUMN_DEFAULT IS NULL OR COLUMN_DEFAULT='NULL')
        AND CHARACTER_SET_NAME='utf8mb4' AND COLLATION_NAME='utf8mb4_unicode_ci')<>1
      OR (SELECT COUNT(*) FROM information_schema.TABLES
      WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users'
        AND TABLE_COLLATION='utf8mb4_unicode_ci' AND ENGINE='InnoDB')<>1 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='customer_group_252_temp_baseline';
  END IF;
END//
DELIMITER ;"""
    return [guard, 'ALTER TABLE users MODIFY COLUMN ' + field[1] + ';']


if __name__ == '__main__':
    print('-- Review only: exact old schema, verified backup and separately authorized writer fence.')
    print('-- Use MariaDB batch mode without --force; on error stop and reconcile from backup.')
    print('\n\n'.join(statements()))
