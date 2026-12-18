# Sessions: the project and its conversations

Part of the working context the root `AGENTS.md` maps. "Above" and "below" may mean parts it lists in
other files.

Inline conversation rename captures its Project session ID. The Studio cancels the field
when that Project changes, and `commands.thread` refuses a rename carrying another
session before writing the current journal. Session-local conversation IDs alone do not
establish ownership across a Project switch.

- A session is the project, not the day (ADR 0017). The user's decisions of 2026-10-11/12 set its rules.
  - **It holds** a name, its conversations, what was seen in it, its memory and its work: researchers, populations,
    motion tracks, bookmarks, snapshots and results.
  - **Several a day, or one across days:** a day can hold several sessions, and one can go on for days ("come back
    tomorrow to the same prepared slide").
  - **Ids** are `YYYY-MM-DD`, or `YYYY-MM-DD.N` for a date's later ones (`day/sid.py`, the only parser; the studio
    treats them as opaque). Every day journal from before is the session whose id is its date.
  - **Portable ownership:** new journal creation records one durable `session-origin` UUID before its first event.
    Equal date IDs or equal event timestamps in independent profiles do not establish the same Project. The origin
    remains in the journal, not a second registry. Opening or exporting a legacy journal never invents an origin.
    `day/ownership.py` reads bounded transfer owner envelopes (16 MiB journal, 64 KiB line);
    ordinary retained-folder ownership streams the journal without these export ceilings, under the same publication guard; resource-bounded inspection can supply its own byte/line allowance and cancellation check; imported scientific work retains
    the original origin and an explicit `session-imported` event with name/local-only metadata. This is a partial
    work import, not restoration of absent conversations, assets or workspace layout. Re-export preserves that origin.
    Import refuses a same-ID Project with a different or unavailable origin, including the initial same-day Project
    in a fresh profile. It never deletes that Project or silently remaps scientific references. Legacy data-only
    bundles remain available for explicit offline resource recovery; public sessions-aware import refuses them before
    publication so neither an existing nor later same-ID Project can adopt their work. Explicit user-requested
    legacy-origin migration is not implemented.
    Journal creation and user New/Open Project share nonblocking namespace admission with imports; a busy namespace
    refuses before changing the active Project. Reconstructing an existing conversation for background filing uses
    the shared visibility guard, not the unrelated creation namespace. Only a complete recorded conversation admits
    this path; partial initial creation still needs the namespace. A later torn tail does not erase that admission.
    Preferences reuse the line writer but are not Project owners and never gain a session origin.
    A journal admitted by visible load/creation remembers its exact inode:
    existing live events append durably without waiting for unrelated import, using a no-create/no-follow descriptor
    and unchanged inode/path checks. A newly imported, uncommitted journal cannot obtain that admission. Replacement
    or transaction refusal propagates, never becomes memory-only success. An interrupted owner import reports retryable
    unavailability, never an empty catalogue; startup recovers its transaction before SessionStore resumes.
  - **Starting:** a new session starts only when the user asks: + New session in the session title's menu, or
    by voice or chat (`new_project`, when they ask for a new project or session; `new_session` is its earlier name,
    kept; "new topic" is a conversation, and a new Tab is an arrangement inside this Project). Midnight does nothing.
  - **The suggestion** (`day/subject.py` `_maybe_suggest`): the app may suggest a new session and never starts one.
    It suggests one when three things hold together:
    - the running look has confirmed a different specimen (two looks);
    - the session has not seen that specimen;
    - the session was last asked in 3 hours or more ago.

    It is journaled (`session-suggested`), shown as a dot on the session's title and a row in its menu, and told once to the brain and
    the voice as a note. "Keep here" (`session-kept`) dismisses it for that specimen, and any opening clears it.
  - **Opening:** the app opens in the session it was last in (`SessionStore.resume`: the pointer in
    `preferences.jsonl`, else the one a request was last made in). Another is opened from the session title's menu or
    "go back to yesterday's leaf session" (`switch_session`, a query tool: `day/catalogue.find` by name, date or run
    of dates, day word, specimen or what was said in it; one clear match opens it and gives the brain its facts,
    summaries and latest exchanges; several are listed, best first, for the model to ask which).
  - **What opening brings back:** the live view starts fresh (outlines, magnifier, viewer, cells' layer: `App._clear_view`
    on `session-opened`). The session's conversations, memory, researchers (continuable), evidence, tracks,
    bookmarks and snapshots come back as history. Its live outlines never do, and one app-notice says so ("Back in
    'Leaf epidermis' (last used yesterday 8:12 pm). Its outlines are in its pictures; the live view starts fresh.":
    `App.say_resumed`).
    - **Its cells' layer on their picture does** (ticket 67; the thesis check found a Project gone back to with no
      outline layer, so nothing in Data said "On this Tab"). Each session journals which population its layer shows
      (`layer-shown` events, `SessionStore.record_layer`, told by `population.Layer.journal`), in that population's own
      session while it is open: hiding it because another session opened is not a change in the session left, while
      a clear, a hide or another source on stage journals none. A session switched back to, or the one a restart
      comes back to, shows that population again once (`App.reopen_layer`, off the landing: its retained files are
      checked in a thread, then `apply` scope `cell`, as Data's Show on picture shows one), and only when its first
      landing puts on stage the picture the cells were found on (`sourceImage`). On the live camera or any other
      source it starts fresh (ADR 0010), and a picture put on stage after that first landing is the user's own choice.
      The layer then draws it only where its check on the still verifies it (`docs/architecture/freshness-and-overlay.md`).
      `tests/test_population_reopen.py` checks it through the real app, journals and evidence.
  - **Opening is using it:** an `opened` line is written in its journal, so its last use is now and today becomes one
    of its days (the title's menu lists sessions by when each began, so opening one only marks its row).
  - **One view of it for every reader** (`orchestrator/project_state.py`, `project.state`): the Assistant's "what data
    do we have?" and "how is our researcher doing?", the voice roster, a researcher's session summary and a connected
    agent read the same projection of this journal, the session index, the researchers, the ProjectStore's Studies,
    the door's operations, the saved Tabs (`workspace_layout`, read, never migrated) and the studio's latest report.
    It writes nothing and keeps nothing on disk; its studio part is `unavailable` when no studio reports this session.
    Described in `docs/architecture/session-index.md` ("The Project's one view").
  - **The view follows the session** (`apps/studio/src/session-view.ts` decides, from `session-cleared`'s `why` and the
    session's sources, ADR 0022):
    - **new:** the empty stage (`session-home.ts`, mode `choose`): the live camera (its state and Use live camera), add a
      recording or picture (or drop files), and the newest of your assets with All assets. While it is up the studio sends
      `view {held: true}`: the running look makes no looks and the subject tracker takes none, and the brain and the voice
      are told "The live view is hidden: the user is choosing what this session looks at." (`brain/context.py`
      `HELD_LINE`). Choosing anything puts it on stage and lifts it.
      The last Studio disconnect clears that hold. Socket registration is cleaned up even if its initial
      snapshot transmission fails or is cancelled; another connected Studio still retains the held view.
    - **switch:** the session's last source (`GET /api/sessions/{sid}/sources` `onStage`): a recording paused where it
      was left, a picture held, or live. The server's "Back in '…'" notice is the only other word.
    - **start** (a studio connecting, a restart): what plays is kept.
    - Only a studio in view lands a session; one out of view lands it when it comes into view.
  - **Sources** (ADR 0022; `orchestrator/library.py`, `sources.py`; `docs/design/2026-10-12-session-sources.md`): a
    session looks at the live camera or one of the user's assets.
    - **The library:** every real microscope recording, file added in the studio, Record video, snapshot (its clean
      copy) and clearer picture, and example data (the public corpus's recordings: `scope=example`).
      - **One home per thing** (the user's Q11): Record videos, snapshots and clearer pictures are listed in the session's
        Assets, not in Made in this session (`produces.is_product`). The index still holds their entries for the brain and researchers,
        and their small picture is the library's (`GET /api/library/{id}/thumbnail`).
      - **Ids:** a library-wide id (`a7`), given once per key in `library.jsonl`.
      - **Metadata:** filled by the app (kind, when, length, camera, optics at capture, origin session), with the user's
        edits over it (specimen, magnification, title, notes: command `asset-meta`).
      - **Never in it:** test footage, played from the gear's developer setting (the same corpus clip stands for the live
        camera there).
    - **A session's sources:** opening associates (command `source {open: id | "live"}`, which plays it on the bridge).
      Its Record videos, snapshots and clearer pictures join on their own; one made here is said once in the hint,
      "Snapshot saved to this session's Assets", and the Assets tab lights up (`sources.joinedSince`: only a row the
      server says `joined` here, never one opened from another session or brought back by Undo).
    - **Removing** (`source-remove`; Undo `source-restore`) unlinks: the library keeps the asset and the session keeps
      the work made from it.
      - Its specimens leave the session: subject events carry the source they were seen on, and are applied again
        without it.
      - A name the app took from one of them goes with it (to the next specimen, else none). Undo puts it back. The
        user's own name stays.
    - **Kept in the journal** as `source` events, with where a recording was left, so a returning session can land
      there. `GET /api/sessions/{sid}/sources` and `GET /api/library[/<id>[/thumbnail]]` read them.
    - **On stage:**
      - **Scale:** an asset's magnification is the scale (`Scale.use_asset`), and with none, no size is stated.
      - **Naming:** setting the objective or calibrating describes the asset. A specimen the user gave it wins over
        the looks.
      - **What the models are told:** one line of its metadata, "On stage: the stage shows asset a7: a recording, …"
        (`sources.stage_line`; none on live). `resources(id="a7")` gives the rest.
    - **The studio** (`apps/studio/src/sources.ts`): the side bar's first section, the session's Assets (the user is
      told "this session's assets"; "sources" stays the code's word).
      - **Its rows:** the historical Sources sidebar put assets on stage directly. The October 22 workspace
        amendment (ADR 0022) adds a permanent Live camera choice to Inputs; asset clicks preview, and Open in Tab
        selects a dedicated input Tab through the shared source command. Each row has × (with "Removed · Undo") and its details: specimen, objective, title, notes.
      - **Also in** (the user's Q27): under a row, "Also in: Oct 12 · Sperm motility" names the other sessions that use
        the asset, each a link that opens that session, so earlier work on it is one click away. The server's
        `sources.rows` gives each row `alsoIn` from the catalogue: the sessions that opened it and did not remove it, and the
        one it was made in when it joined there on its own (newest first, at most 3).
      - **Add…:** from this Mac, or From All assets (the library's page).
      - **Dropping files** on the stage or the section uploads them to the bridge (`/assets/upload`, pictures too) and
        opens them.
      - **Test footage** is the gear's developer setting (its menu, and the Test footage page `#footage`: the corpus,
        bench clips, the camera off the microscope); picking test footage tells the session `source {open: "live",
        switch: false}`.
    - **All assets** (`#assets`, `apps/studio/src/library-page.ts`; `docs/design/2026-10-12-workspace-and-assets.md`): a
      page of its own, a gallery in two groups under one switch (top right), each its own search.
      - **Yours:** the user's own (`GET /api/library?scope=mine`), and the examples a session has used (`Library.used`,
        the catalogue's sources), newest first, with Recordings and Pictures; Add files and files dropped on the page join
        them, never a session.
      - **Examples:** the public corpus's recordings (`scope=example`, about 1,500, once fetched), by specimen inside a
        category (each with how many; `specimens` on the route), a few dozen at a time with Show more (`offset`, `limit`).
        The example that comes with the app (`examples.py`, Human cells) is there from the first launch, so the empty
        Stage's "open the examples in the Library" is true before any download: `Library._bundled` copies it to
        `snapshots/examples/human-mitosis-v1/` (a folder the bridge plays from) and registers it once under the
        walkthrough's key (`examples.KEY`), so the walkthrough opens the same asset.
      - **Categories first** (`categories` on the route: CONTEXT.md "Category"): the library's fixed top level
        (`library.CATEGORIES`) with each one's newest as its cover and how many, "Not sure yet" last (opened at once when
        it is all there is); a category's assets under the names the looks gave them (`category=` on the route).
      - **The looks** (`library_looks.py`): only when the user turns them on (option LIBRARY_LOOKS, off by default:
        Will, 2026-10-13, an open-source app sends none of a user's pictures until they choose), one fast vision call
        (the setting `fast`, else `vision`, only when it can run here) on each new asset's small picture, told its record's specimen and what the running look saw while it was on
        stage, picks a category and names what it is; an example's specimen is looked at once for all its clips; the
        user's category (asset-meta `category`, `categoryName`) wins and is never looked over. Logged as `library-look`;
        `MICROMIND_LIBRARY_LOOKS=0` stops them (the tests).
      - **A click previews** (`GET /api/library/{id}`: its details and `sessions`; `/file` plays it): previewing touches
        no session. **Add to this session** puts it on stage (`source {open: id}`), which makes it the session's, and goes
        back to the workspace (ADR 0022's amendment: adding associates).
      - **Move to trash** (`asset-trash`, Undo `asset-restore`), after a confirm naming the sessions that use it: out of
        the library and every session's list; the work made from it stays; a file the library holds moves to
        `added/.trash/`, never deleted. On stage here, the live camera takes its place.
      - **The sim scenario `library`** checks it: a preview adds nothing, Add associates, the trash leaves both sessions'
        lists and Undo brings it back.
      - **The agent reaches it** (`brain/toolbox/library.py`, family "library"): `assets` (query) looks by words, kind,
        category, whose and how recent, and puts nothing on stage; `add_asset` (effect) puts one on stage as the user's
        Add does (`App.put_on_stage`, the `source` command), only when the user asks to look at it ("show me last week's
        rotifer recording").
      - **The user's own recordings play as assets everywhere:** the Test footage page opens a real or added one as the
        asset it is (`assetFor`: its file among the user's own), never as test footage.
    - **A switch shows nothing of the session left** (`session-view.ts` StageGate): a click on another session (or its
      `session-cleared`) empties the stage at once and says only "Opening “…”…"; no frame is drawn until the landing's
      `source` reply (at most 8 s), and none the bridge took before it. Every landing ends in a `source` command (live
      too: `switch: false` when the camera is already on), carrying the landing's `session`. The server runs `source`
      commands one at a time in the order asked and refuses one whose session was left before or while the bridge
      switched, so switching quickly ends on the last session's own source; it looks at nothing of the new session until
      then.
    - **The sim scenario `sources`** checks it on the sim's own feed:
      - a Record video joins the session's sources and the library, and plays held;
      - a snapshot's picture plays as a still at the bridge's rate, and a click on it outlines;
      - its user-given specimen is the subject and its line of metadata, and its objective is the scale;
      - removed, its specimen leaves the session's, and Undo brings it back;
      - after a new session and back, the first lands on what was on stage;
      - then the sim's feed is put back and the session told "live".
  - **Conversations** are inside a session as before (`new_thread`, `switch_thread`). A different specimen within a
    conversation is recorded in it as a new subject, not a new conversation.
- **The list of sessions** is read from their journals (`day/catalogue.py`), never kept as a second store. It reads
  only what grew, off the event loop. Each session has its name (the user's, else the app's from its first specimen
  or request), when it began and was last used, the days it touched, its conversations, what was seen, its sources
  (opened and not removed, counted; those that joined on their own need the library's scan, so the list leaves them
  out; its scientific inputs, imported files and folders, are added by `App.sessions_wire` from the scientific store,
  F-L8-6), its researchers and what it made (`product_of`, the one rule: the products Made in this session lists).
  The `sessions` wire also says where every Project is saved (`root`: `paths.sessions` with `~`), so All projects (the
  workspace's and `sessions-page.ts`) says "Saved in ~/… · Show in Finder" (`sessions.ts` `savedWhereWords`), and Help
  says All Projects names it (thesis question 12); Show in Finder is `sessions-reveal` (`open -R`, as `dataset-reveal`).
  Every "made" event is also its claim (`Info.claims`), product or not, so a Record dataset is known to be its. Footage
  held for a researcher is memory only, so the list never counts it; the open session's own wire adds what is held now.
  The studio shows it in one place, the session's title (`session-menu.ts`, the `sessions` wire): the title is the
  session's name ("Untitled session" until named); its menu has a search and + New session, this session (renamed in
  place, what it holds), the app's suggestion, and every session newest first by when each began under day separators,
  each with a picture of what it last looked at (`Info.picture`: its asset on stage when last used, else the newest it
  added, else the camera's icon), its name, when last used and "3 assets · 5 made · 2 researchers"; ✎ renames any. On
  the screen report it is kind `sessions` ("close the sessions list").
  - **The side bar is the session** (`sidebar.ts`; once the sessions rail): a 64 px labelled rail on the live view's left
    with four toggles (Assets, Made, Researchers, Activity; each a 56x52 target, its icon over a short word, with its
    count, since the user missed a slim icon strip); one opens its section in a 300 px column beside it under the
    session's name (its toggle again closes it, another switches; the section is remembered per viewer). Each section
    is drawn by its own view, once: the session's assets (sources.ts), Made (madetoday.ts, with its filters and hidden
    windows), Researchers (researcher-cards.ts, compact), Activity (the chat's own list, chatlog.ts, so an answer's ⓘ
    opens it at its request). Under them, as wide as the whole side bar, Actions (above), its header bar the divider
    (dragged to share the height; dragged down or clicked, it closes to that bar; Will, 2026-10-15), the four above a
    row of icon tabs (the open one a lit pill with its word); the panel icon hides the whole side bar to the rail as the
    chat's hides the chat, and brings back what was open; a first visit opens on Assets with Actions at 30%. Reserved in the panel stack so the eyepiece glides aside; a sheet with the five as tabs on a phone; on
    the screen report as kind `sidebar` (`shows` "actions" with Actions alone).
- **Projects by voice** (`brain/toolbox/projects.py`, Lane B of Will's 3 Nov plan): the brain, and so the voice
  (`do_in_hooke`, think's `THINK_TOOLS`), lists, renames, tidies and archives Projects through the same functions the
  studio and the door use, and undoes each change.
  - **Finding one** (`Catalogue.rank`, which `find` reads): its id; exactly its name; "previous"; a time
    (`span_in`: a day, "this week", "last week" as the calendar week before this one, Monday to Sunday, "the last 10
    days", "this month", "last month", "in October" as the latest October not after today, "3 days ago") narrowing
    to the Projects that touched it; and words against its name and conversation titles (3), what was seen in it (2)
    and its conversations' running summaries (1, `Info.summaries`), plural and singular alike (`stem`: "leaves" is
    "leaf"). A Project matching every word outside its summaries is a full match; one full match alone, in the time
    named, is sure (so "open the leaf one from last week" opens it). Otherwise full matches come first, then partial
    ones, and nothing decides between them: the model asks. Only a full match in the time decides it: with only partial
    matches in it, the full matches outside it are given too, each said not to be in it ("the onion one from last week"
    is never a Project whose summary named onions). `find` (recall) gives the sure one, else the full matches, else the
    partial ones. The Project open now is matched by its name and what was seen in it, never its conversations, which
    hold the very request being asked; "the other …" leaves it out. "The week before last", weekends, "tonight" and "in
    October 2025" are times, never name words. A reading of words and dates, never of what was meant (the models
    judge).
  - **Opening one** (`switch_session`): only a sure match opens (or the other of two full matches when one is open);
    anything else opens nothing and shows the "Which Project?" card, a full match outside the time or one found only in
    what was said included. `session` takes the user's own words. The model's pick is checked against what the user
    said this turn, the words heard and a voice hand-off's reading of them each on its own (`threads._heard`): when they
    read as another Project, or several, nothing is opened, the card shows the model's pick and the words' reading for
    the user to choose, and an `override` line (`switch-session-words`) is logged (live, 3 Nov: "open the leaf one from
    last week" was called with "Stomata in light"; the will-projects journey went from failing that step to passing
    it). A card still asking says "Opened …" once one of its Projects is opened.
  - **Shown, not read out** (`ProjectCards`, `project-card.ts`, placed under its request as experiment cards are): a
    tidy's proposal is a card with Do it (the press is the user's yes, as an experiment card's Run it, run with the
    pressing studio's screen pin as `present`'s command is, so its Tab closes are that studio's; what it groups is the
    user's) and Not now, then "Doing it…" with no buttons while it applies, then what was done with Undo; failures are
    said in words, never a raw code; when an open may mean several Projects, a "Which Project?" card shows two or three,
    each with Open (the studio's own `session` switch), and the voice asks one short question. A studio that connects
    is sent the open Project's cards (`App.project_cards_wire`); the `project-card` command presses one.
  - **The verbs:** `list_projects` (query, `about` in the user's words, each row with why it matched);
    `rename_project` (the store's `rename_session`, `App.rename_session`'s path); `organize_project` (query: the
    Project's name, conversations and their summaries, Tabs and what each holds, and its material and their groups,
    as facts; with the model's `plan`, checked and kept as a proposal `o1`, nothing changed; a plan in words is refused
    with its shape, and a conversation note tells the next turn the proposal waits) and `apply_organization` (the
    model judges the user's reply: yes, with `skip` for parts turned down, or `decline`; code checks only that the
    quote is the user's words said after the proposal, never in the request that asked for the tidy (research/policy
    `quoted`, `said_since`): names through the store, groups through `project_material_edit.organize`, the door's
    `material.organize`, with actor `agent:<channel>`, Tabs closed through the tabs tool's own close);
    `archive_project` (on the user's request or yes, quoted).
  - **Archived** (`session-archived`, `SessionStore.archive`, `Info.archived`, the row's `archived`): the Project is
    put away, never moved or deleted: its journal, work and files stay, it opens as before, and `find` still finds it.
    The studio's Projects menu and All Projects leave it out unless the search is used or it is open
    (`session-menu.ts` `listedRow`), its row saying Archived; `list_projects` counts the ones it leaves out.
  - **Undo** (`undo_project_change`): every change journals its undo record, `project-change` (each step and what it
    was before; `SessionStore.record_change`, strict), in each Project it changed, so archiving several is one change
    and one undo, from any Project (`Info.changes`); `project-change-undone` marks it done. Every result names its
    change and its time; undo takes that change id, or a kind (rename, archive, tidy) or a Project, else the newest; a
    change made in another conversation (the record keeps where it was asked) is asked about first, never undone
    unasked. A step changed again since is left and said. A Tab the tidy closed is reopened quietly (the tabs tool's `reopen`,
    show false: back among the open Tabs, the user's screen unmoved, checked by the studio's saved layout); "Undone" is
    said only once every part is back, and one that is not is named ("Partly undone"). A change whose record could not be written says it cannot be undone by asking.
- **One store, one source of truth** (`orchestrator/day/`): every turn, note, subject, summary and researcher
  started is an event in the session's journal (`services/sessions/<sid>/journal.jsonl`, git-ignored, kept), and
  `SessionStore` (`DayStore` is its old name) is rebuilt from it, so a restart comes back to the same session,
  conversation, turns (ids the session's own, never reused) and subject.
  - **Where new files go:** `store.date` is today by the clock, and per-day stores file there (`evidence/<date>/e3`).
    `store.days` are the dates the session touched; `store.holds(date)` says whether a date is one of them.
  - **Ids** the user sees (`e3`, `c12`, `m2`, `d4`, `b1`, `i5`, `k1`, and a dataset table's `tb2`) are new both for the
    session and for the date's folder (`day/ids.py`), so two sessions of one date never share one. `catalogue.ID` reads
    `tb` before a single letter, so `tb2` is never taken for `b2`. Dataset table allocation durably reserves a
    `made` ID with `kept: false` before asynchronous work; unsuccessful saves leave gaps, never reused IDs.
    Dataset table publication checks its captured Project/load generation and keeps its originating conversation.
    Its bounded snapshot/API contract is in `docs/architecture/session-index.md`.
  - **Work asked in one session is filed in it** (`Asked.session`, journaled with every turn; `store.elsewhere`): a
    researcher still working after a switch, a late tool result or a late answer goes to its own session's journal,
    and the session open gets one line. Work filed from another thread (a population's or tracks' save on its writer
    thread, a result, a made id) chooses its session and writes to it under the store's switch lock (`_filing`,
    `_switching`), which a session opening also holds, so a save finishing during a switch is never written into the
    session opened after it chose (CI, 2026-10-26: 1 run in 8 of a motion-tracks test). Listeners hear the switch
    after the lock is released.
  - **The user's preferences are not the session's** (`day/prefs.py`, CONTEXT.md "Preferences"): who leads, the
    look of outlines, the level, the research cap's amount, the models chosen from now on and the scale are kept
    until changed in `services/sessions/preferences.jsonl`, beside the session folders, so a new session, a switch
    and a cold start keep them. Only the session's own (`prefs.SESSION_KEYS`: the shelf's removed chips) stay in its
    journal. `prefs` is one dict of both, which every reader uses, and listeners hear a change as the same
    `preference` event (memory, datasets).
  - `brain/state.Conversation` is a view of the active conversation.
  - **Paths:** where everything is saved is decided in one place (`orchestrator/paths.py`). `MICROMIND_HOME`
    (default `services/`) holds sessions, research, snapshots and logs, and each `MICROMIND_*_DIR`/`_LOG` variable
    still moves its one path. Tests and the sim harness point `MICROMIND_HOME` at a temporary folder, so the real
    logs hold only real use.
- Memory in layers, so a conversation of hours costs a request what a short one does:
  - the live view;
  - the active conversation's last 8 exchanges;
  - its running summary (older turns folded in by the fast model in the background, oldest first, `day/memory.py`);
  - a digest of the rest of the session (other conversations, specimens the user named, preferences, researchers'
    work, facts settled in it; at most 900 characters, `day/context.py`);
  - `recall`, a query tool over the session's turns, summaries and researchers' work across its days, used only when
    the user refers back. With `session`, it reads another session the user names without opening it ("what did we
    find in Tuesday's blood smear session?").

  The common "what's that?" stays one call.
  - **Settled facts carry a source** (`memory.settled`): the user said or agreed to it, or a researcher reported it
    with a source. The app's own guesses are never settled. They are the session's.
  - **Memory is past tense:** summaries and the recap say "earlier, not now".
  - **Recall says where it looked** when nothing matches.
- Which conversation a line belongs to is decided once (`Asked`, day/model.py). A request fixes the session and
  conversation it was made in when it starts. Its answer, notes, late tool results, spoken reply and the researchers
  it started belong there, even if the user has switched since. A researcher's result goes to the conversation that
  started it (`origin.thread`), and the one going on now gets a line.
- Within a conversation the subject changes freely (`day/subject.py`, the only writer of the scene's
  `context["specimen"]`; the store keeps it).
  - The running look is never told the old subject as if it were still in view: it is asked `same_as_before`, and
    when two looks in a row say no, the subject is updated and the brain and voice are told the view changed.
  - A specimen the user names (`name_specimen`) is kept with the conversation across restarts, and names the
    session when it has no name yet.
- The orchestrator is built once in `orchestrator/app.py` (`App.build`: every module and how they are wired).
  `server.py` is only its routes, and the studio's commands are one handler each in `orchestrator/commands.py` (a
  command the brain can also do runs the brain's tool). `make day-report` shows a day: its sessions, conversations,
  researchers and versions, spend and voice timing.

Typed saved-image Ask turns retain `refs.scientificInput`: the accepted native source reference,
revision digest, transport digest and validated scientific descriptor. This closed, bounded JSON
receipt is written with the turn and read back unchanged; reopening never resolves it against
the current Project or substitutes a newer revision. It contains no pixels.

Table analyses (`an<n>`) and graphs (`gr<n>`) reserve IDs before publication and journal immutable
`table-derivative` revisions under their captured Project. `table_derivatives` history restores alongside
`datatables`; current source/snapshot contracts live in `docs/architecture/session-index.md`.

Evidence and Tracks publication uses strict journal writes. Disk-full, permission or
encoding failures propagate to their save owners before applying a saved event in
memory; buffers remain available for retry and the UI must not say Saved. Ordinary
conversation events retain their existing in-memory fallback. Regressions inject a
failure at the real journal append boundary and verify retry/reopen, not a replacement
recorder that bypasses the store's fallback policy.

`SessionStore.create_retained` creates an explicitly requested local-only Project
through the same journal/namespace ownership machinery without switching the live
store or resume preference. The new store is cached for background filing. Connector
ownership is recorded separately by its authorized action; a failed registration
never silently resumes or recreates an interrupted admission.

`SessionStore` and `Catalogue` accept a host `ProjectLocations` resolver. When supplied,
new journals live in their own Project folder; old journals remain in place. Reads,
switches and background filing resolve the captured session, never the active UI's
folder. The resolver retains writer leases until host shutdown, and missing locations
refuse instead of creating replacement journals. Host preferences stay in the legacy
host directory. Registry format 2 also retains the compatible session handle so an
offline folder's handle cannot be allocated again. It carries no research or grants.
This seam is not enabled in App.build until scientific and legacy artifact routing
is qualified; it is not a claim of complete portable creation or collection.

An unavailable registered folder stays in the Project list with `storageUnavailable`;
healthy Projects can still be found and read. It is excluded from last-used resume.
Global legacy result-ID allocation refuses while any registered journal is unavailable,
because treating its IDs as zero could reuse IDs in shared day storage. A failed
post-lock ownership check releases the lease without caching trusted ownership.

Opt-in portable microscopy populations keep every accepted save in an immutable
folder under their owning Project. Their journal path is origin-qualified and
relative, with the accepted manifest digest; reopening resolves that same origin
through the host location registry. Corrections and same-revision links create new
saved folders, preserving earlier accepted bytes. Legacy absolute references keep
their prior layout; a portable Project cannot silently adopt them. Background writes
require the captured owner and its writer lease, never the active workspace.

Motion-track saves use the same opt-in immutable evidence folders and origin-qualified
journal references as populations. Their points, captured image, rendered tracks,
provenance and each prior save move with the Project. Workspace recovery and inactive
Project reads share that resolver; missing/corrupt archives cannot be resaved as fresh
accepted measurements. Legacy tracks keep their current layout.

Opt-in portable bookmarks resolve the captured Project before decoding and again before publication. Records and their pictures are retained under artifacts/bookmarks; reads and Record capture use that same owner after a UI switch. Pictures carry their retained digest. Legacy bookmark paths remain unchanged.

Staged portable snapshots retain annotated and clean images under their captured Project. The index resolves the same owner after relocation. Publication retains a pending marker until durable completion; incomplete captures are never accepted results. Library/source reassociation remains unqualified and live portable activation stays off.

Staged portable volume storage retains metadata snapshots before replacements. These are history, not independently accepted findings. Restart reconciliation only changes jobs in writable owner Projects; another host’s lease leaves its running records untouched. Complete collection and live App activation remain unqualified.

With portable locations enabled, Identity’s original append-only events resolve under their Project. Reads need no runtime; second hosts cannot append while the writer lease is held. Links, observations and merged IDs retain their existing replay meaning. Legacy identity files keep their layout; this does not activate portable Projects or collect global learned examples.

Portable identity publication keeps a durable pending marker before append. Failed
publication leaves the journal uncertain: retries and fresh replay refuse, retaining
all bytes for explicit reconciliation. Removing that marker is the final acceptance
action; a crash may conservatively restore uncertainty. Background identity lifecycle
binding and reconciliation UI remain open gates: the staged adapter explicitly
refuses event-loop use, rather than blocking live frames or silently claiming a save.

`project_media.ProjectMedia` retains selected Library images/recordings with the
existing FileIntake transaction and exact origin/revision/hash references. It copies
bytes, retains known metadata, and refuses changed sources, event-loop work and
individual Record parts. Readers use retained chunks rather than host Library IDs.
Library alias/playback integration and complete capture/history collection remain
unqualified; live portable activation stays off.

`identity_io` qualifies portable identity reads and existing tool mutations on a
serialized background path. Captured Project/generation fences prevent late state
from replacing a later selection. A cancelled caller leaves its actual worker
serialized; accepted events remain in the original Project. Loading/read failures
are explicit. The shared ProjectEvents instance retains inode pins across calls.
This does not qualify complete collection or turn on ordinary portable creation.

`ProjectMedia.candidates` resolves a historical Library ID only within the captured
Project origin, returning exact accepted revisions instead of choosing a newer file.
The bounded worker refuses unreadable history. `project_media_decoder.retained_path`
verifies retained chunks and its disposable host copy before a path-based decoder
uses them. The caller owns that copy through decoder shutdown. It never registers a
global Library alias; live playback and workspace restoration remain unqualified.

The material inventory joins recorded matrix inspections to exact source revisions and file hashes. Report references remain available; conflicting dimensions do not select a preferred report. These are recorded tool facts, not independent scientific acceptance or a new content read.

The opt-in retained Stage path journals the selected origin/document/revision/digest with
its source. Source rows and original-image analysis read that exact Project revision,
never a host Library alias. The bridge uses a verified disposable file under the host
results cache, held until an acknowledged feed replacement; uncertain requests and host
stop retain ownership. Saved optics are read-only until a revision-editing path exists.
Legacy Library edit/trash commands refuse in portable Projects, and retained subjects
do not write into equal Library IDs. Overlay matching includes the exact retained
reference. Ordinary portable startup remains off pending complete collection and UI
qualification.

`source-retain` is the owner Studio intake step for selected Library media. Portable Projects copy through ProjectMedia off the event loop and journal an exact `source`/`retained` association without selecting the Stage. Request retries retain the original receipt even if the source was deleted. The captured Project and actor survive a UI Project switch; no fallback may file into another Project. Existing connector file-open uses this same step after its own authorization and intake. Global Library browsing is not newly granted.

Detached workspace reconciliation and delayed quiz replies carry the host’s ProjectLocations, preferences and catalogue. They resolve the captured Project and must not create a second legacy journal with the same session handle. Real server restoration checks exercise workspace-layout reconciliation before shutdown.

`python -m orchestrator.project_recovery --home <host> --session <handle>` inspects
an empty legacy shadow conflicting with a registered portable Project. With the
host stopped, `--preserve-empty-shadow <inspected-sha256>` moves only a two-event,
otherwise empty legacy creation into host-local project-recovery, with its original
bytes and a recovery receipt. It refuses active portable writers, changed bytes,
additional events/files and ambiguous owners. It does not merge origins, alter
portable evidence or grants, and is never invoked automatically. An interrupted
recovery preserves its prepared receipt and bytes for explicit inspection.

The Projects list counts scientific inputs through the same material projection as
Inputs, including selected generated artifacts and historical Study pins. Explicit
non-input membership is honored. An exact retained source alias is not counted
again as a Library input; same names or equal bytes do not establish that identity.
The catalogue projection runs off the event loop and creates no records.
Count preparation groups one accepted-head scan per backing store, then applies the
shared membership projection. Unreadable records leave a qualified partial input
count; live Stage-only updates cannot erase that qualification.

Staged owner startup can select an existing working folder with `--open-project`
(or `HOOKE_OPEN_PROJECT`). It verifies retained ownership/history before registering
an unknown origin and points only host preferences at the chosen Project. Colliding
legacy/portable handles and pre-existing agent permission rows refuse. No historical
actor receives access. Known-location replacement still uses explicit relocation;
immutable exports must first become an explicitly restored working copy.

Startup checks the remembered Project through the catalogue's availability state.
A moved/offline folder cannot prevent opening an otherwise available Project and
its owner recovery dialog. The unavailable locator remains listed; no replacement
journal is created for it. Explicit location recovery and ordinary opening restore
that Project. A profile with no available Project still needs startup recovery.

When every registered Project is unavailable at startup, the portable host uses normal allocation for one separate Project recovery workspace. Offline locators stay visible and their handles are never reused; no original bytes or grants change. Restart reuses that workspace. This bootstrap does not reconnect the missing Project or admit scientific work.

A Project begun with a research link records the accepted title, question, original source excerpt,
working brief, URL and request ID together in its session-started event. Reopening restores them.
Repeating the same creation after a lost acknowledgement returns the same Project. Distinct
creations may use the same URL. Previewing a link never opens a session.

The launcher's Recent Projects omits the implicit host session while its journal contains only startup
events (including the background catalog check) and its input inventory is empty. Choosing Start blank
creates an explicit Project, so it remains in Recents even without files or conversation.

## Repository-linked Projects

`create_retained` defaults to local-only. A native owner confirmation can request a new cloud-eligible Project through repository linking (ADR 0032). Neither path switches the active session or changes another Project's policy.
