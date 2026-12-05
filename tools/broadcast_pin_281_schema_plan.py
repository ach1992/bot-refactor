#!/usr/bin/env python3
"""Review-only retained-pin transition from a verified pre-pin schema.

Requires a separately authorized writer fence and restorable backup.
The earlier full promotion transition creates an empty current cleanup
table directly; all other supported historical baselines add its version.
No database connection or production effects.
"""
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]

def statements():
    source=(ROOT/'database/current-schema.sql').read_text()
    def clause(table,name):
        ddl=re.search(r"^CREATE TABLE `"+table+r"` \(\n.*?^\) ENGINE=.*?;",source,re.M|re.S)
        if not ddl: raise ValueError('missing canonical '+table)
        row=re.search(r"^  ((?:CONSTRAINT )?`"+name+r"` [^\n]+?)(?:,)?$",ddl[0],re.M)
        if not row: raise ValueError('missing canonical '+name)
        return row[1]
    existing="EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='broadcast_history_cleanup' AND COLUMN_NAME='eligibility_version')"
    guard="""DELIMITER //
BEGIN NOT ATOMIC
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()
      AND TABLE_NAME='bc_messages' AND COLUMN_NAME='pin_uncertain') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='broadcast_pin_281_already_transitioned';
  END IF;
  IF """+existing+""" AND EXISTS (SELECT 1 FROM broadcast_history_cleanup) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='broadcast_pin_281_unexpected_versioned_history';
  END IF;
END//
DELIMITER ;"""
    cleanup="""DELIMITER //
BEGIN NOT ATOMIC
  IF NOT """+existing+""" THEN
    ALTER TABLE broadcast_history_cleanup DROP CONSTRAINT ck_broadcast_cleanup_state,
      ADD COLUMN """+clause('broadcast_history_cleanup','eligibility_version')+""" AFTER mode,
      ADD """+clause('broadcast_history_cleanup','ck_broadcast_cleanup_state')+""";
  END IF;
END//
DELIMITER ;"""
    return [
        guard,
        'ALTER TABLE bc_messages ADD COLUMN '+clause('bc_messages','pin_uncertain')+' AFTER pinned;',
        cleanup,
        # Historical per-recipient action outcomes were not recorded. Keep
        # the unpinned surviving identities in cohorts with evidence of a
        # possible Pin attempt; do not claim they were actually pinned.
        # Known local delete or current pinned flag has its own evidence.
        """UPDATE bc_messages m SET pin_uncertain=1
WHERE m.pinned=0 AND m.deleted=0 AND m.message_id>0 AND EXISTS (
  SELECT 1 FROM bc_jobs j WHERE j.broadcast_id=m.broadcast_id AND j.action='pin'
  AND (j.state=2 OR j.`offset`<>0 OR j.ok_cnt<>0 OR j.fail_cnt<>0)
);""",
        # Old Deep approval is not authority for the changed scope.
        # Preserve all committed deletion counts and original summary.
        """UPDATE broadcast_history_cleanup SET state='reconfirm',finished_at=UTC_TIMESTAMP(6)
WHERE mode=2 AND eligibility_version=1 AND state='queued';""",
    ]

if __name__=='__main__':
    print('-- Review only; separately authorize writer fence, exact backup and migration. DDL autocommits.')
    print('-- Stop on error; restore verified backup before resuming prior code. Do not rerun a partial transition.')
    print('\n\n'.join(statements()))
