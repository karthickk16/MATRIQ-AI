"""Cross-process advisory lock. The OS releases it if a matching worker dies."""

from contextlib import contextmanager
import os


class MatchingBusy(Exception):
    pass


@contextmanager
def matching_lock(db_path):
    # Keep the file: deleting a lock file can allow two different inodes to lock.
    path = db_path.with_name(db_path.name + ".matching.lock")
    with path.open("a+b") as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise MatchingBusy("A matching run is already active for this database.") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
