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
