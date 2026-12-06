<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}
require_once __DIR__.'/../src/Finance/CheckoutPolicy.php';
require_once __DIR__.'/../src/Database/SettingsDocument.php';
require_once __DIR__.'/legacy_payment_policy_parser.php';

/** One-time conversion of installed policy configuration. This is not a
 * legacy runtime evaluator. Keep original settings until the caller has
 * validated the entire replacement and can commit it atomically.
 */
function achbotMethodPolicyFromGatewayRule(array $rule): array {
    $inner=[];$known=[];
    if ($rule['registration_age_days']>0) $inner[]=achbotMethodPolicyFromAudience([
        'kind'=>'registered','operator'=>'at_least','days'=>$rule['registration_age_days']]);
    foreach ($rule['metrics'] as $metric=>$value) {
        if ($value['count']===0 && $value['days']===0) continue;
        $args=['metric'=>$metric,'operator'=>'at_least','count'=>max(1,$value['count']),
            'days'=>$value['days'],'direction'=>$value['direction']];
        $inner[]=achbotMethodPolicyLeaf('history_count',$args);
        // An installed OR rule required every configured history count
        // to be known. Encode that requirement as a normal fact comparison,
        // not a special legacy group or runtime exception.
        $known[]=achbotMethodPolicyLeaf('history_count',array_replace($args,['count'=>0]));
    }
    $category=achbotMethodPolicyFromAudience(achbotAudienceCategory($rule['category'],true));
    if (!$inner) return $category;
    $all=$rule['match_all']??true;
    $parts=[$category];
    if (!$all && count($inner)>1) array_push($parts,...$known);
    $parts[]=achbotMethodPolicyGroup($all?'all':'any',$inner);
    return achbotMethodPolicyGroup('all',$parts);
}
function achbotMethodPolicyFromLegacy(array $states,array $methodKeys,int $now): array {
    $definitions=achbotMethodPolicyDefinitions($now);
    if (array_key_exists('gatewayPaymentPolicies',$states)) {
        // Mixed policy ownership is not a legitimate migration result.
        if (array_intersect(achbotMethodPolicyLegacyKeys(),array_keys($states)))
            throw new InvalidArgumentException('payment_policy_mixed_documents');
        return achbotMethodPolicyRegisteredDocument($states['gatewayPaymentPolicies'],$now);
    }
    foreach (['gatewayAudience','gatewayMaxAmountToman','gatewayAmountMode'] as $field) {
        $map=$states[$field]??null;
        if (is_array($map)) foreach ($map as $key=>$unused)
            if (is_string($key) && !in_array($key,$methodKeys,true))
                throw new InvalidArgumentException('payment_policy_legacy_unknown_method');
    }
    $rules=null;
    if (array_key_exists('gatewayRules',$states)) {
        $rules=achbotGatewayRulesDecode($states['gatewayRules']);
        if ($rules===null) throw new InvalidArgumentException('payment_policy_legacy_rules');
    }
    $exempt=achbotGatewayRuleExemptUsersDecode(array_key_exists('gatewayRuleExemptUsers',$states)
        ?$states['gatewayRuleExemptUsers']:[]);
    if ($exempt===null) throw new InvalidArgumentException('payment_policy_legacy_exemptions');
    $phone=achbotPhoneAssuranceDocument($states,$now)['methods'];
    // A post-v1 source registration never had legacy policy settings.
    // Do not silently discard an unexpected entry for it during conversion.
    $legacyMethods=array_keys(array_filter(achbotMethodPolicyRegistryRevisions(),static fn($since)=>$since===1));
    foreach ([$rules['methods']??[],$exempt,$phone,$states['gatewayAudience']??[],
            $states['gatewayMaxAmountToman']??[],$states['gatewayAmountMode']??[]] as $map)
        if (is_array($map) && array_diff(array_keys($map),$legacyMethods))
            throw new InvalidArgumentException('payment_policy_legacy_unknown_method');
    $methods=[];
    foreach ($methodKeys as $method) {
        if ((achbotCheckoutMethodDefinition($method)['policy_since']??1)>1) {
            $methods[$method]=achbotMethodPolicyDefault($method);continue;
        }
        $mode=achbotGatewayAmountMode($states,$method);
        $limit=achbotGatewayAmountLimit($states,$method);
        if ($mode===null || $limit===null) throw new InvalidArgumentException('payment_policy_legacy_amount');
        $constraints=[];$paths=[];$requirements=[];
        if ($limit>0) {
            $amount=achbotMethodPolicyLeaf('amount',['operator'=>'at_most','amount'=>$limit]);
            if ($mode==='cap') $constraints[]=$amount;
            else $paths[]=achbotMethodPolicyPath('amount_alternative',$amount);
        }
        if (!empty($exempt[$method])) $paths[]=achbotMethodPolicyPath('access_exempt_users',
            achbotMethodPolicyFromAudience(['kind'=>'users','ids'=>$exempt[$method]]));
        if ($rules!==null && array_key_exists($method,$rules['methods'])) {
            foreach ($rules['methods'][$method] as $rule)
                $paths[]=achbotMethodPolicyPath('category_'.$rule['category'],
                    achbotMethodPolicyFromGatewayRule($rule),$rule['enabled']);
        } else {
            $audience=array_key_exists('gatewayAudience',$states)?$states['gatewayAudience']:[];
            if (!is_array($audience)) throw new InvalidArgumentException('payment_policy_legacy_audience');
            foreach ($audience as $key=>$unused)
                if (!is_string($key)) throw new InvalidArgumentException('payment_policy_legacy_audience');
            $category=array_key_exists($method,$audience)?$audience[$method]:'all';
            if (!is_string($category) || !array_key_exists($category,achbotPayUxAudienceModes()))
                throw new InvalidArgumentException('payment_policy_legacy_audience');
            $paths[]=achbotMethodPolicyPath('ordinary_access',$category==='off'
                ?achbotMethodPolicyLeaf('nobody'):achbotMethodPolicyFromAudience(achbotAudienceCategory($category,true)));
        }
        $p=$phone[$method]??achbotPhoneAssuranceDefault();
        if ($p['mode']!=='off' || $p['exempt_users'] || $p['exemption']!==null) {
            $alternatives=[];
            if ($p['exempt_users']) $alternatives[]=achbotMethodPolicyFromAudience(
                ['kind'=>'users','ids'=>$p['exempt_users']]);
            if ($p['exemption']!==null) $alternatives[]=achbotMethodPolicyFromAudience($p['exemption']);
            // OFF retains saved exemptions in a paused requirement path.
            // There is no active old mode to preserve: mobile is only a
            // draft choice, requiring a later explicit enable/save.
            $alternatives[]=achbotMethodPolicyLeaf('phone',['mode'=>$p['mode']==='off'?'mobile':$p['mode']]);
            $requirements[]=achbotMethodPolicyPath('phone_requirement',
                achbotMethodPolicyGroup('any',$alternatives),$p['mode']!=='off');
        }
        $methods[$method]=['first_admission_constraints'=>$constraints,'access'=>$paths,
            'global_requirements'=>$requirements];
    }
    $version=achbotMethodPolicyRegistryVersion();
    return achbotMethodPolicyDocument(['version'=>$version,'methods'=>$methods],$methodKeys,$definitions,$version);
}
/** Pure settings transformation; persistence, size/capacity, verification
 * and rollback remain owned by the migration transaction. */
function achbotMethodPolicyMigratedStates(array $states,array $methodKeys,int $now): array {
    $document=achbotMethodPolicyFromLegacy($states,$methodKeys,$now);
    foreach (achbotMethodPolicyLegacyKeys() as $key) unset($states[$key]);
    $states['gatewayPaymentPolicies']=$document;
    return $states;
}

/** Produce an exact conversion preview; the caller owns authorization,
 * the target identity, writer fence and recovery snapshot. */
function achbotMethodPolicyMigrationPlan(string $raw,int $capacity,int $now): array {
    $original=json_decode($raw,false,512,JSON_THROW_ON_ERROR);
    achbotSettingsRejectDuplicateKeys($raw);
    $states=json_decode($raw,true,512,JSON_THROW_ON_ERROR);
    if (!is_object($original) || !is_array($states))
        throw new InvalidArgumentException('payment_policy_settings_object');
    $methods=array_keys(achbotCheckoutMethodRegistry());
    $converted=achbotMethodPolicyFromLegacy($states,$methods,$now);
    if (property_exists($original,'gatewayPaymentPolicies') &&
        $states['gatewayPaymentPolicies']['version']===$converted['version']) {
        if (strlen($raw)>$capacity) throw new DomainException('payment_policy_settings_capacity');
        // An already-converted settings row is a no-op, not a rewrite.
        return ['before_sha256'=>hash('sha256',$raw),'after_sha256'=>hash('sha256',$raw),
            'bytes'=>strlen($raw),'value'=>$raw];
    }
    if (property_exists($original,'gatewayPaymentPolicies')) {
        // A historical canonical revision was validated before expansion.
        // Preserve the existing JSON shape and replace only changed fields.
        $after=$states;$after['gatewayPaymentPolicies']=$converted;
        $value=achbotSettingsEncodeDelta($raw,$states,$after);
    } else {
        foreach (achbotMethodPolicyLegacyKeys() as $key) unset($original->{$key});
        $original->gatewayPaymentPolicies=$converted;
        $value=json_encode($original,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
    }
    if (strlen($value)>$capacity) throw new DomainException('payment_policy_settings_capacity');
    return ['before_sha256'=>hash('sha256',$raw),'after_sha256'=>hash('sha256',$value),
        'bytes'=>strlen($value),'value'=>$value];
}

/** Explicit operator-controlled conversion. Require an exact preview hash,
 * writer fence and verified backup before invocation at cutover. The named
 * lock coordinates existing application writers; it cannot fence an
 * external SQL writer or authorize a deployment. No invocation in webhook,
 * scheduler or checkout. No financial rows are touched. */
function achbotMethodPolicyMigrateSettings(mysqli $db,string $expectedBefore,string $expectedAfter,int $now): array {
    require_once __DIR__.'/../src/Finance/PaymentEvidence.php';
    require_once __DIR__.'/../src/Database/Lock.php';
    achbotPaymentEvidenceRequireAutocommit($db);
    if (!preg_match('/\A[a-f0-9]{64}\z/D',$expectedBefore) || !preg_match('/\A[a-f0-9]{64}\z/D',$expectedAfter))
        throw new InvalidArgumentException('payment_policy_migration_hash');
    $lock=achbotDatabaseLockName($db,'settings:BOT_STATES');
    $r=achbotProviderRow($db,'SELECT GET_LOCK(?,10) AS acquired','s',[$lock]);
    if ((int)($r['acquired']??0)!==1) throw new RuntimeException('payment_policy_migration_lock');
    $begun=false;
    try {
        if (!$db->begin_transaction()) throw new RuntimeException('payment_policy_migration_begin');
        $begun=true;
        $s=achbotProviderStatement($db,"SELECT id FROM setting WHERE type='BOT_STATES' ORDER BY id LIMIT 2");
        $rows=$s->get_result()->fetch_all(MYSQLI_ASSOC);$s->close();
        if (count($rows)>1) throw new DomainException('payment_policy_settings_ambiguous');
        $id=$rows?(int)$rows[0]['id']:null;
        $row=$id===null?null:achbotProviderRow($db,'SELECT type,value FROM setting WHERE id=? FOR UPDATE','i',[$id]);
        if ($id!==null && (!$row || $row['type']!=='BOT_STATES'))
            throw new DomainException('payment_policy_settings_changed');
        $raw=$row['value']??'{}';
        $plan=achbotMethodPolicyMigrationPlan($raw,achbotSettingsDocumentCapacity($db),$now);
        if (!hash_equals($expectedBefore,$plan['before_sha256']) || !hash_equals($expectedAfter,$plan['after_sha256']))
            throw new DomainException('payment_policy_migration_preview_changed');
        if ($plan['value']!==$raw) {
            if ($id===null) {
                $s=achbotProviderStatement($db,"INSERT INTO setting(type,value) VALUES ('BOT_STATES',?)",'s',[$plan['value']]);
                $id=(int)$s->insert_id;
            } else {
                $s=achbotProviderStatement($db,"UPDATE setting SET value=? WHERE id=? AND type='BOT_STATES' AND BINARY value=BINARY ?",
                    'sis',[$plan['value'],$id,$raw]);
            }
            $changed=$s->affected_rows;$s->close();
            if ($changed!==1 || $id<=0) throw new RuntimeException('payment_policy_migration_write');
        }
        $saved=achbotProviderRow($db,'SELECT value FROM setting WHERE id=? FOR UPDATE','i',[$id]);
        if (($saved['value']??null)!==$plan['value']) throw new RuntimeException('payment_policy_migration_readback');
        if (!$db->commit()) throw new RuntimeException('payment_policy_migration_commit_uncertain');
        $begun=false;
        unset($plan['value']);
        return $plan;
    } catch (Throwable $e) {
        if ($begun) $db->rollback();
        throw $e;
    } finally {
        achbotProviderRow($db,'SELECT RELEASE_LOCK(?) AS released','s',[$lock]);
    }
}
