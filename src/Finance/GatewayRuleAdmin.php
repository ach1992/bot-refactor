<?php
require_once __DIR__.'/../Presentation/Text.php';
require_once __DIR__.'/../Admin/Access.php';
/** AChBot Telegram administration for validated eligibility rules. */
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {
    http_response_code(404);exit;
}
require_once __DIR__ . '/../../messages/loader.php'; // ACHBOT_TEXT_CATALOG

/** UI-state token: detects superseded administrator buttons on current data.
 * 15 hex chars fit Telegram's 64-byte callback limit even for longest route.
 * It is a CAS token, not an authentication capability (webhook/role are separate).
 */
function achbotGatewayRuleControlTag(array $rule): string {
    return substr(hash('sha256',json_encode($rule,JSON_THROW_ON_ERROR)),0,15);
}
function achbotGatewayRuleCallback(string $data): ?array {
    if (strlen($data)>64) return null;
    $p=explode('|',$data);
    if (count($p)<2 || $p[0]!=='gr') return null;
    $action=$p[1];
    if (in_array($action,['k','u','b'],true)) {
        return count($p)===4 && array_key_exists($p[2],achbotPayUxAudienceMethods()) &&
            preg_match('/\A[a-f0-9]{15}\z/D',$p[3])===1
            ? ['action'=>$action,'method'=>$p[2],'expected_tag'=>$p[3]] : null;
    }
    if ($action==='e') {
        return count($p)===3 &&
            array_key_exists($p[2],achbotPayUxAudienceMethods())
            ? ['action'=>'e','method'=>$p[2],'category'=>null,
               'metric'=>null,'field'=>null,'expected_tag'=>null] : null;
    }
    if (in_array($action,['s','x'],true)) {
        return count($p)===3 && preg_match('/\A[1-9][0-9]*\z/D',$p[2])
            ? ['action'=>$action,'nonce'=>$p[2]] : null;
    }
    if (!in_array($action,['a','d','q','t','n','v','c','p','h'],true) ||
        count($p)<4 || count($p)>7 ||
        !array_key_exists($p[2],achbotPayUxAudienceMethods()) ||
        !array_key_exists($p[3],achbotGatewayRuleCategories()))
        return null;
    if (in_array($action,['a','q'],true) && count($p)!==4) return null;
    if ($action==='d' && (count($p)!==5 ||
        preg_match('/\A[1-9][0-9]*\z/D',$p[4])!==1)) return null;
    if (in_array($action,['t','h'],true) && count($p)!==5) return null;
    if (in_array($action,['v','c'],true) &&
        (count($p)!==6 || !array_key_exists($p[4],achbotGatewayRuleMetrics())))
        return null;
    if ($action==='p' && (count($p)!==7 ||
        !array_key_exists($p[4],achbotGatewayRuleMetrics()) ||
        !in_array($p[5],['all','w7','w30','x30','off'],true))) return null;
    if ($action==='n' && (count($p)!==7 ||
        !(($p[4]==='age' && $p[5]==='days') ||
          (array_key_exists($p[4],achbotGatewayRuleMetrics()) &&
           in_array($p[5],['count','days'],true))))) return null;
    $tokenIndex=match ($action) {
        't','h'=>4,'v','c'=>5,'n','p'=>6,default=>null
    };
    if ($tokenIndex!==null &&
        preg_match('/\A[a-f0-9]{15}\z/D',$p[$tokenIndex])!==1) return null;
    return ['action'=>$action,'method'=>$p[2],'category'=>$p[3],
            'metric'=>$p[4]??null,'field'=>$p[5]??null,
            'expected_tag'=>$tokenIndex!==null?$p[$tokenIndex]:null];
}
function achbotGatewayRuleStep(string $source): ?array {
    $p=explode('|',$source);
    if (count($p)===4 && $p[0]==='gr' && $p[1]==='cap' &&
        array_key_exists($p[2],achbotPayUxAudienceMethods()) &&
        preg_match('/\A[a-f0-9]{15}\z/D',$p[3])===1)
        return ['phase'=>'cap','method'=>$p[2],'baseline'=>$p[3]];
    if (count($p)===6 && $p[0]==='gr' && $p[1]==='capconfirm' &&
        array_key_exists($p[2],achbotPayUxAudienceMethods()) &&
        achbotGatewayAmountNumber($p[3])!==null &&
        preg_match('/\A[1-9][0-9]*\z/D',$p[4])===1 &&
        preg_match('/\A[a-f0-9]{15}\z/D',$p[5])===1)
        return ['phase'=>'capconfirm','method'=>$p[2],'value'=>$p[3],
            'nonce'=>$p[4],'baseline'=>$p[5]];
    if (count($p)===3 && $p[0]==='gr' && $p[1]==='exempt' &&
        array_key_exists($p[2],achbotPayUxAudienceMethods()))
        return ['phase'=>'exempt','method'=>$p[2]];
    if (count($p)<5 || $p[0]!=='gr' ||
        !in_array($p[1],['edit','confirm','delete'],true) ||
        !array_key_exists($p[2],achbotPayUxAudienceMethods()) ||
        !array_key_exists($p[3],achbotGatewayRuleCategories()) ||
        !($p[1]==='delete' ||
          ($p[4]==='age' && ($p[5]??null)==='days') ||
          (array_key_exists($p[4],achbotGatewayRuleMetrics()) &&
           in_array($p[5]??null,['count','days'],true)) )) return null;
    if ($p[1]==='edit' && (count($p)!==7 ||
        preg_match('/\A(?:0|[1-9][0-9]*)\z/D',$p[6])!==1)) return null;
    if ($p[1]==='delete' && (count($p)!==6 ||
        preg_match('/\A[1-9][0-9]*\z/D',$p[4])!==1 ||
        preg_match('/\A[a-f0-9]{64}\z/D',$p[5])!==1)) return null;
    if ($p[1]==='confirm' && (count($p)!==9 ||
        preg_match('/\A(?:0|[1-9][0-9]*)\z/D',$p[6])!==1 ||
        preg_match('/\A[1-9][0-9]*\z/D',$p[7])!==1 ||
        preg_match('/\A(?:0|[1-9][0-9]*)\z/D',$p[8])!==1)) return null;
    return ['phase'=>$p[1], 'method'=>$p[2], 'category'=>$p[3],
            'metric'=>$p[4], 'field'=>$p[5]??null,
            'value'=>$p[6]??null,'nonce'=>$p[1]==='delete'?$p[4]:($p[7]??null),
            'baseline'=>$p[1]==='confirm'?($p[8]??null):($p[1]==='edit'?($p[6]??null):null),
            'fingerprint'=>$p[1]==='delete'?$p[5]:null];
}
function achbotGatewayRuleTextInteger(string $text,bool $days): ?int {
    $text=\AchBot\Presentation\Text\decimalDigits($text);
    if (preg_match('/\A(?:0|[1-9][0-9]*)\z/D',$text)!==1) return null;
    $n=filter_var($text,FILTER_VALIDATE_INT,['options'=>['min_range'=>0]]);
    return $n!==false && achbotGatewayRuleInteger($n,$days)?$n:null;
}
/** Normalize only the admin's display formatting, not arbitrary JSON data. */
function achbotGatewayAmountInput(string $value): ?int {
    $value=\AchBot\Presentation\Text\decimalDigits(trim($value));
    if (preg_match('/\A[0-9]{1,3}(?:[,٬][0-9]{3})+\z/uD',$value)===1)
        $value=str_replace([',','٬'],'',$value);
    return achbotGatewayAmountNumber($value);
}
/** Compare the amount and its interpretation as one method-local policy.
 * A stale amount editor cannot silently write under a different mode.
 * Keep malformed field evidence distinct from a valid normalized value. */
function achbotGatewayAmountTag(array $state,string $method): string {
    $limit=achbotGatewayAmountLimit($state,$method);
    $mode=achbotGatewayAmountMode($state,$method);
    $amountMap=$state['gatewayMaxAmountToman']??[];
    $modeMap=array_key_exists('gatewayAmountMode',$state)?$state['gatewayAmountMode']:[];
    $invalid=static fn($map)=>is_array($map) && !array_is_list($map)
        ? ['field',$map[$method]??null] : ['map',$map];
    return achbotGatewayRuleControlTag([
        'amount'=>$limit!==null?['valid',$limit]:['invalid',$invalid($amountMap)],
        'mode'=>$mode!==null?['valid',$mode]:['invalid',$invalid($modeMap)]
    ]);
}
/** A deliberate toggle keeps the stored numeric amount. Restore the normal
 * cap interpretation when repairing an invalid individual mode, without
 * discarding any other method's policy or a malformed whole map. */
function achbotGatewayAmountToggleMode(array $state,string $method): array {
    $map=array_key_exists('gatewayAmountMode',$state)?$state['gatewayAmountMode']:[];
    if (!is_array($map) || ($map && array_is_list($map)))
        throw new RuntimeException('gateway_amount_mode_map_invalid');
    $mode=achbotGatewayAmountMode($state,$method);
    if ($mode==='cap') $map[$method]='fallback';
    else unset($map[$method]);
    if ($map) $state['gatewayAmountMode']=$map;
    else unset($state['gatewayAmountMode']);
    return $state;
}
function achbotGatewayAmountSet(array $state,string $method,int $limit): array {
    $map=$state['gatewayMaxAmountToman']??[];
    if (!is_array($map) || ($map && array_is_list($map))) throw new RuntimeException('gateway_amount_map_invalid');
    if ($limit===0) unset($map[$method]);
    else $map[$method]=$limit;
    if ($map) $state['gatewayMaxAmountToman']=$map;
    else unset($state['gatewayMaxAmountToman']);
    return $state;
}

/** One signed Telegram input may add or remove multiple numeric user IDs. */
function achbotGatewayExemptChanges(string $value): ?array {
    $tokens=preg_split('/[\\s,،]+/u',trim($value));
    if (!$tokens || $tokens===['']) return null;
    $changes=[];
    foreach ($tokens as $token) {
        if (preg_match('/\\A([+-]?)([1-9][0-9]*)\\z/D',$token,$match)!==1)
            return null;
        $id=filter_var($match[2],FILTER_VALIDATE_INT,
            ['options'=>['min_range'=>1]]);
        if ($id===false) return null;
        $changes[]=['id'=>$id,'remove'=>$match[1]==='-'];
    }
    return $changes;
}
/**
 * Called only inside achbotMutateBotStates, after the current actor is locked.
 * Return a targeted BOT_STATES delta and optionally an owned users.step delta.
 * All policy edits are fresh-path-specific; other fields and admins survive.
 */
function achbotGatewayRuleMutate(array $state,string $kind,string $key,
                                ?string $value,string $step,int $sourceId,
                                ?string &$newStep): array {
    $raw=array_key_exists('gatewayRules',$state)
        ? achbotGatewayRulesDecode($state['gatewayRules'])
        : ['version'=>1,'methods'=>[]];
    if ($raw===null) throw new RuntimeException('gateway_rule_document_invalid');
    $exempt=achbotGatewayRuleExemptUsersDecode(
        array_key_exists('gatewayRuleExemptUsers',$state)
            ? $state['gatewayRuleExemptUsers'] : []);
    if ($exempt===null) throw new RuntimeException('gateway_exempt_document_invalid');
    if ($kind==='number') {
        $s=achbotGatewayRuleStep($step);
        if ($s && in_array($s['phase'],['cap','capconfirm'],true)) {
            if ($step!==$key || $value===null)
                throw new RuntimeException('gateway_amount_input_not_owned');
            if ($value===achbotMessage('legacy_buttons.cancel')) {
                $newStep='none';return $state;
            }
            if ($s['phase']!=='cap') throw new RuntimeException('gateway_amount_confirmation_required');
            $n=achbotGatewayAmountInput($value);
            if ($n===null || !hash_equals($s['baseline'],achbotGatewayAmountTag($state,$s['method'])))
                throw new RuntimeException('gateway_amount_value_or_editor_stale');
            $newStep='gr|capconfirm|'.$s['method'].'|'.$n.'|'.$sourceId.'|'.$s['baseline'];
            return $state; // No ceiling change until the bound Save action.
        }
        if ($s && $s['phase']==='exempt') {
            if ($step!==$key || $value===null)
                throw new RuntimeException('gateway_exempt_input_not_owned');
            if ($value===achbotMessage('legacy_buttons.cancel')) {
                $newStep='none';return $state;
            }
            $changes=achbotGatewayExemptChanges($value);
            if ($changes===null)
                throw new RuntimeException('gateway_exempt_ids_invalid');
            $ids=array_fill_keys($exempt[$s['method']]??[],true);
            foreach ($changes as $item) {
                if ($item['remove']) unset($ids[$item['id']]);
                else $ids[$item['id']]=true;
            }
            // Keep insertion order so the operator can see the latest
            // additions without changing the stored allowlist or schema.
            $current=array_map('intval',array_keys($ids));
            if ($current) $exempt[$s['method']]=$current;
            else unset($exempt[$s['method']]);
            $state['gatewayRuleExemptUsers']=$exempt;
            $newStep='none';
            return $state;
        }
        if (!$s || $s['phase']!=='edit' || $step!==$key || $value===null)
            throw new RuntimeException('gateway_rule_input_not_owned');
        if ($value===achbotMessage('legacy_buttons.cancel')) {
            $newStep='none';
            return $state;
        }
        $n=achbotGatewayRuleTextInteger($value,$s['field']==='days');
        if ($n===null) throw new RuntimeException('gateway_rule_integer_invalid');
        $method=$s['method'];$category=$s['category'];
        $metric=$s['metric'];$field=$s['field'];
        $newStep='gr|confirm|'.$method.'|'.$category.'|'.$metric.'|'.$field.'|'.$n.'|'.$sourceId.'|'.$s['baseline'];
        return $state; // No policy change before explicit confirmation.
    }
    $parsed=achbotGatewayRuleCallback($key);
    if ($parsed===null) throw new RuntimeException('gateway_rule_action_invalid');
    $act=$parsed['action'];
    if (in_array($act,['k','u','b'],true)) {
        $method=$parsed['method'];
        if (!hash_equals($parsed['expected_tag'],achbotGatewayAmountTag($state,$method)))
            throw new RuntimeException('gateway_amount_stale_operator_button');
        if ($act==='u') return achbotGatewayAmountSet($state,$method,0);
        if ($act==='b') return achbotGatewayAmountToggleMode($state,$method);
        $newStep='gr|cap|'.$method.'|'.$parsed['expected_tag'];
        return $state;
    }
    if ($act==='e') {
        $newStep='gr|exempt|'.$parsed['method'];
        return $state;
    }
    if ($act==='s' || $act==='x') {
        $s=achbotGatewayRuleStep($step);
        if ($s===null || !in_array($s['phase'],['confirm','delete','capconfirm'],true) ||
            $s['nonce']!==$parsed['nonce'])
            throw new RuntimeException('gateway_rule_confirmation_stale');
        $newStep='none';
        if ($act==='x') return $state;
        if ($s['phase']==='capconfirm') {
            $n=achbotGatewayAmountNumber($s['value']);
            if ($n===null || !hash_equals($s['baseline'],achbotGatewayAmountTag($state,$s['method'])))
                throw new RuntimeException('gateway_amount_value_or_editor_stale');
            return achbotGatewayAmountSet($state,$s['method'],$n);
        }
        if ($s['phase']==='delete')
            throw new RuntimeException('gateway_rule_delete_requires_bound_action');
        $method=$s['method'];$category=$s['category'];
        $metric=$s['metric'];$field=$s['field'];
        $number=achbotGatewayRuleTextInteger($s['value'],$field==='days');
        if ($number===null) throw new RuntimeException('gateway_rule_value_invalid');
    } else {
        $method=$parsed['method'];$category=$parsed['category'];
        $metric=$parsed['metric'];$field=$parsed['field'];
    }
    if ($act==='d') {
        $s=achbotGatewayRuleStep($step);
        if (!$s || $s['phase']!=='delete' ||
            $s['method']!==$method || $s['category']!==$category ||
            $s['nonce']!==$parsed['metric'])
            throw new RuntimeException('gateway_rule_delete_unconfirmed');
    }
    $entries=$raw['methods'][$method]??[];
    $index=null;
    foreach ($entries as $i=>$entry) {
        if ($entry['category']===$category) {$index=$i;break;}
    }
    if ($act==='a') {
        if ($index!==null) throw new RuntimeException('gateway_rule_already_exists');
        $entries[]=achbotGatewayRuleBlank($category);
    } else {
        if ($index===null) throw new RuntimeException('gateway_rule_missing');
        // A newer update_id proves only delivery order, not whether a button
        // came from a stale screen. Compare against the rule the admin saw.
        // This includes BOTH count and days for Clear and all rule fields for
        // Toggle/Direction. Numeric Save retains its per-field CAS afterward.
        if (in_array($act,['t','v','c','n','p','h'],true) &&
            !hash_equals(achbotGatewayRuleControlTag($entries[$index]),
                         (string)$parsed['expected_tag']))
            throw new RuntimeException('gateway_rule_stale_operator_button');
        if ($act==='d' && !hash_equals($s['fingerprint'],
            hash('sha256',json_encode($entries[$index],JSON_THROW_ON_ERROR))))
            throw new RuntimeException('gateway_rule_delete_changed_since_preview');
        if ($act==='q') {
            $fingerprint=hash('sha256',json_encode($entries[$index],JSON_THROW_ON_ERROR));
            $newStep='gr|delete|'.$method.'|'.$category.'|'.$sourceId.'|'.$fingerprint;
            return $state;
        } elseif ($act==='d') {
            $newStep='none';
            array_splice($entries,$index,1);
        }
        elseif ($act==='t') $entries[$index]['enabled']=!$entries[$index]['enabled'];
        elseif ($act==='h') $entries[$index]['match_all']=!($entries[$index]['match_all']??true);
        elseif ($act==='n') {
            $baseline=$metric==='age'
                ? $entries[$index]['registration_age_days']
                : $entries[$index]['metrics'][$metric][$field];
            $newStep='gr|edit|'.$method.'|'.$category.'|'.$metric.'|'.$field.'|'.$baseline;
            return $state;
        } elseif ($act==='v') {
            $current=$entries[$index]['metrics'][$metric]['direction'];
            $entries[$index]['metrics'][$metric]['direction']=
                $current==='older'?'recent':'older';
        } elseif ($act==='c') {
            $entries[$index]['metrics'][$metric]['count']=0;
            $entries[$index]['metrics'][$metric]['days']=0;
        } elseif ($act==='p') {
            // Deliberate one-click preset with the same stale-button CAS as
            // manual edits. Presets replace only the selected metric.
            $entries[$index]['metrics'][$metric]=match ($field) {
                'all'=>['count'=>1,'days'=>0,'direction'=>'older'],
                'w7'=>['count'=>1,'days'=>7,'direction'=>'recent'],
                'w30'=>['count'=>1,'days'=>30,'direction'=>'recent'],
                'x30'=>['count'=>2,'days'=>30,'direction'=>'recent'],
                'off'=>['count'=>0,'days'=>0,'direction'=>'older'],
                default=>throw new RuntimeException('gateway_rule_preset_invalid'),
            };
        } elseif ($act==='s') {
            $current=$metric==='age'
                ? $entries[$index]['registration_age_days']
                : $entries[$index]['metrics'][$metric][$field];
            if ((string)$current!==$s['baseline'])
                throw new RuntimeException('gateway_rule_field_changed_since_editor');
            if ($metric==='age') {
                $entries[$index]['registration_age_days']=$number;
            } else $entries[$index]['metrics'][$metric][$field]=$number;
        } else throw new RuntimeException('gateway_rule_operation_unknown');
    }
    $raw['methods'][$method]=array_values($entries);
    if (achbotGatewayRulesDecode($raw)===null)
        throw new RuntimeException('gateway_rule_after_write_invalid');
    $state['gatewayRules']=$raw;
    return $state;
}
/** Current persisted operator view, never request-global cached policy. */
function achbotGatewayAdminCurrent(): ?array {
    global $connection;
    try {
        $stmt=$connection->prepare("SELECT id,value FROM setting WHERE type='BOT_STATES' ORDER BY id LIMIT 2");
        if (!$stmt || !$stmt->execute()) return null;
        $rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
        if (count($rows)!==1) return null;
        $state=json_decode((string)$rows[0]['value'],true,512,JSON_THROW_ON_ERROR);
        if (!is_array($state) || (
            array_key_exists('gatewayRules',$state) &&
            achbotGatewayRulesDecode($state['gatewayRules'])===null) ||
            achbotGatewayRuleExemptUsersDecode(
                array_key_exists('gatewayRuleExemptUsers',$state)
                    ? $state['gatewayRuleExemptUsers'] : [])===null) return null;
        return $state;
    } catch (Throwable $ignored) {return null;}
}
/** Read-only wizard prompt; the normal writer commits only a signed reply. */
function achbotGatewayAdminExemptPrompt(string $method): string {
    $state=achbotGatewayAdminCurrent();
    if ($state===null || !array_key_exists($method,achbotPayUxAudienceMethods()))
        return achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.36e4da5935');
    $ids=$state['gatewayRuleExemptUsers'][$method]??[];
    $current=$ids ? implode(', ',array_slice($ids,-10)) : '—';
    return achbotMessage('payment_settings.gateway_rule_admin.exempt_prompt',[
        'method'=>achbotPayUxAudienceMethods()[$method],
        'count'=>count($ids),'ids'=>$current]);
}
function achbotGatewayAdminAmountLabel(array $state,string $method): string {
    $n=achbotGatewayAmountLimit($state,$method);
    if ($n===null) return achbotMessage('payment_settings.gateway_rule_admin.cap_invalid');
    if ($n!==0) return achbotMessage('payment_settings.gateway_rule_admin.cap_value',['amount'=>number_format($n)]);
    return achbotGatewayAmountMode($state,$method)==='fallback'
        ? achbotMessage('payment_settings.gateway_rule_admin.fallback_disabled')
        : achbotMessage('payment_settings.gateway_rule_admin.cap_unlimited');
}
function achbotGatewayAdminAmountModeLabel(?string $mode): string {
    return match($mode) {
        'cap'=>achbotMessage('payment_settings.gateway_rule_admin.mode_cap'),
        'fallback'=>achbotMessage('payment_settings.gateway_rule_admin.mode_fallback'),
        default=>achbotMessage('payment_settings.gateway_rule_admin.cap_invalid')
    };
}
function achbotGatewayAdminAmountSaved(string $method): string {
    $state=achbotGatewayAdminCurrent();
    return $state!==null && achbotGatewayAmountMode($state,$method)==='fallback'
        ? achbotMessage('payment_settings.gateway_rule_admin.fallback_saved')
        : achbotMessage('payment_settings.gateway_rule_admin.cap_saved');
}
function achbotGatewayAdminAmountPrompt(string $method): string {
    $state=achbotGatewayAdminCurrent();
    if ($state===null || !array_key_exists($method,achbotPayUxAudienceMethods()))
        return achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.36e4da5935');
    $params=['method'=>achbotPayUxAudienceMethods()[$method],
        'limit'=>achbotGatewayAdminAmountLabel($state,$method)];
    return achbotGatewayAmountMode($state,$method)==='fallback'
        ? achbotMessage('payment_settings.gateway_rule_admin.fallback_prompt',$params)
        : achbotMessage('payment_settings.gateway_rule_admin.cap_prompt',$params);
}
function achbotGatewayAdminMarkup(array $rows): string {
    return json_encode(['inline_keyboard'=>$rows],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
}
function achbotGatewayAdminMethodFlags(string $method,array $state): string {
    $flags=[
        'nowpayments'=>['nowPaymentWallet'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.c7cf334c78'),'nowPaymentOther'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.452e2203fa')],
        'zarinpal'=>['zarinpal'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],'nextpay'=>['nextpay'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],
        'bank_transfer'=>['cartToCartState'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],
        'gift_card'=>['giftCardState'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],
        'manual_usdt'=>['manualUsdtState'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],
        'manual_trx'=>['manualUsdtState'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')],
        'wallet'=>['walletState'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')]
    ];
    $labels=[];
    foreach ($flags[$method]??[] as $key=>$label) {
        $labels[]=$label.': '.(($state[$key]??'off')==='on'?\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.be9fd3bd1b'):\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.841b8cb341'));
    }
    return implode(\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.11735aabd3'),$labels);
}
/** Consistent Telegram labels and human-readable active conditions. */
function achbotGatewayAdminMetricTitle(string $metric): string {
    $icons=['buy'=>'🛒','renew'=>'♻️','volume'=>'📦','time'=>'📅','topup'=>'💰'];
    return ($icons[$metric]??'📊').' '.achbotGatewayRuleMetrics()[$metric];
}
function achbotGatewayAdminMetricCondition(array $v): string {
    if ($v['count']===0 && $v['days']===0)
        return \achbotMessage('payment_settings.gateway_rule_admin.summary.no_condition');
    $count=max(1,$v['count']);
    if ($v['days']===0)
        return \achbotMessage('payment_settings.gateway_rule_admin.summary.all_history',['count'=>$count]);
    return \achbotMessage(
        $v['direction']==='older'
            ? 'payment_settings.gateway_rule_admin.summary.before_days'
            : 'payment_settings.gateway_rule_admin.summary.recent_days',
        ['count'=>$count,'days'=>$v['days']]);
}
function achbotGatewayAdminPage(string $data,?int $nonce=null): array {
    $state=achbotGatewayAdminCurrent();
    if ($state===null) return [
        'text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.36e4da5935'),
        'keyboard'=>achbotGatewayAdminMarkup([[['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>'userAccess']]])
    ];
    $policy=isset($state['gatewayRules'])
        ? achbotGatewayRulesDecode($state['gatewayRules'])['methods'] : [];
    $legacy=$state['gatewayAudience']??[];
    $p=explode('|',$data);
    $back=[[['text'=>\achbotMessage('legacy_buttons.back_button'),'callback_data'=>'userAccess']]];
    if ($data==='gr|l' || $data==='gatewayAudienceSettings') {
        $rows=[];$text=\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.778e46431a');
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.557fcc0258');
        foreach (achbotPayUxAudienceMethods() as $method=>$label) {
            $count=count($policy[$method]??[]);
            $suffix=array_key_exists($method,$policy)?($count.\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.5c034d60ca')):\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.17dc013fc7');
            $rows[]=[['text'=>$label.\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.3b2e8119b6').$suffix,
                       'callback_data'=>'gr|m|'.$method]];
        }
        return ['text'=>$text,'keyboard'=>achbotGatewayAdminMarkup(array_merge(
            $rows,$back))];
    }
    if (count($p)<3 || $p[0]!=='gr' ||
        !array_key_exists($p[2],achbotPayUxAudienceMethods())) return [
            'text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.1ca8c08333'),'keyboard'=>achbotGatewayAdminMarkup($back)];
    $method=$p[2];$methodLabel=achbotPayUxAudienceMethods()[$method];
    $methodBack=[[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.4b1d33d728'),'callback_data'=>'gr|l']]];
    if ($p[1]==='m' && count($p)===3) {
        $text=\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.method_label.b0c241d56f', ['methodLabel' => $methodLabel]).achbotGatewayAdminMethodFlags($method,$state)."\n";
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.cffb41a268').(achbotPayUxAudienceModes()[$legacy[$method]??'all']??\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.a3544b7c99'))."\n";
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.category_intro');
        $rows=[];
        foreach (achbotGatewayRuleCategories() as $category=>$label) {
            $rule=null;
            foreach ($policy[$method]??[] as $entry)
                if ($entry['category']===$category) {$rule=$entry;break;}
            $tag=$rule===null?\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.50c8d65df6'):($rule['enabled']?\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc'):\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.4e67bd8e34'));
            $rows[]=[['text'=>$label.\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.3b2e8119b6').$tag,
                'callback_data'=>'gr|r|'.$method.'|'.$category]];
        }
        $tag=achbotGatewayAmountTag($state,$method);
        $mode=achbotGatewayAmountMode($state,$method);
        $text.=match($mode) {
            'cap'=>achbotMessage('payment_settings.gateway_rule_admin.mode_cap_summary'),
            'fallback'=>achbotMessage('payment_settings.gateway_rule_admin.mode_fallback_summary'),
            default=>achbotMessage('payment_settings.gateway_rule_admin.mode_invalid_summary')
        };
        $params=['limit'=>achbotGatewayAdminAmountLabel($state,$method)];
        $rows[]=[['text'=>$mode==='fallback'
                ? achbotMessage('payment_settings.gateway_rule_admin.fallback_button',$params)
                : achbotMessage('payment_settings.gateway_rule_admin.cap_button',$params),
            'callback_data'=>'gr|k|'.$method.'|'.$tag]];
        $rows[]=[['text'=>achbotMessage('payment_settings.gateway_rule_admin.mode_button',[
                'mode'=>achbotGatewayAdminAmountModeLabel($mode)]),
            'callback_data'=>'gr|b|'.$method.'|'.$tag]];
        if (achbotGatewayAmountLimit($state,$method)!==0)
            $rows[]=[['text'=>$mode==='fallback'
                ? achbotMessage('payment_settings.gateway_rule_admin.fallback_clear')
                : achbotMessage('payment_settings.gateway_rule_admin.cap_clear'),
                'callback_data'=>'gr|u|'.$method.'|'.$tag]];
        $rows[]=[['text'=>achbotMessage('payment_settings.gateway_rule_admin.exempt_button'),
            'callback_data'=>'gr|e|'.$method]];
        require_once __DIR__.'/PhoneAssurance.php';
        try {
            $phonePolicy=achbotPhoneAssurancePolicy($state,$method,time());
            $phoneLabel=achbotMessage('phone_admin.title').' — '.achbotPhoneModeLabel($phonePolicy['mode']);
        } catch (Throwable $ignored) {$phoneLabel=achbotMessage('phone_admin.unavailable');}
        $rows[]=[['text'=>$phoneLabel,'callback_data'=>'gr|ph|'.$method]];
        return ['text'=>$text,'keyboard'=>achbotGatewayAdminMarkup(
            array_merge($rows,$methodBack))];
    }
    if (count($p)<4 || !array_key_exists($p[3],achbotGatewayRuleCategories()))
        return achbotGatewayAdminPage('gr|m|'.$method);
    $category=$p[3];$categoryLabel=achbotGatewayRuleCategories()[$category];
    $r=null;
    foreach ($policy[$method]??[] as $entry)
        if ($entry['category']===$category) {$r=$entry;break;}
    $ruleBack=[[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.557627db84'),'callback_data'=>'gr|m|'.$method]]];
    $prefix=$method.'|'.$category;
    if ($p[1]==='q' && count($p)===4 && $r!==null) {
        if (!$nonce || $nonce<=0)
            return ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.78eea75cd9'),
                'keyboard'=>achbotGatewayAdminMarkup($ruleBack)];
        return ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.50abbe7e6f', ['categoryLabel' => $categoryLabel, 'methodLabel' => $methodLabel]).
            \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.63f13c4d9f'),
            'keyboard'=>achbotGatewayAdminMarkup([
                [['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.909c78e8f7'),'callback_data'=>'gr|d|'.$prefix.'|'.$nonce]],
                [['text'=>\achbotMessage('labels.dismiss'),'callback_data'=>'gr|x|'.$nonce]]
            ])];
    }
    if ($r===null) {
        return ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.method_label_category_label.2d180b42ba', ['methodLabel' => $methodLabel, 'categoryLabel' => $categoryLabel]).
            \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.c050f2e620').
            \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.9a38991a3b'),
            'keyboard'=>achbotGatewayAdminMarkup([
                [['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.f9e2c2e01e'),'callback_data'=>'gr|a|'.$prefix]],
                ...$ruleBack])];
    }
    if ($p[1]==='f' && count($p)===5 &&
        array_key_exists($p[4],achbotGatewayRuleMetrics())) {
        $metric=$p[4];$v=$r['metrics'][$metric];
        $tag=achbotGatewayRuleControlTag($r);
        $text=\achbotMessage('payment_settings.gateway_rule_admin.summary.metric_heading',[
            'method'=>$methodLabel,'category'=>$categoryLabel,
            'metric'=>achbotGatewayAdminMetricTitle($metric)]);
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.current_condition',[
            'condition'=>achbotGatewayAdminMetricCondition($v)]);
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.metric_explanation');
        $rows=[
            [['text'=>\achbotMessage('payment_settings.gateway_rule_admin.preset.all'),
              'callback_data'=>'gr|p|'.$prefix.'|'.$metric.'|all|'.$tag]],
            [
              ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.preset.w7'),
               'callback_data'=>'gr|p|'.$prefix.'|'.$metric.'|w7|'.$tag],
              ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.preset.w30'),
               'callback_data'=>'gr|p|'.$prefix.'|'.$metric.'|w30|'.$tag]
            ],
            [['text'=>\achbotMessage('payment_settings.gateway_rule_admin.preset.x30'),
              'callback_data'=>'gr|p|'.$prefix.'|'.$metric.'|x30|'.$tag]],
            [['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.4402a7a7da'),
              'callback_data'=>'gr|n|'.$prefix.'|'.$metric.'|count|'.$tag],
             ['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.38748be977'),
              'callback_data'=>'gr|n|'.$prefix.'|'.$metric.'|days|'.$tag]],
        ];
        $rows[]=[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.summary.direction_button',[
            'direction'=>$v['direction']==='older'
                ? \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.12186b2949')
                : \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.c6bdd72afe')]),
            'callback_data'=>'gr|v|'.$prefix.'|'.$metric.'|'.$tag]];
        $rows[]=[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.preset.off'),
                  'callback_data'=>'gr|c|'.$prefix.'|'.$metric.'|'.$tag]];
        $rows[]=[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.summary.back_rule'),
                  'callback_data'=>'gr|r|'.$prefix]];
        return ['text'=>$text,'keyboard'=>achbotGatewayAdminMarkup($rows)];
    }
    $text=\achbotMessage('payment_settings.gateway_rule_admin.summary.rule_heading',[
        'method'=>$methodLabel,'category'=>$categoryLabel]);
    $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.enabled',[
        'enabled'=>$r['enabled']
            ? \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_method_flags.text.a3fa2a3ffc')
            : \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.4e67bd8e34')]);
    $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.member_age',[
        'days'=>$r['registration_age_days']===0
            ? \achbotMessage('payment_settings.gateway_rule_admin.summary.no_condition')
            : $r['registration_age_days']]);
    $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.active_conditions');
    $active=0;
    foreach (achbotGatewayRuleMetrics() as $metric=>$label) {
        $v=$r['metrics'][$metric];
        if ($v['count']===0 && $v['days']===0) continue;
        $text.=achbotGatewayAdminMetricTitle($metric).': '.achbotGatewayAdminMetricCondition($v)."\n";
        $active++;
    }
    if ($active===0)
        $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.no_transaction_conditions');
    $text.=achbotMessage('payment_settings.gateway_rule_admin.summary.match_mode',[
        'mode'=>($r['match_all']??true)?'AND':'OR']);
    $text.=\achbotMessage('payment_settings.gateway_rule_admin.summary.rule_help');
    $tag=achbotGatewayRuleControlTag($r);
    $rows=[[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.summary.age_button'),
              'callback_data'=>'gr|n|'.$prefix.'|age|days|'.$tag]]];
    foreach (achbotGatewayRuleMetrics() as $metric=>$label)
        $rows[]=[['text'=>achbotGatewayAdminMetricTitle($metric).
            \achbotMessage('payment_settings.gateway_rule_admin.summary.edit_suffix'),
            'callback_data'=>'gr|f|'.$prefix.'|'.$metric]];
    $rows[]=[
        ['text'=>($r['match_all']??true)
            ? achbotMessage('payment_settings.gateway_rule_admin.combine_on')
            : achbotMessage('payment_settings.gateway_rule_admin.combine_off'),
         'callback_data'=>'gr|h|'.$prefix.'|'.$tag],
        ['text'=>achbotMessage('payment_settings.gateway_rule_admin.combine_label'),
         'callback_data'=>'gr|h|'.$prefix.'|'.$tag]
    ];
    $rows[]=[['text'=>$r['enabled']
        ? \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.fe79dd4aa2')
        : \achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.text.9dda803abf'),
         'callback_data'=>'gr|t|'.$prefix.'|'.$tag]];
    $rows[]=[['text'=>\achbotMessage('payment_settings.gateway_rule_admin.gateway_admin_page.button.661846f2c0'),
              'callback_data'=>'gr|q|'.$prefix]];
    return ['text'=>$text,'keyboard'=>achbotGatewayAdminMarkup(array_merge($rows,$ruleBack))];
}

function achbotGatewayAdminCanView($update,int $actor,int $chat,int $message,
                                   int $primary,string $data): bool {
    global $connection;
    try {
        if ($actor<=0 || $primary<=0 || $actor!==$chat || $message<=0 ||
            !function_exists('achbotWebhookIngressAuthenticated') ||
            !achbotWebhookIngressAuthenticated()) return false;
        if (!function_exists('achbotDirectGiftWebhook'))
            require_once __DIR__.'/../Subscription/DirectGift.php';
        achbotDirectGiftWebhook($update,$actor,$chat,$message,$data,'callback');
        $stmt=$connection->prepare('SELECT id,isAdmin,step FROM users WHERE userid=? LIMIT 2');
        if (!$stmt) return false;
        $stmt->bind_param('i',$actor);
        if (!$stmt->execute()) return false;
        $rows=$stmt->get_result()->fetch_all(MYSQLI_ASSOC);$stmt->close();
        $capability=($data==='gatewayAudienceSettings' || str_starts_with($data,'gr|'))
            ? 'gateway_rules' : 'gateways';
        return count($rows)===1 && $rows[0]['step']!=='banned' &&
            ($actor===$primary || (int)$rows[0]['isAdmin']===1) &&
            achbotAdminCan($capability,$actor);
    } catch (Throwable $ignored) { return false;}
}
