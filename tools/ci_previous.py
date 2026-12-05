"""Reuse evidence from a successful, equivalent GitHub CI run.

Only trusted same-repository runs of this workflow and its final required
job qualify. An unavailable or non-equivalent receipt means ordinary CI.
No test-result cache, no writing GitHub state and no unchecked artifact
extraction. Local manual full validation does not consult this module.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile

import ci_impact

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/ci.yml"
REQUIRED_JOB = "php85-validation"
SCHEMA = 2
VALIDATOR = (WORKFLOW, "tools/ci_quick.py", "tools/ci_impact.py",
             "tools/ci_content.py", "tools/ci_previous.py", "tools/package_current.py",
             "tools/service_matrix.py")


class Unavailable(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Unavailable(reason)


def sha(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}", value))


def repo_id(repo):
    return (repo or {}).get("id")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True,
                                   stderr=subprocess.DEVNULL).strip()


def ancestor(before, after):
    return subprocess.run(["git", "merge-base", "--is-ancestor", before, after],
                          cwd=ROOT, capture_output=True).returncode == 0


def same_validator(before, after):
    if not git("diff", "--name-only", before, after, "--", *VALIDATOR):
        return True
    changed = ci_impact.changes(before, after)
    if changed is None:
        return False
    validators = [(status, path) for status, path in changed if path in VALIDATOR]
    inert = ci_impact.python_comment_changes(
        validators,
        lambda path: ci_impact.git("show", before + ":" + path).decode("utf-8"),
        lambda path: ci_impact.git("show", after + ":" + path).decode("utf-8"),
        ci_impact.inventory(),
        same_mode=lambda path: ci_impact.same_regular_git_mode(before, after, path))
    return bool(validators) and set(inert) == {path for _, path in validators}


def verify_report(report, *, source, tree, base):
    plan = report.get("coverage") or {}
    require(plan.get("schema") == SCHEMA and plan.get("base") == base,
            "different_validation_base_or_schema")
    require(report.get("status") == "PASS" and report.get("head") == source
            and report.get("tree") == tree and plan.get("head") == source
            and plan.get("tree") == tree, "report_identity")
    selected = plan.get("selected")
    skipped = plan.get("skipped")
    lint = plan.get("lint_files")
    rows = report.get("checks")
    require(isinstance(selected, list) and isinstance(skipped, list)
            and isinstance(lint, list) and isinstance(rows, list), "report_shape")
    wanted = selected + (["current_source_syntax"] if lint else [])
    require(len(wanted) == len(set(wanted)) and len(rows) == len(wanted)
            and {row.get("name") for row in rows} == set(wanted)
            and all(row.get("status") == "PASS" for row in rows)
            and not set(selected) & set(skipped), "incomplete_report")
    mode = plan.get("mode")
    require(mode in ("full", "affected", "none")
            and (mode != "none" or not wanted)
            and (mode != "full" or not skipped), "report_mode")
    # A docs-only PR follow-up need not rebuild an unchanged runtime. Preserve
    # the original package obligation for the eventual exact-main artifact.
    integration_package = plan.get("package_on_integration", plan.get("package"))
    require(type(plan.get("package")) is bool and type(integration_package) is bool
            and (not plan["package"] or integration_package), "report_package")
    prior = plan.get("previous")
    # Reuse chains are authorized by the previous successful final gate.
    # The receipt records that run's original base, not just its last delta.
    require(not prior or isinstance(prior, dict), "report_previous")
    return plan


def run_valid(run, *, source, repo, workflow, pr, require_pr):
    require(run.get("event") == "pull_request"
            and run.get("workflow_id") == workflow
            and run.get("path") == WORKFLOW
            and run.get("head_sha") == source
            and repo_id(run.get("repository")) == repo
            and repo_id(run.get("head_repository")) == repo
            and run.get("status") == "completed"
            and run.get("conclusion") == "success"
            and type(run.get("id")) is int
            and type(run.get("run_attempt")) is int, "run_identity")
    associations = run.get("pull_requests") or []
    if require_pr or associations:
        # GitHub projects the current PR head/base into pull_requests even
        # for an older run. This association identifies the PR, not its
        # historical source. The immutable run/job head and the report
        # head/tree/original base bind the exact validated revision.
        require(any(p.get("number") == pr
                    and p.get("base", {}).get("ref") == "main"
                    and repo_id(p.get("base", {}).get("repo")) == repo
                    and repo_id(p.get("head", {}).get("repo")) == repo
                    for p in associations), "run_pr_mismatch")


def find_previous(*, event_name, event, current_run, api, read_artifact,
                  current_head, base, tree, is_ancestor, validator_equal, source_tree):
    """Injected read boundaries make all acceptance logic independently testable."""
    if event_name not in ("pull_request", "push") or not sha(base) or not sha(current_head):
        return None
    repo = repo_id(event.get("repository"))
    workflow = current_run.get("workflow_id")
    if (not repo or not workflow or current_run.get("path") != WORKFLOW
            or repo_id(current_run.get("repository")) != repo
            or current_run.get("event") != event_name
            or current_run.get("head_sha") != current_head):
        return None
    is_push = event_name == "push"
    if is_push:
        if event.get("ref") != "refs/heads/main" or event.get("after") != current_head:
            return None
        prs = api("commits/" + current_head + "/pulls?per_page=100")
        matches = [p for p in prs if p.get("merged_at")
                   and p.get("merge_commit_sha") == current_head
                   and p.get("base", {}).get("ref") == "main"
                   and repo_id(p.get("base", {}).get("repo")) == repo
                   and repo_id(p.get("head", {}).get("repo")) == repo]
        if len(matches) != 1:
            return None
        pr = matches[0]
        source = pr.get("head", {}).get("sha")
        if not sha(source) or source_tree(source) != tree:
            return None
        selector = "head_sha=" + source
    else:
        pr = event.get("pull_request") or {}
        if (pr.get("base", {}).get("ref") != "main"
                or pr.get("base", {}).get("sha") != base
                or pr.get("head", {}).get("sha") != current_head
                or repo_id(pr.get("head", {}).get("repo")) != repo):
            return None
        from urllib.parse import quote
        selector = "branch=" + quote(pr["head"]["ref"], safe="")
    number = pr.get("number")
    if type(number) is not int:
        return None
    candidates = api("actions/workflows/" + str(workflow) +
                     "/runs?event=pull_request&status=success&per_page=100&" + selector)
    for summary in candidates.get("workflow_runs", []):
        try:
            candidate = summary.get("head_sha")
            require(sha(candidate), "invalid_source")
            if is_push:
                require(candidate == source, "wrong_merged_source")
            else:
                require(candidate != current_head and is_ancestor(candidate, current_head),
                        "not_previous_ancestor")
                require(validator_equal(candidate, current_head), "validator_changed")
            previous_tree = tree if is_push else source_tree(candidate)
            require(sha(previous_tree), "invalid_source_tree")
            run_id = summary["id"]
            run = api("actions/runs/" + str(run_id))
            run_valid(run, source=candidate, repo=repo, workflow=workflow,
                      pr=number, require_pr=not is_push)
            require(run["id"] == run_id and run["run_attempt"] == summary.get("run_attempt"),
                    "run_attempt_changed")
            jobs = api(f"actions/runs/{run_id}/attempts/{run['run_attempt']}/jobs?per_page=100")
            entries = jobs.get("jobs", [])
            require(jobs.get("total_count") == len(entries), "incomplete_job_inventory")
            required = [j for j in entries if j.get("name") == REQUIRED_JOB]
            require(len(required) == 1 and required[0].get("status") == "completed"
                    and required[0].get("conclusion") == "success"
                    and required[0].get("head_sha") == candidate
                    and required[0].get("run_id") == run_id
                    and required[0].get("run_attempt") == run["run_attempt"],
                    "required_job_not_successful")
            artifact_list = api(f"actions/runs/{run_id}/artifacts?per_page=100")
            artifacts = [a for a in artifact_list.get("artifacts", [])
                         if a.get("name") == "achbot-current-" + candidate
                         and not a.get("expired")]
            require(len(artifacts) == 1, "report_artifact_unavailable")
            artifact = artifacts[0]
            plan = verify_report(read_artifact(artifact["id"]),
                                 source=candidate, tree=previous_tree, base=base)
            refreshed = api("actions/runs/" + str(run_id))
            run_valid(refreshed, source=candidate, repo=repo, workflow=workflow,
                      pr=number, require_pr=not is_push)
            require(refreshed["run_attempt"] == run["run_attempt"],
                    "run_attempt_changed")
            return {"kind": "merged_identical_tree" if is_push else "previous_pr_ancestor",
                    "head": candidate, "tree": previous_tree, "base": base,
                    "pr": number, "run_id": run_id, "attempt": run["run_attempt"],
                    "artifact_id": artifact["id"],
                    "package_on_integration": plan.get("package_on_integration", plan["package"])}
        except (Unavailable, KeyError, TypeError, ValueError, subprocess.SubprocessError, OSError):
            continue
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base", default="")
    args = parser.parse_args()
    result = None
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        repo = os.environ["GITHUB_REPOSITORY"]
        require(event.get("repository", {}).get("full_name") == repo, "event_repository")
        def raw(endpoint):
            return subprocess.check_output(["gh", "api", "--method", "GET",
                    "repos/" + repo + "/" + endpoint], cwd=ROOT,
                    stderr=subprocess.DEVNULL, timeout=30)
        def api(endpoint):
            return json.loads(raw(endpoint))
        def read_artifact(artifact_id):
            require(type(artifact_id) is int, "invalid_artifact_id")
            with zipfile.ZipFile(io.BytesIO(raw(f"actions/artifacts/{artifact_id}/zip"))) as archive:
                require(archive.namelist().count("ci-quick.json") == 1,
                        "report_member_missing_or_duplicate")
                return json.loads(archive.read("ci-quick.json"))
        def source_tree(source):
            try:
                return git("rev-parse", source + "^{tree}")
            except subprocess.CalledProcessError:
                return api("git/commits/" + source).get("tree", {}).get("sha")
        event_name = os.environ.get("GITHUB_EVENT_NAME", "")
        if event_name in ("pull_request", "push"):
            run_id = int(os.environ["GITHUB_RUN_ID"])
            result = find_previous(event_name=event_name, event=event,
                current_run=api("actions/runs/" + str(run_id)), api=api,
                read_artifact=read_artifact, current_head=git("rev-parse", "HEAD"),
                base=args.base, tree=git("rev-parse", "HEAD^{tree}"),
                is_ancestor=ancestor, validator_equal=same_validator,
                source_tree=source_tree)
    except (Unavailable, OSError, KeyError, TypeError, ValueError,
            subprocess.SubprocessError, zipfile.BadZipFile):
        pass  # Missing evidence is a normal full/affected validation, not a pass.
    args.output.write_text(json.dumps(result) + "\n", encoding="utf-8")
    if result:
        print("Reusing verified validation:", result["kind"], "run", result["run_id"])
    else:
        print("No equivalent successful validation available; plan ordinary checks.")


if __name__ == "__main__":
    main()
