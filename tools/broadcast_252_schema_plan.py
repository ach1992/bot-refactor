#!/usr/bin/env python3
"""Review-only broadcast composer cutover. No connection to any database.

Run only with an authorized writer fence and restore-tested backup.
The same shared schema must already include the preceding upgrade plans.
"""
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
PRE_CUTOVER_SCHEMA_REVISION='5a24af8a000b5c717b5e8bc6b93658f757e6eb88'

# A state-zero row is a previous working draft. A state-four row is
# removable only with the independently observed legacy discard bound.
# An unknown historical cancelled send is not a draft.
CANDIDATE="""(s.state=0 OR (s.state=4 AND s.draft_revision IS NOT NULL
    AND s.audience_frozen_at IS NULL AND s.discarded_not_after IS NOT NULL))"""
REFERENCES={
    'broadcast_automations':'template_job_id',
    'broadcast_recipients':'broadcast_id',
    'bc_messages':'broadcast_id',
    'bc_jobs':'broadcast_id',
    'broadcast_history_cleanup':'broadcast_id',
    'broadcast_ad_entries':'broadcast_id',
    'broadcast_ad_attributions':'broadcast_id',
}
EVIDENCE="""(s.audience_frozen_at IS NOT NULL OR s.confirmed_by IS NOT NULL
    OR s.automation_id IS NOT NULL OR s.occurrence_at IS NOT NULL
    OR s.automation_actor_row_id IS NOT NULL OR s.`offset`<>0
    OR s.updated_at IS NOT NULL OR s.history_observed_at IS NOT NULL
    OR s.history_summary IS NOT NULL OR s.sample_userid IS NOT NULL
    OR s.sample_message_id IS NOT NULL OR s.ad_compacted_ack<>0
    OR s.ad_compacted_touched<>0 OR
    (s.state=4 AND (s.edit_automation_id IS NOT NULL
        OR s.discarded_not_after<s.created_at
        OR s.draft_revision NOT REGEXP '^[a-f0-9]{32}$'
        OR (s.draft_create_key IS NOT NULL AND s.draft_create_key NOT REGEXP '^[a-f0-9]{64}$'))))"""
CONFLICT='('+EVIDENCE+' OR '+' OR '.join(
    f'EXISTS (SELECT 1 FROM {table} r WHERE r.{column}=s.id)'
    for table,column in REFERENCES.items())+')'


def pre_cutover_schema():
    """Exact schema at the end of all previously published transitions."""
    schema=subprocess.check_output(['git','show',PRE_CUTOVER_SCHEMA_REVISION+':database/current-schema.sql'],
        cwd=ROOT,text=True)
    schema=schema.replace("'campaign','coupon','segment','gift','topup','broadcast'",
        "'campaign','coupon','segment','gift','topup'",1)
    occurrence=next(line for line in schema.splitlines() if 'CONSTRAINT `ck_broadcast_occurrence`' in line)
    return schema.replace(occurrence,occurrence.replace("`delivery_purpose` IS NOT NULL AND `delivery_purpose` IN ('marketing','service')",
        "`delivery_purpose`='marketing'"),1)


def constraint(table,name):
    # Historical cutover must not absorb constraints from later releases.
    schema=subprocess.check_output(['git','show',PRE_CUTOVER_SCHEMA_REVISION+':database/current-schema.sql'],
        cwd=ROOT,text=True)
    ddl=re.search(r'^CREATE TABLE `'+table+r'` \(\n.*?^\) ENGINE=.*?;',schema,re.M|re.S)
    clause=re.search(r'^  (CONSTRAINT `'+name+r'` [^\n]+?)(?:,)?$',ddl[0],re.M)
    if not clause: raise ValueError('broadcast_252_constraint')
    return clause[1]


def statements():
    guard=f"""DELIMITER //
BEGIN NOT ATOMIC
  IF EXISTS (SELECT 1 FROM send_list s WHERE {CANDIDATE} AND {CONFLICT}) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='broadcast_252_conflicting_draft_evidence';
  END IF;
END//
DELIMITER ;"""
    return [
        "SET SESSION time_zone='+00:00';",
        guard,
        'ALTER TABLE promotion_admin_drafts DROP CONSTRAINT ck_promotion_drafts_identity, ADD '+constraint('promotion_admin_drafts','ck_promotion_drafts_identity')+';',
        'ALTER TABLE send_list DROP CONSTRAINT ck_broadcast_occurrence, ADD '+constraint('send_list','ck_broadcast_occurrence')+';',
        'START TRANSACTION;',
        'DELETE s FROM send_list s WHERE '+CANDIDATE+' AND NOT '+CONFLICT+';',
        """UPDATE users SET step='none',temp=NULL WHERE step REGEXP
        '^(s2a_title_|s2a_msg_|broadcastAutoInput_|broadcastCtaInput_|broadcastDraftTitle_)';""",
        'COMMIT;',
    ]


if __name__=='__main__':
    print('-- Review only: verified preceding schema, backup and authorized writer fence.')
    print('-- Inspect candidates and conflicting evidence before DDL; stop on error, never use --force.')
    print("SET SESSION time_zone='+00:00';")
    print('SELECT s.id,s.state,s.type,s.edit_automation_id FROM send_list s WHERE '+CANDIDATE+' ORDER BY s.id;')
    print('SELECT s.id FROM send_list s WHERE '+CANDIDATE+' AND '+CONFLICT+' ORDER BY s.id;')
    print('\n\n'.join(statements()))
