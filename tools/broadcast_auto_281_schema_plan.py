#!/usr/bin/env python3
"""Review-only automatic broadcast history ownership/age transition.

No live connection. Separately authorize a writer fence and restore-tested
backup. Legacy cancellation/unknown terminal time is bounded at observation,
never backdated or written over original timestamps.
"""
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]


def statements():
    schema=(ROOT/'database/current-schema.sql').read_text()

    def clause(table,name):
        ddl=re.search(r"^CREATE TABLE `"+table+r"` \(\n.*?^\) ENGINE=.*?;",schema,re.M|re.S)
        if not ddl: raise ValueError('missing canonical '+table)
        row=re.search(r"^  ((?:KEY )?\x60"+name+r"\x60 [^\n]+?)(?:,)?$",ddl[0],re.M)
        if not row: raise ValueError('missing canonical '+name)
        return row[1]

    return [
        """DELIMITER //
BEGIN NOT ATOMIC
  IF EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()
      AND TABLE_NAME='send_list' AND COLUMN_NAME='history_observed_at') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='broadcast_auto_281_already_transitioned';
  END IF;
END//
DELIMITER ;""",
        'ALTER TABLE send_list ADD COLUMN '+clause('send_list','history_observed_at')+' AFTER updated_at;',
        # The earlier full promotion path can create the current empty
        # cleanup journal directly. Adding IF NOT EXISTS only on this
        # known additive intermediate keeps that supported path convergent.
        'ALTER TABLE broadcast_history_cleanup ADD COLUMN IF NOT EXISTS '+clause('broadcast_history_cleanup','storage_request_id')+' AFTER actor, ADD '+clause('broadcast_history_cleanup','idx_broadcast_cleanup_storage').replace('KEY ','KEY IF NOT EXISTS ',1)+';',
        """UPDATE send_list s SET history_observed_at=NOW(6)
WHERE s.state IN (3,4) AND NOT (s.state=4 AND s.draft_revision IS NOT NULL AND s.audience_frozen_at IS NULL)
AND (s.state=4 OR s.updated_at IS NULL OR EXISTS (
  SELECT 1 FROM bc_jobs j WHERE j.broadcast_id=s.id AND j.state IN (3,4)
    AND (j.state=4 OR j.updated_at IS NULL)
));""",
    ]


if __name__=='__main__':
    print('-- Review only. Preserve original timestamps and manual cleanup requests. DDL autocommits.')
    print('-- Stop on error. Restore the verified backup before old writers resume; do not replay a partial transition.')
    print('\n\n'.join(statements()))
