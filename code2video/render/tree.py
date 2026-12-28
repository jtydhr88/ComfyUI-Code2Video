from __future__ import annotations

import os
import signal
import subprocess
import sys

if sys.platform == "win32":
    from .winjob import CREATE_NO_WINDOW, CREATE_SUSPENDED, k32, new_job, resume_in

REAPER = "import os, sys\nsys.stdin.buffer.read()\ntry:\n os.killpg(int(sys.argv[1]), 9)\nexcept OSError:\n pass"


class Tree:
    def __init__(self, args: list[str], **popen):
        self._job = self._reaper = None
        if sys.platform == "win32":
            self._job = new_job()
            self.proc = subprocess.Popen(args, creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW, **popen)
            try:
                resume_in(self._job, int(self.proc._handle))
            except OSError:
                self.proc.kill()
                raise
        else:
            self.proc = subprocess.Popen(args, start_new_session=True, **popen)
            self._reaper = subprocess.Popen([sys.executable, "-I", "-c", REAPER, str(self.proc.pid)], stdin=subprocess.PIPE,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def kill(self) -> None:
        if sys.platform == "win32":
            if self._job:
                k32.TerminateJobObject(self._job, 1)
            return
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            if self.proc.poll() is None:
                self.proc.kill()

    def finish(self, wait: float) -> None:
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(5)
        for f in (self.proc.stdin, self.proc.stdout):
            try:
                if f:
                    f.close()
            except OSError:
                pass
        if self._reaper is not None:
            self._reaper.stdin.close()
            try:
                self._reaper.wait(5)
            except subprocess.TimeoutExpired:
                self._reaper.kill()
            self._reaper = None
        if self._job:
            k32.CloseHandle(self._job)
            self._job = None
