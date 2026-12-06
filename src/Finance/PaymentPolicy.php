<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/**
 * Typed payment policy composition. Registered definitions are PHP source
 * owned; persisted nodes can select a type and typed arguments, never code.
 * Validation is independent of evaluation, including disabled access paths.
 * This module does not know any payment method, proof transport or database.
 */
function achbotMethodPolicyFields(array $value,array $fields): void {
    if (array_diff($fields,array_keys($value)) || array_diff(array_keys($value),$fields))
        throw new InvalidArgumentException('payment_policy_fields');
}
function achbotMethodPolicyNode(mixed $raw,array $definitions,bool $allowRequirements=true): array {
    if (!is_array($raw) || !is_string($raw['kind']??null))
        throw new InvalidArgumentException('payment_policy_node');
    $kind=$raw['kind'];
    if ($kind==='all' || $kind==='any') {
        achbotMethodPolicyFields($raw,['kind','conditions']);
        if (!is_array($raw['conditions']) || !array_is_list($raw['conditions']) || !$raw['conditions'])
            throw new InvalidArgumentException('payment_policy_empty_group');
        $children=[];
        foreach ($raw['conditions'] as $child)
            $children[]=achbotMethodPolicyNode($child,$definitions,$allowRequirements);
        return ['kind'=>$kind,'conditions'=>$children];
    }
    achbotMethodPolicyFields($raw,['kind','args']);
    $definition=$definitions[$kind]??null;
    if (!is_array($raw['args']) || !is_array($definition) ||
        !in_array($definition['type']??null,['condition','requirement'],true) ||
        (!$allowRequirements && $definition['type']==='requirement'))
        throw new InvalidArgumentException('payment_policy_leaf');
    return ['kind'=>$kind,'args'=>($definition['validate'])($raw['args'])];
}
function achbotMethodPolicyNodeList(mixed $raw,array $definitions,bool $allowRequirements=true): array {
    if (!is_array($raw) || !array_is_list($raw))
        throw new InvalidArgumentException('payment_policy_node_list');
    return array_map(static fn($node)=>achbotMethodPolicyNode($node,$definitions,$allowRequirements),$raw);
}
function achbotMethodPolicyPaths(mixed $raw,array $definitions): array {
    if (!is_array($raw) || !array_is_list($raw))
        throw new InvalidArgumentException('payment_policy_paths');
    $paths=[];$ids=[];
    foreach ($raw as $path) {
        if (!is_array($path)) throw new InvalidArgumentException('payment_policy_path');
        achbotMethodPolicyFields($path,['id','name','enabled','expression']);
        if (!is_string($path['id']) || $path['id']==='' || isset($ids[$path['id']]) ||
            !is_string($path['name']) || !is_bool($path['enabled']))
            throw new InvalidArgumentException('payment_policy_path_identity');
        $ids[$path['id']]=true;
        $paths[]=['id'=>$path['id'],'name'=>$path['name'],'enabled'=>$path['enabled'],
            'expression'=>achbotMethodPolicyNode($path['expression'],$definitions)];
    }
    return $paths;
}
function achbotMethodPolicyMethod(mixed $raw,array $definitions): array {
    if (!is_array($raw)) throw new InvalidArgumentException('payment_policy_method');
    achbotMethodPolicyFields($raw,['first_admission_constraints','access','global_requirements']);
    return ['first_admission_constraints'=>achbotMethodPolicyNodeList($raw['first_admission_constraints'],$definitions,false),
        'access'=>achbotMethodPolicyPaths($raw['access'],$definitions),
        'global_requirements'=>achbotMethodPolicyPaths($raw['global_requirements'],$definitions)];
}
function achbotMethodPolicyLeaf(string $kind,array $args=[]): array {
    return ['kind'=>$kind,'args'=>$args];
}
function achbotMethodPolicyGroup(string $kind,array $children): array {
    if (!$children) throw new InvalidArgumentException('payment_policy_empty_group');
    return count($children)===1?$children[0]:['kind'=>$kind,'conditions'=>$children];
}
function achbotMethodPolicyPath(string $id,array $expression,bool $enabled=true): array {
    return ['id'=>$id,'name'=>'','enabled'=>$enabled,'expression'=>$expression];
}
function achbotMethodPolicyEnabledExpressions(array $paths): Generator {
    foreach ($paths as $path) if ($path['enabled']) yield $path['expression'];
}
function achbotMethodPolicyDocument(mixed $raw,array $methodKeys,array $definitions,int $version=1): array {
    if (!is_array($raw)) throw new InvalidArgumentException('payment_policy_document');
    achbotMethodPolicyFields($raw,['version','methods']);
    if ($raw['version']!==$version || !is_array($raw['methods']) ||
        array_diff($methodKeys,array_keys($raw['methods'])) || array_diff(array_keys($raw['methods']),$methodKeys))
        throw new InvalidArgumentException('payment_policy_methods');
    $methods=[];
    foreach ($methodKeys as $key) $methods[$key]=achbotMethodPolicyMethod($raw['methods'][$key],$definitions);
    return ['version'=>$version,'methods'=>$methods];
}
function achbotMethodPolicyFingerprint(array $value): string {
    return hash('sha256',json_encode($value,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES));
}
function achbotMethodPolicyDecision(string $status,string $reason,array $actions=[]): array {
    return ['status'=>$status,'reason'=>$reason,'actions'=>$actions];
}

/** Evaluate validated nodes. Actions are possible next proof steps, not
 * a Cartesian product of full solutions. Re-evaluate after any proof.
 * An unknown mandatory fact cannot authorize or justify a challenge;
 * an independent already-satisfied alternative wins over irrelevant proof.
 * A source read exception remains an exception, never a guessed fact.
 */
function achbotMethodPolicyCombine(string $kind,iterable $nodes,callable $evaluate): array {
    $actions=[];$unknown=false;
    foreach ($nodes as $node) {
        $result=$evaluate($node);
        $status=$result['status'];
        if ($kind==='all' && $status==='DENY') return $result;
        if ($kind==='any' && $status==='ALLOW') return $result;
        if ($status==='DEFERRED') $unknown=true;
        foreach ($result['actions'] as $action) $actions[$action['id']]=$action;
    }
    if ($kind==='all' && $unknown) return achbotMethodPolicyDecision('DEFERRED','mandatory_fact_unavailable');
    if ($actions) return achbotMethodPolicyDecision('NEEDS_ACTION','proof_required',array_values($actions));
    if ($unknown) return achbotMethodPolicyDecision('DEFERRED','alternative_fact_unavailable');
    return $kind==='all'?achbotMethodPolicyDecision('ALLOW','all_satisfied'):
        achbotMethodPolicyDecision('DENY','no_access_path');
}
function achbotMethodPolicyEvaluateNode(array $node,array $definitions,array $context): array {
    $kind=$node['kind'];
    if ($kind==='all' || $kind==='any')
        return achbotMethodPolicyCombine($kind,$node['conditions'],
            static fn($child)=>achbotMethodPolicyEvaluateNode($child,$definitions,$context));
    $definition=$definitions[$kind];
    $status=($definition['evaluate'])($node['args'],$context);
    if (!in_array($status,['ALLOW','DENY','DEFERRED','NEEDS_ACTION'],true) ||
        ($status==='NEEDS_ACTION' && $definition['type']!=='requirement'))
        throw new LogicException('payment_policy_definition_result');
    $actions=$status==='NEEDS_ACTION'?[['id'=>achbotMethodPolicyFingerprint($node),
        'kind'=>$kind,'args'=>$node['args']]]:[];
    return achbotMethodPolicyDecision($status,$kind,$actions);
}

/** Only use this pure result after outer capability, unique actor and
 * immutable commercial context checks. Global constraints and requirements
 * are AND with the enabled alternative paths. No execution/settlement
 * state belongs in this evaluator. Empty access is an explicit deny. */
function achbotMethodPolicyEvaluate(array $method,array $definitions,array $context): array {
    $eval=static fn($node)=>achbotMethodPolicyEvaluateNode($node,$definitions,$context);
    $constraints=achbotMethodPolicyCombine('all',$method['first_admission_constraints'],$eval);
    if ($constraints['status']!=='ALLOW') return $constraints;
    $access=achbotMethodPolicyCombine('any',achbotMethodPolicyEnabledExpressions($method['access']),$eval);
    if (in_array($access['status'],['DENY','DEFERRED'],true)) return $access;
    $global=achbotMethodPolicyCombine('all',achbotMethodPolicyEnabledExpressions($method['global_requirements']),$eval);
    return achbotMethodPolicyCombine('all',[$access,$global],static fn($result)=>$result);
}

/** Rank feasible proof steps without materializing every AND/OR solution.
 * Simulate only a source-declared requirement implication, never a
 * customer fact. Returned actions remain unfulfilled; the authoritative
 * result is unchanged. Memoized facts belong to the original snapshot. */
function achbotMethodPolicyOrderActions(array $method,array $definitions,array $context,array $decision): array {
    if ($decision['status']!=='NEEDS_ACTION' || count($decision['actions'])<2) return $decision;
    $ranked=[];
    foreach ($decision['actions'] as $action) {
        $kind=$action['kind'];$def=$definitions[$kind];$hypothetical=$definitions;
        $covers=$def['covers']??static fn($given,$required)=>$given===$required;
        $original=$def['evaluate'];
        $hypothetical[$kind]['evaluate']=static fn($args,$ctx)=>
            $covers($action['args'],$args)?'ALLOW':$original($args,$ctx);
        $next=achbotMethodPolicyEvaluate($method,$hypothetical,$context);
        $ranked[]=['action'=>$action,'remaining'=>$next['status']==='ALLOW'?0:
            ($next['status']==='NEEDS_ACTION'?count($next['actions']):PHP_INT_MAX),
            'rank'=>isset($def['rank'])?($def['rank'])($action['args']):0];
    }
    usort($ranked,static fn($a,$b)=>[$a['remaining'],$a['rank']]<=>[$b['remaining'],$b['rank']]);
    $decision['actions']=array_column($ranked,'action');
    return $decision;
}
