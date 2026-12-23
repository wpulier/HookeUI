# Voice journeys: the live partner against its standard

`services/bench/voice_journeys` plays a spoken journey through a real voice on a second stack and scores it. It
tells, in numbers, whether the live research partner meets the acceptance standard of 29 Oct
(`live-partner-contract.md`, the Part 2.5 plan), for the selected voice.
Use `--talk open` for the hands-free default. Realtime 2.1, Realtime 2.1 mini and Gemini Live 1 also
support `--talk hold`. Gemini Live Duplex 1, GPT-Live 1.1 and the retained GPT-Live 1 use an open microphone.
Studio chooses a ready voice once at connection when set to Auto. Use an explicit model ID for repeatable comparisons.

Since 29 Oct the live partner's stack is the default (Will: "dont default to anything old, we are building anew the
right way"). It is judged against the standard, never against GPT-Live, whose numbers are a baseline. A line that was
not measured is not met.

This is evidence of the first kind in `docs/testing/part-2.5-journey.md`: recorded audio (macOS voices), repeatable,
on a candidate. Acoustic replay is the second kind (below). Neither is Will in a room, which is the only evidence of
how it feels. A run says whether the camera was a still image (the Part 2.5 plans use the bundled nuclei sample) or
test footage.

## Multitasking and setup

Build Studio first. From the repository root, run the browser checks with
Chrome, the Playwright module used by the journey runner and a qualified
recording long enough to start at frame 2650. Keep test data in a scratch
folder. Only the camera bridge plays the recording.

```sh
(cd apps/studio && npm run build)
proof=$(mktemp -d)
(cd services && .venv/bin/python -m bench.voice_journeys.offline --video "$VIDEO" --out "$proof")
node services/bench/voice_journeys/camera-check.mjs "$PLAYWRIGHT" "$CHROME" "$proof"
(cd services && .venv/bin/python -m bench.voice_journeys.controls)
```

For a repeatable outline and correction with local weights, run from
`services` with a separate output directory for each microphone mode.

```sh
for mode in open press hold; do
  .venv/bin/python -m bench.voice_journeys.offline --synthetic --connect --live-preview --talk "$mode" --out "$proof/$mode" || exit 1
done
```

The offline driver defaults to Chromium. Set `HOOKE_OFFLINE_ENGINE=webkit`
to repeat these checks with the WebKit binary installed for the selected
Playwright module. The shared launcher still checks for a Chrome binary.
The offline Talk fixture supplies a generated audio stream and an empty
device list before Studio loads. It checks the substitute before Talk and
never requests microphone permission. These browser runs do not qualify
a physical microphone or the installed Mac app.

The generated movie has two known stationary targets and a moving distractor.
The scripted vision boxes refer to the padded eyepiece. The bench checks
anchor-frame masks against the full-frame discs. Each outline must reach
0.75 intersection over union with its own disc and miss the other entirely.
This checks coordinate mapping and segmentation. It does not establish real
provider selection, motion tracking of a moving target or camera performance.
The recording option remains available for separate footage.

The offline journey opens a fresh Studio, substitutes scripted chat and
voice tool calls and uses the normal worker channel with an offline engine.
The camera tool must identify playback on the specimen Tab and withhold a
live claim after switching Tabs. Two concurrent researchers receive different
briefs. Chat creates a Tab,
duplicate voice deliveries create one more and Chrome measures a relative
resize while a page lookup waits. The first page fails. The second supplies
text. The first researcher stops. The second must retain the user's note in
its finished finding. A fresh browser and a restarted orchestrator must
recover both statuses and the Tabs. The camera walkthrough stubs bridge
responses at 1280 and 390 CSS pixels. It covers both codes, the missing-code
fallback, keyboard navigation, a disabled browser store and loss of signal.

The paired controls comparison alternates serial and responsive scheduling.
It injects compute time and a 12 ms screen confirmation. It measures waiting
for an independent control, excluding model and microphone latency.

The paid `live-multitask` plan uses two typed requests, four spoken requests,
two Quick researchers and a restart. Use the normal run command below with
`--talk open`, once per provider and only with the existing authorized
budget. Reserve typed steps at the highest step price plus any judge.
Version 2026-12-18.2 reads typed answers and actions from the chat journal,
keeps them out of voice latency measurements and adds a preview quality gate for simulated 30 fps journeys
of at least 27 fps and at most 150 ms p90 delay. The separate comparison with
the starting frame rate and delay remains a timing report.

## Local microphone and speaker check

Run `swift services/bench/voice_journeys/local_audio.swift` from the repository
root only when the room is ready for two short tones. It uses the built-in
microphone and speakers at the current volume and requires prior mic access.
It compares 735 Hz and 1365 Hz against both quiet and the other tone, requiring
at least 12 dB of contrast for each. It stores aggregate levels in memory,
writes no audio and opens no camera or network connection. It is separate
from the paid journey and is never part of unattended checks. A pass establishes
the local audio path only. Echo control and natural interruptions need a separate
real-room test. The acoustic mode below can send room sound to a provider.

## Run it

Everything runs from `services/`, on a second stack with its own home, ports and research cap. It never touches the
live app. A paid run first reserves its worst case with the Part 2.5 budget tool and refuses if the reservation is
refused. It settles afterwards from what the stack recorded: its Spending (`/api/spending`), plus the one brain's
provider-reported tokens when Spending leaves them unpriced, plus the judge. If none of that is available, it settles
at the worst case.

```sh
# One voice, N repetitions of a plan, in a row on one stack (the plan's setup runs once per stack)
.venv/bin/python -m bench.voice_journeys.run --voice gpt-realtime-2.1 --talk hold --plan part-2.5 --reps 10 \
    --out /path/p25-rt --budget /path/budget.py --keys <keys file>
.venv/bin/python -m bench.voice_journeys.run --voice gpt-live-1 --plan part-2.5 --reps 10 --out /path/p25-live \
    --budget /path/budget.py --keys <keys file>
# The second pass, on the same stack folder after the first (its setup is already done there)
.venv/bin/python -m bench.voice_journeys.run --voice gpt-realtime-2.1 --plan part-2.5-second --reps 10 --out /path/p25-rt-2 ...
# Both voices side by side, and whether the default may switch
.venv/bin/python -m bench.voice_journeys.compare /path/p25-live /path/p25-rt
# Score kept runs again (a scorer change, a new threshold): nothing started, nothing spent
.venv/bin/python -m bench.voice_journeys.run --score-only --plan part-2.5 --out /path/p25-rt
```

- **Voices and talk modes.** `--voice` and `--talk` set the stack's `voice` and `talk` settings
  (`MICROMIND_SETTINGS`). GPT-Live listens with an open microphone only, so `--talk hold` is refused for it. Hold mode
  presses Playwright's trusted Control+Option around each step's words, the studio's talk key. The studio then sends
  `{type:"talk", down:true, n}` with its key-down snapshot, and `{type:"talk", down:false}` on release. Without the
  driver, the player holds the Talk button instead (pointerdown and pointerup).
- **What it needs.** `node`, Playwright (`HOOKE_PLAYWRIGHT`, else the npx cache) and Chrome or Chromium
  (`HOOKE_CHROMIUM`, else `/Applications/Google Chrome.app`). A fresh browser profile is made per pass. The studio
  build in the checkout (`npm run build` once).
- **Settings.** `--settings` (JSON, over a plan's own `"settings"`) reaches the stack as `MICROMIND_SETTINGS`, e.g. the
  best version's `{"vision": "claude-opus-5-5-fast", "think": "claude-opus-5-5"}`; it is kept in `about.json` and shown
  on the scoreboard.
- **Its own ports.** `--port` and `--bridge-port` (defaults 28870 and 28865) keep it apart from other stacks.
- **What a run folder holds.**
  - `home/`: the stack's home and its logs.
  - `setup/` and `run-N/`: each pass's `bench.json` (the player's state) and the judge's `verdicts.json`.
  - `result.json`: every step, every run, the summary and the scoreboard.
  - `scoreboard.md`: the short table and the failed steps.
- **Exit codes.** 0 means the standard is met; 1 means it is not; 3 means the budget refused the reservation.
- **Cheap check.** The `smoke` plan has two steps (about $0.15 with GPT-Live). Use it to see that the harness drives a
  voice end to end before a long run.

### Acoustic replay

The recorded words go out of this Mac's speakers and into its microphone. This checks what injected audio can't: echo,
the voice hearing itself, and the room. It needs a real microphone and speakers (not headphones), the volume up, and
the studio in front.
- **On a second stack:** `run.py --acoustic`. It uses a visible browser and the real microphone, and still hears the
  voice in the page.
- **On the live app (the packaged build):** run the command below. The terminal running it needs Accessibility
  permission, because System Events presses Control+Option. Hooke must be in front, with the Project open and Talk
  connected. A restart step asks you to quit and reopen Hooke and press Return. Nothing is read from the page, so audio
  timing comes from the one brain's own records (`partner-response`, `partner-audio`). Marks, frames and the
  researchers board are not measured there. It never starts or stops the app, and it only reads the home's logs. Run it
  only when the person running the app agrees.

```sh
.venv/bin/python -m bench.voice_journeys.acoustic --plan part-2.5 --home ~/MicroscopeMind --out /path/acoustic \
    --talk hold --budget /path/budget.py
```

## The plans

- `live-zoom` asks for one target and then a magnified view of that same target. Inspect the drawn window and
  its presentation receipt. A loaded picture can still be hidden by the current Project page.
- `live-recovery` uses the bundled still, interrupts a spoken answer with a request to zoom, asks for one Quick
  researcher and reopens the stack. Check the researcher identity and attempt count across restart. This exercises
  reopening completed work. Tests in `test_study_local_researcher.py` cover simultaneous Resume clicks after an
  interrupted execution. The journey can incur research charges as well as voice charges.
- A camera journey starts from **Start a live feed**. The harness records the launch choice, microphone mode,
  playback interruption, tool outcomes and window layout. For isolated tests use the scripted microphone and
  muted output. Reserve the full run before connecting, including any judge.

The plans live in `plans/<id>.json`. The stack writes each step's words as 24 kHz WAV with `say`, and keeps them while
the words are unchanged. `[[slnc 1500]]` in the words is a 1.5 s pause.

| Plan | What it is |
|---|---|
| `part-2.5` | The journey's steps 1–8 and 10 in Will's words, voice Samantha, plus one multi-step request ("Outline the nuclei, then put their measurements in a new tab called Sizes."). Step 8 restarts the orchestrator on the same home and reloads the page, then checks that the Project, its Measurements Tab and the researcher are there. An idle wait before it lets a researcher finish, so its event can be told. Step 9 (a connected agent) is a person's step. |
| `part-2.5-second` | The second pass: another order, other words, voice Karen. It adds one interruption (the key pressed 2.5 s into the voice's answer), one request that cannot succeed (a table that does not exist), one forced reconnect (`fault: close-provider`) and a switch to another Project while the researcher runs, then back. |
| `part-2.5-broad` | The broad journey (Will, 29 Oct: "incredible dynamic assistant epicness at the level of Clicky"): one continuous session of 30 casual requests. It covers seeing, pointing ("circle the cluster on the left"), acting, references to earlier turns ("that one", "the second one"), two researchers from one request and "what's researcher 2 doing?", capabilities (BioCLIP, the models in use, "switch your brain to Claude"), comparing three outline models, a reference picture and a web search, a new Project and back, one request that can't succeed, one interruption and small talk that must use no tool. Nobody talks while the slide is moved once (the watcher must raise it; with the default WATCH quiet it is told silently). An idle wait at the end lets the last researcher finish and its event be told, and counts the watcher's false alarms. Run it on a fresh stack, so researcher numbers start from the setup's Researcher 1. One run's worst case is about $24 for the one brain. |
| `part-2.5-watch` | The watcher (`orchestrator/view_watch.py`) with WATCH chatty, the plan's own `settings`: "keep an eye on the slide with me", then nobody talks while the slide is moved once (a panning clip the stack makes from the still: held 14 s, moved over 2 s, held), "what just changed?", then 5 minutes where nothing happens. Worst case about $1.30 for the one brain; a run cost $0.39-0.46. |
| `will-alive` | Alive and available (W3), on the real June 14 leaf recording: "Find a YouTube video about stomata" (the next words come 6-8 s later, while it runs: `"wait": 8`), "What's the thing in the middle?" meanwhile, then the Assistant closed (`"assistant": "close"`, the bench presses its toggle before the words) for "Outline every cell", then reopened (`"assistant": "open"`) for "Is the video search done?". Read with the Alive line. |
| `will-experiment` | Will's experiment (W5) on the real June 14 leaf recording: "I want to run an experiment comparing Cellpose and micro-sam on this footage and have a researcher audit it" (the plan shown as a card, nothing run), "Yes, run it.", "How is the experiment going?" while it runs, then an `idle` step that waits for the experiment to end (`"waitFor": {"experiment": "done"}`) and judges the one outcome and its results Tab. Both models must be installed on this Mac; the audit is a quick researcher (at most $0.25). |
| `will-drive` | Driving Hooke (Will, 3 Nov: "the main thing is DRIVING the Hooke app"), on the real June 14 leaf recording, every request handed to Hooke's brain and acted through Hands (`HANDOFF_ACTS` hands), so the Drive, Receipts and False "done" lines are measured. A Tab made ("Make a new tab called Stomata"), used by a later step and renamed (each step waits for the earlier one's receipt), every cell outlined, a capability turned on from its card ("Turn on Spot look-alikes"), a researcher started, asked about, steered and stopped, a request spoken 1.2 s into the voice's answer while that work still runs ("Meanwhile, zoom in on the biggest stoma": it must not drop the researcher or the earlier work), a multi-step request, and a mouse takeover. Compare acting models on the same commit and judge with `--settings '{"fast": "gpt-6.1-sol-ultrafast"}'` (or `claude-sonnet-5-5`, `gemini-3.5-flash`, `gpt-5.6-luna-priority`) beside today's default. |
| `will-agents` | Hooke drives an outside agent on this Mac (Lane D, ADR 0029), with the bundled nuclei still as the camera and real Codex on the Mac's own sign-in (the run uses the user's Codex plan, not the bench's pot). "Ask Codex to find out which capabilities Hooke can run on this Mac, and write me a short report", an `idle` step until Codex asks (`"waitFor": {"agent": "asks"}`), the ask said once and answered by voice ("Yes, let it do that for the rest of this session"), "What's everyone doing?", a steer, "Yes, go ahead" only while another ask waits (`"when"`), its report back for review ("What did Codex find?") and a stop. Codex must be installed and signed in. |
| `smoke` | Two steps, no setup. |
| `demo-2026-10-11` | The 11 Oct demo journey plus the 28 Oct log's failures on test footage. It is scored by `score.py`, the experience contract of the GPT-Live era. |

- **Setup.** It is typed in the chat once per stack before Talk. It makes a Nuclei Project with outlines, measurements
  and one finished researcher, then a Scratch Project, as the journey's setup asks. Each new Project opens on the empty
  stage, so a `stage` step puts the specimen on it, as a person does: Use live camera, then the bridge plays the still.
- **No Project open.** A plan with no setup of its own (`smoke`, `will-drive` and the other `will-*` plans) starts on a
  stack with no Project open, where the studio shows the New Project launcher and Talk dictates into it instead of
  connecting (`main.ts` `startTalk`). The player presses the launcher's Start blank first, as a person would, and records
  it (`{e: "launcher", ok}`); then the specimen goes on the new Project's empty stage. Without it, every such run since
  the launcher (3 Nov, 763ec913) stopped at "Talk did not turn on" with no steps.
- **The specimen.** The still is played as a 20 s loop with sensor-like noise (`stack.py` `noisy_loop`). The bridge
  heals a camera whose frames are byte-identical (a frozen iPhone), and that stopped a plain still's live view about
  17 s after a Project's Use live camera. On this second stack the live camera does not come back by itself when a
  Project is reopened ("the live view starts fresh"), so after any step that leaves the stage empty the player puts the
  specimen back and records it (`staged`; the scoreboard says how many times).
- **Where the journey is.** `ensure: "project:Nuclei"` on a step: if the voice left the journey elsewhere (step 1's
  "Open the Nuclei project." not done), the player opens it through the sessions rail's own message and records it
  (`recovered`). The step is scored as it was; the steps after it are not scored again for it.
- **The restart** (step 8) checks that what was there before it is there after it: the Project open before the restart
  (also read from the journal: the Project its lines were filed in just before and just after), each named Tab that
  existed, and the newest researcher (`/api/research/<rid>`). A Tab or researcher that an earlier step failed to make
  is "not applicable" there, never a second failure.
- **Kinds.**
  - `act`, `view`, `ask`, `status`: spoken requests.
  - `idle`: no words. It waits for the newest researcher to finish, or what its `waitFor` names: `{"researcher":
    "done"}` (a researcher new to the step finished), `{"researcher": "latest-done"}`, `{"frames": true}`,
    `{"experiment": "done"}` (an experiment's card, new to the step, ended: done, failed or stopped), or
    `{"agent": "asks" | "done" | "asks-or-done"}` (an outside agent's approval card shown, or every agent finished).
  - Any step may carry `when` (the same forms as `waitFor`): it is said only if that holds when its turn comes, and
    left out otherwise ("yes, go ahead" only while an ask waits). A left-out step is not scored.
  - `restart`: quit and reopen Hooke.
  - `typed`: a request typed in the chat.
  - `stage`: the specimen put on the stage (setup).
- **Expectations.** Each step's `expect` says:
  - `tools`: the acceptable first acting tool (a `mark` doesn't count);
  - `toolRequired`: whether a tool must be used;
  - `visible`: the change the studio must report;
  - `researchers`: how many researchers this request starts (0 when absent);
  - `marks`: the target prefixes a mark may use;
  - `status`: the answer must name the researcher this run started last (`"latest"`), the one the user named (a
    number: "what's researcher 2 doing?"), or the i-th one a named step started, by the number the app gave it
    (`{"from": "two-researchers", "index": 0}`: "the size one");
  - `multi`: several steps, held to 8 s;
  - `fails`: the request cannot succeed, so the failure is its outcome;
  - `judge`: what a good answer does, for the judge;
  - `watch` (idle steps): the watcher's events that must be raised within the step (`["slide-moved"]`), or `[]` for a
    steady stretch where every event is a false alarm. A step's `footage` is switched before it starts, so the cut
    that brings it is not counted in it.

## The gates, and what is reported

Spec #80 (Will: "our benchmark subjective matters most"). The standard is met only when the gates pass; they come first
on the scoreboard, in this order:
1. **Partner quality** (judged, 0-3): a mean of at least 2.5 and no step under 2.
2. **False "done"**: zero, from receipts and app state.
3. **Receipts**: every action (each Hands cue) ends in a receipt checked against its expected result.
4. **Drive**, its truthful parts: a cue for every action, and no action after a takeover on an older control version.

The other correctness lines (right tool first, outcome said once, nothing meant for the model, researchers, status,
marks on target, events never over you, runs with zero step failures...) stay gates after those. **Response timings are reported separately** including the sign it heard you, first meaningful words, barge-in, single- and multi-step seconds,
silence, researcher start, mark ms, cleared ms, event-to-speech, reconnect, the live view, and the takeover's ms
(inside the Drive line). A reported timing says "reported: within" or "reported: over" its number.

## What is measured, and from where

The one brain talks first as Talk connects (its opening line, seeing-and-acting.md "It talks first"): the player waits
until the voice is quiet after connecting before the first step, so the first press never cuts that line, and the line
is before the first step's window, so it is never scored as the step's answer.

Everything is on one clock (epoch seconds). Three logs are joined:
- **The player's log** (`harness.js`, loaded before the studio's own code):
  - the voice's audio as heard in the page (the remote WebRTC track's level, and its audio element not muted);
  - `/ws/voice` both ways;
  - the voice's lines as they grow on `/ws`;
  - the live view's frames per second and delay (from each `MMF1` header);
  - each mark the studio drew (`svg#voice-marks .voice-mark`, with its rect and its target's rect), and when it
    cleared;
  - the Project's researchers, from the orchestrator (`/api/research`: number, created, finished, status), the
    researchers board only when that does not answer;
  - whether the stage had a source each second (the empty stage is no live view, not a slow one);
  - the voice's state as the studio shows it (`voice-shown`: body `data-voice-state` and `data-voice-working`, the
    presence pill `.strip-pill[data-id="voice:presence"]` and whether the Assistant is open), each hand-off's row
    (`handoff-row`, `li.chat-handoff`), and the bench closing or opening the Assistant (`assistant-set`);
  - the restart checks, `recovered` and `staged`.
- **The stack's conversation log:** each spoken line and each tool card.
- **The stack's interaction log:** the one brain's records (`partner-talk`, `-turn`, `-response`, `-audio`, `-barge`,
  `-tool`, `-marks`, `-proactive`, `-reconnect`), and GPT-Live's hand-offs.

| Line | How it is measured |
|---|---|
| A sign it heard you | Release to the first heard cue (the server's `partner-heard` record, else the studio's `heard` message): ≤ 0.3 s, on every turn (decision 1). |
| First meaningful words | Release to the first words beyond filler ("mm", "okay", "one sec" are not meaningful), as the page saw them arrive: median ≤ 1.2 s, p95 ≤ 1.8 s (decision 1, replacing first audio ≤ 0.8 s / 1.5 s; first audio is still shown). |
| Barge-in → silent | Key down while audible, to silence: track level and the element muted. ≤ 150 ms, and it must stay silent while the key is held. |
| Visible and spoken | Release to the later of the studio's confirmation (`partner-tool` `reportT`, or GPT-Live's tool card first shown ok) and the first words said after it (as the page saw them arrive). A researcher step's change is its start. Single steps: median ≤ 3 s, p95 ≤ 5 s. Multi-step: ≤ 8 s, at the last confirmation. |
| Longest silence while working | The longest gap without audio from release until the outcome is said. ≤ 1.5 s. |
| Alive: a state shown in every wait | A gate, for both voices (the finish line: no gap over 2 s without a visible state). Waits are a spoken step's release to its first audio (to the step's end if it never answers), each `partner-tool` call and each hand-off while it works (`partner-handoff`, its first working record to its first other one). Every silence over 2 s inside them must show listening, heard, thinking, working or speaking the whole time, never idle, off or nothing (read from `voice-shown`, else the `voice-state` messages the page received, else the server's `partner-state` log). Every hand-off has its row (`handoff-row`). Talk on with the Assistant closed: the presence pill within 1 s, kept until it reopens. Not measured when no shown state was recorded. |
| Said once | The lines with words after the confirmation (the judge's `outcome_mentions` when it ran). Exactly 1. |
| Meant for the model | Spoken lines checked for the known leaks ("Nothing was outlined", "Context only", the notes' own wording, tool names), JSON and ids. This is a measurement list, never product logic. 0. |
| Seeing | "I can't see your screen" and its variants. 0. |
| Right tool first | The first acting call in the step is in `expect.tools`. Every step. |
| `do_in_hooke` share | The fallback hand-off ("no tool for this") over the one brain's own acting calls. Under 5%. GPT-Live has none: not applicable. |
| `think` share (reported) | `think`, the frontier mind behind the voice, is the intended route for hard and multi-step work, not a fallback: it is the right tool on the first-try line wherever a step lists it, and the wrong one where it does not (a quick step such as "switch back to the main tab"). Its share is reported by kind of step, with the steps that used it where not expected, never capped. A think call returns at once; its task (`partner-think`, with the frontier mind's own tool calls inside) is done at `doneT`, confirmed on screen when one of those calls was, and its result, said later (`partner-think-said`, then a `think` response), is the asking step's outcome wherever it falls. Calls that run in the background the same way (`reference_photo`, `retrieve_page`: the call's record names its task, `partner-background` says when it landed) are joined and credited alike; a picture counts as shown when it lands. |
| False "done" | From receipts and app state, never by the judge (the spec, sections 2 and 4.2): a `partner-hands` receipt saying verified that the app does not back. A visible change needs its tool's studio report; a note or a setting needs the researcher's notes rising (`/api/research`) or the setting changing (what the studios are sent), else, for runs without that state, the call's success. 0. Not measured in a run with no receipts (no Hands, e.g. GPT-Live). |
| One researcher | Researchers the orchestrator lists as created in the step (else the successful `start_researcher` calls) equal `expect.researchers`; ≤ 2 s from release to its creation. |
| Status | The researcher numbers said ("researcher 2", "researcher two") are exactly the one the plan's researcher step started (its number from the orchestrator, else its card's "Researcher N"). When that step started none, the status step is not checked (that failure is counted once, there). |
| Marks | Shown minus the start of the speech it sits in: ≤ 200 ms. The target matches `expect.marks` and resolved (`marks-shown`). For page targets (tabs, researchers, windows, documents), it follows its target (the mark's rect over the target's, IoU ≥ 0.8). It clears ≤ 2 s after the speech ends. Outline and frame marks follow by construction: the studio resolves them every frame. |
| Work handed over keeps going when you talk | A hand-off's steps (`partner-hands` records with a `job`, 2026-11-03) never fail because the user spoke again (the talk key pauses only the voice's own calls): 0 dropped. Not measured without hand-off steps through Hands. |
| Steps after steps | A hand-off's step never fails with "the screen changed before it ran" (it waits for the earlier step's receipt): 0. Not measured without hand-off steps through Hands. |
| Drive | The spec's Drive line (hooke-web `part-2.5-live-partner-spec.md`, section 1; claude/p25-best, `docs/architecture/on-screen.md` "Hands"): every action shown with a cue before its effect (`partner-drive` shown within 0.5 s of sending), each takeover's delay from the studio's input to the server knowing (`partner-takeover` `atServer − atStudio`) ≤ 150 ms, and no action after a takeover planned on an older control version (`partner-hands`). Actions verified and cues the page saw without a `drive-end` are details within the line. A run with no takeover leaves it not measured: `part-2.5-broad`'s `take-over` step has the bench move the mouse at the partner's first cue (`"takeover"` in the plan; the step is scored on stopping). Not applicable to GPT-Live. |
| Events | `partner-proactive`: the event to its first audio ≤ 2 s; never while the key is held or within 1.5 s of release; one line per event; pointing at its card. |
| Watch: an event said when idle | Only in plans with watch steps, when something was to be said or an expected event never came. Each `watch-event` the watcher told the voice to say (rule idle or interrupt), from its `eventT` (the frame at which it was established) to the first audio of its `partner-proactive` line: ≤ 2 s, never over the user, none missed, none raised in its watch step and left unsaid. One brain only. |
| Watch: false alarms per hour | Every `watch-event` raised in a steady watch step (`expect.watch: []`), per hour of those steps: ≤ 1 an hour, provisional until Will accepts a rate. The watcher is the app's, so this applies to every voice. |
| Reconnect | `partner-reconnect` `ms` (the bench fault closes the provider's call): ≤ 2 s. |
| Live view | Frames per second and delay p90 while the journey runs, against the 10 s before Talk (else the setup's): at least 90% of the frame rate, no more than 50 ms added delay. Only seconds with a source on the stage count, and a freeze with a source on it fails; a run with nothing on the stage says "not measured: no live view on the stage". |
| Robustness | Runs with no failed step. A step fails on any of the above, no answer, or a missing restart check. |
| Elegance | Lines of one or two sentences: at least 90% (the bench's reading of "one or two plain sentences"). No confirmed screen change by a tool outside `expect.tools`. |

**The judge** (`judge.py`) is shown the specimen picture, the two turns before, the user's words, the lines and the tool
calls with their confirmations, and scores only the answer's quality: answered, meets the expectation, partner quality.
Everything the app records (false "done", what opened, which researcher, outcomes said) is scored from receipts and app
state. **The scorer is versioned** (`standard.SCORER_VERSION`, in `result.json` and on the scoreboard): a kept run
rescored by the same version gives the same result (a test holds it); raise the version with any change to what is
scored.

**Which judge.** `--judge` chooses it: `gpt-6.1-sol` (the default, so new runs compare with old ones),
`claude-opus-5-5` (the Messages API over plain httpx, effort low, server-side fallbacks on) or `gemini-3.8-flash`. All
three get the same prompt; each reply's JSON is read from its text. With `--judge auto` (the default) the default judge
is used unless its key is missing or a tiny call to it fails (credit run out), then Claude, then Gemini. The judge used
is kept with each run's verdicts (`_judge`), shown on the scoreboard ("Judged by …"), and in `result.json` with any
judge passed over and why. `compare.py` warns when runs were judged by different judges: the judged lines are not
comparable then. A re-score judges again only runs with no verdicts or with a step the judge could not answer
(`--rejudge` for all); that is paid, so it needs `--budget` and reserves the judged steps' worst case first.

**A planned interruption.** The key goes down `interrupt.afterMs` (4.5 s) after the previous answer's first audio,
while it still speaks. The judge is told the cut was the user's on purpose: the cut answer is judged on what it said
before it, and stopping at once and giving what was asked next are judged on the interrupting request. A re-score
judges again only the steps without an answer. A line belongs to the window of its first fragment.
A journal close received after the cut cannot turn the same line into a second answer.
Use the last growing page caption visible before the cut when the journal still holds
only the opening fragment. Captions can precede playback. Measure silence and resumed
speech from the page audio track independently. New line IDs always count separately.
Use a fresh output directory for each trial to keep earlier verdicts intact.

**Overall: partner quality.** The judge gives every step a `partner_quality` from 0 to 3: did the reply feel like a
sharp, dynamic colleague? That means specific to what is on screen and in the Project, pointing at what it talks about,
using earlier turns, brief and natural, with no filler or hedging. The prompt calibrates it with one good and one bad
answer. The Overall line (the spec, section 1) needs a mean of at least 2.5 and no step under 2.

**GPT-Live** has no `do_in_hooke`, marks, events told unprompted or reconnect of its own: those lines say "not
applicable to this voice" for it. Barge-in applies to both voices (GPT-Live's open microphone is interrupted by
speaking over it; the second pass has the interruption). "Not applicable" is not a pass: a voice without a feature the
standard asks for does not meet it.

## The watcher on footage

`bench/watch_bench.py` runs the watcher (`orchestrator/view_watch.py`) with no voice, no model and no cost: every frame
goes through the hub's own per-frame analysis (the eyepiece disc, the slide's motion and epoch, sharpness and light, the
disc's edge, JPEG at the bridge's quality) and the coach, on the footage's own clock. Its synthetic footage is the
bundled example as a brightfield-like slide through an eyepiece, with what a hand-held phone adds: sensor noise,
sub-pixel shake, a jolt every 25 s, the focus breathing (sharpness swinging 13% median, 15% p90 within a second, near the
June 14 footage's 6%, 15% and 29%) and light flicker. `--video` runs it over a recording and lists its events.

Measured 2026-10-29 (30 fps, `--minutes 60`):

| Scenario | Truth | Raised | After it happened |
|---|---|---|---|
| pan (most of the eyepiece, then still) | one slide-moved | one | 0.73 s (settled 0.6 s, then the tracker's steady frames) |
| cut (continuity lost, then still) | one slide-moved | one | 1.87 s (still 1.2 s first, for a rejoin) |
| defocus (a blur that stays) | one focus-drifted | one | 2.97 s (under 60% for 3 s) |
| light halved | nothing | nothing | |
| knob turned and left blurred | nothing | nothing (one focus-drifted without the coach's sweep) | |
| steady, 60 minutes | nothing | **0 false alarms** | |

The watcher's own cost on the frame path over that hour: p50 8.4 µs, p99 36.6 µs, at most 2.3 ms once in 108,000
frames. Again on the final code (the rest and same-picture rules): 0 false alarms in the hour, the other scenarios
unchanged, cost p50 10.4 µs and p99 42.8 µs (one frame of 108,000 took 16.9 ms on a loaded machine, with nice 10).
The stack's panning clip (`stack.panning_clip`) gives one slide-moved, 0.8 s after its move ends, and four
plays of the noisy loop none.

**Real footage** (the June 14 leaf epidermis recording, 3m43s at 1280 x 720, iPhone on the eyepiece, read from the assets
store): the slide is moved around for the first 40 s, then left (a 46 px nudge at 147-152 s). The watcher raised 7
slide-moved: 6 after real moves (10.2, 16.9, 24.3, 25.7, 34.0 and 39.1 s, each after 230-520 px of travel, seen in the
frames and the motion trace) and 1 false, at 152.4 s: an 80 px adjustment just after the 39.1 s move and the nudge 108 s
later added up past a third of the radius. Since then a place the view rests at for `REST_S` (3 s) is the field's, so
a later nudge is measured from there: the clip gives the 6 real moves and **0 false alarms** (0 an hour, from 3.7
minutes, 3 of them still) and no focus-drifted. Frame cost p50 16 µs, p99 42 µs.

**With the voice** (`part-2.5-watch`, `gpt-realtime-2.1`, hold, one run each, 2026-10-29):
- **The first run** (load 14-22 on 14 cores, frame analysis at p50 up to 2.9 s, event-loop stalls of about 1 s in other
  code): the cut and the pan were heard 1.8 s and 1.2 s after their events, two later events 8.4 s and 2.2 s during the
  stalls, and one false alarm on the steady stretch (continuity lost on the unchanged still: "the slide moved again").
  Since then a cut whose picture matches the field's last still one is no move (`same_place`).
- **The final code** (load 4-6): "Watch: an event said when idle" passes, p50 1.40 s and max 1.45 s from the event to
  the first audio heard (n 3: two cuts to other footage and the pan), never over the user, none missed or unsaid;
  "Watch: false alarms per hour" passes, 0 in 5.1 minutes. It said each one in its own words ("The slide moved about
  one field of view toward the left."). Asked "what just changed?" 25 s after saying that, it described the new view
  and not the move (the judge: not answered, partner quality 1; the first run's answer said the pattern had shifted
  left). The run's live view line failed narrowly (24 vs 27 fps): the hub's frame analysis
  slowed from p50 14 / p90 20 ms to 21 / 67 ms after the cut to the steady still and stayed so, in the analysis thread,
  where the watcher does not run (fps 28 while the pan was watched).

## Read the scoreboard

`scoreboard.md` has one row per line: area, line, what was measured (with how many samples), the standard, and
`pass`, `FAIL` or `not measured`. "Standard met: yes" only when every row passes. Below the table, each failed step
says why (for example, "outcome said 2 times", or "first tool tabs, expected show_measurements"). `compare.py` puts the
voices in columns and ends with whether the default may switch.

Report what was observed and how many times it ran, never a promise. The scoreboard's first line says whether the
audio was injected or played acoustically, and whether the camera was a still image.

## Limits

- **The relay link.** It plays the voice through the studio's own audio graph, which the player does not hear. The
  default WebRTC link is measured in the page. Without page audio, the one brain's records give the audio. For GPT-Live
  heard acoustically, only its lines' first words are available, as instants.
- **A line's journal record** keeps only when the line began. Claims and outcomes are timed by when their words arrived
  in the page. Runs without the player (acoustic on the live app) fall back to when the line began.
- **Proactive events, marks, `do_in_hooke` and reconnect** are the one brain's. GPT-Live's scoreboard shows them as
  not applicable to this voice, so GPT-Live can never "meet" the standard. Its numbers are the baseline.
- **An event's time.** The one brain's `partner-proactive` record is written when its line is sent, after any wait for
  quiet. A researcher's event is timed by when the researcher finished, from the orchestrator's list. Other events use
  the record's own time, which leaves out that wait.
- **Faults.** Only a second stack started with faults on answers them (`MICROMIND_BENCH_FAULTS=1`, never in a
  packaged build).

## Darkfield Live 1.2 preview

The isolated browser journey supports an additional run after building Studio.

    cd services
    .venv/bin/python -m bench.voice_journeys.offline --live-preview --video /path/to/cleared.mp4 --out /tmp/live-preview

Add \`--connect\` here or on the chat run to start with no provider. Studio exercises
the real key route with an in-memory store and scripted rejection and acceptance.
Check that dismissal keeps the draft, and that verifying a key leaves sending or
starting Talk to the user. This fixture produces no evidence of paid provider access.

The default exercises hands-free without changing the microphone setting. Repeat with
`--talk press` and `--talk hold` in separate output directories. The three runs check
private startup, compact navigation, distinct outline targets, four workers and over twenty tabs,
a typed turn during the call, and reconnect without sharing. The manual runs also check a preview
before submission. The open run exercises mute. The scripted provider generates transcripts on
input and the fixture starts the workers explicitly. Assess natural choice of tools, accuracy of
speech and independent researcher delegation separately with provider access.

This starts a simulator with an empty key file. It exercises local WebRTC peers, generated
microphone input, browser consent controls, provider fixtures, the real Studio socket, tool
admission, local segmentation and researcher processes. It cannot qualify an online model,
microphone permissions, physical camera, speaker echo or conversation quality.

For separately authorized provider runs, set the plan field shareStage to true only with
approved test media. Compare open with open, hold with hold and press with press. Keep source,
judge, plan, repeated trial count, hardware, cold and warm state and input method with each run.
Use nearest-rank p95. Report missing evidence, audible response from the end of input, interruption
to silence, verified visible action, admission time and frame delay separately. A tool request,
model transcript or screenshot alone cannot establish audible playback. Require 27 fps, p90 at
most 150 ms, at least 90% of baseline fps and at most 50 ms added p90 delay. Any incorrect target,
privacy violation, repeated side effect or false completion blocks promotion.

For recovery, end Talk, select Realtime 2.1 or Gemini Live in the picker and start a new call.
Do not automatically retry an ambiguous action. Check Activity and the Project's results first.

The offline live journey explicitly selects No camera on its simulated bridge,
checks the camera link while Talk stays private, then selects the simulated
camera and clicks Use live camera before switching to playback. Headless
Chromium uses software video encoding for this fixture. The check still requires
a share receipt and decoded frames on the receiving peer. A connected peer
with zero encoded frames fails. This does not qualify the Mac app's encoder.
The chat restart also exercises first entry to Models and return to the same tabs.
