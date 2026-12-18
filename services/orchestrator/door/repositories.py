"""Checkout identity is a locator, never a credential. Host-local links are independent of Project remotes."""

import asyncio
import base64
import time
import json
import re
import secrets
from pathlib import Path

from fastapi import Request

from . import native
from .connections import Refused
from .operations import _write
from .projects import access, owner_project
from ..day.sid import is_sid

CONTEXT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["checkout", "worktree", "name", "branch", "revision", "dirty"],
    "properties": {
        "checkout": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "worktree": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "name": {
            "type": "string",
            "pattern": "^[A-Za-z0-9_.-]{1,100}(/[A-Za-z0-9_.-]{1,100})?$",
        },
        "branch": {"type": "string", "maxLength": 255},
        "revision": {
            "type": "string",
            "pattern": "^([a-f0-9]{40}|[a-f0-9]{64}|unborn)$",
        },
        "dirty": {"type": "boolean"},
    },
}


def message(pending, answer):
    return ("hooke-repository-v1\n" + pending["id"] + "\n" + answer + "\n" + pending["text"]).encode()


def safe(value):
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", " ", str(value))[:255]


class Repositories:
    def __init__(self, built):
        self.built = built
        self.path = Path(built.paths.home) / "agents" / "repositories.json"
        self.pending = {}
        self.lock = asyncio.Lock()
        self.claims = {}

    def connect_target(self, repo):
        """Only the default local path is eligible for combined consent."""
        from .schema import validate

        try:
            validate(repo, CONTEXT)
        except ValueError as exc:
            raise Refused(
                400, "invalid-repository", str(exc), next="run hooke init from the checkout"
            ) from None
        row = self.links().get(repo["checkout"])
        if not row:
            return "new"
        if row["name"] == repo["name"] and owner_project(self.built, row["session"]).local_only:
            return row["session"]
        return None

    @staticmethod
    def scope(pending, repo, target):
        label = base64.b64encode(pending.label.encode()).decode()
        return "|".join(
            ("repo-v1", pending.kind, pending.secret_sha256, repo["checkout"], repo["name"], target, label)
        )

    def claim(self, actor, scope):
        now = time.monotonic()
        self.claims = {k: v for k, v in self.claims.items() if v[0] > now}
        self.claims[actor] = (now + 120, scope.split("|")[3:6])

    def local_setup(self, record):
        row = self.resolve(record["params"]["repo"], record["by"])
        return row["session"] == record["project"] and record["by"] in row.get("localSetup", [])

    def links(self):
        try:
            data = json.loads(self.path.read_text())
            if (
                isinstance(data, dict)
                and all(
                    re.fullmatch(r"[0-9a-f]{64}", key)
                    and isinstance(row, dict)
                    and all(
                        isinstance(row.get(field), str) for field in ("session", "name", "branch", "revision")
                    )
                    and is_sid(row["session"])
                    for key, row in data.items()
                )
                and len({row["session"] for row in data.values()}) == len(data)
            ):
                return data
        except FileNotFoundError:
            return {}
        except (ValueError, OSError):
            pass
        raise Refused(
            503,
            "repository-unreadable",
            "Could not read repository links. Nothing changed.",
            next="restore the local repository registry",
        )

    def live(self, actor):
        if not any(
            c.actor == actor and c.revoked_at is None and not c.launch
            for c in self.built.agent_connections.connections()
        ):
            raise ValueError("A live, independently connected agent is required")

    async def ask(self, record, text):
        self.live(record["by"])
        if len(self.pending) >= 5:
            raise ValueError("Finish the outstanding requests in Hooke first")
        key = secrets.token_hex(16)
        pending = {
            "id": key,
            "text": f"{text}\n\nRequested by {safe(record['byLabel'])} ({record['by']}).",
        }
        future = asyncio.get_running_loop().create_future()
        self.pending[key] = (pending, future)
        try:
            self.built.announce_agent_connections()
            if not await asyncio.wait_for(future, 300):
                raise ValueError("The owner declined this request")
            self.live(record["by"])
        except asyncio.TimeoutError:
            raise ValueError("Confirmation expired. Request it again with a new key.") from None
        finally:
            self.pending.pop(key, None)
            self.built.announce_agent_connections()

    def resolve(self, repo, actor):
        row = self.links().get(repo["checkout"])
        if not row or row["name"] != repo["name"] or not access(self.built).role(row["session"], actor):
            raise Refused(
                403,
                "repository-unlinked",
                "This checkout is not linked for this connection.",
                next="run hooke init in the checkout",
            )
        owner_project(self.built, row["session"])
        return row

    async def link(self, record):
        args, actor = record["params"], record["by"]
        repo = args["repo"]
        key, name = repo["checkout"], repo["name"]
        self.live(actor)
        async with self.lock:
            rows = self.links()
            previous = rows.get(key)
            sid = args.get("session") or (previous or {}).get("session")
            if previous and (sid != previous["session"] or previous["name"] != name):
                raise ValueError("Checkout or origin changed. Disconnect the old link in Hooke first.")
            if not previous and any(r["session"] == sid for r in rows.values()):
                raise ValueError("This Project already has a source repository")
            owner = owner_project(self.built, sid) if sid else None
            local = owner.local_only if owner else not args.get("cloud")
            if args.get("cloud") and local:
                raise ValueError(
                    "Existing local-only Projects stay private. Use a separate eligible Project."
                )
            role = access(self.built).role(sid, actor) if sid else None
            expires, approved = self.claims.pop(actor, (0, None))
            combined = (
                local
                and not args.get("session")
                and not args.get("cloud")
                and expires > time.monotonic()
                and approved == [key, name, sid or "new"]
            )
            setup = (previous or {}).get("localSetup", [])
            if not previous or not role:
                title = f"{safe(owner.name)} ({sid})" if owner else f"a new Project named {name[:80]}"
                mode = (
                    "Local scientific execution only."
                    if local
                    else "Cloud eligible. Each provider request still needs approval."
                )
                if not combined:
                    await self.ask(
                        record,
                        f"Link {name} on this Mac to {title}?\nBranch {safe(repo['branch'])} · checkout {key[:12]}."
                        f"\n{mode}\nAllow {role or 'contribute'} access to Project sources and results. "
                        "The agent may send what it reads to its provider. No GitHub upload or repository edits.",
                    )
                if combined and actor not in setup:
                    setup = [*setup, actor]
                # Last-seen revisions on unrelated checkouts can change while the dialog is open.
                if self.links().get(key) != previous:
                    raise ValueError("Repository link changed. Review again.")
                if owner and (
                    owner_project(self.built, sid).local_only != local
                    or f"{safe(owner.name)} ({sid})" != title
                ):
                    raise ValueError("Project changed during confirmation. Review again.")
                if sid and access(self.built).role(sid, actor) != role:
                    raise ValueError("Project access changed. Review again.")
                if not sid:
                    owner = await asyncio.to_thread(
                        self.built.day.create_retained,
                        name[:80],
                        actor="user",
                        local_only=local,
                    )
                    sid = owner.sid
                # Merge only this link. An unlink elsewhere during Project creation must survive.
                rows = self.links()
                self.live(actor)
                if not role:
                    access(self.built).grant(sid, actor, "contribute", authority="native", user_project=True)
            rows[key] = {
                **({"localSetup": setup} if setup else {}),
                "name": name,
                "session": sid,
                "branch": repo["branch"],
                "revision": repo["revision"],
            }
            _write(self.path, rows)
            return {
                "project": sid,
                "repository": name,
                "localOnly": local,
                "role": role or "contribute",
                "says": f"{name} is linked to {owner.name} ({sid}). Use hooke compare cell-eval2 baseline=DIR candidate=DIR for saved reports, hooke analyze instanseg-brightfield image=FILE for microscopy, or hooke history to resume.",
            }


def summary(record):
    out = record.get("outcome") or {}
    result = {
        "id": record["id"],
        "actor": safe(record["byLabel"]),
        "state": record["state"],
        "tool": record["params"]["capability"],
        "says": safe(out.get("says") or (record.get("progress") or {}).get("says", "")),
        "revision": record["params"]["repo"]["revision"],
    }
    if out.get("preview"):
        result.update(file=out["preview"], filename="segmentation-preview.png")
    elif record["tool"] == "science.compare" and out.get("artifact"):
        result.update(file=out["artifact"], filename="comparison.md")
    elif record["params"]["capability"] == "target-overlap" and out.get("markdown"):
        result["says"] = safe(out["markdown"])
    return result


def register(app, built, connected, owner_read, studio, body, reply, refusal):
    links = built.repositories = Repositories(built)

    @app.post("/api/agent/v1/repository")
    async def lookup(request: Request):
        try:
            from .schema import validate
            from .science import history, tools

            caller = connected(request)
            value = await body(request)
            repo = value.get("repo")
            validate(repo, CONTEXT)
            if value.get("action", "resolve") not in ("resolve", "history", "doctor"):
                raise ValueError("Unknown repository action")
            if not isinstance(value.get("extension", ""), str):
                raise ValueError("Expected a file extension")
            row = links.resolve(repo, caller.actor)
            sid = row["session"]
            result = {
                "ok": True,
                "project": sid,
                "repository": repo,
                "access": access(built).role(sid, caller.actor),
            }
            if row.get("branch") != repo["branch"] or row.get("revision") != repo["revision"]:
                rows = links.links()
                rows[repo["checkout"]].update(branch=repo["branch"], revision=repo["revision"])
                _write(links.path, rows)
            if value.get("action") == "resolve" and "reportSha256" in value:
                from .score_review import previous

                result["savedReview"] = await previous(built, sid, value["reportSha256"])
                links.live(caller.actor)
                if links.resolve(repo, caller.actor)["session"] != sid:
                    raise ValueError("Project changed while loading the review")
            if value.get("action") == "history":
                result.update(history(built, sid, repo, value.get("operation")))
            if value.get("action") == "doctor":
                result.update(await asyncio.to_thread(tools, built, sid, value.get("extension", "")))
            return reply(result)
        except Refused as error:
            return refusal(error)
        except (ValueError, OSError) as error:
            return refusal(
                Refused(
                    400,
                    "invalid-repository",
                    str(error),
                    next="check the checkout and Project",
                )
            )

    @app.get("/api/agent-repositories")
    async def owner_links(request: Request, session: str | None = None):
        try:
            owner_read(request)
            rows = links.links()
            if session is not None:
                rows = {key: row for key, row in rows.items() if row["session"] == session}
                if rows:
                    # Only the Project panel requests summaries. Pending dialogs never need result data.
                    latest = built.agent_operations.operations(
                        limit=3,
                        visible=lambda r: r["project"] == session
                        and r["tool"] in ("science.analyze", "science.cloud", "science.compare"),
                    )["operations"]
                    next(iter(rows.values()))["recent"] = [summary(r) for r in latest]
            grants = access(built)
            for row in rows.values():
                row["agents"] = [
                    c.label
                    for c in built.agent_connections.connections()
                    if not c.revoked_at and grants.role(row["session"], c.actor)
                ]
            return reply(
                {
                    "links": rows,
                    "reviews": [p for p, f in links.pending.values() if not f.done()],
                }
            )
        except Refused as error:
            return refusal(error)

    @app.post("/api/agent-repositories")
    async def owner_answer(request: Request):
        try:
            studio(request, writes=True)
            owner_read(request)
            value = await body(request)
            key = value.get("id")
            if not isinstance(key, str):
                raise ValueError("Missing request ID")
            if value.get("answer") == "unlink":
                rows = links.links()
                if key not in rows or rows[key]["session"] != value.get("session"):
                    raise ValueError("This link changed. Refresh and try again.")
                del rows[key]
                _write(links.path, rows)
            else:
                item = links.pending.get(key)
                if not item or item[1].done() or value.get("answer") not in ("allow", "decline"):
                    raise ValueError("This request expired or was already answered")
                native.check_message(
                    message(item[0], value["answer"]),
                    value.get("signature"),
                    studio_ok=False,
                )
                item[1].set_result(value["answer"] == "allow")
            built.announce_agent_connections()
            return reply({"ok": True})
        except Refused as error:
            return refusal(error)
        except (ValueError, OSError) as error:
            return refusal(Refused(409, "repository-conflict", str(error), next="refresh this Project"))
