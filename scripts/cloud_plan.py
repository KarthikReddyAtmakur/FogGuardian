"""Plan two FogGuardian stacks only. No ExecuteChangeSet, IAM or delete calls."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta

from botocore.exceptions import BotoCoreError, ClientError
from dotenv import dotenv_values

from scripts.owner_access import ROOT, STACK, profile, require_roles

FOUNDATION = STACK + "-foundation"
SECRET = "fogguardian/providers"
TAGS = [
    {"Key": "Project", "Value": "FogGuardian"},
    {"Key": "Environment", "Value": "demo"},
]
HOST = {
    "Artifacts": "S3::Bucket",
    "Site": "Amplify::App",
    "Main": "Amplify::Branch",
}
APP = {
    "Application": "Lambda::Function",
    "Worker": "Lambda::Function",
    "ApplicationProxyPermission": "Lambda::Permission",
    "ApiLog": "Logs::LogGroup",
    "WorkerLog": "Logs::LogGroup",
    "Pool": "Cognito::UserPool",
    "PoolDomain": "Cognito::UserPoolDomain",
    "Client": "Cognito::UserPoolClient",
    "Alerts": "SNS::Topic",
    "Gateway": "ApiGatewayV2::Api",
    "GatewayApiGatewayDefaultStage": "ApiGatewayV2::Stage",
    "Timer": "Scheduler::Schedule",
    "Trips": "DynamoDB::Table",
}
UPDATE = {
    "Timer": {"State", "EndDate"},
    "Application": {"Environment"},
    "Worker": {"Environment"},
}


def require(value, message):
    if not value:
        raise SystemExit(message)


def review(plan, action):
    """A positive result still requires human review of resolved properties."""
    expected = HOST if action == "foundation" else APP
    update = action in ("enable", "disable")
    require(
        plan["StackName"] == (FOUNDATION if action == "foundation" else STACK),
        "Wrong stack",
    )
    require(
        plan["Status"] == "CREATE_COMPLETE"
        and plan["ExecutionStatus"] == "AVAILABLE"
        and not plan.get("NextToken")
        and not plan.get("RoleARN")
        and not any("IAM" in cap for cap in plan.get("Capabilities", [])),
        "Incomplete or delegated change set",
    )
    seen = set()
    for step in plan["Changes"]:
        r = step["ResourceChange"]
        name = r["LogicalResourceId"]
        require(
            name in expected
            and name not in seen
            and r["ResourceType"] == "AWS::" + expected[name]
            and not r.get("ChangeSetId"),
            "Unexpected resource",
        )
        require(
            r.get("Replacement", "" if update else "False") == "False",
            "Possible replacement",
        )
        if update:
            require(
                r["Action"] == "Modify"
                and name in UPDATE
                and r.get("Scope") == ["Properties"],
                "Unexpected modification",
            )
            fields = set()
            for change in r.get("Details", []):
                target = change["Target"]
                require(
                    target.get("RequiresRecreation") == "Never"
                    and target["Attribute"] == "Properties",
                    "Unsafe update",
                )
                fields.add(target.get("Name"))
            require(fields and fields <= UPDATE[name], "Unexpected property change")
        else:
            require(r["Action"] == "Add", "Creation must contain additions only")
        seen.add(name)
    require(
        seen == (set(UPDATE) if update else set(expected)), "Incomplete resource list"
    )
    if action != "foundation":
        params = {
            p["ParameterKey"]: p.get("ParameterValue") for p in plan["Parameters"]
        }
        require(
            params["ScheduleState"]
            == ("ENABLED" if action == "enable" else "DISABLED"),
            "Unexpected timer state",
        )
        if action == "enable":
            until = datetime.strptime(
                params["ScheduleEnd"], "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=UTC)
            require(
                timedelta(0) < until - datetime.now(UTC) <= timedelta(minutes=45),
                "Invalid timer stop",
            )
    return sorted(seen)


def schedule_review(cfn, current, plan, action):
    """Verify static inputs before filtering CFN's dependent ARN recalculations."""
    from copy import deepcopy

    require(action in {"enable", "disable"}, "Unknown schedule action")
    require(
        current["StackId"] == plan["StackId"] and not current.get("RoleARN"),
        "Wrong stack or execution role",
    )
    ref = {"StackName": STACK, "TemplateStage": "Processed"}
    live = cfn.get_template(**ref)["TemplateBody"]
    proposed = cfn.get_template(**ref, ChangeSetName=plan["ChangeSetId"])[
        "TemplateBody"
    ]
    require(live == proposed, "Schedule updates must reuse the exact template")
    prior = {p["ParameterKey"]: p["ParameterValue"] for p in current["Parameters"]}
    changed = {
        p["ParameterKey"]
        for p in plan["Parameters"]
        if not p.get("UsePreviousValue")
        and prior.get(p["ParameterKey"]) != p.get("ParameterValue")
    }
    require(changed == {"ScheduleState", "ScheduleEnd"}, "Unexpected parameter changes")
    candidate = deepcopy(plan)
    # With unchanged template and code, Lambda environment edits can still
    # trigger a dynamic check of their ARN in the Gateway and timer targets.
    links = {("Gateway", "Body"): "Application.Arn", ("Timer", "Target"): "Worker.Arn"}
    keep = []
    for entry in candidate["Changes"]:
        row = entry["ResourceChange"]
        name = row["LogicalResourceId"]
        require(
            name in APP
            and row["ResourceType"] == "AWS::" + APP[name]
            and row["Action"] == "Modify"
            and row.get("Replacement") == "False"
            and row.get("Scope") == ["Properties"]
            and not row.get("ChangeSetId"),
            "Unsafe resource change",
        )
        details = []
        for d in row["Details"]:
            t = d["Target"]
            source = links.get((name, t.get("Name")))
            if source:
                require(
                    d.get("ChangeSource") == "ResourceAttribute"
                    and d.get("Evaluation") == "Dynamic"
                    and d.get("CausingEntity") == source
                    and t.get("RequiresRecreation") == "Never"
                    and t.get("Attribute") == "Properties",
                    "Not a dependent ARN check",
                )
            else:
                details.append(d)
        if name == "Gateway":
            require(row["Details"] and not details, "Gateway may not be edited")
            continue
        row["Details"] = details
        keep.append(entry)
    candidate["Changes"] = keep
    return review(candidate, action)


def secret_values(path):
    require(
        path.is_file() and not path.is_symlink() and not path.stat().st_mode & 0o077,
        "Local secret file must be private",
    )
    values = dotenv_values(path, interpolate=False)
    pair = {k: values.get(k) for k in ("GEMINI_API_KEY", "ORS_API_KEY")}
    require(all(pair.values()), "Missing backend key")
    return json.dumps(pair)


def application(session, account, outputs, provision):
    bucket = outputs["ArtifactBucket"]
    require(
        bucket.startswith(FOUNDATION + "-artifacts-")
        and outputs["Origin"] == f"https://main.{outputs['AppId']}.amplifyapp.com",
        "Review foundation outputs",
    )
    s3 = session.client("s3")
    guard = {"Bucket": bucket, "ExpectedBucketOwner": account}
    flags = s3.get_public_access_block(**guard)["PublicAccessBlockConfiguration"]
    require(
        len(flags) == 4 and all(flags.values()),
        "Artifact bucket must block all public access",
    )
    subprocess.run(
        [sys.executable, "-m", "scripts.check_lambda", "--prepare"],
        cwd=ROOT,
        check=True,
    )
    dest = ROOT / ".aws-sam/checked"
    code = (dest / "function.zip").read_bytes()
    key = STACK + "/" + hashlib.sha256(code).hexdigest() + ".zip"
    sm = session.client("secretsmanager")
    try:
        meta = sm.describe_secret(SecretId=SECRET)
        require(
            not meta.get("DeletedDate")
            and all(t in meta.get("Tags", []) for t in TAGS),
            "Unexpected existing secret",
        )
        arn = meta["ARN"]
    except sm.exceptions.ResourceNotFoundException:
        require(
            provision,
            "Explicitly approve the two-key transfer before creating the project secret",
        )
        arn = sm.create_secret(
            Name=SECRET, SecretString=secret_values(ROOT / ".env"), Tags=TAGS
        )["ARN"]
    require(
        re.fullmatch(
            f"arn:aws:secretsmanager:us-east-1:{account}:secret:fogguardian/providers-[A-Za-z0-9]{{6}}",
            arn,
        ),
        "Unexpected secret reference",
    )
    try:
        s3.put_object(
            **guard, Key=key, Body=code, ServerSideEncryption="AES256", IfNoneMatch="*"
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "PreconditionFailed":
            raise
        stored = s3.get_object(**guard, Key=key)["Body"].read()
        require(stored == code, "Existing deployment artifact differs")
    body = (
        (dest / "template.yaml")
        .read_text()
        .replace("CodeUri: function.zip", f"CodeUri: s3://{bucket}/{key}")
    )
    return body, dict(
        SecretArn=arn,
        Origin=outputs["Origin"],
        DomainPrefix=STACK + "-" + outputs["AppId"],
        ScheduleState="DISABLED",
    )


def stack(cfn, name):
    try:
        return cfn.describe_stacks(StackName=name)["Stacks"][0]
    except ClientError as e:
        err = e.response["Error"]
        if err["Code"] == "ValidationError" and "does not exist" in err["Message"]:
            return None
        raise


def prepare(args):
    require(
        os.getenv("APPROVED_CHANGESET") == "yes", "Change planning requires approval"
    )
    session, account = profile()
    action = args.action
    cfn = session.client("cloudformation")
    base = stack(cfn, FOUNDATION)
    app = stack(cfn, STACK)
    now = datetime.now(UTC)
    if action != "disable":
        plan = session.client("freetier").get_account_plan_state()
        require(
            plan["accountPlanType"] == "FREE" and plan["accountPlanStatus"] == "ACTIVE",
            "Free plan check failed",
        )
        require_roles(session, account, args.owner_confirmed)
    target = FOUNDATION if action == "foundation" else STACK
    request = dict(
        StackName=target,
        ChangeSetName="review-" + action + now.strftime("-%Y%m%d%H%M%S"),
    )
    if action == "foundation":
        require(
            base is None and app is None, "Existing stack. Review before continuing."
        )
        request.update(
            ChangeSetType="CREATE",
            OnStackFailure="DO_NOTHING",
            Tags=TAGS,
            TemplateBody=(ROOT / "infrastructure/foundation.yaml").read_text(),
        )
    else:
        require(
            base
            and base["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}
            and not base.get("RoleARN"),
            "Review foundation first",
        )
        if action != "disable":
            require(
                now + timedelta(minutes=45) < base["CreationTime"] + timedelta(days=1),
                "Insufficient approved trial time",
            )
        if action == "application":
            require(app is None, "Application stack already exists")
            outputs = {p["OutputKey"]: p["OutputValue"] for p in base["Outputs"]}
            body, params = application(session, account, outputs, args.provision_secret)
            request.update(
                ChangeSetType="CREATE",
                OnStackFailure="DO_NOTHING",
                TemplateBody=body,
                Tags=TAGS,
                Parameters=[
                    dict(ParameterKey=k, ParameterValue=v) for k, v in params.items()
                ],
            )
        else:
            require(
                app
                and app["StackStatus"] in ("CREATE_COMPLETE", "UPDATE_COMPLETE")
                and not app.get("RoleARN"),
                "Review application first",
            )
            params = {p["ParameterKey"]: p["ParameterValue"] for p in app["Parameters"]}
            enabling = action == "enable"
            require(
                params["ScheduleState"] == ("DISABLED" if enabling else "ENABLED"),
                "Unexpected prior schedule state",
            )
            update = dict(
                ScheduleState="ENABLED" if enabling else "DISABLED",
                ScheduleEnd=(now + timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
                if enabling
                else "1970-01-01T00:00:00Z",
            )
            require(update.keys() <= params.keys(), "Check stack version")
            request.update(
                ChangeSetType="UPDATE",
                UsePreviousTemplate=True,
                Parameters=[
                    dict(ParameterKey=k, ParameterValue=update[k])
                    if k in update
                    else dict(ParameterKey=k, UsePreviousValue=True)
                    for k in params
                ],
            )
    result = cfn.create_change_set(**request)
    ref = dict(StackName=target, ChangeSetName=result["Id"])
    print("Non-executed plan", target, request["ChangeSetName"])
    cfn.get_waiter("change_set_create_complete").wait(
        **ref, WaiterConfig={"Delay": 4, "MaxAttempts": 45}
    )
    proposal = cfn.describe_change_set(**ref)
    changes = (
        schedule_review(cfn, app, proposal, action)
        if action in ("enable", "disable")
        else review(proposal, action)
    )
    print("Checked resource scope:", ", ".join(changes))
    print(
        "Not executed. Review the exact processed template and property changes before execution."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("foundation", "application", "enable", "disable")
    )
    parser.add_argument(
        "--owner-confirmed",
        action="store_true",
        help="Only after owner confirms scoped role delegation",
    )
    parser.add_argument(
        "--provision-secret",
        action="store_true",
        help="Allow initial creation of the approved two-key secret only",
    )
    try:
        prepare(parser.parse_args())
    except ClientError as e:
        raise SystemExit(
            f"Stopped on {e.operation_name}: {e.response['Error']['Code']}"
        ) from None
    except BotoCoreError as e:
        raise SystemExit(f"Cloud plan stopped: {type(e).__name__}") from None
