"""Check existing role trust, permission boundaries and delegation without writing IAM."""

import argparse
import os
import re
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

ROOT = Path(__file__).resolve().parents[1]
BOUNDARIES = {
    "api": "FogGuardianDemoApi",
    "worker": "FogGuardianDemoWorker",
    "timer": "FogGuardianDemoTimer",
}
PROFILE = os.environ.get("AWS_PROFILE", "fogguardian")
REGION = "us-east-1"
STACK = "fogguardian-demo"


def deploy_user():
    user = os.environ.get("FG_DEPLOY_USER", "")
    if not re.fullmatch(r"[A-Za-z0-9_+=,.@-]{1,64}", user):
        raise SystemExit("Set FG_DEPLOY_USER to the expected deployment username.")
    return user


def profile():
    session = boto3.Session(profile_name=PROFILE, region_name=REGION)
    who = session.client("sts").get_caller_identity()
    account = who["Account"]
    if (
        not re.fullmatch(r"[0-9]{12}", account)
        or who["Arn"] != f"arn:aws:iam::{account}:user/{deploy_user()}"
    ):
        raise SystemExit("Unexpected AWS identity. Stop.")
    return session, account


def expected_trust(key, account):
    """The timer can be assumed only from this account's default schedule group."""
    service = "scheduler" if key == "timer" else "lambda"
    statement = {
        "Effect": "Allow",
        "Principal": {"Service": service + ".amazonaws.com"},
        "Action": "sts:AssumeRole",
    }
    if key == "timer":
        statement["Condition"] = {
            "StringEquals": {"aws:SourceAccount": account},
            "ArnEquals": {
                "aws:SourceArn": f"arn:aws:scheduler:{REGION}:{account}:schedule-group/default"
            },
        }
    return {"Version": "2012-10-17", "Statement": [statement]}


def verified_role(iam, account, key):
    name = f"{STACK}-{key}"
    prefix = f"arn:aws:iam::{account}:"
    role = iam.get_role(RoleName=name)["Role"]
    trust = expected_trust(key, account)
    if (
        role["Arn"] != prefix + "role/" + name
        or role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn")
        != prefix + "policy/" + BOUNDARIES[key]
        or role["AssumeRolePolicyDocument"] != trust
    ):
        raise SystemExit(
            f"{name} trust, ARN or boundary mismatch. Stop for owner review."
        )
    return role["Arn"]


def require_roles(session, account, confirmed=False):
    iam = session.client("iam")
    roles = {k: verified_role(iam, account, k) for k in BOUNDARIES}
    for key, arn in roles.items():
        service = ("scheduler" if key == "timer" else "lambda") + ".amazonaws.com"
        try:
            results = iam.simulate_principal_policy(
                PolicySourceArn=f"arn:aws:iam::{account}:user/{deploy_user()}",
                ActionNames=["iam:PassRole"],
                ResourceArns=[arn],
                ContextEntries=[
                    dict(
                        ContextKeyName="iam:PassedToService",
                        ContextKeyValues=[service],
                        ContextKeyType="string",
                    )
                ],
            )["EvaluationResults"]
        except ClientError as e:
            if e.response["Error"]["Code"] != "AccessDenied" or not confirmed:
                raise
            print(
                "Simulator unavailable. Using owner's separate confirmation of delegation."
            )
            return
        if (
            len(results) != 1
            or results[0]["EvalDecision"] != "allowed"
            or results[0].get("MissingContextValues")
        ):
            raise SystemExit(f"Cannot verify iam:PassRole for {key}. Stop.")
    print("Role ARNs, trust, boundary references and PassRole simulations checked.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--owner-confirmed",
        action="store_true",
        help="Only after owner verifies PassRole if simulation is unavailable",
    )
    args = parser.parse_args()
    try:
        session, account = profile()
        require_roles(session, account, args.owner_confirmed)
    except ClientError as e:
        raise SystemExit(
            f"Stopped on {e.operation_name}: {e.response['Error']['Code']}."
        ) from None
    except BotoCoreError as e:
        raise SystemExit(f"AWS preflight stopped: {type(e).__name__}") from None
