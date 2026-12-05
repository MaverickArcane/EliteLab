# Colony projects

Open the Colonies workspace (`/?workspace=colonies`) for construction materials.
This native module reads `ColonisationConstructionDepot` requirements and
`ColonisationContribution` receipts from the journal. It never places orders,
submits deliveries or changes the carrier manifest.

Each depot is identified by MarketID within a commander profile (FID when
available). The project selector lists unfinished, completed and failed projects.
The default is the most recently observed unfinished project. A separate Depot
journals selector names whose observations you are viewing; ship cargo always
belongs to the currently playing commander. If that commander has no projects
and there is exactly one recorded source, that source is selected and labelled
explicitly. Stored records remain separate. For a selected depot, the view uses the newer
snapshot from its selected journal source or the active hauler, plus subsequent
receipts from those two sources. Thus an alternate commander can haul for a
project recorded by the other commander without losing live delivery progress. Each browser keeps
its selected depot separately for each commander. Location names come only from
matching Location/Docked events; unknown names show the depot ID.

The table shows required tonnes, recorded delivered tonnes, ship cargo, remaining
needs and still to collect. Delivered means the latest depot snapshot plus unique
contribution receipts from those two local sources strictly later than that snapshot. Replayed/synced
receipts are fingerprinted; a newer depot snapshot replaces the baseline and
absorbs older receipts. Same-second receipts are not added to a snapshot because
the journal cannot establish whether they are already included. Two identical
receipts in one second are conservatively treated as duplicates. Refresh the
depot to resolve either ambiguity. Unknown requirements/cargo stay unknown.
Cargo is not delivered, and mission/stolen cargo is excluded from usable cargo.
Cargo is evaluated against the selected project, not reserved across projects.

The last depot observation is shown explicitly. Other commanders' deliveries are
included only in that snapshot; there is no remote colony feed or automatic friend
sharing. Subsequent local receipts update the view while playing. Zero remaining
from receipts means awaiting depot confirmation; only the game's explicit flag
marks construction complete. Failed/completed projects remain available for review.

On startup, recent journals replay normally. A background scan then reads all
available journal files to recover older projects, without emitting game events
or altering current commander/location. Partial final lines are skipped. Records
persist only in `colonies.json`; unrelated trade and loading state is untouched.
Archive scans cannot overwrite a newer snapshot or discard a later local receipt.

`get_colony_projects` / `GET /api/colonies` returns up to 500 project summaries
and one detailed project (up to 128 commodities). Optional `observer` selects a local journal profile; `market_id` selects a
depot for this read only. Status includes scan progress and any archive error.
A read-only Colony construction HUD mode summarizes remaining needs and cargo.

Verification: `python -m unittest discover -s tests -p test_colonies.py -q`;
`node tests/colonies-browser.mjs` tests live changes, duplicate receipts, project
selection/reload, escaping, commander isolation, disconnect recovery and mobile
layout against synthetic journals. `PYTHON` and `CHROME_BIN` can select local
executables. Optional `ELITELAB_COLONIES` captures the running app read-only;
those screenshots contain personal game data and should not be published.

## Additional journal folders

To follow colony work performed on another locally available journal source,
create `colonies-sources.json` in the active EliteLab data directory:

```json
{"directories": ["C:/Users/you/Saved Games/Frontier Developments/Elite Dangerous"]}
```

Restart EliteLab after changing this file. The colony module incrementally reads
complete journal lines from those folders every two seconds, preserving each
file's commander context. It does not emit journal events or change the active
ship, commander, carrier, credits or trading state. Renames and depot snapshots
use timestamps; older observations cannot overwrite newer construction totals.
Duplicate primary/supplemental receipts stay idempotent. Missing folders produce
a visible status warning. Historical entries remain explicitly marked in the
selector; old colonisation ships are not renamed to unrelated finished stations.
