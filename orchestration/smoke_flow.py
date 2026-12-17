"""Verify native Windows Prefect execution without accessing project data."""

if __package__:
    from .local_runtime import local_runtime
else:
    from local_runtime import local_runtime


def main():
    from prefect import flow, task

    @task
    def add(left: int, right: int) -> int:
        return left + right

    @flow(name="orders-local-smoke")
    def smoke_flow():
        return add(2, 3)

    if smoke_flow() != 5:
        raise RuntimeError("Unexpected Prefect task result.")
    print("PASS: local Prefect flow returned 5.")


if __name__ == "__main__":
    with local_runtime():
        main()
