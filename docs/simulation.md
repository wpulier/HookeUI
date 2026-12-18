# Simulated-camera integration checks

The harness starts the production camera bridge, orchestrator and local model
workers on separate ports. Only the camera source is replaced by a recording.
Each run has isolated saved state. It does not certify physical camera behavior.

```sh
make check-public
# With locally available, qualified footage and model prerequisites:
make check SIM_MANIFEST=/absolute/private/test-manifest.json
# Affected scenarios only, during edits:
make sim-test SIM_MANIFEST=/absolute/private/test-manifest.json SIM_ONLY=freeze,crash
```

The full gate needs the original qualified leaf-epidermis input and actual local
models, including the models selected by the research edition. The distributed
asset manifest is intentionally empty: personal footage and internal backups are
private. Obtain appropriate authorized test material separately. `SIM_MANIFEST` reads an
external manifest only in the harness; it never copies it into Git or changes the
production app. Its file paths resolve against the local asset store. The store's own private
`manifest.json` (`assets/README.md`) is read over either one, so recordings listed there resolve without
`SIM_MANIFEST`. `SIM_VIDEO`
can select another video for scenarios that support it, but labelled scenarios
still require the matching qualified manifest. An arbitrary or
synthetic clip cannot qualify specimen-specific assertions. The dataset and
model-load scenarios check their known frame/annotation basis before acting.

The default manifest identifier is resolved only when the harness runs. An absent
manifest entry, video or model is a missing prerequisite, never a passing result.
Use the generated-input contributor check without these prerequisites. Keep test
outputs, recordings and credentials out of Git. Results live in the ignored
`services/sim/results` directory; retain failures with source revision, input hash,
model configuration and measured timing scope.

Cloud scenarios require the explicit harness `--cloud` option and authorized
provider credentials/spending, including when selected with `--only`. Owned non-cloud
stacks remove provider environment keys and disable file/Keychain lookup and research
extensions in both child processes. `--attach` uses an externally managed stack;
it cannot isolate that stack's credentials or saved data. Use an owned stack for
the full gate. Neither `make check` nor the contributor check
turns that option on. Never treat timing measured under unrelated heavy work as
performance qualification. The full gate and affected tests are described in
[the testing contract](../services/tests/AGENTS.md).

Steady-state follow-click, cells-click and model-load baselines wait at most 120 seconds for the default
models to be resident and no longer loading before seeding outlines. Following
measurements also require a completed follower step after the final seed reply. Preparation time and the last
observed state are retained separately; a timeout fails the scenario. Admission
does not inspect latency or retry slow samples. Cold-model loads, concurrent load
phases and their original latency thresholds remain part of the gate. A cold model can load in 300 ms.
One meter sample moves into the existing one-second model switch, 200 ms after the
click. The harness saves it as `healthDuringSwitch` and requires the selected model
name. The measured phase retains both boundary samples, click count and duration.

Owned simulations also use a fresh catalog containing independent copies of the
bundled models' available published weights and verification/device cache records.
On macOS these are APFS clones. Source symlinks are refused; personal entries and
channel catalogs are excluded. Missing weights remain missing and the production
pinned legacy-cache resolver remains available. Prepared Python environments and
tools are reused at their installed paths, including ordinary interpreter/dependency
cache writes; this isolates saved scientific state, not the whole filesystem.
No new model installation or provider request is made by this preparation.
`test_sim_catalog.py` uses synthetic files to check these boundaries; it does not
qualify model performance.

The cells-click scenario admits the same loaded cells RPC after setup, retains its
first measured click, and still requires ten complete successful click intervals
inside that exact RPC. Default-model residency and a fresh follower step replace
setup races; no cell-finding run is added as a warm-up.

The `guide` scenario (`sim/guided.py`) plays a virtual microscope (`sim/virtual_scope.py`) as the camera: the
labelled frame of the qualified leaf recording is the slide, magnified inside an eyepiece disc, with a stage and a
focus that a simulated person moves at a hand's speed. The bridge reads its view as an MJPEG stream on this Mac
(`POST /sim/stage?url=http://127.0.0.1:PORT/stream.mjpeg`, the simulated camera's third kind beside a recording and a
picture: live, with no length, place or pause), through its own FFmpeg command, so nothing downstream can tell. The
person reads each guidance line from the conversation and moves the slide or the focus as asked; the truth (where the
stoma is, how far from sharp) is the virtual scope's, read only by the harness. `guide` uses option GUIDE "rule" (no
model call) and is in the gate; `guide-words` types "find me a stoma and centre it" to the brain with the default
judge and needs `--cloud`. The virtual scope also answers the part of OpenFlexure's HTTP API a client needs (stage
position and moves, actions, autofocus, the MJPEG stream and a snapshot), for the scope bridge's tests.

The `scope-move` scenario (`sim/scoped.py`) drives that same virtual microscope through the scope bridge
(services/scope_bridge, its OpenFlexure backend): each move must show in the live view as the orchestrator measures
it, and a move the limits refuse must show nothing.
