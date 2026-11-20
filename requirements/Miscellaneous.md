# Miscellaneous: Guidance for the Coding Agent

**Project:** Drainage Area Runoff and Culvert Sizing Tool

## 1. Project Context

- This is a course project for a civil and geological engineering computer tools class. The team has one civil and one geological engineering student.
- The goal is one focused tool: compute design runoff from a drainage area and size a road culvert, built on the existing aerial image viewer. Do not add unrelated features.
- Read this file together with `DataInputs.md`, `Interface.md`, and `Outputs.md`.

## 2. Before Writing Code

1. Read `AGENTS.md`, `ARCHITECTURE.md`, `STYLE.md`, and `README.md` and follow them. If these requirements conflict with them, ask the team first.
2. Use the project's `.venv` (`source .venv/bin/activate`). Run `python scripts/check.py --all` once before starting and at the end of each phase. During a phase, run `python scripts/check.py <every changed path>` as `ARCHITECTURE.md` describes. Node.js is installed on the team's computer, so JavaScript tests must run, not be skipped (`--require-javascript`). All existing tests must keep passing.
3. When adding a new Python module or JavaScript element, add its test contract to `scripts/check.py` so the focused checks select its tests.
4. Plan each phase in Section 3 before coding it, and summarize the plan for the team.

## 3. Development Order

Build a complete end-to-end tool first, then add extras.

| Phase | Work | Done when |
|---|---|---|
| 1 | Polygon feature type; drainage area and land cover layers and tables | Polygons drawn, saved, reopened, exported; composite C and CN correct |
| 2 | Rainfall loading and IDF interpolation | Interpolated intensities match hand values |
| 3 | Flow path and time of concentration (slopes typed by hand) | Tc matches a hand calculation |
| 4 | Rational Method peak flow | Matches a hand calculation |
| 5 | Culvert inlet and outlet control, sizing, results panel | Matches an HDS-5 worked example |
| 6 | PDF report | Acceptance checklist in Outputs.md passes |
| 7 | DEM loading, hillshade, contours, automatic slopes and inverts | Slopes and elevations filled from the DEM |
| 8 | Soils overlay and automatic soil groups | Composite values update from soils |
| 9 | NRCS curve number method and TR-55 peak | Matches a TR-55 worked example |
| 10 | Alternatives comparison and flood zone overlay | Report sections work |
| Stretch | See Section 9 | |

## 4. Engineering Methods and Sources

### 4.1 Composite runoff factors

- Composite C = Σ(Cᵢ × Aᵢ) ÷ ΣAᵢ.
- Composite CN = Σ(CNᵢ × Aᵢ) ÷ ΣAᵢ.
- C and CN values come only from the reference tables. Where a land cover overlaps more than one soil group, split it by soil group before weighting.

### 4.2 Time of concentration (NRCS TR-55)

Tc is the sum of segment travel times, Tt = L ÷ (3600 V) in hours, except sheet flow.

- **Sheet flow:** Tt = 0.007 (nL)^0.8 ÷ (P₂^0.5 × s^0.4), in hours, with L in ft (maximum 100 ft by default, a setting, following NRCS NEH Part 630 Chapter 15; the original TR-55 allowed 300 ft), P₂ the 2-year 24-hour rainfall in inches, s the slope in ft/ft, and n the sheet flow Manning's n from TR-55 Table 3-1.
- **Shallow concentrated flow:** V = 16.1345 s^0.5 (unpaved) or 20.3282 s^0.5 (paved), in ft/s.
- **Channel flow:** Manning's equation, V = (1.49 ÷ n) R^(2/3) s^(1/2), with the hydraulic radius at the entered flow depth.
- A minimum Tc setting is applied (default 5 minutes, team to confirm against the governing criteria).
- Slopes of zero or less are not allowed. The user must correct the elevations or enter a slope.

### 4.3 Rational Method

- Q = C × i × A, with Q in cfs, i in in/hr at duration Tc, and A in acres.
- For return periods above 10 years, apply a frequency factor Cf to C, with C × Cf limited to 1.0. Cf values come from the design criteria reference, not from this file.
- Use the Rational Method only for drainage areas up to a maximum area setting (default 200 ac, team to confirm against the governing criteria). Above that, use the NRCS method.

### 4.4 NRCS curve number method (TR-55)

- S = 1000 ÷ CN − 10; Ia = 0.2 S; runoff depth Q = (P − Ia)² ÷ (P − Ia + S) when P > Ia, otherwise 0.
- Peak discharge: qp = qu × Am × Q × Fp, where log(qu) = C₀ + C₁ log(Tc) + C₂ [log(Tc)]², with coefficients from TR-55 Exhibit 4 for the rainfall distribution type and Ia/P, Am in square miles, and Fp = 1.0 (no ponding adjustment in version 1).
- Ia/P is limited to 0.1–0.5 and Tc to 0.1–10 hours as TR-55 specifies. Outside those limits, show a warning and report the limit used.
- The rainfall distribution type for the site is a setting the team chooses from a cited reference.

### 4.5 Culvert hydraulics (FHWA HDS-5)

- **Inlet control:** use the unsubmerged equations (form 1 or 2 as set in the coefficient table) when Q ÷ (A D^0.5) ≤ 3.5, and the submerged equation when it is ≥ 4.0. Between 3.5 and 4.0, interpolate linearly. Include the slope correction term from HDS-5.
- **Outlet control:** HW = h₀ + H − L × S₀ (above the inlet invert), where H = [1 + kₑ + (29 n² L) ÷ R^1.33] × V² ÷ 2g in US units and h₀ = the larger of the tailwater depth and (d_c + D) ÷ 2.
- **Critical depth** for circular and box sections is computed numerically, not from charts.
- **Controlling headwater** is the larger of inlet and outlet control.
- **Tailwater:** the typed depth, or normal depth in the downstream channel from Manning's equation solved numerically.
- **Outlet velocity:** use normal depth velocity in the barrel for inlet control and full or partial barrel velocity for outlet control, as described in HDS-5.
- **Pass criteria:** controlling HW/D ≤ maximum HW/D, freeboard to road crest ≥ minimum freeboard, and outlet velocity ≤ maximum velocity (the velocity limit gives a warning, not a fail, unless the criteria row says otherwise). All limits come from `design_criteria.csv`.
- **Design mode:** try standard sizes from smallest to largest for the chosen shape and material, and select the first that passes the design storm. Then report the check storm result.
- Units are US customary throughout, with g = 32.2 ft/s².

### 4.6 Sources the team will provide

| Item | Source |
|---|---|
| Time of concentration, curve numbers, unit peak discharge | USDA NRCS, *Urban Hydrology for Small Watersheds*, Technical Release 55 (TR-55), 2nd ed., 1986 |
| Sheet flow length limit | USDA NRCS, *National Engineering Handbook*, Part 630, Chapter 15, Time of Concentration |
| Culvert equations and coefficients | FHWA, *Hydraulic Design of Highway Culverts*, HDS-5, 3rd ed., 2012 |
| Design rainfall | NOAA Atlas 14, Volume 8, Version 2.0 (Midwestern States), 2013 |
| Design storm frequency, allowable headwater, culvert criteria | WisDOT *Facilities Development Manual*, Chapter 13 (Drainage), including Section 13-10 (Hydrology) |
| Rational C values and frequency factors | WisDOT FDM Chapter 13 where it gives them; otherwise the hydrology textbook used in the course, cited by title, edition, and table number |
| Elevation | GeoData@Wisconsin, Lidar-Derived Tiled DEM for Dane County, WI |
| Soils | USDA NRCS Web Soil Survey (SSURGO) |

Each row of every reference CSV has a `source` column naming the document and table it came from.

**Never invent, estimate, or extrapolate a coefficient, table value, or design limit.** Use only the reference tables. If a value is missing, stop and report it. Rows marked `PLACEHOLDER` must be highlighted in the interface and listed in the report.

## 5. Testing and Verification

- Write unit tests for each step: composite factors, IDF interpolation, each Tc segment type, Rational Q, NRCS runoff depth and peak, critical depth, normal depth, inlet control (both forms and the transition zone), outlet control, and the sizing loop.
- Reproduce at least one worked example from TR-55 and one from HDS-5. Results must match within 2%.
- The team will supply one complete crossing calculated by hand. An end-to-end test must reproduce its peak flow and controlling headwater within 2%.
- Test that the new polygon area matches the existing Area measurement for the same vertices.
- Test that the PDF is generated, opens, and contains the expected crossing names and results.
- Do a browser check for every interface change, as `README.md` requires.
- Tests use small generated fixtures. Do not commit real imagery, DEMs, or soils files.

## 6. Design Preferences

- Match the existing look and structure: light mode, the compact 36 px top bar, floating windows, top menus declared in `templates/index.html` and run by `<application-menu>`, tables with 25 rows per page, status bar messages, and native custom elements as described in `ARCHITECTURE.md`. New panels (Land cover palette, results panels, Data sources) follow the `<feature-editor>` pattern: own their markup and listeners, receive data through ports, and leave database and revision logic in controllers. Do not add a front-end framework or build step.
- New backend code goes in the `aerial_viewer/` package (for example `aerial_viewer/hydrology.py`, `aerial_viewer/culverts.py`, `aerial_viewer/report.py`), with routes added to `aerial_viewer/web.py` under `/api/documents/<id>/...`. `app.py` stays the launcher. The server stays on port 5412.
- Use plain language labels, and show units next to every number.
- Do not rely on color alone. Pair Pass/Fail colors with words.
- Keep new Python dependencies to a minimum. Approved: `reportlab` (PDF), `matplotlib` (charts and report maps), and `pyshp` (shapefiles). Ask the team before adding anything else, and add them to `requirements.txt` with version ranges in the same style as the existing entries (for example `reportlab>=4,<5`).
- Solve equations (critical depth, normal depth) with simple, well-tested numerical methods such as bisection, with a stated tolerance.
- The tool must work offline. All data is local, with no network calls while running.

## 7. Things Not to Do

- Do not modify or delete source TIFFs, DEMs, soils, flood, rainfall, or reference files.
- Do not change existing behavior or keyboard shortcuts unless a requirement says so.
- Do not hardcode absolute paths or anything specific to one computer.
- Do not commit large data files.
- Do not present results as a stamped or final design. Label the report as a design support calculation.

## 8. Limitations to State in the Tool and Report

- Drainage boundaries and land cover are traced by hand from imagery.
- LiDAR elevations are limited by the DEM's resolution and vertical accuracy. Culverts and road crests should be surveyed for final design.
- Each method is valid only within its stated limits.
- The tool does not model detention storage, storm sewer networks, or unsteady flow.

## 9. Stretch Goals

Only after Phases 1–10 are complete:

- **Automatic drainage area delineation:** from a user-placed outlet point, compute flow direction and accumulation from the DEM (D8 method) and draw the drainage area for the user to accept or edit.
- **Automatic impervious cover:** classify roofs and pavement from imagery pixels inside the drainage area and offer them as land cover suggestions for the user to accept, edit, or reject. They are never used automatically.

## 10. Glossary

| Term | Meaning |
|---|---|
| C | Rational Method runoff coefficient |
| CN | NRCS runoff curve number |
| HSG | Hydrologic soil group (A to D) |
| Tc | Time of concentration |
| IDF | Intensity-duration-frequency |
| HW | Headwater depth above the inlet invert |
| TW | Tailwater depth at the outlet |
| HW/D | Headwater divided by culvert rise or diameter |
| Inlet control | Flow limited by the culvert entrance |
| Outlet control | Flow limited by barrel friction, losses, and tailwater |
| DEM | Digital elevation model (bare-earth LiDAR surface) |
