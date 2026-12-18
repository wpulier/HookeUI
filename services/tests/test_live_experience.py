"""Interaction failures that matter to a person working beside the Assistant."""
import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from orchestrator.voice.hands import Hands, intent_of
from orchestrator.voice.partner_tools import PartnerTools, changes_screen
from tests.test_hands import report


@pytest.mark.parametrize("asked,front,verdict", [
    ("Results", "new", "verified"), ("Results", "old", "failed"), (None, "new", "verified")])
def test_new_tab_receipt_names_the_actual_id(asked, front, verdict):
    screen = report(front=front)
    workspace = screen["items"][0]["view"]["legacy"]["workspace"]
    tabs = [{"id": "old", "title": "Results"}, {"id": "new", "title": "Results 2" if asked else "Tab 2"}]
    workspace.update(tabs=tabs, tabTitle=tabs[int(front == "new")]["title"])
    h = Hands(send=None, observe=lambda: screen)
    intent = intent_of("tabs", {"action": "create", "title": asked})
    result = asyncio.run(h.verify(intent, {"ok": True, "summary": json.dumps({"made": tabs[1]})}))
    assert result["result"] == verdict
    rename = intent_of("tabs", {"action": "rename", "tab": "new", "title": "Results"})
    assert asyncio.run(h.verify(rename, {"ok": True}))["result"] == "failed"


def test_only_visible_operations_request_another_look():
    assert not changes_screen("tabs", {"action": "list"})
    assert not changes_screen("tabs", {"action": "create", "show": False})
    assert not changes_screen("show_measurements", {"show": False})
    assert changes_screen("tabs", {"action": "switch"})
    assert changes_screen("retrieve_page", {"show": True})
    assert not changes_screen("retrieve_page", {"query": "example"})


def test_saved_tab_precedes_the_first_matching_screen_report():
    async def go():
        screen = report(front="main")
        made = {"id": "new", "title": "Results 2"}
        h = Hands(send=None, observe=lambda: screen)
        intent = intent_of("tabs", {"action": "create", "title": "Results"})
        def show():
            screen.update(report(front="new"))
            screen["items"][0]["view"]["legacy"]["workspace"].update(tabs=[made], tabTitle="Results 2")
        asyncio.get_running_loop().call_later(.01, show)
        result = await h.verify(intent, {"ok": True, "summary": json.dumps({"ok": True, "made": made})})
        assert result["result"] == "verified" and result["said"] == "Results 2 is open."
    asyncio.run(go())


def test_duplicate_calls_join_before_dispatch():
    async def go():
        h = Hands(send=None, observe=report)
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        async def effect():
            calls.append(True)
            started.set()
            await release.wait()
            return {"ok": True}
        def call(tab="main"):
            return h.act("tabs", {"action": "switch", "tab": tab}, effect, action_id="one")
        first = asyncio.create_task(call())
        await started.wait()
        second = asyncio.create_task(call())
        await asyncio.sleep(0)
        release.set()
        assert all(x["result"] == "verified" for x in await asyncio.gather(first, second))
        assert (await call("Measurements"))["ok"] is False
        h.conversation = lambda: ("another-thread", 2)
        assert (await call())["ok"] is False
        assert len(calls) == 1
    asyncio.run(go())


@pytest.mark.parametrize("show,gone", [(True, False), (False, False), (True, True)])
def test_pictures_keep_their_requested_destination(show, gone):
    async def go():
        p = object.__new__(PartnerTools)
        p.client, p._task_started, p._photo_targets = object(), {}, {}
        p.brain = NS(registry=NS(tools={"present": True}))
        p.partner = NS(turn=lambda: 1, session=None, spawn=asyncio.create_task)
        top = ["w-first"]
        p.hands = NS(facts=lambda: {"top": top[0], "windows": [top[0]] if gone else ["w-first", "w-second"]})
        requests, done = [], asyncio.Event()
        async def run(name, args, **kw):
            requests.append((name, args))
            top[0] = "w-second"
            return {"ok": True, "resource": {"id": "r1"}, "summary": "kept"}
        async def finish(*a, **kw):
            done.set()
        p.run, p.said_when_landed = run, finish
        p.background("reference_photo", {"subject": "test", "show": show, "beside": True}, 1)
        await asyncio.wait_for(done.wait(), 1)
        if show and not gone:
            assert requests[1][1]["relation"]["reference"]["instanceId"] == "w-first"
        else:
            assert [n for n, _ in requests] == ["reference_photo"]
    asyncio.run(go())


def test_every_registry_entry_has_a_voice_or_user_route(tmp_path):
    from orchestrator.voice.partner_tools import OTHER_ROUTES, THINK_TOOLS
    from tests.test_activity import app
    built, _ = app(tmp_path)
    partner = PartnerTools(built.brain, built.hub, NS(turn=lambda: 1))
    actual = {spec["name"] for spec in partner.think_tools()}
    assert set(THINK_TOOLS) <= actual
    assert set(built.brain.registry.tools) - actual == set(OTHER_ROUTES)
    assert set(OTHER_ROUTES.values()) <= {"new_project", "look_hard", "chat"}


@pytest.mark.parametrize("channel", ["voice", "chat"])
def test_camera_status_distinguishes_stage_connection_and_recency(monkeypatch, channel):
    import time
    from orchestrator import camera_status
    from orchestrator.frames import FrameSource
    from orchestrator.brain.registry import Registry, ToolContext
    from orchestrator.brain.toolbox.resources import add_resource_tools
    source = FrameSource("http://localhost", lambda frame: None)
    doctor = {"live": True, "source": "blackmagic", "report": "private", "first": None}
    legacy = {"source": "playback"}
    row = {"id": "live", "visible": True, "view": {"legacy": legacy}}
    observation = NS(wire=lambda: {"items": [row], "viewport": {"visible": True}})
    screen = NS(observation=lambda client: observation, _current_observation=lambda x: True)
    hub = NS(source=source, screen=screen)
    async def check(s):
        return doctor
    monkeypatch.setattr(camera_status, "checklist", check)
    registry = Registry()
    add_resource_tools(registry, NS(hub=hub, day=None))
    ctx = ToolContext(channel, 1, None, client=object())
    def status():
        text = asyncio.run(registry.tools["camera_status"].handler(ctx, {}))
        assert "private" not in text
        return json.loads(text)
    source.last_frame_at = time.monotonic()
    source.frame_times = [source.last_frame_at - .03, source.last_frame_at]
    assert status()["cameraAvailable"] and not status()["liveOnStage"]
    legacy["source"] = "camera"
    assert status()["liveOnStage"]
    source.last_frame_at -= 5
    assert not status()["liveOnStage"]
    source.last_frame_at = time.monotonic()
    doctor.update(first="moving", live=False)
    assert "frozen" in status()["next"]
    doctor.update(first=None, live=True)
    assert status()["liveOnStage"]
    doctor.update(source="none", live=False)
    assert "No camera" in status()["next"]
    doctor.clear()
    assert not status()["liveOnStage"]


@pytest.mark.parametrize("reason,explicit,retry", [("unreadable", False, True), ("transient", False, True),
                                                   ("transient", True, False), ("policy", False, False)])
def test_read_only_ranked_eligible_pages(monkeypatch, reason, explicit, retry):
    from orchestrator.brain.registry import Registry, ToolContext, ToolFailed
    from orchestrator.brain.toolbox.resources import add_resource_tools
    from research_worker import retrieval, safe_fetch
    registry = Registry()
    add_resource_tools(registry, NS(hub=NS(), day=None))
    pages = ["https://example.org/" + word for word in ("bad", "good")]
    fetched = []
    async def lookup(q):
        assert not explicit
        return [dict(page=url, title=url) for url in pages]
    async def fetch(url):
        fetched.append(url)
        if url == pages[0]:
            raise safe_fetch.FetchRefused("test", transient=reason == "transient", unreadable=reason == "unreadable")
        return "actual page"
    monkeypatch.setattr(retrieval, "lookup", lookup)
    monkeypatch.setattr(safe_fetch, "fetch_text", fetch)
    args = {"url": pages[0]} if explicit else {"query": "test"}
    call = registry.tools["retrieve_page"].handler(ToolContext("chat", 1, None), args)
    if retry:
        text = asyncio.run(call)
        assert pages[1] in text and "actual page" in text and pages[0] not in text
        assert fetched == pages
    else:
        with pytest.raises(ToolFailed):
            asyncio.run(call)
        assert fetched == pages[:1]


def test_relative_size_and_side_use_the_observed_native_window(tmp_path):
    from tests.test_native_window_geometry import layout_world, setup_window, plan, succeeded, expected_rect, close_app
    app, studio, renderer = layout_world(tmp_path, [0, 0, 450, 400])
    async def go():
        _, _, iid, _, resized, _ = await setup_window(app, renderer)
        succeeded(resized)
        for verb, options, expected in [
            ("resize", {"relative": {"width": 2}}, [0, 0, 450, 160]),
            ("move", {"align": "bottom"}, [0, 240, 450, 160]),
        ]:
            renderer.rects[verb] = expected
            runs, _ = await plan(app, [("present", {"do": verb, "instance": {"instanceId": iid}, **options})])
            succeeded(runs[0])
            assert expected_rect(runs[0]) == [expected] and runs[0].outcome["status"] == "confirmed"
            if verb == "resize":
                assert "450 × 160 px" in runs[0].summary and runs[0].resize_note in runs[0].summary
    try:
        asyncio.run(go())
    finally:
        close_app(app)


@pytest.mark.parametrize("depends", [None, [], [1]])
def test_independent_chat_resize_lands_while_the_page_is_still_loading(monkeypatch, depends):
    from orchestrator.brain.actions import ActionRunner
    from orchestrator.brain.registry import ToolContext, parse_actions
    from orchestrator.brain.toolbox.resources import add_resource_tools
    from orchestrator.ticket import issue, using
    from research_worker import safe_fetch
    from tests.test_population import World
    from tests.test_screen import setup
    async def go():
        hub = World()
        hub.broadcast = lambda message: None
        registry, screen, studio = setup(hub)
        studio.items["live"]["rect"] = [0, 0, 1000, 700]
        studio.report()
        add_resource_tools(registry, NS(hub=hub, day=None))
        started, release, resized = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def fetch(url):
            started.set()
            await release.wait()
            return "Source text."
        monkeypatch.setattr(safe_fetch, "fetch_text", fetch)
        original = studio.report
        def report(*a, **kw):
            original(*a, **kw)
            if studio.items["magnifier"]["rect"][2] == 600:
                resized.set()
        studio.report = report
        async def late(*args):
            raise AssertionError("not deferred")
        runner = ActionRunner(registry, hub, lambda: None, late)
        action = {"tool": "present", "args": {"do": "resize", "what": "magnifier", "relative": {"width": 2}}}
        if depends is not None:
            action["after_steps"] = depends
        actions = parse_actions([{"tool": "retrieve_page", "args": {"url": "https://example.org"}}, action])
        with using(issue(hub, "turn")):
            task = asyncio.create_task(runner.run(actions, ToolContext("chat", 1, None)))
            await asyncio.wait_for(started.wait(), 1)
            if depends == []:
                await asyncio.wait_for(resized.wait(), 1)
            else:
                await asyncio.sleep(0)
                assert not studio.applied
            release.set()
            runs = await task
            assert all(r.ok for r in runs), [(r.tool, r.summary) for r in runs]
            assert resized.is_set() and len(studio.applied) == 1
    asyncio.run(go())


def test_repeated_background_call_and_multi_researcher_retry():
    async def go():
        p = object.__new__(PartnerTools)
        p.partner = NS(turn=lambda: 1)
        p._briefs = {}
        p._once, p._background_calls, p.fail_next, p._retired_turn = {}, {}, None, -1
        started = []
        p.background = lambda name, args, n: started.append(name) or {"task": "one"}
        async def act(name, args, *rest):
            started.append(args["brief"])
            await asyncio.sleep(0)
            return {"ok": True, "researcher": args["brief"]}
        p._act = act
        for _ in range(2):
            assert (await p.run("retrieve_page", {"query": "a", "_call_id": "one"}))["task"] == "one"
        assert not (await p.run("retrieve_page", {"query": "b", "_call_id": "one"}))["ok"]
        async def finish(*args, **kwargs):
            return {"ok": True, "result": "verified", "said": "Done.", "summary": "untrusted page text"}
        p._settled = p.said_when_landed = finish
        original = p.run
        p.run = finish
        await p._background("retrieve_page", {"query": "a"}, 1, "one")
        p.run = original
        receipt = await p.run("retrieve_page", {"query": "a", "_call_id": "one"})
        assert receipt["result"] == "verified" and "summary" not in receipt and "started" not in receipt
        def ask(brief, distinct=""):
            return p.run("start_researcher", {"brief": brief, "asked_with": "First and second and third",
                                              "distinct_from": distinct})
        results = await asyncio.gather(ask("first"), ask("second", "first"), ask("second", "first"),
                                       ask("third", "first"), ask("fourth", "first"))
        assert [r.get("researcher") for r in results] == ["first", "second", "second", "third", None]
        assert started == ["retrieve_page", "first", "second", "third"]
    asyncio.run(go())


@pytest.mark.parametrize("single,verified", [(True, True), (True, False), (False, True)])
def test_chat_skips_a_second_model_call_only_for_a_declared_confirmed_effect(single, verified):
    from tests.test_sight import make_brain
    from orchestrator.brain.registry import CURRENT_RUN
    brain, hub, agent = make_brain({
        "intent": "request", "needs_look": False, "single_effect": single,
        "answer": "Moving the window.", "actions": [{"tool": "present", "args": {"do": "move"}}],
    }, {}, vision_delay=5, final_answer="The window moved.")
    async def display(ctx, args):
        if verified:
            CURRENT_RUN.get().outcome = {"status": "confirmed"}
        return "Window moved."
    brain.registry.tools["present"].handler = display
    hub.settings.completion, hub.settings.answer_check = "every-plan", "every-request"
    result = asyncio.run(brain.turn("Move the window."))
    assert (result["calls"] == 1) == (single and verified), result


@pytest.mark.parametrize("tool", ["show_web", "find", "outline_cells"])
def test_delayed_write_yields_to_resize_and_honors_takeover(tool, monkeypatch):
    from orchestrator.brain.effects import visible_write
    monkeypatch.delenv("HOOKE_TOOL_SCHEDULING", raising=False)
    async def go():
        h = Hands(send=None, observe=report)
        started, finish = asyncio.Event(), asyncio.Event()
        writes = []
        async def search():
            started.set()
            await finish.wait()
            async with visible_write() as stale:
                if stale:
                    return {"ok": False, "error": stale}
                writes.append("search")
                return {"ok": True}
        async def resize():
            writes.append("resize")
            return {"ok": True, "_run": NS(outcome={"status": "confirmed"})}
        task = asyncio.create_task(h.act(tool, {}, search))
        await asyncio.wait_for(started.wait(), 1)
        await asyncio.wait_for(h.act("present", {"do": "resize", "what": "magnifier"}, resize), 1)
        h.take_control({"why": "mouse"})
        finish.set()
        await task
        assert writes == ["resize"]
    asyncio.run(go())


def test_think_returns_independent_results_in_declared_order():
    from orchestrator.voice.think import dispatch_batch
    async def go():
        resized = asyncio.Event()
        async def run(name, args):
            assert "independent" not in args
            if name == "retrieve_page":
                await asyncio.wait_for(resized.wait(), 1)
            else:
                resized.set()
            return args["_call_id"]
        assert await dispatch_batch([
            ("retrieve_page", {"query": "example"}, "one"),
            ("present", {"what": "magnifier", "do": "resize", "independent": True}, "two"),
            ("report", {}, "three")], run, lambda _: None) == ["one", "two", None]
    asyncio.run(go())
