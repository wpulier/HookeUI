"""Classify the requested effect, independently of whether the planner needs an answer."""
import asyncio
import os
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Callable, Literal

# Only these operations have a split between preparation and a guarded visible write.
SPLIT = frozenset({"find", "outline_cells", "show_web", "retrieve_page"})
gate: ContextVar[tuple[asyncio.Lock, Callable[[], str | None]] | None] = ContextVar("visible_write", default=None)


def responsive() -> bool:
    """Keep serialized scheduling for controlled comparisons in a separate stack."""
    return os.environ.get("HOOKE_TOOL_SCHEDULING") != "serial"


def alongside_read(first: str, args: dict, following: str, next_args: dict) -> bool:
    """Eligibility only. The planner must still explicitly declare independence."""
    if not responsive() or first != "retrieve_page" or args.get("show"):
        return False
    if following == "retrieve_page":
        return not next_args.get("show")
    instance = next_args.get("instance")
    addressed = (next_args.get("what") == "magnifier" or
                 isinstance(instance, dict) and bool(instance.get("instanceId")))
    return following == "present" and next_args.get("do") in ("move", "resize") and addressed


@asynccontextmanager
async def visible_write():
    """Acquire the same queue as immediate actions only for the final write."""
    pending = gate.get()
    if pending is None:
        yield None
        return
    lock, guard = pending
    async with lock:
        token = gate.set(None)
        try:
            yield guard()
        finally:
            gate.reset(token)


def surface(name: str, args: dict | None, *, visible: bool = False) -> Literal["read", "saved", "screen", "work"]:
    args = args or {}
    if name == "tabs" and args.get("action") == "list":
        return "read"
    if name in ("tabs", "reference_photo", "show_measurements") and args.get("show") is False:
        if name != "tabs" or args.get("action") != "switch":
            return "saved"
    if name == "retrieve_page":
        return "screen" if args.get("show") is True else "read"
    return "screen" if visible else "work"
