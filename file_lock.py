"""One-writer lock for local review projects on Windows and POSIX.

This protects an entire project's autosave/history, not merely an individual
write. It is not a distributed lock for arbitrary cloud-sync filesystems.
"""
import os
from pathlib import Path


class FileLock:
    def __init__(self, path):
        self.path = Path(path)
        self.stream = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                self.stream.seek(0, 2)
                if not self.stream.tell():
                    self.stream.write(b'0')
                    self.stream.flush()
                self.stream.seek(0)
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            self.stream.close()
            self.stream = None
            code=getattr(error, 'winerror', None) or error.errno
            raise RuntimeError('Could not lock this project (OS error '+str(code)+'). It may already be open in another SignCorra process, or this filesystem may not support locking. Use a writable local folder; on Windows, extract the package onto a Windows drive rather than inside WSL.') from None
        return self

    def __exit__(self, *_):
        if self.stream:
            if os.name == 'nt':
                import msvcrt
                self.stream.seek(0)
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            self.stream.close()
            self.stream = None
