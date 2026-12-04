"""Shared current customer-route driver and synthetic seed."""
import json
import database_fixture as owned
from customer_route_driver import DRIVER, ROOT, DB, write_route_driver

# A distinct synthetic Native identity isolates day admission from the volume/renewal operation.
DRIVER=DRIVER.replace("$remote=$recorded?12347:($trial?12346:12345);", "$extra=(bool)($spec['extra_order']??false);if ($extra) $remark='fixture-extra';$remote=$extra?12348:($recorded?12347:($trial?12346:12345));").replace("VALUES ('fixture-recorded-buy',?,'BUY_SUB'", "VALUES ('{$remark}-buy',?,'BUY_SUB'").replace("str_repeat($recorded?'d':($trial?'c':'b'),32)", "str_repeat($extra?'e':($recorded?'d':($trial?'c':'b')),32)")

STATE = dict(sellState='on', walletState='on', remark='digits',
             agencyState='on', agencyPlanDiscount='off',
             plandelkhahState='on', gbPrice=10, dayPrice=20,
             individualExistence='on', renewAccountState='on',
             increaseTimeState='on', increaseVolumeState='on',
             cartToCartState='on', giftCardState='on', manualUsdtState='on',
             zarinpal='on', nextpay='on', nowPaymentOther='on',
             nowPaymentWallet='on')
KEYS = dict(bankAccount='fixture-bank', holderName='fixture-holder',
            giftCardUrl='https://fixture.invalid/gift',
            manualUsdtWalletBEP20='0x'+'a'*40, manualUsdtRateToman='1000',
            zarinpal='fixture-merchant', nextpay='fixture-merchant',
            nowpayment='fixture-merchant')


def seed(sql):
    for ident, kind, value in [(1, 'BOT_STATES', STATE), (2, 'PAYMENT_KEYS', KEYS)]:
        sql(f"INSERT INTO setting(id,type,value) VALUES ({ident},'{kind}','{json.dumps(value)}')")
    for uid, agent in [(2001, 0), (2002, 1)]:
        sql(f"INSERT INTO users(userid,name,username,refcode,wallet,date,isAdmin,is_agent,discount_percent,first_start) VALUES ({uid},'Fixture','fixture','0',1000000,'1700000000',0,{agent},'{{\"normal\":0}}','sent')")
    sql("INSERT INTO server_categories(id,title,parent,active) VALUES (1,'Category',0,1)")
    sql("INSERT INTO server_info(id,title,ucount,remark,flag,active,state) VALUES (2,'Server 2','100','fixture','',1,1)")
    sql("INSERT INTO server_config(id,panel_url,type,username,password,provider_connection_id,provider_instance_key,provider_version,provider_enabled) VALUES (2,'https://fixture.invalid','pasarguard','fixture','fixture',2,REPEAT('a',32),'5.5.1',1)")
    sql("INSERT INTO server_plans(id,catid,server_id,title,duration_seconds,volume_bytes,price,descr,active,date,provider_group_ids) VALUES (7,1,2,'Plan 7',2592000,2147483648,100,'description',1,'fixture','[1]')")
