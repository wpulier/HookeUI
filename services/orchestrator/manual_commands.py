"""Manual viewport operations, including admission, replay, cancellation and receipts."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import json
import math

from .brain.registry import ToolContext, ToolFailed
from .command_log import log_quietly
from .research import ResearchRefused


@dataclass(eq=False)
class _ManualCommand:
    body: str
    cursor: "_ManualCursor"
    correlation: str
    sequence: int | None
    day_generation: object
    issued_session: int
    workspace_generation: int
    ticket: object = None
    context: object = None
    driver: object = None
    run: object = None
    revoked: str | None = None
    error: str | None = None
    settled: bool = False
    capture_parent: str | None = None
    runs: tuple = ()
    reply_for: str = "present"


@dataclass(eq=False)
class _ManualCursor:
    socket: object
    profile: object
    highest: int = 0
    expired: int = 0
    revoked: bool = False
    entries: OrderedDict = field(default_factory=OrderedDict)


class NativeManualCommands:
    """Original Registry work owned by App; bounded transport replay, not a proof store.

    Canonical cursors occupy the core's bounded workspace slots. Only the current
    server incarnation is retained there; a trusted adapter must issue a fresh
    epoch when reconnecting. Equal-epoch reacceptance keeps its revoked cursor.
    Legacy random correlations have a separate, explicit App-lifetime limit.
    """
    WINDOW, TOTAL, PENDING, PENDING_TOTAL, BODY_BYTES = 32, 256, 4, 32, 65536
    # The accepted observation has its own compact 64 KiB contract. A request
    # pin adds bounded IDs/timing around it; JSON whitespace is not payload.
    PIN_BYTES = 65536 + 2048

    def __init__(self, app):
        self.app = app
        self.cursors = {}
        self.legacy = {}  # at most TOTAL admitted keys, including retired keys
        self.pending = {}  # at most PENDING_TOTAL; actual Ticket -> original work

    def _discard_retired(self, cursor):
        if not cursor.revoked:
            return
        # H/F survive retirement; only genuine unfinished originals need bodies.
        pending = {id(entry) for entry in self.pending.values() if entry.cursor is cursor}
        for sequence, entry in tuple(cursor.entries.items()):
            if id(entry) not in pending:
                cursor.entries.pop(sequence)

    def _canonical_count(self):
        # Temporary identity sets read the existing owners, never another ledger.
        cursors = {id(cursor): cursor for cursor in self.cursors.values()}
        for entry in self.pending.values():
            cursors[id(entry.cursor)] = entry.cursor
        entries = {id(entry) for cursor in cursors.values() for entry in cursor.entries.values()}
        entries.update(id(entry) for entry in self.pending.values() if entry.sequence is not None)
        return len(entries)

    def accepted(self, socket, profile):
        ws = profile.ref.workspace_id
        previous = self.cursors.get(ws)
        if previous is not None and previous.profile.ref == profile.ref:
            previous.revoked = True
            self._discard_retired(previous)
            return  # never reset H/F for an identically reaccepted wire epoch
        if previous is not None:
            self.gone(previous.socket)
        self.cursors[ws] = _ManualCursor(socket, profile)

    def gone(self, socket):
        for cursor in self.cursors.values():
            if cursor.socket is socket:
                cursor.revoked = True
                self._discard_retired(cursor)
        for entry in tuple(self.pending.values()):
            if entry.cursor.socket is socket:
                entry.cursor.revoked = True
                self._discard_retired(entry.cursor)  # includes an older pending incarnation
                entry.revoked = "the original workspace connection was retired"
                entry.ticket.cancel(entry.revoked)
        for key, entry in tuple(self.legacy.items()):
            if entry is not None and entry.settled and entry.cursor.socket is socket:
                self.legacy[key] = None  # bounded retirement marker, no result/socket/pin

    def retire(self, why):
        # Day/reset revokes originals, not the accepted stream's H/F namespace.
        for entry in tuple(self.pending.values()):
            entry.revoked = why
            entry.ticket.cancel(why)
        for key, entry in tuple(self.legacy.items()):
            if entry is not None and entry.settled:
                self.legacy[key] = None

    def _origin(self, socket, supplied, run):
        from .capture import RUN
        from .workspace_observation import ObservationError
        try:
            profile = self.app.hub.screen._profile(socket)
        except TypeError:
            raise ObservationError("CLIENT_MISMATCH", "a client dictionary is not an accepted socket") from None
        if supplied is not None and supplied != profile.ref.wire():
            raise ObservationError("CLIENT_MISMATCH", "manual proposal belongs to another connection")
        if profile.app_run_id != RUN or (run is not None and run != RUN):
            raise ObservationError("RUN_MISMATCH", "manual proposal belongs to another app run")
        cursor = self.cursors.get(profile.ref.workspace_id)
        if cursor is None or cursor.socket is not socket or cursor.profile is not profile or cursor.revoked:
            raise ObservationError("CLIENT_MISMATCH", "manual connection was retired; accept a fresh server epoch")
        return cursor

    def _reason(self, entry):
        from .ticket import generations
        from .presentations import PresentationError
        cursor = entry.cursor
        if entry.revoked:
            return entry.revoked
        if (cursor.revoked or self.app.hub.screen._accepted.get(cursor.socket) is not cursor.profile
                or self.cursors.get(cursor.profile.ref.workspace_id) is not cursor):
            return "the original accepted workspace incarnation was retired"
        if (entry.issued_session != generations(self.app.hub).value("session")
                or not self.app.day.current(entry.day_generation)):
            return "the original manual request belongs to another session"
        try:
            generation = self.app.services.presentations.workspace_generation(self.app._binding_context(cursor.profile.ref))
        except PresentationError as exc:
            return exc.reason
        if generation != entry.workspace_generation:
            return "the workspace reset since the original manual request"
        return None

    def guard(self, ticket, ctx, *, allow_cancelled=False):
        entry = self.pending.get(ticket)
        if entry is None:
            return None  # other callers keep their existing App policy
        why = self._reason(entry)
        if not why and (ticket.closed or ticket.admission is None):
            why = "the original manual request is no longer active"
        if not why and not allow_cancelled:
            why = ticket.superseded("session")
        original = entry.context
        run = next((run for run in original.steps.runs.values()
                    if run.occurrence is not None and run.occurrence.action_id == ctx.owner), None) if original is not None else entry.run
        number = run.step[0] if run is not None and run.step else 1
        if not why and (original is None or original.admission is not ticket.admission
                or ctx.request_id != ticket.admission.request_id or run is None
                or run.occurrence is None or ctx.owner != run.occurrence.action_id
                or original.steps.occurrences.get(number) != run.occurrence):
            why = "the original manual request/action no longer owns this work"
        if why and not allow_cancelled:
            # A core observation reader can swallow PresentationError. This
            # original manual guard must fail the real Registry operation before
            # its completion taps/logs can report success from that receipt.
            if run is not None and run.occurrence is not None:
                run.outcome = {**(run.outcome or {}), "requestId": run.occurrence.request_id,
                    "actionId": run.occurrence.action_id, "status": "failed",
                    "failure": {"code": "REQUEST_CANCELED", "reason": why}}
            raise ToolFailed(why, next="send a new request from the current studio")
        return why

    @staticmethod
    def _envelope(cursor, sequence, **values):
        if sequence is not None:
            values.update(manualSeq=sequence, highestManualSeq=cursor.highest,
                          expiredThroughManualSeq=cursor.expired)
        return values

    def _refused(self, cursor, sequence, code, why, *, not_admitted=False):
        return self._envelope(cursor, sequence, ok=False, code=code, error=why,
                              manualStatus="not-admitted" if not_admitted else "expired",
                              **({"notAdmitted": True} if not_admitted else {}))

    def _project(self, entry):
        run = entry.run
        if run is None and entry.context is not None:
            run = entry.context.steps.runs.get(1)
        if run is None:
            return self._envelope(entry.cursor, entry.sequence, ok=False, error=entry.error or "manual operation could not start")
        runs = entry.runs or (run,)
        error = entry.error
        if entry.reply_for == 'research-open-capture' and not error:
            error = next((r.summary for r in runs if r.ok is False), None)
        return self._envelope(entry.cursor, entry.sequence, ok=entry.error is None and all(r.ok is not False for r in runs),
                              pending=not entry.settled, manualStatus="retained",
                              run=run.wire(), summary=run.summary,
                              **({"steps": [r.wire() for r in runs]} if entry.capture_parent else {}),
                              **({"error": error} if error else {}))

    def _finish(self, entry):
        if entry.settled:
            return
        if entry.context is not None:
            entry.run = entry.context.steps.runs.get(1)
        self.pending.pop(entry.ticket, None)
        entry.settled = True
        # Registry owns outcome/output history. No second success/result copy,
        # observation pin, capture or prepared source is retained for replay.
        entry.context = entry.ticket = entry.driver = None
        self._discard_retired(entry.cursor)
        if entry.sequence is None and self._reason(entry) is not None:
            self.legacy[entry.correlation] = None

    def _check_base(self, cursor, base, observed):
        from .workspace_observation import ObservationError
        if base is None:
            return
        if observed is None:
            raise ObservationError("OBSERVATION_INCOMPLETE", "manual control needs its current observed target")
        rows = {row["id"]: row for row in observed.wire()["items"]}
        for iid, proposed in base.items():
            actual = self.app.services.presentations.get(cursor.profile.ref.workspace_id, iid)
            row = rows.get(iid)
            expected = {"sourceGeneration": actual.source_generation,
                        "lifetimeGeneration": actual.lifetime_generation,
                        "propertyVersions": dict(actual.property_versions)}
            if (proposed != expected or row is None
                    or any(row.get(key) != value for key, value in expected.items())):
                raise ObservationError("TARGET_REVISED", "that exact window changed before the manual request")

    async def replay(self, cursor, key, body, sequence=None):
        """Look up an admitted original before any mutable source resolution."""
        entries = cursor.entries if sequence is not None else self.legacy
        if key not in entries:
            return None
        entry = entries[key]
        if entry is None:
            return self._refused(cursor, sequence, "MANUAL_REVOKED", "that legacy correlation has been retired")
        if entry.cursor is not cursor or entry.body != body:
            return self._refused(cursor, sequence, "MANUAL_REPLAY_CHANGED", "a replay must retain its original connection and complete command body")
        why = self._reason(entry)
        if why:
            return self._refused(cursor, sequence, "MANUAL_REVOKED", why)
        if not entry.settled:
            await asyncio.shield(entry.driver)
        return self._project(entry)

    async def submit(self, socket, message, args, body, sequence, base, *, capture_parent=None,
                     prepared_source_check=None, resolve_capture=None, reply_for="present"):
        from . import ticket as tickets
        from .workspace_observation import ObservationError
        from .presentations import PresentationError
        cursor = self._origin(socket, message.get("client"), message.get("appRunId"))
        when_asked = self.app.brain.board.when_asked()
        key = sequence if sequence is not None else message["requestId"]
        entries = cursor.entries if sequence is not None else self.legacy
        replayed = await self.replay(cursor, key, body, sequence)
        if replayed is not None:
            return replayed
        if sequence is not None:
            if sequence <= cursor.highest:
                return self._refused(cursor, sequence, "MANUAL_EXPIRED", "this sequence is outside the retained manual horizon; it cannot be executed again")
            cursor.highest = sequence  # synchronous intake, even definitive capacity refusal
        pending_origin = sum(entry.cursor is cursor for entry in self.pending.values())
        capacity = len(self.pending) >= self.PENDING_TOTAL or pending_origin >= self.PENDING
        if sequence is None:
            capacity = capacity or len(self.legacy) >= self.TOTAL
        else:
            while len(cursor.entries) >= self.WINDOW:
                oldest = next(iter(cursor.entries.values()))
                if not oldest.settled:
                    capacity = True
                    break
                cursor.entries.popitem(last=False)
                cursor.expired = oldest.sequence
            capacity = capacity or self._canonical_count() >= self.TOTAL
        if capacity:
            return self._refused(cursor, sequence, "MANUAL_CAPACITY", "manual work is at capacity; retry admitted work with its original packet",
                                 not_admitted=True)
        try:
            # Existing Screen ingress owns inline validation. No new HTTP grant
            # or browser field can create the accepted socket/profile authority.
            if "screen" in message:
                self.app.hub.screen.report(message["screen"], client=socket)
            self._check_base(cursor, base, self.app.hub.screen.observation(socket))
            request = tickets.issue(self.app.hub, "command", asked=self.app.day.here(), channel="studio")
            try:
                with tickets.using(request):
                    pin = self.app.hub.screen.pin(socket, request_id=request.admission.request_id,
                        timing="client-send" if "screen" in message else "server-receive-legacy")
                    if len(json.dumps(pin.wire(), allow_nan=False, separators=(",", ":")).encode()) > self.PIN_BYTES:
                        raise ObservationError("INVALID_REPORT", "manual request pin exceeds its bounded allowance")
                    self._check_base(cursor, base, pin.observation)
                    if capture_parent is not None:
                        self._capture_parent(cursor, pin, capture_parent)
            except Exception:
                request.close()
                raise
        except (ObservationError, PresentationError) as exc:
            return self._refused(cursor, sequence, exc.code, str(exc), not_admitted=True)
        if capture_parent is not None:
            source_check = prepared_source_check
            async def check_capture_parent():
                if source_check is not None:
                    await source_check()
                # Layout is optional on phones; original report ownership and
                # lifetime are not. This synchronous check is the last work
                # after preparation, immediately before native admission.
                self._capture_parent(cursor, pin, capture_parent, after_preparation=True)
            prepared_source_check = check_capture_parent
        info = self.app.hub.latest_info
        ctx = ToolContext("studio", 0, info.id if info else None, "Manual workspace control", asked=request.asked,
            actor="you", admission=request.admission, request_id=request.admission.request_id, client=socket,
            workspace_id=cursor.profile.ref.workspace_id, request_snapshot=pin, board=self.app.brain.board,
            when_asked=when_asked, prepared_source_check=prepared_source_check)
        entry = _ManualCommand(body, cursor, message["requestId"], sequence,
            getattr(request.asked, "generation", None), request.issued["session"],
            self.app.services.presentations.workspace_generation(self.app._binding_context(cursor.profile.ref)),
            ticket=request, context=ctx, capture_parent=capture_parent['id'] if capture_parent else None,
            reply_for=reply_for)
        # Transport correlation is not execution authority. Publish it before
        # starting the Runner so a delayed native delivery keeps its browser's
        # initiating arrangement even when that browser has navigated away.
        try:
            socket.offer(json.dumps({"type": "presentation-admitted", "requestId": entry.correlation,
                "executionRequestId": request.admission.request_id,
                "client": cursor.profile.ref.wire(), "appRunId": self.app.services.presentations.app_run}))
        except Exception as exc:
            request.close()
            raise ToolFailed("The requesting studio could not receive this operation",
                             next="reconnect and open the retained result again") from exc
        entries[key] = entry
        self.pending[request] = entry
        # One shared caller task registered before the first await. Each socket
        # waiter is shielded; canceling it cannot cancel the original Runner.
        entry.driver = asyncio.create_task(self._drive(entry, args, resolve_capture=resolve_capture))
        request.track(entry.driver)
        await asyncio.shield(entry.driver)
        return self._project(entry)

    async def _drive(self, entry, args, *, resolve_capture=None):
        from .ticket import using
        from .brain.actions import ActionRunner
        request, ctx = entry.ticket, entry.context

        async def late(run, original):
            if entry.reply_for == 'research-open-capture':
                return  # this bounded control awaits the complete fixed plan below
            if run.sequence is not None:
                await asyncio.shield(run.sequence)
            self._finish(entry)
            if self._reason(entry) is None:
                reply = {"type": "result", "for": entry.reply_for, "requestId": entry.correlation,
                         **self._project(entry)}
                entry.cursor.socket.offer(json.dumps(reply))

        with using(request):
            try:
                if resolve_capture is not None:
                    from dataclasses import asdict
                    resource = await resolve_capture()
                    why = self._reason(entry) or request.cancelled
                    if why:
                        raise ToolFailed(why, next="open the retained capture from the current studio")
                    args = {**args, 'source': asdict(resource)}
                runner = ActionRunner(self.app.brain.registry, self.app.hub, lambda: None,
                                      late, board=self.app.brain.board, log=self.app.agent.log)
                plan = [("present", args)]
                if entry.capture_parent:
                    width = ctx.request_snapshot.observation.wire()['viewport']['layoutSize'][0]
                    if width > 960:
                        plan[0] = ('present', {**args, 'relation': {'kind':'beside',
                            'reference': {'instanceId':entry.capture_parent}, 'gapPx':12, 'align':'top'}})
                    # Fixed local control, not a client-supplied tool plan. The
                    # second step names only this open's output and its report.
                    plan.append(("present", {"do": "group", "targets": [
                        {"step": 1, "output": 0}, {"instanceId": entry.capture_parent}]}))
                runs = await runner.run(plan, ctx)
                entry.runs = tuple(runs)
                entry.run = runs[0]
                if entry.reply_for == 'research-open-capture' and runs[0].sequence is not None:
                    await asyncio.shield(runs[0].sequence)
                if entry.run.ok is not None:
                    if entry.run.sequence is not None:
                        await asyncio.shield(entry.run.sequence)
                    self._finish(entry)
            except (ResearchRefused, ToolFailed) as exc:
                entry.error = str(exc)
                self._finish(entry)
            except asyncio.CancelledError:
                entry.error = "the original manual operation was canceled"
                self._finish(entry)
                raise
            except Exception as exc:
                log_quietly(self.app, {"kind": "command-error", "command": "present",
                                       "error": f"{type(exc).__name__}: {exc}"[:300]})
                entry.error = "the manual operation could not start; try again"
                self._finish(entry)
            finally:
                request.seal()

    def _capture_parent(self, cursor, pin, selected, *, after_preparation=False):
        """The original Send must show this exact report in this browser."""
        from .presentations import PresentationError
        state = self.app.services.presentations.get(cursor.profile.ref.workspace_id, selected['id'])
        row = next((r for r in pin.observation.wire()['items'] if r['id'] == selected['id']), None)
        if not state.open or state.source.kind != 'written' or row is None or not row.get('visible'):
            raise PresentationError('source_identity_mismatch', 'the requesting report window is no longer visible')
        if (row.get('lifetimeGeneration') != state.lifetime_generation
                or row.get('sourceGeneration') != state.source_generation
                or row.get('propertyVersions') != dict(state.property_versions)):
            raise PresentationError('target_revised', 'the requesting report changed after this request was sent')
        if after_preparation:
            latest = self.app.hub.screen.observation(cursor.socket)
            current = latest.wire() if latest is not None else None
            visible = next((r for r in current['items'] if r['id'] == selected['id']), None) if current else None
            if (visible is None or not visible.get('visible')
                    or any(visible.get(k) != row.get(k) for k in
                           ('lifetimeGeneration', 'sourceGeneration', 'propertyVersions'))
                    or current['viewport'] != pin.observation.wire()['viewport']):
                raise PresentationError('target_revised', 'the original report or visible area changed while preparing its captured view')
        with_context = self.app._binding_context(cursor.profile.ref)
        lease = self.app.services.prepared_sources.borrow(row.get('sourceToken'), with_context)
        try:
            ref = state.source.to_wire()['identity'].get('resource', {})
            report = lease.to_wire().get('report') or {}
            basis = report.get('findingRevision') or {}
            if (not state.source.same_identity(lease.source) or ref.get('day') != selected['day']
                    or ref.get('id') != selected['rid'] or basis.get('version') != selected['findingVersion']
                    or basis.get('digest') != selected['findingDigest']):
                raise PresentationError('source_identity_mismatch', 'the capture belongs to another findings revision')
        finally:
            lease.release()


def _manual_proposal(message):
    """Closed transport translation; server Registry alone allocates occurrences."""
    from .workspace_observation import ObservationError

    def bad(why):
        raise ObservationError("INVALID_MANUAL", why)

    def finite(value):
        try:
            return type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            return False

    try:
        body = json.dumps(message, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError):
        bad("manual proposal needs bounded JSON primitives")
    # The control and its observation have separate existing budgets. A rich, valid
    # screen report is transport context, not part of the 64 KiB control payload.
    control = {key: value for key, value in message.items() if key != "screen"}
    if len(json.dumps(control, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()) > NativeManualCommands.BODY_BYTES:
        bad("manual proposal exceeds 64 KiB")
    if "screen" in message:
        from .workspace_observation import Limits
        if len(json.dumps(message["screen"], allow_nan=False, separators=(",", ":")).encode()) > Limits().wire_bytes:
            bad("inline screen report exceeds its observation budget")
    message = json.loads(body)  # detach all admitted arguments before queueing
    if message.get("type") != "present":
        bad("manual proposal type must be present")
    if "client" in message:
        value = message["client"]
        if (not isinstance(value, dict) or set(value) != {"workspaceId", "clientId", "pageEpoch", "connectionEpoch"}
                or any(not isinstance(v, str) or not 1 <= len(v) <= 256 for v in value.values())):
            bad("manual client metadata needs the complete bounded origin")
    if "appRunId" in message and (not isinstance(message["appRunId"], str) or not 1 <= len(message["appRunId"]) <= 256):
        bad("manual app run metadata needs a bounded identifier")
    canonical = "schema" in message
    correlation = ("requestId", "commandId", "actionId") if canonical else ("requestId", "actionId")
    for key in correlation:
        if not isinstance(message.get(key), str) or not 1 <= len(message[key]) <= 256:
            bad("manual correlation needs bounded opaque identifiers")
    transport = {"type", "requestId", "actionId", "client", "appRunId", "screen"}
    if canonical:
        allowed = transport | {"schema", "manualSeq", "commandId", "op", "targets", "values", "base"}
        if (set(message) - allowed or message.get("schema") != "presentation-manual-v2"
                or not {"client", "appRunId", "targets", "values", "base"} <= set(message)):
            bad("canonical manual proposal has undeclared or missing fields")
        sequence = message.get("manualSeq")
        if type(sequence) is not int or not 1 <= sequence <= 2 ** 53 - 1:
            bad("manualSeq needs a positive safe integer")
        targets, values, op = message["targets"], message["values"], message.get("op")
        fields = {"zoom": {"level", "factor", "fit", "size"}, "pan": {"center"}, "move": {"position"},
                  "resize": {"size"}, "front": set(), "close": set(), "opacity": {"value"}, "hide": set(), "restore": set(), "group": set(), "ungroup": set()}
        if (not isinstance(targets, list) or not (2 <= len(targets) <= 8 if op == "group" else len(targets) == 1)
                or any(not isinstance(iid, str) or not 1 <= len(iid) <= 256 for iid in targets)
                or len(set(targets)) != len(targets) or not isinstance(op, str) or op not in fields
                or not isinstance(values, dict) or set(values) - fields[op]):
            bad("manual control needs exact distinct targets and a supported operation; grouping needs two to eight")
        if op == "zoom":
            if len(set(values) - {"size"}) != 1 or not (values.get("fit") is True or
                    any(finite(values.get(key)) and values[key] > 0 for key in ("level", "factor"))):
                bad("manual zoom needs one positive level/factor or fit:true")
            if "size" in values:
                size = values["size"]
                if (values.get("fit") is not True or not isinstance(size, list) or len(size) != 2
                        or any(not finite(v) or v <= 0 for v in size)):
                    bad("manual fit size needs two positive finite values")
        if op == "opacity" and (set(values) != {"value"} or not finite(values["value"]) or not 0 <= values["value"] <= 1):
            bad("manual opacity needs a fraction between zero and one")
        if op in ("pan", "move", "resize"):
            key = {"pan": "center", "move": "position", "resize": "size"}[op]
            point = values.get(key)
            if (set(values) != {key} or not isinstance(point, list) or len(point) != 2
                    or any(not finite(v) for v in point)
                    or op == "pan" and any(v < 0 or v > 1 for v in point)
                    or op == "resize" and any(v <= 0 for v in point)):
                bad("manual geometry needs its declared two finite values")
        base = message["base"]
        if (not isinstance(base, dict) or set(base) != set(targets)
                or any(not isinstance(base[iid], dict)
                       or set(base[iid]) != {"sourceGeneration", "lifetimeGeneration", "propertyVersions"} for iid in targets)):
            bad("manual base needs complete target generation/version fields")
        for proposed in base.values():
            versions = proposed["propertyVersions"]
            if (type(proposed["sourceGeneration"]) is not int or proposed["sourceGeneration"] < 1
                    or not isinstance(proposed["lifetimeGeneration"], str)
                    or not 1 <= len(proposed["lifetimeGeneration"]) <= 256
                    or not isinstance(versions, dict) or not versions or len(versions) > 16
                    or any(not isinstance(k, str) or not 1 <= len(k) <= 256 or type(v) is not int or v < 0
                           for k, v in versions.items())):
                bad("manual base generations and property versions are invalid")
        args = ({"do": op, "targets": [{"instanceId": iid} for iid in targets]} if op == "group"
                else {"do": op, "what": {"instanceId": targets[0]}})
        if op == "zoom": args["zoom"] = values
        elif op == "opacity": args["value"] = str(values["value"])
        elif op == "pan": args["center"] = values["center"]
        elif op in ("move", "resize"):
            key, coordinates = ("position", ("x", "y")) if op == "move" else ("size", ("width", "height"))
            args[key] = dict(zip(coordinates, values[key]))
    else:
        # Qualified legacy tool shape: finite, explicitly limited correlation
        # retirement. It neither requires an HTTP grant nor gains canonical H/F.
        fields = {"do", "what", "instance", "source", "title", "zoom", "center", "position", "size", "targets", "relation"}
        if set(message) - (transport | fields):
            bad("qualified manual proposal has undeclared fields")
        args = {key: value for key, value in message.items() if key in fields}
        operations = {"open": {"source", "title"}, "duplicate": set(), "split": set(),
            "close": set(), "front": set(), "zoom": {"zoom"}, "pan": {"center"},
            "move": {"position"}, "resize": {"size"}, "arrange": {"targets", "relation"},
            "beside": {"targets", "relation"}}
        op = args.get("do")
        if (not isinstance(op, str) or op not in operations
                or set(args) - (operations[op] | {"do", "what", "instance"})
                or "what" in args and "instance" in args):
            bad("qualified manual operation has conflicting or unused arguments")
        sequence, base = None, None
    return args, body, sequence, base
