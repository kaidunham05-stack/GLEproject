# Interface

**Project:** Drainage Area Runoff and Culvert Sizing Tool

## 1. Purpose

This document describes how the improved tool looks and behaves **from the user's point of view**, from importing data to downloading the final report. It does not describe internal operation. Existing viewer behavior (menus, floating windows, layers, autosave, Esc to cancel, middle-button panning) stays the same unless stated here.

## 2. Workflow Overview

The user sizes a culvert in eight steps:

1. Create a culvert design document.
2. Load data sources (elevation, rainfall, soils, flood zones).
3. Trace the drainage area.
4. Trace land cover inside it.
5. Draw the flow path.
6. Place the culvert and enter its details.
7. Run the hydrology and culvert calculations and review the results.
8. Generate and download the PDF report.

A new top-level **Drainage** menu, placed after the existing File, Edit, Select, Measure, Add, and Export menus, lists the commands for steps 3 to 7 in this order. A new **Report** menu follows it. A **Design checklist** window shows each step with a check mark when it is complete and a short message when something is missing, for example "Flow path not drawn."

## 3. Creating a Culvert Design Document

- The **New document** tab gets a **Document type** choice: `Standard` (current behavior) or `Culvert design`.
- `Culvert design` creates these layers automatically: `Background Images` (the existing default layer), `Drainage areas`, `Land cover`, `Flow path`, `Culverts`, and `Overlays`. The image folder field works as it does now and defaults to the last used folder.
- Results that are older than the latest edit show an **Out of date** badge with a **Recalculate** button.

## 4. Loading Data

### 4.1 Data Sources dialog

**File → Data sources…** lists every source:

| Row | Control | Status after loading |
|---|---|---|
| Imagery folder | Path, **Scan and load** (existing) | Number of images |
| Elevation folder | Path, vertical units (ft/m), **Load** | Tiles, CRS, cell size |
| Rainfall | Paths to intensity and depth CSVs, **Load** | Site latitude/longitude, return periods found |
| Soils | Path to shapefile or GeoJSON, optional attribute CSV, **Load** | Number of map units |
| Flood zones | Path, **Load** | Number of flood zone polygons |
| Reference tables | Read-only list | Found, missing, or contains placeholders |

- Each row shows progress while loading, then a green check, yellow warning, or red error.
- Errors use plain language, for example "depth_in.csv is missing the 100-year column."
- **Remove** unloads an optional source.

### 4.2 Rainfall preview

After rainfall loads, a **View IDF curves** button opens a chart of intensity against duration for each return period, so the user can confirm the right data was loaded.

## 5. Map Layers and Overlays

- **Elevation:** hillshade with optional contours. A contour interval field (default 2 ft) is in the layer's settings.
- **Soils:** colored by hydrologic soil group (A, B, C, D) with a legend, and the map unit name on hover.
- **Flood zones:** hatched blue polygons.
- A collapsible **Legend** window lists every visible overlay and drawing layer.

## 6. Tracing the Drainage Area

1. Choose **Drainage → Trace drainage area** (shortcut **Alt+Shift+W**).
2. Click around the area that drains to the culvert. Contours help the user follow the ridgelines. The running area in acres appears in the status bar after the third click, updating only on clicks.
3. Click the first vertex or press **Enter** to close it. **Esc** cancels.
4. A dialog asks for a name. If no soils data is loaded, it also asks for one hydrologic soil group.

If the area is larger than the Rational Method limit set in Miscellaneous.md, a message says the NRCS method will be used for the peak flow.

## 7. Tracing Land Cover

1. Choose **Drainage → Add land cover** (shortcut **Alt+Shift+C**).
2. A floating **Land cover palette** lists the land cover types from the reference tables, each with a color swatch, for example "Roof," "Pavement, asphalt," "Grass, good condition," "Woods, good condition."
3. The user picks a type and draws polygons on the imagery. The tool stays in drawing mode for the next polygon.
4. Polygons are clipped to the drainage area, and overlaps between land cover polygons are not allowed. The newer polygon is trimmed, and a message says so.
5. A **Default land cover** dropdown in the palette sets the type for any part of the drainage area not traced.

A **Land cover table** shows each type, its area (ac and %), soil group(s), C value, and CN, with a running composite C and composite CN at the bottom.

## 8. Drawing the Flow Path

1. Choose **Drainage → Draw flow path** (shortcut **Alt+Shift+F**).
2. Click from the farthest point in the drainage area down to the culvert inlet. Press **Enter** to finish.
3. A **Flow path table** lists each segment with its length, start and end elevation, and slope. The user sets each segment's flow type (sheet, shallow concentrated, channel) and surface. Channel segments also ask for Manning's n and cross-section dimensions.
4. Changing a flow type splits or merges segments at vertices. The first segment defaults to sheet flow, limited to the maximum sheet flow length (see Miscellaneous.md). Longer sheet flow segments show a warning.
5. Each segment's travel time and the total time of concentration update as values change.
6. The flow path can be shown as an elevation profile chart.

## 9. Placing the Culvert

1. Choose **Drainage → Place culvert** (shortcut **Alt+Shift+V**).
2. Click the inlet, then the outlet, across the road.
3. A **Culvert details** dialog asks for:
   - Name and linked drainage area
   - Road class (sets the design storm and limits from the design criteria table)
   - Mode: **Design** (the tool finds the smallest standard size that passes) or **Check** (the user enters a size)
   - Shape, material, inlet edge type, number of barrels
   - Inlet and outlet invert elevations and road crest elevation, filled from the DEM and editable, with a "surveyed" check box
   - Tailwater: a typed depth, or downstream channel dimensions
4. Length and slope are shown, computed from the drawing and inverts.

## 10. Running Calculations

### 10.1 Running

**Drainage → Calculate** runs the hydrology and culvert calculations for all crossings or the selected crossing. A progress bar is shown. Anything missing is listed with the step to fix it, for example "Culvert 'Pleasant View Rd': road crest elevation missing."

### 10.2 Hydrology results

A **Hydrology results** panel shows:

- Drainage area, composite C, composite CN
- Time of concentration with each segment's travel time
- Method used (Rational or NRCS) and why
- A table of peak flow (cfs) for each return period, with intensity (Rational) or runoff depth (NRCS)
- A **Show calculation** expander with every intermediate value

### 10.3 Culvert results

A **Culvert results** panel shows:

- The selected size (Design mode) or the size checked (Check mode), and a large **Pass** or **Fail** label
- For the design and check storms: flow, inlet control headwater, outlet control headwater, controlling headwater, HW/D, freeboard to road crest, outlet velocity, and which control governs
- In Design mode, a table of every size tried, showing why each smaller size failed
- A headwater rating curve chart of headwater against flow, with the design flow, allowable headwater, and road crest marked
- A culvert profile drawing with the ground, road crest, barrel, headwater, and tailwater
- Warnings, for example "Outlet velocity 11.2 ft/s exceeds the 10 ft/s limit; outlet protection is recommended."

On the map, the culvert line is drawn green when it passes and red when it fails, and labeled with its size.

### 10.4 Trying alternatives

A **Compare alternatives** button lets the user add up to three versions of the culvert (for example a single 48 in RCP, twin 36 in RCP, and a box) and view them side by side. The user marks one as **Selected** for the report.

## 11. Generating the Report

1. Choose **Report → Generate PDF report**.
2. The dialog asks for report title, project location, prepared by, date, the crossings to include, the map extent, and optional sections (alternatives, soils map, flood zone map, full calculation appendix).
3. **Generate** shows progress. If results are out of date, the tool asks to recalculate first.
4. A **Download PDF** link appears in the status bar, following the pattern of the existing point export.
5. The existing **Export** menu gains **Drainage data** entries for drainage areas, land cover, flow paths, culverts, and the results CSV, each as CSV or GeoJSON. They use the same Download link in the status bar as the existing point export.

If any reference value marked `PLACEHOLDER` is used, the dialog warns before generating and the report repeats the warning.

## 12. Messages and Help

- Every error says what went wrong and what to do next.
- Units are shown next to every number.
- A new **Help** menu (the viewer has none today) has **Culvert design guide**, which opens a step-by-step guide that follows the Design checklist.

## 13. Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| Alt+Shift+W | Trace drainage area |
| Alt+Shift+C | Add land cover |
| Alt+Shift+F | Draw flow path |
| Alt+Shift+V | Place culvert |
| Enter | Finish drawing |
| Esc | Cancel drawing |

Existing shortcuts keep their meaning: Ctrl+N, Ctrl+O, Ctrl+S, Ctrl+Shift+W (File), Ctrl+A, Alt+Shift+A, Alt+Shift+D (Select), and Alt+Shift+P, Alt+Shift+L (Add). None of the new shortcuts reuse these. Like the existing ones, the new shortcuts are inactive while a dialog is open, and Ctrl+A still selects text in editable fields.

## 14. Example Walkthrough

This is what one complete session looks like to a user sizing a culvert under a county road.

### 14.1 Set up

1. Start the tool and open `http://127.0.0.1:5412`.
2. In the **New document** tab, name the document `Pleasant View Rd culvert`, choose **Culvert design**, keep the image folder `images/dane-county`, and click **Create**. The map opens on the imagery with the CRS badge showing EPSG:7599.
3. Open **File → Data sources…**, load `data/elevation`, the two rainfall CSVs, and the soils files. All rows show green checks. Click **View IDF curves** to confirm the rainfall looks right.

### 14.2 Draw the site

4. Turn on **Elevation** with 2 ft contours. Use **Drainage → Trace drainage area** to follow the ridgeline around the area draining to the road. The status bar reads "38.42 ac."
5. Use **Drainage → Add land cover** to trace roofs, pavement, and woods. Set the default land cover to "Grass, good condition." The Land cover table shows a composite C of 0.38 and CN of 74.
6. Use **Drainage → Draw flow path** from the far ridge to the road. Set the first 100 ft as sheet flow over grass, the next segment as unpaved shallow concentrated flow, and the last as a grassed channel. Tc shows 27.4 min.
7. Use **Drainage → Place culvert** to click the inlet and outlet across the road. Choose road class "County road," **Design** mode, circular RCP with a square-edge headwall. Inverts and road crest fill in from the DEM.

### 14.3 Calculate and review

8. Click **Drainage → Calculate**. Hydrology results show the Rational Method was used, with a 25-year design flow. Culvert results show that a 36 in pipe failed HW/D and a 42 in pipe passed, so the culvert line turns green and is labeled "42 in RCP."
9. Click **Compare alternatives**, add twin 30 in RCP, and see that it also passes with lower headwater. Mark the 42 in pipe as **Selected**.

### 14.4 Report

10. Choose **Report → Generate PDF report**, fill in the title and names, and click **Generate**. Click **Download PDF** in the status bar to save `Pleasant_View_Rd_culvert_culvert_report_2026-12-01.pdf`.

The numbers in this walkthrough are only for illustration.

## 15. Existing Behavior That Must Keep Working

Document chooser, autosave, layers, image selection, points, polylines, measurement tools, CRS badge, point export, and tile cache settings must work exactly as before in both Standard and Culvert design documents.
