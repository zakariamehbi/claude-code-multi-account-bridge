# claude-code-multi-account-bridge

One machine, two Claude accounts, one session list.

## The problem

The Claude desktop app keeps its **Code** tab session list *per signed-in
account*. Each account gets its own folder:

```
<userData>/claude-code-sessions/<accountUuid>/<orgUuid>/
    local_<sessionId>.json     one record per session (title, cwd, isArchived, ...)
    deleted_<sessionId>        tombstone written when a session is deleted
    scheduled-tasks.json       the scheduled-task list — merged too, see below
    backlog/, spaces.json      per-account — not ours
```

The transcripts those records point at are **already shared** across accounts
(they live outside `userData`, keyed by session id), so a record copied into
another account's folder is fully resumable. Only the *list* is per account.

So if you alternate between two accounts — for example when one hits its weekly
usage limit — the sidebar you see depends on which account you happen to be
signed into. Work started on one account is invisible from the other, even
though the conversation itself is right there on disk.

This tool merges those lists.

**Symptoms this fixes:** the Code sidebar is empty or missing sessions after
switching Claude accounts; sessions disappeared when you signed into your second
account; you use two Claude accounts on one Mac (a second Max or Pro
subscription for when the first hits its weekly usage limit, a work Team seat
and a personal plan) and each one only shows its own history.

**Related tools.** [claude-transplant](https://github.com/vitaliyhayda/claude-transplant)
*moves* session records to the account you are switching to, with an undo, so
one account lists each session at a time. This bridge *merges* instead: both
accounts always list every session, deletions and archive state carry across,
and nothing has to be run at switch time. Pick by whether you want one list that
follows you or two lists that stay identical.

## What it does

`sync` converges every `<account>/<org>` folder to the same set of records:

1. **Discover** the leaf folders — exactly two levels under
   `claude-code-sessions`, both directory names canonical UUIDs, both real
   directories.
2. **Union by session id**, newest copy wins (see the merge rules below).
3. **Tombstones win** — a delete on one account is a delete everywhere.
4. **Write** the winner into every folder that lacks it or holds a different
   copy, and nothing else.
5. **Report everything it could not act on** — a path it can neither read nor
   write, or a whole folder it cannot read or write, is counted, logged and left
   alone, so the plan converges instead of proposing the same impossible write on
   every run.

A missing or mistyped sessions root is an error, not "nothing to do": `sync` and
`status` both name the path and exit non-zero rather than reporting an empty,
in-sync tree.

The desktop app reads its folder when an account loads and does not watch it, so
a merged list shows up on your next account switch or app relaunch — not
mid-session.

## Install

No dependencies, no build, no install step. Python 3.9+ standard library only —
which is exactly what macOS already ships at `/usr/bin/python3`.

```sh
git clone <this repo>
cd claude-code-multi-account-bridge
python3 bridge.py status
```

## Usage

```sh
python3 bridge.py status            # what exists, and what a sync would change
python3 bridge.py sync              # dry run (the default) — writes nothing
python3 bridge.py sync --execute    # take a backup, then apply
python3 bridge.py sync --execute -v # ... with debug logging
```

Every run prints its counts — what the plan says should happen, and, when
executing, what actually happened:

```
sync (execute): leaves=2 records_seen=137 copies_written=11 records_deleted=2 tombstones_copied=2 parse_failures=0 blocked=0 blocked_leaves=0 ignored=0 id_mismatches=0
backup: ~/.claude-code-multi-account-bridge/backups/20260101T120000000000Z skipped=0
applied: copies_written=11 tombstones_copied=2 records_deleted=2 skipped=0 errors=0
```

`status` prints the same counts (as a `counts:` line) whether or not there is
anything to do — a blocked path or an unreadable folder can sit in a tree that
needs no writes at all, and "every leaf is in sync" must not hide it.

The plan line (`sync (...)`) says what *should* happen; the `applied:` line says
what *did*. Nothing the tool declines to do is ever invisible:

| Count | Line | Meaning |
| --- | --- | --- |
| `records_seen` | plan | distinct live session ids with at least one readable, parsable copy; tombstoned ids are not counted, and neither is an id whose only copies are blocked (two names differing only in case, say) |
| `copies_written` / `tombstones_copied` / `records_deleted` | both | the work itself |
| `parse_failures` | plan | records that are not a JSON object: never chosen as a winner, never deleted except by a tombstone |
| `blocked` | plan | paths that can be neither read nor written — a directory or symlink wearing a record's name, an unreadable file, one over the 8 MB cap, or one of two names for the same id that differ only in case. No write and no delete is planned for them, so the plan still converges |
| `blocked_leaves` | plan | whole account/org folders that cannot be listed, or cannot be written into (no write or execute permission). Nothing is written into them and nothing in them is deleted; the records they did yield still take part as sources |
| `ignored` | plan | names that only look like ours (`local_`/`deleted_` followed by something that is not a canonical UUID). Listed with `-v` |
| `id_mismatches` | plan | the record's own `id` field disagrees with its filename. The filename wins (it is what the app reads the folder by) and the record is still synced |
| `skipped` | applied | a write refused at the last moment because the destination changed between planning and writing, or a delete refused by a guard. The copy on disk is kept, the reason is logged, and the exit code stays 0 — nothing failed, and the next run converges |
| `skipped` | `backup:` line | a DIFFERENT counter with the same name: paths deliberately left out of the backup because they could not be read (each one logged). Not related to the `applied` one above |
| `errors` | applied | something failed outright — also makes the exit code non-zero. A copy that landed but whose mtime could not be restored counts in BOTH `copies_written` and `errors`: the bytes are there, but that copy now looks newer than every other and would win the next merge |

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | done (or nothing to do) |
| 1 | it started but did not finish cleanly — a write, a delete or the backup failed (`errors` above) |
| 2 | it could not start, or could not finish an agent command: bad `--user-data`/`--state-dir`, another run holds the lock, the state directory is not usable (not writable, or something that is not a regular file sits at the lock path), or the `LaunchAgents` directory cannot be written |
| 3 | `install-agent` / `uninstall-agent` on a non-macOS platform |
| 4 | `launchctl bootstrap` failed (the plist is removed again) |

Useful flags:

| Flag | Subcommands | Meaning |
| --- | --- | --- |
| `--user-data DIR` | `sync`, `status`, `install-agent` | override the platform `userData` directory |
| `--state-dir DIR` | `sync`, `status`, `install-agent` | override `~/.claude-code-multi-account-bridge` (backups + lock). Must be outside the sessions tree |
| `--agents-dir DIR` | `status`, `install-agent`, `uninstall-agent` | override `~/Library/LaunchAgents` |
| `-v` | all | debug logging. Counts go to stdout, every log line to stderr |

`userData` is discovered per platform and can always be overridden:

| Platform | Default |
| --- | --- |
| macOS | `~/Library/Application Support/Claude` |
| Windows | `%APPDATA%\Claude` |
| Linux | `~/.config/Claude` |

## Automatic syncing (macOS)

```sh
python3 bridge.py install-agent     # write + load the LaunchAgent
python3 bridge.py status            # ... says whether it is loaded
python3 bridge.py uninstall-agent   # unload it and delete the plist
```

claude.ai Projects live on the server, in the org of the account that made
them, so another account never sees them. The sessions a project starts on this
Mac do reach every leaf (`remoteControlSpawn.projectThreadChild`), and each
one's CLI transcript (`~/.claude/projects/<folder>/<cliSessionId>.jsonl`) names
its project (`<project id="chan_…">`, `Project: "<name>"`). So every project
becomes a manual sidebar section with that name, holding its sessions, in every
account/org: in `claude_desktop_config.json` and in the window's Local
Storage, both only while the app is quit. The window's own store
(`dframe-store`: `codeSidebarByScope`, `customGroupsByScope`) wins over its
`LSS-persisted.dframe-*` copies and the config on load, so all three get it.
The signed-in org's sidebar is also synced to claude.ai
(`/api/claude_code/organizations/<org>/user_settings`) and the server copy
wins there, so for that org make the sections in the app (sidebar tools or
by hand) with the project's exact name: the mirror reuses a manual section
with that name instead of adding its own.

The sidebar hides a project's sessions (`remoteControlSpawn.projectThreadChild`)
because claude.ai lists them under the project. Only the org that has the
project keeps that mark; every other org's copy of the record drops it, so the
sessions show (and fill the mirrored sections) there. Which org a project
session belongs to is kept in `project-thread-homes.json` in the state dir.

Outside the project's org a project session is also titled like its claude.ai
thread (its own session's title, else that of the session that spawned it),
with the project's emoji in front; the sections carry the emoji too. A title
typed in the app (`titleSource: "user"`) is kept. In the state dir:

- `project-emojis.json`: `{project id: emoji}`; a project not listed gets one
  from a fixed palette.
- `project-thread-titles.json`: `{claude.ai session id: title}` of every
  thread's session. Only a browser signed in to the project's account can read
  them (`GET /v1/code/channels/<project id>/threads`, `bound_sessions[].title`),
  so refresh it from there when new threads appear; until then a new session
  keeps its own title, with the emoji in front.

When one thread handed out several jobs (each its own local session), its
sessions lead with a job label, `🌱 Enable FinanceKit · Fix production audit
findings`: from `project-job-labels.json` (`{session id: label}`) if set, else
the first words of the coordinator's note that started the session.

Rename the app-made sections (see above) when an emoji changes, before the
bridge next runs with the app quit, or it adds sections under the new name. The section id is derived from the project id, and its name follows the
project's newest session. A session you file elsewhere stays there;
a mirrored section you delete comes back while its project has sessions. What
each session belongs to never changes, so it is read once and kept in
`project-threads.json` in the state directory; a project session that never
ran (no `cliSessionId`) has no transcript and stays unfiled.

`install-agent` writes
`~/Library/LaunchAgents/com.claude-code-multi-account-bridge.plist` with
`WatchPaths` on the sessions root, **every account folder** and every current
leaf folder, `ThrottleInterval 5` and `StartInterval 10`, running
`/usr/bin/python3 <repo>/bridge.py sync --execute --if-changed`. Every 10 s the
job checks a cheap fingerprint (folder and file mtimes, which account the app has
loaded, whether it is running) and exits at once when nothing moved; otherwise,
and at least once a minute regardless, it does a full sync. That is what notices,
within seconds, an account switch (which writes nothing to disk) and the app
quitting (the moment held-back writes can land). `--if-changed` also keeps the
logs to runs that actually did something, and trims each log to its newest
512 KB once it passes 5 MB. All three levels are watched because launchd fires on a change
to a watched folder's *own* contents: a new account shows up as a change to the
root, but a new **org** folder under an account that already exists only shows
up as a change to that account folder. `sync` re-discovers leaves on every run
regardless, and re-running `install-agent` refreshes the watch list. Logs land
in `~/Library/Logs/com.claude-code-multi-account-bridge.{out,err}.log`.

The agent does **not** run the script from your checkout. launchd starts
`/usr/bin/python3` without the privacy grants your terminal has, so a script
under `~/Documents`, `~/Desktop` or `~/Downloads` fails with `Operation not
permitted` on every run (measured). `install-agent` therefore copies `bridge.py`
into `~/.claude-code-multi-account-bridge/` and points the job there. After you
pull a new version, run `install-agent` again to refresh that copy.

Those two log files are **append-only and never rotated** — launchd does not
rotate them and neither does this tool. A quiet run writes one line, so they
grow slowly, but if you leave the agent installed for months, truncate them
yourself (`: > ~/Library/Logs/com.claude-code-multi-account-bridge.out.log`) or
add them to a `newsyslog.d` rule.

`status` also reports the agent, and checks **both** halves: whether the plist
is on disk and whether launchd actually has the job. A plist that is present but
not loaded does nothing while looking installed, and a job launchd holds with no
plist on disk will not come back after a logout — that one reads `not loaded
properly - launchd has the job but there is no plist at ...`, because it is a
broken install, not a working one. Away from macOS there is no launchd to ask, so
the answer is `unknown` rather than a verdict.

## Merge rules

For each session id found in any leaf folder:

1. **Newest `mtime` wins.** Archiving a session rewrites the file — bumping its
   mtime — without necessarily bumping `lastActivityAt`, so mtime is the
   primary key. That is what makes "archived on one account" propagate to the
   other.
2. **Tie on mtime → larger `lastActivityAt`.**
3. **Still tied → larger SHA-256 of the file bytes.** Pure determinism: the
   same tree always yields the same answer, whatever order the folders were
   read in.
4. **A tombstone anywhere wins over everything.** `deleted_<id>` in any folder
   removes `local_<id>.json` from *every* folder and is copied byte-for-byte
   into every folder that lacks it. Session ids are UUIDs and are never reused,
   so a delete is final.
5. **A record that does not parse as a JSON object is never chosen** — it is
   reported on stderr and counted in `parse_failures`. It is never deleted
   *except* by a tombstone: a tombstone is a decision about the session, not
   about the bytes, so `deleted_<id>` removes an unparsable `local_<id>.json`
   like any other. If another folder holds a valid copy of that id, the valid
   copy replaces it.
6. **Case is identity, but the name on disk is the address.** `local_<UUID>.json`
   and `local_<uuid>.json` are the *same file* on a Mac's default filesystem and
   *two files* on a case-sensitive one, so ids are compared lower-cased while
   every path is built from the name the folder actually listed. If one folder
   really does hold two names for one id — only possible on a case-sensitive
   volume — there is no way to know which one the app reads, so both are counted
   in `blocked` and neither is touched.
7. **Converged means zero writes.** Winners are written with the winner's
   mtime, so a second run finds nothing to do.

## Scheduled tasks

The Code tab's scheduled tasks are listed per account too, in
`scheduled-tasks.json` next to the session records. The prompt each task runs
(`~/.claude/scheduled-tasks/<id>/SKILL.md`) is shared, but a task created on one
account never shows, and never runs, on the other. `sync` merges that list:

- **Union by task `id`.** The task body comes from the newest file; `lastRunAt`
  and `lastScheduledFor` take the newest value across copies, so a run on one
  account is not treated as missed on the other.
- **Deletes carry across.** After each `--execute` run the task ids every folder
  holds are saved to `~/.claude-code-multi-account-bridge/scheduled-tasks-base.json`;
  a task that was in a folder and is gone now was deleted in the app, and is
  removed everywhere. With no saved state yet, nothing counts as deleted.
- **The signed-in account waits for the app to quit.** The app keeps the list in
  memory and rewrites the whole file from it, so a file written under it would be
  overwritten. The folders of the account in `config.json`'s
  `lastKnownAccountUuid` are written only while the app is not running
  (`held_back` on the `scheduled tasks:` line); every other account's folder is
  kept current, so it is right the next time that account loads.
- A folder with no `scheduled-tasks.json`, or one in a shape this tool does not
  recognise, is left alone.

## Everything else that is per account

Beyond the session list and scheduled tasks, `sync` mirrors every other piece of
per-account state that is yours rather than the server's:

| What | Where | How |
| --- | --- | --- |
| Messages queued but not sent yet | `<leaf>/waiting-input/` | every file mirrored; newest wins; a file the app consumed is removed everywhere, so it is never sent twice |
| Cowork memory | `<leaf>/memory/` | same as above |
| The Cowork tree | `local-agent-mode-sessions/<account>/<org>/` | the same records, tombstones, scheduled tasks and folders, when the tree exists |
| Sidebar sections (pinned, routines, grouping, collapsed) | `claude_desktop_config.json` `dframe-code-sections` | one layout for every account/org |
| Which section each session is filed under | `claude_desktop_config.json` `dframe-group-scopes` | one filing for every account/org |
| claude.ai Projects (beta) | sessions a project started, named by their CLI transcript | one sidebar section per project in every account/org (see below) |
| Per-account UI flags and Cowork model fallback | `claude_desktop_config.json` | per key |
| Session presets (environments) | `ccd-session-presets.json` | union by `id`, newest `lastUsedAt` wins; written while the app runs; a delete stays in its account (delete it in each) |
| MCP tool toggles | `mcp-user-tool-toggles.json` | merged as a set; removals carry across |
| Environments the window shows | Local Storage `persisted.ccd-session-presets.<account>` | union by target folder, newest `lastUsedAt` wins; only while the app is quit; needs `brew install leveldb` |
| The window's sidebar order | Local Storage `LSS-persisted.code-projects-order.<account>`, the environments list, `dframe-store` collapsed groups and rows | one account leads (see below); only while the app is quit |
| Starred environments, display settings (code font size and the other editor preferences, chat font, focus view, links in the preview) | Local Storage `epitaxy-starred-environment-ids`, `epitaxy-editor-prefs`, three `LSS-` keys | the leading account's; a setting it never touched keeps this account's value; only while the app is quit |
| Unread marks and unsent text drafts of local threads | Local Storage `epitaxy-unread-v1`, `composer-draft:epitaxy-local_*` | both ways, against what each account held after its last sync (`thread-marks.json` in the state dir, mode 0600: it holds drafts); read or sent in one is cleared in the other; only while the app is quit. Unread marks of archived threads and drafts with attachments stay where they are |

**One sidebar order.** Put `{"account": "<uuid>"}` in `sidebar-leader.json` in
the state dir and that account's order wins: whenever another account is
loaded and the app is quit (the account switcher runs `sync` right after the
swap), its folder/project groups, environments and collapsed groups/rows are
put in the leader's order, read from the leader's saved Local Storage
(`~/.claude-desktop-accounts/accounts/<uuid>/Local Storage`, or
`"saved_logins"` in the same file). What only the other account has keeps its
place after the leader's. How Pinned, Scheduled and the session list are
grouped, sorted, shown and collapsed follows too. claude.ai keeps a copy of
those per org that wins on load, so the bridge also sets the mark the app uses
for an edit not uploaded yet (`ccd-sync-pending:ccd/dframe-store`): the window
then keeps the local sidebar and uploads it. A sidebar edit made for that org
on another computer and not yet seen here is overwritten in that case. The
editor preferences are synced the same way and get the same mark. Without
`sidebar-leader.json` none of this, unread marks and drafts included, runs.

The leaf folders follow the scheduled-tasks rule: the loaded account's folders
wait until the app quits. `claude_desktop_config.json` and
`mcp-user-tool-toggles.json` are rewritten whole by the running app, so **they
are only written while the app is not running** (`held_back` on the `app files:`
line). `ccd-session-presets.json` is written at once: the app re-reads it on
every access and saves only the loaded account's key. A preset missing from one
account never counts as deleted there: the app's window can save a stale list
for the loaded account (it cut one account to 2 of its 20 environments once,
and the bridge then removed the 18 everywhere). Each file is copied to
`backups/<timestamp>/app-files/` first, keeping the file's own indentation.
They carry no timestamps, so the account whose value changed since the last
`--execute` run wins; with no change on record, the account the app last loaded
wins. Only the keys listed above are touched; every other key in those files is
left exactly as it was.

The app's window reads `ccd-session-presets.json` only the first time an
account loads; after that it shows its own copy in Local Storage (a LevelDB the
running app locks) and only writes the file. So the environments an account
picks up from another one appear after the app is quit once: the bridge merges
every account's list (and the file's) into each account's Local Storage key,
after copying the LevelDB to `backups/<timestamp>-changes/`. A local
environment whose folder no longer exists stays with its own account. The
`local storage environments:` line shows `held_back` while the app runs.

## Safety

- **Dry run is the default.** `sync` alone only reports; writing needs
  `--execute`. A dry run takes no lock and creates no state directory — it is
  the one command that still works while something else holds the lock, which
  is how you find out what is going on.
- **A backup precedes the first write of a run.** Once a day the whole tree
  (`claude-code-sessions`, or the Cowork tree) is copied to
  `~/.claude-code-multi-account-bridge/backups/<UTC timestamp>/`, keeping the
  newest 3; every other run that writes copies just the files it is about to
  overwrite or remove to `backups/<UTC timestamp>-changes/` (same relative
  paths, newest 200 kept), app-wide files included. Every copy keeps the file's
  bytes and exact mtime. (A full copy per run was ~100 MB and kept only minutes
  of history on a busy day.) No backup is
  taken for a dry run, or when there is nothing to do. Anything this tool already
  reported as **unreadable** — a record, a whole account/org folder, or a
  directory wearing a record's name that cannot be read either — is left out of
  the copy, named in the log and counted as `skipped` on the `backup:` line — otherwise a single
  unreadable record would fail the backup, and so the whole run, on every run for
  ever, which is the opposite of the "report it and step around it" rule those
  paths exist for. **Any other copy failure stops the run:** it removes the
  half-written backup, applies nothing and exits non-zero.
- **A symlink in the backups folder is not a backup.** One named like a
  timestamp is never chmod'd, never deleted and never counted against the
  newest-10 ring.
- **A lock file** (`~/.claude-code-multi-account-bridge/bridge.lock`) stops
  overlapping `--execute` runs; a second run exits 2 and names the file and the
  pid holding it. The pid is written into `bridge.lock.<pid>.tmp` first and the
  lock is claimed by hard-linking that file into place, so the lock is taken in
  one atomic step and is never visible without its owner's pid inside it. A lock
  whose owning process is **still alive is never stolen**. A lock left behind by
  a killed run — its pid gone, or no pid ever written — is reclaimed once, with a
  warning saying so, and only if it is still the very same file that was judged
  stale. On the way out a run removes **only the lock it claimed itself**, so it
  can never delete a lock that belongs to somebody else. If something that is not
  a regular file sits at that path, the state directory is reported as unusable
  rather than guessed about.
- **Writes are atomic** — temp file in the *destination folder* (so the rename
  cannot cross filesystems), then `rename`, then the winner's mtime is restored
  and the folder is flushed. A reader never sees a half-written file, and an
  existing destination keeps its permission bits.
- **The destination is re-checked immediately before the rename.** If the app
  wrote a newer copy in the meantime, that copy is kept, the write is refused
  and counted in `skipped`. Overwriting it would also have stamped the older
  copy's mtime on it, hiding the loss from every later run. To be honest about
  it: that check **narrows** the window, it cannot close it — there is no atomic
  "replace only if unchanged" here, so a copy written in the last sliver between
  the check and the rename is still lost. The window is microseconds wide, and
  the backup from the same run is the way back.
- **Symlinks are never followed and never written through.** A symlinked
  account or org folder is skipped during discovery; a record or tombstone path
  that is a symlink is counted in `blocked` and no write or delete is ever
  planned for it. Same for a directory wearing a record's name, and for a copy
  that cannot be read — an unreadable copy additionally blocks *every* write of
  that session id, since a copy we cannot read might be the newest one.
- **A folder it cannot use is stepped around, not fought.** An account/org
  folder with no read permission is never read from and never written into; one
  with no write (or execute) permission is still read — it may hold the newest
  copy of a session — but nothing is written into it and nothing in it is
  deleted. Both are counted in `blocked_leaves` and named in the log on every
  run. Without this the plan could never converge, which meant a full backup and
  a fresh temp file on every single run.
- **Nothing else in the session folders is touched.** Only `local_<uuid>.json`,
  `deleted_<uuid>`, `scheduled-tasks.json`, `waiting-input/` and `memory/` are
  read or written. `backlog/`,
  `spaces.json` and any other file in those folders are left exactly as they
  were — bytes and timestamps.
- **What the tool removes, exhaustively.** In your session folders: a
  `local_<uuid>.json` superseded by a tombstone, and nothing else — the guard
  is re-checked at delete time, on the filename. Plus its own leftovers: stale
  `.bridge-tmp-*` files in **every** folder it read, not only the ones it is
  about to write to (only regular files with that exact prefix, never a
  directory or symlink, and only on a `sync --execute` run, which is the only
  one holding the lock — a dry run and `status` sweep nothing). That sweep runs
  before the backup and even when there is nothing else to do, because a
  converged tree is exactly where a leftover would otherwise sit for ever.
  Then: backups past the newest 10 (never a symlink), the lock file it claimed
  itself, and — on `uninstall-agent` — its plist.

## Troubleshooting

**`another run is already running (pid 1234, lock file ...); delete it if you are
sure no run is in progress`** — exactly what it says, and the message names the
file. Two ways to get it:

- A run really is in progress. Wait for it. `sync` (dry run) and `status` work
  regardless: they take no lock at all.
- **A pid that has been reused.** A killed run leaves its lock behind; the lock
  is normally reclaimed automatically, because the pid inside it belongs to
  nothing any more. But pids get recycled, and if that number has since been
  handed to some *unrelated* process, the lock looks alive and stays alive. There
  is no way to tell the two apart from the outside — a pid is all the lock has —
  so the tool refuses rather than stealing a lock that might be live. Check that
  no `bridge.py` is running (`ps ax | grep bridge.py`) and delete the file the
  message named:

  ```sh
  rm ~/.claude-code-multi-account-bridge/bridge.lock
  ```

**`cannot use the state directory ... exists and is not a regular file`** —
something other than a lock file (a folder, a symlink) is sitting at
`~/.claude-code-multi-account-bridge/bridge.lock`. The tool will not delete it:
move it out of the way yourself, or point `--state-dir` somewhere else.

**`blocked_leaves=1` and a warning naming one of your account folders** — that
folder's permissions stop the tool reading it or writing into it. Everything else
still converges. `chmod u+rwx` on the folder if you want it included; otherwise
it is left alone, run after run, and said so each time.

**`blocked=N`, drift `none`** — there is nothing to do *and* something the tool
declined to touch (a directory or symlink wearing a record's name, an unreadable
file, a record over the 8 MB cap). The counts line names the count on every run
and each path is logged; nothing will be written to or deleted at those paths
until you resolve them by hand.

**`skipped=N` on the applied line, exit 0** — the desktop app wrote a newer copy
of a record between the plan and the write, so that copy was kept and the write
was dropped. Nothing failed, and the next run (or the next `WatchPaths` trigger)
converges. The reason is logged for each one.

**`not loaded properly - launchd has the job but there is no plist at ...`** —
run `python3 bridge.py install-agent` again; it rewrites the plist and reloads
the job.

## Platform notes

The `sync` and `status` commands work anywhere a Claude `userData` directory
exists (macOS, Windows, Linux). The automation is macOS-only for now, because it
is a launchd LaunchAgent; `install-agent` refuses to run elsewhere. On Windows
or Linux, call `bridge.py sync --execute` from Task Scheduler, a systemd timer,
or cron.

## Uninstall

```sh
python3 bridge.py uninstall-agent            # unload + delete the plist
rm -rf ~/.claude-code-multi-account-bridge   # backups, lock file, the agent's copy of bridge.py
rm -rf <this clone>
```

Nothing else is installed anywhere. Records already merged into your account
folders stay there — they are ordinary session records, and the app treats them
as its own.

## Not in scope

- claude.ai chat history (server-side, and genuinely per account).
- Sign-in material: `config.json` device tokens, `ant-device-registry.json`,
  `remote-control-state.json` identities. Copying these would break sign-in.
- What the app re-downloads per account: plugin and skill manifests (`rpm/`,
  `skills-plugin/`), `plan-usage-history.json`.
- The bypass-permissions settings (`bypassPermissions*ByAccount`): a safety
  consent and an org gate, not a preference.
- `archived-sessions.idx`: a cache the app rebuilds from the records' own
  `isArchived` (it matches them exactly).
- Live refresh of a running app.

## Development

```sh
/usr/bin/python3 -m unittest discover -s tests -v   # 3.9, as macOS ships it
python3 -m unittest discover -s tests -v            # whatever is newer
```

The merge is pure: `discover_leaves` → `read_leaf` → `plan_sync` → `Plan` →
`apply_plan`. `plan_sync` touches no filesystem, so most of the suite asserts on
plan objects directly. Tests build synthetic trees under a temp directory and
never read a real Claude directory; `launchctl` sits behind an injectable
runner and is never executed by a test.

## License

MIT — see [LICENSE](LICENSE).
