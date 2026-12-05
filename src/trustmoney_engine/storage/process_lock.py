from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class ProcessLockError(RuntimeError):
    """Raised when another Engine process owns the same SQLite database."""


class SQLiteProcessLock:
    """Non-blocking, OS-released single-process lock for one SQLite database.

    The lock file is deliberately persistent: deleting a locked inode can let a
    second process lock a different inode at the same path.
    """

    def __init__(self, database_path: str | Path) -> None:
        database = Path(database_path).resolve()
        self.path = database.with_name(f"{database.name}.engine.lock")
        self._file: IO[str] | None = None

    def acquire(self) -> None:
        if self._file is not None:
            raise RuntimeError("engine_process_lock_already_acquired")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                if handle.read(1) == "":
                    handle.write(" ")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise ProcessLockError("engine_database_already_in_use") from exc
            else:
                import fcntl

                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise ProcessLockError("engine_database_already_in_use") from exc
            handle.seek(0)
            handle.truncate()
            handle.write(f"pid={os.getpid()}\n")
            handle.flush()
            self._file = handle
        except Exception:
            handle.close()
            raise

    def release(self) -> None:
        handle = self._file
        if handle is None:
            return
        self._file = None
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()

    def __enter__(self) -> SQLiteProcessLock:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
