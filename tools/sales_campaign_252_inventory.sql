-- Read-only inventory. Execute separately per authorized installation.
-- Treat output as private operator evidence, not public issue content.
START TRANSACTION READ ONLY;
SELECT id, is_active, starts_at, ends_at, ended_at, archived_at,
       (audience_type <> 'all' OR COALESCE(audience_user_id,0) <> 0) AS legacy_classification,
       CASE WHEN JSON_VALID(rule_config)=1 THEN JSON_CONTAINS_PATH(rule_config,'one','$.audience') ELSE NULL END AS legacy_inline,
       CASE WHEN JSON_VALID(rule_config)=1 THEN JSON_EXTRACT(rule_config,'$.segments') ELSE NULL END AS group_ids,
       CASE WHEN JSON_VALID(rule_config)=1 THEN JSON_TYPE(rule_config) ELSE 'INVALID_OR_MISSING' END AS config_shape
FROM discounts WHERE rule_mode='campaign' ORDER BY id;
SELECT draft_key, revision, subject_id, updated_at,
       CASE WHEN JSON_VALID(payload)=1 THEN
          (COALESCE(JSON_UNQUOTE(JSON_EXTRACT(payload,'$.audience_type')),'all') <> 'all'
           OR COALESCE(JSON_VALUE(payload,'$.audience_user_id'),0) <> 0
           OR JSON_CONTAINS_PATH(payload,'one','$.config.audience')=1)
       ELSE NULL END AS legacy_eligibility,
       CASE WHEN JSON_VALID(payload)=1 THEN JSON_EXTRACT(payload,'$.config.segments') ELSE NULL END AS group_ids
FROM promotion_admin_drafts WHERE mode='campaign' AND state='open' ORDER BY draft_key;
ROLLBACK;
