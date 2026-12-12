#!/usr/bin/env python3
"""Actual-PHP golden parity for source-owned management/gift/status notices.

These particular producers only interpolate fixed catalogs, formatted jdate,
configured static policy labels/ranges, or positive integer gift-journal IDs.
Custom admin/customer text, Markdown code/help and stored captions are excluded.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess

import test_post_v9_telegram_html_callsite_parity as scan

ROOT = Path(__file__).resolve().parents[1]
# Each expression must identify exactly one PHP-executable call in this file.
TARGETS = (
    ('src/Admin/ManagementFlow.php', "achbotManagementText('canceled')"),
    ('src/Admin/ManagementFlow.php', "achbotManagementText('intro')"),
    ('src/Admin/ManagementFlow.php', "achbotManagementText('review_required')"),
    ('src/Admin/ManagementFlow.php', 'achbotManagementText($public)'),
    ('src/Admin/ManagementFlow.php', 'achbotManagementText(in_array($code'),
    ('botRuntime.php', 'webhook_ingress_authenticated.message.5e45680470'),
    ('botRuntime.php', 'payment_policy_settings.message.0aef5ea61e'),
    ('botRuntime.php', 'change_config_remark_type.message.8f40ac53e7'),
    ('botRuntime.php', 'gift_volume_and_day.message.71a178ae08'),
    ('botRuntime.php', 'gift_volume_and_day.message.5999ce86f9'),
    ('botRuntime.php', 'gift_volume_and_day.message.df8d2180ae'),
)
HTML_UNSAFE = re.compile(r"[<>&]")

GATES = [
    'bot.bot.change_config_remark_type.gate.44b818af28',
    'bot.bot.change_config_remark_type.gate.55d4692d90',
    'bot.bot.change_config_remark_type.gate.6dc3d1ffc2',
    'bot.bot.change_config_remark_type.gate.4267cb9eda',
    'bot.bot.change_config_remark_type.gate.a77ae56406',
    'bot.bot.change_config_remark_type.gate.9d8c0fcdf4',
    'bot.bot.change_config_remark_type.gate.7602e74547',
    'bot.bot.change_config_remark_type.gate.7e0248ed23',
    'bot.bot.change_config_remark_type.gate.e152f81bc6',
    'payment_settings.invite_reward_prompt',
    'bot.bot.change_config_remark_type.gate.4f73f2daea',
]
PUBLIC = [
    'management_input', 'management_connection', 'management_targets',
    'management_stale', 'management_other_flow', 'management_other_action',
    'management_admin_required', 'management_unavailable', 'review_required',
]
ERROR_CODES = [
    'management_stale', 'management_targets', 'management_input',
    'management_other_flow', 'management_other_action', 'management_connection',
    'management_admin_required', 'server_referenced',
    'management_rebind_requires_review', 'management_commit_unknown',
    'unexpected',
]
PREFIX = ['', 'restart','server_saved','plan_saved','plan_updated','settings_saved']




def cases() -> list[dict]:
    result=[]
    for i in range(max(len(GATES),len(ERROR_CODES),len(PUBLIC),14)):
        result.append(dict(name=f'case_{i:02}',public=PUBLIC[i%len(PUBLIC)],
            code=ERROR_CODES[i%len(ERROR_CODES)],prefix=PREFIX[i%len(PREFIX)],
            field_index=i%9,gate=GATES[i%len(GATES)],
            network=['BEP20','TRC20','ERC20'][i%3],
            amount_id=[1,7,100000,2147483647][i%4],
            stamp=['1405/08/29 12:34:56','1404/01/01 00:00:00'][i%2],
            remove=None if i%2==0 else 'fixture-remove-keyboard'))
    return result


def inventory(sources:dict[str,str],require_html:bool) -> list[dict]:
    found={}
    for file,source in sources.items():
        hits=[]
        for start in scan.executable_send_starts(source):
            end,args=scan.parse_arguments(source,source.index('(',start))
            if args:hits.append((start,end,args))
        found[file]=hits
    rows=[]
    for file,marker in TARGETS:
        hits=[(start,end,args) for start,end,args in found[file]
              if marker in scan.canonical_expression(args[0])]
        if len(hits)!=1:
            raise AssertionError(f'{file} {marker}: {len(hits)} executable sends')
        start,end,args=hits[0]
        if len(args)>3:raise AssertionError(f'{file} {marker}: unrelated send signature')
        if require_html and (len(args)!=3 or not scan.HTML.fullmatch(args[2].strip())):
            raise AssertionError(f'{file} {marker}: missing explicit HTML mode')
        rows.append(dict(file=file,marker=marker,start=start,end=end,args=args))
    for file in sources:
        positions=[r['start'] for r in rows if r['file']==file]
        if positions!=sorted(positions):raise AssertionError('send order changed: '+file)
    return rows




def run_real_php(rows:list[dict]) -> list[dict]:
    expressions=','.join('['+r['args'][0]+','+(
        r['args'][1] if len(r['args'])>1 else 'null')+']' for r in rows)
    driver=r'''
    error_reporting(E_ALL);
    require 'tools/source_scan.php';
    require 'messages/loader.php';
    eval(achbotExtractFunction('src/Admin/ManagementFlow.php','achbotManagementText'));
    eval(achbotExtractFunction('src/Finance/PaymentLifecycle.php','achbotPaymentPolicyFields'));
    $cases=json_decode($argv[1],true,512,JSON_THROW_ON_ERROR);$out=[];
    function produce(array $c):array {
        $prefix=$c['prefix']===''?'':achbotManagementText($c['prefix']);
        $public=$c['public'];$code=$c['code'];
        $allowed=['management_stale','management_targets','management_input',
            'management_other_flow','management_other_action','management_connection',
            'management_admin_required','server_referenced','management_rebind_requires_review'];
        $time=$c['stamp'];$field=array_values(achbotPaymentPolicyFields(1795000000))[$c['field_index']];
        $gate=$c['gate']==='bot.bot.change_config_remark_type.gate.7602e74547'
            ?achbotMessage($c['gate'],['network'=>$c['network']]):achbotMessage($c['gate']);
        $directClaim=['id'=>$c['amount_id']];
        $cancelKey='fixture-cancel';
        $removeKeyboard=$c['remove'];
        return ['case'=>$c['name'],'pairs'=>[EXPRESSION]];
    }
    foreach($cases as $case) $out[]=produce($case);
    echo json_encode($out,JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
    '''.replace('EXPRESSION',expressions)
    run=subprocess.run(['php','-n','-d','extension=tokenizer','-r',driver,
        json.dumps(cases(),ensure_ascii=False)],cwd=ROOT,text=True,capture_output=True)
    if run.returncode or not run.stdout.startswith('['):
        raise AssertionError('PHP golden error: '+repr((run.returncode,run.stdout[:900],run.stderr[-2000:])))
    return json.loads(run.stdout)


def verify_render(rows:list[dict]) -> int:
    expected=cases();assert len(rows)==len(expected)
    count=0
    for case,result in zip(expected,rows):
        assert result['case']==case['name']
        assert len(result['pairs'])==len(TARGETS)
        for i,(value,keyboard) in enumerate(result['pairs']):
            assert isinstance(value,str),(case['name'],i)
            assert keyboard is None or isinstance(keyboard,str),(case['name'],i,keyboard)
            if HTML_UNSAFE.search(value):
                raise AssertionError('not literal safe: '+str((case['name'],TARGETS[i],value)))
            count+=1
    return count


def main() -> None:
    sources={file:(ROOT/file).read_text(encoding='utf-8') for file,_ in TARGETS}
    rows=inventory(sources,True)
    total=verify_render(run_real_php(rows))
    print(json.dumps(dict(status='PASS',producers=len(rows),samples=len(cases()),
                          outputs=total,network_calls=0)))


if __name__=='__main__':main()
