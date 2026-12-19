"""Read-only camera evidence. The bridge owns device discovery and capture."""
from __future__ import annotations

import asyncio
import time

import httpx

from .workspace_observation import ObservationError


def tracking_note(hub) -> str:
    """Read only the live worker's in-memory facts. No discovery or model load on the audio path."""
    mode = getattr(getattr(hub, "settings", None), "track", None)
    follower = getattr(hub, "follower", None)
    if mode == "slide":
        return "Tracking is set to slide motion only."
    if mode != "objects" or follower is None:
        return ""
    worker = getattr(hub, "gpu_follow", None) or getattr(hub, "gpu_heavy", None)
    loaded = (getattr(worker, "ready", False) and not getattr(worker, "hung", False)
              and "edgetam-video" in getattr(worker, "resident", {}))
    state = "EdgeTAM video is loaded" if loaded else "check models for EdgeTAM video readiness"
    count = len(getattr(follower, "followed", {}))
    return f"Individual tracking selected, {state}, {count} active tracks. Verify the target before measuring its trail."


async def checklist(source) -> dict:
    if not getattr(source, "bridge_url", None) or source.bridge_offline():
        return {}
    try:
        async with asyncio.timeout(.7), httpx.AsyncClient(trust_env=False) as client:
            response = await client.get(source.bridge_url + "/api/doctor", params={"quiet": "1"})
            response.raise_for_status()
            result = response.json()
            return result if isinstance(result, dict) else {}
    except (httpx.HTTPError, TimeoutError, ValueError):
        return {}


def stage(screen, client) -> str:
    if screen is None or client is None:
        return "unknown"
    try:
        observed = screen.observation(client)
    except ObservationError:
        return "unknown"
    if not screen._current_observation(observed):
        return "unknown"
    wire = observed.wire()
    if not wire["viewport"].get("visible"):
        return "hidden"
    for item in wire["items"]:
        if item["id"] == "live" and item.get("visible"):
            legacy = item["view"].get("legacy", {})
            if legacy.get("opacity") == 0:
                return "hidden"
            value = legacy.get("source")
            if value in ("camera", "paused", "playback", "empty"):
                return value
    return "unknown"


# Never send diagnostic logs, device names, server addresses or user-supplied URLs to the model.
FIX = {
    "app": "Open Blackmagic Camera on the iPhone and enable its HTTP Server in Settings.",
    "link": "Keep Blackmagic Camera open and check the cable or shared Wi-Fi.",
    "settings": "Import the streaming settings from Camera setup on the phone.",
    "quality": "Select the MicroscopeMind platform and Standard quality in Blackmagic Camera.",
    "moving": "The picture is frozen. Choose Reconnect in Camera.",
    "permission": "Allow camera access in System Settings.",
    "arriving": "Check the connection and choose Reconnect in Camera.",
    "free": "Close the other app using this camera.",
    "found": "Connect the iPhone and keep it unlocked.",
    "listed": "Open Camera and check that the iPhone is available.",
    "other-chosen": "Choose a device in Camera.",
    "other-connected": "Reconnect the selected device.",
}


async def camera_report(hub, client) -> dict:
    source = getattr(hub, "source", None)
    doctor = await checklist(source)
    selected = doctor.get("chosen", doctor.get("source"))
    if selected not in ("none", "blackmagic", "continuity", "other"):
        selected = "unknown"
    shown = stage(getattr(hub, "screen", None), client)
    last = getattr(source, "last_frame_at", None)
    age = max(0, round(1000 * (time.monotonic() - last))) if last else None
    check = doctor.get("first")
    connected = (doctor.get("live") is True and selected in ("blackmagic", "continuity", "other")
                 and doctor.get("source") == selected and check != "moving")
    moving = bool(last and source.is_fresh() and len(source.frame_times) >= 2
                  and 0 < last - source.frame_times[-2] < source.stale_seconds)
    live = connected and moving and shown == "camera"
    if live:
        step = None
    elif selected == "none":
        step = "No camera selected. Choose a camera in Camera to use live video."
    elif shown == "playback":
        step = "A saved input is on stage. Choose Live camera in Studio."
    elif not doctor:
        step = "Camera checks are unavailable. Open Camera to check the bridge connection."
    elif check in FIX:
        step = FIX[check]
    elif shown == "paused":
        step = "Resume the preview in Studio and check for new frames."
    elif connected and moving:
        step = "Bring Studio forward and check the live view."
    elif doctor.get("mode") == "starting":
        step = "Wait for the first frames and check Camera again."
    else:
        step = "Open Camera and follow the first unfinished check."
    return dict(selected=selected, cameraAvailable=connected if doctor.get("source") == selected else None,
                stage=shown, frameAgeMs=age, liveOnStage=live, next=step)
