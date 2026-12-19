"""Mac launcher preflight. Only local ports, no proxy, no redirects, no saved data."""
import http.client
import json
import os
import sys
from pathlib import Path


def read(port: int, path: str) -> bytes:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", path, headers={"Cache-Control": "no-cache"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("unexpected response")
        return response.read(8 * 1024 * 1024)
    finally:
        connection.close()


def matches(payload: Path, launch: str, studio: int, camera: int, get=read) -> bool:
    """Compare against the app bundle, never the writable runtime's own manifest."""
    identity = json.loads((payload / "packaged.json").read_bytes())["identity"]
    frontend = payload / "apps/studio"
    health = json.loads(get(studio, "/api/health"))
    bridge = json.loads(get(camera, "/api/health"))
    build = health.get("build") or {}
    return bool(launch and identity.get("revision") and identity.get("sourceDigest")
                and health.get("launchId") == launch == bridge.get("launchId")
                and build.get("matches") is True
                and build.get("backend") == identity == build.get("frontend")
                and json.loads(get(studio, "/build.json")) == identity
                and get(studio, "/") == (frontend / "dist/index.html").read_bytes()
                and get(camera, "/camera/") == (frontend / "dist-camera/camera.html").read_bytes())


if __name__ == "__main__":
    try:
        verified = matches(Path(__file__).resolve().parents[1], os.environ["HOOKE_LAUNCH_ID"],
                           int(os.environ["ORCH_PORT"]), int(os.environ["CAMERA_PORT"]))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, AttributeError):
        verified = False
    if not verified:
        sys.exit("Could not verify the launched services against the application bundle.")
