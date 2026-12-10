-- Read-only operator inventory. Output is private; report aggregate results.
START TRANSACTION READ ONLY;
SELECT id, title, rule_mode, is_active, starts_at, ends_at, expire_date,
       archived_at, ended_at, expire_count, can_use, audience_type,
       audience_user_id, target_type, target_id, rule_config, admin_state_token
FROM discounts WHERE rule_mode='coupon' ORDER BY id;
SELECT draft_key, actor, actor_row_id, revision, subject_id, payload FROM promotion_admin_drafts
WHERE mode='coupon' AND state='open' ORDER BY draft_key;
ROLLBACK;
