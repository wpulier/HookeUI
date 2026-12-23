"""Browser integration on the sim stack with isolated provider fixtures and optional generated audio.

Run from services after the Studio build with .venv/bin/python -m bench.voice_journeys.offline
--video /path/to/qualified.mp4 --out /tmp/... or --synthetic --live-preview --out /tmp/... .
The sim supplies an isolated home and device.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import signal
from contextlib import AsyncExitStack, suppress
from pathlib import Path
from types import SimpleNamespace


def browser_worker(connection):
    """Run the real worker with a named offline provider for this isolated journey."""
    from research_worker import worker
    from research_worker.engines import FakeEngine

    class OfflineEngine(FakeEngine):
        model = "scripted-browser"

        async def run(self, researcher):
            researcher.spec["fake"] = {"seconds": 90 if researcher.spec["n"] != 2 else 24,
                                       "finding": researcher.spec["brief"]}
            await super().run(researcher)

    worker.make_engine = lambda name: OfflineEngine()
    worker.serve(connection)


def serve():
    from orchestrator import server
    from orchestrator.agent import Agent
    from orchestrator.commands import COMMANDS
    from orchestrator.voice.partner import Partner

    if (os.environ.get("MICROMIND_KEYCHAIN") != "off"
            or not os.environ.get("MICROMIND_KEYS_FILE", "").endswith("/no-provider-keys")
            or not Path(os.environ["MICROMIND_HOME"]).name.startswith("micromind-sim-")):
        raise RuntimeError("Only the offline simulator may run this fixture")

    # In the isolated sim, Studio negotiates real local peer connections. Only
    # the provider endpoints (including transcription) are replaced here.
    from orchestrator.voice.live12 import Live12Session
    from tests.test_voice_live12 import make_sdk, Recorder
    real_start = Live12Session.start

    spoken_script = iter(("Outline that one", "Actually, the other one", "Make a Results tab"))
    current_words = [""]

    class LocalTranscript(Recorder):
        def __init__(self, preview):
            super().__init__(preview)
            self.received = 0
            self.finish = self.commit

        def push(self, data):
            if any(data):
                if not self.received:
                    self.preview("Preview only")
                self.received += len(data)

        async def commit(self):
            if self.received < 4800:
                raise RuntimeError("No microphone samples")
            current_words[0] = next(spoken_script)
            return current_words[0]

    async def local_start(self, offer_sdp):
        self.sdk, _ = make_sdk()
        self.recorder = LocalTranscript
        await real_start(self, offer_sdp)

    Live12Session.start = local_start
    dispatch = Live12Session.command

    async def synthetic_speech(self, cmd):
        taken = await dispatch(self, cmd)
        if cmd.get("type") == "live-anchor" and self.talk == "open" and self.sharing and self.anchor:
            # Chromium's real input gate detected the generated tone. Replace only the remote
            # transcript and delegation. Replayed events must not cause a second action.
            n = self.test_onset = getattr(self, "test_onset", 0) + 1
            words = current_words[0] = next(spoken_script)
            await self.handle(dict(type="session.input_transcript.delta", event_id=f"speech{n}",
                                   start_ms=n*4000, end_ms=n*4000+200, delta=words))
            for repeat in (1, 2):
                await self.handle(dict(type="session.delegation.created", event_id=f"trigger{n}.{repeat}",
                                       offset_ms=n*4000+220, delegation=dict(target="client", id=f"request-{n}")))
        return taken

    Live12Session.command = synthetic_speech
    real_act = Live12Session._act

    async def local_act(self, *args):
        try:
            return await real_act(self, *args)
        except Exception:
            import traceback
            traceback.print_exc()
            raise

    Live12Session._act = local_act

    # Scripted typed and spoken requests. The real chat prompt, planner, admission,
    # workspace routing, execution, and completion checks are left intact.
    class Script:
        async def ask(self, images, prompt, **kwargs):
            actions = []
            if (current_words[0] in ("Outline that one", "Actually, the other one")
                    and "Original request and completed receipts:" not in prompt):
                center = 380 if current_words[0] == "Outline that one" else 590
                # A recorded visual answer replaces only inference. The Stage still
                # has to segment, track and show the indicated region.
                return SimpleNamespace(data={"intent": "request", "needs_look": True, "actions": [],
                    "answer": "Checking the marked region.", "observation_scope": "specimen-camera" if images else "none",
                    "input_refs": ["camera"] if images else [], "targets": [{"label": "region", "confidence": .8,
                        "box_2d": [425,center-65,555,center+65]}] if images else []}, latency_ms=1, model="offline-vision")
            if "only your notes" in prompt and "Make a Results tab" in prompt and "Original request and completed receipts:" not in prompt:
                actions = [{"tool": "tabs", "args": {"action": "create", "title": "Results"}}]
            if "Make a Comparison tab" in prompt and "Original request and completed receipts:" not in prompt:
                actions = [{"tool": "tabs", "args": {"action": "create", "title": "Comparison"}}]
            return SimpleNamespace(data={"intent": "request", "needs_look": False, "actions": actions,
                "answer": "Opening the tab." if actions else "Checked the tabs.", "observation_scope": "none",
                "input_refs": []}, latency_ms=1, model="offline-vision")

    Agent.vision = lambda self, option_id: Script()
    from orchestrator.app import App
    real_capabilities = App.capabilities_wire

    def scripted_capabilities(app, *args, **kwargs):
        wire = real_capabilities(app, *args, **kwargs)
        for role in wire["roles"]:
            if role["id"] == "voice":
                for option in role["options"]:
                    if option["id"] == "gpt-live-1.2":
                        option.update(available=True)
            if role["id"] in ("vision", "fast"):
                for option in role["options"]:
                    if option["id"] == role["current"]:
                        option.update(available=True, label="Scripted offline model")
        return wire

    if os.environ.get("HOOKE_OFFLINE_CONNECT") == "1":
        # Keep real readiness, HTTP origin checks, key propagation and settings.
        # Only a synthetic value can pass. Never contact a provider or the Mac's Keychain.
        from orchestrator import key_tests, keychain
        from orchestrator.observed import Observer
        from tests.test_keys import FakeKeychain

        async def offline_sweep(self, **kwargs):
            return 0

        # Connecting a provider may warm a worker before the first research request.
        from orchestrator.research.manager import ResearchManager
        start_worker = ResearchManager._start_worker

        async def offline_worker(self):
            self._worker_target = browser_worker
            await start_worker(self)

        ResearchManager._start_worker = offline_worker
        keychain._store = FakeKeychain()
        key_tests.check = lambda service, key: key_tests.Outcome("accepted" if key == "offline-test-only" else "rejected")
        Observer.sweep = offline_sweep
    else:
        App.capabilities_wire = scripted_capabilities
    # Script only the computation requested from the worker. The manager admits
    # and persists normal jobs. Its built-in fake sessions intentionally disappear
    # on reload and therefore cannot exercise project recovery.
    from orchestrator.research.ipc import ProcessChannel
    ProcessChannel.runs_a_model = False
    partners = {}
    # A ranked page search stays in flight until the browser observes a resize.
    # No URL in this journey leaves the process.
    from research_worker import retrieval, safe_fetch
    waiting, finish = asyncio.Event(), asyncio.Event()
    pages = ["https://example.org/missing", "https://example.org/second"]
    fetched = []

    async def lookup(query, **kwargs):
        return [{"title": "Offline specimen", "page": url} for url in pages]

    async def fetch(url):
        fetched.append(url)
        if url == pages[0]:
            waiting.set()
            await asyncio.wait_for(finish.wait(), 15)
            raise safe_fetch.FetchRefused("No article", unreadable=True)
        return "The second specimen page was readable."

    retrieval.lookup, safe_fetch.fetch_text = lookup, fetch
    windows = {}

    async def spoken(app, client, msg):
        # Stand in at the provider tool-call boundary. No microphone or provider transport.
        partner = partners.get(client)
        if partner is None or msg.get("start") == 3 or msg.get("extra") or msg.get("clear"):
            # Two independent spoken requests of two researchers each. Keep the
            # normal per-turn ceiling and idempotency checks in production.
            partner = partners[client] = Partner(app.hub, app.brain, client=client)
        partner._heard[0] = "Make another Results tab."
        tools = {spec.name: spec for spec in partner.tools.specs()}
        if msg.get("inspect"):
            answer = {"ok": True, "regions": [dict(id=o.id, center=list(o.center), state=o.track,
                      frame=o.anchor_frame, points=sum(map(len, o.polygons))) for o in
                      app.hub.scene.objects.values() if o.kind == "highlight" and o.source.startswith("ai")]}
            if msg.get("scoreTargets"):
                from .targets import overlaps
                for region in answer["regions"]:
                    region["overlap"] = overlaps(app.hub.scene.objects[region["id"]].polygons)
            answer["manual"] = [o.id for o in app.hub.scene.objects.values()
                                if o.kind == "highlight" and not o.source.startswith("ai")]
        elif msg.get("clear") in ("ai", "outlines"):
            partner._heard[0] = "Clear only your outlines." if msg["clear"] == "ai" else "Clear all outlines."
            answer = await tools["clear"].handler({"what": msg["clear"], "_call_id": "clear-" + msg["clear"]})
        elif msg.get("start") in (1, 2, 3, 4):
            manager = app.brain.services.research
            manager._worker_target = browser_worker
            channel = await manager._ensure_worker()
            if channel.target is not browser_worker:
                raise RuntimeError("The offline worker is required")
            partner._heard[0] = "Start two quick researchers. First describe the image. Second explain how to count the cells."
            args = {"brief": "Describe the image" if msg["start"] == 1 else "Explain how to count the cells",
                    "effort": "quick", "asked_with": partner._heard[0], "_call_id": f"job-{msg['start']}"}
            if msg["start"] == 2:
                args["distinct_from"] = "Describe the image"
            if msg["start"] > 2:
                args["effort"] = "instant"
                args["brief"] = "Explain scale" if msg["start"] == 3 else "Compare two outlines"
                partner._heard[0] = args["asked_with"] = "Start two more instant researchers to explain scale and compare two outlines."
                if msg["start"] == 4:
                    args["distinct_from"] = "Explain scale"
            answer = await tools["start_researcher"].handler(args)
        elif msg.get("extra"):
            title = "Observation " + str(msg["extra"])
            partner._heard[0] = "Create a tab called " + title
            answer = await tools["tabs"].handler(dict(action="create", title=title, show=False, _call_id=title))
        elif msg.get("picture"):
            from tests.test_workspace_actions_app import address, jpeg
            index = app.hub.resources
            record = index.results.add("compare", {}, "Test slide", picture_bytes=[jpeg(width=640, height=400)])
            picture = index.get(record["id"], index.session())
            if not picture:
                raise RuntimeError("The test slide was not indexed in its Project")
            partner._heard[0] = "Open the saved picture."
            answer = await tools["present"].handler({"do": "open", "source": address(picture), "_call_id": "open"})
            windows[client] = answer.get("instance")
        elif msg.get("search"):
            partner._heard[0] = "Look up a specimen."
            answer = await tools["retrieve_page"].handler({"query": "specimen", "_call_id": "page"})
            await asyncio.wait_for(waiting.wait(), 5)
            answer["ok"] = bool(answer.get("started"))
        elif msg.get("resize"):
            partner._heard[0] = "Make the picture one quarter narrower."
            answer = await tools["present"].handler({"do": "resize", "instance": windows[client],
                                                    "relative": {"width": .75}, "_call_id": "resize"})
        elif msg.get("finish"):
            if fetched != pages[:1]:
                raise RuntimeError("The fixture must still be waiting for the first page")
            answer = {"ok": False}
            finish.set()
            for _ in range(100):
                result = await tools["retrieve_page"].handler({"query": "specimen", "_call_id": "page"})
                if not result.get("started"):
                    answer.update(result)
                    break
                await asyncio.sleep(.05)
            answer["fetched"] = list(fetched)
        elif msg.get("status"):
            answer = await tools["camera_status"].handler({})
        elif msg.get("note"):
            partner._heard[0] = "Ask the second researcher to keep the report short."
            answer = await tools["update_job"].handler({"id": msg["note"], "words": "Keep the report short.", "_call_id": "note"})
        elif msg.get("cancel"):
            partner._heard[0] = "Stop only the first researcher."
            answer = await tools["cancel_job"].handler({"id": msg["cancel"], "_call_id": "cancel"})
        elif msg.get("jobs"):
            answer = await tools["jobs"].handler({})
        else:
            answer = await tools["tabs"].handler({"action": "create", "title": "Results", "_call_id": "repeat"})
        return {k: v for k, v in answer.items() if not k.startswith("_")}

    COMMANDS["scripted-provider"] = spoken
    server.main()


async def check():
    from sim.harness import Stack
    from .run import browser

    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--video", type=Path)
    source.add_argument("--synthetic", action="store_true", help="Generate and check two known targets")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--connect", action="store_true", help="Start without keys and connect through Studio")
    cli.add_argument("--live-preview", action="store_true")
    cli.add_argument("--talk", choices=("open", "hold", "press"), default="open")
    cli.add_argument("--port", type=int, default=29770)
    cli.add_argument("--bridge-port", type=int, default=29765)
    args = cli.parse_args()
    if args.synthetic:
        from .targets import generate
        args.out.mkdir(exist_ok=True, parents=True)
        args.video = generate(args.out)
    if not args.video.is_file():
        cli.error("the simulation video must be available locally")
    playwright, chrome = browser()
    if args.connect:
        os.environ["HOOKE_OFFLINE_CONNECT"] = "1"
    args.out.mkdir(exist_ok=True, parents=True)
    stack = Stack(args.video.resolve(), args.bridge_port, args.port, 2650, False)
    stack.server_module = "bench.voice_journeys.offline"
    stack.log_dir = args.out
    # The bridge or the orchestrator may already be running if startup times out.
    # Register cleanup first so the next attempt can reuse the same ports.
    async with AsyncExitStack() as cleanup:
        cleanup.push_async_exit(stack)
        await stack.__aenter__()
        if args.live_preview:
            # The simulator boots with a moving camera. Exercise the real first-run state
            # before asking to share, even when the first frame arrives immediately.
            choice = await stack.http.post(f"{stack.bridge_url}/api/source", params={"kind": "none"},
                                          headers={"X-MicroscopeMind": "camera-source"})
            choice.raise_for_status()
            feed = await stack.http.post(f"{stack.bridge_url}/feed", params={"source": "camera"})
            feed.raise_for_status()
            ready, _ = await stack.wait(lambda h: h["state"] == "no_camera", 30, "no_camera")
            if not ready:
                raise RuntimeError("The simulated camera did not switch off before Talk")
        for mode in (("live",) if args.live_preview else ("start", "reopen")):
            if mode == "reopen":
                await stack.restart_orchestrator()
            driver = await asyncio.create_subprocess_exec("node", str(Path(__file__).with_suffix(".mjs")),
                playwright, chrome, stack.orch_url, str(args.out), mode, stack.bridge_url, args.talk,
                "connect" if args.connect else "ready", "synthetic" if args.synthetic else "recording",
                start_new_session=True)
            try:
                code = await asyncio.wait_for(driver.wait(), 150)
            finally:
                if driver.returncode is None:
                    # Only this test driver's private process group, never the user's browser.
                    for stop in (signal.SIGTERM, signal.SIGKILL):
                        with suppress(ProcessLookupError):
                            os.killpg(driver.pid, stop)
                        with suppress(TimeoutError):
                            await asyncio.wait_for(driver.wait(), 4)
                            break
            if code:
                raise SystemExit(1)


if __name__ == "__main__":
    import sys
    if "--bridge-url" in sys.argv:
        serve()
    else:
        asyncio.run(check())
