# Front-end reference

Release navigation is documented in [Workspaces](WORKSPACES.md). `selling` is
the primary Trading card; Carrier ops has its own workspace; `credits` reuses
History's chart at the bottom of Overview. The shell renders optional manifest
card `sources: [{label, url}]` footers with HTTPS links. These stay outside card
render regions; viewport-capped cards account for footer height. The new release
browser regression covers these workspaces, sales and responsive layouts.

`web/index.html` is a shell with a header, an empty `#grid`, a `#toasts` container and a footer. Everything else is built by `web/app.js` and the module card scripts. Plain ES2020, no bundler, no framework. Files are served with `Cache-Control: no-store`, so a browser refresh always gets the current code.

## Boot sequence (app.js, bottom IIFE)

1. `GET /api/modules` -> manifest list. Footer shows module names.
2. Distinct card `script` URLs load in parallel. An optional `script_type: "module"` loads an ES module and waits for its static imports before mounting cards. Modules may import their own UI helpers; registration order between different modules is not guaranteed. The targets handoff entry imports its existing finder before extending that card.
3. `GET /api/state` -> `Lab.state` initial snapshot.
4. `allCards` = all manifest cards flattened and sorted by card `order`.
5. `mountCards()` builds the grid from the saved layout.
6. Every namespace is emitted once so cards render.
7. `connect()` opens `EventSource('/events')`.

## The `Lab` runtime

`app.js` is loaded as an ES module and imports `state-feed.js`. The feed buffers
out-of-order updates until their global versions are contiguous, drops events
already covered by a snapshot, and repairs gaps with `/api/state`. Buffered
updates newer than that response are replayed in order; an older response never
rewinds current state. Each SSE snapshot starts a new connection generation so
responses from before a server restart are discarded. Failed repairs retry even
without further events; the pending queue is bounded to 1,000 messages.

| Member | Purpose |
|---|---|
| `Lab.state[ns]` | server namespaces mirrored from SSE; client-only namespaces live here too (`targets` results, `combat` results) |
| `Lab.on(ns or [ns...], fn) -> off` | subscribe; `fn(state)` is called once per animation frame for any pending namespace in the list |
| `Lab.emit(ns)` | mark a namespace changed; batched with `requestAnimationFrame` |
| `Lab.set(ns, patch)` | shallow-merge into a (client) namespace and emit |
| `Lab.get(ns, key?)` | read |
| `Lab.api(path, params)` | GET JSON with query params (null/empty skipped) |
| `Lab.post(path, body)` | POST JSON |
| `Lab.card(def)` | register a card definition by `id` |
| `Lab.map.addLayer(id, def)` | register a map layer (see below) |
| `Lab.shipPos(state)` | `{x,y,z}` from `journal.star_pos`, else from `Lab.coords[journal.system]`, else null |
| `Lab.coords` | `{system: {x,y,z}}` cache |
| `Lab.toast(msg, kind?)` | bottom-right toast for 2.6 s; `kind='bad'` is red |
| `Lab.relayout()` | coalesced dispatch of a `lab:relayout` window event; cards that own canvases listen to it instead of `resize` |
| `Lab.util` | `esc, fmt, ls{get,set}, inaraSys, inaraSt, spanshSys, copy, dist3, bar(label, pct, text, colour?)` (the labelled segmented gauge the ship and build cards use) |

Global click handler: any element with `data-copy="text"` copies that text and flashes "copied".

SSE: `snapshot` replaces/merges every namespace and emits all; `state` sets one key
and emits its namespace. `connection.js` tracks snapshots, state and named
heartbeats independently of journal timestamps. `onerror`, browser offline, or
45 seconds without a message marks displayed data as potentially stale (checked
every five seconds and when the tab returns to the foreground). EventSource
reconnects automatically; a 401 health probe returns to sign-in after session
expiry. The header separately shows the last journal timestamp when connected.

## Card definition

```js
Lab.card({
  id: 'loop',                 // must match module.json cards[].id
  requires: ['loop', 'journal'],
  header(el) {},              // optional, once: right-hand side of the title bar (buttons, links)
  mount(el) {},               // optional, once: build persistent DOM (canvas, inputs); el is the card body
  render(el, state) {},       // on every change of a required namespace; usually sets el.innerHTML
  unmount(el) {},             // optional: clear timers, remove window listeners
});
```

Lifecycle (`buildCard` / `unmountCard` in app.js): header -> mount -> subscribe -> first render. `unmountCard` releases the subscription, calls `unmount`, removes the section. Hiding a card unmounts it; showing re-mounts it fresh. Moving a card in the grid moves the DOM node, so mounted state (canvases, inputs) survives drags.

Render errors are caught and shown as a `.render-error` banner at the top of the body; the body is not replaced, so a mounted canvas survives a bad render.

Cards are `section.card`; their span is an inline `grid-column` (see the layout engine). Below 760 px there is one column, so everything is full width and the drag/resize handles are hidden.

## Layout engine

State: `layout = {order[], spans{}, hidden[], collapsed[], locked, pack}` in `localStorage.layout.v1`. `orderedCards()` = saved order first (ignoring unknown ids), then any new cards in manifest order. `spanOf(c)` = saved span or manifest span or 3.

The grid always fills the window: `computeCols()` sets `cols` = 12 from 1100 px up, 6 below that, 1 on a phone, as `--cols` on `main` (no max-width), and a `ResizeObserver` on the grid re-applies every card's span when the count changes. Spans are nominal (designed for 12) and `applySpan()` writes `grid-column: span min(n, cols)` inline, so rows that sum to 12 are always full width and cards scale with the window; at 6 columns a span-4 card is two thirds and 6 or more is full width. Resizing by hand allows up to `cols`. Dragging the corner downwards caps the card's body height (`layout.heights[id]` px, applied as `max-height` + `overflow-y: auto` on `.body` by `applyHeight()`); dragging past the content's bottom removes the cap. Double-click the corner resets a capped card to its nominal width and no cap, otherwise toggles full width. `layout.pack` (default true, "fill gaps" in the menu) adds `main.dense`, i.e. `grid-auto-flow: row dense`, so small cards fill holes left by wide ones; it can move a small card visually ahead of a wider one that precedes it in `order`.

Gestures share one `gesture` object (`{move(e), end()}`) and window-level listeners:

- `pointermove` (capture): if the primary button is no longer down, end the gesture; else forward.
- `pointerup` (capture): forward the final position then end.
- `pointercancel`, window `blur`, `Escape`: end.

Why window-level: a card is re-inserted in the DOM while being dragged, and browsers drop pointer capture on the moved element. Element-level listeners went silent mid-drag and the drag never ended (it looked like a hang).

Drag (`wireDrag`): `pointerdown` on the `h2` (not on buttons/links/inputs/the `.right` slot, not when locked or on mobile) creates a light ghost (`div.card.ghost`, title only, `position:fixed`, `pointer-events:none`, moved with `transform`), dims the card (`.dragging`), and sets `body.no-select`. `place()` runs at most once per animation frame: `elementFromPoint` -> nearest `#grid > .card` -> insert before/after depending on which half of the target the pointer is in. On end: the last position is applied synchronously, ghost removed, `layout.order` saved, `Lab.relayout()`.

Resize (`wireResize`): `pointerdown` on `.resize` (bottom-right corner). Column width = `grid.clientWidth / 12`; new span = clamp(2..12, start + round(dx / col)); applied per frame; saved on end. Double-click toggles 12 and the manifest default.

Collapse: toggles `.collapsed` (hides body and resize handle). Hide: `hideCard(id)` unmounts and records in `hidden`. Show: `showCard(id)` builds the card and inserts it at its position among currently mounted cards.

The Layouts workspace exposes Custom, built-in presets and named saved layouts
as tabs. Each tab remembers its panel arrangement in `layout.tabs.v1`; the
selected tab is `layout.active.v1`. Existing `layout.v1` and `layouts.v1` remain
compatible. Switching workflow workspaces preserves the active layout. Deleting
an active saved layout returns to Custom. Saving over a named layout updates its
tab snapshot. Names are escaped as text.

Menu (`renderMenu`): lock, export/import, Reset to preset, explicit saved-layout
load/delete, save current and panel visibility. Tabs restore their last edited
arrangement; menu preset/load actions restore the original preset/saved template.
`applyLayout(l, name, selection)` saves the departing tab before switching and
remounting cards. Arrow keys, Home and End work in tab bars via `Lab.util.tabKeys`.

The material panel uses the same tab styling with proper tab/tabpanel roles,
selected state and a single keyboard tab stop. Its summary and navigation sit
outside the scrolling view. Requirements, inventory, recipe preview and exchange
columns scroll within the bounded panel, preserving form controls across tabs.
The Materials workspace has a maximum width of 1800px. The panel calculates its
available viewport height (maximum 900px) on resize and relayout and removes its
listeners on unmount. Other workspaces retain their full-width grid.

Presets are plain objects `{order, spans, hidden}` in `PRESETS` in app.js. Cards not in `order` follow in manifest order; cards in `hidden` are not mounted.

UI health: a `requestAnimationFrame` loop records the worst frame gap every 2 s; above 120 ms the footer shows "UI stalled N ms" in red. Note Chrome throttles rAF to 1 Hz in background tabs, so a stall right after switching back to the tab is expected.

## Notifications

A block at the end of app.js subscribes to `journal`, `powerplay` and `loop` and toasts on transitions only (the first render arms it without replaying history): new feed entries for `Interdicted`, `Died`, `CarrierJumpRequest`, `CarrierJump`, `CarrierJumpCancelled`; `powerplay.session_merits` increasing ("+N merits"); `loop.complete` going false to true; fuel (`journal.status.fuel` over `ship_info.fuel_main`) crossing below 25 percent. The "sound" checkbox in the layout menu (`localStorage.notify.sound`) adds a short Web Audio beep; the audio context is created on that click because browsers require a gesture.

## Map layers

The map card (`modules/map/web/card.js`) draws every registered layer. Register from any card script:

```js
Lab.map.addLayer('mining', {
  label: 'hotspots',            // legend text and toggle button label
  color: '#e6b422',             // legend swatch
  z: 3,                         // draw order, higher on top (ship is 10, carrier 9, history 0)
  points: S => [{ name, x, y, z, r, color, sub, kind?, label?, selected?, copy?, onClick? }],
  lines:  S => [{ a: {x,z}, b: {x,z}, color, dash?, label? }],   // optional
});
```

Point fields: `r` radius in px; `sub` tooltip second line; `label: true` always draws the name; `kind: 'visited'` draws the glow-dot style; `selected` draws a ring; `onClick` runs on click (default copies `copy || name`). Layers can be toggled from the map controls; `enabled: false` hides a layer.

Projection: galactic X to the right, Z up (toward the core), Y ignored except in tooltips. `M = {cx, cz, scale}` is the view; `toScreen(p)` maps. `fit(S, local)` frames all points (or only non-history, non-target points when `local`). The map refits when history loads unless the user has panned or zoomed (`M.userMoved`).

Rendering: a 2400x1400 starfield is generated once into an offscreen canvas and blitted with a slight parallax; the route trail from `/api/history` is drawn newest-brightest; then layer lines; then points sorted by layer `z`. A 120 ms interval redraws (for the ship pulse) while the tab is visible and the canvas is connected. `draw()` returns early when the canvas is under 2 px (collapsed/hidden).

History fetch: `loadHistory()` refetches when range, selected commander or `history.version` changes. It repeats while indexing is pending, rejects old responses and cancels work on unmount. Journal history shares commander selection with the map.

## Styling

The PTN desk has its own focused workspace and four keyboard-accessible tabs:
Find trades, Scout & run, Advert and Public board. It keeps a bounded viewport
with independently scrolling search/results columns, compact short-screen metrics,
expandable route details, responsive columns and
escaped journal/provider text. Inputs survive SSE updates and the server checks
readiness again when copying an advert. Preferred payouts are soft targets;
profitable alternatives remain visible. See [PTN-TRADING.md](PTN-TRADING.md).

The look is a cockpit instrument panel: near-black blue background with a faint scanline texture, HUD orange for titles, labels of record and anything that needs attention, cyan for secondary readings, angular panels (3 px radius) with orange corner brackets, uppercase letter-spaced micro-labels, tabular numbers, segmented gauge bars. The header is a readout strip (label above value). Bahnschrift when present, Segoe UI otherwise.

`web/style.css` defines tokens on `:root` (`--bg, --bg-2, --card, --card-2, --line, --line-2, --fg, --muted, --dim, --accent (HUD orange), --accent-soft, --accent-2 (cyan), --ok, --warn, --bad, --link, --radius, --gap, --font, --mono`). Reusable classes: `.big, .muted, .ok/.warn/.bad/.accent, .k (micro-label), .grid2 / .grid3 (.k/.v), .note, table/.num, .tag(.rare/.ok/.bad/.warn), .bar > i, .row, .mini, .primary, .feed, label.chk, .links, .chips > .chip(.eng/.off, .lbl, .sub), .ship-head/.ship-range/.ship-bar/.ship-sec`.

Dark theme only. No light theme is planned; it is a cockpit tool.

Workspace navigation separates panel visibility/order from custom layout. Old synthesis layouts reveal the unified wishlist. The planner keeps inputs stable, guards asynchronous responses and separates recorded evidence. See [MATERIAL-PLAN.md](MATERIAL-PLAN.md).
