# Architecture and development guide

# Server documents and workspace boundaries

The application opens with a chooser of server-saved documents. A document owns
its name, catalog root, projection, logical layers, image paths/visibility and
memberships, and viewport. New documents start with Background Images and the
last/default catalog folder, editable before creation. The fallback is the relative
`sample-data` folder. Relative paths are resolved against the application root;
each document keeps its chosen path and the last successful folder becomes the
default for new documents. Source TIFFs remain external.

## Responsibilities

- `static/application-menu.js`: autonomous menu element, owns keyboard navigation,
  shortcuts, nested popovers, dismissal and listener cleanup; commands stay in
  controllers.
- `static/feature-editor.js`: autonomous point/segment editor with scoped markup,
  per-instance IDs, pagination, drafts and injected data/selection ports.
- `static/feature-viewport.js`: DOM-free bounded viewport requests and cache.
  `static/features.js` is now the persistence/selection coordinator, delegating
  both editor and viewport responsibilities. See the component section below.
- `aerial_viewer/documents.py`: SQLite document storage, schema version 1,
  transactional writes and optimistic revision checks. `documents.sqlite3`
  is separate from regenerable per-folder catalog indexes.
- Document metadata and feature writes may carry an operation ID. The store
  records a bounded set of transaction-bound receipts and verifies matching
  content and revision on replay; other clients may still omit the ID. The
  browser retries a lost response with the same ID and holds uncertain writes
  until they can be confirmed. A later competing revision remains a conflict.
- `aerial_viewer/web.py`: document list/create/read/save endpoints alongside
  catalog and tile routes. Document saves contain JSON metadata, never pixels.
- `static/documents.js`: startup chooser, New/Open/Close, queued autosave,
  immediate Save, failure reporting and tab-close warning for unsaved changes.
  Switching waits for a successful save; failures retain the current view.
- `static/workspace-state.js`: plain snapshots and reconciliation against current
  catalog metadata. Relative source paths take precedence over catalog row IDs.
- `static/workspace-storage.js`: retained legacy browser snapshot adapter for
  explicit import. It no longer owns active document autosave.
- `static/viewer.js`: DOM bindings, catalog loading, layers and selection.
- `static/map.js`: rendering, navigation and tile caches without persistence.
- `static/measurements.js`: temporary click-driven planar geometry and overlays.
  `static/drawing-tools.js` owns the active tool and status text; `map.js` renders it. These
  measurements never enter document snapshots or the future `items` collection.
  Esc or changing document/catalog/CRS clears the tool.
- `aerial_viewer/features.py`: feature validation, projection, paginated queries,
  visible extents and SQLite R-tree indexing. `features` rows belong to a document
  and logical layer; `feature_bounds` indexes WGS84 envelopes. The document store
  handles atomic writes/revision checks. No legacy point migration is performed.
- `static/features.js`: Points/Segments group entries and persistence/selection
  coordinator. Its editor and cache use explicit ports rather than page globals.
- `static/document-features.js`: streamed feature drawing and geometry hit tests.
  Source XYZ/CRS stay separate from projected display positions. Labels stay off
  the map. Older point helper/projection APIs remain for existing unit coverage,
  but the current browser uses only the paged feature API.

The snapshot's legacy `layers` array represents image entries and `groups`
represents logical layers. A document has a UUID, name, schema version, revision,
timestamp and JSON state. PUT requires the latest revision and returns 409 on
conflict. Unknown future state fields and `items` survive ordinary viewer saves.
DOM nodes, tile URLs, raster pixels and caches are excluded from snapshots.
`excludedPaths` records images removed from this document. Reconciliation filters
these paths before considering saved or newly discovered catalog images. Layer
deletion removes its images and saves exclusions. The UI preserves the final
layer by disabling Delete and guarding both handlers. Existing zero-layer
documents remain readable and do not attempt to restore a raster viewport.

File contains document commands and Settings. Folder paths are editable in the
new-document chooser and Settings dialog; Layers provides rename/delete and
Items provides image removal.
The Select toolbar menu supports clearing selection or selecting a whole layer
or document. Document-wide selection spans groups and survives layer browsing;
move/removal commands use the complete selection. Hidden items are selectable
without being made visible. Selection remains transient; snapshots retain only
the primary selected ID for compatibility. Document opening ignores that saved
selection and starts with no selected items; rescans within an open document
can retain its current primary selection.
Select all points/segments uses a document-wide, server-backed type filter with
explicit IDs and exclusions; style, move, delete and point export honor the same
filter. The Edit move command summarizes matching features by source layer without
downloading geometries, then moves vectors before changing image references.

## Operations and limits

Back up `documents.sqlite3`; catalog databases can be regenerated but document
arrangements cannot. Existing browser state is not discarded and can be imported
with the chooser's checkbox. Database records are listed at every startup;
documents are never opened automatically from browser storage.

The demo currently shares one active image catalog per server. Use one editing
tab when switching documents with different roots. An unavailable folder leaves
the chooser open with an error and the stored document unchanged. Revision
conflicts preserve the current view rather than overwriting another save.

Feature records use `{id, type, name, groupId, visible, coordinates, crs, color,
fill, width}`. A point has one XYZ triple; a polyline has 2–10000 triples.
IDs use a kind prefix plus UUID. Editing coordinates uses each row's source CRS.
The browser GETs documents with `?features=external`; metadata snapshots use
`featureStorage: "server"` and do not replace unloaded features. Feature GET/POST
requests use `/api/documents/<id>/features`. GET supports group/kind/page,
bbox/crs/visible groups, and extent-only queries. POST upserts, moves or deletes
records with the document's revision. Metadata and feature writes share one queue;
new metadata changes during a feature write remain dirty for the next save.
Deleting a layer cascades its feature rows/index entries in the same transaction.
Table drafts and pending feature requests protect against accidental tab closing.
Add Point repeats until Esc; Add Polyline uses clicks plus Enter to save and repeat.
Esc removes only an unfinished draft. Additional element types can use the
reserved `items` collection. Point export is available in GeoJSON and CSV; see
[README.md](README.md#exporting-points). Document deletion and multiple simultaneous
catalog sessions are not currently supported.

## Verification

Run `python scripts/check.py --all`. Python tests run without Node.js; the
checker runs JavaScript unit tests and syntax checks when Node.js is available
and explicitly reports them as skipped otherwise. Use `--require-javascript`
to fail on skipped JavaScript checks, and verify affected UI behavior in a
browser. Tests cover database restart
persistence, isolated document state, invalid input, revision conflicts, snapshots,
catalog reconciliation including changed row IDs, and existing rendering/input.


# UI components and focused checks

The application uses native autonomous custom elements, without a framework or
build step. Light DOM preserves the existing stylesheet and native dialog/popover
accessibility. Register components before `viewer.js` inventories page nodes.

- `<application-menu>` wraps declarative buttons/popovers. It owns arrow-key
  navigation, nested-menu navigation, dismissal and document-wide shortcuts.
  Shortcuts activate the same command buttons, respect modal dialogs and enabled
  states, and leave Ctrl+A available for editing text. Controllers still own
  command actions and enabled state. It does not know about Flask, document saves
  or maps. See [README.md](README.md) for the shortcut list.
- `<feature-editor id="feature-editor">` owns the point/segment dialog, markup,
  pagination, rows, drafts, errors and listener cleanup. Configure it with
  `request`, `mutate`, `groups`, `activeGroup`, `selectionState`, `onSelection`,
  `removeSelection`, and `moveSelection` ports. Call `open(kind, groupId)` or
  `reset()`. Source coordinates, styling, save/discard and validation retain their
  previous behavior. Per-instance IDs and local queries allow independent editor
  instances without global ID collisions. Data ports can be replaced in tests.
- `<vertex-editor>` owns a separate, paginated XYZ dialog for a segment row.
  `open(coordinates, {name, crs, onApply})` copies exact source coordinates into
  a local draft; Apply validates and returns a copy to the row, whose Save still
  owns persistence. Cancel/Escape/reset discard local edits. It renders 25
  vertices at a time with insert/remove controls, guards reloads while open,
  and clears callbacks when the owning editor resets or disconnects.
- `draggable-window.js` attaches pointer dragging to the editor dialogs, ignoring
  controls/table cells and backdrop clicks. It clamps movement after dragging,
  resizing or changing content, with capture/observer cleanup through the owner's
  AbortSignal. Positions are transient page UI state, never document metadata.
- `<selection-properties>` owns mixed-style fields and partial patches for shared
  point/polyline selections. Configure `load(selection, signal)` and
  `save(selection, styles)` ports; `update(key, selection, enabled)` cancels stale
  reads and resets drafts for changed selections/revisions. It never fetches
  geometry. FeatureController coordinates guarded writes through the save queue.
  The viewer's ResizeObserver positions it below Items and reserves space; only
  its fields scroll, keeping the heading and Apply control visible.
- `FeatureController` coordinates writes, layer group counts and shared selection.
  It delegates editor behavior instead of rendering table rows.
- `FeatureSelection` represents explicit IDs, layer/document scopes and exclusions.
  A scope may filter points or polylines; explicit IDs can add other types.
  Scope selections do not enumerate unloaded members. Tables, maps, style and
  export queries, and bulk SQL operations use the same membership/payload contract.
- `DrawingTools` owns the active point/polyline/measurement mode, transitions,
  Escape cleanup, measurement updates and polyline save epochs. An old asynchronous
  completion cannot remove a newer draft. `viewer.js` supplies map/document ports.
- `FeatureViewport` owns debounce, padding, batching, cancellation and cache limits.
  It accepts data/map ports and a status callback, with no editor/DOM dependency.
- Dense viewport caches distinguish completeness from padded coverage. Visible
  geometry loads first; cursor-paged server batches and client vertex/byte caps
  bound long polylines. Editor page requests abort on replacement/reset/close;
  only the current generation can show errors or enable the table.
- `document-features.js` remains pure drawing/hit-testing geometry. Its tests are
  separate from viewport-fetch tests, so changing one does not rerun the other.
- `polyline-draft.js` renders temporary vertex markers and a dashed segment from
  the last clicked vertex to the pointer. Cursor movement schedules only overlay
  painting while a draft exists; saved feature drawing stays unchanged.

Element listeners use AbortController and disconnect cleanup. Editor resets
invalidate pending page results. Never move database/revision logic into elements
or make UI tests load real imagery. Other dialogs may adopt this pattern when
changed; avoid wrapping markup in elements that still leave their behavior in
`viewer.js`.

## Running only relevant checks

From the project folder, in your configured Python environment:

```powershell
python scripts/check.py static/feature-editor.js
python scripts/check.py static/application-menu.js
python scripts/check.py static/feature-viewport.js
python scripts/check.py aerial_viewer/features.py
python scripts/check.py --list static/feature-editor.js
python scripts/check.py --all
```

Pass **every changed source/test path**, relative to the project root (or absolute).
The command does not infer an incomplete Git diff, which is useful while this
project is an untracked folder in its parent repository. JS imports, including
dynamic imports, select dependent test files. The coordinator and entry point
have explicit composition contracts. Python has explicit module/API contracts;
web factory, shared configuration, unknown code and dependency changes fall back
to all tests. Add a contract when introducing a module, otherwise the conservative
fallback remains. Changed test files run themselves. Markdown needs no automated
checks; CSS needs a browser check. JS syntax checks apply to changed JS modules
when Node.js is available; otherwise they are explicitly reported as skipped.

Typical selections:

| Change | Automated scope | Browser check |
| --- | --- | --- |
| Point/segment/vertex editor | related editor draft contracts | affected row/page interaction |
| Application menu | menu navigation and shortcut contracts | affected menu/keyboard interaction |
| Feature viewport | 2 request/cache tests | pan/zoom when behavior changes |
| Feature backend | feature API and document persistence contracts | affected data flow |
| Selection styles | style API, inspector and selection contracts | mixed values and Apply |
| UI composition | menu/editor/document/selection contracts | composed interface |
| Unknown/shared change | full suite | as appropriate |

Run the full suite once for a broad refactor or release baseline. After that,
repeat only affected checks unless a failure, new change, or uncertain dependency
requires more. Keep contract boundaries updated rather than deleting meaningful
tests to make the suite smaller. `tests/test_check.py` protects narrow selections
and the unknown-file fallback. Browser verification complements contract tests;
it is not replaced by synthetic DOM tests.


## Raster and display performance boundaries

- `TileCache` in `aerial_viewer/tile_cache.py` owns generated PNGs, revision keys,
  concurrent same-tile locking, usage accounting and 5 GB eviction. Its SQLite
  counter avoids summing all tile sizes on every write. Test with
  `tests/test_tile_cache.py`; catalog integration remains in `test_catalog.py`.
  Tile routes fall back to direct rendering if cache initialization or I/O fails;
  an uncached response reports the condition to the viewer and is not stored by
  the browser.
- `CatalogViews` owns projected metadata/R-tree queries and invalidation.
  `RasterCatalog` owns debounced spatial metadata requests, cancellation and
  current-view membership. Failed requests retain the last view, report status,
  and retry with exponential backoff capped at 30 seconds. Full metadata stays
  out of saved documents.
- `ImageMap` owns raster/vector/overlay canvas invalidation, center-prioritized
  fetches and the 128 MiB decoded bitmap LRU. Cursor callbacks are separate
  from camera callbacks. `map-performance.test.mjs` tests these boundaries and
  stale raster metadata; compositing/navigation tests retain their own fixtures.
- `vector_lod.py` clusters dense points with SQL aggregates and simplifies
  display lines. `test_features.py` checks complete cluster counts, closer-view
  points, and unchanged editor geometry. FeatureViewport includes resolution in
  its cache key and does not merge incompatible visible/padded cluster grids.
- `tile-cache-controls.js` binds settings usage/clear controls. Clearing cached
  PNGs does not clear browser bitmaps, source images, catalogs, or documents.

The selector knows the new Python module contracts; JavaScript imports connect
performance tests to raster loading and map rendering automatically.


FeatureViewport.insert accepts acknowledged source records already in the map
CRS. Complete small caches append without fetching; incomplete, clustered or
capped caches retain their current graphics and refresh. invalidate with
`{preserveFeatures: true}` swaps the whole replacement after paging, avoiding
empty/partial refresh frames. Default clear/invalidate still removes old
geometry when switching documents or CRS. The controller checks document and
projection identity before inserting an asynchronous result. Regressions live
in feature-viewport.test.mjs; JSON-order/save-queue coverage is in
documents-ui.test.mjs. Feature-only acknowledgements retain the previous saved
metadata fingerprint because their server operation does not change metadata.


PointExporter (`static/point-export.js`) owns export-menu availability, save-queue
flushing, snapshotting selection, request cancellation, progress, and the explicit
download link. It is configured with session/selection/layer/summary/readiness
ports; update on shared selection/count changes and cancel on document close.
Blob URLs are released on replacement/disposal, never before the user downloads.
The document session exposes `flush()` as a read-only barrier through queued saves.
`point-export.test.mjs` covers those boundaries and default fetch binding.

`aerial_viewer/point_exports.py` owns export validation, document-scoped SQL,
batched reprojection and serialization. A consistent read transaction builds a
2 MB memory spool that rolls to a temporary file; the response owns and closes
it, including on disconnect. GeoJSON geometry is WGS84 XY; source XYZ/CRS/style
remain properties. CSV stays in source coordinates. `test_point_exports.py`
covers complete multi-batch layers, hidden points, scoped exclusions, mixed
geometry, isolation, projection, Unicode/quoting and invalid/empty requests.


## Areas to investigate

Historical review suggested checking conflicting embedded and sidecar georeferencing, and visible-tile working-set pressure with many overlapping images. Reproduce and measure against the current code before treating either as a current defect. Do not modify source imagery when investigating.


# Culvert design (Rational Method and PDF report)

- `aerial_viewer/culvert/`: calculation and report package with no Flask or
  browser imports. Values are SI internally; `units.py` converts for display.
  `rainfall.py` parses IDF CSVs (tidy or NOAA PFDS, with the header's site
  latitude/longitude) and interpolates log–log; `time_of_concentration.py`
  implements TR-55 segments; `reference.py` loads the cited CSVs in `reference/`
  (C, Cf, design criteria; PLACEHOLDER rows reported, missing files or columns
  stop the calculation); `rational.py` computes composite C and Q with no built-in
  coefficients; `hydraulics.py` (HDS-5, in feet and ft³/s) and `sizing.py`
  (criteria, size selection, check storms) size the culvert; `geometry.py` computes planar polygon areas and
  WGS84 coordinates; `design.py` combines them into one result dictionary used
  by both the interface and the report; `project.py` resolves the project
  folder, dataset status, saved inputs and safe output/rainfall paths;
  `figures.py` (matplotlib) and `report.py` (reportlab) write the PDF.
- `aerial_viewer/culvert/landcover.py`: land cover as a raster of class codes
  covering the drainage area in the map CRS (`LandCoverGrid`, at most 1.5 million
  cells, never finer than 0.5 m). `recognize()` classifies RGBN bands; `paint()`,
  `pick()` and `replace()` edit the grid; `polygons()` traces simplified display
  polygons with `rasterio.features.shapes`; `summarize()` returns areas, C, CN and
  the composite values from the reference tables. Keeping a raster means land cover
  never overlaps and is always clipped to the drainage area.
- `aerial_viewer/culvert_landcover.py`: reads the raw bands of overlapping catalog
  images, decimated to about the grid resolution, and warps them onto the grid.
- `aerial_viewer/culvert/elevation.py`: `ElevationModel` reads DEM GeoTIFFs in
  the project's and the application's `data/elevation/` (vertical units, datum and
  source from a `.json` sidecar), samples ground bilinearly in metres, and gives
  profiles and polygon statistics; `culvert_elevations()` derives length, slope,
  end grounds and road crest for a culvert line; `lowest_point()` and
  `suggest_culvert()` propose a culvert at a drainage area's lowest ground
  (`/api/culvert/elevation/suggest`, which downloads the area's DEM when needed). `dnr_elevation.py` downloads a site
  box from the WI DNR LiDAR `exportImage` service (EPSG:7599, float32, -9999 no data)
  and rewrites it with an explicit CRS.
- `aerial_viewer/culvert/storm_drain.py`: circular storm drain sizing by Manning's
  equation (full flow, required diameter, partial-flow depth by bisection on the
  central angle, minimum slope) and `size_storm_drain()` against the FDM 13-25
  criteria. `design_rational()` runs it instead of the culvert when
  `inputs.structure == "stormDrain"`; the report's section 5 and `results.csv`
  follow the same switch. Tests: `tests/test_storm_drain.py`.
- `aerial_viewer/culvert_imagery.py`: renders catalog imagery for the measured
  area's extent with the tile renderer, so the report's site map does not depend
  on the browser view; the browser capture is only a fallback.
- `aerial_viewer/culvert_routes.py`: `/api/culvert/options`, `/project` (GET
  inspect, POST save), `/landcover`, `/elevation/download`, `/elevation/culvert`
  (downloads first when asked and nothing covers the culvert), `/elevation/sample`,
  `/rational`, `/report` and `/output`. `/rational` and `/report` pass the
  elevation model to `design_rational()` for the drainage area's relief.
  `/landcover` is stateless: the browser sends the drainage polygon and the encoded
  grid (zlib + base64) with each action (`recognize`, `paint`, `pick`, `replace`,
  `summary`), and the server refuses a grid made for a different drainage area. The report endpoint
  recalculates from the posted inputs, so the PDF matches the screen.
- `static/culvert-panel.js`: autonomous `<culvert-panel>` element owning the
  non-modal workflow window, drafts and listeners. Configure `request`,
  `mapState` (current measurement, last clicked point, CRS) and `captureMap`
  (`ImageMap.capture()`: raster + saved vectors, without temporary overlays).
  `static/culvert-units.js` mirrors display-unit conversions for unit toggles.
  `setWatershed()`, `drainage()`, `folder()` and `applyLandCover()` are the
  entry points for the Drainage menu and the land cover window.
- `static/land-cover-panel.js`: autonomous `<land-cover-panel>` window. Ports:
  `request`, `folder`, `drainage`, `showLandCover` (map overlay), `startTool` /
  `stopTool` (DrawingTools "paint" mode), `traceDrainage` and `useInWorkflow`.
  `wantsPoint()`/`pickAt()` let viewer.js route a plain map click to Click patches.
  Pure row helpers are in `static/land-cover-rows.js`.
- `static/drawing-tools.js` adds the `trace` (drainage area) and `paint` (land
  cover) polygon tools; both close with Enter or the first vertex and call
  `onPolygon(type, points, crs)`. `ImageMap.landCover` draws the polygons under
  the dashed drainage outline. The `culvert` tool takes two clicks (inlet, outlet)
  and calls `onPolygon("culvert", …)`; `CulvertPanel.setCulvertLine()` stores the
  line, sets the outlet and fills step 7's LiDAR fields, and `ImageMap.culvertLine`
  draws it. Placement and the culvert/storm drain choice live in step 2 (the design
  point comes before the drainage area and Tc); placing returns to step 2 unless the
  user moved the culvert from step 7. `updateFlowPathCheck()` compares the ends of
  segments traced in step 4 (kept on each row as `tracedPath`, not saved) with the
  culvert inlet.
- The project folder defaults to the application folder (`data/`, `reference/`,
  `output/`), or `sample-project/` until `data/rainfall/` exists. A project's own
  `reference/` folder overrides the application's.
- Culvert inputs are stored in `<project>/culvert-project.json`, not in viewer
  documents. Project `output/` files and saved inputs are runtime data.
- Routes live under `/api/culvert/...` rather than the `/api/documents/<id>/...`
  form suggested in `requirements/Miscellaneous.md` §6, because the workflow is not
  yet tied to document features (polygons are a later phase).
- Tests: `tests/test_culvert.py` (hand-computed equations, worked example, API,
  path guards), `tests/test_land_cover.py` (recognition on synthetic RGBN images,
  editing, composite CN, API), `tests/culvert-units.test.mjs`,
  `tests/test_elevation.py` (DEM sampling, culvert elevations, DNR download with a
  stand-in service, API), `tests/land-cover-rows.test.mjs` and the trace and culvert
  tests in `tests/drawing-tools.test.mjs`.
