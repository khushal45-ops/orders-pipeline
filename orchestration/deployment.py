"""Manage the local Prefect deployment from the project root."""
import argparse
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

from orchestration.local_runtime import HOME, RUNNER_STOP, configure, check_server, retry_probe
from orchestration.pipeline import exclusive_run


def cron(value):
    try:
        clock = datetime.strptime(value, "%H:%M")
    except ValueError:
        raise argparse.ArgumentTypeError("Use 24-hour HH:MM") from None
    return f"{clock.minute} {clock.hour} * * *"


async def serve(runner, stop):
    running = asyncio.create_task(runner.start())
    while not running.done():
        if stop.exists():
            await runner.astop()
            break
        await asyncio.sleep(1)
    await running


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "stop", "pause", "resume", "trigger", "status"])
    parser.add_argument("--time", type=cron, default="08:00")
    parser.add_argument("--probe", action="store_true", help="Use only the no-data test deployment")
    args = parser.parse_args()
    if args.command == "stop":
        with exclusive_run():
            RUNNER_STOP.touch()
        print("Stop requested. Wait for the runner to exit.")
        return

    configure(True)
    from prefect.client.orchestration import get_client
    from prefect.runner import Runner
    from prefect.schedules import Cron, Interval
    from orchestration.scheduled import daily, probe, ZONE

    retry_probe("Prefect health", check_server, print)
    target = probe if args.probe else daily
    name = "verification" if args.probe else "local"
    if args.command == "start":
        with exclusive_run(HOME / "runner.lock"):
            RUNNER_STOP.unlink(missing_ok=True)
            schedule = Interval(60) if args.probe else Cron(args.time, timezone=ZONE)
            runner = Runner(name="orders-local", limit=1, prefetch_seconds=0, query_seconds=5)
            runner.add_deployment(target.to_deployment(
                name=name, schedule=schedule, paused=True, concurrency_limit=1,
            ))
            asyncio.run(serve(runner, RUNNER_STOP))
        return

    with get_client(sync_client=True) as client:
        dep = client.read_deployment_by_name(f"{target.name}/{name}")
        if args.command == "trigger":
            day = datetime.now(ZoneInfo(ZONE)).date()
            run = client.create_flow_run_from_deployment(dep.id, idempotency_key=f"{dep.id}-{day}")
            print("Manual run", run.id)
        elif args.command == "status":
            print(dep.name, "paused" if dep.paused else "enabled")
            for item in dep.schedules:
                print(item.schedule)
        else:
            if args.command == "pause":
                client.pause_deployment(dep.id)
            else:
                client.resume_deployment(dep.id)
            print(args.command, dep.name)


if __name__ == "__main__":
    main()
