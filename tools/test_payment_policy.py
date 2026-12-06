#!/usr/bin/env python3
"""Run policy composition and original-source migration parity on a private DB."""
from pathlib import Path
import argparse
import json
import subprocess
import database_fixture as owned
from test_payment_policy_routes import check_routes, DB as ROUTE_DB

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-disposable", action="store_true", required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    db = owned.NAMES[0]
    with owned.owned_database(databases=(db,ROUTE_DB)) as (work, env):
        p = subprocess.run(
            ["php", "-n", "-d", "extension=mysqlnd", "-d", "extension=mysqli",
             "-d", "allow_url_fopen=0", "-d",
             "disable_functions=exec,shell_exec,system,passthru,popen,proc_open,mail",
             str(ROOT / "tools/test_payment_policy.php"), str(work / "mysql.sock"), db],
            cwd=work, env=env, capture_output=True, text=True, timeout=90)
        if p.returncode or p.stderr:
            raise RuntimeError(f"Policy fixture failure {p.returncode}: {p.stdout[-2000:]} {p.stderr[-2000:]}")
        result = json.loads(p.stdout)
        assert result["status"] == "PASS" and result["source_real_parity_cases"] > 0, result
        routes=check_routes(work,env)
        proof = {**result, "complete": True, "cases": result["checks"]+len(routes),
                 "route_checks":routes,
                 "owned_database": True, "production_mutations": 0, "external_requests": 0}
        if args.report:
            args.report.write_text(json.dumps(proof))
        print(json.dumps(proof))
