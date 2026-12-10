<?php
declare(strict_types=1);
if (realpath($_SERVER['SCRIPT_FILENAME']??'')===__FILE__) {http_response_code(404);exit;}

/** The destination is a catalogue reference, not an authorization, quote
 * or arbitrary callback. The ID domain is the canonical signed INT key. */
function achbotPlanDestinationId(mixed $id): ?int {
    if (!is_int($id) && (!is_string($id) || !preg_match('/^[1-9][0-9]{0,9}$/D',$id))) return null;
    $n=filter_var($id,FILTER_VALIDATE_INT,['options'=>['min_range'=>1,'max_range'=>2147483647]]);
    return $n===false?null:$n;
}
function achbotPlanDestinationPayload(int $plan,int $category,?string $tracking=null): string {
    if (achbotPlanDestinationId($plan)===null || achbotPlanDestinationId($category)===null ||
        ($tracking!==null && !preg_match('/^[a-f0-9]{32}$/D',$tracking)))
        throw new InvalidArgumentException('purchase_plan_destination');
    return ($tracking===null?'buy_plan_':'buy_ad_'.$tracking.'_').$plan.'_'.$category;
}
function achbotPlanDestinationParse(string $payload): ?array {
    if (!preg_match('/\Abuy_(?:plan|ad_([a-f0-9]{32}))_([1-9][0-9]{0,9})_([1-9][0-9]{0,9})\z/D',$payload,$m)) return null;
    $plan=achbotPlanDestinationId($m[2]);$category=achbotPlanDestinationId($m[3]);
    if ($plan===null || $category===null) return null;
    return ['plan'=>$plan,'category'=>$category,'tracking'=>$m[1]!==''?$m[1]:null];
}
