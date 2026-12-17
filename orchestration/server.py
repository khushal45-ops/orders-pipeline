"""Serve the project dashboard until Ctrl+C or a local stop request."""
import argparse
import asyncio
import os

if __package__:
    from .local_runtime import HOME, HOST, KEEP_ALIVE, PORT, configure
    from .pipeline import exclusive_run
else:
    from local_runtime import HOME, HOST, KEEP_ALIVE, PORT, configure
    from pipeline import exclusive_run

STOP = HOME / "stop.request"


async def serve():
    import uvicorn
    from prefect.server.api.server import create_app

    server = uvicorn.Server(uvicorn.Config(
        create_app(), host=HOST, port=PORT, access_log=False, proxy_headers=False,
        timeout_keep_alive=KEEP_ALIVE,
    ))
    running = asyncio.create_task(server.serve())
    while not running.done():
        if STOP.exists():
            server.should_exit = True
            break
        await asyncio.sleep(1)
    await running


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "stop"])
    args = parser.parse_args()
    if args.command == "stop":
        with exclusive_run():
            STOP.touch()
            print("Stop requested. Wait for the server process to exit.")
        return
    with exclusive_run(HOME / "server.lock"):
        STOP.unlink(missing_ok=True)
        configure(True)
        # Only the persistent server creates scheduled runs.
        os.environ["PREFECT_SERVER_SERVICES_SCHEDULER_ENABLED"] = "true"
        asyncio.run(serve())


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
