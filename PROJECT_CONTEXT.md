# Project Context: Culvert Sizing Tool (GLE291 Project)

This file carries over everything from a long planning conversation in the Claude app so that Claude Code can continue the work without losing context. Read it in full before doing anything.

## 1. People and Working Style

- **Kai** (geological engineering student) owns this computer, the GitHub account, and the project folder.
- **Aden** (civil engineering student) is Kai's project partner.
- Kai is fairly new to the terminal. When asking Kai to run something, give exact commands one at a time, say what each does, and say what output to expect. Earlier problems came from commands being run in the wrong folder and from folder trees being typed into the terminal as if they were commands.

## 2. The Course and the Project

- A civil, environmental, and geological engineering computer tools class.
- The instructor provided a starting-point tool (an aerial image viewer) built with agent-based software development.
- The semester goal is to turn it into a custom analysis and design support tool that implements real civil, environmental, or geological engineering calculations, using coding agents (Claude Code, Cursor).

## 3. Assignment History

### 3.1 Proposal (done, scored 10/15)

- The template required: an Improvement Title, a Description of 250–350 words, and three captioned photos of hand-drawn whiteboard brainstorms (Figure 1–3), each introduced by a sentence before the figure.
- Rubric: Technical Complexity 7 pts (reward for ambition and for going beyond the group's comfort zone with agents), Formatting and Style 3 pts, Content 5 pts.
- Three ideas were brainstormed: (1) Pavement Condition Survey and Repair Planning Tool (ASTM D6433 PCI), (2) Road Alignment and Earthwork Design Tool, (3) Stormwater Runoff and Culvert Sizing Tool.
- The submitted description was for the **pavement** tool. It lost points because the grader felt it **mixed the three ideas instead of describing one idea**. Lesson: every deliverable must describe one focused idea only.

### 3.2 Decision after the proposal

The team **switched to the drainage area runoff and culvert sizing tool** (idea 3). The instructor should be told about the switch, since the proposal was for the pavement tool.

### 3.3 Specifications (current assignment, 20 pts)

- **Due:** Tuesday, November 24, 2026, 11:59 pm. Submitted as a **zip** file upload.
- **Required structure:** a zip containing a folder named `requirements` with exactly four markdown files: `DataInputs.md`, `Interface.md`, `Outputs.md`, `Miscellaneous.md`. Each must use markdown sections and subsections.
- **Rubric:**
  - **Data Inputs (5):** describes in detail the changes needed in the starting-point tool to handle the additional data, including data formats, where the data is stored locally, and how it integrates with existing sources such as the aerial imagery.
  - **Interface (5):** describes the changes needed for the new workflow, from data import to output generation, **from the user's perspective**, not the tool's internal operation.
  - **Outputs (5):** describes the output in detail. It must include at minimum the results of the relevant calculations and a visualization in a self-contained document that someone without the tool can open (a PDF report is sufficient).
  - **Miscellaneous (3):** additional instructions for the agent: design preferences, sources for design and analysis values (for example runoff coefficient sources), and anything else not covered by the other three files.
  - **Format (2):** zip with the four named files inside a folder named `requirements`.
- **Status:** all four files are written and included in this handoff in `requirements/`. They were checked against the rubric line by line. The one thing not yet done is checking them against the actual source code (see Section 8).

## 4. The Chosen Tool (summary)

**Drainage Area Runoff and Culvert Sizing Tool.** The user traces a drainage area, land cover, and flow path on Dane County aerial imagery and places a culvert across a road. The tool:

- computes composite runoff coefficient (C) and curve number (CN)
- computes time of concentration (TR-55 sheet, shallow concentrated, and channel flow)
- reads design rainfall from NOAA Atlas 14 Volume 8 and computes peak flow by the Rational Method (or NRCS TR-55 for larger areas)
- computes culvert headwater under inlet and outlet control (FHWA HDS-5) and, in Design mode, picks the smallest standard size that meets HW/D, freeboard, and velocity criteria
- uses LiDAR elevation for slopes, inverts, road crest, and profiles, SSURGO soils for hydrologic soil groups, and FEMA flood zones as an optional overlay
- generates a self-contained PDF design report plus CSV and GeoJSON exports

Full detail is in the four files in `requirements/`.

## 5. Computer and Environment

- **Computer:** Kai's MacBook Pro (Apple Silicon). Anaconda is installed (the prompt shows `(base)`).
- **Project folder:** `~/Desktop/GLE291 Project/aerial-image-viewer` (note the space in "GLE291 Project").
- **Python environment:** a venv at `.venv` inside the project folder, created from the Anaconda Python (3.10). All packages in `requirements.txt` installed successfully. The README recommends a conda env with Python 3.13, but the venv works.
- **Run the tool:**

  ```bash
  cd ~/Desktop/GLE291\ Project/aerial-image-viewer
  source .venv/bin/activate
  python3 app.py
  ```

  Then open `http://127.0.0.1:5412`. Ctrl+C stops it.
- **Tests:** `python -B -m unittest discover -s tests -v` and `python scripts/check.py --all` (JavaScript checks are skipped unless Node.js is installed).
- A stray `.venv` was once created in the home folder by mistake and then deleted. If one reappears in `~`, it is not the project environment.

## 6. Starting-Point Tool (what it already does)

From the README:

- Flask app (`app.py` launcher; backend in `aerial_viewer/`: `web.py` routes, `catalog.py` SQLite indexing, `imagery.py` raster tiles). Frontend in `static/` (custom elements such as `<application-menu>` and `<feature-editor>`), templates in `templates/`.
- Indexes GeoTIFFs (with `.tfw`, `.prj`, `.ovr`, `.aux.xml` sidecars) from a chosen folder into a SQLite catalog in `catalogs/`. Only one active image catalog per server.
- Documents in `documents.sqlite3` with layers, autosave, and revision-checked saves.
- Points and polylines stored in a `features` table with an R-tree index. Tables with 25 rows per page.
- Measure tools for distance, area, and radius (area rejects self-intersecting polygons).
- CRS badge to reproject the map by EPSG code.
- Point export as CSV and GeoJSON (WGS84, RFC 7946), with a download link in the status bar.
- Tile cache with a 5 GB budget.
- Development guidance for agents: `AGENTS.md`, `ARCHITECTURE.md`, `STYLE.md`. **Read these before changing anything.**

## 7. Data Status

| Data | Status | Location |
|---|---|---|
| Dane County aerial imagery | Downloaded and loaded in the tool | `images/dane-county/` (set as `images/dane-county` in File → Settings) |
| LiDAR elevation (DEM) | Downloaded per site by the tool from the WI DNR LiDAR service (Dane 2017, 1 m, NAVD88 ft) | `data/elevation/` |
| NOAA Atlas 14 rainfall CSVs | Not downloaded yet | Goes in `data/rainfall/` |
| SSURGO soils | Not downloaded yet | Goes in `data/soils/` |
| FEMA flood zones (optional) | Not downloaded yet | Goes in `data/flood/` |
| Reference tables: runoff coefficients, frequency factors, design criteria | Created (C and Cf transcribed from FHWA HEC-22 Tables 3-1/3-2; design criteria rows are `PLACEHOLDER`) | `reference/hydrology/`, `reference/criteria/` |
| Reference tables: CN (TR-55 Table 2-2), land cover recognition defaults | Created 2026-12-08 | `reference/hydrology/` |
| Reference tables: HDS-5 coefficients, pipe sizes | Created | `reference/culverts/` |
| Reference tables: TR-55 unit peak | Not created yet | Go in `reference/` |

Verified facts:

- Imagery source: Dane County Imagery Download, `dcimapapps.countyofdane.com/imagerydownload`. Imagery is downloaded by section and must be unzipped. The app ignores ZIP files.
- Dane County CRS: **EPSG:7599 = NAD83(2011) / WISCRS Dane (ftUS)**. Confirm against the imagery `.prj`.
- Elevation: GeoData@Wisconsin, "Lidar-Derived Tiled DEM for Dane County, WI" (2024; 2017 USGS 3DEP also available). GeoTIFF tiles of about 2,250 ft × 2,250 ft (~10 MB). Horizontal EPSG:7599, vertical NAVD88 feet. Download only the tiles covering the site, never the multi-GB countywide DEM.
- Rainfall: NOAA Atlas 14, Volume 8, Version 2.0 (Midwestern States) covers Wisconsin, through the Precipitation Frequency Data Server.
- Design criteria: WisDOT Facilities Development Manual, Chapter 13 (Drainage), including Section 13-10 (Hydrology).
- Download steps for each dataset are in `requirements/DataInputs.md`, Section 14.

## 8. Progress and Next Steps

Done (Aden, 2026-12-01, pull request #1 on `GLEproject`):

- Phases 2, 3, 4 and 6 of `requirements/Miscellaneous.md` §3 for the Rational Method: NOAA Atlas 14 rainfall loading with log–log interpolation, TR-55 time of concentration, Rational peak flow, and the PDF report with `results.csv` and `watershed.geojson`. See the "Culvert peak flow and PDF report" section of `README.md`.
- The drainage area is drawn with **Measure → Area** for now; the polygon feature type (phase 1) is not built.
- Reference tables in `reference/` with a `source` per row; C and Cf from HEC-22 (team to confirm or replace with WisDOT FDM values), design criteria `PLACEHOLDER`.
- Tests: `tests/test_culvert.py` (hand-computed cases, worked example of 22.2 cfs) and `tests/culvert-units.test.mjs`.

Done (Kai and Aden, 2026-12-08, branches `culvert-sizing` and `tracing-land-cover`):

- HDS-5 culvert sizing, NOAA Atlas 14 rainfall download, WisDOT design criteria.
- **Drainage** menu: trace the drainage area; Land cover window recognizes land
  cover from the RGBN imagery as color-coded polygons, lets the user fix it, and
  computes composite C and CN (one soil group chosen by the user). The report has a
  land cover map and a CN column.

- **Elevation** (2026-12-08, branch `elevation-dem`): Drainage → Place culvert fills
  culvert length, slope, inlet invert and road elevation from LiDAR, downloading the
  site's DEM automatically; segment slopes and the drainage area's relief also use it.

- **Storm drain pipes** (2026-12-08): step 7 option sizes a circular pipe for the
  drainage area's Q by Manning's equation (WisDOT FDM 13-25); design point from the
  lowest point or a placed pipe.

- **Workflow order** (2026-12-12, Aden): the culvert is placed in step 2 ("Location &
  area") before the drainage area and Tc; step 7 is sizing only with Move culvert;
  step 4 checks that traced flow-path segments reach the culvert inlet. Step 3 hides
  Use traced when recognized land cover is applied.

Next, in order:

1. Fill `reference/criteria/design_criteria.csv` and confirm C values from WisDOT FDM Chapter 13 or the course textbook.
2. Download the NOAA Atlas 14 CSVs for the site into `data/rainfall/`.
3. Phase 5: HDS-5 inlet and outlet control, sizing loop, results panel; add the culvert sections of the report.
4. Phase 1: polygon feature type for drainage areas and land cover.
5. Phases 7–10: DEM, soils, NRCS method, alternatives and flood zones.

## 9. GitHub

- Account: `kaidunham05-stack`. Add Aden as a collaborator (Settings → Collaborators) if not done.
- Repositories: `GLEproject` (public, active) and `culvert-sizing-tool` (private, same starting commit). Work goes to `GLEproject` through pull requests.
- `.gitignore` already excludes `.venv/`, `images/`, `/data/`, catalogs, tile cache, `documents.sqlite3`, settings, zips, and culvert `output/` folders. Imagery and LiDAR files must not be pushed.
- Do not commit the ASTM, HDS-5, or other copyrighted documents themselves. Reference tables that were transcribed by the team are fine.

## 10. Open Items and Cautions

- Design limits (design storm frequency, allowable HW/D, freeboard, velocity) and Rational C values must come from a cited source. Until the team fills them in, they stay marked `PLACEHOLDER` in the reference CSVs, and the tool and report must warn about them.
- The agent must never invent coefficients or design values (see `requirements/Miscellaneous.md`).
- Tell the instructor about the switch from the pavement tool to the culvert tool.
- Pavement-tool and road-alignment ideas are **not** part of this project anymore. Do not reintroduce them.
