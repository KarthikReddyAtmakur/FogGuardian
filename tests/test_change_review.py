"""Synthetic AWS change sets and offline-only stage checks."""

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import cloud_plan as plan


def preview(action):
    create = action in ("foundation", "application")
    names = plan.HOST if action == "foundation" else plan.APP
    changes = []
    for name, kind in names.items():
        if not create and name not in plan.UPDATE:
            continue
        row = dict(LogicalResourceId=name, ResourceType="AWS::" + kind, Action="Add")
        if not create:
            row.update(
                Action="Modify",
                Replacement="False",
                Scope=["Properties"],
                Details=[
                    {
                        "Target": {
                            "Name": k,
                            "Attribute": "Properties",
                            "RequiresRecreation": "Never",
                        }
                    }
                    for k in plan.UPDATE[name]
                ],
            )
        changes.append(dict(ResourceChange=row))
    until = (datetime.now(UTC) + timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return dict(
        StackName=plan.FOUNDATION if action == "foundation" else plan.STACK,
        Status="CREATE_COMPLETE",
        ExecutionStatus="AVAILABLE",
        Changes=changes,
        Parameters=[
            dict(
                ParameterKey="ScheduleState",
                ParameterValue="ENABLED" if action == "enable" else "DISABLED",
            ),
            dict(ParameterKey="ScheduleEnd", ParameterValue=until),
        ],
    )


@pytest.mark.parametrize("action", ["foundation", "application", "enable", "disable"])
def test_review_scope(action):
    assert len(plan.review(preview(action), action)) == (
        13 if action == "application" else 3
    )


@pytest.mark.parametrize(
    "change",
    [
        {"Action": "Remove"},
        {"Replacement": "True"},
        {"Replacement": "Conditional"},
        {"ResourceType": "AWS::IAM::Role"},
        {"Action": "Import"},
    ],
)
def test_refuse_unsafe_create(change):
    proposal = preview("application")
    proposal["Changes"][0]["ResourceChange"].update(change)
    with pytest.raises(SystemExit):
        plan.review(proposal, "application")


def test_reject_partial_unexpected_or_unbounded_plans():
    for key, val in (
        ("NextToken", "more"),
        ("StackName", "other"),
        ("Capabilities", ["CAPABILITY_NAMED_IAM"]),
    ):
        with pytest.raises(SystemExit):
            plan.review({**preview("foundation"), key: val}, "foundation")
    proposal = preview("enable")
    proposal["Parameters"][1]["ParameterValue"] = "2070-01-01T00:00:00Z"
    with pytest.raises(SystemExit):
        plan.review(proposal, "enable")
    proposal = preview("disable")
    proposal["Changes"][0]["ResourceChange"]["Details"][0]["Target"]["Name"] = "Code"
    with pytest.raises(SystemExit):
        plan.review(proposal, "disable")


def test_secrets_only_the_two_approved_fields(tmp_path):
    path = tmp_path / "private"
    path.write_text(
        "GEMINI_API_KEY=example1\nORS_API_KEY=example2\nOTHER=never-include\n"
    )
    path.chmod(0o644)
    with pytest.raises(SystemExit):
        plan.secret_values(path)
    path.chmod(0o600)
    assert json.loads(plan.secret_values(path)) == {
        "GEMINI_API_KEY": "example1",
        "ORS_API_KEY": "example2",
    }


def test_denied_role_check_stops_before_creating_either_stack(monkeypatch):
    monkeypatch.setenv("APPROVED_CHANGESET", "yes")
    session = Mock()
    client = session.client.return_value
    client.get_account_plan_state.return_value = dict(
        accountPlanStatus="ACTIVE", accountPlanType="FREE"
    )
    monkeypatch.setattr(plan, "profile", lambda: (session, "123456789012"))
    monkeypatch.setattr(plan, "stack", lambda c, n: None)
    monkeypatch.setattr(
        plan, "require_roles", Mock(side_effect=SystemExit("GetRole denied"))
    )
    for action in ("foundation", "application", "enable"):
        with pytest.raises(SystemExit, match="GetRole denied"):
            plan.prepare(SimpleNamespace(action=action, owner_confirmed=False))
    assert {m[0] for m in client.method_calls} == {"get_account_plan_state"}


def test_scheduler_dynamic_refs_only_with_unchanged_template_and_parameters():
    cfn = Mock()
    cfn.get_template.return_value = {"TemplateBody": "identical"}
    current = {"StackId": "trial", "Parameters": []}
    proposal = preview("enable")
    proposal.update(StackId="trial", ChangeSetId="preview")
    for name, field, source in [
        ("Timer", "Target", "Worker.Arn"),
        ("Gateway", "Body", "Application.Arn"),
    ]:
        dynamic = dict(
            ChangeSource="ResourceAttribute",
            Evaluation="Dynamic",
            CausingEntity=source,
            Target=dict(Attribute="Properties", Name=field, RequiresRecreation="Never"),
        )
        if name == "Timer":
            next(
                r["ResourceChange"]
                for r in proposal["Changes"]
                if r["ResourceChange"]["LogicalResourceId"] == name
            )["Details"].append(dynamic)
        else:
            proposal["Changes"].append(
                dict(
                    ResourceChange=dict(
                        LogicalResourceId=name,
                        ResourceType="AWS::" + plan.APP[name],
                        Action="Modify",
                        Scope=["Properties"],
                        Replacement="False",
                        Details=[dynamic],
                    )
                )
            )
    assert plan.schedule_review(cfn, current, proposal, "enable") == [
        "Application",
        "Timer",
        "Worker",
    ]
    dynamic["ChangeSource"] = "DirectModification"
    with pytest.raises(SystemExit):
        plan.schedule_review(cfn, current, proposal, "enable")
    dynamic["ChangeSource"] = "ResourceAttribute"
    cfn.get_template.side_effect = [
        {"TemplateBody": "old"},
        {"TemplateBody": "changed"},
    ]
    with pytest.raises(SystemExit):
        plan.schedule_review(cfn, current, proposal, "enable")
