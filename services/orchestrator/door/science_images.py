"""Bounded retained-image runs. Never use or replace the live stage."""

import asyncio
import hashlib
import io
import os

import numpy as np
from PIL import Image

from .score_review import read_file
from .science import CLOUD
from ..scientific_comparisons import exact, identity
from ..scientific_families import write_array
from ..workflow_execution import keep_file


def pixels(data, *, cloud=False):
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "TIFF"]) as image:
        if (
            image.width * image.height > 1024**2
            or getattr(image, "n_frames", 1) != 1
            or image.mode not in (("L", "RGB") if cloud else ("L",))
        ):
            raise ValueError(
                "Select a single 8-bit intensity plane up to 1 megapixel. Convert explicitly first."
            )
        return np.array(image)


def plane(store, sid, image, title, semantic):
    scene = store.create(
        sid,
        {"kind": "scene", "title": title, "state": {}, "resources": [], "runtimes": []},
    )
    calibration = {
        "space": {"session": sid, "id": scene.id, "revision": 2},
        "axes": ["y", "x"],
        "units": ["pixel", "pixel"],
        "affine": [[1, 0, 0], [0, 1, 0]],
    }
    name = "labels" if semantic == "instance-labels" else "image"
    ref = write_array(
        store,
        scene,
        "array." + name,
        image,
        ["y", "x"],
        {"semantic": semantic, "calibration": calibration},
    )
    doc = scene.document
    doc["resources"] = [ref]
    doc["state"]["scientificView"] = {"inputs": {name: ref}}
    return store.save(scene.id, sid, doc, expected_revision=scene.revision)


def labels_of(store, sid, result):
    saved = exact(store, result, sid)
    ref = saved.document["state"]["scientificView"]["inputs"]["labels"]
    source = store.array_source(saved.id, sid, saved.revision, ref)
    h, w = source.shape
    if h * w > 1024**2:
        raise ValueError("The label grid exceeds the review limit")
    return source.read((slice(0, h), slice(0, w)))


def compare(store, sid, inputs, prior):
    if set(inputs) != {"baseline", "candidate"}:
        raise ValueError("Choose baseline and candidate image operations")
    runs = [prior(inputs[key]) for key in ("baseline", "candidate")]
    a, b = (run["outcome"] for run in runs)
    if not a.get("imageSha256") or a["imageSha256"] != b.get("imageSha256"):
        raise ValueError("Compare segmentations on the same original image bytes")
    x, y = (labels_of(store, sid, r["artifact"]) for r in (a, b))
    if x.shape != y.shape:
        raise ValueError("Input grids differ")
    mismatch = int(np.count_nonzero((x != 0) != (y != 0)))
    says = f"Segmented objects {a['objects']} → {b['objects']}. Foreground differs on {mismatch:,} of {x.size:,} pixels."
    lines = [says, "", "| Run | Tool | Pixel size supplied | Foreground pixels |", "|---|---|---|---:|"]
    for side, run in zip(("Baseline", "Candidate"), runs):
        result = run["outcome"]
        size = run["params"]["params"].get("pixel_size")
        scale = f"{size} µm" if size is not None else "default"
        lines.append(f"| {side} | {result['capability']} | {scale} | {result['areaPixels']:,} |")
    lines.extend(
        [
            "",
            "This compares foreground pixels, not instance correspondence. Agreement does not establish accuracy.",
        ]
    )
    return {
        "says": says,
        "differentPixels": mismatch,
        "totalPixels": int(x.size),
        "markdown": "\n".join(lines),
    }


async def cloud_call(built, record, image, source, check):
    from .. import fal_segment
    from research_worker import api_usage
    from .projects import owner_project

    sid = record["project"]
    params = record["params"]["params"]
    prompt = params.get("prompt", "nuclei")
    if (
        set(params) - {"prompt"}
        or not isinstance(prompt, str)
        or not prompt.isascii()
        or not prompt.isprintable()
        or not 1 <= len(prompt) <= 100
    ):
        raise ValueError("Choose one short, printable text prompt")
    price = api_usage.call_price(fal_segment.ENDPOINT)

    def allowed():
        check()
        if (
            owner_project(built, sid).local_only
            or not os.environ.get("FAL_KEY")
            or os.environ.get("FAL_RUN_HOST")
            or not price
            or not api_usage.has_ledger()
            or api_usage.call_price(fal_segment.ENDPOINT) != price
        ):
            raise ValueError(
                "Cloud access needs an eligible Project, the fal key, known pricing and a usage ledger"
            )
        api_usage.require_provider()

    allowed()
    buf = io.BytesIO()
    Image.fromarray(image).save(buf, format="JPEG", quality=95)
    jpeg = buf.getvalue()
    from .repositories import safe

    retained = await asyncio.to_thread(
        built.hub.resources.projects.read, source["id"], sid, revision=source["revision"]
    )
    filename = retained.document["state"].get("sourceFile", {}).get("name", source["id"])
    await built.repositories.ask(
        record,
        f"Send one image to fal for SAM 3.1?\nProject {sid} · "
        f"{safe(filename)} · {image.shape[1]} × {image.shape[0]} pixels\n"
        f"Source SHA-256 {source['sha256']}\nPrompt “{prompt}”\n"
        f"One JPEG without metadata and this prompt. List price USD {price:.2f} on your fal account. No automatic retry.",
    )
    allowed()
    found = await fal_segment.segment_all(jpeg, image.shape[1], image.shape[0], text=prompt)
    labels = np.zeros(image.shape[:2], dtype=np.uint16)
    for i, match in enumerate(found, start=1):
        if match["mask"].shape != labels.shape:
            raise ValueError("Provider returned an incompatible mask. Check Spending before retrying.")
        labels[(match["mask"] != 0) & (labels == 0)] = i
    return labels, {
        "provider": "fal",
        "endpoint": fal_segment.ENDPOINT,
        "version": "hosted revision unknown",
        "inputJpegSha256": hashlib.sha256(jpeg).hexdigest(),
        "listPriceUsd": price,
        "prompt": prompt,
    }


def preview(store, sid, image, labels, request):
    import cv2

    rgb = np.repeat(image[..., None], 3, axis=2) if image.ndim == 2 else image.copy()
    border = cv2.morphologyEx(labels.astype(np.float32), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) != 0
    rgb[border] = (30, 255, 154)
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="PNG")
    return identity(keep_file(store, sid, request, "segmentation-preview.png", buffer.getvalue()))


async def segment(built, record, ref, desc, request, progress, check):
    from gpu_worker import manifests
    from .. import native_capability_runs, env_runner, operations
    from ..capability_identity import environment_of
    from ..capture import captures
    from research_worker import api_usage

    sid, key = record["project"], desc["id"]
    store = built.hub.resources.projects
    with captures(built.hub).memory.reserve("analysis", 48 << 20, "reviewing a retained image"):
        data, source = await asyncio.to_thread(read_file, store, sid, ref, check, 8 << 20)
        image = await asyncio.to_thread(pixels, data, cloud=key == CLOUD)
        check()
        if key == CLOUD:
            await progress(0, 1, "Review this single image and charge in Hooke")
            labels, runtime = await cloud_call(built, record, image, source, check)
            check()
            saved = await asyncio.to_thread(plane, store, sid, labels, "SAM 3.1 labels", "instance-labels")
        else:
            await progress(0, 1, "Segmenting the saved intensity plane")
            scene = await asyncio.to_thread(
                plane, store, sid, image, "Input for " + desc["name"], "intensity"
            )
            native_ref = {
                "kind": "array",
                "session": sid,
                "id": scene.id,
                "revision": scene.revision,
                "component": "array.image",
            }
            installed = await asyncio.to_thread(env_runner.in_use, manifests.get(key))
            if not installed:
                raise ValueError("Prepare the local model first")
            runtime = environment_of(installed)
            operations.runner(built.hub)
            with api_usage.local_only(True):
                saved = await native_capability_runs.run_native(
                    built.hub,
                    reference=native_ref,
                    session=sid,
                    capability=key,
                    generation=desc["generation"],
                    environment=runtime,
                    params=record["params"]["params"],
                    request=request,
                    check=check,
                )
            labels = await asyncio.to_thread(labels_of, store, sid, identity(saved))
        check()
        objects = int(np.count_nonzero(np.unique(labels)))
        area = int(np.count_nonzero(labels))
        preview_id = hashlib.sha256(("preview-" + request).encode()).hexdigest()
        visual = await asyncio.to_thread(preview, store, sid, image, labels, preview_id)
    says = f"{desc['name']} segmented {objects} objects covering {area:,} pixels."
    return {
        "project": sid,
        "artifact": identity(saved),
        "preview": visual,
        "previewDownload": f"artifacts/{visual['id']}/bytes?session={sid}&revision={visual['revision']}",
        "inputs": {"image": ref},
        "capability": key,
        "generation": desc["generation"],
        "runtime": runtime,
        "imageSha256": source["sha256"],
        "objects": objects,
        "areaPixels": area,
        "says": says,
        "markdown": says + "\n\nThese are segmentation measurements. Object identity is unverified.",
    }
