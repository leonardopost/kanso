# kanso — maintainer guide

Audience: whoever owns the framework repository. Operator-side procedures are the shipped
skills; this is the other side. `AGENTS.md` holds the standing rules for changing the
package; this page holds the process around them.

## 1. Repositories and roles
| repository | contains | agent instructions | skills |
|---|---|---|---|
| **framework** (`kanso`) | package, tests, docs, shipped skills and templates | `AGENTS.md` (the standing rules for changing the package) | `skills/` (maintainer: `kanso-release`) |
| **project** (any directory, optionally inside a git repository, holding a workspace) | `kanso.toml`, hypotheses, data, state; optional `kanso_ext/` | rendered `AGENTS.md` | linked from the installed package (`kanso skills sync`), incl. `kanso-upstream` |

A project depends on the framework with `uv add kanso` (a release) or `uv add --editable
<path-to-checkout>` (local development). `kanso doctor`'s `install` check says which — `package`
or `editable` — and from where.

## 2. Development loop
1. Change the framework in its checkout; `uv run pytest` (coverage ≥85%), `uv run ruff
   format --check`, `uv run ruff check`, `uv run mypy src`.
2. Try it from a project with an editable install; the demo workspace — `kanso init demo
   --demo` and the first-run sequence in `README.md` — is the smoke test, and it must stay
   green with every `KANSO_*` and vendor variable unset.
3. Conventional commit on a `feat/`, `fix/`, `docs/` or `chore/` branch; PR; CI (macOS
   arm64 + Linux x86_64, Python 3.12/3.13) must be green. Each job sets `UV_PYTHON` to its
   Python, which outranks `.python-version`, so every uv command of the job runs on it;
   step 1's commands, run in a checkout, take 3.12 from that file. CI runs on a push to
   `main` and on a pull request against any base, never on a branch push, so each commit
   runs the matrix once: a branch is tested when it has a PR (a draft will do), and a new
   push to the PR cancels the run it replaces. A PR stacked on another branch is tested
   against that branch; GitHub retargeting it to `main` starts no run, so push to it —
   merging `main` in will do — before it merges.

The suite is offline in its entirety: no test reaches a vendor, a broker or a model, and
there is no `tests/live/` tree and no `live` marker to select one with. **Credentialed
acceptance is a maintainer-driven CLI run, recorded in the pull request** — an adapter
change is driven by hand against the live vendor or the paper account with the shipped
commands, and the commands, what they printed and what was found go in the PR body, where
the M5 and M7 bodies are the precedent. A test that needed a credential to collect would be
a test CI never runs and a promise nobody keeps.

## 3. Prototype in a project, promote to the framework
Capabilities are prototyped as **workspace extensions** (`kanso_ext/`, same interfaces as
built-ins: `Construct`, `Loader`, `register_custom_type`, `ExecutionClientSpec`, and the data
and broker adapter protocols) and moved upstream with the `kanso-upstream` skill (copy, real
tests, branch, PR with the workspace evidence). `Gate`, `Objective` and a screen's measure
are the three exceptions to prototyping: no workspace registry reads any of them — the toolbox
a plan is drawn from and judged by, and the measures a screen measures by, are the package's
own libraries — so `PROVIDES` refuses all three kinds and one is written here from the start. Built-in additions land in
`src/kanso/criteria/library/` (gate/objective YAML + `impl`), `src/kanso/screen/library/`
(measure YAML, its implementation in `kanso.screen`),
`src/kanso/classify/constructs/`, `src/kanso/data/loaders/`, `src/kanso/data/types/`,
`src/kanso/data/adapters/<vendor>/` or `src/kanso/nautilus/adapters/<broker>/`, each with
tests and a line in `docs/`. `docs/extensions.md` is the interface reference for both sides.
Anything found in use without a checkout goes to the issue tracker with `kanso doctor
--report`.

## 4. Releases (skill `kanso-release`)
- Semver. Patch: fixes. Minor: features, new gates/loaders, `nautilus_trader` range bumps,
  schema migrations (additive). Major: incompatible schema/CLI changes.
- A release = version bump (`pyproject.toml`, `kanso.__version__`), `CHANGELOG.md` entry
  (one line per change, no prose), tag `vX.Y.Z`; CI publishes to PyPI on the tag.
- Publishing is by **trusted publishing**: `publish.yml` requests an OIDC token and stores no
  credential. The index-side registration is done once and must match the workflow exactly —
  repository `leonardopost/kanso`, workflow filename `publish.yml`, environment `pypi`. A
  mismatch in any of the three fails the upload with an authentication error that looks like
  a missing secret; check the registration before touching the workflow. A failed publish
  uploaded nothing: fix and re-run the job, never retag.
- `nautilus_trader` range: bump in a minor release only after the demo e2e and the parity
  tests pass on the new version; note wheel/OS constraints in the changelog. Strategy
  versions pin the engine they were certified under; operators re-certify to move.
- The US equity closures coverage reads, `kanso.data.closures.US_EQUITY`, are stated to a
  date, its `last`, and past it every day reads as open again, so a chunked series refuses
  at every weekend its chunks' edges meet. Extend the table before that date comes within a
  year: the closures the exchanges have published and any day closed by order, from the two
  requests `tests/data/catalog/fixtures/us_equity_sessions.txt` records, re-recorded with
  them rather than edited, so the suite holds the table to the source day by day. A day closed
  by order, and an early close the exchanges' rule does not name, also go in
  `US_EQUITY_ORDERED`, the days no calendar published ahead of them named, which a forecast's
  panel names as full sessions to every origin before them; the closures test holds the table
  to the exchanges' holiday rule and fails on a closure that is in neither.
- Its early closes, `US_EQUITY_EARLY_CLOSES`, run to the same `last` and are extended with
  it. Measure every session since the record's last span from SPY's 1m bars, with the request
  and the rule `tests/data/catalog/fixtures/us_equity_early_closes.txt` states — an early close
  is a session whose bars opening 13:15 to 15:59 carry under a tenth of the volume of those and
  the bars opening 09:30 to 12:59 together — append the span, its early closes and its
  requests to the record, re-record its `[upcoming]` block, and append the published early
  closes up to the new `last` to the table. A span whose full days and early closes do not
  fall either side of that tenth is a change of method, argued in the pull request; the cut is
  never moved to fit, and nor is the window. Its start, 13:15, was set on one session, as the
  record says: 2026-11-27, the one early close measured since SPY's minutes began carrying the
  trading after an early close's 13:00 bar, whose share read from 13:01 is above the tenth.
  `uv run pytest tests/data/catalog/test_closures.py` holds the table to
  the record and to the exchanges' rule — the day after Thanksgiving, Christmas Eve and July 3,
  each where it is a session — in both directions, so an early close the rule does not name
  is added to the test's exceptions, and to `US_EQUITY_ORDERED`, with the record's evidence
  for it.
- Schema changes ship with a migration `src/kanso/state/migrations/NNNN_name.sql`, numbered
  after the newest; the package's schema version follows from the newest migration file and
  nothing is bumped by hand. `tests/state` applies every migration after version 2 over
  `tests/state/fixtures/state_0_7_0.sql`, a `state.db` the 0.7.0 demo wrote with rows in
  hypotheses, runs, cards and events, because a fresh file proves only that the SQL parses.
  The file is what `sqlite3.Connection.iterdump()` printed, not a `sqlite3 .dump`: the CLI
  shipped with SQLite 3.50 writes a value holding a newline as `unistr(...)`, which the
  3.45 that CI's interpreter links does not have. Its header records the command and the
  SQLite it was measured to load under; re-record it with that command, never edit a row.
  The version a database is at is `PRAGMA user_version` in
  `state.db`, which is what `migrate` advances and `doctor` guards — not the `schema_version`
  key `init` writes to `kanso.toml`, which is read by nothing. `kanso migrate` applies them,
  and every other command refuses a database behind the package with exit 2 rather than
  migrating it behind the operator's back. A database *ahead* of the package — an operator
  who downgraded — is refused the same way, by name and by how far, because applying this
  package's writes to a shape a later one wrote is how a downgrade corrupts a workspace
  rather than merely failing. The command
  layer, `doctor` and the daemon entry point a service unit starts all check both
  directions. Downgrading across a migration is still unsupported; what changed is that
  trying it is refused rather than silently permitted, and a release whose migrations are
  not additive should still say so in the changelog.
- Skills and templates ship inside the wheel; a release changes them for every workspace at
  the next `kanso skills sync` / `kanso init`.

## 5. Documentation governance
`docs/` and the tests are the reference; there is no separate specification and no build
document. Changing behaviour = changing the relevant `docs/` page and the tests in the same
PR; the PR body states why. No decision logs, deviation logs, backlogs or design notes are
kept in the repository. A known limitation is stated on the `docs/` page that documents the
behaviour it limits, beside that behaviour. It says what this version does instead —
refuses, approximates, skips or gets wrong — and gives the measurement, dated, where there is
one; never what someone intends to do. A test pins it like any other statement on the page.
Nothing points at a row, an issue or a list kept elsewhere for it. Closing one changes that
page, its tests and the `CHANGELOG.md` line in the same PR.

Every command a page shows must have been run, and the output pasted rather than composed.
If a page and the code disagree, the code is what happened: fix the page, or fix the code
and say so, but do not document the version you would have preferred.

## 6. Running the research daemon as a service

`kanso research start` detaches a supervisor and returns. The supervisor takes an exclusive
lock on `runs/daemon.pid`, writes its pid there, and starts one worker process per lane the
envelope allows plus the monitor; `kanso research stop` signals it and everything is left
exactly where it was, so the next start resumes the open runs before it takes new work. A
lane or the monitor that dies while the daemon runs is the supervisor's to start again, with
a backoff of its own and a `lane_died` or `monitor_died` event for each death, so the
restart policies below are for the supervisor alone.

A service manager already provides detachment, restart and log capture, and it can only
supervise a process it owns. So a unit does **not** run `kanso research start`: it runs the
supervisor in the foreground, which is the same code `start` detaches.

```bash
"$(uv tool dir)"/kanso/bin/python -m kanso.research serve /path/to/workspace
```

The interpreter is the one that owns the install — for `uv tool install kanso`, the path
above; for a project venv, that venv's `python`. The workspace is the argument, not the
working directory, so the unit's `WorkingDirectory` is a convenience and not a requirement.
The supervisor exits `0` when it is asked to stop and non-zero when it could not run at all,
which is what makes both restart policies below behave.

### systemd (Linux), one unit per workspace

`~/.config/systemd/user/kanso-alpha.service`:

```ini
[Unit]
Description=kanso research daemon (alpha)
After=network-online.target

[Service]
Type=exec
WorkingDirectory=/home/you/kanso/alpha
ExecStart=/home/you/.local/share/uv/tools/kanso/bin/python -m kanso.research serve /home/you/kanso/alpha
Restart=on-failure
RestartSec=30
KillMode=mixed
TimeoutStopSec=60

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now kanso-alpha
journalctl --user -u kanso-alpha -f
loginctl enable-linger "$USER"        # so it keeps running when you log out
```

`KillMode=mixed` sends `SIGTERM` to the supervisor alone, which is what lets it terminate
its own children with the one grace it gives them all — a worker kills the card it is
watching, starts nothing more, leaves its run open and exits — and kills whatever is left.
The default `control-group` also works, because a worker treats a `SIGTERM` of its own the
same way, but it takes the ordering away for nothing. `TimeoutStopSec` must stay above that
grace so a lane still waiting on a model is killed by the supervisor rather than by
systemd.

`Restart=on-failure` does not restart after `kanso research stop`, because a clean stop
exits `0`. It does restart a crash, and that is safe: the lock is released when the kernel
closes the dead process's file, so the leftover pid blocks nothing and the new supervisor
resumes the open runs.

### launchd (macOS), a LaunchAgent

`~/Library/LaunchAgents/com.kanso.alpha.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.kanso.alpha</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string>
    <string>-i</string>
    <string>/Users/you/.local/share/uv/tools/kanso/bin/python</string>
    <string>-m</string>
    <string>kanso.research</string>
    <string>serve</string>
    <string>/Users/you/kanso/alpha</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/Users/you/kanso/alpha</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <dict>
    <key>SuccessfulExit</key>
    <false/>
  </dict>
  <key>ThrottleInterval</key>
  <integer>30</integer>
  <key>StandardOutPath</key>
  <string>/Users/you/kanso/alpha/runs/service.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/you/kanso/alpha/runs/service.log</string>
</dict>
</plist>
```

```bash
plutil -lint ~/Library/LaunchAgents/com.kanso.alpha.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.kanso.alpha.plist
launchctl print gui/$(id -u)/com.kanso.alpha
launchctl bootout gui/$(id -u)/com.kanso.alpha
```

`caffeinate -i` is what `kanso research start` already does for you on macOS, and it belongs
in the unit because launchd holds no power assertion of its own: a host that idle-sleeps
does no research. It is safe as the first argument because `caffeinate` execs the utility in
the process it was given and forks a child to hold the assertion — so the pid launchd tracks
is the supervisor itself, and launchd's signal reaches it directly rather than a wrapper
that might not pass it on.

`SuccessfulExit=false` restarts on a non-zero exit only, which gives the same split as
systemd: `kanso research stop` really stops the service, and a crash brings it back.

### What both get wrong if you are not careful

- **A workspace that cannot start will loop.** A workspace with no `envelope.yaml`, one
  whose lock another daemon already holds, or one where a lane or the monitor of a daemon
  that is gone still runs, exits the supervisor `1` with a traceback; the restart policy
  starts it again, and the throttle is the only thing keeping it to twice a minute.
  `kanso doctor` names the first two and `kanso research status` the third, which
  `kanso research stop` ends; fix the workspace rather than the unit.
- **Run `kanso doctor` before enabling the unit, and after every upgrade.** The CLI refuses
  a state database behind or ahead of the package's schema (exit 2, remedy `kanso migrate`),
  and the supervisor entry point checks the same thing before it takes the lock or spawns
  anything — so an un-migrated workspace exits the supervisor with the one sentence that
  explains it, and the restart policy loops on that sentence until you migrate.
- **Stop the daemon before you upgrade kanso, and start it after.** A running supervisor
  keeps the code it started with, while a lane or the monitor it starts again — after the
  OOM killer, a crash — imports the new, and the two need not agree: a new kanso with a
  migration refuses the store until it is migrated, and from 0.14 a lane and the monitor
  take their supervisor's pid on the command line, which a supervisor started under an
  earlier kanso does not give them. Either way each child it started again would exit `1`
  with a traceback and come back on a wait that doubles to five minutes, until the daemon
  was restarted. A certification or a demotion the daemon runs in a child process opens
  `state.db` without the schema check, so one started by a daemon left running across an
  upgrade, before `kanso migrate`, can fail reading a column the store does not have yet (an
  `IndexError`, reported as the child's failure) where the CLI refuses with `kanso migrate`
  as the remedy. Stop the service, or run `kanso research stop`; upgrade; run
  `kanso doctor`; then start it.
- **One daemon per workspace, and the lock is what says so.** A hand-run `kanso research
  start` and a running unit cannot coexist: whichever is second refuses, the CLI with exit 2
  and the bare supervisor with a traceback and exit 1.
- **`kanso research stop` stops the service** — and a restart-always policy would start it
  straight back. Use the service manager to stop the service and the CLI to stop a daemon
  you started by hand.
- **The logs are in two places.** The supervisor's own stream goes wherever the unit sends
  it — the journal, or the file the plist names — while its children's streams go to
  `runs/daemon.log` inside the workspace, which is gitignored and never rotated. Watch its
  size on a host that runs for months.
- **No credentials in the unit.** kanso resolves every key at the moment of use from the
  workspace `.env` and then the ambient environment, so a unit needs no `Environment=` line
  and should not have one — `systemctl show` prints them. If the ambient environment is
  genuinely where a key must live, use `EnvironmentFile=` and a mode-0600 file.
- **The lane count comes from the envelope, which was measured once.** The supervisor reads
  `envelope.yaml` as last detected and does not re-detect at startup, so a host whose cores
  or memory changed keeps the old plan until `kanso env detect` runs again; `kanso doctor`
  warns that the host changed since detection.
