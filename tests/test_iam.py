"""Offline regression coverage. All identities here are synthetic."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from cfnlint.decode import decode

from backend.app import monitor
from scripts import owner_access as access

ACCOUNT = "123456789012"


@pytest.fixture(autouse=True)
def synthetic_operator(monkeypatch):
    monkeypatch.setenv("FG_DEPLOY_USER", "test-operator")


def test_deployment_requires_an_explicit_expected_identity(monkeypatch):
    monkeypatch.delenv("FG_DEPLOY_USER")
    with pytest.raises(SystemExit, match="FG_DEPLOY_USER"):
        access.deploy_user()
    monkeypatch.setenv("FG_DEPLOY_USER", "folder/name")
    with pytest.raises(SystemExit, match="FG_DEPLOY_USER"):
        access.deploy_user()


def test_timer_cannot_be_assumed_by_another_schedule_group():
    stmt = access.expected_trust("timer", ACCOUNT)["Statement"][0]
    assert stmt["Principal"]["Service"] == "scheduler.amazonaws.com"
    assert stmt["Condition"]["StringEquals"] == {"aws:SourceAccount": ACCOUNT}
    assert stmt["Condition"]["ArnEquals"] == {
        "aws:SourceArn": f"arn:aws:scheduler:us-east-1:{ACCOUNT}:schedule-group/default"
    }
    assert access.expected_trust("api", ACCOUNT)["Statement"][0]["Principal"] == {
        "Service": "lambda.amazonaws.com"
    }


def test_template_requires_existing_roles_and_no_contact():
    doc = decode("infrastructure/template.yaml")[0]
    res = doc["Resources"]
    assert not any(
        r["Type"].startswith("AWS::IAM::") or r["Type"] == "AWS::SNS::Subscription"
        for r in res.values()
    )
    for name, key in (("Application", "api"), ("Worker", "worker")):
        cfg = res[name]["Properties"]
        assert cfg["Role"]["Fn::Sub"].endswith("role/${AWS::StackName}-" + key)
        assert "Policies" not in cfg
        assert res[name]["DependsOn"] in ("ApiLog", "WorkerLog")
    pool = res["Pool"]["Properties"]
    assert pool["AdminCreateUserConfig"]["AllowAdminCreateUserOnly"] is False
    assert pool["AutoVerifiedAttributes"] == ["email"]
    assert pool["UserAttributeUpdateSettings"][
        "AttributesRequireVerificationBeforeUpdate"
    ] == ["email"]
    assert res["Client"]["Properties"]["WriteAttributes"] == ["email", "name"]
    assert "UsernameAttributes" not in pool and pool["AliasAttributes"] == ["email"]
    assert (
        pool["AccountRecoverySetting"]["RecoveryMechanisms"][0]["Name"]
        == "verified_email"
    )
    assert doc["Globals"]["Function"]["Environment"]["Variables"]["EMAIL_OWNER"] == ""
    assert "bedrock" not in doc["Parameters"]["AIProvider"]["AllowedValues"]
    assert doc["Parameters"]["ScheduleState"]["Default"] == "DISABLED"
    assert "RequireStopTime" in doc["Rules"]
    stamp = res["Timer"]["Properties"]["EndDate"]["Fn::If"][1]["Fn::Join"][1]
    assert stamp[0]["Fn::Select"][1]["Fn::Split"] == ["Z", {"Ref": "ScheduleEnd"}]
    assert stamp[1] == ".000Z"
    assert "Subscription" not in res["Alerts"]["Properties"]


def iam_session():
    session = Mock()
    iam = session.client.return_value

    def get_role(RoleName):
        key = RoleName.split("-")[-1]
        prefix = f"arn:aws:iam::{ACCOUNT}:"
        return {
            "Role": {
                "Arn": prefix + "role/" + RoleName,
                "PermissionsBoundary": {
                    "PermissionsBoundaryArn": prefix
                    + "policy/"
                    + access.BOUNDARIES[key]
                },
                "AssumeRolePolicyDocument": access.expected_trust(key, ACCOUNT),
            }
        }

    iam.get_role.side_effect = get_role
    iam.simulate_principal_policy.return_value = {
        "EvaluationResults": [{"EvalDecision": "allowed"}]
    }
    return session, iam


def test_verification_checks_all_roles_and_only_simulates_passing():
    session, iam = iam_session()
    access.require_roles(session, ACCOUNT)
    assert iam.get_role.call_count == iam.simulate_principal_policy.call_count == 3
    assert {m[0] for m in iam.method_calls} == {"get_role", "simulate_principal_policy"}
    assert all(
        c.kwargs["ActionNames"] == ["iam:PassRole"]
        for c in iam.simulate_principal_policy.call_args_list
    )


def test_confirmation_never_overrides_a_denial_or_changed_trust():
    session, iam = iam_session()
    iam.simulate_principal_policy.return_value = {
        "EvaluationResults": [{"EvalDecision": "implicitDeny"}]
    }
    with pytest.raises(SystemExit, match="PassRole"):
        access.require_roles(session, ACCOUNT, confirmed=True)
    wrong = iam.get_role(RoleName="fogguardian-demo-api")
    wrong["Role"]["AssumeRolePolicyDocument"] = {}
    iam.get_role.side_effect = None
    iam.get_role.return_value = wrong
    with pytest.raises(SystemExit, match="mismatch"):
        access.require_roles(session, ACCOUNT, confirmed=True)
    iam.get_role.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied"}}, "GetRole"
    )
    with pytest.raises(ClientError):
        access.require_roles(session, ACCOUNT, confirmed=True)


def test_simulation_unavailable_requires_owner_confirmation():
    session, iam = iam_session()
    iam.simulate_principal_policy.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied"}}, "SimulatePrincipalPolicy"
    )
    with pytest.raises(ClientError):
        access.require_roles(session, ACCOUNT)
    access.require_roles(session, ACCOUNT, confirmed=True)


@pytest.mark.parametrize(
    "state,delta,expected",
    [
        ("DISABLED", 1200, False),
        ("ENABLED", 1200, True),
        ("ENABLED", -5, False),
        ("ENABLED", 90000, False),
        ("ENABLED", None, False),
    ],
)
def test_expired_or_disabled_worker_ignores_late_deliveries(
    monkeypatch, state, delta, expected
):
    now = datetime.now(UTC)
    monkeypatch.setattr(monitor, "CLOUD", True)
    monkeypatch.setenv("SCHEDULE_STATE", state)
    monkeypatch.setenv(
        "SCHEDULE_END",
        (now + timedelta(seconds=delta)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if delta
        else "bad",
    )
    assert monitor.schedule_open() is expected
    if not expected:
        connect = Mock(side_effect=AssertionError("should not touch the database"))
        monkeypatch.setattr(monitor, "connect", connect)
        assert monitor.scheduled({}, None) == {"processed": 0}
        connect.assert_not_called()
