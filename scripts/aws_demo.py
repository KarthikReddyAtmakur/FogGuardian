"""Run the scheduled Lambda handler with an isolated local DB and AWS Powertools metrics."""

import os
import tempfile


def demonstrate():
    from datetime import datetime, timedelta

    from backend.app import main, monitor
    from backend.app.contracts import IST, Plan, now

    plan = Plan(
        source="Hyderabad",
        destination="Vijayawada",
        departure=datetime.now(IST).replace(hour=5, minute=0, second=0)
        + timedelta(days=1),
    )
    owner = "demo#local"
    journey = main.create(plan, owner)
    monitor.command(journey, monitor.Command(action="start", consent=True), owner)
    journey["monitor"]["next"] = now() - 1
    journey["change"] = "improve"
    monitor.save(main.db, owner, journey)
    print("Local execution · simulated weather · no cloud writes")
    print("Original minimum", monitor.current(journey)["minimum"], "m")
    monitor.scheduled({}, None)
    result = main.db.get(owner, journey["id"])
    print("Updated minimum", monitor.current(result)["minimum"], "m")
    print("Simulated inbox", [e["type"] for e in result["events"]])
    print("Duplicate invocation", monitor.scheduled({}, None))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=".") as folder:
        os.environ.update(DEMO_ONLY="1", FG_DB=folder + "/show.db")
        demonstrate()
