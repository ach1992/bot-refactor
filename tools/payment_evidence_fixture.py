"""Reusable current-schema test fixture; not a standalone historical suite."""
from __future__ import annotations
import base64
import datetime as dt
import hashlib
import hmac
import http.server
import urllib.parse
import json
def fixture_gift_code(label):
    """Canonical issuer-shaped synthetic code; the fake /verify owns identity."""
    raw=hashlib.sha512(('AChBot evidence fixture / '+label).encode()).digest()[:52]
    token=base64.b32encode(raw).decode('ascii').rstrip('=')
    assert len(token)==84
    return 'AG2-K1-'+'-'.join(token[i:i+5] for i in range(0,84,5))
DRIVER=r'''<?php
define('ACHBOT_PAYMENT_EVIDENCE_TEST_TRANSPORT',true);
require $argv[1];
mysqli_report(MYSQLI_REPORT_ERROR|MYSQLI_REPORT_STRICT);
$db=new mysqli('localhost','root','',$argv[3],0,$argv[2]);
$db->set_charset('utf8mb4');
// Fixture timestamps are UTC; make UNIX_TIMESTAMP independent of host TZ.
$db->query("SET time_zone='+00:00'");
$spec=json_decode($argv[4],true,32,JSON_THROW_ON_ERROR);
$GLOBALS['telegramWebhookSecret']=$spec['webhook']??'fixture-webhook-secret-32-bytes-123456';
$keys=['smsApiUrl'=>$spec['base'].'/wp-json/ach-pay-manager/v1',
 'smsApiTimezone'=>'UTC','smsApiCalendar'=>'gregorian',
 'giftApiUrl'=>$spec['base'].'/wp-json/ach-gcw/v2','giftApiKeyId'=>'fixture-client',
 'giftApiAmountUnit'=>'toman'];
$keys['smsApiToken']=achbotPaymentEvidenceProtect('setting:smsApiToken',['value'=>'fixture-sms-secret']);
$keys['giftApiSecret']=achbotPaymentEvidenceProtect('setting:giftApiSecret',['value'=>'fixture-gift-secret']);
foreach($spec['keys']??[] as $key=>$value)$keys[$key]=$value;
$states=['smsApiVerifyState'=>'on','giftApiVerifyState'=>'on'];
$method=$spec['method']??'bank_transfer';
$p=achbotPaymentEvidenceProfile($method,$keys,$states);
$id=(int)($spec['pay_id']??0);
$pay=$id?$db->query('SELECT * FROM pays WHERE id='.$id)->fetch_assoc():null;
$a=$id?$db->query('SELECT * FROM payment_attempts WHERE pay_row_id='.$id)->fetch_assoc():null;
$profile=$a?achbotPaymentEvidenceSnapshot($pay,$a):$p;
if(isset($spec['hostile_field']) && $profile)$profile['amount_field']=$spec['hostile_field'];
if(isset($spec['pin_hostile']) && $p)$p['amount_field']=$spec['pin_hostile'];
$result=null;
switch($spec['op']){
case 'ready':$result=achbotPaymentEvidenceSchemaReady($db);break;
case 'bank_scan':
 require_once dirname($argv[1]).'/ApiPayments.php';
 $claim=achbotPaymentEvidenceClaim($db,$id);
 if (!$claim) {$result='no_claim';break;}
 $result=achbotApiPaymentCheckBank($db,$claim);
 achbotPaymentEvidenceDefer($db,$id,$claim['token'],
     $result==='monitoring'?'monitoring':'proven',20);
 break;
case 'profile':
 $result=['valid'=>$p!==null,'source'=>$p['source_key']??null,'endpoint'=>$p['endpoint_sha256']??null,
  'amount_field'=>$p['amount_field']??null];break;
case 'normalize':
 $n=achbotPaymentEvidenceSmsNormalize($spec['row'],$profile??$p);
 $issue=isset($spec['issued_unix'])?(int)$spec['issued_unix']:null;
 $result=['evidence'=>$n,'matches'=>$n && achbotPaymentEvidenceSmsMatches($n,$a,$profile,$issue)];break;
case 'jalali':$result=achbotPaymentEvidenceJalaliGregorian(...$spec['date']);break;
case 'pin':
 $p['subject']=['days'=>30,'volume'=>50,'provider'=>'fixture'];
 $db->begin_transaction();
 $result=achbotPaymentEvidencePinLocked($db,$pay,$a,$p);
 $db->commit();break;
case 'snapshot':
 $result=['valid'=>$profile!==null,'issued'=>$profile['issued_at']??null,
 'subject'=>$profile['subject']??null];break;
case 'claim':$result=achbotPaymentEvidenceClaim($db,$id);if($result)$result=['token'=>$result['token']];break;
case 'sms_unique':
 require_once dirname($argv[1]).'/ApiPayments.php';
 $candidate=achbotPaymentEvidenceSmsNormalize($spec['row'],$profile);
 $db->begin_transaction();
 $result=$candidate!==null && achbotApiPaymentSmsUniqueLocked($db,$candidate,$id);
 $db->rollback();
 break;
case 'defer':$result=achbotPaymentEvidenceDefer($db,$id,$spec['token'],$spec['status']);break;
case 'reserve':
 $n=achbotPaymentEvidenceSmsNormalize($spec['row'],$profile);
 $result=$n?achbotPaymentEvidenceReserve($db,$id,$n,$spec['mode']??'settle',null,
   isset($spec['guard'])?static fn($locked)=>$spec['guard']:null):null;break;
case 'pending':$result=achbotPaymentEvidencePending($db,$id);break;
case 'consume':
 $h=achbotPaymentEvidencePending($db,$id);
 $result=$h?achbotPaymentEvidenceConsume($db,$h):null;break;
case 'proof':$result=achbotPaymentEvidenceGetProof($db,$id);break;
case 'validate':
 $proof=achbotPaymentEvidenceGetProof($db,$id);
 if(isset($spec['price']))$pay['price']=$spec['price'];
 if(isset($spec['state']))$pay['state']=$spec['state'];
 $db->begin_transaction();
 $result=$proof && achbotPaymentEvidenceValidateProofLocked($db,$pay,$proof);
 $db->rollback();break;
case 'giftformat':
 $result=achbotPaymentEvidenceGiftCodeFormatValid($spec['code']);break;
case 'save':
 $result=achbotPaymentEvidenceSaveGiftCode($db,$id,1001,$spec['code']);break;
case 'reject':
 $result=achbotPaymentEvidenceRejectGiftCode($db,$id,$spec['code'],$spec['reason']);break;
case 'giftverify':
 $code=achbotPaymentEvidenceReadGiftCode($db,$id);
 $result=$code===null?null:achbotPaymentEvidenceGiftVerify($profile,$code);break;
case 'giftverify_raw':
 $result=achbotPaymentEvidenceGiftVerify($p,$spec['code']);break;
case 'legacygift':
 // Recreate the OLD accepted storage contract: encrypted code plus exact
 // local digest, without calling the NEW SaveGiftCode structural guard.
 // This fixture is isolated to the disposable MariaDB database.
 if (!$a || ($profile['method']??'')!=='gift_card')throw new RuntimeException('fixture_legacy_scope');
 $code=$spec['code'];
 $sealed=achbotPaymentEvidenceProtect('code:'.$a['id'].':'.$id,['code'=>$code,'actor'=>1001]);
 $digest=achbotPaymentEvidenceCodeDigest($code);
 $q=$db->prepare("UPDATE payment_attempts SET evidence_code=?,evidence_code_sha256=?,
     evidence_state='monitoring' WHERE id=? AND evidence_code IS NULL");
 $aid=(int)$a['id'];$q->bind_param('ssi',$sealed,$digest,$aid);$q->execute();
 $result=['stored'=>$q->affected_rows===1];$q->close();break;
case 'giftread':
 $result=achbotPaymentEvidenceReadGiftCode($db,$id);break;
case 'giftrecovery':
 require_once dirname($argv[1]).'/ApiPayments.php';
 $claim=achbotPaymentEvidenceClaim($db,$id);
 if (!$claim){$result=['status'=>'no_claim'];break;}
 $status=achbotApiPaymentCheckGift($db,$claim);
 $deferred=achbotPaymentEvidenceDefer($db,$id,$claim['token'],$status==='manual'?'manual':'monitoring',60);
 $result=['status'=>$status,'deferred'=>$deferred];break;
case 'giftprecheck':
 require_once dirname($argv[1]).'/ApiPayments.php';
 $result=achbotManualGiftSubmissionPreflight($db,$pay,'gift_card',$spec['code']);break;
case 'giftpreview':
 require_once dirname($argv[1]).'/ReceiptHelpers.php';
 $result=['text'=>achbotManualGiftReviewText($spec['caption']??'Fixture invoice',
     $spec['code']??'fixture-code',$spec['screen']??null),
     'fits'=>achbotManualGiftReviewFits($spec['caption']??'Fixture invoice',
     $spec['code']??'fixture-code',$spec['screen']??null)];break;
case 'giftretry':
 require_once dirname($argv[1]).'/ReceiptHelpers.php';
 $result=achbotManualGiftRetryMessage($spec['reason']);break;
case 'giftnormalize':
 $result=achbotPaymentEvidenceGiftNormalizationStatus($spec['card'],$profile,$a);break;
case 'giftreserve':
 $n=achbotPaymentEvidenceGiftNormalize($spec['card'],$profile,$a);
 $result=$n?achbotPaymentEvidenceReserve($db,$id,$n,'settle',
  achbotPaymentEvidenceReadGiftCode($db,$id)):null;break;
case 'protect':
 $sealed=achbotPaymentEvidenceProtect('fixture',['value'=>'fixture-sensitive']);
 $wrong=achbotPaymentEvidenceUnprotect('other-purpose',$sealed);
 $GLOBALS['telegramWebhookSecret']='rotated-fixture-webhook-secret-12345';
 $rotated=achbotPaymentEvidenceUnprotect('fixture',$sealed);
 $result=['wrong_purpose'=>$wrong,'rotated'=>$rotated,
  'plaintext'=>str_contains($sealed,'fixture-sensitive')];break;
case 'http':
 $result=achbotPaymentEvidenceHttp($p,'GET','/messages?status=ready&after_id=0&per_page=100');
 unset($result['json']);break;
default:throw new RuntimeException('fixture_unknown_op');
}
echo json_encode(['result'=>$result],JSON_THROW_ON_ERROR);
'''
class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,dbcheck):
        super().__init__(('127.0.0.1',0),Handler)
        self.messages={};self.cache={};self.consumes={};self.posts=[]
        self.card={};self.gift_refs={};self.gift_consumes=0
        self.nonces=set();self.fail_once=False;self.gift_fail_once=False
        self.redirect=False;self.overflow=False;self.dbcheck=dbcheck;self.lock_checks=0
        self.gift_idempotent_first=False;self.after_commit=None
        self.read_faults=[];self.read_requests=0
        self.verify_faults=[];self.verify_requests=0;self.verify_responses=[]
        self.direct_not_found=set();self.direct_reads={}
        self.list_paths=[];self.ignore_filters=False;self.ambiguous_time_once=False
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,status,data):
        raw=json.dumps(data).encode()
        try:
            self.send_response(status);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
        except (BrokenPipeError,ConnectionResetError):
            pass
    def do_GET(self):
        s=self.server
        if self.headers.get('Authorization')!='Bearer fixture-sms-secret':
            return self.send(401,{'code':'auth'})
        s.read_requests+=1
        if s.read_faults:
            status=s.read_faults.pop(0)
            if status==429:
                self.send_response(429);self.send_header('Retry-After','1')
                self.end_headers();return
            return self.send(status,{'code':'fixture_read_failed'})
        if s.redirect:
            self.send_response(302);self.send_header('Location','http://127.0.0.1:9/unowned')
            self.end_headers();return
        if s.overflow:return self.send(200,{'padding':'x'*150000})
        parsed=urllib.parse.urlsplit(self.path)
        path=parsed.path
        if path.endswith('/messages'):
            s.list_paths.append(self.path)
            q=urllib.parse.parse_qs(parsed.query)
            if s.ambiguous_time_once and 'received_from' in q:
                s.ambiguous_time_once=False
                return self.send(400,{'code':'ach_pay_ambiguous_ingestion_time'})
            rows=[v for v in s.messages.values() if v['status']=='ready']
            if not s.ignore_filters:
                if 'amount' in q:
                    rows=[r for r in rows if str(r['amount'])==q['amount'][0] and
                          r['display_unit']==q['display_unit'][0]]
                if 'received_from' in q:
                    cutoff=dt.datetime.fromisoformat(q['received_from'][0].replace('Z','+00:00'))
                    rows=[r for r in rows if dt.datetime.fromisoformat(
                        r.get('created_at','1970-01-01 00:00:00').replace(' ','T')+
                        '+00:00')>=cutoff]
            after=int(q.get('after_id',['0'])[0])
            per=int(q.get('per_page',['100'])[0])
            rows=sorted((r for r in rows if int(r['id'])>after),key=lambda r:int(r['id']))
            current=rows[:per]
            return self.send(200,{'data':current,'pagination':{'has_more':len(rows)>per,
                'next_after_id':int(current[-1]['id']) if current else after}})
        ident=path.rsplit('/',1)[-1]
        s.direct_reads[ident]=s.direct_reads.get(ident,0)+1
        if ident in s.direct_not_found:
            return self.send(404,{'code':'ach_pay_not_found'})
        row=s.messages.get(ident)
        return self.send(200,{'data':row,'request_id':'read-fixture'}) if row else self.send(404,{'code':'not_found'})
    def do_POST(self):
        s=self.server
        raw=self.rfile.read(int(self.headers.get('Content-Length','0')))
        body=json.loads(raw);s.posts.append((self.path,dict(self.headers),body))
        # A separate DB connection must take the attempt row immediately.
        s.dbcheck();s.lock_checks+=1
        if '/ach-pay-manager/' in self.path:
            if self.headers.get('Authorization')!='Bearer fixture-sms-secret':
                return self.send(401,{'code':'auth'})
            key=self.headers.get('Idempotency-Key')
            if key in s.cache:return self.send(200,s.cache[key])
            ident=self.path.split('/')[-2];row=s.messages[ident]
            if row['status']!='ready':return self.send(409,{'code':'not_ready'})
            row['status']='used';s.consumes[ident]=s.consumes.get(ident,0)+1
            response={'data':dict(row),'request_id':'sms-fixture-'+ident}
            s.cache[key]=response
            if s.after_commit:s.after_commit()
            if s.fail_once:s.fail_once=False;return self.send(503,{'code':'fixture_after_commit'})
            return self.send(200,response)
        stamp=self.headers.get('X-ACH-Timestamp','');nonce=self.headers.get('X-ACH-Nonce','')
        route=self.path.removeprefix('/wp-json')
        message=b'\n'.join([stamp.encode(),nonce.encode(),b'POST',route.encode(),raw])
        import base64
        expected=base64.urlsafe_b64encode(hmac.digest(b'fixture-gift-secret',message,'sha256')).decode().rstrip('=')
        assert self.headers.get('X-ACH-Signature')==expected
        assert self.headers.get('X-ACH-Key-Id')=='fixture-client'
        assert nonce not in s.nonces;s.nonces.add(nonce)
        if self.path.endswith('/verify'):
            s.verify_requests+=1
            if s.verify_responses:
                status,payload=s.verify_responses.pop(0)
                return self.send(status,payload)
            if s.verify_faults:
                status=s.verify_faults.pop(0)
                return self.send(status,{'code':'fixture_verify_failed'})
            if body['code']==fixture_gift_code('unknown-code'):
                return self.send(404,{'api_version':'2','ok':False,'code':'card_not_found','data':None})
            if body['code']==fixture_gift_code('bad-code'):
                return self.send(422,{'api_version':'2','ok':False,'code':'invalid_card_code','data':None})
            if body['code']==fixture_gift_code('bad-payload'):
                return self.send(409,{'api_version':'2','ok':False,'code':'payload_mismatch','data':None})
            if body['code']==fixture_gift_code('unauthorized'):
                return self.send(403,{'api_version':'2','ok':False,'code':'invalid_card_code','data':None})
            return self.send(200,{'api_version':'2','ok':True,'code':'card_verified','data':dict(s.card),
                'request_id':'req_verify_fixture'})
        ref=body['reference'];already=s.card['status']!='active'
        if already and s.gift_refs.get(s.card['card_uuid'])!=ref:
            return self.send(409,{'api_version':'2','ok':False,'code':'already_redeemed','data':None})
        if not already:
            s.card['status']='redeemed';s.gift_refs[s.card['card_uuid']]=ref;s.gift_consumes+=1
            if s.after_commit:s.after_commit()
        if s.gift_idempotent_first:
            already=True;s.gift_idempotent_first=False
        response={'api_version':'2','ok':True,
            'code':'card_redeem_idempotent' if already else 'card_redeemed','reference':ref,
            'data':dict(s.card,idempotent=already),'request_id':'req_redeem_fixture'}
        if s.gift_fail_once:s.gift_fail_once=False;return self.send(500,
            {'api_version':'2','ok':False,'code':'audit_write_failed',
             'data':{'state_changed':True,'transition_committed':True}})
        self.send(200,response)
