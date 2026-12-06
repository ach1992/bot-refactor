"""Reusable current-schema test fixture; not a standalone historical suite."""
from __future__ import annotations
import database_fixture as fixture
DB = fixture.SIDE[1]
def extraction(config: bytes, bot: bytes, webhook: bytes) -> tuple[bytes,bytes,bytes]:
    start=config.index(b'function achbotMutateBotStates(')
    stop=config.index(b'\nfunction getRejectedAgentList()',start)
    a=bot.index(b'if(($data=="gateWays_Channels"')
    b=bot.index(b'// Only actual administrators may change invoice',a)
    wa=webhook.index(b'function achbotWebhookIngressAuthenticated(): bool')
    wb=webhook.index(b'if (!achbotWebhookIngressAuthenticated())',wa)
    return b'<?php\n'+config[start:stop].replace(b'__DIR__',b'$GLOBALS["root"]')+b'\n',b'<?php\n'+bot[a:b].replace(b'__DIR__',b'$GLOBALS["root"]')+b'\n',b'<?php\n'+webhook[wa:wb]+b'\n'
