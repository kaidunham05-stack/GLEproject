# Aerial Image Viewer agent instructions

## Read before changing code

- Read the project's [STYLE.md](STYLE.md) for shared and language-specific
  conventions, including tests.
  The language-specific guide governs language-specific layout where the
  guides differ, such as JavaScript's attached `else` and `catch` clauses.
  Preserve intentional blank lines; avoid broad formatting changes.
- Read [README.md](README.md) for setup and usage and
  [ARCHITECTURE.md](ARCHITECTURE.md) for implementation and test boundaries.
- The contracts below describe the existing behavior; a student's explicit
  request to change a behavior takes precedence. Make improvements without
  assuming the historical machine, data, or environment is available.

## Product decisions to preserve

- Use light mode. Avoid dark-mode design ideas unless explicitly requested.
- This is a local Flask application. Serve on loopback port **5412**, never
  port 5000. Do not publish or deploy it without a request.
- Startup shows the server document chooser. Documents are stored in
  `documents.sqlite3`, with metadata and references only. Keep this runtime
  database out of commits. New documents use a **Background Images** layer and
  the last/default folder. New/Open/Close flush saves before switching; failed
  saves must retain the open view. Preserve schema versions and revision checks.
  Legacy browser state is available through an explicit import checkbox.
  Opening or creating a document must leave every item unselected, including
  documents with legacy saved selectedId values. Do not select during row creation.
  The chooser has Open/New tabs with keyboard navigation. Refresh the list on
  every opening, and show retry only on failure. Keep visible progress and
  aria-busy/inert feedback while loading/opening/creating; highlight button hover.
  List five documents per page, newest modification first, using server-side
  pagination. Reset to page 1 whenever the chooser opens. Keep Previous/Next
  controls and page/total counts for access to older documents, including >10.
- Use an Anaconda Python environment with the packages in `requirements.txt`.
  Node.js is optional: the existing JavaScript unit tests and syntax checks use it,
  but the app and Python checks do not. Report skipped checks and verify affected
  frontend behavior in a browser when Node.js is unavailable.
- Before running a full baseline or validating JavaScript changes, check whether
  `node --version` works. If Node.js is missing, ask the student whether to install
  it in the active Anaconda environment (for example, with
  `conda install -c conda-forge nodejs`). Do not install it without their approval.
  If they decline, continue with available Python and browser checks and clearly
  report that JavaScript unit tests and syntax checks were not run.
- Load the last used catalog from `catalog-settings.json`. When none has been
  chosen, use `sample-data` relative to the application folder. Accept relative
  and absolute paths, and preserve each document's own path. Mapped drives may
  resolve to UNC paths.
  Preserve the user's chosen folder rather than resetting it to the default.
- Folder controls in **File → Settings…** consist of a path field and **Scan and
  load** button. New documents also allow a folder path before creation, defaulting
  to the last used path. Show catalog status and scan progress visibly.
  The footer folder bar and empty left sidebar were removed. Keep the map full
  width, File on the left, branding on the right, and omit Local workspace.
- Layer rename/delete actions belong in Layers. Delete confirms removal of the
  layer and its images from this document, never from disk. Disable Delete when
  only one layer remains and guard both deletion handlers. Legacy zero-layer
  documents must still reopen. Label the removal action **Remove selected items**
  in both the Items window and context menu. Persist `excludedPaths` so removed
  images stay excluded after rescans.
- Keep the top bar compact (36px), with File styled as a flat menu label rather
  than a boxed button. Preserve hover/focus feedback and keyboard access.
- Preserve the documented File, Select and Add keyboard shortcuts. Route them
  through the command buttons, honor disabled states and modal dialogs, and keep
  Ctrl+A available for text selection in editable fields.
- Keep **Layers** and **Images** as compact floating windows. Images sits below
  Layers. The CRS badge, Layers window, and map controls share a top alignment.
  Header backgrounds match their containers. Images is collapsible.
  Its heading is `<layer name> Items`; do not repeat the layer name below it.
- Images initially belong to one **Background images** layer. Keep separate
  layer and image eye toggles. The **[+]** beside Layers opens its creation dialog.
  Moving the selection during creation is opt-in. When creating an empty layer
  with items selected, retain the source layer and selection for a subsequent
  Move to Layer action. The move dialog shows the source layer and includes a
  disabled current-layer entry, so an already-completed move is understandable.
- Clicking an image in Images selects its row and bounds in cyan and fits the
  map to it. Ctrl-click toggles individual items; Shift-click selects a range
  in displayed order. Right-click preserves an existing selection and offers
  **Move to Layer…**. Moves preserve order and visibility and save memberships.
  Switching layers clears ordinary selections belonging to the previous layer.
  Select → Select None clears the shared selection. Select All has In Layer and
  In Document choices; document-wide selection survives browsing layers and may
  span several layers. Include hidden items without changing visibility. Moves
  and removal must operate on all selected items across layers; show their count.
  Select all points/segments spans the document using a server-backed type filter,
  including hidden and unloaded features. Edit → Move selected items to layer
  uses the shared move dialog, counts all selected images and features, and
  waits for feature writes before moving image references. Preserve selection
  and image memberships on failed writes, dirty drafts or stale completions.
  Ctrl + left-click on the map toggles the topmost visible image under the
  pointer using the same selection; open/expand Items so the selection is
  visible. Do not change zoom or copy coordinates for this gesture. Map
  right-click offers the shared Move to Layer menu and preserves the selection.
  Map outlines are visible only while the Images list is expanded and the
  selected image and its layer are visible. Closing or
  collapsing the list must remove the outline; use `updateSelectionOutline()`
  and `setImagePanelOpen()` rather than bypassing this rule.
- Ctrl-clicking a point or polyline on the map only toggles shared selection;
  never open its table editor as a side effect. Tables remain accessible from
  Points/Segments group buttons. Edit → Delete selected items shares removal
  behavior with Items/context-menu controls, including image references and
  scoped vector exclusions. Disable deletion with no selection or while busy;
  wait for vector success before removing image references. Keep selection on
  failed writes/dirty-draft guards, and ignore stale document completions.
- Change the map CRS through the clickable CRS badge. Missing source CRS entry
  and image errors belong in Images, not the empty sidebar.
- Unmodified left-click on the map copies **`X<Tab>Y<Tab>0.0`**, shows a toast, and updates
  **Last point clicked** in the map status bar. Keep projected units and CRS
  labeling accurate; Z is a default value, not measured terrain elevation.
- Mouse panning uses the middle button. Left-click selects coordinates; left
  dragging must not pan or copy a point. Preserve touch drag/pinch navigation.
- Measure offers cumulative Distance, simple closed Area with light green fill,
  and Radius through three noncollinear points, in projected CRS units. Results
  update on clicks only. Reject invalid polygons without replacing the last
  valid shape. Esc removes temporary measurement graphics and resumes ordinary
  coordinate picking. Keep measurements out of document snapshots/autosave;
  discard them when changing document/catalog/CRS. Preserve middle-button pan.
- Add → Point repeats placement in the active layer until Esc. Add → Polyline
  uses clicked vertices plus Enter to save, then repeats. Esc cancels only the
  unfinished draft and exits. Points/Segments group entries in Items open paged
  table editors (25 rows) for geometry, label, color/fill or line width, CRS and
  visibility. Labels are not drawn on the map. Keep per-row Save/Discard/Delete,
  draft-preserving validation errors, and cross-page move/delete selections.
- Segment rows use **Edit vertices** to open a separate paginated XYZ table.
  Apply returns the local draft to the segment row; row Save persists it, and
  Cancel/Escape discards vertex-dialog edits. Keep source coordinates exact.
  While creating polylines, show clicked vertices as points and a live dashed
  preview from the last vertex to the pointer. Vertex points are creation-only;
  completed polylines remain plain lines. Cursor preview repaints overlays only.
- Point/segment/vertex table dialogs drag from empty space with the left button.
  Preserve normal controls, table editing, native modal behavior and keyboard
  access. Clamp dragged windows to the viewport and clean up captures/observers.
  Positions are page-local UI state, not document state.
- Selected points/polylines show a compact Selected items inspector below Layers
  and Items. Support width/color plus point fill, mixed values and partial style
  patches. Apply changes only to edited fields, including hidden/unloaded scoped
  selections and exclusions. Use server SQL style summaries and updates without
  downloading/replacing source geometry or rebuilding its spatial index. Preserve
  revisions, document isolation, stale-response guards and dirty table drafts.
  Keep the inspector heading/Apply visible while fields scroll on shorter screens.
- Store current points/polylines in SQLite feature rows with source CRS/XYZ
  (default Z 0), UUID, layer and styling. Do not migrate embedded development
  points. Browser document requests use external-feature metadata; snapshots must
  never replace unloaded vectors. Preserve unknown future `items`. Feature edits
  share the document save queue and optimistic revision. Query map features by
  padded viewport through the spatial index; page tables separately. Keep batches
  bounded, cancel/ignore stale requests, and retain the visible zoom-in notice
  for the 5,000-feature display cap. Changing folders must preserve new features.
- Preserve cursor continuation and geometry budgets (20k vertices/2 MB per
  spatial batch; 50k vertices/8 MB client cache). Truncated padded caches must
  reload for a changed viewport. FeatureSelection scopes and exclusions apply
  without downloading members; bulk SQL must target only matching document rows.
  DrawingTools owns active mode/async save epochs. Editor page cancellation and
  current-generation-only UI completion are required when changing these modules.
- Fit all visible layers (and Home) uses the union of visible feature and image
  bounds, respecting both layer and image eye toggles. Fit inside the map area clear
  of the CRS badge and floating panels so distant images are not obscured.

- Export offers layer points and selected points in GeoJSON/CSV. Prepare on
  the server after flushing queued writes; expose an explicit Download link in
  the status bar, with progress/errors. Keep blob URLs until replacement/close.
  Export exact source point rows, including unloaded/hidden points and scoped
  selection exclusions, independently of viewport caps or clustering. GeoJSON
  uses WGS84 XY with original XYZ/CRS/style properties; CSV preserves source
  coordinates. Do not imply an unknown Z datum is ellipsoidal height. Export is
  read-only, document-isolated and batched/spooled with response-owned cleanup.

- Culvert → Rational Method opens the non-modal `<culvert-panel>` workflow.
  Keep calculations in `aerial_viewer/culvert/` (SI internally, no Flask/DOM),
  print every warning, override reason and assumption in the PDF, and recalculate
  the report from the posted inputs so it matches the screen. Rainfall units are
  confirmed by the user, never assumed. Coefficients and design criteria come
  only from the cited CSVs in `reference/`; never add them to code, and keep
  PLACEHOLDER rows flagged in the interface and report. Do not present the
  synthetic sample IDF table as NOAA data. Culvert hydraulics follow FHWA HDS-5.
- Drainage → Trace drainage area (Alt+Shift+W) and Land cover… (Alt+Shift+C).
  Recognized land cover is only a suggestion the user checks and edits; C and CN
  come only from the reference CSVs (`curve_numbers.csv` from TR-55), and land cover
  without a listed value is reported, never estimated. Keep land cover clipped to
  the drainage area with no overlaps (the newer polygon wins).
- The culvert (design point) is placed in step 2, before the drainage area and Tc;
  step 7 only sizes it and offers Move culvert. Step 4 warns when traced flow-path
  segments do not reach the culvert inlet.
- Drainage → Place culvert (Alt+Shift+V) fills step 7 from LiDAR (WI DNR service,
  Dane 2017 county LiDAR, NAVD88 ft). LiDAR-derived values stay marked "not
  surveyed" and are stated as such in the report; never present them as surveyed.
- Step 7 can size a storm drain pipe instead (Manning flowing full, WisDOT FDM
  13-25). Pipe sizes, n and criteria come only from `reference/storm_drains/` and
  `reference/criteria/storm_drain_criteria.csv`.

## Rendering and data safeguards

- Source TIFFs and sidecars are read in place. Do not modify, move, delete, or
  generate overviews for the user's source imagery without a specific request.
- Catalogs, selected-folder settings, and imagery are runtime data. Keep them
  out of commits; preserve the existing ignore rules.
- Workspace snapshot/reconciliation functions belong in `static/workspace-state.js`;
  legacy browser persistence belongs in `static/workspace-storage.js`. Server
  document lifecycle belongs in `static/documents.js` and `aerial_viewer/documents.py`. Keep DOM nodes,
  tile URLs and caches out of snapshots. Preserve the existing saved-view key
  and shape. Read [ARCHITECTURE.md](ARCHITECTURE.md) before
  changing document behavior. Store source paths; catalog row IDs alone are
  not portable source references. Preserve reserved future `items` data on save.
- Keep `app.py` as the launcher. Reusable backend code belongs in the
  `aerial_viewer/` package; its web factory resolves templates, static files,
  catalogs, and settings relative to the project root.
- Image opacity is always 100%. Ignore old per-image opacity values in saved
  browser state. Layer wash is the supported way to lighten imagery.
- Wash color is fixed white. Composite a layer's imagery before applying wash
  so overlapping images do not create uneven bands. At zero wash, draw tiles
  directly to the map; retain the offscreen composite for positive wash.
- Tiles are cached for 24 hours. Their URLs include the source fingerprint and
  a renderer revision derived from `aerial_viewer/imagery.py`. If tile generation moves to
  another module, ensure changes there also invalidate cached tiles.
- Preserve TFW pixel-center placement, rotated footprints, CRS transformations,
  alpha/masks, and the shared signed tile grid when changing rendering.

- Generated disk tiles have a 5,000,000,000-byte payload budget, with obsolete
  revisions evicted before LRU down to 80%. Keep index overhead separate from
  payload accounting; cache files are disposable and ignored. Settings offers
  usage and Clear tile cache. Never store originals in this cache.
- Preserve independent raster/vector/overlay canvases and cursor-only status
  updates. Camera callbacks own viewport loading and saving; layer visibility
  changes must still refresh vector requests. Decoded tile images have a 128 MiB
  budget and must be closed on eviction; obsolete fetches must be aborted.
- Catalog manifests contain light references; load projected metadata spatially
  and keep image rows paged at 25. Preserve CRS/error forms outside the paged
  list. Fit/Home uses the complete visible extent, not only hydrated records.
- Adding a point/polyline must not clear or download a complete current-CRS
  feature cache. Append acknowledged new geometry; incomplete/clustered/capped
  caches refresh without blanking their current graphics. Ordinary feature edits
  swap refreshed geometry atomically. Document/CRS resets still clear stale data.
  Resize vector canvases only when pixel dimensions change. Feature-only writes
  must preserve the saved metadata fingerprint so server JSON key ordering does
  not trigger redundant PUTs; keep real concurrent metadata changes dirty.
- Vector clustering/simplification is display-only. Keep source/editor geometry
  exact, scope selection server-backed, resolution in viewport keys, and the
  existing geometry/byte caps. Do not merge clusters from different grid extents.

## Verification and operations

Read [ARCHITECTURE.md](ARCHITECTURE.md) for component ports and test boundaries.
Use autonomous elements for cohesive UI behavior: `application-menu` owns menu
navigation, shortcuts and dismissal; `feature-editor` owns point/segment table markup and drafts.
Keep data/revision logic in controllers and viewport fetching independent of DOM.
Preserve disconnect cleanup, local queries and unique IDs for element instances.

Run checks relevant to every changed path from this folder:

```powershell
python scripts/check.py static/feature-editor.js
python scripts/check.py --list static/application-menu.js
python scripts/check.py --all
```

Pass all changed paths to the selector; do not assume the parent repository's
Git diff lists this project. Known module contracts select focused tests;
unknown/shared code falls back to all tests. Keep those contracts current.
Use a full baseline for broad refactors/releases, then only repeat checks justified
by new edits/failures/dependency uncertainty. UI composition and CSS also need a
focused browser check. Do not delete meaningful tests to shorten the test run.

- Use an available browser for focused UI verification. Report a browser check
  as unverified if the environment does not permit it.
- A temporary QA server can use port 5413. Stop owned temporary servers and
  remove their fixtures afterward. Keep the intended viewer on 5412 running.
- Templates reload automatically and asset URLs are versioned. Refresh after
  frontend edits only if using a test server without AUTO_RELOAD. The normal
  app.py launcher uses Werkzeug's Python reloader on 5412 and browser polling
  for frontend refresh. Wait for it instead of starting duplicate listeners.
  Browser reload guards flush saves, preserve the active document, and defer
  while inputs, dirty editor rows or polyline drafts are active. Keep the
  interactive debugger disabled. Runtime data must not trigger reloads.
  Identify the exact listener and command before manually stopping any process.
- For documentation-only changes, check documentation consistency; do not
  restart the viewer or run unrelated rendering tests.
