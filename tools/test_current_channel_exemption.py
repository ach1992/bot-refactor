#!/usr/bin/env python3
"""Exercise the existing exemption journal and approved role boundary in a disposable DB."""
import argparse
from customer_route_fixture import seed
from customer_route_driver import ROOT,DB,write_route_driver
import database_fixture as owned
import subprocess,json
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("--run-disposable",required=True,action="store_true")
p.add_argument("--report",type=Path)
args=p.parse_args()
with owned.owned_database(databases=(DB,)) as (w,env):
    def sql(q): return owned.sql_command(w,env,q,DB).strip()
    seed(sql)
    sql("""INSERT INTO setting(type,value) VALUES ('ADMIN_ROLE_9002','operator'),('EXEMPTED_USERS','["1001"]')""")
    driver=w/'route.php';write_route_driver(driver)
    def run(op,**kw):
        r=subprocess.run(['php','-d','allow_url_fopen=0','-d','disable_functions=curl_exec,fsockopen,pfsockopen,stream_socket_client,mail,exec,shell_exec,system,passthru,popen,proc_open',str(driver),str(ROOT),str(w/'mysql.sock'),DB,json.dumps(dict(op=op,**kw))],env=env,capture_output=True,text=True,timeout=20)
        assert r.returncode==0,(kw,r.stdout[-1200:],r.stderr[-1200:])
        return json.loads(r.stdout)
    def members(): return json.loads(sql("SELECT value FROM setting WHERE type='EXEMPTED_USERS'"))
    def keys(r): return [b['callback_data'] for e in r['events'] if e[0]=='edit' for row in json.loads(e[2])['inline_keyboard'] for b in row]
    for actor in (9001,9002):
        assert 'channelExemptList_0' in keys(run('user_access',actor=actor,callback='userAccess'))
        assert 'removeExemptUser' in keys(run('user_access',actor=actor,callback='channelExemptList_0'))
    def ex(n,actor=9002,**kw): return run('exemption',actor=actor,update_id=n,message_id=n,**kw)
    assert ex(100,callback='addExemptUser')['user']['step'].startswith('achbotExempt:100:')
    assert ex(101,text='2001')['user']['step']=='none' and members()==['1001','2001']
    for n in (102,104):
        assert ex(n,callback='removeExemptUser')['user']['step'].endswith(':remove')
        assert ex(n+1,text='2001')['user']['step']=='none' and members()==['1001']
    sql("UPDATE setting SET value='manager' WHERE type='ADMIN_ROLE_9002'")
    assert ex(106,callback='addExemptUser')['user']['step'].startswith('achbotExempt:106:')
    sql("UPDATE setting SET value='support' WHERE type='ADMIN_ROLE_9002'")
    ex(107,text='2001')
    assert members()==['1001']
    sql("UPDATE users SET step='none',temp=NULL WHERE userid=9002")
    assert not keys(run('user_access',actor=9002,callback='userAccess'))
    assert ex(108,actor=2001,callback='removeExemptUser')['user']['step']=='none' and members()==['1001']
    report={'complete':True,'cases':4,'scenarios':['owner_operator_navigation','operator_add_remove_idempotent','manager_revocation_before_write','support_customer_denied'],'network_requests':0,'production_mutations':0}
    if args.report: args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report))
