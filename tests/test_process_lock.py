from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from fastapi.testclient import TestClient

from trustmoney_engine.api.app import create_app
from trustmoney_engine.storage.process_lock import ProcessLockError, SQLiteProcessLock


def _child_code(database: Path, hold_seconds: float) -> str:
    return (
        "import sys,time\n"
        "from trustmoney_engine.storage.process_lock import SQLiteProcessLock\n"
        "lock=SQLiteProcessLock(sys.argv[1]); lock.acquire()\n"
        "print('LOCKED', flush=True); time.sleep(float(sys.argv[2]))\n"
        "lock.release()\n"
    )


def _start_holder(database: Path, hold_seconds: float = 30) -> subprocess.Popen[str]:
    env = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = source + os.pathsep + env.get("PYTHONPATH", "")
    process = subprocess.Popen(
        [sys.executable, "-c", _child_code(database, hold_seconds),
         str(database), str(hold_seconds)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "LOCKED"
    return process


def test_second_process_is_rejected_for_same_database(tmp_path: Path) -> None:
    database = tmp_path / "engine.sqlite3"
    holder = _start_holder(database)
    try:
        contender = SQLiteProcessLock(database)
        with pytest.raises(ProcessLockError, match="already_in_use"):
            contender.acquire()
    finally:
        holder.terminate()
        holder.wait(timeout=5)


def test_os_releases_lock_after_hard_process_death(tmp_path: Path) -> None:
    database = tmp_path / "engine.sqlite3"
    holder = _start_holder(database)
    holder.kill()
    holder.wait(timeout=5)

    replacement = SQLiteProcessLock(database)
    replacement.acquire()
    replacement.release()


def test_independent_databases_can_be_locked_concurrently(tmp_path: Path) -> None:
    first = SQLiteProcessLock(tmp_path / "one.sqlite3")
    second = SQLiteProcessLock(tmp_path / "two.sqlite3")
    first.acquire()
    try:
        second.acquire()
        second.release()
    finally:
        first.release()


def test_lock_is_released_and_reacquirable(tmp_path: Path) -> None:
    database = tmp_path / "engine.sqlite3"
    first = SQLiteProcessLock(database)
    first.acquire()
    first.release()
    second = SQLiteProcessLock(database)
    second.acquire()
    second.release()



def test_fastapi_lifespan_rejects_second_engine_and_releases_on_shutdown(
    tmp_path: Path,
) -> None:
    database = tmp_path / "engine.sqlite3"
    first_app = create_app(database, "x" * 40)
    second_app = create_app(database, "x" * 40)

    with TestClient(first_app):
        with pytest.raises(ProcessLockError, match="already_in_use"):
            with TestClient(second_app):
                pass

    with TestClient(second_app) as client:
        assert client.get("/health").status_code == 200
