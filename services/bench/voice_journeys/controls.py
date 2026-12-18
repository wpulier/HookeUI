"""Paired lock-contention benchmark with scripted compute and 12 ms Studio confirmations.

Run from services with .venv/bin/python -m bench.voice_journeys.controls. No server, models or hardware.
"""
from __future__ import annotations

import asyncio
import math
import os
import statistics
import time
from types import SimpleNamespace
from unittest.mock import patch

from orchestrator.brain.effects import visible_write
from orchestrator.voice.hands import Hands
from orchestrator.voice.partner_tools import PartnerTools


async def trial(mode: str, delay: float) -> float:
    partner = object.__new__(PartnerTools)
    partner._screen = asyncio.Lock()
    hands = Hands(send=None, observe=lambda: {"seq": 1, "items": []})
    started = asyncio.Event()
    events = []

    async def operation(name, args, n, patient):
        if name == "find":
            started.set()
            await asyncio.sleep(delay)
        async with visible_write() as stale:
            assert not stale
            events.append(("start", name))
            await asyncio.sleep(.012)
            events.append(("finish", name))
        return {"ok": True, "_run": SimpleNamespace(outcome={"status": "confirmed"})}
    partner._run = operation

    def call(name, args):
        return hands.act(name, args, partner._effect(name, args, 1, False, None))

    with patch.dict(os.environ, HOOKE_TOOL_SCHEDULING=mode):
        task = asyncio.create_task(call("find", {}))
        await started.wait()
        before = time.perf_counter()
        result = await call("present", {"do": "resize", "instance": {"instanceId": "w-1"},
                                        "size": {"width": 500, "height": 320}})
        elapsed = 1000 * (time.perf_counter() - before)
        await task
        assert result["result"] == "verified"
        assert [event for event, _ in events] == ["start", "finish", "start", "finish"]
        assert events[0][1] == ("find" if mode == "serial" else "present")
        return elapsed


async def main():
    for delay, reps in ((.35, 30), (2, 1), (10, 1)):
        rows = {"serial": [], "responsive": []}
        for i in range(reps):
            for mode in list(rows)[::(-1)**i]:
                rows[mode].append(await trial(mode, delay))
        for mode, times in rows.items():
            print(f"{mode} compute={delay}s n={reps} median={statistics.median(times):.1f} ms "
                  f"p95={sorted(times)[math.ceil(.95*len(times))-1]:.1f} ms", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
