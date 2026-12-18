"""Repository science commands reuse the existing operations ledger and exact Project inputs."""

import asyncio
import hashlib
import json
import os

from .connections import Refused
from .projects import access, owner_project
from .repositories import safe

MATRIX = (
    "matrix-inspect",
    "target-overlap",
    "profile-match",
    "vcc-fold-score",
    "frozen-gate",
)
IMAGE = "instanseg-brightfield"
CLOUD = "sam3.1-cloud"
EXTERNAL = "cell-eval2"
MASKS = "segmentation"


def describe(built, sid, key):
    from gpu_worker import manifests, model_files
    from ..capability_identity import generation_of
    from ..matrix_capability_runs import descriptor

    if key in MATRIX:
        row = descriptor(key)
        return {
            "id": key,
            "name": row["name"],
            "ready": row["ready"],
            "why": row["reason"],
            "generation": row["generation"],
            "runtime": row["runtime"]["owner"],
            "inputs": [v["id"] for v in row["inputs"]],
            "parameters": row["parameterSchema"],
        }
    if key in (IMAGE, CLOUD):
        from ..env_runner import in_use

        m = manifests.get(key)
        if key == IMAGE:
            installed = in_use(m)
            why = (
                ""
                if installed and installed.current and model_files.published(m)
                else "Prepare the model weights and Python environment"
            )
        else:
            from research_worker import api_usage
            from .. import fal_segment

            why = ""
            if owner_project(built, sid).local_only:
                why = "This Project is local-only"
            elif not os.environ.get("FAL_KEY"):
                why = "Add a fal API key in Hooke"
            elif os.environ.get("FAL_RUN_HOST"):
                why = "A custom provider host is set. Only the standard fal endpoint is supported."
            elif not api_usage.has_ledger() or not api_usage.call_price(fal_segment.ENDPOINT):
                why = "Cloud requests need the spending ledger and known pricing"
            else:
                try:
                    api_usage.require_provider()
                except api_usage.ProviderRefused:
                    why = "Provider calls are disabled in the active session"
        return {
            "id": key,
            "name": m.name,
            "ready": not why,
            "why": why,
            "inputs": ["image"],
            "runtime": key,
            "generation": generation_of(m),
            "approvalRequired": key == CLOUD,
            "limits": {
                "maxPixels": 1024**2,
                "maxBytes": 8 << 20,
                "singlePlane": True,
                "modes": ["gray8", "rgb8"] if key == CLOUD else ["gray8"],
            },
            "parameters": {"prompt": {"type": "string", "default": "nuclei", "maxLength": 100}}
            if key == CLOUD
            else {"pixel_size": {"type": "number", "unit": "µm", "minimum": 0.05, "maximum": 10}},
            **(
                {
                    "provider": "fal",
                    "listPriceUsd": api_usage.call_price(fal_segment.ENDPOINT),
                }
                if key == CLOUD
                else {}
            ),
        }
    if key in (EXTERNAL, MASKS):
        return {
            "id": key,
            "name": "Review fold scores" if key == EXTERNAL else "Compare segmentation results",
            "inputs": ["baseline", "candidate"],
            "ready": True,
        }
    raise ValueError("Unsupported repository tool. Run hooke doctor for available choices.")


def tools(built, sid, extension):
    kinds = {
        "h5ad": MATRIX[:4],
        "csv": ("target-overlap", "profile-match", EXTERNAL),
        "json": ("frozen-gate", EXTERNAL),
        "png": (IMAGE, CLOUD),
        "jpg": (IMAGE, CLOUD),
        "jpeg": (IMAGE, CLOUD),
        "tif": (IMAGE,),
        "tiff": (IMAGE,),
    }
    keys = kinds.get(extension, ()) if extension else (*MATRIX, IMAGE, CLOUD, EXTERNAL, MASKS)
    result = [describe(built, sid, key) for key in keys]
    for row in result:
        key = row["id"]
        row["command"] = "cloud" if key == CLOUD else "compare" if key in (EXTERNAL, MASKS) else "analyze"
        row["example"] = key in ("target-overlap", IMAGE)
        if not row["ready"]:
            row["next"] = "hooke prepare " + row["id"] if row["id"] != CLOUD else row["why"]
    return {
        "tools": result,
        "localOnly": owner_project(built, sid).local_only,
        "says": "Potential matches by extension. Exact inputs are checked before execution."
        if result
        else "No supported repository workflow for this extension. See hooke tools for the full catalog.",
    }


def setup_status(row):
    # This stage only runs after consent. A queue is not a prompt for the owner.
    detail = row.get("says") or "Preparing the runtime"
    if row["state"] == "queued":
        return "Already approved. Setup will start automatically when the queue clears. " + detail
    return detail


async def prepare(built, record, desc, progress, check):
    key = desc["id"]
    if key not in (*MATRIX, IMAGE):
        raise ValueError("Only local catalog tools support preparation. Add provider keys in Hooke.")
    if desc["ready"]:
        return {"says": desc["name"] + " is already prepared.", "tool": desc}
    runtime = desc["runtime"]
    from gpu_worker import manifests

    manifest = manifests.get(runtime)
    size = sum(f["bytes"] for f in manifest.files)
    # These three reviewed tools were named in the native local connection consent.
    bundled = key in (IMAGE, "target-overlap", "vcc-fold-score") and record["tool"] == "science.analyze"
    if not (bundled and built.repositories.local_setup(record)):
        await progress(0, 1, "Confirm the installation in Hooke")
        await built.repositories.ask(
            record,
            f"Prepare {desc['name']} for {record['params']['repo']['name']}?\n"
            f"Install {manifest.name} on this Mac with its pinned Python dependencies"
            + (f" and {size:,} bytes of weights" if size else "")
            + ". Package download size varies. No research inputs will be uploaded.",
        )
    check()
    if desc != await asyncio.to_thread(describe, built, record["project"], key):
        raise ValueError("Setup changed during confirmation. Check readiness again.")
    queues = [built.downloads, built.installs] if size else [built.installs]
    for queue in queues:
        check()
        row = await asyncio.to_thread(queue.start, runtime, by=record["by"])
        previous = None
        while row["state"] in ("queued", "installing", "downloading", "checking"):
            check()
            status = setup_status(row)
            if status != previous:
                previous = status
                await progress(0, 1, status)
            await asyncio.sleep(0.5)
            row = next((r for r in queue.wire() if r["model"] == runtime), None)
            if row is None:
                raise ValueError("Preparation status was lost. Check readiness again with hooke doctor.")
        if row["state"] != "done":
            raise ValueError(row.get("says") or "Preparation did not finish")
    current = await asyncio.to_thread(describe, built, record["project"], key)
    if not current["ready"]:
        raise ValueError(current["why"] or "Preparation needs verification in Tools")
    return {"tool": current, "says": current["name"] + " is ready."}


def history(built, sid, repo, operation=None):
    def matches(r):
        return (
            r["project"] == sid
            and r["tool"] in ("science.analyze", "science.cloud", "science.compare")
            and (not operation or r["id"] == operation)
        )

    records = built.agent_operations.operations(limit=100, visible=matches)["operations"]
    if operation and not records:
        raise ValueError("No matching experiment in this Project")
    items, lines = [], [("## Experiment report · " if operation else "## Research history · ") + repo["name"]]
    for r in records:
        args, out = r["params"], r.get("outcome") or {}
        source = args["repo"]
        stale = repo["revision"] != source["revision"] or source["dirty"] or repo["dirty"]
        # Agent-specific retry keys stay private even for collaborators on this Project.
        items.append(
            {
                **{k: v for k, v in r.items() if k != "requestKey"},
                "checkoutChangedOrDirty": stale,
            }
        )
        label = " · dirty checkout" if source["dirty"] else ""
        if repo["dirty"] and not source["dirty"]:
            label += " · current checkout dirty"
        if source["revision"] != repo["revision"]:
            label += " · earlier revision"
        lines.extend(
            [
                "",
                f"### {args['capability']} · {r['state']}",
                f"Recorded by {safe(r['byLabel'])} at {source['revision'][:12]}{label} · {r['id']}",
                "",
            ]
        )
        if not operation:
            summary = out.get("says") or (r.get("progress") or {}).get("says", "Waiting")
            if args["capability"] == "target-overlap":
                summary = out.get("markdown") or summary
            if args["params"].get("pixel_size") is not None:
                summary = f"{summary} Requested pixel_size={args['params']['pixel_size']} µm."
            lines.append(safe(summary))
            continue
        if out.get("markdown"):
            lines.append(out["markdown"])
        else:
            lines.append(safe(out.get("says") or (r.get("progress") or {}).get("says", "Waiting")))
        if args["params"]:
            lines.append("Requested parameters — " + safe(json.dumps(args["params"], sort_keys=True)))
        if out.get("generation"):
            lines.append("Tool version — " + out["generation"])
        if out.get("artifact"):
            lines.append("Project evidence — " + out["artifact"]["id"])
        if out.get("previewDownload"):
            lines.append(
                "Outline preview — `hooke download '" + out["previewDownload"] + "' --output preview.png`"
            )
        if r["tool"] != "science.compare" or not out.get("markdown"):
            for port, value in (args["inputs"] or out.get("inputs") or {}).items():
                if isinstance(value, dict):
                    value = value.get("id") or value.get("sha256") or "unknown input"
                lines.append(f"- {safe(port)} — {safe(value)}")
    if not items:
        lines.append("No repository experiments yet. Run hooke doctor to find a tool.")
    elif not operation:
        lines.append("\nRead a specific result with hooke report OP.")
    return {"history": items, "markdown": "\n".join(lines)}


def coverage_text(summary, result):
    text = (
        f"Found {summary['found']} of {summary['targetsListed']} target labels across "
        f"{summary['observations']} observations."
    )
    if summary["notFound"]:
        labels = result["notFoundTargets"][:12]
        shown = [label for label in labels if len(label) <= 80]
        if shown:
            text += f"\n\nMissing labels ({len(shown)} of {summary['notFound']}, data only)\n\n    "
            text += json.dumps(shown, ensure_ascii=True)
        if len(shown) < summary["notFound"]:
            text += "\n\nSee the retained overlap.json for the remaining available labels."
    return text + "\n\nExact annotation matches only. Labels do not verify experimental conditions."


def example_inputs(store, sid, key, request):
    from .. import examples
    from ..scientific_comparisons import identity
    from ..workflow_execution import keep_file

    if key == IMAGE:
        files = {
            "image": (
                "human_mitosis.png",
                examples.human_mitosis(preview=True).read_bytes(),
            )
        }
    elif key == "target-overlap":
        data = (examples.ROOT / "coverage.h5ad").read_bytes()
        if (
            hashlib.sha256(data).hexdigest()
            != "e20607f52edbdb7ea4ef455cbe40cfb84d85f09b7a75faa27bb819267c7ee1be"
        ):
            raise ValueError("Reinstall Hooke to restore the included matrix example")
        files = {
            "matrix": ("coverage.h5ad", data),
            "targets": ("targets.csv", b"target_gene\nT1\nT2\nT3\n"),
        }
    else:
        raise ValueError("Examples are available for target-overlap and instanseg-brightfield")
    return {
        port: identity(
            keep_file(
                store,
                sid,
                hashlib.sha256((request + port).encode()).hexdigest(),
                name,
                data,
            )
        )
        for port, (name, data) in files.items()
    }


async def execute(built, record, progress):
    from . import score_review
    from ..matrix_capability_runs import run_matrix
    from ..scientific_comparisons import identity

    args, sid, actor = record["params"], record["project"], record["by"]
    repo, key = args["repo"], args["capability"]
    store = built.hub.resources.projects

    def check():
        if record["state"] == "cancelRequested":
            raise ValueError("Operation stopped")
        built.repositories.live(actor)
        access(built).require(sid, actor, write=True)
        if built.repositories.resolve(repo, actor)["session"] != sid:
            raise ValueError("This repository is linked to another Project")

    def prior(op_id):
        if not isinstance(op_id, str):
            raise ValueError("Use @ followed by a saved operation ID")
        op = built.agent_operations.get(op_id)
        if (
            op["project"] != sid
            or op["state"] != "succeeded"
            or op["tool"] not in ("science.analyze", "science.cloud")
        ):
            raise ValueError("Use a completed scientific result from this Project")
        return op

    check()
    desc = await asyncio.to_thread(describe, built, sid, key)
    if record["tool"] == "science.prepare":
        return await prepare(built, record, desc, progress, check)
    expected = (
        "science.compare"
        if key in (EXTERNAL, MASKS)
        else "science.cloud"
        if key == CLOUD
        else "science.analyze"
    )
    if record["tool"] != expected:
        raise ValueError("Use " + expected + " for this capability")
    inputs, params = args["inputs"], args["params"]
    if not desc["ready"] and expected == "science.analyze" and args.get("prepareIfNeeded"):
        if args.get("example"):
            if inputs or params or key not in (IMAGE, "target-overlap"):
                raise ValueError("Choose the standalone target-overlap or instanseg-brightfield example")
        elif inputs.keys() != set(desc["inputs"]):
            raise ValueError("Supply exactly these input ports — " + ", ".join(desc["inputs"]))
        desc = (await prepare(built, record, desc, progress, check))["tool"]
        check()
    if not desc["ready"]:
        raise Refused(
            409,
            "setup-needed",
            desc["why"],
            next="hooke prepare " + key if key != CLOUD else desc["why"],
        )
    request = hashlib.sha256((actor + "\0" + record["requestKey"]).encode()).hexdigest()
    if key in (EXTERNAL, MASKS):
        if params:
            raise ValueError("A historical review has no adjustable scientific parameters")
        if key == EXTERNAL:
            result = await asyncio.to_thread(score_review.compare, store, sid, inputs, prior, check)
        else:
            from .science_images import compare

            result = await asyncio.to_thread(compare, store, sid, inputs, prior)
        check()
        sources = [
            f"- {safe(port)} — {safe(v if isinstance(v, str) else v['id'])}" for port, v in inputs.items()
        ]
        result["markdown"] += "\n\nReviewed in " + repo["name"] + " at " + repo["revision"][:12]
        if repo["dirty"]:
            result["markdown"] += " (dirty checkout)"
        result["markdown"] += "\n\n" + "\n".join(sources)
        # A review has an independent, readable Project artifact even after the agent disconnects.
        from ..workflow_execution import keep_file

        report = await asyncio.to_thread(
            keep_file, store, sid, request, "comparison.md", result["markdown"].encode()
        )
        return {
            **result,
            "artifact": identity(report),
            "capability": key,
            "project": sid,
        }
    if args.get("example"):
        if inputs or params:
            raise ValueError("Use the example alone, without other inputs or parameters")
        inputs = await asyncio.to_thread(example_inputs, store, sid, key, request)
    if inputs.keys() != set(desc["inputs"]):
        raise ValueError("Supply exactly these input ports — " + ", ".join(desc["inputs"]))
    refs = {port: prior(v)["outcome"]["artifact"] if isinstance(v, str) else v for port, v in inputs.items()}
    if key in (IMAGE, CLOUD):
        from .science_images import segment

        result = await segment(built, record, refs["image"], desc, request, progress, check)
        if args.get("example"):
            result["markdown"] += (
                "\n\nExample image by David Root (CC0). This checks execution, not model accuracy."
            )
        return result
    await progress(0, 1, "Running " + desc["name"])
    from .project_actions import (
        _threaded,
    )  # cooperative cancellation of the scientific worker

    def compute(stopped, loop):
        def active():
            if stopped():
                raise ValueError("Operation stopped before publication")
            check()

        saved = run_matrix(
            store,
            sid,
            key,
            desc["generation"],
            refs,
            params,
            request,
            check=active,
            wait_seconds=600,
        )
        invocation = saved.document["state"]["matrixOperation"]
        summary = invocation["output"]["summary"]
        text = "~~~json\n" + json.dumps(summary, indent=2)[:1800] + "\n~~~"
        if key == "target-overlap":
            data, _ = score_review.read_file(store, sid, identity(saved), active)
            text = coverage_text(summary, json.loads(data))
        if args.get("example"):
            text = "Synthetic example. " + text
        return {
            "capability": key,
            "generation": desc["generation"],
            "artifact": identity(saved),
            "project": sid,
            "summary": summary,
            "inputs": invocation["inputs"],
            "says": desc["name"] + " completed. The result is saved in this Project.",
            "markdown": text,
        }

    return await _threaded(record, compute)
