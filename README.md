# Aerial Image Viewer

A local Flask viewer for aerial TIFFs in a folder you select through the web
app. A small synthetic GeoTIFF is included in `sample-data/` so a fresh copy
can be explored without access to the original imagery.
A SQLite catalog keeps their file locations, bounds, coordinate
systems, affine transforms, and rendering metadata. The server reads the
original TIFFs to produce the visible map tiles.

## Run

Students can use an Anaconda environment and a modern web browser. Python 3.13
was used for the handoff checks; other compatible versions may work. From this
folder in an Anaconda terminal:

```powershell
conda create -n aerial-viewer python=3.13
conda activate aerial-viewer
python -m pip install -r requirements.txt
```

You may use a suitable existing Anaconda environment instead. Start the viewer:

```powershell
python .\app.py
```

Open [http://127.0.0.1:5412](http://127.0.0.1:5412). Press Ctrl+C in the
terminal to stop the server.

`python app.py` enables development auto-reload on port **5412**. Python edits
restart the server; JavaScript, CSS and template edits refresh connected pages
after roughly two seconds. The browser waits for document/feature saves, then
reopens the active document with its saved view. Refresh is postponed while an
input is focused, an editor row has unsaved changes, or a polyline is unfinished.
Finish/discard that work to allow the pending refresh. Runtime images, databases
and catalog settings do not trigger refreshes.

On first launch, the default image folder is `sample-data`, relative to the
application folder. Each document remembers its folder. The last folder used
becomes the default for new documents and is remembered in `catalog-settings.json`.
If it later becomes unavailable, enter another path when creating a document.
A saved absolute path from another computer is not portable.
The sample uses EPSG:3857 with arbitrary coordinates; it is not real aerial
imagery or survey data. SQLite is included with Python.

## Student handoff

The handoff includes the application, tests, development guidance, and synthetic
sample. It excludes the instructor's real imagery, saved documents, catalog
indexes, tile cache, machine-specific settings, and Python environments. Each
student's copy creates its own runtime files. To use real imagery, enter a local
folder when creating a document or change it in **File → Settings…**.
Use imagery you are authorized to access and retain any sidecars it requires.

Start an agent in this folder and point it to [AGENTS.md](AGENTS.md). The
[architecture guide](ARCHITECTURE.md) describes the data model and component
boundaries; [STYLE.md](STYLE.md) records the project's coding conventions.

## Documents

At startup, use the **Open document** tab to choose a saved server document,
or the **New document** tab to name and create one. The list refreshes whenever
the chooser opens; File → New selects the New tab directly. Loading/opening/
creating shows progress and temporarily blocks duplicate clicks. A retry button
appears only if the list request fails.
The list shows five documents per page, ordered by last modification with the
newest first. Previous/Next controls reach older documents and show the current
page and total count. Opening the chooser resets to the five most recent entries.
New documents start with **Background Images** and offer the default/last-used
image folder, which can be changed before creation. The initial map projection
comes from that folder's imagery.
Opening a document starts with no selected items, regardless of its saved selection.
Use **File → Settings…** for the image folder and the CRS badge for projection.

**New**, **Open**, and **Close** return to the chooser after saving the current
document. **Save** saves immediately; changes also autosave after a short pause.
If saving fails, the view stays open so you can retry. A revision conflict never
silently overwrites another save. Avoid closing a tab while its status is unsaved.
If a save response is lost, the viewer retries the same operation without applying
it twice. If the outcome remains unknown, keep the tab open and use **File → Save**
after the connection returns. For a feature edit, check the map after confirmation
before repeating the edit. A genuine conflict still needs separate resolution.

File shortcuts are **Ctrl+N** for New, **Ctrl+O** for Open, **Ctrl+S** for Save,
and **Ctrl+Shift+W** for Close document. Shortcuts are inactive while a dialog is open.
Use **Ctrl+A** to select all in the document, **Alt+Shift+A** to select all in
the active layer, and **Alt+Shift+D** to clear the selection. **Alt+Shift+P**
starts adding points, and **Alt+Shift+L** starts adding polylines. Ctrl+A retains
its usual text-selection behavior in editable fields.
Browsers may reserve some key combinations and prevent the viewer from receiving them.

Documents live in `documents.sqlite3` beside `app.py`. Back up this file to keep
your documents. It stores names, schema versions, revisions, image folder paths,
projection/view settings, logical layers, and image references/memberships.
Image pixels remain in their source folders. Current image paths allow references
to survive rebuilt catalog row IDs. Points and polylines live in separate
`features` rows in the same SQLite database, with an R-tree spatial index.
Document `items` still preserves unknown future item types.

To keep an arrangement from before documents were introduced, enter a document
name and check **Import previous browser workspace** when creating it. The old
browser entry is preserved. New documents otherwise start with a clean layer.
The demo uses one active image catalog per server; use one editing tab at a time
when switching documents with different image folders.

## Image folder and layers

1. Enter an image folder when creating a document, or open **File → Settings…**
   for an existing document, enter the folder path, and select **Scan and load**.
   Use an absolute path or a path relative to the application folder, such as
   `sample-data` or `images/flight-2020`. Mapped drives and UNC network paths
   work when your Windows account has access. The dialog shows progress and
   reports errors; an unsuccessful scan keeps the existing document view.
   Put `.tif` or `.tiff` images in that folder, including subfolders. Keep
   each image’s sidecars beside it. For example:

   ```text
   aerial-image-viewer/
     images/
       flight-2020/
         orthophoto.tif
         orthophoto.tfw
         orthophoto.prj
         orthophoto.tif.ovr
   ```

2. The app scans the selected folder and writes its SQLite database under
   `catalogs/` beside `app.py`. Each folder has its own catalog.
   Selecting another folder loads its available images into the map.
3. Use **Scan and load** after adding, replacing, or removing image files or
   sidecars. Scans check sizes and modification times. Unchanged ready images
   reuse their saved metadata.
4. An image without a CRS appears in **Images** with a **Save CRS** field.
   Enter its source EPSG code, such as `7599` or `EPSG:7599`. The assignment is
   saved for that image in SQLite.
5. Images start in one **Background images** layer. The **[+]** beside **Layers**
   opens the creation dialog. Moving selected items during creation is optional
   and off by default. Creating an empty layer preserves the source selection
   so you can immediately use **Move to Layer…**. An eye beside each layer name controls all its images, and each image
   has its own eye toggle. Select a layer to show its images in the separate
   floating Items window below **Layers**, headed `<layer name> Items` (for
   example, **Background images Items**). Click its heading to
   collapse or expand the list. **Wash strength** applies a white wash to the
   layer’s combined imagery. These settings are saved with the view.
   Click an image in the floating **Images** window to select it and fit it on
   the map. A cyan border marks the selected row and image bounds.
   Closing or collapsing **Images** hides the map’s selection outline.
   Use **Ctrl-click** to add or remove items from the selection, or **Shift-click**
   to select a range. Right-click a selected item, choose **Move to Layer…**,
   select the destination, and click **Move items**. The selected items move
   together, retaining their order and visibility. Layer memberships are saved
   with the view. Use **[+]** first if you need a new destination layer.
   The move dialog identifies the current layer and lists it as a disabled
   **(current layer)** entry alongside available destinations.

Select a layer and use **Rename layer…** or **Delete layer…** in the Layers
window. Deleting a layer removes its images from the document after confirmation.
The final layer cannot be deleted; its Delete control is disabled.
Select images and use **Remove selected items** in Items or its right-click
menu to remove them from the document. Removed paths are saved as exclusions;
scanning and reopening do not add them back. Source TIFFs are never deleted.

The toolbar's **Select** menu offers **Select None** and **Select All → In Layer**
or **In Document**. In Layer replaces the selection with every item in the active
layer. In Document selects across all layers and preserves that selection when
browsing layers. Hidden items are included, without changing their visibility.
**Select all points** and **Select all segments** replace the selection with that
feature type across the document, including hidden items and items not loaded on
the map. You can still add or remove individual features from the selection.
The Items window reports the selection count; only visible imagery receives map
outlines. Move to Layer and removal act on the entire cross-layer selection.
Use **Edit → Move selected items to layer…** to choose a destination for selected
images and features. The dialog shows the selected count and source layers.

TIFFs are indexed recursively. ZIP archives are ignored. World files and PRJs
match the TIFF’s filename stem, ignoring case. The supported world file
extensions are `.tfw`, `.tifw`, `.tiffw`, and `.wld`. Keep one world file
per image. Adjacent `.aux.xml`, `.ovr`, and mask files remain available to
GDAL while it reads the source TIFF.

## Points, polylines, and feature tables

Choose **Add → Point**, then click the map repeatedly to place points in the
currently selected layer. The status bar indicates placement is active.
**Esc** stops placement while keeping all added points. Choosing a measurement
tool also ends placement. Pan with the middle mouse button as usual.

The layer's Items window contains **Points (count)** and **Segments (count)**
group entries. Click one to open its table, with **25 rows per page** and
Previous/Next navigation. Individual features no longer fill the floating list.
Point rows edit label, X/Y/Z, source CRS, outline color, fill color/on-off, and
visibility. X and Y display four decimal places; their full stored precision is
retained unless the coordinate is edited. Labels are not displayed on the map. Segment rows edit label,
source CRS, line color/width, and visibility. **Edit vertices (count)** opens a
separate table with X, Y and Z columns, vertex numbers, and 25 vertices per page.
Insert/remove controls preserve vertex order. **Apply to row** returns edits
to the segment row; choose that row's **Save** to persist them or **Discard**
to revert them. Cancel/Esc in the vertex table discards its local edits.
Each row has **Save**, **Discard**, and **Delete**. Unsaved edits block paging
and closing until saved/discarded; failed validation preserves the draft.
Move point, segment and vertex table windows by holding the left mouse button
on their header or another empty part of the window and dragging. Inputs,
buttons and table cells retain their normal behavior. Windows stay within the
browser viewport; their position is remembered while the page stays open.
Checkbox selections support moving to another layer and deleting selected rows.
Selections can span table pages. Layer visibility/deletion applies to both kinds.

Selecting points or polylines shows **Selected items** below Layers and Items.
Edit polyline width/color or point outline width/color and fill, then choose
**Apply styles**. Color swatches and hex fields are available. Mixed values are
marked; only fields you change are applied. A mixed point/polyline selection
has separate controls for each kind. Changes include selected hidden/unloaded
features and respect Select All exclusions; they do not change coordinates.
Clear the selection to hide the panel. Save/discard pending table edits before
applying styles. On smaller screens, the style fields scroll while the heading
and Apply button remain accessible.

Choose **Add → Polyline**, click vertices, and press **Enter** to save a line
with at least two distinct vertices. The tool stays active for another line.
After the first click, a dashed preview follows the pointer from the last
clicked vertex. Clicked vertices appear as small points during creation only;
saved polylines are plain lines. Pointer previews do not repaint imagery.
**Esc** discards the unfinished draft and exits, keeping completed polylines.

Points autosave with the document and reappear when it is reopened, initially
unselected. They retain X, Y, default Z `0.0`, and their original coordinate
system; changing the map CRS reprojects their display. Changing the image folder
keeps document points. Placement clicks do not copy coordinates to the clipboard.

The browser opens documents with feature counts rather than all geometry.
Tables fetch a single page. The map requests spatially indexed features in a
viewport padded by 50% on each side, in batches of at most 500. The cached area
reduces requests while panning; stale requests are cancelled/ignored. The display
cache caps at 5,000 nearby features and shows a zoom-in message if more match.
Edits use queued, revision-checked writes independent of document metadata saves.
Fit/Home includes the full visible feature extent, including unloaded features.
Legacy embedded development points are not migrated.

Dense views prioritize the actual screen before preloading. Truncated caches
reload when panning, even inside their padded extent. Spatial batches are capped
at 20,000 vertices and 2 MB of feature geometry; cursor continuation avoids gaps
when a response contains fewer than the requested number of features. The client
cache also caps at 50,000 vertices and 8 MB, and skips off-screen drawing.
Select All supports exclusions across unloaded pages; bulk moves/deletes apply
the scope and exclusions directly in SQLite without reading every feature.

## Measurements

Choose **Measure → Distance**, **Area**, or **Radius**. Results appear in the
bottom status bar using the current projected coordinate system's units.
For a geographic CRS, choose a projected CRS through the badge first.

- **Distance:** click successive points. From the second point onward, the
  status shows the cumulative length of all segments.
- **Area:** click polygon vertices. From the third point onward, the outline
  closes automatically and has a light green fill. Crossing, overlapping, or
  touching sides are rejected, retaining the last valid polygon and area.
  Click the first vertex to finish; a subsequent click starts a new polygon.
- **Radius:** click three distinct, noncollinear points on a circle. The
  viewer draws the circle and reports its radius. Another click starts over.

Results update only on clicks, never while moving the pointer, panning, or
zooming. Middle-button panning remains available. **Esc** clears the measurement
and its supporting lines/points and returns to ordinary coordinate picking.
Measurements are temporary and are not saved with documents or copied to the
clipboard. Coordinate copying resumes after leaving measurement mode.

## Map and coordinates

Drag with the **middle mouse button** to pan; left-click picks coordinates.
**Ctrl + left-click** an image on the map to add or remove it from the current
layer's selection. This shares the Items window selection, opens that window,
and leaves the zoom and clipboard unchanged. Where images overlap, the topmost
visible image is selected. Selecting an image in another layer switches to that
layer. Right-click the map to use **Move to Layer…** on the current selection.
Touch dragging and pinching remain supported. Scroll, pinch, or use the zoom buttons to zoom. **Fit all visible
layers** frames the combined extent of visible features and images whose layer
and image eye toggles are both on, using the map area clear of the floating panels. Widely separated
images can leave large gaps between them. Newer layers appear on top. The
**Wash strength** slider lightens a layer uniformly, including overlapping images.

The map uses the full workspace. Application commands are in the top menus, with
document name/save status beside it and application branding on the right.
The initial map CRS comes from the first available image. Click the CRS badge
at the top left of the map, enter an EPSG code, and select **Apply coordinate
system** to reproject the view. For example, **EPSG:7599** uses **US survey
feet**; the bundled sample uses **EPSG:3857** in metres.

Click the map to pin a point. A four-second toast shows X, Y, and Z and the
viewer copies `X<Tab>Y<Tab>0.0` to the clipboard. Z defaults to `0.0`.
The map status bar keeps the last clicked values visible with the map CRS and
units. With the map focused, the arrow keys pan,
**+** and **−** zoom, **Home** fits the layers, **Enter** selects the center,
and **Escape** clears the point.

The document saves layer wash settings, image visibility, and the viewport.
After reloading, select the document from the chooser to restore it. After a scan, newly discovered
images appear in the floating **Images** window automatically.
Images render at full image opacity; legacy opacity values from the removed
image-properties controls are ignored. Lighten a layer with **Wash strength**.

## Catalog and tiles

Each database in `catalogs/` stores a row for each TIFF with a stable ID and relative
path, size and modification time, source CRS in WKT, source bounds, dimensions,
affine placement, display bands and ranges, and indexing status. Invalid files
appear with an error while other images remain available.

The scanner includes georeferencing and overview sidecars in each image’s
version signature. A changed source gets a new tile URL after scanning.
Tile URLs also include a renderer revision derived from `aerial_viewer/imagery.py`, which
invalidates older browser tiles when rendering code changes. Tiles can be
cached privately for 24 hours. TIFF data stays in the selected source folder.

The HTTP endpoints are:

- `GET /api/documents?page=1` lists five saved documents in modification order,
  with page/total metadata and the last-used folder.
- `POST /api/documents` creates a named document, optionally importing a workspace.
- `GET /api/documents/<id>` opens a saved document snapshot.
- `PUT /api/documents/<id>` saves name/state with the expected `revision`.

- `GET /api/catalog` lists images and the default map grid.
- `GET /api/catalog?crs=EPSG:7599` lists bounds in a specified map CRS.
- `POST /api/catalog/scan` indexes folder changes.
- `POST /api/catalog/folder` switches collections with a JSON body such as
  `{"folder": "sample-data"}` or an absolute path. Relative paths resolve from
  the application folder; successful scans remember the supplied path.
- `GET /api/catalog/browse?folder=<absolute-path>` lists subfolders, the parent
  folder, and available locations without changing the selected catalog.
- `POST /api/catalog/<id>/crs` saves a missing source CRS with a JSON body such
  as `{"crs": "EPSG:7599"}`.
- `GET /api/images/<id>/<revision>/<projection>/tiles/<level>/<column>/<row>.png`
  renders a 256 × 256 PNG tile. The catalog supplies each image’s base URL.

All layers use a shared grid with origin X=0, Y=0. Resolution is
`1 / 2**level` map units per pixel. Columns increase eastward and rows
increase southward, so signed row and column numbers are supported. An aligned
byte TIFF uses an overview-aware window read. Rotated, reprojected, and other
sample types use Rasterio’s warp path.

An explicit world file supplies placement. A PRJ supplies the source CRS,
followed by embedded or auxiliary metadata and a saved per-image CRS assignment
when needed. [GDAL GeoTIFF georeferencing](https://gdal.org/en/stable/drivers/raster/gtiff.html#georeferencing)

## Culvert peak flow and PDF report

**Culvert → Peak flow, culvert size & report…** opens a movable workflow
window beside the map. It implements the rainfall, time of concentration,
Rational Method and PDF report phases of `requirements/` (Miscellaneous.md §3,
phases 2, 3, 4 and 6) and FHWA HDS-5 culvert sizing. The **Drainage** menu traces
the drainage area, recognizes its land cover and places the culvert, whose elevations
come from the county LiDAR (see below). Polygon features stored in documents, soil
maps and the NRCS peak flow method are not built yet.

Steps (Back/Next, or click a step; ✓ complete, ⚠ warnings, ↻ needs recalculation):

1. **Project** – name, project folder (blank = the application folder, or
   `sample-project` until `data/rainfall/` exists), US/SI units (toggling converts
   typed values) and road class from `reference/criteria/design_criteria.csv`.
   The checklist shows each dataset and reference table as Loaded or Missing.
2. **Location & area** – the culvert is the design point, so it comes first.
   Choose *Culvert under a road* or *Storm drain pipe*, then **Place culvert on map**
   (or Drainage → Place culvert) and click the inlet, then the outlet; length, slope,
   inlet invert and road elevation fill in from LiDAR for step 7. Or trace the
   drainage area first and press **Suggest location (lowest point)**. Then trace the
   area that drains to the culvert with **Drainage → Trace drainage area** (captured
   automatically), or draw it with **Measure → Area** and press **Use measured area**
   before Esc, or enter the area. Once placed, the button reads **Move culvert**.
   Use a projected CRS (EPSG:7599 for Dane County); Web Mercator is flagged.
3. **Land cover** – percent of area per land cover. C comes from
   `reference/hydrology/runoff_coefficients.csv`; edited values are reported.
   Rural rows list C by soil type. **Use traced** sets a row's percent from a
   **Measure → Area** outline, or a flow segment's length from **Measure → Distance**.
   **Recognize land cover…** opens the Land cover window, which fills this table;
   with recognized land cover the rows' **Use traced** buttons are hidden, since
   the recognized polygons already set every percent.
   The hydrologic soil group sets the curve numbers (composite CN).
4. **Time of concentration** – NRCS TR-55 segments: sheet (n, P2, 100 ft
   default limit), shallow concentrated (paved/unpaved) and channel (Manning n,
   hydraulic radius). Minimum 5 min; optional override with a reason. The path runs
   from the most distant point of the drainage area to the culvert inlet. With
   segments traced by **Use traced**, the step says whether the path reaches the
   inlet (within 25 ft / 7.6 m, or 5% of the drainage area's size if larger) and
   warns when it does not.
5. **Design storm** – **Get NOAA rainfall for this site** downloads the Atlas 14
   intensity and depth tables for the culvert location into `data/rainfall/`
   (needs internet; sends only the coordinates). Or choose an intensity table and optional depth table from
   `data/rainfall/`, units confirmation, return period (a reason is required
   when it differs from the road class default), P2 and intensity override.
6. **Peak flow** – **Calculate Peak Flow** (Ctrl+Enter) shows A, C, Cf, Tc, i and
   Q = Ku·(Cf·C)·i·A with the substituted values and any warnings.
7. **Culvert** – sizing only. It shows the length, slope, inlet invert and road
   elevation filled from LiDAR when the culvert was placed in step 2 (see below);
   **Move culvert** places it again and keeps you in step 7. Then length, slope,
   inlet invert, road low point and (optional)
   subgrade shoulder elevation, type (round concrete, round metal, concrete box),
   inlet, 1–6 barrels and tailwater (typed, or normal depth in the downstream
   channel). **Size Culvert** picks the smallest listed size that passes, or
   checks a chosen size, and runs the larger check storms.
8. **Report** – title, prepared by, date and notes, then **Generate Report**.
   Files go to `<project>/output/`: `<name>_culvert_report_<YYYY-MM-DD>.pdf`,
   `results.csv` (Outputs.md §6.1) and
   `watershed.geojson`.

**Save project** writes the inputs to `<project>/culvert-project.json`;
**Load saved inputs** appears when you check a folder that has one.

After **Use measured area**, the drainage area stays outlined (dashed) on the map,
even after Esc, so it is clear which area the report uses.

The PDF has a summary, a site map rendered from the imagery under the measured
area (boundary with the length of each edge, numbered vertices, area, culvert
marker, scale bar, north arrow, legend) and a boundary dimensions table, watershed and land cover tables, step-by-step Tc,
intensity, Cf and Q, an IDF chart with the design point, warnings, PLACEHOLDER
reference rows, assumptions, data sources and references, with "Page X of Y",
the date and "Prepared by" in the footer. Values are rounded as in Outputs.md §4
for display only. The report is recalculated from the same inputs as the screen.

### Drainage area and land cover

**Drainage → Trace drainage area** (Alt+Shift+W): click around the area that
drains to the culvert. The status bar shows the area in acres from the third
click. Press Enter or click the first vertex to close; Esc cancels. The polygon
becomes the culvert workflow's drainage area and the **Land cover** window opens.

**Drainage → Land cover…** (Alt+Shift+C):

1. Choose the **soil group** (A–D). No soils data is loaded yet, so one hydrologic
   soil group is used for the whole drainage area.
2. **Recognize land cover** reads the red, green, blue and near-infrared bands of
   the catalog imagery inside the drainage area and classifies each cell as
   pavement/roof, grass, trees, bare ground or water (near-infrared vegetation
   index, canopy texture and colour, tuned on the 2024 Dane County RGBN imagery).
   Patches smaller than about 40 m² are merged into their neighbours, and water
   needs at least an acre so building shadows are not called water. Each class
   gets the default land cover in `reference/hydrology/land_cover_recognition.csv`.
   The result is drawn on the map as colour-coded polygons, one fixed colour per land cover.
3. Fix it: pick a land cover in the palette, then **Draw polygon** (outline an
   area; Enter or click the first vertex; repeats until Esc) or **Click patches**
   (each click changes one connected patch). Polygons are clipped to the drainage
   area and a newer polygon replaces older land cover where they overlap. The
   dropdown on a table row changes that land cover everywhere.
4. The table lists each land cover's area (ac), percent, C and CN, with the
   area-weighted composite C and CN. Water, and any land cover without a C or CN
   in the reference tables, is listed so you can reassign it; values are never estimated.
5. **Use in culvert workflow** fills step 3 with the land covers and percentages
   and sets the soil group. The PDF then includes a land cover map and a CN column.

Recognition is a suggestion. The March 2024 imagery is leaf-off, so trees are
under-detected, and roofs are recognized as pavement (both CN 98; retag roofs as
**Roofs** for their HEC-22 C). Check the result against the imagery. The land cover
grid lives in the browser while the window is open; the polygons, rows and soil
group are saved with the project. Without a near-infrared band only grass and
impervious cover are separated.

### Elevation (LiDAR)

**Place culvert on map** (step 2) or **Drainage → Place culvert** (Alt+Shift+V): the
culvert, land cover and Layers windows are hidden so the whole map is free; click the
culvert inlet (upstream end), then the outlet across the road. The windows come back
(also on Esc) on step 2 (or step 7 when moving the culvert from there). The outlet becomes the culvert location and step 7
fills in from bare-earth LiDAR along the line:

- **Length** – horizontal distance from inlet to outlet.
- **Inlet invert** – ground at the inlet end (the DEM is hydro-flattened, so over
  water this is the water surface); **slope** – inlet ground minus outlet ground,
  divided by the length.
- **Road low point** – the highest ground between the ends (the road over the culvert).

The values are marked not surveyed, warnings appear when the line seems backwards or
crosses no embankment, and the report states that they came from LiDAR. Edit them, or
tick *Elevations are surveyed* after a survey. **Fill elevations from LiDAR** repeats it.

**Suggest location (lowest point)** in step 2 finds the lowest LiDAR ground inside
the traced drainage area (a 3 × 3-cell mean, so one noisy cell does not decide), marks
it with a red star and draws a dashed 66 ft (20 m) culvert from there toward the
lowest ground nearby, preferring directions that leave the drainage area. **Use
suggested culvert** places it and fills step 7; **Place it myself** starts the usual
two-click tool. It is a starting point: water leaves a drainage area at its lowest
point, but check that the culvert crosses the road there.

When no elevation file covers the culvert, the tool downloads it automatically from
the Wisconsin DNR LiDAR elevation service (`DW_Elevation/EN_DEM_from_LiDAR_Feet`):
Dane County's 2017 county LiDAR as a 1 m bare-earth DEM, feet, NAVD88. DCiMap shows the
county LiDAR only as contour lines (and its elevation profile tool uses Esri's world
terrain), so the DNR service is where the county DEM can be downloaded for a site. The
box covers the drainage area and culvert with a margin, in EPSG:7599, and is saved to
`data/elevation/dnr_lidar_<box>.tif` with a `.json` sidecar (source, datum, units, date);
it needs internet. You can also put your own DEM GeoTIFFs (for example the 2024 Dane
County tiles from GeoData@Wisconsin) in `data/elevation/`; without a sidecar their
vertical units are taken to be the CRS units.

The same elevation also fills a flow-path segment's **slope** when you press **Use
traced** in step 4, and gives the drainage area's elevation range in the report.

### Storm drain pipes

Step 7 can design a **storm drain pipe** instead of a culvert: choose *Storm drain
pipe* at the top of step 2. The pipe carries the design peak flow Q from steps 1–6,
i.e. the runoff of the traced drainage area at the design point. Use **Suggest
location (lowest point)** for the drainage area's lowest ground, or **Place pipe on
map** for a point of your choice (upstream end, then downstream end); the inlet
invert, length and slope fill in from LiDAR, or type the slope.

Pick the pipe role (inlet lateral, trunk lateral or trunk line, which sets the
minimum diameter), the material (RCP or CMP) and a diameter or *Automatic*, then
**Size Pipe**. Following WisDOT FDM 13-25-35, the pipe is sized by Manning's
equation flowing full, Q = (1.49/n) A R^(2/3) S^(1/2): the tool reports the
required diameter D = (4^(5/3) n Q / (1.49 π S^(1/2)))^(3/8) and picks the smallest
listed size that carries Q, runs no more than 0.8 full and has a full-flow velocity
of at least 2.5 ft/s (warning below the preferred 3 ft/s and above 15 ft/s). Every
size tried, the depth and velocity at Q, the minimum slope for 2.5 ft/s and the
25-year check storm are shown on screen and in the report. Sizes and n values are
in `reference/storm_drains/pipe_sizes.csv`; criteria in
`reference/criteria/storm_drain_criteria.csv`. Inlet, junction and manhole losses,
the hydraulic grade line and cover are not checked, and one pipe carries the whole
drainage area (no network of pipes yet).

### Rainfall and reference data

- `data/rainfall/intensity_in_per_hr.csv` and `data/rainfall/depth_in.csv`:
  NOAA Atlas 14 PFDS CSV downloads (DataInputs.md §6 and §14.2). Units and the
  site latitude/longitude are read from the header; a warning appears when the
  culvert is more than 10 miles from that point. P2 comes from the depth table.
  A tidy CSV (`duration_min,return_period_yr,intensity_in_per_hr`) also works.
- `reference/hydrology/runoff_coefficients.csv`, `reference/criteria/frequency_factors.csv`
  and `reference/criteria/design_criteria.csv` (DataInputs.md §9). Every row has a
  `source`. The runoff coefficients and frequency factors are transcribed from
  FHWA HEC-22 Tables 3-1 and 3-2 (C is the midpoint of each range; confirm or
  replace with WisDOT FDM Chapter 13 values). The design criteria cite
  WisDOT FDM 13-10 and 13-15. A `PLACEHOLDER` row is flagged and blocks sizing.
- `reference/hydrology/curve_numbers.csv`: CN by hydrologic soil group A–D,
  transcribed from TR-55 Tables 2-2a to 2-2c, one row per land cover name in the
  runoff coefficient table (the urban HEC-22 categories are matched to TR-55 rows
  by the team; confirm). `land_cover_recognition.csv` holds the team's default land
  cover for each recognized class.
- `reference/culverts/`: HDS-5 Table A.1 inlet constants, WisDOT entrance loss
  coefficients, and standard sizes with Manning's n. Tests compare the results
  with the worked examples in WisDOT FDM 13-15-10.3.

The user always confirms rainfall units before calculating. Intensities are
interpolated on log–log axes and never extrapolated. `sample-project/` holds NOAA
Atlas 14 tables for downtown Madison (downloaded 2026-12-08) and a synthetic test
table, for trying the tool without downloads.

### Worked example (check by hand)

US units, synthetic sample table, manual area: A = 10.0 ac; 70% lawn (heavy soil,
average slope, C = 0.20) and 30% roofs (C = 0.85), so C = 0.70 × 0.20 + 0.30 × 0.85
= 0.395. 10-year storm: Cf = 1.0. One shallow concentrated unpaved segment,
1,200 ft at 4%: V = 16.1345 × √0.04 = 3.227 ft/s, Tc = 1200 / 3.227 / 60 = 6.20 min.
Intensity between 5 min (5.993 in/h) and 10 min (4.761 in/h):
ln i = ln 5.993 + (ln 6.20 − ln 5)/ln 2 × (ln 4.761 − ln 5.993), i = 5.58 in/h.
Q = 1.0083 × 0.395 × 5.58 × 10.0 = **22.2 ft³/s** (0.63 m³/s). The 1.0083 factor
converts ac·in/h to ft³/s exactly (it is often rounded to 1.0). This example is
`WorkedExampleTests` in `tests/test_culvert.py`.

Report dependencies: `matplotlib` and `reportlab` (in `requirements.txt`).
Install with `python -m pip install -r requirements.txt` in the environment that
runs `app.py`; without them **Generate Report** explains what to install.

This is a design support calculation, not a stamped or final design.

## Verify

From this folder:

```powershell
python -B -m unittest discover -s tests -v
```

The tests create small TIFF fixtures in temporary test directories and exercise
catalog persistence, rescanning, CRS assignment, tile versions, reprojection,
and transparency.

Run `python scripts/check.py --all` for the available automated checks. No
Node.js installation is needed to run the viewer or its Python tests. The
existing JavaScript unit tests and JavaScript syntax checks use Node.js; when it
is absent, the checker explicitly reports them as skipped. Check affected
frontend behavior in a browser. If Node.js is already available, the checker runs
those tests automatically; use `--require-javascript` when skipped JavaScript
checks should make the command fail.

For the complete automated suite, check `node --version`. If Node.js is missing,
ask your agent to help install it in the active Anaconda environment; for example,
`conda install -c conda-forge nodejs`. The handoff was tested with Node.js 22.
After installation, run `python scripts/check.py --all --require-javascript`.
Installing Node.js is not necessary just to start the viewer. If you choose not
to install it, use the Python and browser checks and note the skipped coverage.

## Maintenance notes

The interface composes `<application-menu>` and `<feature-editor>` custom
elements. Feature editing, viewport caching, and persistence coordination have
separate owners. See [ARCHITECTURE.md](ARCHITECTURE.md) for their APIs and the
rules for adding more elements. To run only checks affected by a change:

```powershell
python scripts/check.py static/feature-editor.js
python scripts/check.py --list static/application-menu.js
```

Pass every changed path; `--all` runs all available checks. The selector prints the
affected test files and syntax checks; use `--list` to inspect its selection.
Unknown changes fall back to the full suite. UI changes also need a focused
browser check.

Python backend modules live in `aerial_viewer/`: `web.py` holds the Flask
application factory and routes, `catalog.py` handles SQLite indexing, and
`imagery.py` handles raster interpretation and tile generation. `app.py` remains
the launcher, and the startup command and runtime-data locations are unchanged.
Workspace snapshots and reconciliation live in `static/workspace-state.js`;
`static/documents.js` coordinates the chooser and server autosave.
`static/workspace-storage.js` reads the previous browser workspace for import.
[ARCHITECTURE.md](ARCHITECTURE.md) explains these boundaries
and the current document lifecycle.
Use [STYLE.md](STYLE.md) for source and test conventions.

Frontend templates reload automatically and their assets have versioned URLs.
The normal `python app.py` launcher refreshes frontend changes and restarts on
Python changes automatically. Direct factory/test-server use leaves browser
auto-reload off unless `app.config["AUTO_RELOAD"]` is explicitly enabled.
If older imagery appears transparent, refresh to load current tile revisions.
Do not change browser security or privacy settings as a workaround.

Read [AGENTS.md](AGENTS.md) before modifying the project.


## Rendering and storage budgets

Generated raster tiles persist in `tile-cache/`, with a **5 GB** (5,000,000,000
byte) payload budget. At the limit, obsolete source/renderer revisions are
removed first, followed by least-recently-used tiles, down to 4 GB. A small
SQLite index is additional storage. This cache survives app restarts; source
TIFFs and sidecars are never changed. File → Settings shows usage and has
**Clear tile cache**. `GET /api/tile-cache` returns bytes/tiles/budget;
`DELETE /api/tile-cache` clears generated tiles only.
If the cache cannot be accessed, tiles render directly and a status message
appears; rendering may take longer. If image metadata cannot be loaded, the
last valid imagery remains while the viewer retries with increasing delays.

The browser separately budgets decoded tile images at 128 MiB, closes evicted
bitmaps, prioritizes requests near the view center and aborts requests that
leave the view. Raster imagery, document vectors and temporary graphics use
separate canvases. Cursor movement updates its status text without drawing or
saving the document. Camera and layer changes still update the saved view.

Dense map views aggregate more than 1,500 visible points into at most 400
numbered clusters across up to 400 layers. Ctrl-click a cluster to zoom in;
individual points return when fewer intersect the viewport. Display polylines
are simplified to approximately one screen pixel. These are display-only
changes: table editors always retrieve original coordinates and full geometry.
Existing geometry/byte limits and the zoom-in notice still apply.

Catalog startup transfers a lightweight membership manifest. A projected
SQLite R-tree serves intersecting metadata in bounded pages, and Items renders
25 image rows per page. Images outside the current view do not request tiles.
The catalog API accepts `manifest=1`, `bbox=west,south,east,north`, `page`,
`pageSize` (maximum 100), `id`, and `extent=1`, plus `crs` and optional JSON `ids`.
Projected metadata indexes in `catalogs/*.views.sqlite3` are disposable and
rebuilt after scans, source-CRS changes, or server restarts. Document memberships
remain lightweight references, so document-wide selections still include
unloaded images. Fit/Home queries the full visible extent independently of
currently loaded metadata.


## Exporting points

Use **Export → Layer points as GeoJSON/CSV** for every point in the active layer,
or **Export → Selected points as GeoJSON/CSV** for the shared point selection.
When preparation finishes, click **Download GeoJSON** or **Download CSV** in the
bottom status bar. The link stays available until another export or document
close. It uses an explicit click so browser automatic-download restrictions do
not silently discard subsequent files.

Exports include hidden and off-screen points and are independent of table pages,
map display limits and clustering. Scoped selections include unloaded points and
honor exclusions; image and polyline selections are omitted. Saved mutations
flush first. Unsaved table-row drafts are not exported until saved.

- CSV uses each point's original X/Y/Z and source CRS, with a UTF-8 BOM for
  spreadsheet compatibility. Columns are id, label, layer_id, layer_name, x, y,
  z, crs, color, fill, width and visible. Formula-like text labels are escaped
  for spreadsheets. Coordinates are not rounded for display.
- GeoJSON is a FeatureCollection with WGS84 longitude/latitude Point geometry,
  following [RFC 7946](https://datatracker.ietf.org/doc/html/rfc7946#section-4).
  All CSV fields are retained as feature properties, including original XYZ and
  CRS. Z stays a property because the tool does not define its vertical datum;
  the export does not claim it is WGS84 ellipsoidal height.

`POST /api/documents/<id>/points/export` accepts either
`{"format":"csv","layer":"background"}` or
`{"format":"geojson","selection":{"ids":[],"scope":"document","excludedIds":[]}}`.
Selection scope may also be a layer ID or null, using the same explicit-ID and
exclusion semantics as bulk editing. Export reads a consistent SQLite snapshot
in 500-record batches and spools downloads after 2 MB, without changing document
revisions or loading all points into the map. Empty results are valid files.


Ctrl + left-click on a point or polyline toggles its selection directly on the
map and supports selecting multiple features. It does not open the table editor;
use the Points/Segments group buttons to browse or edit. **Edit → Delete selected
items** removes selected vectors and image references from the document, including
scoped selections across layers. Source image files remain in place. The command
is disabled when there is no selection and while deletion is in progress.
