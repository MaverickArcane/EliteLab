# Carrier loading desk

The Loading desk is a simple manifest for moving several commodities into or
out of a carrier. Open the native Loading desk tab (`/?workspace=loading`), Carrier ops or `/modules/loading/index.html`.
The native tab uses the dashboard theme and puts the manifest directly beneath
the main navigation. It has no nested page, duplicate toolbar or inner scroll
container. Recent activity expands on demand. The standalone view remains
available separately. The same manifest has a compact Carrier loading desk HUD mode.
It does not require a resale destination, prices, orders or a hauling party.

Add commodities and their desired final carrier stock. A load target of 20,000
gold and 5,000 palladium tracks both together. To unload all of a commodity,
choose Unload and set its target to zero. Removing goods from the carrier is
not a confirmed sale; the view continues to show cargo aboard the ship.

The module reads the trade ledger's recorded physical stock, never buy orders.
Unknown stock stays unknown. Ship cargo does not become carrier stock until a
matching journal transfer is recorded. Trip counts use the current ship hold
and are estimates assuming full subsequent loads. Existing stock and orders
are not changed by editing a manifest. Targets do not reserve space; leave
room for other cargo and services when setting them.

Manifests are stored in `loading.json`, scoped by commander, carrier ID and
callsign. Switching commanders selects that commander's manifest without
mixing targets. An editor opened before an owner switch or another save is
rejected. Saving an unload manifest captures its initial recorded stock for
the progress bar. Unknown initial stock leaves that percentage unknown.

Tools: `get_carrier_loading` returns context, rows and remaining work;
`save_carrier_loading` takes the current `owner`, `revision`, `mode` and a
`targets` object mapping commodity names to final stock quantities. These
tools save only local planning data, not in-game orders or the team trade.

## Live preview without changing the installed app

Run from a development checkout:

```powershell
python scripts/preview_loading.py --data-dir artifacts/loading-preview --port 8772
```

Open `http://127.0.0.1:8772/modules/loading/index.html` and select Edit manifest.
The preview reads state
from the running EliteLab on port 8766. It writes only its own manifest under
the supplied data directory. Stop it with Ctrl+C. A main-app outage shows a
disconnected banner and preserves the last display. Refreshing the page after
recovery reloads the saved manifest.

## Verification

`python -m unittest discover -s tests -p test_loading.py -v` tests quantities,
unknown stock, unload semantics, isolation, validation and write failures.
`node tests/loading-browser.mjs` exercises the real HTTP UI with synthetic
state, edits across polling, reload, unknown values, untrusted names, owner
switches, offline recovery and desktop/mobile screenshots. On Windows set
`PYTHON` if the default executable is not available. `CHROME_BIN` selects a
Chromium executable. Optional `ELITELAB_LIVE_PREVIEW` captures the running
preview read-only; these screenshots contain personal game data and are not
for public sharing.

## Friends in this view

The optional Friends section reads the existing opt-in Party feed. It shows
manifest cargo, ship capacity, location and stale reports without adding cargo
to physical stock. Acknowledged contributions are shown only when the existing
single-commodity trade job matches the manifest commodity, carrier and mode.
Open Party controls to host or join; the desk never joins or shares automatically.
Issue #148 tracks the remaining shared multi-commodity manifest and delivery
protocol. The current view does not claim per-commodity delivery totals for an
entire multi-commodity crew operation.
