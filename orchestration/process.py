"""Run a fixed command and bound its Windows process tree."""
import os
import subprocess
from pathlib import Path


def stop_tree(child):
    # The venv launcher can delegate to another interpreter, which can spawn dbt.
    # Target the live process by PID, never by executable name.
    if child.poll() is not None:
        return
    tool = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
    try:
        result = subprocess.run([str(tool), "/PID", str(child.pid), "/T", "/F"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=15)
        # A launcher can exit on its own as its last descendant is stopped.
        child.wait(timeout=10)
        result.check_returncode()
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError(f"Cannot confirm cleanup for PID {child.pid}. "
                           "Check for active child processes before recovery.") from None


def run_command(args, cwd, env, timeout):
    child = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    try:
        return child.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            stop_tree(child)
        except RuntimeError as error:
            raise RuntimeError(f"Command timed out after {timeout}s. {error}") from None
        raise TimeoutError from None
    except BaseException:
        stop_tree(child)
        raise
