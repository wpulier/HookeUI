"""Mac process observations without a blocking host-wide ps command.

Use the same SDK layouts as resource supervision. Observations are best effort
for the meter. A group memory reading, by contrast, needs the entire group.
"""
from __future__ import annotations

import ctypes
import subprocess
import time
from collections.abc import Iterable

from . import fiji_sandbox as native


def _ids(group: int | None = None) -> list[int]:
    lib = native._libproc()
    # A count query is only a hint. Leave room for newly launched processes
    # and reject a full buffer instead of accepting a truncated group.
    count = lib.proc_listallpids(None, 0)
    if count < 1:
        raise OSError("could not enumerate processes")
    ids = (ctypes.c_int * (count + 128))()
    size = ctypes.sizeof(ids)
    n = lib.proc_listallpids(ids, size) if group is None else lib.proc_listpgrppids(group, ids, size)
    if not 0 <= n < len(ids):
        raise OSError("incomplete process list")
    return [pid for pid in ids[:n] if pid > 0]


def _snapshot(pids: Iterable[int]) -> dict[int, native._TaskAllInfo]:
    rows = {}
    for pid in pids:
        try:
            info = native._native_process(pid)
        except native.Failed:
            continue  # inaccessible (for instance, a system process)
        if info is not None:
            rows[pid] = info
    return rows


def _started(info) -> str:
    return f"{info.bsd.start_seconds}.{info.bsd.start_microseconds:06d}"


def identities(pids: Iterable[int] | None = None) -> dict[int, tuple[int, str]]:
    """Return the same parent and start stamp for discovery and PID reuse checks."""
    return {pid: (info.bsd.ppid, _started(info))
            for pid, info in _snapshot(_ids() if pids is None else pids).items()}


def group_memory(group: int) -> list[tuple[int, float]]:
    pids = _ids(group)
    rows = _snapshot(pids)
    if len(rows) != len(pids) or any(info.bsd.pgid != group for info in rows.values()):
        raise OSError("incomplete process group reading")
    return [(pid, info.task.resident_bytes / 2**20) for pid, info in rows.items()]


def _ticks(info) -> int:
    return info.task.total_user + info.task.total_system


def _usage(before, after, elapsed: int):
    """Task time and elapsed time are both Mach ticks. One busy core is 100%."""
    for pid, current in after.items():
        previous = before.get(pid)
        if previous is None or _started(previous) != _started(current):
            continue
        delta = _ticks(current) - _ticks(previous)
        if elapsed > 0 and delta >= 0:
            name = (current.bsd.name or current.bsd.comm).decode(errors="replace") or "Process"
            yield pid, current.bsd.ppid, delta * 100.0 / elapsed, current.task.resident_bytes / 1024, name


def _command(pid, fallback):
    # Only the busiest programs and a Python parent of one need command
    # details (for example, to recognize the camera behind ffmpeg).
    try:
        result = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True,
                                text=True, errors="replace", timeout=0.25)
        return result.stdout.strip() or fallback
    except (OSError, subprocess.SubprocessError):
        return fallback


def programs(n: int):
    """Measure CPU only while the panel is open, on its existing background executor."""
    clock = ctypes.CDLL(None).mach_absolute_time
    clock.restype = ctypes.c_uint64
    pids = _ids()
    start = clock()
    before = _snapshot(pids)
    time.sleep(0.2)
    elapsed = clock() - start
    rows = list(_usage(before, _snapshot(before), elapsed))
    rows.sort(key=lambda row: row[2], reverse=True)
    top = {pid for pid, *_ in rows[:n]}
    parents = {ppid for _, ppid, *_ in rows[:n]}
    return [(pid, parent, cpu, rss, _command(pid, name)
             if pid in top or (pid in parents and name.lower().startswith("python")) else name)
            for pid, parent, cpu, rss, name in rows]
