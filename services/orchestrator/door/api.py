"""The door for outside agents: /api/agent/v1/ (ADR 0026; services/orchestrator/door/AGENTS.md).

Every door request is checked the same way before anything else: a loopback Host (DNS rebinding), no Origin (browsers
send one; the door is not for pages) and, if given, the one contract version. Asking for a pending connection and
claiming it with its secret are the only routes without a token. The studio's own routes (answering a request, the
list, Disconnect) are under /api/agent-connections and need the studio's Origin and header, as other studio writes do.
"""
from __future__ import annotations

import asyncio
import json
import os

from fastapi import Request
from fastapi.responses import JSONResponse

from .connections import Connections, Refused
from .contract import CONTRACT, describe
from . import native
from .operations import Operations

PREFIX = "/api/agent/v1"
INTERFACE = 1  # this door's version; the CLI and skill say which they need
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1"}
PAGE = __import__("re").compile(r"^#(measurements|models|toolbox|assets|sessions)(/[A-Za-z0-9_.-]+)?(\?[A-Za-z0-9=&._%-]*)?$")
PAGE_SIZE = 20
STATES = {"ready": "available", "needs-setup": "setup", "unavailable": "unavailable", "broken": "broken"}


def _no_store(value: dict, status: int = 200) -> JSONResponse:
    return JSONResponse(value, status_code=status, headers={"Cache-Control": "no-store", "Hooke-Contract": CONTRACT})


def _refusal(error: Refused) -> JSONResponse:
    return _no_store(error.wire(), error.status)


def _host(request: Request) -> str:
    host = request.headers.get("host") or ""
    if host.startswith("["):
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def guard(request: Request) -> None:
    """What every door request must be, before its token is even read."""
    if _host(request) not in LOOPBACK_HOSTS:
        raise Refused(403, "not-local", "Hooke's agent door answers only on this Mac's loopback address.",
                      next="connect through the hooke command on this Mac")
    if request.headers.get("origin") is not None:
        raise Refused(403, "browser-refused", "Web pages cannot use Hooke's agent door.",
                      next="use the hooke command, not a web page")
    asked = request.headers.get("hooke-contract")
    if asked is not None and asked != CONTRACT:
        raise Refused(400, "contract-version", f"This copy of Hooke speaks contract {CONTRACT}, not {asked}.",
                      next="update the hooke command or Hooke so they match")


@__import__("functools").lru_cache(maxsize=1)
def build_identity() -> dict:
    """This process's source identity, read once: it is fixed at startup (build_info.identity), and a source checkout
    hashes every file to say it."""
    from ..build_info import identity
    return identity()


def playbook(environ=os.environ) -> str:
    """The page an agent follows to connect to this app's channel: Beta has its own (hooke-web site/get-started-beta.md)."""
    return ("https://hookeui.org/get-started-beta.md" if environ.get("HOOKE_CHANNEL") == "beta"
            else "https://hookeui.org/get-started.md")


def app_version() -> str | None:
    from ..build_info import PACKAGED
    try:
        return json.loads(PACKAGED.read_text()).get("version")
    except (OSError, ValueError, AttributeError):
        return None


async def listing(built) -> list[dict]:
    """Everything this Hooke may run for an agent (listing.py): gathered on the event loop, described in a thread."""
    from .listing import describe_all, gather
    gathered = gather(built)
    from .project_actions import descriptors
    from .studies import descriptors as study_descriptors
    build = build_identity()
    return await asyncio.to_thread(describe_all, gathered, build) + descriptors(build) + study_descriptors(build)


async def _listed(built) -> list[dict]:
    found = listing(built)
    return await found if hasattr(found, "__await__") else found


DOOR_ACTIONS = ("example", "open")  # the door's own actions; every other `tool` is a capability of the listing


def example_identity() -> tuple[str | None, str | None]:
    """The example's input revision (its image's SHA-256) and the generation of the capability it runs."""
    import hashlib
    from gpu_worker import manifests as catalog
    from .. import examples
    from ..capability_identity import generation_of
    try:
        digest = hashlib.sha256(examples.human_mitosis(preview=True).read_bytes()).hexdigest()  # what the guide analyses
    except (OSError, ValueError, KeyError):
        digest = None  # damaged or missing: the guide itself refuses and says so
    m = catalog.get("basic-bright-objects")
    return digest, (generation_of(m) if m is not None else None)


def register(app, built, studio_origin, header: str) -> Connections:
    connections = Connections(built.paths.home)
    built.agent_connections = connections
    from .project_grants import GrantConfirmations
    grant_confirmations = GrantConfirmations(built, connections)
    operations = Operations(built.paths.home, locations=getattr(getattr(built, 'day', None), 'locations', None))
    built.agent_operations = operations
    if getattr(built, 'hub', None) is not None:
        built.hub.agent_operations = operations
        built.hub.study_research_manager = getattr(built, 'research', None)

    def announce() -> None:
        """Tell open studios what is waiting and who is connected (the confirm sheet and the list draw from it)."""
        hub = getattr(built, "hub", None)
        clients = getattr(hub, "clients", None) or ()
        if not clients:
            return
        message = json.dumps({"type": "agent-connections", **({"reviews": True} if built.repositories.pending else {}), "pending": [p.wire() for p in connections.pending()],
                              "connections": [c.wire() for c in connections.connections()], "playbook": playbook(), "channel": os.environ.get("HOOKE_CHANNEL") or "development"})
        for client in list(clients):
            client.offer(message)

    built.announce_agent_connections = announce  # the conductor's launches appear in Connected agents too

    def studio(request: Request, writes: bool) -> None:
        if _host(request) not in LOOPBACK_HOSTS:
            raise Refused(403, "not-local", "Only this Mac's Hooke window may do that.", next="use Hooke on this Mac")
        if writes and (not studio_origin(request.headers.get("origin"), request.url.port)
                       or request.headers.get(header) != "agent-connections"):
            raise Refused(403, "studio-only", "Only the Hooke window may answer or end a connection.",
                          next="use Hooke on this Mac")

    def owner_read(request: Request) -> None:
        """Native window identity, or the explicitly enabled development Studio only."""
        import secrets
        studio(request, writes=False)
        if request.headers.get('authorization'):
            raise Refused(403, 'owner-only', 'Project access choices belong to the owner window.', next='use Settings in Hooke')
        expected = os.environ.get('HOOKE_STUDIO_TOKEN')
        given = request.headers.get('x-hooke-studio') or ''
        if expected:
            if secrets.compare_digest(given, expected):
                return
        elif native.public_key() is None and os.environ.get('HOOKE_DEV_CONFIRM') == '1':
            # Same-origin GET may omit Origin; Referer still supplies the Studio's origin.
            from urllib.parse import urlsplit
            source = request.headers.get('origin') or request.headers.get('referer') or ''
            parsed = urlsplit(source)
            origin = f'{parsed.scheme}://{parsed.netloc}'
            if studio_origin(origin, request.url.port) and request.headers.get(header) == 'agent-connections':
                return
        raise Refused(403, 'owner-only', 'Project access choices need the owner window.', next='open Settings in Hooke')

    async def body(request: Request) -> dict:
        try:
            value = await request.json()
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise Refused(400, "bad-request", "The request needs a JSON object.", next="update the hooke command")
        return value

    # --- connecting ---------------------------------------------------------------------------------------------------
    @app.post(f"{PREFIX}/connect")
    async def connect(request: Request) -> JSONResponse:
        try:
            guard(request)
            value = await body(request)
            repo = value.get("repository")
            target = built.repositories.connect_target(repo) if repo is not None else None
            p = connections.request(value.get("label"), value.get("kind"), value.get("secretSha256"))
            if target is not None and native.public_key() is not None:
                p.repo_scope = built.repositories.scope(p, repo, target)
        except Refused as error:
            return _refusal(error)
        announce()
        return _no_store({"ok": True, "pending": p.wire(),
                          "next": f"confirm {p.label} in the Hooke window; its code is {p.code}"}, 202)

    @app.post(PREFIX + "/connect/{pid}/claim")
    async def claim(pid: str, request: Request) -> JSONResponse:
        try:
            guard(request)
            value = await body(request)
            p, c, token = await asyncio.to_thread(connections.claim, pid, value.get("secret"))
        except Refused as error:
            if error.code in ("declined",):
                announce()
            return _refusal(error)
        if c is None:
            return _no_store({"ok": True, "pending": p.wire(), "next": "waiting for you to confirm it in Hooke"}, 202)
        if p.repo_scope:
            built.repositories.claim(c.actor, p.repo_scope)
        announce()
        return _no_store({"ok": True, "connection": c.wire(), "token": token})

    # --- what a connected agent reads ---------------------------------------------------------------------------------
    def connected(request: Request):
        guard(request)
        return connections.authenticate(request.headers.get("authorization"))

    from .repositories import register as register_repositories
    register_repositories(app, built, connected, owner_read, studio, body, _no_store, _refusal)
    from .studies import register as register_studies
    register_studies(app, built, connected, body, _no_store, _refusal)

    @app.get(f"{PREFIX}/status")
    async def status(request: Request) -> JSONResponse:
        try:
            c = connected(request)
        except Refused as error:
            return _refusal(error)
        build = await asyncio.to_thread(build_identity)
        day = getattr(built, "day", None)
        hub = getattr(built, "hub", None)
        return _no_store({
            "ok": True, "contract": CONTRACT,
            "app": {"name": "HookeUI", "version": await asyncio.to_thread(app_version),
                    "channel": os.environ.get("HOOKE_CHANNEL") or "development",
                    "revision": build.get("revision"), "sourceDigest": build.get("sourceDigest")},
            "interface": {"version": INTERFACE, "minCli": 1, "minSkill": 3,
                "studyQuestions": {"list": "GET studies/{study}/questions?session={project}",
                    "context": "GET studies/{study}/questions/{question}?session={project}",
                    "ask": "POST studies/{study}/questions",
                    "answer": "POST studies/{study}/questions/{question}/answer",
                    "answerFields": ["session", "statement", "evidence", "limitations"],
                    "schemas": ["study-question", "study-answer"],
                    "execution": "External agents pick up retained questions; Hooke does not launch them."}},
            "connection": c.wire(),
            "studio": {"open": any(getattr(c, "kind", None) == "studio" for c in (getattr(hub, "clients", None) or ()))},
            "project": {"session": getattr(day, "sid", None)},
        })

    @app.get(f"{PREFIX}/tools")
    async def tools(request: Request, q: str = "", page: int = 1, perPage: int = PAGE_SIZE) -> JSONResponse:
        try:
            connected(request)
        except Refused as error:
            return _refusal(error)
        try:
            found = await _listed(built)
        except Exception as error:  # the list couldn't be read: say so, never an empty list
            return _refusal(Refused(503, "catalog-unreadable", f"What Hooke can do could not be read: {error}",
                                    next="restart Hooke; if it persists, report a problem from Hooke"))
        terms = [t for t in q.lower().split() if t]
        if terms:
            found = [t for t in found if all(term in " ".join((t["id"], t["name"], t["task"], t.get("description", ""),
                                                                 *(o["type"] for o in t["outputs"]))).lower()
                                             for term in terms)]
        per = min(max(1, perPage), 100)
        pages = max(1, -(-len(found) // per))
        page = min(max(1, page), pages)
        return _no_store({"ok": True, "contract": CONTRACT, "tools": found[(page - 1) * per: page * per],
                          "total": len(found), "page": page, "pages": pages, "perPage": per, "query": q})

    # --- operations: work an agent starts ---------------------------------------------------------------------------
    @app.post(f"{PREFIX}/operations")
    async def start(request: Request) -> JSONResponse:
        """Work an agent starts: the guided example, opening its own file, or running any capability of the listing.
        Each is admitted to disk before it starts (operations.py) and never takes over what the researcher sees."""
        from . import example, work
        try:
            c = connected(request)
            value = await body(request)
            tool, args = value.get("tool"), value.get("args") or {}
            if not isinstance(tool, str) or not tool:
                raise Refused(400, "bad-request", "Say which capability to run.", next="list them with GET tools")
            if not isinstance(args, dict):
                raise Refused(400, "bad-request", "The arguments are one JSON object.", next="send args as an object")
            key = value.get("requestKey")
            from . import project_actions
            if tool in project_actions.SCHEMAS:
                from .schema import validate
                project_actions.authorize(built, tool, value.get('project') or 'new', c.actor)
                declared = next(r for r in project_actions.descriptors(build_identity()) if r['id'] == tool)
                validate(args, declared['inputSchema'])
                project = value.get('project') or 'new'
                project_actions.authorize(built, tool, project, c.actor)
                again = operations.known(key, tool, args, c.actor)
                if again is not None:
                    if again['project'] != project:
                        raise Refused(409, 'request-key-conflict', 'That key names a different Project.', next='use a new request key')
                    return _no_store({'ok': True, 'operation': again, 'made': False})
                record, made = await operations.admit(by=c.actor, label=c.label, tool=tool, project=project,
                    input_revision=None, generation=declared['generation'], params=args, request_key=key,
                    work=lambda record, progress: project_actions.run(built, record, progress))
            elif tool == 'workflow':
                from ..research.studies import service
                from .projects import access
                from .. import agent_runnable
                if not agent_runnable.door_resource('workflow.write'):
                    raise Refused(403, 'action-not-admitted', 'Workflow admission is unavailable.', next='discover available tools')
                from .schema import check
                check(args, 'workflow-admission')
                access(built).require(args['session'], c.actor, write=True)
                access(built).require_workflow(args['session'], args['workflow'])
                record, made = await service(built).start_workflow(**args, request=key, actor=c.actor, label=c.label)
            elif tool == "example":
                if args:
                    raise Refused(400, "bad-request", "The example takes no arguments.", next="send args as {}")
                again = operations.known(key, tool, {}, c.actor)  # a retry finds its work before anything else is checked
                if again is not None:
                    return _no_store({"ok": True, "operation": again, "made": False})
                busy = example.takeover(built, actor=c.actor)  # never under the researcher's eyes (review B3)
                if busy is not None:
                    raise busy
                revision, generation = await asyncio.to_thread(example_identity)
                record, made = await operations.admit(
                    by=c.actor, label=c.label, tool=tool, project="example", input_revision=revision,
                    generation=generation, params={}, request_key=key,
                    work=lambda record, progress: example.run(built, record, progress))
            elif tool == "open":
                path = work.checked_file(args.get("file"))
                if set(args) - {"file"}:
                    raise Refused(400, "bad-request", "open takes only the file's path.", next='send args {"file": "/full/path"}')
                again = operations.known(key, tool, {"file": str(path)}, c.actor)
                if again is not None:
                    return _no_store({"ok": True, "operation": again, "made": False})
                busy = work.takeover(built, c.actor)
                if busy is not None:
                    raise busy
                stat = path.stat()
                record, made = await operations.admit(
                    by=c.actor, label=c.label, tool=tool, project="new",
                    input_revision=f"{path}:{stat.st_size}:{int(stat.st_mtime)}", generation=None,
                    params={"file": str(path)}, request_key=key,
                    work=lambda record, progress: work.open_file(built, record, progress, str(path)))
            else:
                project = value.get("project")
                from .projects import access
                again = operations.known(key, tool, args, c.actor)  # a retry finds its work before anything else is checked
                if again is not None:
                    if again['project'] != project:
                        raise Refused(409, 'request-key-conflict', 'That key names another Project.', next='use a new request key')
                    return _no_store({"ok": True, "operation": again, "made": False})
                listed = {t["id"]: t for t in await _listed(built)}
                found = listed.get(tool)
                if found is None:
                    raise Refused(404, "unknown-capability", f"This Hooke has no capability {tool!r} an agent can run.",
                                  next="list what it has with GET tools")
                if found["state"] != "available":
                    raise Refused(409, "not-ready", f"{found['name']} can't run through the door now: {found.get('why') or found['state']}",
                                  next=found.get("next") or "the researcher can run or set it up in Hooke")
                work.check_args(found["inputSchema"], args, project)
                from .listing import model_places
                work.check_models(args, model_places(built))
                refused = work.own_project(built, project, c.actor)
                if refused is not None:
                    raise refused
                row = next((r for r in built.capability_status()["capabilities"] if r.get("id") == tool), None)
                how = (row or {}).get("how") or {}
                if not how.get("tool"):
                    raise Refused(409, "unknown-capability", f"{tool!r} isn't on Hooke's list any more.",
                                  next="list what it has with GET tools")
                name, preset = how["tool"], dict(how.get("args") or {})
                record, made = await operations.admit(
                    by=c.actor, label=c.label, tool=tool, project=project,
                    input_revision=work.stage_revision(built), generation=found["generation"],
                    params=args, request_key=key,
                    work=lambda record, progress: work.run_capability(built, {**record, "capabilityName": found["name"]},
                                                                      progress, name, preset, args))
        except Refused as error:
            return _refusal(error)
        except (ValueError, OSError, KeyError) as error:
            return _refusal(Refused(400, 'research-refused', str(error), next='inspect the declared inputs and Project access'))
        return _no_store({"ok": True, "operation": record, "made": made}, 202 if made else 200)

    def operation_access(record, caller, write=False):
        from ..day.sid import is_sid
        from .projects import access
        project = record.get('project')
        if is_sid(project):
            access(built).require(project, caller.actor, write=write)
        elif record.get('by') != caller.actor:
            raise Refused(404, 'unknown-operation', 'There is no such operation.', next='list your operations')

    async def observed(record):
        if record.get('storageReadOnly'):
            return record  # retained observation; this host cannot reconcile the execution
        if record.get('execution'):
            from ..research.studies import service
            return await service(built).operation(record)
        return record

    @app.get(f"{PREFIX}/operations")
    async def list_operations(request: Request, limit: int = 20) -> JSONResponse:
        try:
            c = connected(request)
        except Refused as error:
            return _refusal(error)
        def visible(record):
            try:
                operation_access(record, c)
                return True
            except Refused as error:
                if error.status in (403, 404):
                    return False
                raise
        try:
            rows = operations.operations(limit, visible=visible)['operations']
            return _no_store({'ok': True, 'operations': [await observed(row) for row in rows], 'unreadable': []})
        except Refused as error:
            return _refusal(error)

    @app.get(PREFIX + "/operations/{op_id}")
    async def get_operation(op_id: str, request: Request) -> JSONResponse:
        try:
            c = connected(request)
            record = operations.get(op_id)
            operation_access(record, c)
            record = await observed(record)
        except Refused as error:
            return _refusal(error)
        return _no_store({"ok": True, "operation": record})

    @app.post(PREFIX + "/operations/{op_id}/cancel")
    async def cancel_operation(op_id: str, request: Request) -> JSONResponse:
        try:
            c = connected(request)
            record = operations.get(op_id)
            operation_access(record, c, True)
            if record.get('execution'):
                from ..research.studies import service
                execution = record['execution']
                await service(built).workflows.command({'action': 'stop', 'run': execution['id'],
                                                      'session': execution['session']}, actor=c.actor)
                record = await observed(record)
            else:
                record = await operations.cancel(op_id)
        except Refused as error:
            return _refusal(error)
        return _no_store({"ok": True, "operation": record})

    @app.post(f"{PREFIX}/open")
    async def open_in_hooke(request: Request) -> JSONResponse:
        """Show a page in the Hooke window (an exact result's measurements). Done only when a window says it shows it."""
        try:
            connected(request)
            value = await body(request)
            page = value.get("page")
            if not isinstance(page, str) or not PAGE.match(page):
                raise Refused(400, "bad-page", "That is not a page Hooke can open for an agent.",
                              next="use the page an operation gave, such as #measurements/<id>?session=…&revision=…")
            opener = getattr(built, "open_page", None)
            reply = await opener(None, page) if opener is not None else None
        except Refused as error:
            return _refusal(error)
        if reply is None:
            return _no_store({"ok": True, "shown": False, "says": "No Hooke window answered, so it isn't shown yet.",
                              "next": "open Hooke (hooke open), then ask again"})
        visible = reply.get("visible") is not False
        return _no_store({"ok": True, "shown": visible,
                          "says": "Hooke shows it." if visible else "Hooke opened it, but its window is in the background.",
                          **({} if visible else {"next": "bring the Hooke window forward"})})

    # --- the studio's side --------------------------------------------------------------------------------------------
    @app.get('/api/agent-project-access')
    async def project_access_list(request: Request):
        from .projects import access
        try:
            owner_read(request)
            def owner_choices():
                rows = access(built).rows()
                return [{'session': project.id, 'name': project.name,
                         **rows.get(project.id, {'by': 'user', 'grants': {}})}
                        for project in built.day.catalogue.list()]
            result = await asyncio.to_thread(owner_choices)
            return _no_store({'ok': True, 'projects': result,
                             'editable': native.public_key() is not None or os.environ.get('HOOKE_DEV_CONFIRM') == '1',
                             'confirmation': 'native' if native.public_key() is not None else 'development'})
        except (Refused, ValueError, OSError, KeyError) as error:
            return _refusal(error if isinstance(error, Refused) else Refused(503, 'project-access-unreadable',
                str(error), next='reopen the Project before changing access'))

    @app.post('/api/agent-project-access/prepare')
    async def project_access_prepare(request: Request):
        try:
            owner_read(request)  # preparation grants nothing; native signature is authority
            value = await body(request)
            choice = await asyncio.to_thread(grant_confirmations.prepare, value)
            return _no_store({'ok': True, 'choice': choice})
        except (Refused, ValueError, OSError, KeyError, TypeError) as error:
            return _refusal(error if isinstance(error, Refused) else Refused(400, 'project-grant-refused',
                str(error), next='inspect the selected Project and connection'))

    @app.post('/api/agent-project-access/confirm')
    async def project_access_confirm(request: Request):
        try:
            studio(request, writes=False)
            value = await body(request)
            choice = await asyncio.to_thread(grant_confirmations.confirm, value)
            return _no_store({'ok': True, 'choice': choice})
        except (Refused, ValueError, OSError, KeyError, TypeError) as error:
            return _refusal(error if isinstance(error, Refused) else Refused(400, 'project-grant-refused',
                str(error), next='inspect the selected Project and connection'))

    @app.post('/api/agent-project-access')
    async def project_access_change(request: Request):
        from .projects import access
        try:
            studio(request, writes=True)
            # Source UI has the same explicit development-confirm boundary as connections.
            # Packaged grants use the separate signed one-use confirmation path.
            if native.public_key() is not None or os.environ.get('HOOKE_DEV_CONFIRM') != '1':
                raise Refused(403, 'native-grant-required', 'Project grants need a qualified owner confirmation.',
                              next='use the isolated development Studio with development confirmation enabled')
            value = await body(request)
            if set(value) != {'session', 'connection', 'role'}:
                raise ValueError('Choose a Project, connection and role')
            candidates = {c.id: c for c in connections.connections() if c.revoked_at is None}
            if value['connection'] not in candidates:
                raise ValueError('Choose a live confirmed connection')
            from .projects import owner_project
            def apply_grant():
                owner_project(built, value['session'])
                access(built).grant(value['session'], 'agent:' + value['connection'], value['role'], authority='development', user_project=True)
            await asyncio.to_thread(apply_grant)
            return _no_store({'ok': True})
        except (Refused, ValueError, OSError, KeyError) as error:
            return _refusal(error if isinstance(error, Refused) else Refused(400, 'project-grant-refused',
                str(error), next='inspect the selected Project and connection'))

    @app.get("/api/agent-connections")
    async def studio_list(request: Request) -> JSONResponse:
        try:
            studio(request, writes=False)
        except Refused as error:
            return _refusal(error)
        return _no_store({"ok": True, **({"reviews": True} if built.repositories.pending else {}), "pending": [p.wire() for p in connections.pending()],
                          "connections": [c.wire() for c in connections.connections()], "playbook": playbook(), "channel": os.environ.get("HOOKE_CHANNEL") or "development"})

    @app.post("/api/agent-connections/pending/{pid}")
    async def studio_answer(pid: str, request: Request) -> JSONResponse:
        """The researcher's answer. It counts only when the Hooke app's native dialog signed it (door/native.py): an
        Origin and header any local program can copy are not enough."""
        try:
            studio(request, writes=False)  # a loopback Host; the signature below is what makes it the researcher's
            value = await body(request)
            answer = value.get("answer")
            if answer not in ("connect", "decline"):
                raise Refused(400, "bad-request", "The answer is connect or decline.", next="reload the workspace")
            waiting = connections.waiting(pid)
            native.check(pid, waiting.signing_code, answer, value.get("signature"),
                         studio_ok=studio_origin(request.headers.get("origin"), request.url.port)
                         and request.headers.get(header) == "agent-connections")
            p = connections.answer(pid, answer == "connect")
        except Refused as error:
            return _refusal(error)
        announce()
        return _no_store({"ok": True, "pending": p.wire()})

    @app.post("/api/agent-connections/{cid}/disconnect")
    async def studio_disconnect(cid: str, request: Request) -> JSONResponse:
        try:
            studio(request, writes=True)
            c = await asyncio.to_thread(connections.disconnect, cid)
        except Refused as error:
            return _refusal(error)
        announce()
        return _no_store({"ok": True, "connection": c.wire()})

    return connections
