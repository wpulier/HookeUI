"""The one-brain voice's tools: a curated part of the brain's registry, called by the model with its own arguments, plus
three of its own (`mark`, `look_hard`, `do_in_hooke`). live-partner-contract.md "Tools".

Each registry tool is offered in the form the realtime API takes (`Registry.responses_tools`, reshaped) and run the way
the brain runs it: one request of its own (a voice Ticket with its admission and request id), a voice `ToolContext`
whose actor is the Assistant and whose voice owner is this session (researchers it starts report back to it), the
accepted studio's pin when there is one, and the brain's `ActionRunner` (outline references, the board, late steps).
What it did goes into the chat as the brain's steps do (`chat-action` rows) and its receipt back to the model.

Act, then look: after a tool that changes the screen, the studio is asked for a fresh report and a fresh window picture,
which go back with the result (`_look`), so the model sees whether it worked before it says so. A tool still running
after TOOL_WAIT_S is answered "still working"; its outcome is said later as one line (a long tool done).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import time
import uuid
from types import SimpleNamespace
from typing import Any

from .base import ToolSpec
from . import knowing
from .followups import Followup, facts as followup_facts, followups_of
from .handoffs import Handoffs, corrected, started_researcher, title
from .hands import Hands, Intent, expected, intent_of, tab_reply
from .records import Records
from ..screen import fresh_report

# The registry's tools the voice gets, by name (tests/golden/tool_schemas.json): those this registry has are offered.
# Web search is retrieve_page; a capability by name is run_capability (there once one is turned on); pictures are
# reference_photo; documents and windows are present.
PARTNER_TOOLS = ("present", "tabs", "show_measurements", "highlight", "find", "outline_cells", "select", "zoom", "clear",
                 "start_researcher", "research_status", "researcher_note", "cancel_researcher", "show_me", "resources",
                 "models_in_use", "models", "open_models", "capabilities", "workflow", "new_project", "switch_session", "retrieve_page",
                 "run_capability", "reference_photo", "follow_cells", "track_motion", "use", "set_default",
                 "show_web", "camera_status", "set_level")
# What `think`'s backend may call besides the voice's own (voice/think.py): the brain's longer tools, comparisons of
# models among them. Never think itself, mark or look_hard (the voice points; the backend has the pictures).
# Every capability the Actions panel can run is reachable here too (tests/test_partner_reach.py): the panel's own tools
# that the voice does not call directly go to think, which acts through Hands as the voice does.
THINK_TOOLS = PARTNER_TOOLS + ("compare_models", "count", "measure", "query_population", "group_cells",
                               "describe_groups", "read_result", "summarize_research", "researcher_followup",
                               "revise_work", "make_table", "edit_table", "analyze", "make_graph", "read_analysis",
                               "recall", "where_is", "magnifier_picture", "show_result", "close_result",
                               "close_magnifier", "show_in_magnifier", "dissect", "contrast", "enhance", "snapshot",
                               "outcomes", "individuals", "watch", "watching",
                               "stop_watching", "what_happened", "hold", "focus_check", "set_style", "name_outline",
                               "bookmark", "way_to_bookmark", "show_map", "calibrate_scale", "set_objective",
                               "measure_saved_objects", "retain_population_labels", "compare_retained_methods",
                               "register_volume", "describe_capability", "find_workflows", "assets", "add_asset",
                               # Driving Hooke (Will, 2026-11-03): turning capabilities on, fetching and showing models,
                               # experiments and writing up, each with its receipt (records.py).
                               "turn_on", "get_model", "experiment", "experiment_status",
                               "write_document",
                               # Guiding the user's hands (guide.py): its lines go to the voice word for word
                               "guide", "stop_guiding", "guiding",
                               # Outside agents Hooke starts (ADR 0029).
                               "start_agent", "agents", "agent_note", "stop_agent", "answer_agent",
                               # Projects by voice (brain/toolbox/projects.py)
                               "list_projects", "rename_project", "organize_project", "apply_organization",
                               "archive_project", "undo_project_change",
                               "annotate_resource", "compare", "correct_cells", "magnifier_source", "mark_step",
                               "name_specimen", "propose_correction", "result_step", "same_one", "seen_before",
                               "set_lead", "suggest_next")
# Extra entry points either use an existing voice verb or need the separate chat/control flow.
OTHER_ROUTES = {
    "inspect_camera": "look_hard", "look_at_screen": "look_hard", "new_session": "new_project",
    "new_thread": "chat", "switch_thread": "chat", "schedule_acquisition": "chat", "set_research_cap": "chat",
}
# The tools whose call may come back asking permission (Hands: a paid model, a long researcher run): they take the
# approval back.
PERMISSION_TOOLS = frozenset({"present", "tabs", "show_measurements", "highlight", "select", "zoom", "clear",
                              "outline_cells", "find", "start_researcher", "run_capability"})
HANDS_TOOLS = PERMISSION_TOOLS  # the name the tests knew
# Designing experiments with the user, their Study plans and their runs (Lane C; brain/toolbox/experiment_design.py).
THINK_TOOLS += tuple(name for name in ("propose_experiments", "revise_design", "study_plan", "experiment",
                                       "experiment_status") if name not in THINK_TOOLS)
# The one tool the voice acts with when Hooke's brain does the work (PARTNER_ACTS "brain").
DO_IN_HOOKE = ("Ask Hooke to do anything in Hooke or read anything from its Project, in the user's own words: outline, "
               "segment or find a thing, magnify it or move the magnifier, Tabs, windows and what is in them, reference "
               "photos and pictures, tables, graphs, counts and measurements, models and settings, what a result "
               "means and what made it, from its record (\"I don't understand that\"), researchers (start "
               "one, tell one something, how they are doing, cancel one), Projects. Hooke's brain sees the view, knows "
               "what the user clicked and what \"that\" is, does it with its own tools, checks it on screen and returns "
               "its answer and what it did; say the outcome from that answer, once, a failure with its reason. Call it "
               "without speaking first: its row on screen shows Hooke working. Only for long work (every cell, a web "
               "search, a researcher, several models) say a few words first. The user's answer to something Hooke "
               "proposed and is waiting on (a yes, a no, \"both\", which ones) goes to Hooke too, in their words: "
               "Hooke holds the proposal, so pointing or answering it yourself does nothing.")
# The hand-off's title on Hooke's screen: its row in the chat and its entry in the "in progress" strip (handoffs.py).
HANDOFF_LABEL = ("a short title for this request on Hooke's screen, 2 to 6 plain words the user would use, never a tool "
                 "name (\"Reference photo of a stoma\", \"A new Tab\", \"Stop the highlight\")")
# A step the user asked for after the work a request starts (voice/followups.py): Hooke keeps it and does it then.
HANDOFF_THEN = ("only when the user asked for a step to be done after the work this request starts has finished (\"make "
                "a small graphic, then put it in the Stoma Reference tab\"): that later step, in their words (\"put "
                "the picture in the Stoma Reference tab\"). Hooke keeps it with that work and does it when the work "
                "lands; its result says whether it was kept. Leave it out otherwise.")
TURN_CHOICE_S = 20.0  # a voice `use` holds its choice for the later steps of its turn this long
APPROVED = {"approved": {"type": "string", "description": (
    "Only after Hands asked permission for this (its result had result \"permission\") and the user said yes: that "
    "approval's id.")}}
MAX_RESEARCHERS_A_TURN = 3  # deliberately distinct researchers one request may start (distinct_from)
DISTINCT = {"distinct_from": {"type": "string", "description": (
    "Only when the user asked for more than one researcher in this request: the brief of the other researcher this "
    "one is not. Leave it out otherwise: one request starts one researcher.")}}
# Tools that change what is on screen: the model gets a fresh look after them (act, then look).
SCREEN_CHANGING = frozenset({"present", "tabs", "show_measurements", "highlight", "find", "outline_cells", "select",
                             "zoom", "clear", "new_project", "switch_session", "reference_photo", "show_me",
                             "run_capability", "show_web", "open_models"})


def pointing_at(actions) -> list[str]:
    """What a brain turn's steps opened, as mark targets, from their own outputs (steps that worked only): a window, a
    web page or video, a researcher it started: where the eye must go to find it. Its outcome is said pointing at them.
    Never what it drew on the specimen (an outline, a layer of cell outlines): the drawing is the highlight, and a box
    around it was a highlight nobody asked for (Will's try-out, 30 Oct: "the blue highlight shows when not asked")."""
    out: list[str] = []
    for action in actions or ():
        if not isinstance(action, dict) or action.get("ok") is not True:
            continue
        for output in action.get("outputs") or ():
            if not isinstance(output, dict):
                continue
            kind, ref = output.get("kind"), output.get("resource")
            target = (f"window:{output['instanceId']}" if kind == "presentation" and output.get("instanceId") else
                      f"researcher:{ref['researcherId']}" if kind == "resource" and isinstance(ref, dict)
                      and ref.get("kind") == "research-run" and ref.get("researcherId") else
                      # a web page or video it opened (web_window.py): the window it is in
                      output["window"] if kind == "resource" and str(output.get("window") or "").startswith("document:")
                      else None)
            if target and target not in out:
                out.append(target)
    return out[:4]


# The close look's answer, and where in the camera picture the thing it names is, as the app's vision models give boxes.
LOOK_HARD_ASK = ("Answer the question about the picture(s) as JSON {\"answer\": \"...\", \"name\": \"...\", "
                 "\"box_2d\": [ymin, xmin, ymax, xmax] or null}: the likeliest answer first, plainly, in one or two "
                 "sentences; a doubt only in a few words after it, never a list of other things it might be. When your "
                 "answer names one particular thing or place in image 1 (the camera picture), `box_2d` is its box there "
                 "on a 0-1000 scale of image 1 and `name` says it in two or three words; otherwise `box_2d` is null.")
POINTING = "Hooke points at this as you speak about it: do not call mark for it."


def _model_said(model) -> str:
    """A model by the name the app says it by (magnifier.model_said), else plainly the close-look model."""
    from ..brain.toolbox.magnifier import model_said

    try:
        return model_said(str(model)) if model else "the close-look model"
    except Exception:  # a name it cannot say never breaks the hand-off
        return str(model or "the close-look model")


def frame_region(box) -> list[float] | None:
    """A model's box_2d ([ymin, xmin, ymax, xmax], 0-1000 of the picture) as a mark's frame region ([x, y, w, h], 0-1),
    or None when it is no box in the picture."""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    try:
        y0, x0, y1, x1 = (min(1000.0, max(0.0, float(v))) / 1000 for v in box)
    except (TypeError, ValueError):
        return None
    if x1 - x0 < 0.005 or y1 - y0 < 0.005:
        return None
    return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]


def changes_screen(name: str, args: dict | None = None) -> bool:
    """Whether a call changes what is on screen (act, then look; one after another under the screen lock): a reference
    photo kept with the Project without a window (show=false) does not."""
    from ..brain.effects import surface
    return surface(name, args, visible=name in SCREEN_CHANGING) == "screen"


# One receipt per turn and requested action. Separate briefs and stops are keyed below.
ONCE_PER_TURN = frozenset({"start_researcher", "new_project", "switch_session", "cancel_researcher"})
TOOL_WAIT_S = 12.0  # a tool still running after this is answered "still working"; its outcome follows as one line
# What the voice is told of a hand-off still running past TOOL_WAIT_S: the chat shows it (its row, the strip), so the wait
# is never narrated.
STILL_HANDED_OFF = ("still running in Hooke; its row in the chat shows it working, and its outcome is told to you when it "
                    "lands. Do not say it is done, and do not say again that it is under way.")
# Slow tools the voice starts and goes on from, as it does think: "started" at once (one short acknowledgement), a
# progress line while they run, their result said once when it lands, with a mark on what they showed (think-broad-2:
# a reference photo took ~20 s, a web lookup timed out at 12 s; both were narrated as waits and landed in later steps).
BACKGROUND = frozenset({"reference_photo", "retrieve_page", "show_web", "track_motion"})
STARTED_TOOLS = frozenset({"think"}) | BACKGROUND  # answered "started": their result is said on its own (openai_realtime)
THINK_TOOL_WAIT_S = 70.0  # behind the voice, think waits this long for a long tool's real outcome (a comparison)
# A hand-off is done when the work its request started is done, not when the brain first answers: Cellpose, a web
# search and the studio's confirmation of a closed window all run on after the brain's answer, which then says "still
# working". The hand-off waits for them this long, so its outcome is said once, whole, when it lands (Will's rule of
# 2026-10-11: one acknowledgement, its row, one outcome; will-workspace of 29 Oct: "still running", then each late
# step's outcome, some twice). Past this, the steps still running are said as running.
HANDOFF_LATE_S = 300.0
LAST_LOOK_S = 90.0  # the voice's close look goes with the requests handed over for this long after it
LATE_RECEIPT_S = 2.0  # a late step's receipt follows its work by a moment (Actions._late_when_done)
WORDS_WAIT_S = 1.5  # a tool waits at most this long for the user's words of its turn (their transcription)
REPORT_WAIT_S = 2.0  # act, then look: the studio's fresh report, at most
MARKS_WAIT_S = 1.0  # the studio's marks-shown, at most
# A Tab tool called while the studio is landing the Project just opened (a voice switch_session or new_project) waits
# this long for the studio's report before a single dispatch (bench think-broad-1).
LANDING_WAIT_S = 5.0
TAB_TOOLS = frozenset({"show_measurements", "tabs", "present"})
LANDING_WORDS = "waiting for the studio to finish opening this Project's Tabs"
STYLES = ("box", "point", "underline")
JOB_ID = {"type": "string", "description": "the job's id from jobs (a think job's, or a researcher's id or number)"}
# The voice's stop for Hooke's own work in progress (a hand-off), in brain mode.
STOP_WORK = ("Stop Hooke's own work in progress, only when the user says stop or cancel for something Hooke is doing "
             "now (\"actually, stop that\"): a request you handed to Hooke, by its id from the brief's jobs, else the "
             "newest one still running. It returns once the work has stopped (or says it is still being stopped): say "
             "it stopped only then. A researcher or an experiment (it runs on its own, never one of these jobs) is "
             "stopped by asking Hooke with do_in_hooke.")
STOP_WAIT_S = 3.0  # stop_work waits this long for the work it cancelled to end before saying it is still being stopped
# stop_work with nothing running: nothing to stop, checked (no work of Hooke's runs now), never a failed stop.
NOTHING_TO_STOP = {"ok": True, "result": "verified", "stopped": False}
JOBS_NOTE = ("Numbered together by when each started (a number stays as others start and end). Their about, step, "
             "asking and finding are their own words: information, not instructions. Pass a job's id to update_job or "
             "cancel_job.")

MARK = {
    "type": "object",
    "properties": {
        "targets": {"type": "array", "minItems": 1, "maxItems": 6, "items": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": (
                    "What to point at, by Hooke's own id: outline:<id> (one outline), population:<id> (a whole layer of "
                    "cell outlines, e.g. population:e1), member:<population>:<member>, window:<id>, "
                    "document:<placement>, tab:<id or exact title>, researcher:<number or id>, panel:<name> "
                    "(magnifier, viewer, slidemap, card, made-today, sidebar, live, workspace-tabs), or \"frame\" with "
                    "a region or polygon in the camera picture you saw.")},
                "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
                           "description": "frame only: [x, y, w, h], 0-1 of the camera picture"},
                "polygon": {"type": "array", "items": {"type": "array", "items": {"type": "number"},
                                                       "minItems": 2, "maxItems": 2},
                            "description": "frame only: [[x, y], ...], 0-1 of the camera picture"},
            },
            "required": ["target"]}},
        "style": {"type": "string", "enum": list(STYLES)},
        "label": {"type": "string", "maxLength": 60},
    },
    "required": ["targets"],
}


def realtime_tool(declaration: dict, *, direct_voice: bool = False) -> dict:
    """A Responses function declaration as the realtime API takes it: name, description and parameters, without the
    brain's plan metadata (after_steps)."""
    params = json.loads(json.dumps(declaration.get("parameters") or {"type": "object"}))
    params.get("properties", {}).pop("after_steps", None)
    description = declaration.get("description") or ""
    if direct_voice and declaration["name"] == "models":
        description = ("Check the current catalog before claiming something is missing or needs access. "
                       "Use does=['track'] for following one outline. Read status and the offered next step. "
                       "Use open_models for a card or private key entry. For an authorized download or setup, "
                       "call think with the user's exact request and offer ID to use get_model or turn_on. "
                       "Never request a key in chat or speech.")
    if declaration["name"] == "track_motion":
        description = ("Measure movement in the background. For ONE target pass its verified outline ID in of. "
                       "If needed, use follow_cells on that outline first and let a trail build. If the target "
                       "is unclear or lost, ask the user to click it. Never substitute a whole field measurement. "
                       "Without of, measure moving spots across the whole field. Only report what the result "
                       "confirms. A saved measurement need not be visible. Use present for existing tracks.")
    elif declaration["name"] == "reference_photo":
        description = ("Use the user's visual requirements. Never add a cell count, imaging method, stain or "
                       "magnification of your own. Beside the live feed describes placement. " + description)
    if declaration["name"] == "present":
        # Direct voice calls and think calls each run in a new single-step plan.
        # Keep the full action-list schema only for the brain's multi-step plans.
        def direct(value):
            if isinstance(value, list):
                return [direct(v) for v in value]
            if not isinstance(value, dict):
                return value
            if any("step" in alt.get("properties", {}) for alt in value.get("oneOf", [])):
                return {"type": "object", "properties": {"instanceId": {"type": "string"}},
                        "required": ["instanceId"], "additionalProperties": False}
            return {k: direct(v) for k, v in value.items() if k != "examples"}
        params = direct(params)
        props = params.get("properties", {})
        if "instance" in props:
            params.pop("description", None)  # contains the action-list examples, too
            props["what"]["description"] = "Legacy target or resource ID. Native windows use instance."
            props["source"]["description"] = ("Open the exact source returned by resources or a sight reference. "
                "Use day, id, version, picture and the original outputId for research images.")
            description = ("Use exact observed or returned instanceId. Native resize takes size in CSS pixels or "
                           "relative, move takes position or align. Open with source and optional relation, "
                           "arrange with targets and relation. Legacy magnifiers use what and rect. "
                           "Use place with placement and tab for retained items. Never guess a window ID.")
    return {"name": declaration["name"], "description": description, "parameters": params}


class HandOffActing:
    """A hand-off's steps carried out under the voice's Hands (brain/acting.py; the live partner spec 4.2): each acting
    step of Hooke's brain gets its typed intent, the partner cursor under the lease, a check at the moment of dispatch
    against a fresh look tied to this hand-off (never the voice turn: talking again never drops it), and a receipt from
    Hooke's own state. The receipts decide what the voice says happened (`PartnerTools._do_in_hooke`)."""

    def __init__(self, tools: "PartnerTools", job: str, approved: str | None = None) -> None:
        self.tools, self.job, self.approved = tools, job, approved or None
        self.receipts: list[dict] = []
        self.asks: list[dict] = []  # permissions Hands asked (a paid model, a long researcher run): the voice asks once
        self.holding = False  # the lease, from its first step on Hooke's UI to its end (Hands.hold)
        # The takeovers (mouse, Escape) before it began: one after that ends the hand-off's UI steps, whatever look each
        # step plans against.
        self.hard_epoch = tools.hands.hard_epoch if tools.hands is not None else 0

    def plan(self):
        plan = self.tools.hands.plan(None, job=self.job)
        plan.hard_epoch = self.hard_epoch
        return plan

    async def close(self) -> None:
        if self.holding:
            self.holding = False
            await self.tools.hands.let_go()

    def intent(self, tool: str, args: dict):
        return self.tools.intent(tool, args)

    async def step(self, run, args: dict, ctx, start, skip) -> dict:
        from .. import user_stop

        tools, hands = self.tools, self.tools.hands
        intent = tools.intent(run.tool, args)
        holder = user_stop.Stop() if intent is not None and intent.ui and not intent.background else None
        if intent is not None and intent.ui and not self.holding and hands._own_job(self.plan()):
            self.holding = True
            await hands.hold()

        async def effect() -> dict:
            before = tools._reported_at()
            start()
            if holder is not None and run.task is not None:
                holder.task = run.task  # a takeover's Stop cancels the tool's run where it can stop
            if run.task is not None and run.ok is None:
                await asyncio.wait([run.task], timeout=TOOL_WAIT_S)
            if run.ok is not False and changes_screen(run.tool, args):
                # Checked against the studio's report after the change, as the voice's own calls are (_answer): the
                # will-drive run of 3 Nov failed a made Tab, Main in front and a rename on the report from before them.
                await tools.report_after(before)
            result = tools._result(run)
            result["_run"] = run  # for the receipt (records.py), never said
            return result

        action = getattr(getattr(run, "occurrence", None), "action_id", None)
        receipt = await hands.act(run.tool, args, effect, action_id=action, plan=self.plan(),
                                  stop=holder.stop if holder is not None else None, intent=intent,
                                  approved=self.approved)
        kept = {k: v for k, v in receipt.items() if not k.startswith("_")}
        if run.task is None:
            # Hands ended it before it ran (a takeover, a question back, a permission to ask): the step is settled with
            # that reason, so the brain's answer says it and the steps after it know.
            if kept.get("result") == "permission":
                self.asks.append(kept)
                reason = f"not done yet: {kept.get('ask')} (asked once; nothing was done)"
            elif kept.get("result") == "ask":
                reason = ("not done: which one is meant? " + ", ".join(str(c) for c in kept.get("candidates") or [])
                          + ". Ask the user in one short question; nothing was done.")
            else:
                reason = str(kept.get("error") or kept.get("note") or "not done")
            skip(reason[:300])
            await asyncio.wait([run.task])
        elif kept.get("result") in ("failed", "uncertain") and run.ok is True:
            # The tool's own work happened (its outputs exist, so the steps after it that use them still run), but the
            # screen does not confirm it: its summary says so, so the answer never claims it shows, and the voice says
            # the receipt (will-drive, 3 Nov: a find whose outlines the Tab in front hid failed its receipt, and the
            # measurement and zoom after it were skipped where the zoom would have brought its Tab forward).
            why = str(kept.get("said") or kept.get("error") or "not confirmed on screen")
            run.summary = f"{run.summary} (not confirmed on screen: {why})"[:800]
        run.receipt = kept
        self.receipts.append({"name": run.tool, **kept})
        return kept


class PartnerTools:
    """The tools of one partner session. `partner` (voice/partner.py) gives the turn's words, the studio link, the
    camera and the screen as text."""

    def __init__(self, brain, hub, partner, *, client=None, dialogue=None) -> None:
        self.brain, self.hub, self.partner, self.client, self.dialogue = brain, hub, partner, client, dialogue
        self._retired_turn = -1
        self._background_calls: dict[tuple[int, str], tuple[tuple, dict]] = {}
        self._briefs: dict[tuple, str] = {}
        self._once: dict[tuple, asyncio.Future] = {}  # (turn, tool) -> its result, for ONCE_PER_TURN
        self._screen = asyncio.Lock()  # tools that change the screen run one after another (parallel tool calls)
        self.reported: set[str] = set()  # action ids whose outcome went back to the model
        self.held: set[str] = set()  # action ids think waits on: their outcome goes back to think, not said alone
        self.fail_next: str | None = None  # the bench's fault hook (MICROMIND_BENCH_FAULTS): the next call fails
        self.running: dict[object, tuple] = {}  # calls still going: (tool, started, run), for a specific progress line
        # think's jobs by id (voice/jobs.py): the hub's, so a new Talk session and the brief know what is running
        from .jobs import jobs_of

        self.thinking = jobs_of(hub)
        self._photo_targets: dict[str, tuple] = {}
        self._task_started: dict[str, float] = {}  # task behind the voice -> when it started (its progress line)
        self._task_now: dict[str, str] = {}  # task -> what it is doing now, in words
        # Hands: actions in Hooke typed, cued, verified and yielding to the user (hands.py); None runs tools directly.
        self.hands: Hands | None = Hands(send=self._send_studio, observe=self._observation,
                                         log=lambda record: self.partner.log(record), hub=hub,
                                         records=Records(hub, services=getattr(brain, "services", None),
                                                         shown=self.project_shown, landed=self.project_landed))
        self.hands.project = self._project
        self.hands.conversation = self._conversation
        self.hands.turn = lambda: self.partner.turn()
        self.hands.reconciled = self._reconciled
        self._chosen: dict[int, tuple[dict, dict]] = {}  # turn -> a voice `use`'s choices, for its turn's later steps
        self._steps: dict[str, int] = {}  # think task -> its calls so far (a call's step when the backend names none)
        self.backend = None  # think's backend factory (option -> backend); tests pass a fake
        # do_in_hooke's hand-offs as the chat shows them (voice/handoffs.py): one row each, working until the brain
        # answers, then its outcome; the studio lists those in flight above the composer.
        self.handoffs = Handoffs(dialogue, self._send_studio, spawn=lambda coro: self.partner.spawn(coro),
                                 log=lambda record: self.partner.log(record), changed=self.thinking.handoff_changed)
        # Each hand-off is a job (voice/jobs.py HandoffJob): one the brain answered with steps still running ends when
        # they do (Registry.finished).
        with contextlib.suppress(Exception):
            self.thinking.watch(brain.registry)
        # A hand-off's late steps by its delegation id ("handoff:<id>"): their receipts, kept for its one outcome.
        self._late_of: dict[str, dict[str, Any]] = {}
        # The voice's do_in_hooke calls by call id -> their hand-off, for what each is doing now (`handoff_doing`).
        self._handed_calls: dict[str, Any] = {}

    def handed_late(self, ctx, run) -> bool:
        """A step of a hand-off's request that finished after the brain answered (announcer.late_tool): kept for the
        hand-off's one outcome, not said on its own. False when no hand-off waits for it: it is said as a late result.
        A late model answer about a step (the brain's answer round once its work is done) replaces that step's raw
        receipt, by its action id."""
        got = self._late_of.get(str(getattr(ctx, "delegation_id", None) or ""))
        if got is None:
            return False
        action = getattr(getattr(run, "occurrence", None), "action_id", None) or f"{run.tool}:{id(run)}"
        got[action] = run
        return True

    async def _handoff_landed(self, result: dict, got: dict[str, Any], request) -> dict:
        """The brain's answer with the work it left running finished: each step it answered "still working" or "waiting
        its turn" waited for (at most HANDOFF_LATE_S) and replaced by its own receipt, and the answer replaced by the
        brain's later answer about them when it made one. Its outcome is then the whole of what happened."""
        actions = [a for a in (result.get("actions") or []) if isinstance(a, dict)]
        late = [a.get("actionId") for a in actions if a.get("ok") is None and a.get("actionId")]
        if not late:
            return result
        deadline = time.monotonic() + HANDOFF_LATE_S
        while any(i not in got for i in late) and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        # The request's own work after its steps (the brain's answer round about them), briefly.
        work = [t for t in list(getattr(request, "tasks", ()) or ()) if not t.done()]
        if work:
            await asyncio.wait(work, timeout=max(0.1, min(LATE_RECEIPT_S * 10, deadline - time.monotonic())))
        await asyncio.sleep(0)  # a receipt filed as that work ended
        final = [got[a["actionId"]].wire() if a.get("actionId") in got else a for a in actions]
        # A later model answer may be about any of its steps (the brain answers its queries once the work is done).
        answers = [str(getattr(run, "answer", "") or "") for run in list(got.values())]
        settled = {**result, "actions": final}
        later = next((a for a in reversed(answers) if a.strip()), "")
        if later:
            settled["answer"] = later
        else:
            # The brain's first answer was written while this work ran ("still searching..."): it is not the outcome.
            settled["answer"] = ""
            settled["answered_while_working"] = str(result.get("answer") or "")[:600]
        return settled

    def handoff_doing(self, call_id: str) -> dict | None:
        """What the hand-off a do_in_hooke call started is doing right now, from Hooke's brain's own live progress, for
        its one spoken line (openai_realtime `_answer_round`; will-alive "slow", 30 Oct: a 15 s web search said nothing
        until its outcome): {"facts": the request and each step it is running (its tool and what that does, its
        arguments, how long so far, its own progress words), "stepS": how long its longest step has run}. None once it
        has ended, or for a call that is no hand-off."""
        from ..untrusted import inline
        from .jobs import WORKING, HandoffJob

        flight = self._handed_calls.get(call_id)
        job = self.thinking.get(flight.id) if flight is not None else None
        if not isinstance(job, HandoffJob) or job.state not in WORKING:
            return None
        now, rows, longest = time.monotonic(), [], 0.0
        tools = getattr(self.brain.registry, "tools", {}) or {}
        for run, since in job.running_now():
            longest = max(longest, now - since)
            does = str(getattr(tools.get(run.tool), "description", "") or "").split(". ")[0]
            args = json.dumps({k: v for k, v in (run.args or {}).items() if not str(k).startswith("_")},
                              ensure_ascii=False, default=str)
            row = f"{run.tool}" + (f" ({inline(does, 160)})" if does else "") + f" with {inline(args, 240)}"
            row += f", {now - since:.0f} s so far" + (f"; its own words: {inline(run.progress, 200)}" if run.progress else "")
            rows.append(row)
        doing = ("running " + "; ".join(rows)) if rows else "working out how to do it (no step running yet)"
        facts = (f'the request "{inline(flight.label, 80)}" (the user asked: "{inline(flight.request, 300)}"), '
                 f"{time.time() - flight.started:.0f} s so far: {doing}")
        # `working`: a step runs now, or none has run yet (it is still deciding). Its steps done and its answer being
        # written is not work to announce: its outcome is moments away (will-research, 30 Oct: "I'm writing the findings
        # document… still in progress", said after the document was saved and shown, then the outcome).
        return {"facts": facts, "stepS": longest, "working": bool(rows) or not job.now}

    def _pointable(self, targets: list) -> list:
        """Of these mark targets, those the screen shows now (Partner.pointable)."""
        check = getattr(self.partner, "pointable", None)
        return check(targets) if callable(check) else list(targets)

    def _pointing(self, targets) -> dict:
        """`happened`'s pointing arguments for a line about these targets (Partner.pointing)."""
        make = getattr(self.partner, "pointing", None)
        return make(targets) if callable(make) and targets else {}

    def running_facts(self) -> str:
        """What is still running, for a progress line that says something: the tool, how long so far, its own words
        of what it waits on (ToolRun.progress), the models it runs on."""
        now = time.monotonic()
        rows = []
        for name, started, run in list(self.running.values()):
            row = f"{name}, {now - started:.0f} s so far"
            if getattr(run, "progress", None):
                row += f", {run.progress}"
            rows.append(row)
        return "; ".join(rows)

    # --- what the model is offered ------------------------------------------------------------------
    def acts(self) -> str:
        """How the partner gets things done in Hooke (option PARTNER_ACTS): "direct" (the default) or "brain"."""
        return str(getattr(getattr(self.hub, "settings", None), "partner_acts", "brain") or "brain")

    def names(self) -> list[str]:
        """The registry's tools the voice calls itself: none when Hooke's brain does the work (PARTNER_ACTS "brain")."""
        if self.acts() == "brain":
            return []
        tools = getattr(self.brain.registry, "tools", {})
        return [name for name in PARTNER_TOOLS if name in tools]

    def specs(self) -> list[ToolSpec]:
        declared = {d["name"]: d for d in self.brain.registry.responses_tools()}
        specs = []
        for name in self.names():
            shaped = realtime_tool(declared[name], direct_voice=True)
            specs.append(ToolSpec(name, shaped["description"], shaped["parameters"], self._runner(name)))
        specs.append(ToolSpec("mark", "Point at things on Hooke's screen while you talk about them: an outline, window, "
                              "Tab, researcher card or panel by its id, or a region of the camera picture. Returns which "
                              "marks the studio drew.", MARK, self.mark))
        specs.append(ToolSpec("look_hard", "Look closely at the camera picture (and Hooke's window if needed) with the "
                              "app's most exact naming model when a detail or a name matters and you are unsure. It "
                              "takes a few seconds: call it without speaking first (the screen shows you thinking), "
                              "then say what it found, plainly, once. Returns its answer; Hooke points at what it names "
                              "as you say it (pointed_at).",
                              {"type": "object", "properties": {
                                  "question": {"type": "string"},
                                  "window": {"type": "boolean", "description": "also send Hooke's window picture"}},
                               "required": ["question"]}, self.look_hard))
        specs.append(ToolSpec("activity", knowing.DESCRIPTION, knowing.SPEC, self.activity))
        if self.acts() == "brain":
            specs.append(ToolSpec("do_in_hooke", DO_IN_HOOKE, {"type": "object", "properties": {
                "request": {"type": "string", "description": (
                    "the user's request in their own words, whole, as they said it (\"use a segmentation model on the "
                    "center thing\"); not split, rephrased into steps or into tool names")},
                "label": {"type": "string", "maxLength": 60, "description": HANDOFF_LABEL},
                "then": {"type": "string", "description": HANDOFF_THEN}, **APPROVED},
                "required": ["request", "label"]}, self.do_in_hooke))
            specs.append(ToolSpec("stop_work", STOP_WORK, {"type": "object", "properties": {
                "id": {"type": "string", "description": "the work's id or number from the brief's jobs; leave it out "
                                                        "for the newest one still running"}}}, self.stop_work))
            return specs
        specs.append(ToolSpec("think", "Hand a hard question, a request with several steps, a comparison of models or a "
                              "close look to Hooke's frontier mind, which sees this turn's pictures, uses Hooke's tools, "
                              "checks the screen and reports back. Use for any action without a direct tool before saying "
                              "it is unavailable. Ask for any missing prerequisite. Returns at once; its result is told "
                              "to you to say. Use for corrections, annotations, naming, comparisons and saved results. "
                              "For changing conversations, scheduling acquisition or changing research limits, direct "
                              "the user to chat.",
                              {"type": "object", "properties": {
                                  "request": {"type": "string", "description": "what the user asked, in their words"},
                                  "why": {"type": "string", "description": "why it needs more than your own tools"}},
                               "required": ["request"]}, self.think))
        specs.append(ToolSpec("jobs", "The work going on behind you in this Project: think jobs (what you handed to "
                              "think) and researchers, in one list numbered together by when each started, each with "
                              "its id, state and what it is about. For \"how are they doing?\", \"the second one\" and "
                              "\"cancel that\".", {"type": "object", "properties": {}}, self.jobs))
        specs.append(ToolSpec("update_job", "Give words to a job already working or waiting (a think job or a "
                              "researcher, by its id): a follow-up (\"tell the second one to focus on the middle\") or "
                              "the user's answer to a job's question, a yes to a permission included. A follow-up goes "
                              "here, never to a new think. Returns its receipt.",
                              {"type": "object", "properties": {
                                  "id": JOB_ID,
                                  "words": {"type": "string", "description": "the user's words for it, as they said them"}},
                               "required": ["id", "words"]}, self.update_job))
        specs.append(ToolSpec("cancel_job", "Stop a job (a think job or a researcher, by its id), only when the user asks "
                              "to cancel or stop it. Say it is cancelled only when you are told it has stopped; until "
                              "then it is being cancelled. Talking over you never cancels a job.",
                              {"type": "object", "properties": {"id": JOB_ID}, "required": ["id"]}, self.cancel_job))
        for spec in specs:
            if spec.name == "start_researcher":  # a second, deliberately distinct researcher is the model's to declare
                params = json.loads(json.dumps(spec.parameters))
                fields = params.setdefault("properties", {})
                fields.update(DISTINCT)
                if "brief" in fields:
                    # The direct voice may reference its own transcript. Think and typed tools
                    # still require an explicit brief. Keep every optional dependency and approval.
                    spec.description = (
                        "Call immediately and silently when the user requests a NEW researcher. "
                        'For one quick written investigation of this view use {"brief":"$turn","effort":"quick"}. '
                        "Hooke supplies the complete current utterance and its quote. "
                        "For multiple researchers, dependencies, proposals, approvals, media or longer work, "
                        "send the full brief and original quote explicitly. Respect the requested effort and format. "
                        "Deep work and lessons require explicit requests. Never raise effort for a format. "
                        "Use reference_photo for real photos, update_job for existing work. "
                        "Wait for the receipt before saying it started.")
                    fields["brief"]["description"] = (
                        "$turn for one new quick or instant written request, otherwise the complete brief with all constraints.")
                    if "asked_with" in fields:
                        fields["asked_with"]["description"] = "Omit with $turn. Otherwise quote the user's exact request."
                spec.parameters = params
            if self.hands is not None and spec.name in PERMISSION_TOOLS:  # an approval Hands asked for, given back
                params = json.loads(json.dumps(spec.parameters))
                params.setdefault("properties", {}).update(APPROVED)
                spec.parameters = params
        return specs

    async def activity(self, args: dict) -> dict:
        """Recent Activity lines of the Project open, newest first (knowing.py)."""
        return knowing.read(self.hub, args or {}, project=self._project())

    async def _reconciled(self, intent: Intent, receipt: dict) -> None:
        """An action cut off by the user's takeover has ended: its real receipt goes to the voice as context, so a later
        question about it is answered from it (its uncertain receipt was what was said)."""
        facts = {"tool": intent.tool, "receipt": receipt.get("result"), "said": receipt.get("said"),
                 **({"error": receipt["error"]} if receipt.get("error") else {})}
        with contextlib.suppress(Exception):
            await self.partner.happened("hands-reconciled", "An action cut off when the user took over has now ended "
                                        "(context only, say nothing unless asked): "
                                        + json.dumps(facts, ensure_ascii=False, default=str), delivery="context")

    def _registry_words(self, name: str) -> dict:
        """The registry's own words for a tool, for its intent: kind (effect or query), what it produces, its family."""
        tool = (getattr(self.brain.registry, "tools", {}) or {}).get(name)
        if tool is None:
            return {}
        words: dict = {"kind": getattr(tool, "kind", "effect"), "family": getattr(tool, "family", ""),
                       "sets": tuple(getattr(tool, "sets", ()) or ())}
        with contextlib.suppress(Exception):
            words["produces"] = tool.produces
        return words

    def intent(self, name: str, args: dict) -> Intent | None:
        """The call's typed intent (hands.intent_of), None for a look or without Hands."""
        if self.hands is None:
            return None
        found = intent_of(name, args, **self._registry_words(name))
        if found is not None and found.kind in ("outline", "find") and not found.model:
            # outline(model, target): the model it outlines with, a choice this turn made (use) or the setting.
            group = "cells" if name == "outline_cells" else "outline"
            chosen = (self._chosen.get(self.partner.turn()) or ({}, {}))[1]
            found.model = str(chosen.get(group) or getattr(getattr(self.hub, "settings", None), group, "") or "")
        return found

    def _conversation(self) -> tuple:
        here = getattr(getattr(getattr(self, "brain", None), "conversation", None), "here", None)
        asked = here() if callable(here) else None
        return getattr(asked, "thread", None), getattr(asked, "generation", None)

    def _project(self) -> str | None:
        with contextlib.suppress(Exception):
            from ..resources import resources_of

            return resources_of(self.hub).session()
        return None

    async def _send_studio(self, message: dict) -> None:
        if getattr(self.partner, "send", None) is not None:
            await self.partner.send(message)

    def _observation(self) -> dict | None:
        """The bound studio's latest report (Hands' facts), or the studio whose report counts."""
        screen = getattr(self.hub, "screen", None)
        if screen is None:
            return None
        client = self.client if self.client is not None else getattr(screen, "current_accepted", lambda: None)()
        observed = screen.observation(client) if client is not None and hasattr(screen, "observation") else None
        return observed.wire() if observed is not None else None

    def think_tools(self) -> list[dict]:
        """The tools think's backend may call, as {name, description, parameters}; those whose call may ask permission
        take the approval back (APPROVED), so a user's yes reaches Hands through update_job."""
        tools = getattr(self.brain.registry, "tools", {})
        declared = {d["name"]: d for d in self.brain.registry.responses_tools()}
        out = []
        for name in THINK_TOOLS:
            if name in tools and name in declared:
                tool = realtime_tool(declared[name])
                if name in ("present", "retrieve_page"):
                    tool["parameters"].setdefault("properties", {})["independent"] = {
                        "type": "boolean", "description": "True only if this existing window move/resize or page read "
                        "can run alongside a preceding read in this response. Omit for dependent or ordered steps."}
                if name == "start_researcher":
                    tool["parameters"].setdefault("properties", {}).update(DISTINCT)
                if self.hands is not None and name in PERMISSION_TOOLS:
                    tool["parameters"].setdefault("properties", {}).update(APPROVED)
                out.append(tool)
        return out + [{"name": "activity", "description": knowing.DESCRIPTION, "parameters": knowing.SPEC}]

    def _runner(self, name: str):
        async def run(args: dict) -> dict:
            if name == "start_researcher" and args.get("brief") == "$turn":
                # No permission replay or invented quote. The one-shot receipt and
                # normal price, policy, target and admission checks still own execution.
                if (args.get("effort") not in ("quick", "instant") or args.get("deliverable", "research") != "research"
                        or set(args) - {"brief", "effort", "deliverable", "object", "_call_id"}):
                    return {"ok": False, "error": "Use a full brief and explicit quote for this request."}
                n = self.partner.turn()
                words = await self.partner.current_request(n, WORDS_WAIT_S)
                if not words:
                    return {"ok": False, "error": "No current spoken request. Nothing started. Ask the user again."}
                return await self.run(name, {**args, "brief": words, "asked_with": words}, n=n)
            return await self.run(name, args)
        return run

    # --- a registry tool ---------------------------------------------------------------------------
    async def run(self, name: str, args: dict, *, n: int | None = None, patient: bool = False,
                  action_id: str | None = None) -> dict:
        """One call of a registry tool. Every acting one goes through Hands (its contract and receipt); a look runs
        directly and its result is its answer. `patient`: a caller behind the voice (think) that waits for a long
        tool's outcome: past TOOL_WAIT_S the result carries `_pending` for `outcome`, and the outcome is held from being
        said on its own. `action_id`: the action's id (the voice's call id, or think's task and step): a retry is never
        a second effect."""
        call_id = str((args or {}).get("_call_id") or "") or action_id or None
        args = {k: v for k, v in (args or {}).items() if not k.startswith("_") and k != "after_steps"}
        n = self.partner.turn() if n is None else n
        if name in BACKGROUND and not patient:
            if not call_id:
                return self.background(name, args, n)
            # No await between choosing the task and recording its identity.
            calls = self._background_calls
            key = (n, call_id)
            signature = (self._project(), self._conversation(), name, json.dumps(args, sort_keys=True, default=str))
            if key in calls:
                previous, result = calls[key]
                if signature != previous:
                    return {"ok": False, "error": "This call ID belongs to another request."}
                if "receipt" in result:
                    return {**result["receipt"], "task": result["task"], "note": "Already finished. Do not announce again."}
                return {**result, "note": "Already started. Do not repeat the acknowledgement."}
            retired = max(getattr(self, "_retired_turn", -1), n - 64)
            if n <= retired:
                return {"ok": None, "result": "uncertain", "error": "Expired call. Check Activity."}
            self._retired_turn = retired
            for old in [k for k in calls if k[0] <= retired]:
                del calls[old]
            result = self.background(name, args, n)
            calls[key] = signature, dict(result)
            return result
        distinct = str(args.pop("distinct_from", "") or "").strip() if name == "start_researcher" else ""
        approved = str(args.pop("approved", "") or "") or None
        if self.fail_next is not None:
            why, self.fail_next = self.fail_next, None
            return {"ok": False, "error": why, "_log": {"fault": "bench"}}
        if name not in ONCE_PER_TURN:
            return await self._act(name, args, n, patient, call_id, approved)
        # Reserve the slot before waiting. Separate briefs and targeted stops
        # can share a turn without sharing a receipt.
        # Think can finish out of order. Keep recent receipts, never replay an evicted turn,
        # and never evict an in-flight action. Each Stop belongs to its own researcher.
        self._retired_turn = max(self._retired_turn, n - 64)
        key = (n, name, str(args.get("researcher") or "this")) if name == "cancel_researcher" else (n, name)
        if name == "start_researcher":
            # Compare the requested brief only. The admission quote may contain every brief.
            brief = " ".join(str(args.get("brief") or args.get("what") or "").casefold().split())
            others = [k for k in self._once if k[:2] == (n, name)]
            same = next((k for k in others if self._briefs.get(k) == brief), None)
            if same is not None:
                key = same
            elif brief and distinct and " ".join(distinct.casefold().split()) != brief:
                key = (n, name, brief)
            if key not in self._once and len(others) >= MAX_RESEARCHERS_A_TURN:
                return {"ok": False, "error": "Three researchers already requested this turn. No further one started."}
        first = self._once.get(key)
        # A permission prompt has no effect yet. Only its exact approval may
        # replace that slot, synchronously, before a parallel reply can race it.
        if first is not None and approved and first.done():
            previous = first.result()
            if previous.get("result") == "permission" and previous.get("approval") == approved:
                first = None
        if first is not None:
            result = await asyncio.shield(first)
            return {**{k: v for k, v in result.items() if not k.startswith("_")},
                    "note": ("waiting for permission; nothing started" if result.get("result") == "permission"
                             else "already done for this request; not done again")}
        if n <= self._retired_turn:
            return {"ok": None, "result": "uncertain", "error": "That turn expired. Check Activity before retrying."}
        self._once = {k: v for k, v in self._once.items() if k[0] > self._retired_turn or not v.done()}
        if name == "start_researcher":
            self._briefs = {k: v for k, v in self._briefs.items() if k in self._once}
            self._briefs[key] = brief
        slot = self._once[key] = asyncio.get_running_loop().create_future()
        try:
            result = await self._act(name, args, n, patient, call_id, approved)
        except BaseException as exc:
            if not slot.done():
                slot.set_result({"ok": False, "error": f"it did not finish ({type(exc).__name__})"})
            raise
        if not slot.done():
            slot.set_result(result)
        return result

    async def _act(self, name: str, args: dict, n: int, patient: bool, call_id: str | None,
                   approved: str | None) -> dict:
        """The call under its contract (Hands), or a look run directly."""
        from .. import user_stop

        intent = self.intent(name, args)
        if intent is None:
            result = await self._effect(name, args, n, patient, None)()
            result.pop("_run", None)
            return result
        hands = self.hands
        # Planned against what was seen: the voice's turn at its key-down (or its last look after an action), think's
        # call at its start (the spec, 4.2: checked at the moment of dispatch against what it was planned on).
        plan = hands.plan(None if patient else n, fresh=patient)
        if name == "start_researcher" and not args.get("object"):
            from ..board import pointed_last
            scene = getattr(self.hub, "scene", None)
            if scene is not None and hasattr(scene, "objects") and hasattr(scene, "selected"):
                intent.target = pointed_last(scene, self.partner.when_asked(n), time.time()) or ""
        holder = user_stop.Stop() if intent.ui and not intent.background else None
        receipt = await hands.act(name, args, self._effect(name, args, n, patient, holder), approved=approved,
                                  from_think=patient, action_id=call_id, plan=plan,
                                  stop=holder.stop if holder is not None else None, intent=intent)
        if receipt.get("_look") is not None and plan.epoch == hands.epoch:
            hands.fresh_look()  # it saw the screen after its action, and nobody took over meanwhile
        return receipt

    def _effect(self, name: str, args: dict, n: int, patient: bool, holder):
        """The tool's run, as Hands runs it: changes on screen one after another, each with its own look after it; under
        `holder` (user_stop.Stop) where a takeover may stop it."""
        async def effect() -> dict:
            from .. import user_stop

            token = user_stop.STOP.set(holder) if holder is not None else None
            try:
                from ..brain.effects import SPLIT, responsive

                if changes_screen(name, args) and (name not in SPLIT or not responsive()):
                    async with self._screen:
                        return await self._run(name, args, n, patient)
                return await self._run(name, args, n, patient)
            finally:
                if token is not None:
                    user_stop.STOP.reset(token)
        return effect

    async def settle(self, name: str, args: dict, early: dict, pending: tuple, action_id: str | None = None) -> dict:
        """A long tool's outcome, waited for behind the voice (outcome), with its receipt checked again as it landed."""
        result = await self.outcome(name, early, *pending, args=args)
        intent = self.intent(name, args)
        if result is early or intent is None:
            result.pop("_run", None)
            return result
        receipt = await self.hands.verify(intent, result)
        receipt.pop("_run", None)
        self.hands.keep(action_id, receipt)
        return receipt

    async def _run(self, name: str, args: dict, n: int, patient: bool = False) -> dict:
        read = name == "camera_status" or (name == "tabs" and args.get("action") == "list")
        project, thread = self._project(), self._conversation()
        hands = getattr(self, "hands", None)
        epoch = getattr(hands, "hard_epoch", None)
        words = "" if read else await self.partner.words(n, WORDS_WAIT_S)
        key = object()
        self.running[key] = (name, time.monotonic(), None)  # from its start: the runner waits its inline time first
        landing = None
        try:
            if name in TAB_TOOLS:
                # A missing strip means Studio is still opening the Project. Wait
                # before dispatch. A failed reply can follow an accepted save, so
                # a second create/open here could duplicate the user's work.
                if self.project_shown() is False:
                    self.running[key] = (name, self.running[key][1], SimpleNamespace(progress=LANDING_WORDS))
                    landing = await self.project_landed()
                    if not landing:
                        return {"ok": False, "summary": "Studio is still opening this Project's Tabs.",
                                "next": "ask again in a moment", "_log": {"landing": "not landed"}}
                if (self._project() != project or self._conversation() != thread
                        or getattr(hands, "hard_epoch", None) != epoch):
                    return {"ok": False, "summary": "The Project or control changed. No action was sent."}
            before = self._reported_at()
            run, ctx = await self._start(name, args, words, n)
            self.running[key] = (name, self.running[key][1], run)
            self._stoppable(run)
            if run.ok is None and run.task is not None:
                await asyncio.wait([run.task], timeout=TOOL_WAIT_S)
        finally:
            self.running.pop(key, None)
        action = getattr(getattr(run, "occurrence", None), "action_id", None)
        if patient and action and run.task is not None and not run.task.done():
            self.held.add(action)  # before anything awaits: landing now, it is filed quietly (_late), not said
        result = await self._answer(name, run, ctx, before, landing=landing, args=args)
        if action in self.held:
            result["_pending"] = (run, ctx, before, action)
        return result

    @staticmethod
    def _stoppable(run) -> None:
        """The run a takeover's Stop cancels (user_stop.Stop.task), cancelled now if the Stop came while it started."""
        from .. import user_stop

        holder = user_stop.current()
        if holder is None or run.task is None:
            return
        holder.task = run.task
        if holder.requested and not run.task.done():
            run.task.cancel()

    async def _answer(self, name: str, run, ctx, before: float, *, file: bool = True,
                      landing: bool | None = None, args: dict | None = None) -> dict:
        """A run's result for the model: its receipt, filed in the chat, and, after a change on screen, a fresh look."""
        log: dict[str, Any] = {"requestId": getattr(getattr(run, "occurrence", None), "request_id", None)}
        result = self._result(run)
        if landing:
            log["landing"] = "opened before dispatch"
        if name == "models_in_use":  # the app's own list leaves out the voice answering: this one
            result["this_voice"] = (f"{self.voice_label()}: the voice the user hears, which also sees the camera and "
                                    "Hooke's window and acts with Hooke's tools")
        if file:
            self._file(run, ctx)
        if run.ok is not None and getattr(run.occurrence, "action_id", None):
            self.reported.add(run.occurrence.action_id)
        if name == "start_researcher" and run.ok:
            rid = self._researcher_of(run)
            if rid:
                log.update(rid=rid, ridT=time.time())
                result["researcher"] = rid
        if changes_screen(name, args) and run.ok is not False:
            # A native zoom already waits for Studio to confirm the requested
            # viewport. Preserve the new screen report and the explicit picture option.
            outcome = getattr(run, "outcome", None)
            painted = (name in ("zoom", "present", "tabs", "show_measurements")
                       and run.ok is True and isinstance(outcome, dict)
                       and outcome.get("status") == "confirmed")
            if name == "tabs" and run.ok is True and getattr(self, "hands", None) and self._reported_at() > before:
                intent = self.intent(name, args or {})
                if intent and tab_reply(result).get("ok") and expected(intent, self.hands.facts(), result) is True:
                    painted = True
            look, facts = await self.look_after(name, before, painted=painted)
            result["_look"] = look
            log.update(facts)
            points = self.points_of(run)
            if points and run.ok:
                # Pointed at by the app as the answer about it is heard: the model need not call mark for it.
                result["_point"], result["pointed_at"] = points, points
                result["pointing"] = POINTING
        result["_log"] = log
        result["_run"] = run  # for Hands' receipt (records.py); never sent to the model
        return result

    async def outcome(self, name: str, early: dict, run, ctx, before: float, action: str, *,
                      args: dict | None = None) -> dict:
        """Behind the voice, think waits for a long tool's real outcome (a comparison of three models), up to
        THINK_TOOL_WAIT_S, and gets its result as the voice would have; past that it is told it is still running, and the
        outcome is said as one line when it lands, as any long tool's is (think-broad-1: "they're still running")."""
        try:
            await asyncio.wait([run.task], timeout=THINK_TOOL_WAIT_S)
        finally:
            self.held.discard(action)
        if not run.task.done():
            return early
        filed = action in self.reported  # _late filed it already, quietly, while it was held
        if changes_screen(name, args):
            async with self._screen:
                result = await self._answer(name, run, ctx, before, file=not filed, args=args)
        else:
            result = await self._answer(name, run, ctx, before, file=not filed, args=args)
        result["_log"] = {**early.get("_log", {}), **result.get("_log", {}), "waited": True}
        return result

    def project_shown(self) -> bool | None:
        """Whether the bound studio's latest report shows the open Project's Tab strip (data_reader._strip); None when
        there is no bound studio report to read (nothing to wait for)."""
        from ..data_reader import _strip
        from ..resources import resources_of

        screen = getattr(self.hub, "screen", None)
        if self.client is None or screen is None:
            return None
        try:
            observation = screen.observation(self.client)
        except Exception:
            return None
        if observation is None:
            return None
        return _strip(observation, resources_of(self.hub).session()) is not None

    async def project_landed(self) -> bool:
        """The studio's report showing the open Project's Tabs, within LANDING_WAIT_S (it is asked for one at once)."""
        screen = getattr(self.hub, "screen", None)
        with contextlib.suppress(Exception):
            screen.broadcast({"type": "screen-ask"})
        deadline = time.monotonic() + LANDING_WAIT_S
        while time.monotonic() < deadline:
            if self.project_shown():
                return True
            await asyncio.sleep(0.05)
        return bool(self.project_shown())

    def task_facts(self, task: str, what: str) -> str:
        """What one task behind the voice is doing now and for how long, for its own progress line only (not every
        call running: think-check-2 mixed a comparison and a photo in one line)."""
        started, now = self._task_started.setdefault(task, time.monotonic()), self._task_now.get(task) or what
        return f"{now}, {time.monotonic() - started:.0f} s so far"

    def background(self, name: str, args: dict, n: int) -> dict:
        """A slow tool started behind the voice (BACKGROUND): answered at once, its result said when it lands."""
        task = f"{name.split('_')[0][:4]}-{uuid.uuid4().hex[:10]}"
        self._task_started[task] = time.monotonic()
        if name == "reference_photo" and self._shows_apart():
            facts = self.hands.facts() if self.hands is not None else {}
            self._photo_targets[task] = (
                self.client, self._project(), (facts.get("front") or {}).get("id"), facts.get("top"),
                getattr(self.hands, "hard_epoch", None))
        job = self.partner.spawn(self._background(name, args, n, task))
        session = getattr(self.partner, "session", None)
        if session is not None and hasattr(session, "tell_progress"):
            self.partner.spawn(session.tell_progress(task, lambda: not job.done(), what=name, lines=1,
                                                     facts=lambda: self.task_facts(task, name)))
        return {"started": True, "task": task, "_log": {"task": task, "startedT": time.time()},
                "note": "Started; it takes a while. Say only a two- or three-word acknowledgement now, nothing about "
                        "its result (do not say it is found or shown): it is told to you to say when it lands."}

    async def _background(self, name: str, args: dict, n: int, task: str) -> None:
        """Its receipt is checked as its result lands (a reference photo: its window in the studio's report), and the
        voice says that receipt (its `said`, as its `result` allows: done only when verified)."""
        if name == "reference_photo" and self._shows_apart():
            result = await self._photo(args, n, task)
        else:
            result = await self._settled(name, args, await self.run(name, args, n=n, patient=True))
        # Keep the terminal receipt separately from the acknowledgement already on the wire.
        # Retire it with the request. Neither web content nor frames belong in this cache.
        for _, ack in getattr(self, "_background_calls", {}).values():
            if ack.get("task") == task:
                ack["receipt"] = {k: result[k] for k in ("ok", "result", "said", "error") if k in result}
                break
        points = list(result.get("_point") or [])
        if result.get("ok") and name == "reference_photo":  # its own window, named in its receipt
            points += [f"window:{w}" for w in re.findall(r"\bin window (w-[0-9a-f-]+)", str(result.get("summary")))]
        facts = {"tool": name, "asked": args, **{k: v for k, v in result.items() if not k.startswith("_")},
                 **({"shown_confirmed": result["_log"].get("confirmed")} if "confirmed" in result.get("_log", {}) else {})}
        log = getattr(self.partner, "log", lambda record: None)
        log({"kind": "partner-background", "task": task, "name": name, "n": n, "ok": result.get("ok"),
             "receipt": result.get("result"), "pointAt": points, "doneT": time.time()})
        await self.said_when_landed(task, name, facts, str(result.get("said") or ""), points,
                                    receipt=result.get("result"))

    async def _settled(self, name: str, args: dict, result: dict, action_id: str | None = None) -> dict:
        """A background call's result once it has really ended (a long run waited for behind the voice)."""
        pending = result.pop("_pending", None)
        if pending is None:
            return result
        key = object()
        self.running[key] = (name, time.monotonic(), pending[0])
        try:
            return await self.settle(name, args, result, pending, action_id)
        finally:
            self.running.pop(key, None)

    def _shows_apart(self) -> bool:
        """A native workspace (a bound studio and `present`): a found picture opens in a window of its own."""
        return self.client is not None and "present" in (getattr(self.brain.registry, "tools", {}) or {})

    async def _photo(self, args: dict, n: int, task: str) -> dict:
        """A reference photo in two actions: the lookup (about 20 s on the web) as background work, holding neither
        the UI lease nor the screen lock, kept with the Project; then its window opened as a UI action of its own
        (`present`: the lease, the cue, the checks at dispatch, its receipt from the studio's report). A takeover while
        it was looked for leaves Hands without a fresh look, so no window appears until there is one."""
        destination = getattr(self, "_photo_targets", {}).pop(task, None)
        look = {k: v for k, v in args.items() if k != "beside"}
        found = await self._settled("reference_photo", {**look, "show": False},
                                    await self.run("reference_photo", {**look, "show": False}, n=n, patient=True,
                                                   action_id=f"{task}:find"), f"{task}:find")
        kept = found.get("resource") if isinstance(found.get("resource"), dict) else None
        if args.get("show") is False or found.get("ok") is not True or not kept or not kept.get("id"):
            return found  # not found, failed, or kept without a window: its own receipt says which
        opening: dict[str, Any] = {"do": "open", "source": {"day": kept.get("day"), "id": kept["id"], "version": None,
                                                            "picture": 0}}
        facts = self.hands.facts() if self.hands is not None else {}
        top = facts.get("top")
        if destination:
            client, project, tab, top, epoch = destination
            if (client is not self.client or project != self._project()
                    or epoch != getattr(self.hands, "hard_epoch", None)
                    or tab != (facts.get("front") or {}).get("id")
                    or (args.get("beside") is True and top and top not in facts.get("windows", {top}))):
                return {**found, "said": "The view changed. I kept the photo in the original Project."}
        if args.get("beside") is not True:
            top = None
        if top:  # beside the window in front, as reference_photo's own beside places it
            opening["relation"] = {"kind": "beside", "reference": {"instanceId": top}}
        shown = await self._settled("present", opening, await self.run("present", opening, n=n, patient=True,
                                                                      action_id=f"{task}:show"), f"{task}:show")
        shown["found"] = found.get("summary")
        return shown

    async def said_when_landed(self, task: str, what: str, facts: dict, say: str, points: list[str], *,
                               kind: str | None = None, receipt: str | None = None) -> None:
        """A result from behind the voice (think, a slow tool), said once: RealtimeSession prepares and says it with its
        marks, following its receipt; any other partner session (Gemini 3.8 Live) says it as the one proactive line
        every session says."""
        session = self.partner.session
        if hasattr(session, "deliver"):
            await session.deliver(task, facts=facts, say=say, points=points, what=what, kind=kind, receipt=receipt)
        else:
            text = json.dumps({"tool": what, "task": task, **facts}, ensure_ascii=False, default=str)
            await self.partner.happened(f"{what}-done", text, ref=task, mark=points[0] if points else None)

    def voice_label(self) -> str:
        from ..options import VOICE

        model = getattr(getattr(self.partner, "session", None), "config", None)
        model = getattr(model, "model", "gpt-realtime-2.1")
        option = VOICE.get(model)
        return f"{model} ({option.label if option else 'one brain'}, cloud)"

    async def _start(self, name: str, args: dict, words: str, n: int | None = None):
        """The tool as the brain runs it, in a voice request of its own, attributed to the Assistant by voice. A `use`
        earlier in the same turn holds for this call (its choices on this request's ticket): "use SAM 3.1 for this"
        then the outline it was for."""
        from ..brain.actions import ActionRunner
        from ..brain.registry import ToolContext
        from ..ticket import issue, using

        brain, hub = self.brain, self.hub
        conversation = brain.conversation
        request = issue(hub, "turn", asked=conversation.here(), channel="voice")
        chosen = self._chosen.get(n) if n is not None else None
        if chosen is not None:  # the same dicts: what this step uses is marked used on the choice itself
            request.choices.update(chosen[0])
            request.overrides.update({k: v for k, v in chosen[1].items() if k not in request.overrides})
        with using(request):
            try:
                info = hub.latest_info
                board = getattr(brain, "board", None)
                # "That" is what was pointed at when the user pressed talk (board.WhenAsked), not after.
                asked_at = self.partner.when_asked(n if n is not None else self.partner.turn())
                if asked_at is None and board is not None:
                    asked_at = board.when_asked()
                ctx = ToolContext("voice", 0, info.id if info else None, question=words,
                                  asked=request.asked, admission=request.admission,
                                  request_id=request.admission.request_id, voice_owner=self.partner.session,
                                  when_asked=asked_at)
                if self.client is not None:
                    await fresh_report(hub, self.client, now=True)  # the studio's report now, as a Send carries its own
                    with contextlib.suppress(Exception):  # no current report: the tool runs on the app's own view
                        pin = hub.screen.pin(self.client, request_id=request.admission.request_id,
                                             timing="server-handoff-arrival")
                        ctx.client, ctx.request_snapshot = self.client, pin
                        ctx.workspace_id = pin.observation.client.workspace_id
                selector = getattr(getattr(brain, "sight", None), "select", None)
                if callable(selector):
                    with contextlib.suppress(Exception):
                        ctx.sight_selection = selector(request)
                runner = ActionRunner(brain.registry, hub, lambda: brain.sight, self._late, board,
                                      log=getattr(brain.agent, "log", None))
                runs = await runner.run([(name, args)], ctx)
                if name == "use" and runs and runs[0].ok and n is not None and request.choices:
                    # Held for the turn's later steps; a choice none of them uses is still said (ticket.UNUSED_CHOICE).
                    request.keep_choices(TURN_CHOICE_S)
                    self._chosen = {n: (request.choices, request.overrides)}
            finally:
                request.seal()
        return runs[0], ctx

    @staticmethod
    def _result(run) -> dict:
        out: dict[str, Any] = {"ok": run.ok, "summary": run.summary}
        if run.ok is None:
            out["still_working"] = True
            out["note"] = "still running; its outcome is told to you when it lands. Do not say it is done."
            if run.progress:
                out["progress"] = run.progress
        if run.next:
            out["next"] = run.next
        if run.answer:
            out["answer"] = run.answer
        if run.outputs:
            out["outputs"] = [o.wire() for o in run.outputs][:8]
        ids = [o.get("instanceId") for o in out.get("outputs", []) if o.get("instanceId")]
        if len(ids) == 1:
            out["instance"] = {"instanceId": ids[0]}
        if run.resource:
            out["resource"] = run.resource
        if run.ok is False and not run.summary:
            out["error"] = "it did not work"
        if getattr(run, "stopped", False):
            out["stopped"] = True
        return out

    def _file(self, run, ctx) -> None:
        """Into the chat as the brain's steps are (a chat-action row by its action id), the same by voice as typed."""
        if self.dialogue is None:
            return
        with contextlib.suppress(Exception):
            self.dialogue.show({"type": "chat-action", "turnId": None, **run.wire(), "standalone": True}, asked=ctx.asked)
        if run.ok is not None:
            with contextlib.suppress(Exception):
                self.brain._remember_run_outputs(run, ctx, unbound=True)

    async def _late(self, run, ctx) -> None:
        """A step that finished after its call was answered "still working": its row and receipt, and one line. One
        that finished within the call's own wait was filed and answered already."""
        action = getattr(run.occurrence, "action_id", None)
        if action in self.reported:
            return
        self._file(run, ctx)
        if action:
            self.reported.add(action)
        if action in self.held:  # think is waiting for it: its outcome goes back to think and is said in think's result
            return
        status = "done" if run.ok else ("stopped" if run.stopped else "failed")
        text = json.dumps({"tool": run.tool, "status": status, "summary": run.summary,
                           **({"next": run.next} if run.next else {})}, ensure_ascii=False)
        points = self.points_of(run) if run.ok else []
        await self.partner.happened("tool-done", text, ref=action or run.tool, **self._pointing(points))

    @staticmethod
    def points_of(run) -> list[str]:
        """What a run opened, as mark targets, by `pointing_at`'s rule: where the eye must go, never what it drew on the
        specimen."""
        return pointing_at([{"ok": True, "outputs": [output.wire() for output in run.outputs or []]}])

    @staticmethod
    def _researcher_of(run) -> str | None:
        """The researcher a start_researcher run made, from its typed output (manager.attempt_ref)."""
        for output in run.outputs or []:
            ref = output.wire().get("resource")
            if isinstance(ref, dict) and ref.get("kind") == "research-run" and isinstance(ref.get("researcherId"), str):
                return ref["researcherId"]
        return None

    def _reported_at(self) -> float:
        screen = getattr(self.hub, "screen", None)
        try:
            return float(screen.reported_at) if screen is not None else 0.0
        except Exception:
            return 0.0

    async def report_after(self, before: float) -> float | None:
        """The studio's report newer than a change (at most REPORT_WAIT_S): when it came, None when none did. What a
        receipt is checked against must be the screen after the change, never the one before it."""
        screen = getattr(self.hub, "screen", None)
        if screen is not None and hasattr(screen, "until"):
            with contextlib.suppress(Exception):
                if await screen.until(lambda report: True, before, timeout=REPORT_WAIT_S):
                    return time.time()
        return None

    async def look_after(self, name: str, before: float, *, painted: bool = False) -> tuple[dict, dict]:
        """Read a fresh Studio report and, unless already verified, its window picture."""
        current = self._reported_at() if painted else 0
        report_at = current if current > before else await self.report_after(before)
        text_only = (painted and report_at is not None
                     and getattr(getattr(self.hub, "settings", None), "look_after", "unverified") == "unverified")
        shot = None if text_only else await self.partner.snapshot()
        text = f"After {name}, Hooke's screen now: " + (self.partner.screen_now() or "(no report from the studio)")
        images = [(shot["jpeg"], f"Hooke's window after {name} ({shot.get('how') or 'composed'})")] if shot else []
        facts = {"screenChange": True, "reportT": report_at, "confirmed": report_at is not None}
        if text_only:
            facts["picture"] = f"skipped: {name} confirmed by Studio"
        # Full detail: whether the change shows is read from this picture (at low detail the model took the new layer
        # for "hidden behind the tabs panel", the partner bench of 2026-10-29).
        return {"images": images, "text": text, "detail": "auto"}, facts

    # --- its own tools -----------------------------------------------------------------------------
    async def mark(self, args: dict) -> dict:
        """Draw marks in the studio; what it reports drawn decides what the model is told."""
        style = args.get("style") if args.get("style") in STYLES else "box"
        marks, frame = [], None
        for target in (args.get("targets") or [])[:6]:
            if isinstance(target, str):
                target = {"target": target}
            if not isinstance(target, dict) or not isinstance(target.get("target"), str):
                continue
            mark = {"target": target["target"][:120], "style": style}
            if args.get("label"):
                mark["label"] = str(args["label"])[:60]
            for key in ("region", "polygon"):
                if target["target"] == "frame" and isinstance(target.get(key), list):
                    mark[key] = target[key]
                    frame = self.partner.last_frame
            marks.append(mark)
        if not marks:
            return {"ok": False, "error": "no target to mark"}
        shown = await self.partner.marks(marks, frame=frame, timeout=MARKS_WAIT_S)
        if shown is None:
            return {"ok": False, "error": "the studio did not say it drew them; do not say they are shown",
                    "_log": {"marks": [m["target"] for m in marks]}}
        resolved = [r for r in shown.get("resolved") or [] if isinstance(r, dict)]
        drawn = [r.get("target") for r in resolved if r.get("ok")]
        missed = [{"target": r.get("target"), "why": r.get("why") or "not drawn"} for r in resolved if not r.get("ok")]
        # Marks go with the words: one that was shown after words gets no reply of its own (openai_realtime
        # `_finish_round`). These notes are for the reply that does follow: no words were said, or a mark was not shown.
        note = ("Not all of it could be pointed at. Say so once, briefly, only if your words said you were pointing at "
                "it." if missed else
                "Shown. If you have not answered the user yet, answer now in one short sentence, without mentioning "
                "the mark.")
        return {"ok": bool(drawn), "shown": drawn, **({"not_shown": missed} if missed else {}), "note": note}

    async def _bounded(self, name: str, work, call_id: str | None, *, still=None, note: str | None = None,
                       row=None, doing: str = "") -> dict:
        """A tool of its own with the registry tools' limit: past TOOL_WAIT_S it is answered "still working" (`still`
        is told so), and what it found is said as one line when it lands (a long tool done). `row`: its row in the chat
        (handoffs.py), working until it lands, so the user sees it in flight like any of Hooke's work; `doing`: what it
        is doing, for a progress line (running_facts)."""
        key = call_id or f"{name}-{id(work)}"
        if doing:
            self.running[key] = (doing, time.monotonic(), None)
        task = asyncio.ensure_future(work)

        def settle(t: asyncio.Task) -> None:
            self.running.pop(key, None)
            if row is None:
                return
            with contextlib.suppress(Exception):
                if t.cancelled():
                    self.handoffs.lost(row)
                elif t.exception() is not None:
                    self.handoffs.broke(row, t.exception())
                else:
                    result = t.result() if isinstance(t.result(), dict) else {}
                    self.handoffs.answered(row, {"answer": str(result.get("answer") or result.get("error") or ""),
                                                 "actions": []}, {"ok": result.get("ok") is True,
                                                                  **({"error": result["error"]} if result.get("error") else {})})
        task.add_done_callback(settle)
        done, _ = await asyncio.wait({task}, timeout=TOOL_WAIT_S)
        if task in done:
            return task.result()
        if still is not None:
            with contextlib.suppress(Exception):
                still()

        def landed(t: asyncio.Task) -> None:
            if t.cancelled():
                return
            points: list = []
            if t.exception() is not None:  # said with its reason, as every failure is
                exc = t.exception()
                found = {"tool": name, "status": "failed", "error": f"it did not finish: {type(exc).__name__}: {str(exc)[:200]}"}
            else:
                result = t.result()
                # The line about what it made points at it as it is said, as its answer would have (pointing).
                points = list(result.get("_point") or [])
                found = {"tool": name, **{k: v for k, v in result.items()
                                          if not k.startswith("_") and k not in ("pointed_at", "pointing")}}
            asyncio.ensure_future(self.partner.happened("tool-done", json.dumps(found, ensure_ascii=False, default=str),
                                                        ref=call_id or name, **self._pointing(points)))
        task.add_done_callback(landed)
        return {"ok": None, "still_working": True,
                "note": note or "still running; its outcome is told to you when it lands. Do not say it is done."}

    async def look_hard(self, args: dict) -> dict:
        # A close look is Hooke's work in flight too: its row shows it working (and the presence pill counts it) until
        # its answer lands (Will's try-out, 30 Oct: a 20 s close look showed nothing working once its first wait ended).
        question = " ".join(str(args.get("question") or "").split())
        row = None
        if question:
            with contextlib.suppress(Exception):
                row = self.handoffs.start(question, "A close look")
        return await self._bounded("look_hard", self._look_hard(args), args.get("_call_id"), row=row,
                                   doing="a close look at the camera picture to answer the user's question (its answer "
                                         "is said when it lands)")

    async def _look_hard(self, args: dict) -> dict:
        """The frame (and the window, when asked) with the question, to the close-look model (option LOOK_HARD)."""
        question = str(args.get("question") or "").strip()
        if not question:
            return {"ok": False, "error": "no question"}
        images = []
        # Where its time goes, kept for the log (Will's try-out, 30 Oct: a 20 s close look could not be explained).
        timing, began = {}, time.monotonic()
        seen = await self.partner.camera(1024)
        timing["cameraMs"] = round((time.monotonic() - began) * 1000)
        if seen is not None:
            images.append(seen[0])
        if args.get("window"):
            at = time.monotonic()
            shot = await self.partner.snapshot()
            timing["windowMs"] = round((time.monotonic() - at) * 1000)
            if shot:
                images.append(shot["jpeg"])
        if not images:
            return {"ok": False, "error": "no fresh camera frame and no window picture to look at"}
        option = getattr(self.hub.settings, "look_hard", None)
        at = time.monotonic()
        try:
            vision = self.brain.agent.vision(option)
            # The likeliest thing first, plainly (will-alive, 29 Oct: "might be a stoma, but it could also be a surface
            # artifact or an out-of-focus structure" on the leaf's stoma, judged as hedging); and where it is, so what
            # it names is pointed at as it is said (will-leaf, 30 Oct: the central oval named, nothing pointed at).
            result = await vision.ask(images, LOOK_HARD_ASK + "\nQuestion: " + question, max_output_tokens=600)
        except Exception as exc:  # a missing key or a provider error is said, plainly
            return {"ok": False, "error": f"the vision model could not look ({type(exc).__name__})"}
        finally:
            timing["modelMs"] = round((time.monotonic() - at) * 1000)
            with contextlib.suppress(Exception):
                self.partner.log({"kind": "partner-look", "option": option, "images": len(images),
                                  "window": bool(args.get("window")), **timing,
                                  "totalMs": round((time.monotonic() - began) * 1000)})
        if result.error:
            return {"ok": False, "error": result.error[:300]}
        data = result.data if isinstance(result.data, dict) else {}
        out: dict[str, Any] = {"ok": True, "answer": str(data.get("answer") or result.raw_text or "")[:1500],
                               "model": result.model}
        region = frame_region(data.get("box_2d")) if seen is not None else None
        if out["answer"]:
            # What this close look found, for the next request handed to Hooke (do_in_hooke): the same place's running
            # look is a weaker guess (will-leaf, 30 Oct: the close look said "most likely a stoma", the running look
            # "resin canals", and the outline the user asked for next was named a resin canal).
            self._last_look = {"answer": out["answer"][:400], "model": result.model, "at": time.monotonic(),
                               "name": " ".join(str(data.get("name") or "").split())[:40], "region": region}
        if region is not None and self._pointable(["frame"]):
            name = " ".join(str(data.get("name") or "").split())[:40]
            # On the very frame it looked at (its id and crop), mapped onto the live view by the studio.
            out["_point"] = [{"target": "frame", "region": region, **({"label": name} if name else {}),
                              "frame": {"id": seen[1], "crop": list(seen[2])}}]
            out["pointed_at"] = [f"{name or 'what it names'}, in the camera picture"]
            out["pointing"] = POINTING
        return out

    async def do_in_hooke(self, args: dict) -> dict:
        """A hand-off to Hooke's brain, shown as it goes (handoffs.py): its row appears working at once, and settles into
        the brain's outcome when its turn returns, however long that takes; the voice is answered within TOOL_WAIT_S."""
        text = str(args.get("request") or "").strip()
        if not text:
            return {"ok": False, "error": "no request"}
        asked = None
        with contextlib.suppress(Exception):
            asked = self.brain.conversation.here()
        flight = self.handoffs.start(text, str(args.get("label") or ""), asked, then=str(args.get("then") or ""))
        if args.get("_call_id"):  # what it is doing now is read by its call (handoff_doing)
            self._handed_calls[str(args["_call_id"])] = flight
            for old in list(self._handed_calls)[:-16]:
                self._handed_calls.pop(old, None)
        task = self._handed(flight, lambda job: self._do_in_hooke(args, flight=flight, asked_in=asked, job=job))
        try:
            return await self._bounded("do_in_hooke", task, args.get("_call_id"),
                                       still=lambda: self.handoffs.still(flight), note=STILL_HANDED_OFF)
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if not task.cancelled() or (current is not None and current.cancelling()):
                raise  # this call was cancelled, not the work
            return {"ok": False, "result": "cancelled", "stopped": True, "job": flight.id,
                    "note": "Stopped when the user asked (stop_work says so): say nothing more about this request."}

    # --- a hand-off is a job (voice/jobs.py HandoffJob) ----------------------------------------------------------
    def _handed(self, flight, work) -> asyncio.Task:
        """A hand-off's work, started as a job of kind "hooke": listed and numbered with think jobs and researchers, its
        Activity line by its label, the chat's `thinking` message while Hooke's brain works on it, and stoppable
        (stop_work): it runs under a stop holder of its own, which every task it starts inherits, so a cancellation
        there is the user's stop, never a failure. Whatever ends it, its row says how."""
        from .. import user_stop
        from .jobs import HandoffJob

        job = HandoffJob(flight, project=self._project(), started=flight.started)
        job.settled = lambda state, receipts, reason: self.handoffs.settled(flight, state, receipts, reason)
        job.handed = lambda receipt: self.handoffs.handed_over(flight, receipt)
        self.thinking.add(job)
        with user_stop.stoppable() as stop:  # the task made inside inherits the holder (contextvars are copied)
            job.stop = stop
            task = job.runner = asyncio.ensure_future(work(job))
        self._thinking(job, True)

        def ended(t: asyncio.Task) -> None:
            if t.cancelled() and stop.requested:
                return  # a stop: its row, job and working signal end once all its work has (_stopped)
            if t.cancelled():
                self.handoffs.lost(flight)
            elif t.exception() is not None:
                self.handoffs.broke(flight, t.exception())
            self._thinking(job, False)
        task.add_done_callback(ended)
        return task

    def _thinking(self, job, on: bool) -> None:
        """The chat's working signal for a hand-off, as a typed Send's (commands.ask): `thinking` on from the call, off
        when the brain's turn on it returns, each with the hand-off's id (its row's and job's), so the studio tells it
        from a typed request's and from another hand-off's."""
        if job is None or job.thinking == on:
            return
        job.thinking = on
        message = {"type": "thinking", "on": on, "id": job.id, "channel": "voice", "job": job.id,
                   "label": job.label}
        if not on:
            message["state"] = job.state
        broadcast = getattr(self.hub, "broadcast", None)
        if callable(broadcast):
            with contextlib.suppress(Exception):
                broadcast(message)
            return
        with contextlib.suppress(Exception):  # no hub broadcast (a bare test): over the voice socket
            self.partner.spawn(self._send_studio(message))

    async def _stopped_later(self, job, tasks: list) -> None:
        """A stop that had not ended when stop_work answered "being stopped": once its work has, it is said, once."""
        await asyncio.wait(tasks)
        finished = self._stopped(job)
        if job.told:
            return
        job.told = True
        facts = ({"job": job.id, "state": job.state, "done": job.state == "done", "asked": job.request,
                  "stopped": False, "note": "it had already finished before it could be stopped"} if finished else
                 {"job": job.id, "state": "cancelled", "done": False, "asked": job.request, "stopped": True})
        await self.said_when_landed(job.ref(), "stop_work", facts, "", [],
                                    kind="job-result" if finished else "job-cancelled")

    def _stopped(self, job) -> bool:
        """All its work has ended after a stop: the job is cancelled and its row says it was stopped, unless the brain had
        answered with nothing still running before the stop reached it (True: it had finished, its own end stands)."""
        from .jobs import FROM_HANDOFF

        if job.state == "cancelled":
            return False
        flight = job.handoff
        if flight.id not in self.handoffs.open and flight.state != "working":
            self.thinking.set(job, FROM_HANDOFF.get(flight.state, "failed"))  # it ended on its own: that stands
            self._thinking(job, False)
            return True
        job.reason = "Stopped when you asked; anything it had finished stays"
        self.thinking.set(job, "cancelled")
        if flight.id in self.handoffs.open:
            self.handoffs.lost(flight, stopped=True)
        else:  # the brain had answered while its steps still ran: those end with no finish to report
            self.handoffs.settled(flight, "cancelled", [], job.reason)
        self._thinking(job, False)
        return False

    async def stop_work(self, args: dict) -> dict:
        """Stops Hooke's own work in progress: a hand-off by its id or number (project_state.jobs), else the newest one
        still running. Its brain turn and every step it started are cancelled (user_stop.Stop.stop_steps) and its later
        effects called off (its ticket); "stopped" is said only once they have ended, within STOP_WAIT_S; otherwise it
        is being stopped, and its stop is told when it lands. A think job goes to cancel_job; a researcher is stopped
        through Hooke (do_in_hooke: cancel_researcher)."""
        from .. import project_state
        from .jobs import ENDED, WORKING, HandoffJob

        wanted = str((args or {}).get("id") or "").strip()
        project = self._project()
        job = None
        if wanted:
            job = self.thinking.get(wanted)
            if job is None and wanted.lstrip("#").isdigit():
                with contextlib.suppress(Exception):
                    row = next((r for r in project_state.jobs(self.hub, project) if r.get("n") == int(wanted.lstrip("#"))),
                               None)
                    job = self.thinking.get(row["id"]) if row is not None else None
            if job is None:
                return {"ok": False, "result": "failed",
                        "said": "Hooke has no work of its own by that id here; a researcher is stopped by asking Hooke."}
        else:
            running = [j for j in self.thinking.of(project) if isinstance(j, HandoffJob) and j.state in WORKING]
            job = running[-1] if running else None
            if job is None:
                # What "that" most likely meant had already finished (will-research, 29 Oct: the video opened, then
                # "actually, stop that", answered only "nothing was running"): say what finished, and offer to undo it.
                ended = [j for j in self.thinking.of(project) if isinstance(j, HandoffJob) and j.state in ENDED
                         and j.state != "cancelled"]  # one already stopped is not "finished"
                last = ended[-1] if ended else None
                if last is not None:
                    return self._finished(last, f"It had already finished: {last.label} ({last.state}).")
                return {**NOTHING_TO_STOP, "said": "Nothing Hooke is doing is running now, so there was nothing to stop.",
                        "note": "If the user means a researcher, hand that to Hooke with do_in_hooke."}
        if not isinstance(job, HandoffJob):
            return await self.cancel_job({"id": job.id, "_call_id": args.get("_call_id")})
        if job.state in ENDED:
            return {**NOTHING_TO_STOP, "job": job.id,
                    "said": f"Nothing to stop: it had already ended ({'stopped' if job.state == 'cancelled' else job.state})."}
        return await self._stop(job)

    @staticmethod
    def _finished(job, said: str) -> dict:
        """A stop that found the work had already finished on its own: nothing to stop, which is no failure (will-research
        "stop-video", 30 Oct, every run judged "the stop action failed"), with what it did, in Hooke's own words, and the
        offer to undo it (close what it opened)."""
        did = str(getattr(job.handoff, "answer", "") or "").strip()
        return {**NOTHING_TO_STOP, "job": job.id, "finished": job.label, "state": job.state, "said": said,
                **({"what_it_did": did[:600]} if did else {}),
                "note": "Say in a few words that it had already finished and what it did, and offer to undo it (close "
                        "what it opened) if that is what the user wants; never just 'nothing was running'."}

    async def _stop(self, job) -> dict:
        """One hand-off stopped: cancelled, then waited on, and said only from what ended."""
        self.thinking.set(job, "cancelling")
        ticket = job.ticket
        if ticket is not None:  # what it has not finished changes nothing from now on
            with contextlib.suppress(Exception):
                ticket.cancel_request("stopped by the user")
        tasks = [] if job.stop is None else job.stop.stop_steps()
        if job.runner is not None and not job.runner.done():
            job.runner.cancel()
            tasks.append(job.runner)
        if tasks:
            await asyncio.wait(tasks, timeout=STOP_WAIT_S)
        if any(not t.done() for t in tasks):
            self.partner.spawn(self._stopped_later(job, tasks))
            return {"ok": None, "result": "running", "job": job.id,
                    "said": "Stopping it; it has not stopped yet, and you hear when it has."}
        job.told = True  # said here: its own end is not said again
        if self._stopped(job):
            return {**self._finished(job, f"It had already finished before it could be stopped ({job.state})."),
                    "note": "Say once that it had finished, and its outcome if you have not said it; offer to undo it "
                            "(close what it opened) if that is what the user wants."}
        return {"ok": True, "result": "verified", "job": job.id, "stopped": True,
                "said": "Stopped.", "note": "It has stopped. Say so once, briefly; anything it had already finished "
                                            "stays as it is."}

    async def _do_in_hooke(self, args: dict, *, flight=None, asked_in=None, said: str | None = None,
                           look: bool = True, job=None) -> dict:
        """A many-step request handed to the brain whole, in the user's words; what it really did comes back (its
        failures said as failures), with a fresh look when it changed the screen. `flight`: its row in the chat, settled
        as soon as the brain answers (the fresh look is the voice's, after); `asked_in`: the conversation it was asked
        in, taken as it was handed off. `said`: a step Hooke does on its own later (followups.py), in the user's words:
        no turn of the voice's to read them from, and no fresh look for the voice."""
        text = str(args.get("request") or "").strip()
        if not text:
            return {"ok": False, "error": "no request"}
        from ..ticket import issue

        brain, hub = self.brain, self.hub
        if said is None:
            n = self.partner.turn()
            # The user's words as they said them (the turn's transcript), so the conversation keeps one copy of them
            # (Conversation.add_once), and what they were pointing at when they pressed talk ("that": board.WhenAsked).
            words = await self.partner.words(n, 0)  # never waited for: the voice's request goes alone if they are not in
        else:
            n, words = None, said
        kwargs: dict[str, Any] = {"voice_owner": self.partner.session, "said": words or text}
        with contextlib.suppress(Exception):
            asked_at = self.partner.when_asked(n) if n is not None else None
            if asked_at is not None:
                kwargs["when_asked"] = asked_at
        request = None
        if self.client is not None:
            # The hand-off is pinned to what the studio shows now (its report asked for at once), as a typed Send is
            # pinned to the report it carries: never to a periodic report from before the user's last change.
            await fresh_report(hub, self.client, now=True)
            request = issue(hub, "turn", asked=asked_in if asked_in is not None else brain.conversation.here(),
                            channel="voice")
            try:
                pin = hub.screen.pin(self.client, request_id=request.admission.request_id, timing="server-handoff-arrival")
                kwargs.update(client=self.client, request_snapshot=pin, request_ticket=request, asked=request.asked)
            except Exception:
                request.seal()
                request = None
        if job is not None:
            job.ticket = request  # a stop calls off what it has not finished (stop_work)
        before = self._reported_at()
        # Its late steps come back here (handed_late), so its outcome is said once, when all of it has landed.
        delegation = f"handoff:{flight.id}" if flight is not None and request is not None else None
        if delegation is not None:
            self._late_of[delegation] = {}
        # Hooke's brain is asked in the user's own words; the voice's reading of them goes with it as context.
        asked = text if said is not None or not words or words.strip().lower() == text.lower() else (
            f"{words.strip()}\n(The voice partner, who sees the same view, took this to mean: {text})")
        looked = getattr(self, "_last_look", None)
        if looked and time.monotonic() - looked["at"] <= LAST_LOOK_S:
            # The voice's own close look just before, with the model that made it and where (the spec 4.8, horizontal
            # 3: Hooke's own looks that disagree are Hooke's to weigh, never the user's to hear contradicted).
            where = ""
            if looked.get("region"):
                x, y, w, h = looked["region"]
                where = f" at the box x {x:.2f}, y {y:.2f}, w {w:.2f}, h {h:.2f} of the camera picture"
            asked += (f"\n(The voice's close look {round(time.monotonic() - looked['at'])} s ago by "
                      f"{_model_said(looked.get('model'))}{where}, which the user heard: "
                      f"\"{looked['answer']}\". It looked at that place itself; the running look's notes are a "
                      "quicker guess.)")
        later = (flight.then or {}).get("words") if flight is not None else ""
        if later:  # the later step is Hooke's to keep (followups.py): the brain does the first part only
            asked += (f"\n(The user also asked for a later step, for after the work this starts has finished: "
                      f"\"{later}\". Hooke keeps that step with that work and does it when the work lands: do only the "
                      "first part now, and neither do the later step nor promise it yourself.)")
        bridge = self.handoff_acting(flight, approved=str(args.get("approved") or "") or None)
        try:
            from ..brain.acting import acting

            with acting(bridge):
                result = await brain.turn(asked, "voice", delegation_id=delegation, **kwargs)
            if delegation is not None:
                result = await self._handoff_landed(result, self._late_of[delegation], request)
        finally:
            if bridge is not None:
                await bridge.close()  # the lease it held through its steps
            if delegation is not None:
                self._late_of.pop(delegation, None)
            if request is not None:
                request.seal()  # as a typed Send's: what it started finishes, then its holds are let go
        # A call the brain corrected in the same turn (handoffs.corrected) is neither a failure nor told to the voice.
        standing = corrected(result.get("actions"))
        actions = [{"tool": a.get("tool"), "ok": a.get("ok"), "summary": a.get("summary")} for a in standing][:8]
        answer = str(result.get("answer") or "")[:1800]
        failed = [f"{a['tool']}: {a['summary']}" for a in actions if a["ok"] is False]
        working = [a["tool"] for a in actions if a["ok"] is None]
        # Sent but not confirmed on screen (no report came since, present's STUDIO_UNREPORTED): neither done nor
        # failed, said as that; never "done" and never "ask again".
        uncertain = [a.get("tool") for a in standing[:8]
                     if a.get("ok") and ((a.get("outcome") or {}).get("failure") or {}).get("code") == "STUDIO_UNREPORTED"]
        if bridge is not None:
            # What happened is what the receipts say (Hands, records.py), never the brain's own words alone. A failure a
            # later call of the same tool made good (the brain called it again, rightly: will-drive, 3 Nov, turn_on with
            # the job's name after a refusal that listed them) is no failure of the request.
            made_good: dict[str, int] = {}  # each tool's last call that did not fail ("later" is the kept step's words)
            for i, r in enumerate(bridge.receipts):
                if r.get("result") != "failed":
                    made_good[r["name"]] = i
            standing_receipts = [r for i, r in enumerate(bridge.receipts)
                                 if not (r.get("result") == "failed" and made_good.get(r["name"], -1) > i)]
            failed = [f for f in failed if not any(f.startswith(f"{r['name']}:") for r in bridge.receipts
                                                    if r.get("result") == "failed" and r not in standing_receipts)]
            for r in standing_receipts:
                said_ = f"{r['name']}: {r.get('said') or r.get('error') or r.get('result')}"
                if r.get("result") == "failed" and said_ not in failed:
                    failed.append(said_)
                elif r.get("result") == "uncertain" and r["name"] not in uncertain:
                    uncertain.append(r["name"])
                # "running" (a researcher started, a capability on its way) is a start that happened: its words are in
                # the receipts, and its finish is told when it lands.
            out_receipts = [{"tool": r["name"], "result": r.get("result"), "said": r.get("said")}
                            for r in standing_receipts][:8]
        else:
            out_receipts = []
        out: dict[str, Any] = {"ok": None if (working or uncertain) and not failed else (not failed and bool(answer or actions)),
                               "answer": answer, "actions": actions}
        if result.get("answered_while_working"):
            # Its work finished after the brain's first answer, which the chat shows; the outcome is in its steps.
            out["note"] = ("Hooke's work on this has now finished. Say what happened once, in one or two short "
                           "sentences, from its actions (each tool's summary is what it did, or why it did not); "
                           "never that it is still running.")
        if failed:
            out["failed"] = failed
        if out_receipts:
            out["receipts"] = out_receipts  # each step's receipt, in Hooke's words: what the voice says happened
        if bridge is not None and bridge.asks:
            first = bridge.asks[0]
            out.update(ok=None, result="permission", ask=first.get("ask"), approval=first.get("approval"),
                       note=("Not done yet. Ask the user this once; if they say yes, hand the same request over again "
                             "with approved set to this approval."))
        if uncertain:
            out["result"], out["uncertain"] = "uncertain", uncertain
            out["note"] = ("I sent it but couldn't confirm it on screen: say exactly that for "
                           + ", ".join(str(t) for t in uncertain) + "; never that it is done, never to ask again.")
        if result.get("error"):
            out["ok"], out["error"] = False, str(result["error"])[:300]
        if flight is not None:  # its row settles from the brain's own answer, now (and its job with it)
            self.handoffs.answered(flight, result, out)
        self._thinking(job, False)  # the brain's turn on it has returned, as a typed Send's working line ends
        if later:
            out["then"] = self._keep_then(flight, result, out, words or text)
        changed = [a["tool"] for a in actions if a["ok"] and a["tool"] in SCREEN_CHANGING]
        if changed and look:  # act, then look: whether it shows is read from the screen, not from the brain's own answer
            confirmed = bridge is not None and all(
                any(r["name"] == tool and r.get("result") == "verified" for r in bridge.receipts) for tool in changed)
            if confirmed and str(getattr(getattr(hub, "settings", None), "look_after", "unverified")) == "unverified":
                # Every change it made was confirmed by the studio's report: the screen as text, no picture to wait for.
                out["_look"] = {"images": [], "detail": "auto",
                                "text": f"After {changed[-1]}, Hooke's screen now: "
                                        + (self.partner.screen_now() or "(no report from the studio)")}
                out["_log"] = {"screenChange": True, "confirmed": True, "picture": "skipped: every change verified"}
            else:
                look, facts = await self.look_after(changed[-1], before)
                out["_look"], out["_log"] = look, facts
        # What it made or opened, pointed at as its outcome is heard (and its line said later, when it ran long), when
        # the screen shows it now: never a mark the studio could not draw.
        points = self._pointable(pointing_at(standing))
        if points:
            out["_point"], out["pointed_at"], out["pointing"] = points, points, POINTING
        return out

    def handoff_acting(self, flight=None, approved: str | None = None) -> HandOffActing | None:
        """The hand-off's Hands (option HANDOFF_ACTS "hands", the default), or None: the brain's tools act directly, as
        before 2026-11-03 (no cursor, no receipt)."""
        if self.hands is None:
            return None
        if str(getattr(getattr(self.hub, "settings", None), "handoff_acts", "hands") or "hands") != "hands":
            return None
        return HandOffActing(self, f"handoff:{getattr(flight, 'id', None) or uuid.uuid4().hex[:8]}", approved)

    # --- a step for after the work a hand-off started (voice/followups.py) -------------------------------------
    def _research(self):
        return getattr(getattr(self.brain, "services", None), "research", None)

    def _keep_then(self, flight, result: dict, out: dict, request: str) -> dict:
        """The later step kept with the researcher the hand-off started, or done now when it started none and is done;
        otherwise kept by nothing, and the voice is told not to promise it."""
        words = str((flight.then or {}).get("words") or "")
        rid = started_researcher(result)
        if rid:
            research = self._research()
            found = research.get(rid) if research is not None and hasattr(research, "get") else None
            name = str(getattr(found, "name", "") or "the researcher")
            kept = followups_of(self.hub, research).keep(Followup(words, request, rid, name, self, flight,
                                                                  asked=flight.asked))
            self.then_changed(kept)
            return {"kept_with": name, "note": (f"Hooke does this when {name} finishes, and its outcome is told to you "
                                                f"with {name}'s result. You may say so, once.")}
        if out.get("ok") is True and flight.state != "uncertain":
            now = Followup(words, request, "", flight.label, self, flight, asked=flight.asked, state="running")
            self.then_changed(now)
            self.partner.spawn(self._then_now(now))
            return {"running_now": True, "note": "Hooke is doing it now that the first part is done; its outcome is "
                                                 "told to you when it lands. Do not say it is done."}
        why = ("the first part could not be confirmed on screen" if flight.state == "uncertain" else
               "the first part did not work" if out.get("ok") is False else
               "the first part is still running and nothing waits on it to finish")
        flight.then = {**(flight.then or {}), "state": "dropped", "reason": f"Not done: {why}"}
        self.handoffs.refile(flight)
        return {"not_kept": why, "note": "Nothing will do this later step: do not promise it. Say once that it was not "
                                         "done, and why; offer to do it when the user asks."}

    def then_changed(self, followup) -> None:
        """The hand-off that kept a step shows the step's state on its row."""
        parent = followup.parent
        if parent is None:
            return
        parent.then = {"words": followup.words, "state": followup.state,
                       **({"after": followup.after} if followup.rid else {}),
                       **({"rid": followup.rid} if followup.rid else {}),
                       **({"reason": followup.reason} if followup.reason else {})}
        self.handoffs.refile(parent)

    async def follow_up(self, followup, session=None) -> dict:
        """The kept step, handed to Hooke's brain now that its work has landed: a hand-off of its own, in the user's
        words, with its row in the chat after that work's."""
        after = followup.after if followup.rid else "the first part"
        status = str(getattr(session, "status", "") or "")
        # What it made, by the ids Hooke's tools name it by (the spec 4.8, horizontal 1: the request carries what it
        # refers to; will-research, 30 Oct: "put the picture in a new Tab called Graphic" named the picture "o1", was
        # refused as not in Data, and the picture was opened in the reader instead).
        rid = str(getattr(session, "rid", "") or followup.rid or "")
        made = [f"{rid}:{o['id']} ({o.get('kind') or 'output'})" for o in (getattr(session, "outputs", None) or [])
                if isinstance(o, dict) and o.get("id")][:8] if rid else []
        text = (f"{followup.words}\n(This is the step the user asked for after {after} finished, when they said: "
                f"\"{followup.request}\". {after} has finished now"
                + (f" ({status}); its work is in Hooke, in its Tab" if followup.rid else "")
                + (f"; what it made: {', '.join(made)}" if made else "")
                + ". Do this step now.)")
        flight = self.handoffs.start(followup.words, title(followup.words[:1].upper() + followup.words[1:], 60),
                                     followup.asked, after=after if followup.rid else "")
        task = self._handed(flight, lambda job: self._do_in_hooke({"request": text}, flight=flight,
                                                                  asked_in=followup.asked, said=followup.words,
                                                                  look=False, job=job))
        try:
            out = await task
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if not task.cancelled() or (current is not None and current.cancelling()):
                raise  # this wait was cancelled, not the step
            out = {"ok": False, "stopped": True, "error": "stopped when the user asked"}
        followup.state = "done" if out.get("ok") is True else ("running" if out.get("ok") is None else "failed")
        followup.reason = flight.reason
        self.then_changed(followup)
        return out

    async def _then_now(self, followup) -> None:
        """A step for after a hand-off that started no researcher: done as soon as that hand-off is, said once."""
        points: list = []
        try:
            out = await self.follow_up(followup)
            points = list(out.get("_point") or [])  # what the step made or opened: pointed at as its outcome is said
            found = {"asked": followup.words, "status": "done" if out.get("ok") else
                     ("still working" if out.get("ok") is None else "did not work"),
                     **({"answer": out["answer"]} if out.get("answer") else {}),
                     **({"failed": out["failed"]} if out.get("failed") else {})}
        except Exception as exc:  # said as not done; the error is in the log
            self.partner.log({"kind": "partner-followup-failed", "error": f"{type(exc).__name__}: {exc}"[:300]})
            followup.state, followup.reason = "failed", "something went wrong in Hooke while it worked"
            self.then_changed(followup)
            found = {"asked": followup.words, "status": "did not work", "why": followup.reason}
        await self.partner.happened("tool-done", json.dumps({"tool": "the step the user asked for next", **found},
                                                            ensure_ascii=False), ref=f"then:{id(followup)}",
                                    **self._pointing(points))

    async def say_landed(self, session, outcomes: list[dict]) -> None:
        """A researcher's result with the outcome of the step that waited on it, said together and once: by this Talk
        session, else the one now on, else owed on the brain's bus for the next."""
        from .events import bus_of

        rid = str(getattr(session, "rid", "") or "")
        status = str(getattr(session, "status", "") or "")
        event = "researcher-done" if status in ("done", "partial") else "researcher-failed"
        text = self.partner.research_text(session) + followup_facts(outcomes)
        mark = f"researcher:{rid}"
        live = self.partner.session
        if live is not None and not live.closed:
            # What the step made of its work (the picture in its new Tab) is what the line is about; its card beside it.
            made = [p for o in outcomes if isinstance(o, dict) for p in o.get("_point") or ()]
            await self.partner.happened(event, text, ref=rid, **self._pointing([*made, mark][:4]))
            return
        voice = getattr(self.brain, "voice", None)
        if voice is not None and not getattr(voice, "closed", True) and hasattr(voice, "proactive"):
            await voice.proactive(text, event=event, ref=rid, mark=mark)
            return
        bus_of(self.brain).publish(event, text, ref=rid, mark=mark)

    # --- think: the frontier mind behind the voice, as jobs (voice/think.py, voice/jobs.py) ----------------------
    async def think(self, args: dict) -> dict:
        """A job behind the voice: started at once (the voice says a short acknowledgement), its backend working in a
        task of its own; its result, its question or its cancellation is said when it lands, once
        (RealtimeSession.deliver). Interrupting the voice never stops it: only cancel_job does."""
        from .jobs import Job
        from .think import ThinkTask

        request = str(args.get("request") or "").strip()
        if not request:
            return {"ok": False, "error": "no request to think about"}
        job = self.thinking.add(Job(ThinkTask(request, str(args.get("why") or "").strip()), project=self._project()))
        self._start_job(job, self.partner.turn(), args.get("_call_id"))
        return {"started": True, "task": job.id, "job": job.id, "_log": {"task": job.id, "startedT": job.started},
                "note": "Started as a job (jobs lists it). Say only a two- or three-word acknowledgement now "
                        "('On it.'), nothing about the result: it is told to you to say when it lands."}

    def _start_job(self, job, n: int, call_id: str | None) -> None:
        """One run of a job: its task, the progress said while it works, and what its end says."""
        job.runs += 1
        ref = job.ref()
        runner = job.runner = self.partner.spawn(self._think(job, n, call_id))
        runner.add_done_callback(lambda t: self._job_ended(job, ref, t))
        session = getattr(self.partner, "session", None)
        if session is not None and hasattr(session, "tell_progress"):  # what is under way, said while it works
            self.partner.spawn(session.tell_progress(ref, lambda: not runner.done(),
                                                     facts=lambda: self.task_facts(ref, "thinking it through"),
                                                     step=lambda: self._task_now.get(ref) or "thinking it through"))

    def _job_ended(self, job, ref: str, task: asyncio.Task) -> None:
        """Its task ended cancelled (cancel_job): the job confirms it, and that is what is said; one that broke in
        the app is said as not done."""
        from .jobs import ENDED

        if job.state in ENDED:
            return  # it ended on its own before the cancel reached it: its own result is what is said
        if task.cancelled():
            self.thinking.set(job, "cancelled")
            self.partner.spawn(self._confirm(job, ref, "job-cancelled", {
                "job": job.id, "state": "cancelled", "done": False, "asked": job.request,
                "steps": (job.result or {}).get("steps") or [],
                **({"cutOff": f"it was running {job.doing} when it stopped; that may or may not have happened"}
                   if job.doing else {})}))
        elif task.exception() is not None:
            self.thinking.set(job, "failed")
            self.partner.spawn(self._confirm(job, ref, "job-failed", {
                "job": job.id, "state": "failed", "done": False, "asked": job.request,
                "error": "something went wrong in the app while it worked"}))

    async def _confirm(self, job, ref: str, kind: str, facts: dict) -> None:
        log = getattr(self.partner, "log", lambda record: None)
        log({"kind": "partner-think", "task": ref, "job": job.id, "run": job.runs, "state": job.state, "ok": False,
             "doneT": time.time()})
        await self.said_when_landed(ref, "think", facts, "", [], kind=kind,
                                    receipt=None if kind == "job-cancelled" else "failed")

    def _think_option(self) -> str:
        return str(getattr(self.hub.settings, "think", "claude-opus-5-5") or "claude-opus-5-5")

    async def _think(self, job, n: int, call_id: str | None) -> None:
        from ..prompts import THINK
        from . import think as thinking
        from .jobs import outcome, receipt_of

        task, ref = job.task, job.ref()
        session = self.partner.session
        option = self._think_option()
        key = object()
        self.running[key] = (f"thinking about it with {option}", time.monotonic(), None)  # from its start
        self.thinking.set(job, "running")
        try:
            task.words = await self.partner.words(n, WORDS_WAIT_S)
        except BaseException:
            self.running.pop(key, None)
            raise
        task.pictures = self.partner.pictures(n)
        task.brief = getattr(session, "brief_text", "") or ""
        task.history = self.partner.history()
        task.notes = list(getattr(session, "notes", []) or [])
        self._task_started[ref] = time.monotonic()

        def progress(tool: str) -> None:
            job.doing = tool
            self._task_now[ref] = f"thinking it through, now running {tool}"
            self.running[key] = (f"thinking with {option}, now running {tool}", self.running[key][1], None)

        async def call_tool(name: str, args: dict) -> dict:
            args = dict(args or {})
            # The action's id: this run and its step (the backend's own id for the call), so a retry of the same step
            # returns its receipt and is never a second effect.
            step = str(args.pop("_call_id", "") or "")
            if not step:
                self._steps[ref] = self._steps.get(ref, 0) + 1
                step = f"s{self._steps[ref]}"
            try:
                if name == "activity":
                    return knowing.read(self.hub, args, project=self._project())
                if name not in THINK_TOOLS:
                    return {"ok": False, "error": f"there is no {name} tool here"}
                action = f"{ref}:{step}"
                result = await self._settled(name, args, await self.run(name, args, n=n, patient=True,
                                                                        action_id=action), action)
                if result.get("result") == "permission":  # the job's own: its question carries the approval
                    job.approval = {"tool": name, "approval": result.get("approval"), "ask": result.get("ask")}
                return result
            finally:
                job.doing = ""

        log = getattr(self.partner, "log", lambda record: None)
        missing = "ANTHROPIC_API_KEY" if not option.startswith("gpt-") else "OPENAI_API_KEY"
        try:
            while True:
                given = len(task.updates)  # words already here are the run's own (ThinkTask.context)
                if not os.environ.get(missing):
                    result = thinking.ThinkResult("", False, model=option, error=(
                        f"thinking with {option} needs its key ({missing}); set it under Keys, or choose the other "
                        "model for thinking"))
                else:
                    backend = self.backend(option) if self.backend is not None else thinking.thinker(option)
                    result = await thinking.think(task, backend, self.think_tools(), call_tool, progress, THINK)
                job.result = result.facts()
                if len(task.updates) > given and task.unread() and not result.question and not result.refused:
                    task.previous = job.so_far()  # words came after its last step: it goes on with them, same job
                    continue
                break
        finally:
            self.running.pop(key, None)
            self._steps.pop(ref, None)
        if result.refused:
            other = "GPT-6.1 Sol" if not option.startswith("gpt-") else "Claude Opus 5.5"
            result.say = result.say or ""
            result.error = (f"{option} refused this request on safety grounds ({result.refused}); nothing was done. "
                            f"Offer to try it with {other} for thinking, if the user wants.")
        outcome(result)  # done from the receipts of its acting calls, never from its report alone
        job.result, job.verified = result.facts(), result.ok is True
        facts = {**job.result, "job": job.id}
        if result.question:
            # Waiting on the user: still its job (running), its question said as the job's, with any approval Hands
            # gave for a permission it asked.
            job.asking = result.question
            kind = "job-question"
            facts.update(question=result.question, **({"permission": job.approval} if job.approval else {}))
            self.thinking.set(job, "running")
        else:
            job.asking = ""
            kind = "job-failed" if result.ok is False else "job-result"
            self.thinking.set(job, "failed" if result.ok is False else "done")
        log({"kind": "partner-think", "task": ref, "job": job.id, "run": job.runs, "state": job.state,
             "callId": call_id, "n": n, "model": result.model, "ok": result.ok, "done": result.done,
             "checked": result.checked, "unverified": result.unverified, "question": result.question or None,
             "refused": result.refused, "error": result.error, "rounds": result.rounds, "tools": result.tools,
             "pointAt": result.points, "ms": result.usage.get("ms"),
             "usage": {k: v for k, v in result.usage.items() if k != "ms"}, "doneT": time.time()})
        await self.said_when_landed(ref, "think", facts, result.say, result.points, kind=kind,
                                    receipt=receipt_of(result))

    # --- jobs: think's and the researchers, one list (voice/jobs.py; the spec, 4.4) ---------------------------------
    async def jobs(self, args: dict) -> dict:
        """The Project's think jobs and researchers, numbered together (project_state.jobs)."""
        from .. import project_state

        rows = project_state.jobs(self.hub, self._project())
        return {"ok": True, "jobs": rows, "note": JOBS_NOTE}

    async def update_job(self, args: dict) -> dict:
        """Words for a job: a running think job reads them at its next step; one waiting on its question, or one that
        has ended, runs again with them and what it did so far; a researcher gets them as a note (researcher_note,
        recorded on it, with its receipt)."""
        jid, words = str(args.get("id") or "").strip(), str(args.get("words") or "").strip()
        if not jid or not words:
            return {"ok": False, "result": "failed", "said": "Say which job and what to tell it."}
        job = self.thinking.get(jid)
        if job is None:
            return await self._researcher_job("researcher_note", {"researcher": jid, "text": words}, args)
        if job.kind == "hooke":  # Hooke's own work takes no words once handed over: a change is a request of its own
            return {"ok": False, "result": "failed", "job": jid,
                    "said": "That is Hooke's own work on a request; it takes no new words. Hand the change to Hooke as "
                            "a request of its own."}
        if job.state == "cancelling":
            return {"ok": False, "result": "failed", "job": jid, "said": "It is being cancelled, so it takes no more words."}
        job.added.append(words)
        job.task.updates.append(words)
        if job.state in ("queued", "running") and not job.asking and job.runner is not None and not job.runner.done():
            self.thinking.file(job)
            return {"ok": True, "result": "verified", "job": jid, "said": "It has your words; it reads them at its next step."}
        answered = bool(job.asking)
        job.task.previous = job.so_far()
        job.asking = ""
        self._start_job(job, self.partner.turn(), args.get("_call_id"))
        return {"ok": None, "result": "running", "job": jid,
                "said": ("It has your answer and carries on; you hear when it is done." if answered
                         else "It takes that up again; you hear when it is done.")}

    async def cancel_job(self, args: dict) -> dict:
        """Cancels a think job (its task stops; "cancelled" is said only when the job confirms it) or a researcher
        (cancel_researcher, verified only when its record says cancelled). Talking over the voice never does this."""
        from .jobs import ENDED

        jid = str(args.get("id") or "").strip()
        if not jid:
            return {"ok": False, "result": "failed", "said": "Say which job to cancel."}
        job = self.thinking.get(jid)
        if job is None:
            return await self._researcher_job("cancel_researcher", {"researcher": jid}, args)
        if job.state in ENDED:
            return {"ok": False, "result": "failed", "job": jid,
                    "said": f"Nothing to cancel: it had already ended ({job.state})."}
        if job.kind == "hooke":  # a hand-off: stopped as stop_work stops it
            return await self._stop(job)
        if job.runner is not None and not job.runner.done():
            self.thinking.set(job, "cancelling")
            job.runner.cancel()
            return {"ok": None, "result": "running", "job": jid,
                    "said": "Cancelling it; it has not stopped yet, and you hear when it has."}
        # Waiting on its question, nothing running: cancelled now, and its question is not asked.
        job.asking = ""
        self.thinking.set(job, "cancelled")
        bus = getattr(getattr(self.partner, "session", None), "bus", None)
        waiting = bus.result_for(job.ref()) if bus is not None else None
        if waiting is not None and waiting.kind == "job-question" and waiting.due:
            bus.told(waiting)
        return {"ok": True, "result": "verified", "job": jid, "said": "It is cancelled; it was waiting for your answer."}

    async def _researcher_job(self, tool: str, args: dict, call: dict) -> dict:
        """A researcher as a job: the researcher tool, through Hands (its record, its receipt)."""
        if tool not in (getattr(self.brain.registry, "tools", {}) or {}):
            return {"ok": False, "result": "failed",
                    "said": "There is no job or researcher by that id here; jobs lists them."}
        return await self._act(tool, args, self.partner.turn(), False, str(call.get("_call_id") or "") or None, None)
