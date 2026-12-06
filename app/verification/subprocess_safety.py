"""Bounded, allowlisted subprocess execution.

Three guarantees the verifier relies on:

* the child sees only an allowlisted environment, so a secret in the parent's
  environment cannot reach it;
* output is read incrementally through a size cap while the process runs, and the
  pipe keeps draining after the cap so a chatty child can never block;
* a timeout, cancellation or budget stop kills the child *and its children*.
"""

from __future__ import annotations

import codecs
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from app.tools.redaction import redact_text

SAFE_ENV_PREFIXES: tuple[str, ...] = ("CUDA_", "NCCL_", "PYTHON", "NVIDIA_", "OMP_", "MKL_")
SAFE_ENV_NAMES: frozenset[str] = frozenset(
    {
        "PATH",
        "LD_LIBRARY_PATH",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "WINDIR",
        "TEMP",
        "TMP",
        "TMPDIR",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PATHEXT",
        "COMSPEC",
        "OS",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "VIRTUAL_ENV",
        "CONDA_PREFIX",
        "LANG",
        "LC_ALL",
    }
)

_CHUNK = 4096


def safe_subprocess_env(source_env: Mapping[str, str]) -> dict[str, str]:
    """Keep only variables on the explicit allowlist.

    Anything not matched by name or prefix is excluded by construction, so an
    unusually named secret cannot slip through a denylist gap.
    """
    return {
        key: value
        for key, value in source_env.items()
        if key.upper() in SAFE_ENV_NAMES or key.upper().startswith(SAFE_ENV_PREFIXES)
    }


def cap_bytes(accumulated: bytes, chunk: bytes, max_bytes: int) -> tuple[bytes, bool]:
    """Append ``chunk`` without exceeding ``max_bytes``.

    Returns ``(kept, truncated_now)``. ``truncated_now`` is True when this call
    dropped at least one byte.
    """
    room = max(0, max_bytes - len(accumulated))
    if len(chunk) <= room:
        return accumulated + chunk, False
    return accumulated + chunk[:room], True


class BoundedStreamReader:
    """Drain a binary pipe, keeping at most ``max_bytes`` of it."""

    def __init__(self, stream: IO[bytes] | None, max_bytes: int):
        self._stream = stream
        self.max_bytes = max_bytes
        self.truncated = False
        self._buffer = b""

    def feed(self, chunk: bytes) -> None:
        self._buffer, dropped = cap_bytes(self._buffer, chunk, self.max_bytes)
        if dropped:
            self.truncated = True

    def drain(self) -> None:
        """Read to end-of-stream. Bytes past the cap are discarded, not buffered."""
        if self._stream is None:
            return
        try:
            while True:
                chunk = self._stream.read(_CHUNK)
                if not chunk:
                    break
                self.feed(chunk)
        except (OSError, ValueError):
            pass

    @property
    def data(self) -> bytes:
        return self._buffer

    def text(self) -> str:
        # When the cap cut a multi-byte character, drop the partial sequence
        # instead of replacing it: U+FFFD is 3 bytes and would pass the cap.
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        return decoder.decode(self._buffer, final=not self.truncated)


def redact_captured(raw: str, *, truncated: bool) -> str:
    """Redact the full captured text.

    When the capture was cut, the last partial token is dropped first so a secret
    split by the cap cannot survive as an unrecognisable fragment.
    """
    text = raw
    if truncated:
        stripped = text.rstrip()
        cut = max(stripped.rfind(" "), stripped.rfind("\n"), stripped.rfind("\t"))
        text = stripped[: cut + 1] if cut >= 0 else ""
    return redact_text(text).text


def kill_process_tree(proc: subprocess.Popen[Any]) -> None:
    """Kill ``proc`` and every descendant."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


@dataclass
class BoundedResult:
    returncode: int | None
    timed_out: bool
    cancelled: bool
    stdout: str
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    error: str | None = None

    @property
    def outcome(self) -> str:
        if self.timed_out:
            return "timeout"
        if self.cancelled:
            return "cancelled"
        if self.error:
            return "error"
        return "ok" if self.returncode == 0 else "failed"


def run_bounded(
    argv: list[str],
    *,
    cwd: Path | str,
    env: Mapping[str, str] | None = None,
    timeout_s: float,
    max_bytes: int,
    cancellation: Any = None,
) -> BoundedResult:
    """Run ``argv`` with an allowlisted env, a timeout and a bounded capture.

    ``env`` defaults to the allowlisted view of the current environment.
    """
    if cancellation is not None and cancellation.is_cancelled():
        return BoundedResult(None, False, True, "", "", False, False)

    child_env = dict(env) if env is not None else safe_subprocess_env(os.environ)
    popen_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(  # noqa: S603 - argv is a list, never a shell string
            argv,
            cwd=str(cwd),
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **popen_kwargs,
        )
    except OSError as exc:
        return BoundedResult(None, False, False, "", str(exc), False, False, error=str(exc))

    if cancellation is not None:
        cancellation.register(proc)

    out_reader = BoundedStreamReader(proc.stdout, max_bytes)
    err_reader = BoundedStreamReader(proc.stderr, max_bytes)
    threads = [
        threading.Thread(target=out_reader.drain, daemon=True),
        threading.Thread(target=err_reader.drain, daemon=True),
    ]
    for thread in threads:
        thread.start()

    timed_out = False
    try:
        returncode: int | None = proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        kill_process_tree(proc)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        returncode = None
    finally:
        # Even on an unexpected exception, never leave the process or its tree alive.
        if proc.poll() is None:
            kill_process_tree(proc)
        for thread in threads:
            thread.join(timeout=5)
        if cancellation is not None:
            cancellation.unregister(proc)

    cancelled = bool(cancellation is not None and cancellation.is_cancelled() and not timed_out)
    return BoundedResult(
        returncode=returncode,
        timed_out=timed_out,
        cancelled=cancelled,
        stdout=redact_captured(out_reader.text(), truncated=out_reader.truncated),
        stderr=redact_captured(err_reader.text(), truncated=err_reader.truncated),
        stdout_truncated=out_reader.truncated,
        stderr_truncated=err_reader.truncated,
    )


__all__ = [
    "SAFE_ENV_NAMES",
    "SAFE_ENV_PREFIXES",
    "BoundedResult",
    "BoundedStreamReader",
    "cap_bytes",
    "kill_process_tree",
    "redact_captured",
    "run_bounded",
    "safe_subprocess_env",
]
