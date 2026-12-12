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
// Inversion is independent of a group's ALL/ANY connective.
function achbotConditionTreeToggleNegation(array $node): array {
    if (isset($node['negated'])) unset($node['negated']);
    else $node['negated']=true;
    return $node;
}
function achbotConditionTreeNegationLabel(array $node): string {
    return achbotMessage(isset($node['negated'])?'payment.promotions.negation_on':'payment.promotions.negation_off');
}
function achbotConditionTreeNegationSummary(string $label,array $node): string {
    return isset($node['negated'])?achbotMessage('payment.promotions.negation_summary',['condition'=>$label]):$label;
}
function achbotConditionTreeCombinationLabel(array $node): string {
    return achbotMessage($node['kind']==='all'?'payment.customer_groups.group_all':'payment.customer_groups.group_any');
}
/** Initial choice remains explicit; only an existing group's
 * connective is changed by the single combination toggle. */
function achbotConditionTreeGroupChoices(): array {
    return ['all'=>achbotMessage('payment.promotions.guide_all_conditions'),
        'any'=>achbotMessage('payment.promotions.guide_any_condition')];
}
function achbotConditionTreeMakeGroup(array $node,string $kind,bool $emptyPlaceholder=false): array {
    if (isset($node['conditions']) || !in_array($kind,['all','any'],true))
        throw new DomainException('promotion_editor_stale');
    return ['kind'=>$kind,'conditions'=>$emptyPlaceholder?[]:[$node]];
}

/** Shared structural operations; domain validation and draft publication
 * remain with the caller. Empty groups are allowed only in an editor. */
function achbotConditionTreePutChild(array $group,?int $index,array $child): array {
    if (!in_array($group['kind']??null,['all','any'],true) || !is_array($group['conditions']??null))
        throw new DomainException('promotion_editor_stale');
    if ($index===null) $group['conditions'][]=$child;
    elseif (isset($group['conditions'][$index])) $group['conditions'][$index]=$child;
    else throw new DomainException('promotion_editor_stale');
    return $group;
}
function achbotConditionTreeRemoveChild(array $group,int $index): array {
    achbotConditionTreeNode($group,[$index]);
    array_splice($group['conditions'],$index,1);
    return $group;
}
/** Append within an already selected group; the root remains domain-owned. */
function achbotConditionTreeAppendChild(array &$root,array $path,array $child): void {
    $parent=achbotConditionTreeNode($root,$path);
    achbotConditionTreeReplace($root,$path,achbotConditionTreePutChild($parent,null,$child));
}

/** A nested construction is separate from its parent until confirmation.
 * The frame also owns the exact navigation origin (page or offset).
 * Domain editors validate the resulting tree before inserting/replacing it. */
function achbotConditionTreeBeginStage(array &$cursor,array $tree,?int $index,string $pageKey): void {
    $frame=['tree'=>$tree,'index'=>$index,'parent_page'=>$cursor[$pageKey]??0];
    if (isset($cursor['path'])) {
        $frame['parent_path']=$cursor['path'];$frame['parent_pages']=$cursor['parent_pages']??[];
        $cursor['path']=[];$cursor['parent_pages']=[];
    }
    $cursor['stages'][]=$frame;$cursor[$pageKey]=0;
}
function &achbotConditionTreeStagedRoot(array &$cursor): array {
    if (empty($cursor['stages'])) throw new DomainException('promotion_editor_stale');
    return $cursor['stages'][array_key_last($cursor['stages'])]['tree'];
}
function achbotConditionTreeEndStage(array &$cursor,string $pageKey): array {
    if (empty($cursor['stages'])) throw new DomainException('promotion_editor_stale');
    $frame=array_pop($cursor['stages']);$cursor[$pageKey]=$frame['parent_page'];
    if (isset($frame['parent_path'])) {
        $cursor['path']=$frame['parent_path'];$cursor['parent_pages']=$frame['parent_pages'];
    }
    return $frame;
}

/** Common parent/child cursor, independent of page-number or offset units. */
function achbotConditionTreeEnter(array &$cursor,array $node,int $index,string $pageKey): void {
    achbotConditionTreeNode($node,[$index]);
    $cursor['parent_pages'][]=$cursor[$pageKey]??0;
    $cursor['path'][]=$index;$cursor[$pageKey]=0;
}
function achbotConditionTreeLeave(array &$cursor,string $pageKey): void {
    if (empty($cursor['path'])) throw new DomainException('promotion_editor_stale');
    array_pop($cursor['path']);
    $cursor[$pageKey]=!empty($cursor['parent_pages'])?array_pop($cursor['parent_pages']):0;
}
/** Iterate children with consistent stable hierarchical display coordinates. */
function achbotConditionTreeChildren(array $node,string $prefix): Generator {
    foreach ($node['conditions']??[] as $i=>$child) yield $prefix.($i+1).'. '=>$child;
}
