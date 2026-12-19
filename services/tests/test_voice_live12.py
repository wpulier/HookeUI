"""Offline Live 1.2 contract. No provider account, private workspace or microphone."""
import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest

from orchestrator.voice import live12
from orchestrator.voice.press_turn import PressTurn
from research_worker.api_usage import VoiceUsage
from tests.test_voice_cap_lifecycle import ledger
from tests.test_voice_route import app_with


class Sideband:
    def __init__(self):
        self.events = asyncio.Queue()
        self.out = []
        self.publish("started", session={"id": "server-owned"})

    def publish(self, kind, **kw):
        self.events.put_nowait(json.dumps(dict(type="session." + kind, event_id=kind, **kw)).encode())

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def recv_bytes(self):
        return await self.events.get()

    async def send_raw(self, data):
        self.out.append(json.loads(data))
        if self.out[-1]["type"] == "session.close":
            self.publish("closed", usage={"seconds": 21})


def make_sdk():
    socket = Sideband()
    create = AsyncMock(return_value=NS(session=NS(id="server-owned"), transport=NS(sdp="answer")))
    return NS(live=NS(create=create, sideband=NS(connect=Mock(return_value=socket)),
                      sessions=NS(hangup=AsyncMock())), close=AsyncMock()), socket


def test_bound_webrtc_does_not_send_a_recap_or_expose_server_controls(monkeypatch):
    import openai
    sdk, socket = make_sdk()
    monkeypatch.setattr(openai, "AsyncOpenAI", lambda **kw: sdk)
    client, logs = app_with(monkeypatch)
    url = "/ws/voice?model=gpt-live-1.2&rate=24000&link=webrtc&talk=press"
    with client.websocket_connect(url, headers={"origin": "http://127.0.0.1:8770"}) as ws:
        ws.send_json({"type": "offer", "sdp": "v=0", "sessionId": "untrusted"})
        answer, model, ready = (ws.receive_json() for _ in range(3))
        assert answer["data"] == {"sdp": "answer"}
        assert model["data"]["talk"] == "press"
        assert ready["kind"] == "ready" and "server-owned" not in str(ready)
        sdk.live.sideband.connect.assert_called_once_with(session_id="server-owned")
        config = sdk.live.create.await_args.kwargs["session"]
        assert config["client"]["data_channel"] == dict(allowed_client_events=[], allowed_server_events=[])
        assert config["store"] is False and config["model"] == live12.MODEL
        assert "leaf" not in str(config)
    assert socket.out[-1]["type"] == "session.close"
    assert not sdk.live.sessions.hangup.called


class Recorder:
    def __init__(self, preview):
        self.preview = preview
        self.finish = AsyncMock(return_value="Actually the other one")
        self.cancel = Mock()

    def push(self, data):
        self.preview("Outline it")


def session(mode="press"):
    sdk, socket = make_sdk()
    hub = NS(latest_info=NS(boot="A"), screen=NS(pin=Mock(return_value="display")))
    brain = NS(agent=NS(log=Mock()), board=NS(when_asked=Mock(return_value="selection")),
               conversation=NS(was_heard=Mock(), here=lambda: "project"), hub=hub, turn=AsyncMock())
    hub.scene = NS(objects={})
    brain.turn.return_value = dict(answer="Two requests queued.", actions=[], objectIds=[], model="fixture")
    lines = NS(_file_turn=Mock())
    s = live12.Live12Session(NS(model=live12.MODEL), hub, brain, lines, "client", Mock(), mode,
                             sdk=sdk, recorder=Recorder)
    s.ready = True
    s.connection = socket
    return s, socket


def delegation(n="task"):
    return dict(type="session.delegation.created", event_id=n, offset_ms=1010, delegation=dict(id=n, target="client"))


def ticket(monkeypatch):
    frame = NS(id=19, boot="A")
    t = Mock(asked="project")
    t.store.get.return_value = t.held.return_value = frame
    t.admission.request_id = "unique"
    t.superseded.return_value = None
    monkeypatch.setattr(live12, "issue", lambda *a, **kw: t)
    return t


async def drained(s):
    while s.tasks:
        await asyncio.gather(*tuple(s.tasks))


def test_second_press_is_only_admission_and_holds_original_frame(monkeypatch):
    async def run():
        s, socket = session()
        t = ticket(monkeypatch)
        s.sharing = True
        await s.command(dict(type="talk", n=1, down=True, frame=19, point=[.1,.4]))
        await s.send_audio(b"audio")
        recorder = s.recording
        await s.handle(delegation())
        await s.handle(dict(type="session.output_transcript.delta", event_id="speaker", delta="wrong"))
        assert not await s.inject("late researcher", respond=True)
        assert not socket.out and not recorder.finish.called
        assert not s.brain.turn.called and not s.brain.conversation.was_heard.called
        s.hub.latest_info = NS(id=300, boot="A")
        for _ in range(2):
            await s.command(dict(type="talk", n=1, down=False))
        await drained(s)
        recorder.finish.assert_awaited_once()
        s.brain.turn.assert_awaited_once()
        call = s.brain.turn.await_args.kwargs
        assert call["frame_id"] == 19 and call["when_asked"] == "selection"
        assert call["request_snapshot"] == "display" and call["request_ticket"] is t
        assert call["said"] == "Actually the other one"
        assert "(0.1, 0.4)" in s.brain.turn.await_args.args[0]
        assert socket.out[-1]["type"] == "session.commentary.append"
        t.seal.assert_called()
    asyncio.run(run())


@pytest.mark.parametrize("reason", ["cancel", "switch", "stop", "changed", "missing"])
def test_expired_or_discarded_image_never_runs_on_a_newer_frame(monkeypatch, reason):
    async def run():
        s, _ = session()
        t = ticket(monkeypatch)
        if reason == "missing":
            t.store.get.return_value = None
        s.sharing = True
        await s.command(dict(type="talk", down=True, frame=19, n=1))
        if reason == "cancel":
            await s.command(dict(type="talk", cancel=True, n=1))
        elif reason == "switch":
            s.invalidate()
        elif reason == "stop":
            await s.command(dict(type="live-share", enabled=False))
        elif reason == "changed":
            s.hub.latest_info = NS(boot="B")
        await s.command(dict(type="talk", down=False, n=1))
        await drained(s)
        s.brain.turn.assert_not_called()
        t.seal.assert_called()
    asyncio.run(run())


def test_hands_free_duplicate_delegation_and_event_replay(monkeypatch):
    async def run():
        s, socket = session("open")
        ticket(monkeypatch)
        s.sharing = True
        await s.command(dict(type="live-anchor", frame=19))
        for _ in range(2):
            await s.handle(dict(type="session.input_transcript.delta", event_id="word",
                                delta="Outline it", start_ms=700, end_ms=1000))
            await s.handle(delegation())
        await drained(s)
        assert socket.out[0]["content"] == "" and socket.out[0]["delegation_id"] == "task"
        await s.handle(delegation("another"))
        await drained(s)
        s.brain.turn.assert_awaited_once()
        assert s.brain.turn.await_args.kwargs["said"] == "Outline it"
    asyncio.run(run())


def test_transcription_matches_committed_id_and_does_not_commit_during_pause():
    async def run():
        out = []
        class Socket:
            async def __aenter__(self):
                return self
            async def __aexit__(self,*args):
                pass
            async def send(self, data):
                out.append(json.loads(data)["type"])
            async def __aiter__(self):
                while "input_audio_buffer.commit" not in out:
                    await asyncio.sleep(.001)
                for identity in ("wrong", "right"):
                    yield json.dumps(dict(type="conversation.item.input_audio_transcription.completed",
                                          item_id=identity, transcript=identity))
                yield json.dumps(dict(type="input_audio_buffer.committed", item_id="right"))
        r = PressTurn(Mock(), connect=Socket)
        r.push(bytes(2048))
        await asyncio.sleep(.02)
        assert "input_audio_buffer.commit" not in out
        assert await r.finish() == "right"
        assert out.count("input_audio_buffer.commit") == 1
    asyncio.run(run())


def test_mixed_rate_with_initialization_credit_and_cumulative_updates(ledger):
    now = [0]
    meter = VoiceUsage(live12.MODEL, clock=lambda: now[0])
    meter.initializing = True
    assert ledger.month()["inFlightUsd"] >= .14
    now[0] = 10
    meter.sharing(True)
    meter.sharing(True)
    now[0] = 40
    meter.sharing(False)
    now[0] = 60
    meter.update(60)
    meter.update(60)
    meter.update(25)
    meter.finish()
    assert ledger.month()["estimatedUsd"] == pytest.approx(.06)
    assert ledger.month()["inFlightUsd"] == 0


def test_sharing_requires_flow_and_never_upgrades_private_speech():
    async def run():
        s, socket = session("open")
        await s.handle(dict(type="session.input_transcript.delta", event_id="earlier",
                            delta="Install it", start_ms=700, end_ms=1000))
        await s.command(dict(type="live-share", enabled=True, request=1))
        assert not s.sharing and not socket.out
        await s.command(dict(type="live-share", enabled=False, request=1))
        await s.command(dict(type="live-share", enabled=True, request=3))
        await s.command(dict(type="live-share", enabled=True, request=1, flowing=True))
        assert not s.sharing
        await s.command(dict(type="live-share", enabled=True, request=3, flowing=True))
        assert s.sharing and not s.words and s.end_ms is None
        await s.handle(delegation())
        await drained(s)
        s.brain.turn.assert_not_called()
    asyncio.run(run())


def test_quick_hands_free_followup_is_a_new_request_even_without_a_pause(monkeypatch):
    async def run():
        s, _ = session("open")
        s.brain.conversation.add_once = Mock()
        s.sharing = True
        t = ticket(monkeypatch)
        await s.command(dict(type="live-anchor", frame=19))
        await s.handle(dict(type="session.input_transcript.delta", event_id="question",
                            delta="What is a diatom?", start_ms=100, end_ms=560))
        for i in range(2):
            await s.handle(dict(type="session.output_transcript.delta", event_id=f"reply{i}",
                                delta="A" if not i else " microalga.", start_ms=600+i*80, end_ms=680+i*80))
        s.brain.conversation.add_once.assert_called_once_with("user", "voice", "What is a diatom?")
        # A quick correction without a new acoustic onset must not act on the previous view.
        await s.handle(dict(type="session.input_transcript.delta", event_id="followup",
                            delta="Outline the other one", start_ms=820, end_ms=1000))
        t.seal.assert_called_once()
        assert s.words == "Outline the other one" and s.anchor is None
        await s.handle(delegation())
        await drained(s)
        s.brain.turn.assert_not_called()
        s.brain.conversation.was_heard.assert_called_once_with("Outline the other one")
        kinds = []
        while not s.queue.empty():
            kinds.append(s.queue.get_nowait().kind)
        assert kinds.count("live_input_closed") == kinds.count("live_submitted") == 1
    asyncio.run(run())


def test_typed_answer_during_manual_speech_is_silent_and_bound_to_grant(monkeypatch):
    async def run():
        s, socket = session()
        ticket(monkeypatch)
        s.sharing = True
        s.share_request = 3
        await s.command(dict(type="talk", n=1, down=True, frame=19))
        s.chat_update("Tab created")
        await drained(s)
        assert not socket.out
        await s.command(dict(type="talk", n=1, cancel=True))
        await drained(s)
        assert len(socket.out) == 1 and socket.out[0]["type"] == "session.thinking.append"
        assert "Tab created" in socket.out[0]["content"]
        await s.command(dict(type="talk", n=2, down=True, frame=19))
        s.chat_update("Private result")
        await s.command(dict(type="live-share", enabled=False, request=3))
        await drained(s)
        assert "Private result" not in str(socket.out)
        s.brain.turn.assert_not_called()
    asyncio.run(run())


def test_video_denial_and_recording_failure_only_address_their_own_request():
    async def run():
        s, _ = session()
        await s.command(dict(type="talk", n=2, down=True))
        await s.command(dict(type="live-share", enabled=True, request=7))
        refusal = s.queue.get_nowait()
        assert refusal.data["deniedShare"] == 7 and "discardTurn" not in refusal.data
        assert s.recording
        s.recording.push = Mock(side_effect=ValueError)
        await s.send_audio(b"1234")
        assert s.queue.get_nowait().data["discardTurn"] == 2
        assert not s.recording
    asyncio.run(run())


@pytest.mark.parametrize("code", ["immutable_field_update", None, "private-code"])
def test_rejected_command_does_not_disconnect_or_replay_in_the_voice_route(monkeypatch, code):
    import openai
    sdk, socket = make_sdk()
    monkeypatch.setattr(openai, "AsyncOpenAI", lambda **kw: sdk)
    conversation = Mock()
    client, logs = app_with(monkeypatch, conversation=conversation)
    error = {"code": code, "message": "private-message"}
    if code:
        error["client_event_id"] = "private-id"
    for _ in range(2):
        socket.events.put_nowait(json.dumps(dict(type="error", event_id="retry", error=error)).encode())
    socket.publish("output_transcript.delta", start_ms=0, end_ms=230, delta="Still here")
    url = "/ws/voice?model=gpt-live-1.2&rate=24000&link=webrtc&talk=open"
    with client.websocket_connect(url, headers={"origin": "http://127.0.0.1:8770"}) as ws:
        ws.send_json({"type": "offer", "sdp": "v=0"})
        answer, model, ready, warning, reply = (ws.receive_json() for _ in range(5))
        assert ready["kind"] == "ready"
        assert warning["kind"] == "live_status"
        assert reply["kind"] == "output_transcript" and reply["text"] == "Still here"
        assert "private-" not in str((warning, logs))
    conversation.add.assert_called_once()
    assert conversation.add.call_args.args == ("assistant", "voice", "Still here")
    assert [event["type"] for event in socket.out] == ["session.close"]
    sdk.live.sessions.hangup.assert_not_called()


@pytest.mark.parametrize("code,stage", [
    ("invalid_api_key", "provider-access"), ("insufficient_quota", "provider-credit"),
    ("rate_limit_exceeded", "provider-rate-limit"), ("private-code", "live-start"),
])
def test_terminal_refusal_reports_one_safe_reason_and_drains_final_usage(code, stage):
    async def run():
        s, socket = session("open")
        s.ready = stage != "live-start"
        socket.events.get_nowait()  # no startup acknowledgement for a refused call
        socket.publish("error", error={"code": code, "message": "private-message"})
        socket.publish("output_transcript.delta", start_ms=0, end_ms=5, delta="private-output")
        socket.publish("closed", reason="connection_lost", usage={"seconds": 3})
        await asyncio.wait_for(s._receive(), 1)
        events = [event async for event in s.events()]
        assert [e.kind for e in events] == ["error", "closed"]
        assert events[0].data["stage"] == stage
        assert "private-" not in str((events, s.noted.mock_calls))
        assert s.final.is_set() and s.usage_seconds == 3
        assert not s.brain.turn.called
    asyncio.run(run())


@pytest.mark.parametrize("reason,stage", [
    ("expired", "live-expired"), ("content", "live-content"),
    ("connection_lost", "live-transport"), ("remote_hangup", "live-ended"),
])
def test_provider_close_has_a_reason_after_usage(reason, stage):
    async def run():
        s, socket = session("open")
        socket.publish("closed", reason=reason, usage={"seconds": 4})
        await asyncio.wait_for(s._receive(), 1)
        usage, error, closed = [e async for e in s.events()]
        assert usage.data == {"seconds": 4} and error.data["stage"] == stage
        assert closed.kind == "closed" and s.termination == "confirmed"
    asyncio.run(run())


@pytest.mark.parametrize("failure,stage", [
    (TimeoutError("private"), "live-timeout"), (ConnectionError("private"), "live-transport"),
    (b"private", "live-protocol"),
])
def test_lost_sideband_is_distinct_from_bad_data_and_user_stop(failure, stage):
    async def run(stopped):
        s, socket = session("open")
        s.closed = stopped
        socket.recv_bytes = AsyncMock(side_effect=[failure])
        await asyncio.wait_for(s._receive(), 1)
        events = [e async for e in s.events()]
        assert [e.kind for e in events] == (["closed"] if stopped else ["error", "closed"])
        if not stopped:
            assert events[0].data["stage"] == stage
        assert "private" not in str((events, s.noted.mock_calls))
        assert not s.final.is_set()
    asyncio.run(run(False))
    asyncio.run(run(True))


@pytest.mark.parametrize("status,code,reason", [
    (401, None, "access"), (429, "insufficient_quota", "credit"), (429, None, "rate limited"),
    (500, "private-code", "GPT Realtime 2.1"),
])
def test_live_start_failure_gives_action_without_exposing_provider_details(monkeypatch, status, code, reason):
    import openai
    sdk, socket = make_sdk()
    error = RuntimeError("private-text")
    error.status_code, error.code = status, code
    sdk.live.create.side_effect = error
    monkeypatch.setattr(openai, "AsyncOpenAI", lambda **kw: sdk)
    client, logs = app_with(monkeypatch)
    url = "/ws/voice?model=gpt-live-1.2&rate=24000&link=webrtc&talk=open"
    with client.websocket_connect(url, headers={"origin": "http://127.0.0.1:8770"}) as ws:
        ws.send_json({"type": "offer", "sdp": "v=0"})
        failure = ws.receive_json()
        assert failure["kind"] == "error" and reason in failure["data"]["message"]
        assert "private-" not in str((failure, logs))
    sdk.live.create.assert_awaited_once()
    assert not socket.out


def test_shared_live_turn_reports_tracker_at_anchor_without_exposing_private_stage(monkeypatch):
    async def run():
        s, _ = session()
        ticket(monkeypatch)
        s.hub.settings = NS(track="objects")
        s.hub.follower = NS(followed={})
        s.hub.gpu_follow = NS(ready=True, hung="", resident={"edgetam-video": {}})
        s.sharing = True
        await s.command(dict(type="talk", n=1, down=True, frame=19))
        s.hub.follower.followed["o7"] = {}
        await s.command(dict(type="talk", n=1, down=False))
        await drained(s)
        prompt = s.brain.turn.await_args.args[0]
        assert "EdgeTAM video is loaded" in prompt and "0 active" in prompt
        assert "EdgeTAM" not in s.brain.turn.await_args.kwargs["said"]
        await s.close()
    asyncio.run(run())
