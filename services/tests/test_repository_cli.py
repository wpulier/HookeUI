"""Run the bundled Swift CLI against a loopback recorder. No Keychain or external Git server."""

import json
import os
import platform
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from orchestrator.paths import REPO

pytestmark = pytest.mark.skipif(
    platform.system() != "Darwin" or not shutil.which("swiftc"), reason="requires the macOS Swift CLI"
)


def test_git_identity_is_local_and_directory_import_selects_only_three_reports(tmp_path):
    command = tmp_path / "hooke"
    mac = REPO / "packaging/macos"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            mac / "HookeUI/AgentShared.swift",
            mac / "hooke/main.swift",
            "-o",
            command,
        ],
        check=True,
        capture_output=True,
        timeout=300,
    )
    repo, sibling = tmp_path / "sample", tmp_path / "sibling"
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
    }
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "HOOKE_CONNECTION"):
        env.pop(key, None)

    def git(*args):
        subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, check=True, timeout=15)

    git("init", "-b", "main")
    git(
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.invalid",
        "commit",
        "--allow-empty",
        "-m",
        "base",
    )
    git("remote", "add", "origin", "git@github.com:fixture/lab.git")
    git("worktree", "add", "-b", "alternative", str(sibling))
    token_file = tmp_path / "test-token"
    token_file.write_text("test-only")
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent.append((self.path, request))
            response = {"ok": True, "project": "2026-12-17"}
            if self.path.endswith("/operations"):
                response["operation"] = {
                    "id": "op_" + str(len(sent)),
                    "state": "succeeded",
                    "outcome": {
                        "project": "2026-12-17",
                        "artifact": {"id": "file" + str(len(sent)), "revision": 1},
                    },
                }
            data = json.dumps(response).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        env.update(
            HOOKE_DOOR_URL=f"http://127.0.0.1:{server.server_port}", HOOKE_CONNECTION_FILE=str(token_file)
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def cli(cwd, *args):
            subprocess.run(
                [command, *args, "--agent", "codex", "--json"],
                cwd=cwd,
                env=env,
                check=True,
                capture_output=True,
                timeout=25,
            )

        try:
            cli(repo, "init")
            cli(sibling, "init")
            a, b = (body["args"]["repo"] for _, body in sent)
            assert a["name"] == b["name"] == "fixture/lab"
            assert a["checkout"] == b["checkout"] and a["worktree"] != b["worktree"]
            assert a["revision"] == b["revision"] and b["branch"] == "alternative"
            assert not a["dirty"] and not b["dirty"] and str(tmp_path) not in json.dumps(sent)
            git("remote", "set-url", "origin", "https://private-reference@github.com/fixture/lab.git")
            cli(repo, "doctor")
            assert "private-reference" not in json.dumps(sent)
            assert sent[-1][1]["repo"]["name"] == "sample"
            git("remote", "set-url", "origin", "git@github.com:fixture/lab.git")
            reports = {"agg_results.csv", "results.csv", "run_meta.json"}
            for side in ("old", "new"):
                folder = repo / side
                folder.mkdir()
                for file in reports | {"unrelated.csv"}:
                    (folder / file).write_text("fixture")
            cli(repo, "compare", "cell-eval2", "baseline=old", "candidate=new")
            imports = [body["args"]["file"] for _, body in sent if body.get("tool") == "project.import"]
            assert len(imports) == 6 and {os.path.basename(path) for path in imports} == reports
            assert sent[-1][1]["tool"] == "science.compare"
            assert sent[-1][1]["args"]["repo"]["dirty"]
            hashes = sent[-8][1]["reportSha256"]
            assert len(hashes) == 6 and len(set(hashes.values())) == 1
            (repo / "new" / "results.csv").write_text("changed")
            cli(repo, "compare", "cell-eval2", "baseline=old", "candidate=new")
            assert sent[-8][1]["reportSha256"]["candidate_targets"] != hashes["candidate_targets"]
            cli(repo, "analyze", "target-overlap", "--example")
            assert sent[-1][1]["args"]["prepareIfNeeded"] is True

            # A single command performs the normal grant-checked link and one real inference.
            start = len(sent)
            cli(repo, "start", "--key", "answer")
            link, resolve, task = [body for _, body in sent[start:]]
            assert link["tool"] == "repository.link" and link["args"]["cloud"] is False
            assert resolve["action"] == "resolve"
            assert link["requestKey"] != task["requestKey"] == "answer"
            assert task["tool"] == "science.analyze" and task["project"] == "2026-12-17"
            assert task["args"]["capability"] == "instanseg-brightfield"
            assert task["args"]["example"] and task["args"]["prepareIfNeeded"]
            assert not task["args"]["inputs"]
            cli(repo, "start", "compare", "cell-eval2", "baseline=old", "candidate=new")
            assert sent[-9][1]["tool"] == "repository.link"
            assert sent[-1][1]["tool"] == "science.compare"
            assert "example" not in sent[-1][1]["args"]
            cli(repo, "start", "analyze", "instanseg-brightfield", "image=field.png")
            assert sent[-2][1]["tool"] == "project.import"
            assert sent[-1][1]["args"]["inputs"]["image"]["revision"] == 1
            assert "example" not in sent[-1][1]["args"]
            count = len(sent)
            for bad in (["--cloud"], ["--project", "other"], ["cloud", "x"], ["compare"], ["typo"]):
                attempt = subprocess.run(
                    [command, "start", *bad, "--agent", "codex"], cwd=repo, env=env,
                    capture_output=True, timeout=10,
                )
                assert attempt.returncode != 0 and len(sent) == count

            def paired(*args):
                start = len(sent)
                cli(repo, "compare", *args, "--key", "retry-this-" + args[0])
                bodies = [body for _, body in sent[start + 1 :]]
                left, right, review = bodies[-3:]
                assert [b["tool"] for b in bodies[-3:]] == ["science.analyze"] * 2 + ["science.compare"]
                assert len({b["requestKey"] for b in bodies}) == len(bodies)
                assert left["args"]["prepareIfNeeded"] and right["args"]["prepareIfNeeded"]
                assert review["args"]["params"] == {}
                assert review["args"]["inputs"] == {
                    "baseline": f"op_{len(sent) - 2}",
                    "candidate": f"op_{len(sent) - 1}",
                }
                return bodies[:-3], left["args"], right["args"], [b["requestKey"] for b in bodies]

            files, left, right, keys = paired("cell-eval2", "baseline=a", "candidate=b", "real=ref")
            assert len(files) == 3 and left["capability"] == right["capability"] == "vcc-fold-score"
            assert left["inputs"]["real"] == right["inputs"]["real"]
            assert left["inputs"]["prediction"] != right["inputs"]["prediction"]
            assert paired("cell-eval2", "baseline=a", "candidate=b", "real=ref")[-1] == keys
            files, left, right, _ = paired(
                "segmentation", "image=field.png", "--params", '{"pixel_size":0.8}'
            )
            assert len(files) == 1 and left["capability"] == right["capability"] == "instanseg-brightfield"
            assert left["inputs"] == right["inputs"]
            assert left["params"] == {} and right["params"] == {"pixel_size": 0.8}
        finally:
            server.shutdown()
            thread.join(timeout=5)
