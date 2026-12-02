# Testing

Steam Deck: `python3 -m unittest discover -s tests -p test_steamdeck.py -v`
checks isolated home installation, private credentials, authenticated live
journals, update rollback, removal/reinstall and data preservation. Set
`ELITELAB_TEST_SYSTEMD=1` to additionally exercise a temporary, uniquely named
real Linux user service through startup, Settings restart, forced crash recovery
and stop. This never changes the player's installed service. Run
`node tests/connection.mjs` and `node tests/steamdeck-browser.mjs` for heartbeat
timeouts and a real authenticated mobile browser session. Synthetic screenshots
and server output go to `artifacts/steamdeck`. See [Steam Deck](STEAM-DECK.md)
for the separate, still-unverified hardware acceptance checklist.
`test_steamdeck_package.py` rejects incorrect runtime checksums, traversal and
external symlinks, and verifies deterministic package metadata. The dedicated
Steam Deck CI job builds the pinned runtime archive and runs
`scripts/smoke_steamdeck.py` against that exact artifact with a unique real user
service. Recovery tests include injected disk failures, Ctrl+C, a killed installer,
partial rollback retries, corrupt settings and concurrent management. The package
smoke verifies that resetting the login invalidates both bearer tokens and cookies.

Native Rhino HUD: `python -m unittest discover -s tests -p test_rhino_overlay.py -v`
checks navigation, stale telemetry, unknown cargo and preference persistence.
`python -m unittest discover -s tests -p test_overlay.py -v` checks automatic
arrival/progress, deployment totals, dated prospector reports, mode changes,
late replies and stale/disconnected readouts. Quiet-GPS regression cases keep
observed Rhino arrival through processing, including before the first receipt,
and reset it for commander/deployment/target changes, departure and run end.
`python -m unittest discover -s tests -p test_hud_activities.py -v` checks the
shared activity catalog covers every dashboard card, rejects invalid launch
links, preserves unknown quantities, pauses stale combat/crew telemetry and
invalid route/build guidance, and exercises polling through a real local HTTP
server including unavailable modules. The browser check also verifies every
panel's HUD link, the global activity picker and narrow-screen layout.
On Windows, `python scripts/smoke_rhino_overlay.py` launches a labeled synthetic
HUD and inspects real HWND styles: no frame/caption, transparent background,
pin/unpin, opacity, clear/shaded modes, click-through lock, hide/recovery hotkeys,
all activities, duplicate launch and close. Demo hotkeys include Shift to avoid
conflicting with the player's HUD. The smoke test
uses isolated settings and captures `artifacts/rhino/rhino-native.png`; it never
closes the player's HUD or changes their settings. Actual game foreground and
terrain legibility remain a play test.

Rhino overlay: `node tests/rhino-overlay.mjs` checks north-crossing turns,
alignment, arrival, absent heading, stale/future GPS, wrong body/system and
disconnected states. `node tests/rhino-browser.mjs` opens a real Document PiP
window with user activation and checks live headings, disconnect/recovery,
departure, workspace switches, compact mode, close/reopen and duplicate launches.
It captures the same HUD renderer with synthetic data as `rhino-overlay.png`
and `rhino-overlay-compact.png`, including a narrow-layout and text-escaping check.
These are browser checks; borderless Elite foreground behavior needs a play test.
PTN hold-sale adverts: `test_ptn_sale.py` covers direct/unloading drafts without
a sourcing plan, exact prices and estimated margins, unknown stock, buy-order
separation, owner changes, manual quantities and unchanged inventory/plans.
Price suggestions cover full-load demand, unlimited demand, strict radius/age/pad
filters, mean-price settings, failed feeds and current-system buyers. The PTN
browser run checks draft persistence, journal updates while editing, price
suggestions, overrides, regeneration on copy, HTML escaping and desktop/mobile
layouts. All providers and cargo records are synthetic in these tests.
Materials replay: `test_material_sessions.py` observes the published session
stream and queries HTTP tool data mid-replay. Historical gains must stay private
until replay completes; repeated replay must not reset the visible counter.
Fresh receipts still publish immediately. The API returns rows and totals from
one completed snapshot. `node tests/materials-feed.mjs` covers response ordering,
pending filter changes and retry.
`BrowserReadinessTests` in `test_source_setup.py` exercises startup beyond the
former ten-second deadline, verifies the owning PID before opening, and cancels
an in-flight health probe without opening a late window. Startup remains bounded
by the server's lifetime; individual health requests retain their short timeout.

Rhino mining: `python -m unittest discover -s tests -p test_rhino.py -v`
and `node tests/rhino-browser.mjs` cover commander-local site persistence,
surface navigation, legacy note preservation, input validation, escaping,
stable forms under SSE, guide topics shared through HTTP/MCP and the browser,
guide load/retry, and live material gains in the Mining workspace.
Regressions also submit forms across commander switches, retry failed quick
confirmation, preserve a 1200-character report and reject cached departure GPS.
Hold regressions reproduce nine unloads totaling 610 t without a ship Cargo
snapshot, reverse/carrier transfers, missing baselines, stale snapshots and
same-second ordering. The browser checks that unloads update ship free space
through the watcher, API, SSE and rendered hold count.
The `rhino-docking` fixture reproduces automatic boarding unloads without a
CargoTransfer or an empty SRV report. Tests cover live/replayed docking, cached
SRV snapshots, different vehicle IDs, manual unloading before docking, and the
surface bearing while flying the main ship. Browser docking captures are saved
as `rhino-docked-desktop.png` and `rhino-docked-mobile.png`.
Travel tests distinguish another system, another body in the same system, and a
surface target. They cover missing/invalid coordinates, zero/unknown range, SRV
range fallback and jump rounding. Browser captures `rhino-travel-*` show the
destination system before its surface coordinates and distances in Locations.
Browser screenshots use synthetic data and are saved under `artifacts/rhino`.
See [Rhino mining](RHINO-MINING.md). Use a separate `ELITELAB_INSTANCE_DIR`
when running the full suite alongside a player's live installation.

Release regressions: `test_release_security.py`, `test_build_quality.py`,
`test_ptn_release.py`, `test_ptn_mining.py`, `test_selling.py` and `test_group_mining.py`. The latter
uses two real private HTTP clients for equal tonnes, repeated/replayed sales,
reconnect, buyer scouting, a mined-load PTN advert and continued crew unloading.
The mining PTN tests reject stale revisions/source jobs, insufficient or expired
stock, mismatched owners/buyers, changed orders and contradictory markets. They
check failed-write rollback, reload and unknown acquisition costs.
`node tests/release-browser.mjs` checks cargo search, route selection, sale
progress, mining setup, PTN handoff/scouting/order/advert/reload and thin workspaces.
The PTN browser regression forces completion before the start response, forces
a running status after completed SSE evidence to exercise polling, and submits
the actual carrier handoff form after a journal redraw.

When testing beside an installed app, set `ELITELAB_INSTANCE_DIR` to a private
temporary directory. Browser harnesses also isolate settings/data/journals and
use an ephemeral port. Do not stop or restart the player's app.

To regenerate documentation GIFs, set `ELITELAB_GIF_FRAMES` to an empty temporary
directory and run `node tests/material-plan-browser.mjs`. In a documentation-only
virtual environment with Pillow installed, run
`python scripts/render_material_gifs.py <frames-directory>`.
This encodes the real UI frames into `docs/gifs`; it adds no runtime dependency.
Inspect the images before committing. All examples use synthetic journal and
provider data. A passing fixture test is not a live-market or in-game acceptance
result. Current evidence and remaining checks are in [the execution record](NEXT-RELEASE-PLAN.md).

PTN carrier planning has isolated economic/evidence tests in `test_ptn.py`, real
HTTP authentication/CSRF/input boundary tests in `test_ptn_security.py`, and a
real HTTP/SSE browser run, `node tests/ptn-browser.mjs`, with fixture market visits,
both public phases, self-loading, smaller orders, provider-text injection,
exact affiliate Markdown and responsive captures. No messages are
sent to Discord. See [PTN-TRADING.md](PTN-TRADING.md#validation).

`test_ptn_order_feedback.py` reproduces the 18,000/19,898 t plan/order mismatch,
resizing after partial loading, persistence and guard failures, and recording a
past posting while current readiness is blocked. The PTN browser exercises the
actual resize/confirm/post buttons, rounded bold profit, exact quantities, live
input preservation and persistent posting status on desktop/mobile and reload.

Tabbed layouts and material workspace: the material plan browser test checks
3440x1440, 1920x1080, 1366x768 and 1280x720 sizing, internal list scrolling,
requirements filters, recipe preselection, keyboard navigation and tab roles.
It also checks independent preset/saved layouts, reload persistence, deleting an
active saved layout and restoring the original custom arrangement.

Material trading detail: `test_material_trader_details.py` checks unknown vs
zero distances, precise jump estimates, station detail and provider failures.
The material plan browser test covers grade/family/ratio details, category/pad
selection, arrival sorting, unknown approaches, escaping, stale results and retry.

`test_wishlist_follow.py` checks live vs fixed build requirements, engineering
progress, switching ships, restart persistence, live stock changes, completed
builds, legacy entries and failed saves. `material-plan-browser.mjs` also checks
the checkbox, a ship change, reload persistence and toggle failure recovery.

Trade-to-Powerplay handoff: `test_trade_powerplay.py` checks journal evidence,
context invalidation and authenticated HTTP/MCP parity; `trade-powerplay-browser.mjs`
runs the real CLI/Chrome workflow with synthetic journals/provider results and
desktop/mobile captures. See [TRADE-POWERPLAY.md](TRADE-POWERPLAY.md).

Mining: `python -m unittest discover -s tests -p 'test_mining*.py' -v` checks the
journal-derived tool contract, profit attribution and bounded provider searches.
`node tests/mining-browser.mjs` starts the real CLI and checks journal tailing/SSE,
profit, rings, buyers, quote valuation, retry, response ordering, saved filters,
desktop/mobile rendering and HTML escaping. Provider responses are fixtures by
default; `ELITELAB_MINING_LIVE=1` opts into live Spansh searches. Commander journal
data remains synthetic in both modes. See [MINING.md](MINING.md) for evidence
capture instructions, fixture limits and remaining in-game checks.
The Powerplay checks cover conservative sale association and buyer filtering.
`test_mining_powerplay.py` also runs the actual authenticated MCP stdio-to-HTTP
path for schemas, tools, the mining resource, prompt and error responses.

`tests/test_personal.py` checks Spansh station snapshots: exact starting-system
supply, explicit A-B-A loops (not A-B-C or another port in A), independent return
cargo, one-way searches, optional destination/station, fully laden range,
fractional distance limits, pad/surface/volume/age filters, malformed reports,
starting credit requirements, offline mode and bounded/partial station searches.
No journal parsing is added. Browser tests verify both leg sections, Inara route
parameters, escaping, preserved input and Trading layout at mobile width.

`tests/test_trade_plan.py` builds a real Core, replays the fixture and fakes only
`services.fetch_json`: stable row ids and stop positions, selection persisted to
`data/personal.json` and reloaded by a second Core, rejected ids and failed saves
keeping the previous plan, stage transitions from docking, cargo and recorded
sales (including partial sales, the return leg and completion), events before
selection or at other markets being ignored, unknown cargo falling back to docking
and recorded purchases, report age, credit checks, commander changes, validation
of a corrupt saved plan, and journal handlers never writing files or fetching.
`node tests/browser.mjs` injects a fixture plan through `/audit/trade-plan` and
checks the table, details toggle, a rejected selection, live stage changes with
typed filters intact, hostile names, the map layer, the narrow table and clearing.

```
python -m unittest discover -s tests -v
```

The Python suite needs no third-party dependencies. It includes real local HTTP,
restart and recovery tests, so allow about a minute; timing varies by machine.
CI runs it on Linux and Windows with Python 3.10 and 3.13.

## How the suite works

`tests/test_elitelab.py` sets three environment variables before importing anything:

- `ELITELAB_JOURNAL_DIR` -> `tests/fixtures/journals`
- `ELITELAB_OFFLINE=1` -> every `Services.fetch_json` raises, so nothing talks to Spansh or EDSM
- `ELITELAB_DATA_DIR` -> a temporary directory (test data stays separate from player data)

Many tests build a real `Core`, load modules, replay fixture journals and call
tool functions directly, for example `core.http.tools['get_rares_loop'].fn({})`.
Other tests start local listeners and independent cores to exercise HTTP party
reports, reconnection, persistence and process restarts. Temporary data
directories isolate those tests from the player's saved data.

The loop module's coordinate fetch runs in a thread and fails under OFFLINE; it logs a warning and the loop still computes (with `dist: null`). Tests assert on that behaviour implicitly.

## The fixture journal

`tests/fixtures/journals/Journal.2026-10-22T100000.01.log` is a hand-written session for commander "Testpilot":

1. Fileheader, Commander, Materials (carbon 120, arsenic 4, chemical processors 29, datamined wake 5)
2. LoadGame in a Type-8, Powerplay (Mahon, rank 2, 6000 merits), Loadout with an engineered FSD
3. Location docked at George Lucas, Leesti (Stronghold); StoredShips naming a Kestrel Mk II
4. MarketBuy 28 Leestian Evil Juice; Undocked; StartJump (class K) + FSDJump to Zaonce
5. Docked Ridley Scott; MarketBuy 3 Leathery Eggs (`alieneggs`); ShipyardSwap to the Kestrel + a Loadout with only the internal id
6. MarketSell 28 Evil Juice for 280,000 Cr -> PowerplayMerits +420, then +3600 (objective bonus)
7. SupercruiseDestinationDrop into a Medium Power Conflict Zone; ShipTargeted a Krait Phantom; PowerplayMerits +172
8. MaterialCollected 3 datamined wake; CarrierStats (TST-001, black market not activated) and CarrierLocation Leesti

Plus `Cargo.json` (28 juice, 3 eggs), `Status.json` (balance overrides LoadGame credits, docked flag), `Market.json` (Ridley Scott listing eggs in stock and juice as sellable but out of stock).

When you add parsing for an event, add a realistic line here (copy a real one from your own journal and change the identifiers) and assert on the tool output, not on module internals.

## What is covered

`test_source_setup.py` runs the real setup launcher from an extracted application
tree whose path includes spaces and `&`, with fixture journals and temporary
settings/data. It saves a journal choice, restarts, reuses the running instance,
and checks preservation of settings, unknown keys and wishlist bytes. Browser
launch is captured after a ready health response. It also checks missing Python,
occupied ports, POSIX interpreter fallback and too-old interpreters. The normal
Linux/Windows matrix runs it; a macOS job runs it plus the restart tests.
Physical desktop browser launch and platform-specific live journal locations
still need user checks; automated tests use isolated paths and fixtures.

`test_material_trades.py` executes each suggested exchange against copied inventory
and checks ratios, reserves, caps, category boundaries, acyclic ordering and net
coverage. It covers #57's pooled donors, insufficient funds, intermediate capacity,
determinism, search exhaustion and seeded inventory combinations. The browser suite
checks the same plan through the real wishlist API and numbered card steps.

Loader order and missing-dependency error; tool schema completeness; commander state from fixture; ship-name learning; cargo rare tagging across both name formats; market rares; carrier summary and activated services; feed order; Powerplay status; merit attribution (rares, objective bonus, combat zone with target detail, zero unattributed); loop ticking and sorting; materials inventory, caps, wishlist set/clear with unknown names reported; fuzzy source lookup; recipe search and per-grade cost (FSD Increased Range), trade ratios, engineering wishlist add/ambiguity/material entries, the trade plan preferring the cheapest exchange, live shortfall update on `MaterialCollected`, farm sites by material and by shortfall, grade ranges and tech broker unlocks, EDSY link decoding and the build comparison (verdicts, rolls from the current grade, the live build entry on the wishlist), Coriolis link and SLEF JSON pinning; history route and star class; recent-events filter; store change detection and bus fan-out; bus wildcard matching and handler isolation.

## What is not covered (yet)

The suite does not replace live-game or multi-PC testing. Automated transport
tests cover HTTP keep-alive, static path traversal, SSE snapshots and the MCP
handshake and tools. `node tests/browser.mjs` exercises the front end in
headless Chrome. The CI Docker job also checks the dashboard HTTP
API against a fixture. Live external market data and actual network conditions
still need separate validation. For Spansh-backed targets, test by hand with
`python -m elitelab call find_sell_targets min=125 max=165` and read the result.

## Pinned fleet carriers

`tests/test_carrier.py` uses `tests/fixtures/journals/carriers/` and a separate temporary data directory per test. It checks visited-carrier discovery, persistent pin/unpin, ownership separation, live and replayed location/jump observations, identity matching, remote freshness, missing optional fields, failed lookups, offline behavior, and pin changes during an in-flight request. External reports are mocked; no network is required.

For a manual check, enable the Fleet carrier card in Layout, pin a previously visited carrier, refresh, restart EliteLab, and verify the selection and observation survive. Check that the map marks the reported location and that docking at a different carrier does not change the pin. Unpin to restore owned-carrier details if present. Remote reports are last known observations, not live telemetry.

## Setup, settings and restart

`tests/test_settings.py` covers the settings file: the platform path and the `ELITELAB_SETTINGS` override, a missing or invalid file loading as empty with one warning, saving that keeps unknown keys and connections, fsyncs the temp file once per save before the replace, and creates the folder, precedence (flag, environment, file, default), casting a string port and falling back from a bad one, and `~` expansion for folders. `tests/test_journals.py` builds fake home folders and checks the candidate folders: Windows first on `nt`, Proton under every Steam root, extra libraries from `libraryfolders.vdf`, Flatpak Steam, the Mac path, saved paths first, one entry for a symlinked root, a bare `Journal.log` ignored, and the default journal folder choice with the platform pinned (`posix`: a Proton folder with journals wins; `nt`: Saved Games with journals wins, even over a Proton folder with journals), so the file passes on the Windows CI job too. Expected paths are built with `os.path.join`/`os.path.normpath`, never as POSIX literals, and the fake `expanduser` replaces only a leading `~` (Windows temp folders can be 8.3 names such as `RUNNER~1`). `tests/test_restart.py` checks that `start()` returns 75 after `request_restart` (including one requested before the start) and 0 on a normal stop, that `--settings` is applied before the config is imported, and that `start.sh` loops on 75 and stops on anything else (POSIX only). `tests/test_setup.py` calls `get_setup`, `save_setup` and `restart_elitelab` directly (what is reported, what is written, restart flagging, rejected values, `browser` refused, unknown keys kept), refused hosts and ports (IPv6, a port in use, an address not on this machine), env and flag warnings, the `ELITELAB_URL` warning on a port change (and no launcher warning), an unwritable settings file, and `inspect_journal_folder`, which is POST only and refuses UNC and network paths without touching the filesystem), starts a real server for the mutation Host rule (an unknown name gets 403 on a 0.0.0.0 bind and writes nothing; IP literals, `[::1]`, this machine's name, the bind host and `ELITELAB_ALLOWED_HOSTS` names are accepted; any Host with a valid token; GET is unaffected), the `/setup` redirect and the page being served, the setup peer check over a real server whose handler reports a LAN peer (the three setup POSTs refused with 403 and nothing written, accepted with a valid token, loopback and IPv4-mapped loopback peers accepted, an IPv4-mapped LAN peer refused, a wishlist POST and a GET from the LAN peer unaffected), and runs `main()` with `--host` and `--port` to check they reach `get_setup` and the Host rule. `test_settings.py` also covers concurrent saves, the `.bad` backup of an unparseable file, an invalid `host` falling back, and `ELITELAB_ALLOWED_HOSTS`. `test_restart.py` also checks the one-line message and non-zero status when the port is taken, the Windows launcher's relative loop path and that it no longer hard-codes a port or opens the browser itself, `--open-browser` (opened once with the bound port, `127.0.0.1` for a `0.0.0.0` bind, never after a failed bind or when a restart was requested before the start, accepted before and after `serve`), `--settings` after `serve`, `start.sh` inserting `serve` before leading options and passing `--open-browser` on its first run only, and, on Windows only (the windows-latest CI job), that `scripts/serve-loop.cmd` run from a folder with a space in its name restarts only on 75, stops on 1 and 76 with that status, and passes `--open-browser` on the first run only. `test_setup.py` and `test_journals.py` import `test_elitelab` first and assert that config was imported with the temporary settings file, so either file run alone never reads your real one.

`tests/browser.mjs` drives the setup page in Chrome: the candidate list and the selected fixture folder, typing a path clearing the radio choice, saving a port change showing Restart and writing the file, `waitForRestart` against a fake `fetch` and clock (up after a gap, timeout, bad or non-JSON replies, a new port with `no-cors`), and the journal banner linking to `/setup/`. It also checks that a saved port remains visible after reload, can be reverted before restarting, and that restart targets respect environment and command-line port overrides. It never clicks Restart.

## Manual checks before a release

The hauling redesign adds `test_hauling_desk.py` (cargo vs deliveries, owner vs
crew, prices, pending work, unknowns, pause/stale/end states) and
`test_hauling_session.py` (three independent data directories and real HTTP,
full loading/unloading, reconnect, restart, ship changes, retry idempotency,
phase changes and repeated journal events). These fixtures never use live data.
Review regressions cover fresh local cargo against an older shared instruction,
rebalancing with assigned cargo aboard, automatic operation sizing with existing
ship cargo, and personal bonuses excluded from shared crew margins.
`test_party_sync.py` uses controlled concurrent requests to check heartbeat/manual
report ordering, responsive local edits during slow requests, and Leave ordering.
Session recovery tests inject a failed owner ledger write, flush pending work
when leaving, acknowledge loading reports after the stage changes to unloading,
and reconnect a full ship without assigning another pickup.
`node tests/browser.mjs` also starts a separate member application, joins a real
leader, checks clipboard values, selection/input preservation across live
updates, individual progress and margin, and desktop/mobile layouts.
Set `ELITELAB_SCREENSHOT_DIR` to retain the owner and member screenshots.

`test_workload.py` checks equal tonnes for different ships, custom weights,
integer conservation, owner participation, order funding, fixed quotas after
disconnect/ship changes, rebalancing after deliveries, and the final partial
load with cargo already aboard. Session tests exercise shared quotas over real
HTTP, persisted assignments, stale preview rejection and owner-only writes.
The browser suite verifies owner order previews, persistent custom inputs,
rebalancing for a joining commander, and the member's resulting pickup amount.
It also starts an automatically sized job with the owner's visible participation
setting, without requiring a separate Apply click.
Slow workload saves lock their controls; invalid previews remove the old order
and its copy actions. The browser checks both paths with controlled responses.

`test_hauling_audit.py` covers correction retry IDs, stale edits, permissions,
raw-versus-adjusted counters across restarts, bounded history, export redaction
and a seeded two-leg session with delayed/duplicate reports, missed updates,
corrections and restarts. Session tests exercise corrections over real party
HTTP, including journal delivery before a new correction reaches the member,
reconciliation of an above-target pending report, and matching anonymous aliases
across owner/member exports. Browser checks exercise the real correction form,
preserved drafts on a stale edit, escaped reasons, and the downloaded JSON.

The browser suite also checks Inara market links on both route stops, the current
job and the personal panel, query encoding, carrier callsign lookup, missing-stop
link removal, and independent system/station clipboard actions. It does not
contact Inara; a live Chrome check confirmed `station-market/?search=Galileo%20%5BSol%5D`
opens Galileo in Sol with the Market tab selected.

The Windows CI job builds `dist/EliteLab-windows-x64.zip` with a checksum-pinned
CPython 3.13.17 embedded runtime. `python scripts/smoke_windows_bundle.py` extracts
it to a path containing spaces and invokes the actual CMD launcher with system
Python removed from PATH and invalid PYTHONHOME/PYTHONPATH values. It checks the
dashboard, trade/party assets, module loading and fixture journal state, then
stops its own process tree. Only a passing bundle is uploaded as a CI artifact.
Run `python scripts/build_windows.py` first to perform the same check locally
on Windows. `tests/test_startup.py` covers browser launch after successful
binding, custom ports, and no browser launch on bind failure.

1. `python -m elitelab serve -v` against real journals; open the dashboard; drag, resize, hide and show cards; switch presets; watch the footer for stalls.
2. `python -m elitelab call get_commander_state` while the game is running and confirm the ship, system and cargo match the HUD.
3. `docker compose up --build` and hit `/api/health`.
4. In Claude Code, open the repo folder and ask for `get_powerplay_status`.

## Expedition and security checks

`python -m unittest discover -s tests -v` includes synthetic commander fixtures
for research, missions, neutron navigation and synthesis. New tests cover Spansh
job validation/retry, fit changes, persistence failure, boost consumption,
commander isolation, shared-material budgets, HTTP/MCP round trips, DNS
rebinding, compressed-build limits, static traversal and authentication.

With Node 22+ and Chrome installed, run `node tests/expedition-browser.mjs`. Set
PYTHON and CHROME_BIN for non-default executable paths. The test uses isolated
fixture state and mocked Spansh responses, exercises desktop/mobile layouts and
HTML escaping, and writes screenshots under ELITELAB_SCREENSHOT_DIR or the OS
temporary folder. CI uploads those screenshots. The original browser suite
continues to cover the existing dashboard.

The static symlink test is skipped on Windows without symlink privileges; Linux
CI runs it. Real Spansh smoke checks are manual and are not part of offline CI.


`test_instance.py` verifies OS-lock ownership, reuse across requested ports,
rejection of changed builds/copies, and legacy detection before module loading.
A real CLI subprocess test launches twice and quits via HTTP, checking process
exit and lock release. Startup tests cover exclusive port binding, binding before
journal/module work, and shutdown callbacks. Session tests cover connected-member
closure, immediate room recreation, an offline member's rejected old invitation,
and temporary disconnect recovery.

Pricing regressions cover the live test reference (Gold at 47,214 Cr/t for 100%),
whole-percentage rounding, payout conservation, bounds, impossible quotes,
automatic meanPrice selection and absent references. Browser checks preserve
expanded profit and delivery details across repeated real job changes, using
summary clicks and checking that each panel remembers its own open/closed state.
They also remove cancelled-job progress
even while its previous text is selected for copying.

Mid-haul joining tests cover automatic equal shares, preserved deliveries and
onboard cargo, reserved absent-member quotas, arrival during unloading, custom
weights, away-to-ready transitions, ended jobs, failed persistence/retry, and
reconnection without repeat allocation. The browser test joins an independent
client and verifies assigned tonnes, personal loads, and updated carrier orders
without clicking the owner's rebalance controls.

`node tests/profits.mjs` checks individual loading/unloading profit, corrected
deliveries, unknown prices/quotas, overshoots, ended legs, and personal bonus
exclusion. The browser suite runs it too, then checks personal and crew earnings
after a delivery and after a commander leaves, plus narrow-screen layout.

`test_live_hauling.py` covers the 1,160 t/1,200 t last ship, split final loads,
the observed 1,188 - 1,136 = 52 t tail, faster commanders, absent cargo, delayed
cargo snapshots, automatic quantity previews, pauses and unavailable ships.
Session tests compare leader next-pickup rows with member instructions and check
that unchanged heartbeats do not rewrite the ledger. Browser tests exercise live
mode on independent clients, leaving/reallocation, and all three crew Inara links.

Hardening regressions:
- `test_live_hauling.py` covers corrections with cargo in flight, legacy snapshot
  migration, and historical/manual delivery evidence predating the current hold.
- `test_engineering_concurrency.py` schedules simultaneous material publication
  and wishlist edits, checks failed-write rollback, and bounds exchange batches
  by receiving capacity while preserving unresolved needs.
- `test_delivery_recovery.py` uses `fixtures/journals/recovery` for restart catch-up,
  loading/unloading boundaries, member rejoin, duplicate evidence, manual/corrected
  cutoffs, incomplete lines, failed-write retry and leaving during a scan.
- `node tests/state-feed.mjs` checks old queued events, out-of-order fields,
  overlapping snapshots, restart generations, bounded queues and retry without
  new events. The browser suite imports these checks too.
- CI runs the full browser suite on Node 22 and the hauling branch's pushes.
  The Windows smoke test uses an isolated instance directory. Docker gives the
  non-root process an instance directory under its writable `/data` volume.

`test_restart_reliability.py` launches the real CLI with temporary journal, data,
and instance directories. It forcibly kills that process during an incomplete
journal write, completes the delivery while the server is offline, and restarts
twice on the same port. It checks preserved job and commander identities,
exactly-once delivery totals despite duplicate evidence, continued journal
tailing after recovery, and durable receipts. This tests process crashes, not
power loss or filesystem corruption. Run it alone with:

```
python -m unittest discover -s tests -p test_restart_reliability.py -v
```

`test_material_sessions.py` replays `fixtures/journals/material-session` to check
inventory versus gross session gains through collection, rewards, trading,
spending, inventory snapshots and restarts. Missing session boundaries stay
unknown. Same-second Commander -> Materials -> LoadGame startup is covered in
both direct/replayed events and the Rhino browser fixture, including preservation
of the opening inventory. A later-second LoadGame advances the session boundary
without erasing that inventory. Replaying twice on the same Core must rebuild
the same totals without doubling gains. `node tests/materials-feed.mjs` delays inventory responses to check
stale-response rejection, current filters and refresh after a failure; the
browser suite imports it and checks the visible live pickup and session totals.

## Integrated review regressions

Rhino grouping regressions in `test_rhino.py` cover system/body/PML identity,
unknown-PML isolation, circuit totals versus per-deposit observations, missing
coordinates, mixed confirmation, filtered catalog context, persistence, account
switches and input validation. `rhino-browser.mjs` exercises a three-deposit,
six-rig circuit with independent navigation, escaped notes, current-position
capture, stable forms and desktop/mobile screenshots.

`test_party_persistence.py` forces a scheduler pause between deferred batch
capture and disk I/O, then checks that a newer synchronous receipt wins.
Engineering tests preserve a Commander/Materials/LoadGame baseline while
rejecting previous sessions. The setup browser checks preserve pending values
across reload and cancellation.

`node tests/restart-browser.mjs` runs the real CLI with isolated settings and
data, saves a new port through the setup page, clicks Restart, supervises exit
75 and verifies navigation to the new dashboard under its real CSP headers.
It also checks that other hostnames stay blocked and the dashboard policy
retains same-origin connections. This runs in CI alongside the owner/crew suite.

Journal index and real-CLI browser tests: see [HISTORY.md](HISTORY.md#validation).
CI retains desktop/mobile history screenshots as an artifact.

test_material_plan.py and material-plan-browser.mjs cover the unified plan, authenticated MCP, old saved data/layouts, live changes and desktop/mobile evidence. See [MATERIAL-PLAN.md](MATERIAL-PLAN.md).

`test_rares_workflow.py` and `rares-browser.mjs` cover rare-buying evidence,
authenticated HTTP/MCP parity, journal updates, local visit marks, market
freshness and responsive screenshots. See [RARE-GOODS.md](RARE-GOODS.md).
