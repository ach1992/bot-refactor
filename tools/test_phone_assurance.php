<?php
declare(strict_types=1);
require_once __DIR__.'/../src/Finance/PhoneAssurance.php';

function same(mixed $expected,mixed $actual,string $label): void {
    if ($expected!==$actual) throw new RuntimeException($label);
}
// Synthetic numbers: check only international syntax and Iranian country format.
// These cases deliberately include fixed lines and unassigned-looking ranges.
$cases=[
    ['+989121234567','+989121234567',true,true],
    ['989121234567','+989121234567',true,true],
    ['00989121234567','+989121234567',true,true],
    ['+98 (912) 123-4567','+989121234567',true,true],
    ['+989412345678','+989412345678',true,true],
    ['+982112345678','+982112345678',true,true],
    ['+447700900123','+447700900123',true,false],
    ['+12025550123','+12025550123',true,false],
    ['+442079460123','+442079460123',true,false],
    ['+88801234567','+88801234567',true,false],
    ['+999123456789','+999123456789',true,false],
    ['09121234567',null,false,false],
    ['+9809121234567','+9809121234567',true,false],
    ['+98912123456','+98912123456',true,false],
    ['+9891212345678','+9891212345678',true,false],
    ['+989121234567 ext 12',null,false,false],
    ['+9891212345670000',null,false,false],
    ['+98', '+98',true,false],
    ['+0',null,false,false],
    ['',null,false,false],
    ['invalid',null,false,false],
    ['+98+9121234567',null,false,false]
];
foreach ($cases as [$raw,$canonical,$any,$iran]) {
    $n=achbotPhoneInternational($raw);
    same($canonical,$n,'canonical');
    same($any,$n!==null && achbotPhoneSatisfiesMode($n,'mobile'),'any mode');
    same($iran,$n!==null && achbotPhoneSatisfiesMode($n,'iran_mobile'),'iran mode');
}
$user=['phone'=>'+989121234567','phone_verified_at'=>null,'phone_verification_source'=>null];
same(false,achbotPhoneIdentitySatisfies($user,'iran_mobile'),'legacy unknown');
$user['phone_verified_at']='2026-12-05 00:00:00.000000';
$user['phone_verification_source']='telegram_contact';
same(true,achbotPhoneIdentitySatisfies($user,'iran_mobile'),'own contact proof');
$user['phone']='989121234567';
same(false,achbotPhoneIdentitySatisfies($user,'iran_mobile'),'noncanonical persisted proof');
same(false,achbotPhoneIdentitySatisfies($user,'mobile'),'noncanonical persisted proof any country');
same('••••4567',achbotPhoneMasked($user['phone']),'masked');
$frame=(object)['message'=>(object)['message_id'=>1,'from'=>(object)['id'=>42],
    'chat'=>(object)['id'=>42,'type'=>'private'],
    'contact'=>(object)['user_id'=>42,'phone_number'=>'+989121234567']]];
same('+989121234567',achbotPhoneOwnContact($frame,42),'own contact');
unset($frame->message->contact->user_id);
same(null,achbotPhoneOwnContact($frame,42),'missing contact identity');
$frame->message->contact->user_id=43;
same(null,achbotPhoneOwnContact($frame,42),'foreign contact identity');
$frame->message->contact->user_id=42;
$frame->message->forward_origin=(object)[];
same(null,achbotPhoneOwnContact($frame,42),'forwarded contact');
unset($frame->message->forward_origin);
$frame->message->chat->type='group';
same(null,achbotPhoneOwnContact($frame,42),'nonprivate contact');

$now=1790000000;
same(achbotPhoneAssuranceDefault(),achbotPhoneAssurancePolicy([],'wallet',$now),'off default');
$policy=['mode'=>'iran_mobile','exemption'=>['kind'=>'all','conditions'=>[
    ['kind'=>'registered','operator'=>'at_least','days'=>30],
    ['kind'=>'history','metric'=>'buy','operator'=>'at_least','count'=>1]
]],'exempt_users'=>[42]];
$states=['gatewayRuleExemptUsers'=>['wallet'=>[99]],'gatewayPhoneAssurance'=>['version'=>1,'methods'=>['bank_transfer'=>$policy]]];
same($policy,achbotPhoneAssurancePolicy($states,'bank_transfer',$now),'typed policy');
same(achbotPhoneAssuranceDefault(),achbotPhoneAssurancePolicy($states,'wallet',$now),'independent method');
foreach ([null,[],['version'=>2,'methods'=>[]],['version'=>1,'methods'=>['unregistered'=>$policy]],
    ['version'=>1,'methods'=>['bank_transfer'=>array_replace($policy,['mode'=>'invalid'])]],
    ['version'=>1,'methods'=>['bank_transfer'=>array_replace($policy,['exempt_users'=>[42,42]])]],
    ['version'=>1,'methods'=>['bank_transfer'=>array_replace($policy,['exemption'=>['kind'=>'any','conditions'=>[]]])]]
] as $bad) {
    try {achbotPhoneAssuranceDecode($bad,$now);throw new RuntimeException('accepted invalid policy');}
    catch (InvalidArgumentException $e) {}
}
echo json_encode(["status"=>"PASS","country_format_cases"=>count($cases),"checks"=>["native_contact_source","verification_provenance","typed_policy"]]),"\n";
