"""Convert historical synthetic scenario inputs at fixture setup only.

The running application sees canonical settings, never a legacy reader or
test-only bypass. Invalid/unmigrated inputs are written explicitly by
negative tests; this helper refuses them rather than silently repairing.
"""
import json
from functools import lru_cache
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
LEGACY_KEYS=frozenset(("gatewayAudience","gatewayRules","gatewayRuleExemptUsers",
                      "gatewayMaxAmountToman","gatewayAmountMode","gatewayPhoneAssurance"))

@lru_cache(maxsize=128)
def _converted(raw):
    proc=subprocess.run(["php","-r",
        'require "tools/payment_policy_migration.php";'
        '$raw=stream_get_contents(STDIN);'
        'echo achbotMethodPolicyMigrationPlan($raw,PHP_INT_MAX,time())["value"];'],
        cwd=ROOT,input=raw,text=True,capture_output=True,check=True,timeout=15)
    return proc.stdout

def canonical_states(state):
    return json.loads(_converted(json.dumps(state,ensure_ascii=False,separators=(",",":"))))

def canonical_override(state):
    return canonical_states(state) if LEGACY_KEYS.intersection(state) else state

def sql_value(state):
    return "CONVERT(UNHEX('"+json.dumps(state,ensure_ascii=False,separators=(",",":")).encode().hex()+"') USING utf8mb4)"
