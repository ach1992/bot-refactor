<?php
/** AChBot current-only scoped extension catalog; requires the current scoped-offer schema. */
if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {http_response_code(404);exit;}

require_once __DIR__.'/../Diagnostics/EventLog.php';
require_once __DIR__.'/../Panel/ProviderStorage.php';

/** Only the current scoped-offer schema can serve offers. */
function achbotAddonSchema(mysqli $db): bool {
    $required=['increase_day'=>['server_id','group_ids','scope_hash'],
        'increase_plan'=>['server_id','group_ids','scope_hash'],
        'pays'=>['addon_scope_snapshot']];
    $q=$db->query("SELECT TABLE_NAME,COLUMN_NAME,IS_GENERATED FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('increase_day','increase_plan','pays')
        AND COLUMN_NAME IN ('server_id','group_ids','scope_hash','addon_scope_snapshot')");
    if (!$q) throw new RuntimeException('addon_schema_unavailable');
    $seen=[];while($row=$q->fetch_assoc()) $seen[$row['TABLE_NAME']][$row['COLUMN_NAME']]=$row['IS_GENERATED'];
    $q->free();$count=0;
    foreach($required as $table=>$columns) foreach($columns as $col) {
        if (!empty($seen[$table][$col])) $count++;
    }
    if ($count===0) throw new RuntimeException('addon_schema_missing');
    if ($count!==7) throw new RuntimeException('addon_schema_partial');
    foreach (['increase_day','increase_plan'] as $table)
        if ($seen[$table]['scope_hash']!=='ALWAYS') throw new RuntimeException('addon_schema_incompatible');
    // Missing/altered DB uniqueness is not a usable migration: two concurrent
    // admins could insert competing prices for the same quantity and scope.
    $requiredIndexes=['increase_day'=>'uq_addon_day_units_scope',
        'increase_plan'=>'uq_addon_volume_units_scope'];
    $q=$db->query("SELECT TABLE_NAME,INDEX_NAME,NON_UNIQUE,SEQ_IN_INDEX,
        COLUMN_NAME,SUB_PART,INDEX_TYPE FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('increase_day','increase_plan')
        AND INDEX_NAME IN ('uq_addon_day_units_scope','uq_addon_volume_units_scope')");
    if (!$q) throw new RuntimeException('addon_schema_unavailable');
    $indexes=[];
    while ($row=$q->fetch_assoc())
        $indexes[$row['TABLE_NAME']][$row['INDEX_NAME']][(int)$row['SEQ_IN_INDEX']]=$row;
    $q->free();
    foreach ($requiredIndexes as $table=>$name) {
        $parts=$indexes[$table][$name]??[];
        ksort($parts,SORT_NUMERIC);
        if (array_keys($parts)!==[1,2]) throw new RuntimeException('addon_schema_incompatible');
        foreach (['volume','scope_hash'] as $i=>$column) {
            $part=$parts[$i+1];
            if ($part['COLUMN_NAME']!==$column || (int)$part['NON_UNIQUE']!==0 ||
                $part['SUB_PART']!==null || strtoupper((string)$part['INDEX_TYPE'])!=='BTREE')
                throw new RuntimeException('addon_schema_incompatible');
        }
    }
    $q=$db->query("SELECT TABLE_NAME,ENGINE FROM information_schema.TABLES
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('increase_day','increase_plan','pays')");
    if (!$q) throw new RuntimeException('addon_schema_unavailable');
    $engines=[];while($row=$q->fetch_assoc()) $engines[$row['TABLE_NAME']]=$row['ENGINE'];
    $q->free();
    foreach (['increase_day','increase_plan','pays'] as $table)
        if (strcasecmp((string)($engines[$table]??''),'InnoDB')!==0)
            throw new RuntimeException('addon_schema_incompatible');
    return true;
}
function achbotAddonTable(string $kind): string {
    return match($kind) {'day'=>'increase_day','volume'=>'increase_plan',
        default=>throw new InvalidArgumentException('addon_kind_invalid')};
}
/** Compact, content-bound revision for the row the administrator actually saw.
 * Rechecks all pricing/scope fields before any old inline-button write.
 * A 20-hex token fits Telegram's 64-byte callback_data with the longest route.
 */
function achbotAddonOfferRevision(string $kind,array $row): string {
    achbotAddonTable($kind);
    if (!isset($row['id'],$row['volume'],$row['price']) || (int)$row['id']<=0)
        throw new RuntimeException('addon_admin_offer_invalid');
    return substr(hash('sha256',json_encode([$kind,(int)$row['id'],
        (string)$row['volume'],(string)$row['price'],$row['server_id'],$row['group_ids']],
        JSON_THROW_ON_ERROR)),0,20);
}
function achbotAddonOfferCallback(string $prefix,string $kind,array $row): string {
    $callback=$prefix.(int)$row['id'];
    $callback.='_'.achbotAddonOfferRevision($kind,$row);
    if (strlen($callback)>64) throw new RuntimeException('addon_admin_callback_too_long');
    return $callback;
}
function achbotAddonGroups(array $groups,bool $requireNonempty=false): array {
    require_once __DIR__.'/../Panel/PasarGuard.php';
    $groups=achbotPgGroupsCanonical($groups);
    if ($requireNonempty && !$groups) throw new RuntimeException('addon_group_scope_empty');
    return $groups;
}
/** Hash is an unambiguous, unique natural key for a particular scope. */
function achbotAddonScopeHash(?int $serverId,?array $groups): string {
    if ($serverId===null && $groups===null) return hash('sha256','G');
    if ($serverId===null || $serverId<=0) throw new RuntimeException('addon_scope_invalid');
    if ($groups===null) return hash('sha256','S:'.$serverId);
    return hash('sha256','P:'.$serverId.':'.implode(',',achbotAddonGroups($groups,true)));
}
function achbotAddonScopeRow(array $row): array {
    $sid=$row['server_id'];
    $json=$row['group_ids'];
    if ($sid!==null && (!ctype_digit((string)$sid) || (int)$sid<=0))
        throw new RuntimeException('addon_scope_server_invalid');
    $sid=$sid===null?null:(int)$sid;
    if ($json!==null) {
        if ($sid===null || !is_string($json))
            throw new RuntimeException('addon_scope_groups_invalid');
        try {$groups=json_decode($json,false,64,JSON_THROW_ON_ERROR);}
        catch(Throwable $error) {throw new RuntimeException('addon_scope_groups_invalid');}
        if (!is_array($groups) || !array_is_list($groups))
            throw new RuntimeException('addon_scope_groups_invalid');
        $groups=achbotAddonGroups($groups,true);
    } else $groups=null;
    $hash=achbotAddonScopeHash($sid,$groups);
    // The actual business columns own scope. The database-generated key
    // is an index aid; it is never a second source of business truth.
    return ['server_id'=>$sid,'groups'=>$groups,'scope_hash'=>$hash];
}
/** Range locks require next-key locking, including for an empty destination.
 * Select RR for this transaction only; never change the server/session default.
 * The owning transaction must begin before any offer read or financial write. */
function achbotAddonBeginRangeTransaction(mysqli $db): bool {
    return $db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') && $db->begin_transaction();
}
function achbotAddonQuantityRowsLocked(mysqli $db,string $kind,int $units): array {
    return achbotAddonQuantityRows($db,$kind,$units,true);
}
function achbotAddonQuantityRows(mysqli $db,string $kind,int $units,bool $locked=false): array {
    $table=achbotAddonTable($kind);
    $index=$kind==='day'?'uq_addon_day_units_scope':'uq_addon_volume_units_scope';
    $q=achbotProviderStatement($db,"SELECT * FROM $table FORCE INDEX ($index) WHERE volume=?".($locked?' FOR UPDATE':''),
        'i',[$units]);
    try {
        $result=$q->get_result();
        if (!$result) throw achbotProviderStorageFailure($db,$q);
        return $result->fetch_all(MYSQLI_ASSOC);
    } finally { $q->close(); }
}
/** Only writes introducing a new semantic quantity/scope key need this
 * constraint. Existing conflicts may be edited/repaired/deleted; malformed
 * scopes are not reinterpreted as Global. Direct SQL remains supported. */
function achbotAddonCheckWriteLocked(mysqli $db,string $kind,?array $original,array $changes): void {
    $target=array_replace($original??[],$changes);
    $units=achbotCatalogServiceUnits($target['volume'],$kind==='day'?achbotServiceDaysMax():achbotServiceVolumeMax());
    if ($units===null) {
        if ($original!==null && !array_key_exists('volume',$changes)) return;
        throw new RuntimeException('addon_admin_units_invalid');
    }
    try {$scope=achbotAddonScopeRow($target);}
    catch (RuntimeException $error) {
        // Quantity edits of an already-malformed row remain repairable.
        // Creation and scope edits must still provide a valid scope.
        if ($original!==null && !array_key_exists('server_id',$changes)) return;
        throw $error;
    }
    if ($original!==null && (float)$original['volume']===(float)$units) {
        try {$old=achbotAddonScopeRow($original);}
        catch (RuntimeException $error) {$old=null;}
        if ($old!==null && $old['scope_hash']===$scope['scope_hash']) return;
    }
    foreach (achbotAddonQuantityRowsLocked($db,$kind,$units) as $row) {
        if ($original!==null && (int)$row['id']===(int)$original['id']) continue;
        try {$other=achbotAddonScopeRow($row);}
        catch (RuntimeException $error) {continue;}
        if ($other['scope_hash']===$scope['scope_hash'])
            throw new RuntimeException('addon_admin_duplicate_scope');
    }
}

/** Same local candidate validity and scope precedence for actual checkout
 * and a read-only observation. Provider authority is a separate fact. */
function achbotAddonCandidateRow(string $kind,array $row,int $serverId,?int $now=null): ?array {
    $units=achbotWholeServiceUnits($row['volume'],$kind==='day'?achbotServiceDaysMax($now):achbotServiceVolumeMax());
    if ($units===null||!is_numeric($row['price'])||(int)$row['price']<0||(int)$row['price']>2147483647) return null;
    // An invalid offer for another known server must not poison this one.
    if ($row['server_id']!==null&&ctype_digit((string)$row['server_id'])&&
        (int)$row['server_id']>0&&(int)$row['server_id']!==$serverId) return null;
    try {$scope=achbotAddonScopeRow($row);}
    catch (RuntimeException $e) {return ['units'=>$units,'error'=>$e];}
    if ($scope['server_id']!==null&&$scope['server_id']!==$serverId) return null;
    $rank=$scope['server_id']===null?1:($scope['groups']===null?2:3);
    return ['units'=>$units,'rank'=>$rank,'offer'=>[
        'id'=>(int)$row['id'],'volume'=>$units,'price'=>(int)$row['price'],
        'scope_hash'=>$scope['scope_hash'],'scope_server_id'=>$scope['server_id'],'scope_groups'=>$scope['groups']]];
}
/** Observe the exact chosen local offer without inventing a Group-set.
 * A known stronger or ambiguous applicable scope cannot win. A possible
 * stronger Group scope makes the selected price conditional; unrelated
 * Group sets cannot defeat a selected exact Group match. */
function achbotAddonLocalSelection(mysqli $db,string $kind,int $serverId,int $offerId,int $now): ?array {
    achbotAddonSchema($db);
    $table=achbotAddonTable($kind);
    $row=achbotProviderRow($db,"SELECT * FROM $table WHERE id=?",'i',[$offerId]);
    $selected=$row===null?null:achbotAddonCandidateRow($kind,$row,$serverId,$now);
    if ($selected===null||isset($selected['error'])) return null;
    $conditional=$selected['rank']===3;$revisions=[];
    foreach (achbotAddonQuantityRows($db,$kind,$selected['units']) as $other) {
        $candidate=achbotAddonCandidateRow($kind,$other,$serverId,$now);
        if ($candidate===null) continue;
        if (isset($candidate['error'])) return null;
        $revisions[(int)$other['id']]=achbotAddonOfferRevision($kind,$other);
        if ((int)$other['id']===$offerId) continue;
        if ($candidate['rank']<3) {
            if ($candidate['rank']>=$selected['rank']) return null;
        } elseif ($selected['rank']<3) $conditional=true;
        elseif ($candidate['offer']['scope_groups']===$selected['offer']['scope_groups']) return null;
    }
    ksort($revisions,SORT_NUMERIC);
    return ['row'=>$row,'offer'=>$selected['offer'],'scope_conditional'=>$conditional,
        'scope_revision'=>hash('sha256',json_encode($revisions,JSON_THROW_ON_ERROR))];
}

/** Fetching every candidate also detects duplicated/conflicting offers; no lowest-price selection. */
function achbotAddonCatalog(mysqli $db,string $kind,array $context,?array $rows=null): array {
    $table=achbotAddonTable($kind);
    achbotAddonSchema($db);
    if ($rows===null) {
        $q=$db->prepare("SELECT * FROM ".$table." ORDER BY id");
        if (!$q || !$q->execute()) throw new RuntimeException('addon_catalog_unavailable');
        $rows=$q->get_result()->fetch_all(MYSQLI_ASSOC);$q->close();
    }
    $found=[];$blocked=[];$verifiedPgGroups=null;
    foreach($rows as $r) {
        $candidate=achbotAddonCandidateRow($kind,$r,$context['server_id']);
        if ($candidate===null) continue;
        $units=$candidate['units'];
        if (isset($candidate['error'])) {
            $blocked[$units]=true;
            achbotDiagnosticEvent('achbot.addon.catalog_deferred',[
                'operational_ref'=>'addon:'.$kind.':'.(int)$r['id'],
                'server_id'=>(int)$context['server_id']]+achbotDiagnosticLocalFailure($candidate['error']),'warning');
            continue;
        }
        $rank=$candidate['rank'];$offer=$candidate['offer'];
        if ($rank===3) {
            if ($context['provider']!=='pasarguard'||$offer['scope_groups']!==$context['groups']) continue;
            if ($verifiedPgGroups===null) {
                if (is_array($context['pg_groups_checked']??null)) $verifiedPgGroups=$context['pg_groups_checked'];
                else {
                    if (!is_array($context['pg_panel']??null))
                        throw new RuntimeException('addon_native_group_catalog_unavailable');
                    // The same authorized Group set governs actual selection.
                    $check=achbotPgCheck($context['pg_panel']);
                    if (($check['success']??false)!==true)
                        throw new RuntimeException('addon_native_group_catalog_unverified');
                    $verifiedPgGroups=achbotPgEligibleGroupIds($check);
                }
            }
            if (array_diff($offer['scope_groups'],$verifiedPgGroups)) continue;
        }
        if (!isset($found[$units]) || $rank>$found[$units]['rank'])
            $found[$units]=['rank'=>$rank,'offer'=>$offer,'ambiguous'=>false];
        elseif ($rank===$found[$units]['rank'])
            $found[$units]['ambiguous']=true;
    }
    foreach ($found as $units=>$candidate) {
        if ($candidate['ambiguous'])
            achbotDiagnosticEvent('achbot.addon.catalog_deferred',[
                'operational_ref'=>'addon:'.$kind.':'.$candidate['offer']['id'],
                'server_id'=>(int)$context['server_id'],'reason'=>'addon_catalog_ambiguous'],'warning');
        if (isset($blocked[$units]) || $candidate['ambiguous']) unset($found[$units]);
    }
    ksort($found,SORT_NUMERIC);
    return array_values(array_map(static fn(array $item)=>$item['offer'],$found));
}
/** Native account groups must be verified against this local order's pinned identity. */
function achbotAddonContext(mysqli $db,array $order): array {
    $sid=(int)($order['server_id']??0);$oid=(int)($order['id']??0);
    $remark=$order['remark']??null;
    if ($sid<=0 || $oid<=0 || !is_string($remark) || $remark==='') throw new RuntimeException('addon_order_invalid');
    $q=$db->prepare("SELECT c.type FROM server_config c JOIN server_info i ON i.id=c.id WHERE c.id=?");
    $q->bind_param('i',$sid);$q->execute();$server=$q->get_result()->fetch_assoc();$q->close();
    $provider=$server['type']??null;
    if ($provider==='pasarguard') {
        require_once __DIR__.'/../Panel/ProviderRuntime.php';
        require_once __DIR__.'/../Panel/ServiceLifecycle.php';
        $ctx=achbotPgOrderContext($db,$oid);
        if ((int)$ctx['order']['server_id']!==$sid ||
            $ctx['order']['remark']!==$remark ||
            (int)$ctx['order']['userid']!==(int)$order['userid'])
            throw new RuntimeException('addon_order_identity_changed');
        $read=achbotPgRead($ctx['panel'],$ctx['identity']);
        if (($read['success']??false)!==true) throw new RuntimeException('addon_native_unverified');
        $groups=achbotAddonGroups($read['user']['group_ids']);
        // A native account whose current Groups exceed this credential's
        // effective access cannot be safely extended, even via a less
        // specific server/global fallback. Validate once per owned account,
        // then reuse the authoritative set while resolving its offer list.
        $access=achbotPgCheck($ctx['panel']);
        if (($access['success']??false)!==true)
            throw new RuntimeException('addon_native_group_authority_unverified');
        $eligible=achbotPgEligibleGroupIds($access);
        if (array_diff($groups,$eligible))
            throw new RuntimeException('addon_native_group_access_changed');
        $native=achbotServiceObservation((object)$read['user'],$remark);
        $identity=hash('sha256',json_encode($ctx['identity'],JSON_THROW_ON_ERROR));
    } else throw new RuntimeException('addon_provider_unsupported');
    if (($native['verified']??false)!==true) throw new RuntimeException('addon_native_unverified');
    return ['server_id'=>$sid,'order_id'=>$oid,'remark'=>$remark,
        'provider'=>$provider,'groups'=>$groups,'identity'=>$identity,
        'pg_panel'=>$provider==='pasarguard'?$ctx['panel']:null,
        'pg_groups_checked'=>$provider==='pasarguard'?$eligible:null,
        'observation'=>$native];
}
function achbotAddonOfferById(mysqli $db,string $kind,array $context,int $offerId): ?array {
    if ($offerId<=0) return null;
    foreach(achbotAddonCatalog($db,$kind,$context) as $offer)
        if ($offer['id']===$offerId) return $offer;
    return null;
}
/** Issued quote pins scope + native Group-set and selected offer; price never recomputed. */
function achbotAddonQuote(array $order,array $context,string $kind,array $offer,int $finalPrice): string {
    if ($finalPrice<0 || $finalPrice>2147483647 ||
        $context['server_id']!==(int)$order['server_id'] ||
        $context['order_id']!==(int)$order['id']) throw new RuntimeException('addon_quote_invalid');
    $snapshot=['version'=>1,'kind'=>$kind,'offer_id'=>$offer['id'],
        'order_id'=>(int)$order['id'],'server_id'=>$context['server_id'],
        'provider'=>$context['provider'],'remark'=>$context['remark'],
        'native_identity'=>$context['identity'],'native_groups'=>$context['groups'],
        'scope_hash'=>$offer['scope_hash'],'units'=>$offer['volume'],
        'base_price'=>$offer['price'],'final_price'=>$finalPrice];
    $native=$context['observation']??null;
    if (is_array($native) && ($native['verified']??false)===true)
        $snapshot['native_entitlement']=['expire'=>$native['expire'],'quota'=>$native['quota'],'observed_at'=>time()];
    return json_encode($snapshot,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE);
}
/**
 * Original scoped offer evidence, independent of today's catalogue. The
 * scope hash commits the original offer's scope; it cannot be recovered
 * from today's mutable offer or the account's possibly larger group set.
 */
function achbotAddonHistoricalQuote(array $pay,array $context,array $pin): bool {
    if (preg_match('/\AINCREASE_(DAY|VOLUME)_([1-9][0-9]*)_([1-9][0-9]*)\z/D',$pay['type'],$m)!==1) return false;
    $s=json_decode((string)$pay['addon_scope_snapshot'],true,32,JSON_THROW_ON_ERROR);
    if (!is_array($s) || ($s['version']??null)!==1 ||
        ($s['kind']??null)!==strtolower($m[1]) || ($s['offer_id']??null)!==(int)$m[3] ||
        (int)$m[2]!==(int)$pay['order_id'] || ($s['order_id']??null)!==(int)$m[2] ||
        ($s['server_id']??null)!==(int)$pay['server_id'] ||
        ($s['provider']??null)!==($pin['provider']??null) ||
        !is_string($s['remark']??null) || $s['remark']==='' ||
        !is_int($s['units']??null) || $s['units']!==achbotPinnedAddonUnits($pay) ||
        !is_int($s['base_price']??null) || $s['base_price']<0 ||
        ($s['final_price']??null)!==achbotPromotionBasePrice($context,(int)$pay['price']) ||
        !is_string($s['scope_hash']??null) || !preg_match('/^[a-f0-9]{64}$/D',$s['scope_hash']) ||
        !is_array($s['native_groups']??null) || achbotAddonGroups($s['native_groups'])!==$s['native_groups'])
        return false;
    // Native identity is serialized in exactly the original source order.
    $identity=array_intersect_key($pin,array_flip(['remote_user_id','remote_created_at','operation_marker',
        'identity_mode','remote_username','adoption_sha256']));
    if (!is_string($s['native_identity']??null) ||
        !hash_equals($s['native_identity'],hash('sha256',json_encode($identity,JSON_THROW_ON_ERROR)))) return false;
    if (isset($pin['remote_username']) && $pin['remote_username']!==$s['remark']) return false;
    if (array_key_exists('native_entitlement',$s)) {
        $n=$s['native_entitlement'];
        if (!is_array($n) || !array_key_exists('expire',$n) ||
            ($n['expire']!==null && (!is_int($n['expire']) || $n['expire']<=0)) ||
            !array_key_exists('quota',$n) || ($n['quota']!==null && (!is_int($n['quota']) || $n['quota']<=0)) ||
            !is_int($n['observed_at']??null) || $n['observed_at']<=0) return false;
    }
    return !array_diff(array_keys($s),['version','kind','offer_id','order_id','server_id','provider','remark',
        'native_identity','native_groups','scope_hash','units','base_price','final_price','native_entitlement']);
}

/** Local quote and catalog checks: no provider HTTP; safe inside a locked SQL claim. */
function achbotAddonCurrentLocked(mysqli $db,array $pay,array $order,bool $matchBasePrice=false,?int &$currentBasePrice=null): bool {
    $type=(string)($pay['type']??'');
    if (preg_match('/^INCREASE_(DAY|VOLUME)_([1-9][0-9]*)_([1-9][0-9]*)$/D',$type,$parts)!==1)
        return false;
    $kind=strtolower($parts[1]);$offerId=(int)$parts[3];
    if ((int)$parts[2]!==(int)$order['id'] ||
        (int)($pay['order_id']??0)!==(int)$order['id'] ||
        (int)($pay['server_id']??0)!==(int)$order['server_id']) return false;
    $units=achbotPinnedAddonUnits($pay);if ($units===null) return false;
    achbotAddonSchema($db);
    $snapshot=$pay['addon_scope_snapshot']??null;
    if (!is_string($snapshot) || strlen($snapshot)>4096) return false;
    try {$s=json_decode($snapshot,true,32,JSON_THROW_ON_ERROR);}
    catch(Throwable $error){return false;}
    require_once __DIR__.'/../Finance/PromotionRules.php';
    $draft=json_decode((string)($pay['checkout_draft_context']??''),true);
    $originalPrice=achbotPromotionBasePrice(is_array($draft)?$draft:[],(int)$pay['price']);
    if (!is_array($s) || ($s['version']??null)!==1 ||
        ($s['kind']??null)!==$kind || ($s['offer_id']??null)!==$offerId ||
        ($s['order_id']??null)!==(int)$order['id'] ||
        ($s['server_id']??null)!==(int)$order['server_id'] ||
        ($s['remark']??null)!==($order['remark']??null) ||
        ($s['units']??null)!==$units ||
        ($s['final_price']??null)!==$originalPrice ||
        !is_int($s['base_price']??null) ||
        !is_string($s['scope_hash']??null) ||
        ($s['provider']??null)!=='pasarguard' ||
        !is_array($s['native_groups']??null) ||
        $s['native_groups']!==achbotAddonGroups($s['native_groups']) ||
        ($s['provider']==='pasarguard' && !is_string($s['native_identity']??null)))
        return false;
    $sid=(int)$pay['server_id'];
    $type=$db->prepare('SELECT type FROM server_config WHERE id=? LOCK IN SHARE MODE');
    if (!$type || !$type->bind_param('i',$sid) || !$type->execute())
        throw new RuntimeException('addon_server_lock_failed');
    $server=$type->get_result()->fetch_assoc();$type->close();
    if (!$server || $server['type']!==$s['provider']) return false;
    // Use the original, locally pinned Native identity and Group-set.
    // Current Native authority remains the adapter's separate responsibility.
    $context=['provider'=>$s['provider'],'server_id'=>$sid,'groups'=>$s['native_groups'],
        'pg_groups_checked'=>$s['native_groups']];
    $offers=achbotAddonCatalog($db,$kind,$context,achbotAddonQuantityRowsLocked($db,$kind,$units));
    if (count($offers)!==1) return false;
    $chosen=$offers[0];
    $matches=$chosen['id']===$offerId &&
        hash_equals($chosen['scope_hash'],$s['scope_hash']) &&
        $chosen['volume']===$units &&
        (!$matchBasePrice || $chosen['price']===$s['base_price']);
    if ($matches) $currentBasePrice=$chosen['price'];
    return $matches;
}
/** New draft creation verifies the displayed base price as well as scope.
 * First admission reuses the same locked selection without repricing. */
function achbotAddonDraftCurrent(mysqli $db,int $payId): bool {
    try {
        $pay=achbotProviderRow($db,'SELECT * FROM pays WHERE id=? FOR UPDATE','i',[$payId]);
        if (!$pay || preg_match('/^INCREASE_(DAY|VOLUME)_([1-9][0-9]*)_([1-9][0-9]*)$/D',
            (string)$pay['type'],$m)!==1) return false;
        $order=achbotProviderRow($db,'SELECT * FROM orders_list WHERE id=? FOR UPDATE','i',[(int)$m[2]]);
        return $order!==null && (int)$order['userid']===(int)$pay['user_id'] &&
            achbotAddonCurrentLocked($db,$pay,$order,true);
    } catch(Throwable $error) {return false;}
}
