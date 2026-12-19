"""Manual Amplify deployment for the two reviewed FogGuardian stacks only."""

import os
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from botocore.exceptions import BotoCoreError, ClientError

from scripts.cloud_plan import FOUNDATION, STACK, require, stack
from scripts.hosting_zip import build
from scripts.owner_access import ROOT, profile


def publish():
    require(
        os.getenv("APPROVED_AMPLIFY_RELEASE") == "yes",
        "Manual release authorisation required",
    )
    try:
        start = datetime.strptime(
            os.getenv("FG_RELEASE_START_UTC", ""), "%Y-%m-%dT%H:%M:%SZ"
        ).replace(tzinfo=UTC)
    except ValueError:
        raise SystemExit(
            "Set FG_RELEASE_START_UTC to the authorised UTC window start (YYYY-MM-DDTHH:MM:SSZ)."
        ) from None
    session, _ = profile()
    cfn = session.client("cloudformation")
    base, app = (stack(cfn, n) for n in (FOUNDATION, STACK))
    for item in (base, app):
        require(
            item and item["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"},
            "Review stack health",
        )
    require(
        start <= datetime.now(UTC) < start + timedelta(days=1),
        "Trial window closed",
    )
    hosting = {v["OutputKey"]: v["OutputValue"] for v in base["Outputs"]}
    public = {v["OutputKey"]: v["OutputValue"] for v in app["Outputs"]}
    target = dict(appId=hosting["AppId"], branchName="main")
    client = session.client("amplify")
    site = client.get_app(appId=target["appId"])["app"]
    branch = client.get_branch(**target)["branch"]
    require(
        site["name"] == FOUNDATION + "-web"
        and not site.get("repository")
        and hosting["Origin"] == "https://main." + site["defaultDomain"]
        and not branch.get("enableAutoBuild"),
        "Unexpected hosting configuration",
    )
    require(
        any(
            p["ParameterKey"] == "Origin" and p["ParameterValue"] == hosting["Origin"]
            for p in app["Parameters"]
        ),
        "CORS origin mismatch",
    )
    archive = ROOT / ".aws-sam/site.zip"
    archive.parent.mkdir(exist_ok=True)
    build(
        archive,
        {
            "FG_API": public["Endpoint"],
            "FG_CLIENT": public["ClientId"],
            "FG_DOMAIN": public["Login"],
        },
    )
    job = client.create_deployment(**target)
    url = job["zipUploadUrl"]
    parsed = urlsplit(url)
    require(
        parsed.scheme == "https"
        and parsed.hostname
        and parsed.hostname.endswith(".amazonaws.com"),
        "Unexpected deployment destination",
    )
    result = httpx.put(
        url,
        content=archive.read_bytes(),
        headers={"Content-Type": "application/zip"},
        timeout=50,
        trust_env=False,
    )
    require(result.is_success, f"Upload rejected ({result.status_code})")
    args = {**target, "jobId": job["jobId"]}
    client.start_deployment(**args)
    for _ in range(45):
        status = client.get_job(**args)["job"]["summary"]["status"]
        if status in {"FAILED", "CANCELLED", "SUCCEED"}:
            print("Manual deployment", job["jobId"], status)
            require(status == "SUCCEED", "Inspect deployment privately")
            print("Website", hosting["Origin"])
            return
        time.sleep(4)
    raise SystemExit("Check existing job before retrying.")


if __name__ == "__main__":
    try:
        publish()
    except ClientError as exc:
        raise SystemExit(
            f"{exc.operation_name} failed: {exc.response['Error']['Code']}"
        ) from None
    except (BotoCoreError, httpx.HTTPError) as exc:
        raise SystemExit(f"Deployment interrupted: {type(exc).__name__}") from None
