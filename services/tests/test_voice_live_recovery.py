"""Provider wire fixtures exercise turn ownership and recovery without opening a device or a paid session."""
import asyncio
import base64
import json

import pytest

from orchestrator.voice.base import ToolSpec, VoiceConfig
from orchestrator.voice.google_interactions import DUPLEX, GoogleSession, audio16, tokens
from orchestrator.voice.openai_realtime import RealtimeSession, usage_usd


class Socket:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


@pytest.mark.parametrize('talk', ['hold', 'open'])
def test_transcripts_belong_to_the_source_audio_item_not_the_current_turn(talk):
    async def go():
        voice = RealtimeSession(VoiceConfig('gpt-realtime-2.1'), talk=talk)
        events = []
        voice.on(events.append)
        for n, name in enumerate(('one', 'two'), 1):
            if talk == 'open':
                await voice._handle(dict(type='input_audio_buffer.speech_started', item_id=name))
            else:
                voice.n = n
                voice._commits.append(n)
                await voice._handle(dict(type='input_audio_buffer.committed', item_id=name))
        for name in ('two', 'one'):
            await voice._handle(dict(type='conversation.item.input_audio_transcription.completed',
                                     item_id=name, transcript=name))
        assert voice._heard == {1:'one', 2:'two'}
        assert [e.data['n'] for e in events if e.kind == 'input_transcript'] == [2, 1]
    asyncio.run(go())


def test_old_audio_and_late_tool_cannot_take_over_a_new_response():
    async def go():
        voice = RealtimeSession(VoiceConfig('gpt-realtime-2.1'), talk='open')
        events = []
        voice.on(events.append)
        await voice._handle(dict(type='output_audio_buffer.started', response_id='old'))
        await voice._handle(dict(type='input_audio_buffer.speech_started', item_id='new'))
        assert [e.kind for e in events].count('interrupted') == 1
        await voice._handle(dict(type='output_audio_buffer.started', response_id='new'))
        await voice._handle(dict(type='output_audio_buffer.cleared', response_id='old'))
        await voice._handle(dict(type='response.function_call_arguments.done', response_id='old', call_id='late',
                                 name='start_researcher', arguments='{}'))
        assert voice.phase() == 'speaking'
        assert not voice._calls
    asyncio.run(go())


def test_google_holds_keep_muted_audio_private_and_duplex_requires_continuous_mode():
    async def go():
        assert len(audio16(bytes(1920), 24000)) == 1280
        muted = GoogleSession(VoiceConfig('gemini-live-1'), muted=True,
                              frame=lambda: pytest.fail('muted reconnect must keep the Stage private'))
        muted.ws = Socket()
        await muted.send_audio(bytes(1920))
        feed = asyncio.create_task(muted._feed())
        await asyncio.sleep(0)
        muted.closed = True
        await feed
        assert not muted.ws.sent
        duplex = GoogleSession(VoiceConfig(DUPLEX), talk='hold')
        assert duplex.talk == 'open' and 'vad_mode' not in duplex.setup()['generation_config']['audio_config']
        voice = GoogleSession(VoiceConfig('gemini-live-1'), talk='hold')
        assert voice.setup()['generation_config']['audio_config']['vad_mode'] == 'manual'
        voice.ws = Socket()
        await voice.send_audio(b'00')
        await voice.talk_down(1)
        await voice.send_audio(b'12')
        await voice.talk_up(1)
        assert [m['event_type'] for m in voice.ws.sent] == [
            'input.audio.activity_start', 'input.audio.append', 'input.audio.activity_end']
        assert base64.b64decode(voice.ws.sent[1]['data']) == b'12'
    asyncio.run(go())


def test_google_barge_in_drops_late_audio_and_repeated_call_ids_run_once():
    async def go():
        starts = []
        async def start(args):
            starts.append(args)
            return {'ok':True, 'rid':'r1'}
        config = VoiceConfig('gemini-live-1', tools=[ToolSpec('start_researcher', '', {}, start)])
        voice = GoogleSession(config)
        voice.ws = Socket()
        events = []
        voice.on(events.append)
        def event(kind, **fields):
            voice._handle_google(dict(event_type=kind, **fields))
        event('output.audio.append', stream_id='s1', data='AAA=')
        event('output.interrupted')
        event('output.audio.append', stream_id='s1', data='AAA=')
        event('output.transcript.start', transcript_id='one', source='user')
        event('output.transcript.delta', transcript_id='one', transcription_type='interim', text='Ignore')
        event('output.transcript.delta', transcript_id='one', transcription_type='final', text='My question')
        event('output.transcript.stop', transcript_id='one')
        event('function_call', stream_id='s1', name='start_researcher', arguments={'brief':'Stale'}, call_id='old')
        for _ in range(2):
            event('function_call', name='start_researcher', arguments={'brief':'My question'}, call_id='q1')
        await asyncio.gather(*voice._calls.values())
        assert [e.text for e in events if e.kind == 'input_transcript'] == ['My question']
        assert [e.kind for e in events].count('audio') == 1
        assert len(starts) == 1 and voice.ws.sent[0]['call_id'] == 'q1'
        assert voice.ws.sent[0]['result']['rid'] == 'r1'
    asyncio.run(go())


def test_google_usage_counts_image_audio_text_and_reasoning():
    usage = tokens({'input_tokens_by_modality':[{'modality':'audio','tokens':50},{'modality':'video','tokens':100}],
                    'output_tokens_by_modality':[{'modality':'audio','tokens':40}], 'total_thought_tokens':10})
    assert usage_usd(usage, 'gemini-live-1') == pytest.approx((150+100+480+45)/1e6)
    assert usage_usd(usage, 'gpt-realtime-2.1-mini') == pytest.approx((500+80+800+24)/1e6)


@pytest.mark.parametrize('verdict', ['unchecked', 'accepted', 'rejected'])
def test_auto_falls_back_only_on_rejection_and_preserves_overrides(monkeypatch, verdict):
    from types import SimpleNamespace as NS
    from orchestrator import key_tests
    from orchestrator.app import App
    from orchestrator.options import Settings
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test')
    monkeypatch.setenv('OPENAI_API_KEY', 'test')
    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    monkeypatch.setenv('MICROMIND_SETTINGS', '{"fast":"claude-opus-5-5-fast"}')
    monkeypatch.setattr(key_tests, 'check', lambda *a: NS(state=verdict))
    prefs = {'defaults':{'vision':{}}}
    settings = Settings()
    app = NS(day=NS(sid='one', local_only=False, prefs=prefs), key_admin=NS(checked={}),
             hub=NS(settings=settings), agent=NS(log=lambda row: None), publish_settings=lambda: None)
    changed = asyncio.run(App.prepare_auto_voice(app))
    assert changed == ({'think':'gpt-6.1-sol', 'research':'gpt-6.1-sol'} if verdict == 'rejected' else {})
    assert settings.fast == Settings().fast and settings.vision == Settings().vision
    assert prefs == {'defaults':{'vision':{}}}


def test_google_status_is_not_a_user_turn_and_cannot_authorize_work():
    async def go():
        async def start(args):
            pytest.fail('an update cannot authorize a tool call')
        for model in ('gemini-live-1', DUPLEX):
            config = VoiceConfig(model, tools=[ToolSpec('start_researcher', '', {}, start)])
            voice = GoogleSession(config)
            voice.ws = Socket()
            voice.n = 2
            voice._last_user_at = 0
            for _ in range(2):
                await voice.proactive('Researcher finished', event='researcher-done', ref='r1')
            if model == DUPLEX:
                assert not voice.ws.sent and len(voice._notices) == 1
                continue
            assert [entry['event_type'] for entry in voice.ws.sent] == ['input']
            voice._handle_google(dict(event_type='function_call', name='start_researcher', call_id='q'))
            await asyncio.gather(*voice._calls.values())
            assert voice.ws.sent[-1]['is_error'] is True and not voice._calls
    asyncio.run(go())


@pytest.mark.parametrize("order", ["user-first", "interrupt-first", "result-before-transcript"])
def test_gemini_slow_look_cannot_answer_or_consume_activity_from_an_interrupting_zoom(order):
    async def go():
        began = asyncio.Event()
        release = asyncio.Event()
        async def look(args):
            began.set()
            await release.wait()
            return {"ok": True, "summary": "earlier explanation"}
        zooms = []
        async def zoom(args):
            zooms.append(args["center"])
            return {"ok": True, "result": "verified"}
        voice = GoogleSession(VoiceConfig("gemini-live-1", tools=[
            ToolSpec("look_hard", "", {}, look), ToolSpec("zoom", "", {}, zoom)]))
        voice.ws = Socket()
        assert "center=true" in voice.setup()["system_instruction"]
        voice.n = 1
        voice._handle_google(dict(event_type="output.audio.append", stream_id="old", data="AAA="))
        voice._handle_google(dict(event_type="function_call", name="look_hard", call_id="a"))
        await asyncio.wait_for(began.wait(), 2)
        speech = dict(event_type="output.transcript.start", source="user", transcript_id="two")
        if order == "user-first":
            voice._handle_google(speech)
        voice._handle_google(dict(event_type="output.interrupted"))
        if order == "interrupt-first":
            voice._handle_google(speech)
        await voice.inject("New activity")
        release.set()
        await asyncio.gather(*voice._calls.values())
        first = voice.ws.sent[-1]
        assert first["call_id"] == "a" and first["result"]["superseded"]
        assert "earlier explanation" not in str(first) and "New activity" not in str(first)
        if order == "result-before-transcript":
            voice._handle_google(speech)
        voice._handle_google(dict(event_type="function_call", name="zoom", call_id="b", arguments={"center": True}))
        await asyncio.gather(*voice._calls.values())
        second = voice.ws.sent[-1]
        assert zooms == [True] and second["call_id"] == "b"
        assert second["result"]["result"] == "verified" and second["result"]["recentActivity"] == ["New activity"]
    asyncio.run(go())


def test_gemini_start_and_spoken_finding_have_separate_receipts_and_never_tag_a_new_turn():
    from orchestrator.prompts import LEAD_IN, partner_prompt

    async def go():
        session = GoogleSession(VoiceConfig('gemini-live-1', system_prompt=partner_prompt('direct')))
        session.ws = Socket()
        session.n = 2
        session._last_user_at = 0
        records = []
        session.noted = records.append
        assert LEAD_IN in session.config.system_prompt
        assert LEAD_IN not in session.setup()['system_instruction']
        async def point():
            return {"resolved": [{"target": "researcher:r1", "ok": True}]}

        await session.proactive('finished', event='researcher-done', ref='r1', before=point, mark='researcher:r1')
        assert not [r for r in records if r['kind'] == 'partner-response']
        session._handle_google(dict(event_type='output.audio.append', stream_id='finding', data='AAA='))
        session._handle_google(dict(event_type='interaction.status_update', status='idle'))
        start, end = [r for r in records if r['kind'] in {'partner-proactive', 'partner-response'}]
        assert start['markTarget'] == 'researcher:r1'
        assert start['ref'] == 'r1' and end['events'] == [start['eventId']]
        assert end['responseId'] == 'finding' and end['firstAudioT'] <= end['audioEndT']
        session._last_announcement = session._last_audio_at = 0
        await session.proactive('next', event='researcher-done', ref='r2', before=point, mark='researcher:r2')
        assert 'markTarget' not in [r for r in records if r['kind'] == 'partner-proactive'][-1]
        session._handle_google(dict(event_type='output.transcript.start', source='user', transcript_id='t'))
        session._handle_google(dict(event_type='output.audio.append', stream_id='answer', data='AAA='))
        session._handle_google(dict(event_type='interaction.status_update', status='idle'))
        assert [r for r in records if r['kind'] == 'partner-response'] == [end]
    asyncio.run(go())


def test_gemini_does_not_announce_over_speech_that_began_while_studio_was_pointing():
    async def go():
        session = GoogleSession(VoiceConfig("gemini-live-1"))
        session.ws = Socket()
        session.n = 1
        session._last_user_at = 0
        records = []
        session.noted = records.append
        received = asyncio.Event()

        async def point():
            session._handle_google(dict(event_type="output.transcript.start", source="user", transcript_id="new"))
            received.set()
            return {"resolved": [{"target": "researcher:r1", "ok": True}]}

        pending = asyncio.create_task(session.proactive("finished", event="researcher-done", ref="r1",
                                                        before=point, mark="researcher:r1"))
        await asyncio.wait_for(received.wait(), 1)
        assert session.n == 2 and not session.ws.sent
        assert not any(r["kind"] == "partner-proactive" for r in records)
        session.closed = True
        await pending
        assert not session.ws.sent

    asyncio.run(go())


def test_gemini_live_uses_short_interruptible_turns_without_narration_or_duplex_overrides():
    def generation(model="gemini-live-1", talk="open", **settings):
        return GoogleSession(VoiceConfig(model, **settings), talk=talk).setup()["generation_config"]

    live = generation()
    assert live["thinking_level"] == "minimal"
    assert "activity_handling" not in live["audio_config"]  # rejected by Live Interactions
    assert live["audio_config"]["prefix_padding_ms"] == 300
    assert live["audio_config"]["silence_duration_ms"] == 360
    assert generation(silence_ms=600)["audio_config"]["silence_duration_ms"] == 600
    assert generation(extra={"thinking_level": "low"})["thinking_level"] == "low"
    assert "activity_handling" not in generation(talk="hold")["audio_config"]
    assert "thinking_level" not in generation(DUPLEX)
    assert "silence_duration_ms" not in generation(DUPLEX)["audio_config"]


def test_google_research_retry_has_a_protocol_reply_but_no_second_announcement():
    async def go():
        async def start(args):
            return {"result": "running", "researcher": "r1", "number": 1,
                    "ok": True, "said": "Researcher 1 is working.", "detail": "unused progress"}

        session = GoogleSession(VoiceConfig("gemini-live-1", tools=[ToolSpec("start_researcher", "", {}, start)]))
        session.ws = Socket()
        events = []
        session.on(events.append)

        def event(kind, **fields):
            session._handle_google(dict(event_type=kind, **fields))

        event("output.transcript.start", transcript_id="t1", source="user")
        event("output.transcript.stop", transcript_id="t1")
        for i in range(2):
            event("function_call", call_id=f"c{i}", name="start_researcher", arguments={})
            await asyncio.gather(*session._calls.values())
            event("output.audio.append", stream_id=f"s{i}", data="AAA=")
            event("output.transcript.start", transcript_id=f"a{i}", stream_id=f"s{i}", source="model")
            event("output.transcript.delta", transcript_id=f"a{i}", text="Working")
            event("output.transcript.stop", transcript_id=f"a{i}")
        assert [f["call_id"] for f in session.ws.sent] == ["c0", "c1"]
        assert "detail" not in session.ws.sent[0]["result"]
        assert session.ws.sent[1]["result"]["duplicate"] is True
        assert [e.kind for e in events].count("audio") == 1
        assert [e.text for e in events if e.kind == "output_transcript"] == ["Working"]
        event("output.transcript.start", transcript_id="t2", source="user")
        event("output.audio.append", stream_id="new", data="AAA=")
        assert [e.kind for e in events].count("audio") == 2

    asyncio.run(go())


def test_google_research_retry_before_audio_keeps_the_first_reply_and_the_later_finding():
    async def go():
        async def start(args):
            return {"ok": True, "result": "running", "researcher": "r1", "said": "Working."}

        session = GoogleSession(VoiceConfig("gemini-live-1", tools=[ToolSpec("start_researcher", "", {}, start)]))
        session.ws = Socket()
        session.n = 1
        events = []
        session.on(events.append)

        def event(kind, **fields):
            session._handle_google(dict(event_type=kind, **fields))

        for i in range(2):
            event("function_call", call_id=f"c{i}", name="start_researcher")
        await asyncio.gather(*session._calls.values())
        event("output.audio.append", stream_id="start", data="AAA=")
        event("function_call", call_id="c2", name="start_researcher")
        await asyncio.gather(*session._calls.values())
        event("output.audio.append", stream_id="start", data="AAA=")
        event("output.audio.append", stream_id="repeat", data="AAA=")
        assert [e.kind for e in events].count("audio") == 2
        event("interaction.status_update", status="idle")
        session._last_user_at = session._last_audio_at = 0
        await session.proactive("Finished", event="researcher-done", ref="r1")
        event("output.audio.append", stream_id="finding", data="AAA=")
        assert [e.kind for e in events].count("audio") == 3
    asyncio.run(go())
