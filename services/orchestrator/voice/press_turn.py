"""A separate, explicitly committed microphone stream. No action sees interim words."""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os

from research_worker import api_usage

MODEL = "gpt-live-transcribe"
RATE = 24000
LIMIT_SECONDS = 90


class PressTurn:
    def __init__(self, preview, connect=None):
        self.preview = preview
        self._connect = connect
        self.audio = asyncio.Queue(maxsize=128)
        self.size = 0
        self.committed = False
        self.task = asyncio.create_task(self._run())
        self.task.add_done_callback(lambda task: None if task.cancelled() else task.exception())

    def push(self, data: bytes):
        if self.committed or not data:
            return
        if len(data) % 2 or len(data) > RATE or self.size + len(data) > RATE * 2 * LIMIT_SECONDS:
            raise ValueError("Turn too long. Try a shorter request.")
        self.size += len(data)
        self.audio.put_nowait(data)

    def cancel(self):
        self.task.cancel()

    async def finish(self):
        if self.committed:
            raise RuntimeError("Already sent")
        self.committed = True
        self.audio.put_nowait(None)
        return await asyncio.wait_for(self.task, 12)

    async def _run(self):
        from websockets.asyncio.client import connect
        from uuid import uuid4

        # The maximum turn fits inside the two-minute hold. Count supplied audio only.
        sent = 0
        meter = api_usage.VoiceUsage(MODEL, clock=lambda: sent / (2 * RATE))
        complete = False
        try:
            factory = self._connect or (lambda: connect(
                "wss://api.openai.com/v1/realtime?intent=transcription",
                additional_headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                open_timeout=7, close_timeout=1, max_size=1024 * 1024))
            async with factory() as ws:
                async def send(kind, **kw):
                    await ws.send(json.dumps(dict(type=kind, event_id=uuid4().hex, **kw)))
                await send("session.update", session={"type": "transcription", "audio": {"input": {
                    "format": {"type": "audio/pcm", "rate": RATE}, "turn_detection": None,
                    "transcription": {"model": MODEL}}}})

                async def write():
                    nonlocal sent
                    while (pcm := await self.audio.get()) is not None:
                        sent += len(pcm)
                        await send("input_audio_buffer.append", audio=base64.b64encode(pcm).decode())
                    if not sent:
                        raise ValueError("No audio")
                    await send("input_audio_buffer.commit")

                writer = asyncio.create_task(write())
                try:
                    item = None
                    partial = ""
                    finals = {}
                    async for data in ws:
                        event = json.loads(data)
                        kind = event["type"]
                        if kind == "error":
                            raise ValueError("Transcription failed")
                        if kind == "conversation.item.input_audio_transcription.delta":
                            partial += event["delta"]
                            self.preview(partial)
                        if kind == "input_audio_buffer.committed" and self.committed:
                            item = event["item_id"]
                        if kind == "conversation.item.input_audio_transcription.completed" and self.committed:
                            finals[event["item_id"]] = event["transcript"]
                        if item and item in finals:
                            await writer
                            complete = True
                            return finals[item].strip()
                    raise ConnectionError("Transcription ended early")
                finally:
                    writer.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await writer
        finally:
            await asyncio.to_thread(meter.finish, complete or sent == 0, "Estimated from submitted audio")
