"""The new Mac launcher never trusts the cached manifest or a server left on a familiar port."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("verify_runtime", ROOT / "scripts/verify_runtime.py")
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


@pytest.mark.parametrize("stale", ["none", "backend", "frontend", "bridge", "studio", "both",
                                   "camera-page", "studio-page", "build-file", "missing", "disagree"])
def test_only_matching_launch_can_open(tmp_path, stale):
    bundle = {"revision": "this", "sourceDigest": "digest", "dirty": False}
    other = {**bundle, "revision": "different"}
    (tmp_path / "packaged.json").write_text(json.dumps({"identity": bundle}))
    for page in ["dist/index.html", "dist-camera/camera.html"]:
        file = tmp_path / "apps/studio" / page
        file.parent.mkdir(parents=True)
        file.write_text(page)
    running = {"backend": bundle, "frontend": bundle, "matches": stale != "disagree"}
    if stale in ("backend", "frontend"):
        running[stale] = other
    if stale == "both":
        running.update(backend=other, frontend=other)
    responses = {
        (1, "/api/health"): json.dumps({"launchId": "old" if stale == "studio" else "new", "build": running}),
        (2, "/api/health"): json.dumps({} if stale == "missing" else {"launchId": "old" if stale == "bridge" else "new"}),
        (1, "/build.json"): json.dumps(other if stale == "build-file" else bundle),
        (1, "/"): "previous" if stale == "studio-page" else "dist/index.html",
        (2, "/camera/"): "previous" if stale == "camera-page" else "dist-camera/camera.html",
    }
    assert verify.matches(tmp_path, "new", 1, 2, lambda port, path: responses[port, path].encode()) == (stale == "none")


def test_cleanup_never_executes_cached_code(tmp_path):
    package = tmp_path / "current"
    (package / "scripts").mkdir(parents=True)
    (package / "packaged.json").write_text("{}")
    script = package / "scripts/studio.sh"
    script.write_bytes((ROOT / "scripts/studio.sh").read_bytes())
    old = tmp_path / "old runtime"
    old.mkdir()
    (old / ".complete").touch()
    red_flag = tmp_path / "ran"
    for command in ("scripts/studio.sh", "services/.venv/bin/python"):
        path = old / command
        path.parent.mkdir(parents=True)
        path.write_text(f'#!/bin/bash\ntouch "{red_flag}"\nexit 1')
        path.chmod(0o755)
    # Mock just the process listing so this test cannot signal a real process.
    stub = tmp_path / "pgrep"
    stub.write_text("#!/bin/bash\nexit 1\n")
    stub.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    subprocess.run(["bash", script, "retire", old], check=True, env=env)
    assert not red_flag.exists()
    link = tmp_path / "other"
    link.symlink_to(old, target_is_directory=True)
    assert subprocess.run(["bash", script, "retire", link], env=env).returncode != 0
