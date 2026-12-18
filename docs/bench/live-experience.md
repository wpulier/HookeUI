# Voice, chat and Blackmagic setup

These twelve checks follow the live interaction audit of 18 December 2026.
Use [the journey instructions](voice-journeys.md#multitasking-and-setup)
to repeat the offline run and the separate provider comparison.

| # | What to try | Expected behavior and evidence |
| --- | --- | --- |
| 1 | Resize during a search | Slow finding, cell outlining and web preparation leave the display queue free. A visible write rechecks the original target and takeover state. The paired controls bench exercises both scheduling modes. |
| 2 | List Tabs or quietly prepare one | A read skips extra pictures. A quiet save checks the saved layout. A visible change checks the current screen report. |
| 3 | Create Results twice, then rename one | The saved ID and selected Tab must agree, including when Studio assigns a suffix. Allow a delayed report to arrive. Dispatch a mutation once. |
| 4 | Request a photo beside a window, then change windows | The original anchor stays fixed. A lost destination leaves the photo in Data. A save-only request opens nothing. |
| 5 | Deliver the same action twice at once | Matching calls share the outcome. Reusing an ID with a different operation or context fails. Retried background calls distinguish an acknowledgement from the final receipt. |
| 6 | Make an image narrower or fit it to the view | Resolve relative size and alignment from Studio measurements. The resulting window handle works for the next call. Say when the viewport limits the size. |
| 7 | Ask for an independent action during a page read | The planner must declare independence. Only eligible reads and targeted window controls overlap, up to three steps. Ordered work and approvals are preserved. A confirmed single display change can finish without another model call. |
| 8 | Try an uncommon Action | On a fresh direct profile, 28 of 122 registry tools are direct. A total of 115 have a direct or think route, covering all 39 Actions panel tools. Three more have voice helpers. Conversation changes, acquisition scheduling and the research cap use chat. |
| 9 | Ask if the camera is live | The read-only tool checks the selected input, checklist, advancing frames and visible stage. Unknown inputs stay unconfirmed. A held request retains its original pointing context with an updated screen note when needed. |
| 10 | Ask about a topic whose first page is unreadable | Try up to three ranked results within one deadline. End on a safety refusal or an explicit failed URL. Attribute the page actually read. Page text cannot establish that a window opened. |
| 11 | Start two Quick researchers and correct only the second | The common single-brief shortcut remains available. Distinct briefs have separate IDs. Replayed calls join the corresponding work. Cancel and reopen by identity. |
| 12 | Speak, interrupt, mute and verify a change | A local activity indicator follows sustained input. Provider acceptance remains separate. Single verified actions use short receipts. The preview score includes absolute quality and the change from baseline. |

The regression cases live in `services/tests/test_live_experience.py`, the
voice adapter and recovery tests, and Studio's `voice.test.ts`.
`make test-interactions` exercises both sides of the Studio connection.

## What the measurements establish

The controls bench alternated 30 pairs on the same Mac, using a 350 ms
scripted search and a 12 ms confirmation. The median wait for the independent
resize fell from 378.6 to 14.6 ms. Its p95 fell from 395.3 to 27.3 ms.
The measured change is queueing time for this fixture. It does not predict
instruction comprehension, provider response time or audio latency.

A separate comparison of capability lookups alternated the full catalogue
and the fresh rows used for context over 30 pairs, with missing and stand-in
keys. Both paths returned identical rows. Median time fell from 17.20 to
7.93 ms. The compact path still evaluates current choices and fallbacks
on every read. It skips rendering the full list of alternative models
and rebuilding the tool definitions.

The Chrome journey exercised a new Project with two worker jobs, typed chat,
two deliveries of a voice action, an actual Studio window and a stalled page
lookup. The window went from 288 to 216 CSS pixels while the lookup waited.
The second ranked page succeeded. The cancelled job and the finished finding
containing the user's note survived a server restart. The provider replies,
web results and researcher computation were scripted. The bridge played
recorded input. The camera check identified playback on the specimen Tab
and withheld a live claim after switching to Results.

## Blackmagic Camera

Use the existing Studio menu to open Camera. Its separate setup page leads
through installation, connection, importing settings and choosing quality.
The walkthrough checks one active step at a time, keyboard navigation,
both QR images, manual download when the settings image fails, reconnection
and the live preview at 1280 and 390 CSS pixels. Bridge responses and the
preview in this walkthrough are fixtures. Scanning the code on an iPhone,
phone streaming and microphone playback need a device pass.

## Release checks

The paid plan reserves typed chat and both Quick researchers as well as voice
and judging. At the recorded bench rates one pass costs at most $6.90 per
provider. An exhausted allocation leaves both live passes unmeasured. Keep
speech timing and provider quality open until authorized runs exist.
