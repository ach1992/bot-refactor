<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** Source-independent tree coordinates. Editor navigation never trusts
 * indexes not present in the actual current draft. */
function achbotConditionTreeNode(array $node,array $path): array {
    foreach ($path as $i) {
        if (!is_int($i) || !isset($node['conditions'][$i]) || !in_array($node['kind'],['all','any'],true))
            throw new DomainException('promotion_editor_stale');
        $node=$node['conditions'][$i];
    }
    return $node;
}
function achbotConditionTreeReplace(array &$node,array $path,array $new): void {
    if (!$path) {$node=$new;return;}
    $i=array_shift($path);
    if (!isset($node['conditions'][$i])) throw new DomainException('promotion_editor_stale');
    achbotConditionTreeReplace($node['conditions'][$i],$path,$new);
}

/** One combination control for every existing ALL/ANY group. A toggle
 * only changes the connective; children, order and literal values survive. */
function achbotConditionTreeToggleCombination(array $node): array {
    if (!in_array($node['kind']??null,['all','any'],true) || !is_array($node['conditions']??null))
        throw new DomainException('promotion_editor_stale');
    $node['kind']=$node['kind']==='all'?'any':'all';
    return $node;
}
function achbotConditionTreeCombinationLabel(array $node): string {
    return achbotMessage($node['kind']==='all'?'payment.customer_groups.group_all':'payment.customer_groups.group_any');
}
/** A leaf has no connective yet. Start an ALL group; domain owners may
 * treat their own initial placeholder as an empty group. */
function achbotConditionTreeMakeGroup(array $node,bool $emptyPlaceholder=false): array {
    if (isset($node['conditions'])) throw new DomainException('promotion_editor_stale');
    return ['kind'=>'all','conditions'=>$emptyPlaceholder?[]:[$node]];
}
