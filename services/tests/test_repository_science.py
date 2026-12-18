# ruff: noqa: F811 -- pytest fixtures are imported for discovery.
"""Repository identity is metadata. Each connection needs its own signed authorization."""

import base64
import hashlib
import json
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from orchestrator.door.repositories import message
from orchestrator.door.score_review import METRICS
from tests.test_data_in_door import finish
from tests.test_agent_projects import project_door  # noqa: F401
from tests.test_agent_door import connect, signed, bearer, window_key, WINDOW, STUDIO  # noqa: F401
from tests.waiting import until

REPO = dict(
    checkout="1" * 64,
    name="lab/example",
    worktree="2" * 64,
    revision="b" * 40,
    dirty=False,
    branch="main",
)
OWNER = {**STUDIO, "X-Hooke-Studio": "synthetic-owner-window"}
LINKS = "/api/agent-repositories"
RESOLVE = "/api/agent/v1/repository"
OPS = "/api/agent/v1/operations"


def approve(client, decision="allow"):
    item = until(lambda: client.get(LINKS, headers=OWNER).json()["reviews"])[0]
    signature = WINDOW.sign(message(item, decision), ec.ECDSA(hashes.SHA256()))
    body = {
        "id": item["id"],
        "answer": decision,
        "signature": base64.b64encode(signature).decode(),
    }
    assert client.post(LINKS, headers=OWNER, json={**body, "signature": "bad"}).status_code == 403
    response = client.post(LINKS, headers=OWNER, json=body)
    assert response.status_code == 200, response.text
    assert client.post(LINKS, headers=OWNER, json=body).status_code == 409
    return item


def link(client, headers, *, combined=False, **args):
    response = client.post(
        OPS,
        headers=headers,
        json={
            "requestKey": "repo-link-123",
            "tool": "repository.link",
            "args": {"repo": REPO, **args},
        },
    )
    assert response.status_code == 202, response.text
    op = response.json()["operation"]
    if not combined:
        approve(client)

    def done():
        saved = client.get(OPS + "/" + op["id"], headers=headers).json()["operation"]
        return saved if saved["state"] in ("succeeded", "failed") else None

    record = until(done)
    assert record["state"] == "succeeded", record
    return record["outcome"]["project"]


def test_one_native_consent_is_bound_to_connection_and_checkout(project_door):
    client, built = project_door
    url = "/api/agent/v1/connect"
    body = {"kind": "codex", "label": "Codex", "secretSha256": hashlib.sha256(b"a" * 64).hexdigest()}
    assert client.post(url, json={**body, "repository": {"name": "x"}}).status_code == 400
    p = client.post(url, json={**body, "repository": REPO}).json()["pending"]
    assert p["repoScope"].endswith(f"|{REPO['checkout']}|lab/example|new|Q29kZXg=")
    review = f"/api/agent-connections/pending/{p['id']}"
    proof = {**p, "code": p["code"] + "\n" + p["repoScope"]}
    for invalid in [p, {**proof, "code": proof["code"].replace("lab/example", "lab/other")}]:
        assert client.post(review, json=signed(invalid, "connect")).status_code == 403
    assert client.post(review, json=signed(proof, "connect")).status_code == 200
    claim = client.post(f"{url}/{p['id']}/claim", json={"secret": "a" * 64}).json()
    h = bearer(claim["token"])
    sid = link(client, h, combined=True)
    actor = "agent:" + claim["connection"]["id"]
    assert built.repositories.local_setup({"params": {"repo": REPO}, "by": actor, "project": sid})
    assert actor not in built.repositories.claims
    assert client.get(LINKS, headers=OWNER).json()["reviews"] == []
    other = bearer(connect(client)["token"])
    assert client.post(RESOLVE, headers=other, json={"repo": REPO}).status_code == 403


def test_bundled_report_example_discloses_synthetic_inputs():
    from orchestrator.paths import REPO as source
    from orchestrator.door.score_review import compare_scores, external

    def read(side):
        folder = source / "assets/examples/eval" / side
        return external(
            {
                "meta": (folder / "run_meta.json").read_bytes(),
                "aggregate": (folder / "agg_results.csv").read_bytes(),
                "targets": (folder / "results.csv").read_bytes(),
            }
        )

    result = compare_scores(read("baseline"), read("challenger"), imported=True)
    assert result["synthetic"] and result["markdown"].startswith("Synthetic example")
    assert "T119" in result["markdown"] and "T120" in result["markdown"]
    assert result["metrics"]["de_wilcoxon_lfc_nmae"]["direction"] == "worse"


def test_link_and_worktree_grants(project_door):
    client, built = project_door
    h = bearer(connect(client)["token"])
    before = built.day.sid
    sid = link(client, h)
    assert built.day.sid == before and built.day.elsewhere(sid).local_only
    other = bearer(connect(client, "Codex", secret="b" * 48)["token"])
    assert client.post(RESOLVE, headers=other, json={"repo": REPO}).status_code == 403
    assert client.get(LINKS, headers=h).status_code == 403
    assert link(client, other) == sid
    updated = {**REPO, "branch": "analysis", "worktree": "c" * 64}
    result = client.post(
        RESOLVE,
        headers=h,
        json={"repo": updated, "action": "doctor", "extension": "h5ad"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["project"] == sid
    assert "target-overlap" in {row["id"] for row in result.json()["tools"]}
    assert client.post(RESOLVE, headers=h, json={"repo": {**REPO, "name": "other/fork"}}).status_code == 403
    assert (
        client.post(
            LINKS,
            headers=OWNER,
            json={"answer": "unlink", "id": REPO["checkout"], "session": sid},
        ).status_code
        == 200
    )
    assert client.post(RESOLVE, headers=h, json={"repo": updated}).status_code == 403
    assert built.day.elsewhere(sid).name == REPO["name"]
    damaged = json.dumps({REPO["checkout"]: {"name": REPO["name"], "session": sid}})
    built.repositories.path.write_text(damaged)
    assert client.post(RESOLVE, headers=h, json={"repo": updated}).status_code == 503
    assert built.repositories.path.read_text() == damaged


def files(tmp_path, prefix, fingerprint):
    columns = list(METRICS)
    deps = ["expr_distance_unbiased", "expr_mse_unbiased_capped"]
    return {
        "aggregate": "statistic,"
        + ",".join(columns)
        + "\nmean,"
        + ",".join(["0.5" if prefix == "baseline" else "0.6"] * 6),
        "targets": "perturbation,metric,value\n" + "\n".join(f"T,{m},0.5" for m in columns + deps),
        "meta": json.dumps(
            {
                "cell_eval2_version": "0.20.0",
                "source_fingerprint": fingerprint,
                "config_digest": "fixture",
                "comparator": "same",
            }
        ),
    }


def test_reviews_are_shared_and_refuse_mismatched_reference(project_door, tmp_path):
    client, built = project_door
    h = bearer(connect(client)["token"])
    sid = link(client, h)
    refs = {}

    def load(side, fingerprint):
        for part, text in files(tmp_path, side, fingerprint).items():
            port = side + "_" + part
            path = tmp_path / (port + (".json" if part == "meta" else ".csv"))
            path.write_text(text)
            refs[port] = finish(
                client,
                h,
                "project.import",
                {"file": str(path)},
                "import-" + port + fingerprint,
                sid,
            )["outcome"]["artifact"]

    load("baseline", "1")
    load("candidate", "1")
    args = {"repo": REPO, "inputs": refs, "capability": "cell-eval2", "params": {}}
    first = finish(client, h, "science.compare", args, "test-review-123", sid)
    assert first["state"] == "succeeded", first
    assert first["outcome"]["imported"] and "worse" in first["outcome"]["markdown"]
    assert first["outcome"]["artifact"]["id"]
    entry = client.get(LINKS, params={"session": sid}, headers=OWNER).json()["links"][REPO["checkout"]]
    assert entry["recent"][0]["file"] == first["outcome"]["artifact"]
    assert entry["recent"][0]["filename"] == "comparison.md"
    assert not client.get(LINKS, params={"session": "unrelated"}, headers=OWNER).json()["links"]
    assert finish(client, h, "science.compare", args, "test-review-123", sid)["id"] == first["id"]
    other = bearer(connect(client, "Codex", secret="c" * 48)["token"])
    lookup = {"repo": REPO, "action": "resolve", "reportSha256": first["outcome"]["reportSha256"]}
    assert client.post(RESOLVE, headers=other, json=lookup).status_code == 403
    assert link(client, other) == sid
    before = len(built.agent_operations.operations()["operations"])
    prior = client.post(RESOLVE, headers=other, json=lookup).json()["savedReview"]
    assert prior["id"] == first["id"] and prior["by"] == first["by"] and "requestKey" not in prior
    assert len(built.agent_operations.operations()["operations"]) == before
    hashes = dict(lookup["reportSha256"])
    hashes["candidate_meta"] = "a" * 64
    assert (
        client.post(RESOLVE, headers=other, json={**lookup, "reportSha256": hashes}).json()["savedReview"]
        is None
    )
    del hashes["candidate_meta"]
    assert client.post(RESOLVE, headers=other, json={**lookup, "reportSha256": hashes}).status_code == 400
    data = client.post(
        RESOLVE,
        headers=other,
        json={"repo": {**REPO, "dirty": True}, "action": "history"},
    ).json()
    assert data["history"][0]["checkoutChangedOrDirty"] and first["id"] in data["markdown"]
    assert "requestKey" not in data["history"][0] and "current checkout dirty" in data["markdown"]
    assert "| Metric |" not in data["markdown"]
    report = client.post(
        RESOLVE, headers=other, json={"repo": REPO, "action": "history", "operation": first["id"]}
    ).json()
    assert "Experiment report" in report["markdown"] and "Research history" not in report["markdown"]
    assert report["markdown"].count("- candidate_aggregate") == 1
    assert "| Metric |" in report["markdown"]
    load("candidate", "2")
    failure = finish(client, h, "science.compare", args, "test-review-456", sid)
    assert failure["state"] == "failed" and "source_fingerprint" in failure["outcome"]["says"]
    assert "same reference" in failure["outcome"]["next"]


def test_cloud_needs_owner_even_with_key(project_door, monkeypatch):
    client, _ = project_door
    h = bearer(connect(client)["token"])
    sid = link(client, h)
    monkeypatch.setenv("FAL_KEY", "fixture")
    args = {"repo": REPO, "capability": "sam3.1-cloud", "inputs": {}, "params": {}}
    failed = finish(client, h, "science.cloud", args, "test-cloud-01", sid)
    assert failed["state"] == "failed" and "local-only" in failed["outcome"]["says"]


def test_one_signed_cloud_request_and_no_replay(project_door, monkeypatch, tmp_path):
    from orchestrator import fal_segment
    from research_worker import api_usage
    from PIL import Image

    client, _ = project_door
    h = bearer(connect(client)["token"])
    sid = link(client, h, cloud=True)
    monkeypatch.setenv("FAL_KEY", "not-a-real-key")
    monkeypatch.delenv("FAL_RUN_HOST", raising=False)
    ledger = api_usage.UsageLedger(tmp_path / "ledger")
    monkeypatch.setattr(api_usage, "_active", ledger)
    monkeypatch.setattr(api_usage, "_provider_allowed", lambda: True)
    sent = []

    def fake(endpoint, args):
        sent.append(endpoint)
        return {"rle": ["1 2"], "scores": [0.9]}

    monkeypatch.setattr(fal_segment, "_run", fake)
    file = tmp_path / "image.png"
    Image.new("L", (20, 20)).save(file)
    ref = finish(client, h, "project.import", {"file": str(file)}, "import-image-01", sid)["outcome"][
        "artifact"
    ]
    args = {
        "repo": REPO,
        "capability": "sam3.1-cloud",
        "inputs": {"image": ref},
        "params": {},
    }

    def submit(key, answer):
        start = client.post(
            OPS,
            headers=h,
            json={
                "project": sid,
                "tool": "science.cloud",
                "args": args,
                "requestKey": key,
            },
        )
        assert start.status_code == 202
        choice = approve(client, answer)
        assert "One JPEG" in choice["text"] and "fal" in choice["text"] and "image.png" in choice["text"]
        return finish(client, h, "science.cloud", args, key, sid)

    assert submit("decline-cloud", "decline")["state"] == "failed" and not sent
    ledger.set_cap(0.0)
    assert submit("capped-cloud", "allow")["state"] == "failed" and not sent
    ledger.set_cap(1.0)
    done = submit("approved-cloud", "allow")
    assert done["state"] == "succeeded", done
    assert done["outcome"]["objects"] == 1 and done["outcome"]["areaPixels"] == 2
    assert finish(client, h, "science.cloud", args, "approved-cloud", sid)["id"] == done["id"]
    assert sent == [fal_segment.ENDPOINT]
    ledger.db.close()


def test_example_and_unverified_revisions(project_door):
    from orchestrator.door.science import example_inputs
    from orchestrator.door.score_review import read_file
    from orchestrator.door.science_images import pixels

    client, built = project_door
    h = bearer(connect(client)["token"])
    sid = link(client, h)
    store = built.hub.resources.projects
    refs = example_inputs(store, sid, "target-overlap", "synthetic")
    assert len(read_file(store, sid, refs["matrix"], lambda: None)[0]) > 100
    image = example_inputs(store, sid, "instanseg-brightfield", "image")
    assert pixels(read_file(store, sid, image["image"], lambda: None)[0]).shape == (
        512,
        512,
    )
    with pytest.raises(ValueError):
        read_file(store, sid, {**refs["matrix"], "digest": "a" * 64}, lambda: None)


def test_preparation_needs_consent_and_reuses_installed_tool(project_door, monkeypatch):
    from orchestrator.door import science

    client, built = project_door
    h = bearer(connect(client)["token"])
    sid = link(client, h)
    starts = []

    def tool(built, sid, key):
        return {
            "id": key,
            "name": "Targets",
            "runtime": "matrix-cpu-runtime",
            "ready": bool(starts),
        }

    def start(runtime, by):
        starts.append(runtime)
        return {"state": "done"}

    monkeypatch.setattr(science, "describe", tool)
    from types import SimpleNamespace

    built.installs = SimpleNamespace(start=start)
    args = {"repo": REPO, "capability": "target-overlap"}
    for decision in ("decline", "allow"):
        key = "prepare-tool-" + decision
        start_op = client.post(
            OPS,
            headers=h,
            json={
                "project": sid,
                "tool": "science.prepare",
                "args": args,
                "requestKey": key,
            },
        )
        assert start_op.status_code == 202
        assert not starts
        assert "Python" in approve(client, decision)["text"]
        done = finish(client, h, "science.prepare", args, key, sid)
        assert done["state"] == ("failed" if decision == "decline" else "succeeded")
    assert finish(client, h, "science.prepare", args, "existing-tool", sid)["state"] == "succeeded"
    assert starts == ["matrix-cpu-runtime"]


def test_setup_queue_is_distinct_from_consent():
    from orchestrator.door.science import setup_status

    waiting = setup_status({"state": "queued", "says": "Waiting to install InstanSeg"})
    assert "Already approved" in waiting and "automatically" in waiting and "InstanSeg" in waiting
    assert setup_status({"state": "installing", "says": "Compiling"}) == "Compiling"


def test_coverage_warnings_and_incomplete_scores(tmp_path):
    from orchestrator.door.score_review import external, compare_scores

    baseline, candidate = (
        {k: v.encode() for k, v in files(tmp_path, side, "same").items()}
        for side in ("baseline", "candidate")
    )
    candidate["targets"] = candidate["targets"].replace(b"pds_cosine,0.5", b"pds_cosine,nan")
    review = compare_scores(external(baseline), external(candidate), imported=True)
    assert review["warnings"] == ["pds_cosine has different usable targets"]
    assert "1 → 0 of 1" in review["markdown"]
    assert "Lost in candidate" in review["markdown"]
    assert review["metrics"]["pds_cosine"]["perTargetCoverage"]["pds_cosine"]["paired"] == 0
    candidate["targets"] = candidate["targets"].replace(b"T,pds_cosine", b"U,pds_cosine")
    with pytest.raises(ValueError, match="target panels"):
        compare_scores(external(baseline), external(candidate), imported=True)
    candidate["aggregate"] = candidate["aggregate"].replace(b"0.6", b"inf")
    with pytest.raises(ValueError, match="nonfinite"):
        compare_scores(external(baseline), external(candidate), imported=True)


def test_coverage_reports_missing_labels_as_bounded_data():
    from orchestrator.door.science import coverage_text

    summary = {"found": 3, "targetsListed": 17, "notFound": 14, "observations": 240}
    result = {"notFoundTargets": ["g060", "quoted\nlabel"] + ["x" * 100] + [f"t{i}" for i in range(11)]}
    text = coverage_text(summary, result)
    assert "Found 3 of 17" in text and "11 of 14" in text
    assert '"g060"' in text and r'"quoted\nlabel"' in text and "overlap.json" in text
    assert "x" * 100 not in text and "t10" not in text
    assert "Missing" not in coverage_text(dict(summary, notFound=0, targetsListed=3), {})


def test_equal_counts_can_hide_changed_targets_and_constant_values(tmp_path):
    from orchestrator.door.score_review import compare_scores, external

    left, right = (
        external({k: v.encode() for k, v in files(tmp_path, side, "same").items()})
        for side in ("baseline", "candidate")
    )
    for score in (left, right):
        for rows in score["perTarget"].values():
            rows.update(shared=0.5, T=0.5, first=0.5, second=0.5, neither=None)
    left["perTarget"]["pds_cosine"]["second"] = None
    right["perTarget"]["pds_cosine"]["first"] = None
    review = compare_scores(left, right, imported=True)
    assert "2/5 usable pairs" in review["markdown"] and "constant across usable targets" in review["markdown"]
    data = review["metrics"]["pds_cosine"]["perTargetCoverage"]["pds_cosine"]
    assert data["Lost in candidate"]["sample"] == ["first"]
    assert data["Gained in candidate"]["sample"] == ["second"]
    assert data["Missing in both"]["sample"] == ["neither"]
    right["perTarget"]["pds_cosine"]["second"] = 0.1
    assert "constant across usable targets" not in compare_scores(left, right, imported=True)["markdown"]
