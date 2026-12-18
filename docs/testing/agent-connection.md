# Testing the agent connection

How to try "Connect your agent to Hooke" from `dev`, and what to check. The decision is
[ADR 0026](../adr/0026-outside-agents-connect-through-one-door.md); how the door works is
[`services/orchestrator/door/AGENTS.md`](../../services/orchestrator/door/AGENTS.md).

## What it is

A researcher's own coding agent (Claude Code, Codex, Cursor) uses the Hooke app on their Mac, with no Hooke account.

- **The door.** The orchestrator serves `/api/agent/v1/` on loopback. It lists what Hooke can run here, starts work
  as operations, and reports their progress and results. It names no capability itself: the list comes from the
  app's capabilities at run time (`services/orchestrator/door/listing.py`). Only tools declared runnable for agents in
  `services/orchestrator/agent_runnable.py` are listed, and only work that stays on this Mac runs.
- **The connection.** `hooke connect` asks the running app to connect. The researcher confirms once in Hooke's own
  dialog, which shows a code to match. The command then receives a token and keeps it in the Keychain. Settings →
  Connected agents lists each connection, with Disconnect. A disconnected agent stays disconnected until it is
  confirmed again.
- **The `hooke` command.** A small Swift program (`packaging/macos/hooke/main.swift`) inside the app at
  `Contents/Helpers/hooke`. Every command takes `--agent claude-code|codex|cursor|other`. It opens Hooke when it isn't
  running, waits through a first launch or an update, and reconnects after a restart.
- **The skill.** `.agents/skills/hooke/SKILL.md`, installed by `hooke connect` into the agent's skills folder
  (`~/.claude/skills/hooke` for Claude Code), so later sessions know how to use Hooke.
- **The playbook.** The page an agent follows from the first paste: `hookeui.org/get-started-beta.md` for Beta. Its
  source is in the private site repository (hooke-web `site/get-started-beta.md`).
- **What an agent may do.** It works only in Projects it made: `hooke open <file>` adds a picture or video to the
  library and opens it in a new Project named for the agent, and `hooke run <capability> --project <id>` runs there.
  What it makes is recorded as made by the agent (Data's **Made by**). It can't work in the researcher's Projects,
  change settings, start researchers, or use cloud models or API keys. While the researcher's window shows their own
  work, or Talk is on, Hooke tells the agent to wait.

## Two ways to test

### A. The published Beta (the real path)

Beta 0.6.0 (build 4740, from `dev` at `ffa94d1`) has all of this. Install HookeUI Beta from hookeui.org (or let an
installed Beta update itself), open Claude Code in Terminal, and paste:

> Connect me to Hooke. Fetch https://hookeui.org/get-started-beta.md and follow it.

Run the agent in Terminal on the Mac itself, not over SSH. An SSH session can't reach the login Keychain, and
`hooke` says so.

### B. From a `dev` checkout

```sh
git fetch origin && git checkout dev && git pull
make setup
HOOKE_DEV_CONFIRM=1 make start
```

`HOOKE_DEV_CONFIRM=1` lets the browser studio's own confirm sheet answer a connection. A source checkout has no Mac
app to sign the answer, so without the flag every connection is refused. Open the Studio URL `make start` prints.

Build the command and point it at the checkout. It finds no app around it, so it uses `HOOKE_DOOR_URL` (loopback
only) and keeps its token under the Keychain service `org.hookeui.agent.development`:

```sh
swiftc -O -swift-version 5 packaging/macos/hooke/main.swift packaging/macos/HookeUI/AgentShared.swift -o /tmp/hooke-dev
export HOOKE_DOOR_URL=http://127.0.0.1:8770 HOOKE_SKILL_SOURCE="$PWD/.agents/skills/hooke"
/tmp/hooke-dev status --agent claude-code
/tmp/hooke-dev connect --agent claude-code     # confirm in the studio's sheet; the code must match
/tmp/hooke-dev example --agent claude-code
```

To hand it to an agent, tell it the command's path and to read `.agents/skills/hooke/SKILL.md`.

## What to check

1. **Connect.** One confirm, with the same code in the command and the dialog. The skill lands in the agent's
   skills folder.
2. **The example.** `hooke example` finds about 271 bright regions in the bundled image and prints an **Open in
   Hooke** link that opens that result. Data shows it made by the agent.
3. **Its own Project.** `hooke open <picture>` makes a Project named for the agent. `hooke run <capability>
   --project <id>` works there. `hooke tools` lists what can run.
4. **Refusals.** Running in the researcher's Project or the example's Project is refused. So are a cloud model and a
   tool the agent isn't allowed. Each refusal says what to do next.
5. **Request keys.** Running again with the same `--key` finds the same operation and never runs it twice. The same
   key for a different request is refused.
6. **Restart.** Quit Hooke while the agent waits: the command opens Hooke again and reports work cut off as
   `interrupted`. `hooke operations` still lists earlier work.
7. **Disconnect.** Settings → Connected agents → Disconnect. Every later command says "This agent was disconnected in
   Hooke". `hooke skill update` doesn't reconnect it.
8. **Mac privacy.** A file in Desktop, Documents or Downloads that macOS keeps from Hooke is refused in words that say
   what to do, never as a raw error.

## Known limits

- With no Hooke window open, `hooke open` switches the app to the agent's Project; the researcher sees it next time
  they open the window.
- Nothing an agent can run today lasts long enough to still be running during an update, so "work cut off by an
  update" has been checked only by quitting Hooke instead.
- Both channels installed: checked only against Stable 0.5.2, which predates agent connections. Beta's links and
  `hooke` don't reach Stable.
- After a restart, the walkthrough card can still say "Waiting for the outlines to appear" with the outlines drawn.
  Retry and Skip both work.


## Independently named connections (source qualification)

The CLI supports `--connection lead` and `--connection reviewer` on every command,
or `HOOKE_CONNECTION`. Omission preserves the existing unnamed connection. Names
are exact, 1–64 ASCII letters/digits/dots/underscores/hyphens, starting alphanumeric.
`--label` changes the displayed name at connection time, not the credential selector.

Connect each separately and confirm its own matching code:

```sh
/tmp/hooke-dev connect --agent claude-code --connection lead
/tmp/hooke-dev connect --agent claude-code --connection reviewer
/tmp/hooke-dev status --agent claude-code --connection lead --json
/tmp/hooke-dev status --agent claude-code --connection reviewer --json
```

Check distinct returned connection IDs, independent operations with the same request
key, and independent Disconnect. The unnamed connection must still work. A missing
named connection must refuse rather than use another credential. These selectors do
not grant collaboration or allow access to another connection's Project. Named
connection support in source does not establish that an installed Beta includes it.

## Try the repository preview with two real clients

Use an isolated test home and a disposable Git checkout with a commit. A GitHub-shaped origin is enough to test the local name. No push or remote access is needed. Keep a copy of the initial Git status. On a clean Mac start with the matching bundled helper’s `init` before opening the app or running standalone connect. Run Claude Code and Codex as separate clients with separate connection names. Keep ordinary command approvals enabled. A noninteractive sandbox that refuses Keychain access cannot complete this test. Record that failure separately from an unlinked Project.

Start the clock on the homepage Copy click, before clipboard transfer, acquisition, installation, cold launch and submission. Record the first Connect, each client or OS permission, the first measured result and the final answer separately. Use a fresh profile per client. With no named inputs the single `start` command must return an actual InstanSeg operation on the included CC0 field, a count, a preview and a saved ID. Inspect the operation and original file, then confirm Git stayed unchanged. Check for one native Connect for the agent, checkout, local Project, first download and listed tools. Decline on a separate attempt to verify that no grant survives. As a separate test check that `compare cell-eval2 --example` returns a labeled synthetic review without installing optional tools. Count operating-system and agent permission prompts separately.

Start one client from the checkout with the setup prompt plus a specific request. For the second client use the same checkout and its own grant. Verify the first client cannot confer access merely by sharing an operation ID. Time cold preparation separately. Test the signed app's real confirmation dialogs before release. An isolated owner signing test requests only verifies the protocol.

1. Supply two directories with `agg_results.csv`, `results.csv` and `run_meta.json` from cell-eval2 0.20.0. Seed a worse error metric, a target missing only on the candidate, and one absent on both. Ask whether to accept the candidate. Check paired counts, lost labels, provenance warnings and original review ID. Neither a scientific install nor a training job should start.
2. Ask the other client to review the same folders. Expect the same ID and six total report imports. Change only the candidate source fingerprint in a disposable copy. Expect an incompatibility, never a reused verdict. Swap two missing labels while holding counts fixed and verify the warning.
3. Check coverage using a synthetic matrix and a target list with one absent label. Require the missing name in the first answer. Score two synthetic predictions with `hooke compare cell-eval2 real=real.h5ad baseline=noisy.h5ad candidate=pred.h5ad`. Verify two score IDs, one comparison and the same retained reference. Keep the original evaluation scripts in place.
4. With the bundled CC0 field saved as `field.png`, run `hooke compare segmentation image=field.png --params '{"pixel_size":0.8}'`. The calibration is hypothetical. Check the two counts, foreground disagreement and both saved runs. Download the same candidate preview to separate new files outside Git, compare hashes and confirm that the checkout remains unchanged.
5. In a fresh clone without Hooke, give each client the same review question. Compare the evidence they find, human interventions and time to an answer. Include permission retries. Separate an agent speed check from any claim about a team's productivity.

`services/tests/test_repository_cli.py` checks the Swift requests and retry keys. `services/tests/test_repository_science.py` covers grants, exact evidence, changed inputs and refusal paths. Neither replaces the real-client exercise.
