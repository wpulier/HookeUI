# Live interaction and research audit

18 December 2026 · HookeUI · Development source `7f8f6135` plus the local interaction changes

The revised flow started bounded research and recovered the researcher after reopening. These trials used scripted speech and a simulated camera. The local acoustic check and the provider runs below cover separate parts of the experience. A room test with a microscope and repeatable provider latency remain open.

## Earlier integration run · 02:25

The full `make check` run finished on 18 December 2026 at 02:25 local time.
Python reported 14,946 passed and 863 skipped. Studio passed TypeScript and 4,044 tests in 308 files.
The native Mac checks passed. A single simulated camera run passed **40 of 40 scenarios and 394 of 394
individual checks** in 678 seconds. Teardown passed. The leaf recording came through the camera bridge.
This run used five Python workers, isolated test storage, ports 24765 and 24770 and the original test limits.
`make capability-check` passed for the 12 installed entries. Thirteen optional entries were absent.
The Python run reported five warnings, including two unawaited embedding coroutines. A separate check of
the action panel and taught-label tests passed 44/44 without reproducing them. The source audit does
not establish the cause of those warnings.

| Camera workload | Click p95 | Preview | Delay p95 |
| --- | --- | --- | --- |
| Cold load, 12 ordinary clicks during 11 s of SAM 2.1 Tiny startup | 40 ms | 30.1 fps | 17 ms |
| External load plus model work, 12 clicks | 69 ms | 29.0 fps | 49 ms |
| Maintenance, 28 clicks across six windows | 111 ms | 29.8 fps minimum | 19 ms maximum |
| Cellpose-SAM, 12 clicks entirely inside the same active request | 106 ms | Tracking continued | — |
| Separate live-under-load scenario | — | 26.9 fps | 75 ms |

The cold model answered the initiating click after loading. The 40 ms value describes the other
clicks during that wait. Micro-sam was unavailable. The maintenance check actually promoted a compatible
update, rejected a broken one, kept the pinned work available and undid the promotion. Its disk reserve
remained active. The recording click took 58 ms. Click p95 was 160 ms during identity measurement,
76 ms while following and 129 ms during media work.

Changes that protect the live path include a squared-distance vote on every frame, interactive
scheduling for foreground work on macOS and bounded Metal submission on the Cellpose worker. The
worker yields to marked clicks at encoder boundaries, with one 300 ms budget per tile. The follower
waits up to 80 ms. The previous scheduling modes remain available. A prior pass with simultaneous
simulations passed 37 scenarios. Its recording click took 334 ms, including 328 ms in the EdgeTAM
attempt. Its cold preview dropped to 12.9 fps under contention. Its maintenance fixture correctly
declined to build with only 2.7 GB free. Keep other GPU benchmarks separate when comparing runs.

A failure in the Project publication test exposed a separate race. Success was visible 55 ms before
the preceding operation's final record was replaced. A subsequent copy correctly refused the
change. The operation now exposes the same in-progress state to reads and retries until its final
write completes. Failed persistence records an interruption and preserves the request key. The copy
still checks membership, byte counts and hashes. Tests hold a write open across a read, retry and
cancel and exercise a failed final write and restart.

## Live voice follow-up · 18 December

The two-second research goal refers to creation in the app. For this review we also measured
the tool receipt after the request was saved and the worker's acknowledgment of dispatch.
All three use the end of the user's speech as time zero. The report itself takes longer.

### Latest scripted trials

Each voice had three generated speaking turns and a restart, using the bundled sample,
muted output, an isolated Project and real provider calls. The app used Gemini 3.8 Flash
for vision and fast work, GPT 6.1 Sol for deeper work and Quick research, and an
independent GPT 6.1 Sol review. These were small, separate samples.

| Signal | Gemini Live 1 | OpenAI Realtime 2.1 |
| --- | ---: | ---: |
| Playback stopped after interruption, target ≤150 ms | 107 ms | 100 ms |
| First meaningful words p50 / p95, goals 1.20 / 1.80 s | 1.54 / 1.92 s | 2.21 / 3.02 s |
| First audible sample p50 / p95 | 1.54 / 1.92 s | 2.70 / 3.44 s |
| Researcher created, target ≤2 s | 0.881 s | 1.366 s |
| Tool receipt with researcher ID | 0.888 s | 1.373 s |
| Worker acknowledged start | 0.901 s | 1.387 s |
| Research finished | 10.169 s | 11.215 s |
| Visible and spoken p50 / p95 for the two actions | 1.73 / 1.92 s | 2.59 / 2.98 s |
| Judge for description / zoom / research, out of 3 | 2 / 3 / 3 | 2 / 3 / 3 |

After the interruption, Gemini said “Center magnified two times.” OpenAI said “Center
at two times.” Neither resumed the cancelled audio. The replacement zoom was verified
on screen. Each voice acknowledged one researcher and delivered the finding separately.
Both runs contained one saved Quick research attempt, completed and found again after
restart. Gemini's late inspection of the first view produced no second spoken answer.

The slower OpenAI repeat just before the final change took 3.15 / 3.39 s for first
words. The final trial kept the session instructions stable through the receipt
instead of replacing them on each call. The difference between trials may also
reflect provider variability. See [OpenAI's latency and cost guide](https://developers.openai.com/api/docs/guides/voice-latency-cost?voice-api=realtime).
For the three warmed OpenAI trials the worker acknowledged at 1.34, 1.61 and
1.39 s. Gemini's previous trial started the worker at 0.98 s but replied “Right.”
That left the first substantive words until the finding at 11.18 s. The receipt
now gives just the number and work status. A short acknowledgment remains a
provider behavior to monitor.

**The complete voice standard remains open.** Both final journeys passed every measured
gate, including the 2.5/3 quality floor, with 2.67/3 each. Neither short plan exercised
Drive, overlapping or chained handoffs, or answering a separate status question. The
runner returns nonzero for those missing measures. Timing is reported separately.
Both missed the first-word, heard-cue and longest-silence goals. OpenAI also missed
the marker-clearing and idle announcement timing limits. At 27 fps both final trials
met the concurrent preview goal. Earlier trials under contention did not.

### What changed

- **Starting research.** For one new short written investigation the direct voice can pass
  `$turn` as the brief. Hooke supplies the actual final transcript of the same active turn.
  A missing quote, cancellation, expired speech, changed Project or connection blocks this
  shorthand. Explicit work, effort limits, approval, budget and duplicate protection remain
  with the existing research tools. Reopening a Project never automatically spends again.
- **Cold startup.** A slow OpenAI trial created the researcher at 2.27 s, returned the receipt
  at 3.60 s and took 9.25 s to reach the worker. The loop monitor caught a 748 ms stall in
  catalog discovery. Each file adapter was checking every installed folder. It now checks
  just its own ID under the same admission rules. The orchestrator reads the menu off the
  event loop at dispatch. Studio saves the original evidence before returning
  the ID. Voice readiness can also prepare the idle local process. Preparation sends no
  research request and reserves no allowance. `MICROMIND_RESEARCH_PREWARM=off` keeps the
  on-demand option. A stop before dispatch retires the local attempt.
- **OpenAI.** The immediate open-mic route uses minimal reasoning for direct dispatch with
  a deeper thinking tool available. A verified zoom or admitted start gets a brief voice
  receipt. Other reasoning keeps its existing setting. The Studio paint receipt and a fresh
  report can replace sending a second image for zoom. The always-picture option stays
  available. See [Realtime prompting](https://developers.openai.com/api/docs/guides/voice-prompting)
  and [Realtime conversations](https://developers.openai.com/api/docs/guides/realtime-conversations).
- **Gemini.** Live 1 uses minimal thinking, a 360 ms open-mic end pause and 300 ms of prefix
  audio. Duplex keeps its separate protocol. A live handshake rejected `activity_handling`
  with `parameter_unknown`, so use the endpoint's interruption default. Each tool call ID
  gets its own result. If the same researcher already received a spoken start, a retry can
  no longer generate a second start stream. A finding has its own chance to speak.
  See [Google Live Interactions](https://aistudio.google.com/docs/live-api/live-interactions).
- **Measurement.** In two recorded interruptions the journal closed the original caption
  220 ms after the next utterance began. The judge saw both the opening word and the
  same caption again as part of the zoom answer. The scorer now assigns the line once
  by first fragment and uses the last visible caption before the cut. New line IDs count
  independently. Browser audio still measures silence and resumption. A caption can lead
  playback. Earlier judge scores are retained below and use the older attribution.

### Local hardware

The Mac's built-in microphone detected both locally played tones at the existing volume.
The 735 Hz tone was 37.3 dB over its control and the 1365 Hz tone was 33.3 dB over its
control, above the 12 dB floor. No room audio was saved or sent. No microscope or iPhone
camera was opened. Real echo, natural voice interruption and microscope hardware remain
unverified. See the [local procedure](../bench/voice-journeys.md#local-microphone-and-speaker-check).

## What HookeUI does

HookeUI is a local-first Mac workspace for inspecting a live microscope view or saved material, asking about it and keeping the evidence behind an investigation. The Project holds inputs, conversations and results. A person can use the tools directly, talk to the Assistant, delegate a question, or organize a Study that other authorized contributors can work on. Some model calls use external providers. An outline is a region of the image. Any proposed identity needs its own evidence.

Stable 0.5.2 (`97d1ebeb`, 28 October) is the code comparison point. The development snapshot for Beta 0.9.1 (`7f8f6135`, 6 November) is 1,124 commits and 1,152 changed files beyond it. The review follows one path through that change, from a question to an identified researcher, a refusal, or a result. The screen comparison starts with unmodified Beta. The comparison used isolated source builds.

## What a person should experience

| Action | What happens | What proves it |
| --- | --- | --- |
| Ask or talk | Open the Assistant. Hands-free is the default. Choose a ready model or hold-to-talk from the arrow beside Talk. Discuss the current view or attach saved material. | A live connection, a heard turn and an action receipt are separate events. A change on screen requires the Studio report. |
| Background research | Open one editable question. The Assistant steps aside and keeps its own draft. Request research submits through the usual Ask path. | A successful start step and the matching Project researcher must agree. A clarification, refusal or disconnect keeps the question. Check Researchers before repeating an uncertain request. |
| Plan a Study | Carry the question across, choose evidence, describe success and set a limit. An existing question is protected. Save and review separately. | No work starts on save or review. A zero budget allows planning. The reviewed plan names the configured model or explains missing setup. |
| Start researcher | Choose an affordable effort and submit once. Return to the Stage while it runs. | The server reserves the allowance and records an execution. Only a proven refusal releases the hold immediately. An ambiguous reply keeps the original request for reconciliation. A finished run still requires review of its evidence. |

The Project overview and the Assistant use the same names for these actions. The optional Project page folds away. The work board, Study history, manual controls and connected-agent handoffs remain available. A connection to an agent alone gives no assurance that anyone has begun work.

## Standards

Findings below refer to the unmodified Beta files and line numbers. The first four were reproduced with isolated Python probes. The last came from source review. See the [permission contract](on-screen.md), [live partner contract](live-partner-contract.md) and [research rules](../../services/orchestrator/research/AGENTS.md).

1. **Voice could quote the wrong limit.** `voice/records.py:654` quoted $0.25 for a video with no effort. `research/policy.py:176` selected Standard at $1.00. The quote now uses the admission default and the saved proposal on confirmation.
2. **Permission could transfer to different work.** `voice/hands.py:956` matched the tool and IDs alone. A different deep-research brief ran under a test video approval because both had empty IDs. Approval now binds the Project, target, model, normalized request and quoted cost. Only the words quoting the reply may change for the same request.
3. **Overlapping turns could duplicate starts or miss stops.** In `voice/partner_tools.py:645–662`, turns 1, 2 and delayed 1 produced three dispatches. Cancelling two researchers in one turn reached only the first. The dispatcher retains recent and in-flight receipts, rejects expired turns and identifies each Stop by researcher.
4. **Expired speech counted.** `brain/toolbox/research.py:127` restored the latest old transcript after the 30-second window. A 15-minute-old quote passed admission. This predated Beta. The voice path now uses recent heard or typed words, including when no final speech has arrived.
5. **Delayed work could use a later selection.** `voice/partner_tools.py:970` read the latest turn when dispatching. The originating turn now supplies the pointing context for the request and approval.

## Spec

These six source findings follow [research initiation](research-initiation.md) and [research navigation](research-navigation.md). Each has a corresponding change in this pass.

1. **An unrelated researcher could replace a draft.** `researcher-draft.ts:26–28` accepted any new row in the Project. `workspace-study.ts:679–684` then cleared the brief and navigated. Matching now prefers the output researcher ID and otherwise uses the server request ID. Both event orders work. A person who has returned to the Stage stays there.
2. **A disconnect could strand the draft.** `main.ts:3577–3582` retired asks silently. `workspace-study.ts:669–676` began timing only after an answer. Each Project now has its own brief and a 90-second timer from submission. A disconnect or timeout leaves the text and a way to check progress without automatic replay. A late result can still match in this window until the question changes.
3. **A proven refusal could freeze the allowance.** `research/study_researchers.py:47–86` treated even a pre-dispatch cap refusal as uncertain. A definitive refusal now leaves a cancelled receipt and releases the reservation. A lost reply to a possible execution retains the hold.
4. **The Study form offered work it could not fund.** `workspace-study.ts:1208` accepted ten-cent steps, excluding exactly $0.25. `study-local-researcher.ts:12–29` offered all efforts. The form accepts cents, keeps the zero default, explains the minimum and disables unaffordable choices.
5. **Concurrent retries could pass the same start check.** `brain/toolbox/research.py:170–189` checked registered sessions before `research/manager.py:2162–2167` awaited a snapshot. A lock per server request now covers that gap. The regression overlaps starts while capture is waiting.
6. **Proposal confirmation lacked Project identity.** `research/manager.py:2023–2036` checked age and thread. `day/store.py:718–727` can reuse thread IDs across Projects. A one-use proposal now pins Project, thread, target, brief, effort, deliverable and dependencies. A changed result version requires review.

**Review totals.** Five standards findings, led by transferable permission. Six specification findings, led by confirmation in the wrong Project and duplicate execution during capture.

## Where to change the behavior

| Responsibility | Source under `apps/studio/src/` or `services/orchestrator/` | Keep together |
| --- | --- | --- |
| Project and Stage entry | `project-research-home.ts`, `session-home.ts`, `main.ts` | Readiness, connection and Ask transport. Keep the live composer independent. |
| Brief and result | `researcher-request.ts`, `researcher-draft.ts`, `workspace-research-tabs.ts` | One controller for the window, pure event matching, then tab adoption. Never adopt by arrival order. |
| Voice action | `voice/partner_tools.py`, `voice/hands.py`, `voice/records.py` | Turn, target, permission, quote, dispatch and receipt. An approval is single-use. |
| Research admission | `brain/toolbox/research.py`, `research/policy.py`, `research/manager.py` | Current words, proposal, dependencies, admission, snapshot and registration. Keep any new client on this path. |
| Study execution | `study-initiation.ts`, `study-local-researcher.ts`, `research/effort_api.py`, `research/study_researchers.py` | Plan review, affordability, original request and durable reservation. The server owns the spending decision. |

Keep new state out of the large routing modules. At review time `main.ts` and `workspace-study.ts` were 4,151 and 2,768 lines. `partner_tools.py` and `manager.py` were 1,966 and 3,004 lines. The next extractions should separate the Study creation dialog and voice receipt cache behind their existing tests. Keep one change per behavior so a latency regression can be isolated.

## Live operation and recovery

- **Camera responsiveness.** The original simulated cold switch put SAM 2.1 Tiny on the click worker. Twelve clicks reached 1,758 ms p95 against the 300 ms target. The alternate now gets its own worker. The monitor starts before dispatch and retains observations across the settings switch. Full model catalogs are serialized off the event loop and a newer catalog supersedes an older unsent one.
- **Talk.** Auto resolves the voice once per connection. It tries available Realtime 2.1, Gemini Live 1 and Realtime Mini in that order. GPT-Live 1.1 and Gemini Duplex are explicit options. No conversation is transferred mid-call. A rejected default Anthropic credential was observed on this machine. Auto can use configured alternatives for unpinned planner roles in memory. A timeout leaves choices unchanged.
- **Interruption.** Two sustained microphone samples can silence playback locally. Only provider events own turn identity. The current turn controls new actions. A previously admitted researcher keeps working. The displayed Listening state follows the open, unmuted microphone between turns.
- **View.** A request to zoom on the center uses the existing frame directly. Asking for an individual object uses its outline. The browser must actually show the requested result. A fresh foreground magnifier can reveal the Stage from Overview. A Study or a researcher page stays where the person left it.
- **Recovery.** Local browser storage keeps drafts and outstanding IDs by Project and Study when available. A missing reply prompts a check. The server keeps the original evidence and checkpoint, independent of the active slide. Resume shows the new cost ceiling and opens one new bounded attempt, even if two tabs request it. Keep stopped spends nothing. A charge with an unknown outcome stays reserved. Neither choice repeats a provider operation with unknown status.

## Verification record

The model and hands-free settings intentionally changed `capabilities_wire.json` and `wires.json`. The new zoom argument changed `tool_schemas.json`, `tool_prompt_section.txt`, `brain_prompt_json_actions.txt`, `fast_prompt.txt` and `fast_prompt_point_only.txt`. These files were regenerated with `UPDATE_GOLDEN=1` and checked again without it.

### Initial provider checks

The voice journeys use scripted speech, muted playback measurement and a bundled example image on a separate stack. They never use the room microphone. Judge coverage varies by run. The short journeys do not certify the full voice standard.

| Check | Observed |
| --- | --- |
| Voice options | Realtime 2.1, Realtime Mini, GPT-Live 1.1, Gemini Live 1 and Gemini Duplex 1 returned speech and transcripts. Mini requested unnecessary confirmation once. GPT-Live chose a highlight for one outline request. |
| Interruption | Realtime stopped in 90–110 ms across two Auto trials. Gemini Live 1 went from 4.33 s before the local playback change to 100 ms in the next trial. No cancelled speech resumed in those three trials. |
| Direct actions | The final Realtime outline and zoom trial verified both effects on screen, said each exactly once and showed status throughout three waits. First meaningful words took 2.31 s p50 and 2.55 s p95 over two turns, above the 1.2 s and 1.8 s targets. Earlier Auto research starts took 5.28 and 5.87 s. |
| Research | Six scripted journeys each produced a single Quick researcher with one recorded attempt. In the last Gemini Live 1 journey, first words took 0.93 s p50, playback stopped in 110 ms without resuming and research started in 1.33 s. Gemini promised a zoom it missed after interruption and repeated an outcome. The trace shows two acknowledgments of the same start and one spoken finding. The later interruption guard retires the playing turn and withholds old tool results. All three event orders passed locally, including a result after interruption but before the next transcript. There was no further paid test of that guard. |

The simulated camera and the provider bench measure different paths. Production performance still needs repeated runs, speaker echo and microphone tests in the room, a real camera and a second cold model when micro-sam becomes available.

### Earlier retest with live providers

These are short **scripted** trials of the providers, using the same muted browser and isolated example.
For this comparison the vision and fast models used Gemini 3.8 Flash, with GPT 6.1 Sol for Think and research.
The default Anthropic key had previously been rejected. The voice standard is still open.

| Trial | First meaningful words, p50 / p95 | First audio, p50 / p95 | Silent after interruption | Research started | Both visible and spoken, p50 / p95 |
| --- | --- | --- | --- | --- | --- |
| OpenAI Realtime 2.1, outline then zoom, earlier | 2.31 / 2.55 s | 2.59 / 2.87 s | — | — | 10.90 / 16.72 s |
| OpenAI Realtime 2.1, outline then zoom, fast | 1.22 / 1.22 s | 1.57 / 1.68 s | — | — | 6.35 / 9.39 s |
| OpenAI Realtime 2.1, interruption then zoom and research, delegated | 9.12 / 9.70 s | 9.43 / 11.09 s | 170 ms | 4.51 s | 9.40 / 9.70 s |
| OpenAI Realtime 2.1, interruption then zoom and research, direct | 1.60 / 1.92 s | 1.98 / 2.40 s | 80 ms | 4.04 s | 5.10 / 5.36 s |
| OpenAI Realtime 2.1, same direct sequence after the other simulation ended | 1.05 / 2.62 s | 1.45 / 2.95 s | 90 ms | 3.63 s | 4.00 / 4.32 s |
| Gemini Live 1, interruption then zoom and research, direct | 0.95 / 1.36 s | 0.95 / 1.37 s | 110 ms | 3.04 s | 6.21 / 6.26 s |

Each row represents one trial. The outline sequence had two turns and each interruption sequence had three.
The first words and first audible sample come from different signals, the transcript and the browser.
All three new default interruption runs chose both tools on the first try. Each verified the center zoom, started one Quick
researcher, acknowledged each action once, opened the same saved result and highlighted the matching
researcher card. The interrupted reply stayed quiet. Gemini's preceding two interruption retests also
stopped within 100 and 120 ms. Both completed the requested zoom. A duplicate acknowledgement in the
first trial and a missing highlight in the second led to separate changes. The status announcement now
uses the finding's stream and checks Studio's mark response again before speaking.

A separate GPT 6.1 Sol review of the saved exchanges gave each direct research step 3/3. The fast OpenAI
outline and zoom trial averaged 2.50/3, meeting the 2.5 target. The interrupted conversations scored
2.33/3 for Gemini and 1.67/3 for OpenAI. The judge counted only “It” in the first OpenAI answer before
the scripted cutoff. In the quieter repeat it counted only “This” and again scored 1.67/3 overall.
The zoom replies included extra narration on both providers. A stopped audio
stream does not by itself guarantee a concise replacement turn.

The first words goals are 1.2 s at the median and 1.8 s at p95. Both providers missed the two-second
research target. Only 182 ms on OpenAI and 121 ms on Gemini elapsed inside the start tool, measured
by the app's tool timestamps. Most of the time passed before the call arrived. Keep the actual start
receipt as the proof of admission. The two concurrent direct voice runs also missed the concurrent preview target
(17 vs 20.5 fps for OpenAI, 20.5 vs 24 for Gemini) while another stack was active. The 40-scenario
camera gate measures a separate workload.

In the quieter OpenAI repeat the browser kept 27 fps, with preview delay p90 at 65 ms against
67 ms before voice work. Center zoom took 498 ms inside its tool. The researcher took 60 ms
inside its start tool. The run completed one Quick investigation and the same researcher was
present after restarting. This repeat met the median first-words goal and missed the tail and
research-start goals. Avoid generalizing from these small samples.

New profiles choose direct tools and immediate speech. The broader delegated route and both deliberate
speech policies remain available. The earlier will-leaf trial found weaker task quality for direct acting.
Recheck that wider journey before promotion. The default and option descriptions intentionally update
`capabilities_wire.json` and `wires.json`. Hands-free WebRTC sends context while the user speaks. The
immediate speech policy uses a 360 ms end pause with application-owned responses. Explicit semantic
eagerness and hold-to-talk keep their own boundaries. Check mid-sentence pauses, actual speaker echo,
and accents in the room before treating this timing as representative.

### Earlier local checks on the Mac

The source was checked against the full `make check` recipe. An earlier pass cleared Python with 14,937 passes and 861 skips. A later Python pass had 14,891 passes, 861 skips and 49 cases affected during low disk space. The scientific import checks refused to proceed below their spare-space reserve. All 148 tests in those 14 files passed when repeated with sufficient space. The disk guard stayed enabled. TypeScript, 4,044 Studio tests in 308 files and the native Mac checks passed. The capability check found 12 working entries and 13 optional models absent. After the last interruption change, a separate run of the voice suites, Project and Study recovery, GPU client and click scheduling passed all 629 cases. It used local fixtures. It did not repeat provider calls or the complete gate.

| Simulated camera | What happened |
| --- | --- |
| First full pass | 32 of 40 passed. The restart observer could read an empty frame list. In blind comparison an early arm had moved before both finished, leaving the measurement with the wrong reference. The harness now waits for a new frame and keeps the original contour for each arm. Cold clicks reached 322 ms p95 under concurrent load with a baseline of only 18.8 fps. |
| Second full pass | 35 of 40 passed. Another checkout launched a simulation during the identity, following and media measurements. All restart and comparison checks except the separate identity latency limit passed. Neither comparison arm exceeded 1.5 pixels of measured error. Live delay under load was 84 ms p95. |
| Cold load | The 11-second SAM 2.1 Tiny load answered all 12 surrounding clicks with 97 ms p95. Preview was 30 fps at 35 ms p95. The baseline click p95 was 66 ms. The combined stress phase reached 87 ms p95. The loop stayed within its 200 ms limit. This measures the surrounding clicks, not an instant first result from a cold model. |

The timing checks below keep their original limits. The full pass and the separate rerun are distinct observations.

| Scenario | Second full pass | Rerun of the five misses |
| --- | --- | --- |
| Identity | 444 ms click p95 | 123 ms, passed |
| Follow clicks | 453 ms | 143 ms, passed |
| Media load | 539 ms, 17.6 fps | 190 ms and 37 ms preview delay, passed |
| Cellpose beside clicks | 441 ms | 327 ms, above 300 ms. All 12 clicks overlapped the same running Cellpose request. |
| Maintenance | 28.3 fps from 30.0 | 26.9 fps from 29.6, preview p95 66 ms. Clicks passed at 239 ms. |

### Additional timing checks

A further run with click diagnostics recorded Cellpose click p95 of 645 ms and maintenance preview delay of 79 ms. The preview was already at 58 ms before maintenance began. The outline worker spent substantial time on embedding, GPU submission and readback. These are observations from the host, without separate GPU kernel timestamps.

Tests of the existing scheduling options under concurrent load gave 348 ms with `MICROMIND_CLICK_LANE=cells`, 647 ms with it off and 486 ms with `all` and tighter CPU caps. An experiment that let a tile yield between groups of encoder blocks reached 1,225 ms and was removed. Each run answered 12 clicks during the same active cell request. The selected frames and other processes varied. These initial measurements used the earlier scheduler. No latency thresholds changed.

Treat each full run separately. Retrying individual checks does not establish a clean `make check`. For repeatable measurements use an idle Mac with room for the temporary Projects. Run `make check SIM_MANIFEST=/path/to/manifest.json` followed by `make capability-check` using the same isolated catalog. Keep the camera recording, fixture identity and load observations with the run. Use `MICROMIND_CLICK_DIAGNOSTICS=1` only for diagnosis. The results above use a simulated camera.
