# Outputs

**Project:** Drainage Area Runoff and Culvert Sizing Tool

## 1. Purpose

This document specifies what the tool produces. The primary output is a **self-contained PDF design report** containing the hydrology and culvert calculation results and the maps and charts that explain them. Anyone can open it in a standard PDF reader without the tool. Secondary outputs are CSV and GeoJSON exports and the on-screen results.

## 2. PDF Report: General Requirements

### 2.1 Self-contained

- One PDF file with every map, chart, and table embedded.
- No links, external files, or software other than a PDF reader are needed.
- Maps are embedded as raster images at no less than 150 dpi. Charts and tables are vector graphics or text where possible.

### 2.2 Layout

- US Letter, portrait, with landscape pages allowed for large maps.
- Header with the report title. Footer with the date, "Prepared by," and "Page X of Y."
- Numbered figures and tables with captions, for example "Figure 3. Headwater rating curve, Pleasant View Rd culvert."
- Units in every column heading and axis label.

### 2.3 File name

`<document-name>_culvert_report_<YYYY-MM-DD>.pdf`

## 3. PDF Report: Contents

Sections marked *optional* appear only when the related data is loaded and the user includes them.

### 3.1 Cover page

Title, project location, crossing name(s), prepared by, date, and a small location map.

### 3.2 Summary of results

For each crossing:

- Drainage area (ac), composite C, composite CN, time of concentration (min)
- Design storm return period and peak flow (cfs)
- Recommended culvert: number of barrels, shape, size, material, inlet edge
- Controlling headwater (ft), HW/D, freeboard (ft), outlet velocity (ft/s)
- Overall **Pass** or **Fail** against the design criteria
- Warnings (placeholder criteria, unsurveyed elevations, floodplain, high velocity)

### 3.3 Project data and sources

Table of every input: imagery, DEM, rainfall (NOAA Atlas 14 site latitude and longitude), soils, flood zones, reference table files, design criteria source, CRS (EPSG code and units), tool version, and date of calculation.

### 3.4 Method

One page summarizing the methods and their references: time of concentration (TR-55), Rational Method, NRCS curve number and TR-55 graphical peak discharge, culvert inlet and outlet control (FHWA HDS-5), tailwater, and the sizing procedure.

### 3.5 Site map (Figure)

- Aerial imagery background
- Drainage area outline, land cover polygons with a legend, flow path with segment types, and the culvert labeled with its size and Pass/Fail
- North arrow, scale bar in feet, CRS note

### 3.6 Land cover and runoff factors (Table)

| Land cover | Soil group | Area (ac) | Area (%) | C | CN |
|---|---|---|---|---|---|

Ends with the area-weighted composite C and composite CN.

### 3.7 Time of concentration (Table and Figure)

- Table: segment, flow type, surface, length (ft), slope (%), Manning's n, velocity (ft/s), travel time (min), and the total Tc.
- Figure: flow path elevation profile with segment types marked.

### 3.8 Rainfall and peak flow

- Figure: IDF curves from NOAA Atlas 14 with the Tc duration marked.
- Table: for each return period, the intensity at Tc (in/hr), 24-hour depth (in), runoff depth (in, NRCS), and peak flow (cfs) by the method used.

### 3.9 Culvert design

- Table: culvert inputs (shape, material, inlet edge, barrels, length, slope, inverts, road crest, tailwater method).
- Table: sizes tried in Design mode, each with inlet control HW, outlet control HW, controlling HW, HW/D, freeboard, outlet velocity, and Pass/Fail with the reason.
- Table: final culvert results for the design storm and the check storm.
- Figure: headwater rating curve, with headwater against flow for inlet and outlet control, the design flow, allowable headwater, and road crest.
- Figure: culvert profile with ground, road crest, barrel, headwater, and tailwater for the design storm.

### 3.10 Alternatives (*optional*)

A side-by-side table of up to three alternatives with size, barrels, controlling HW, HW/D, freeboard, velocity, and Pass/Fail. The selected alternative is marked.

### 3.11 Soils and flood zones (*optional*)

- Figure: soils by hydrologic soil group within the drainage area.
- Figure: flood zones near the crossing, with the floodplain warning if it applies.

### 3.12 Assumptions and limitations

Fixed text plus warnings for this run. At minimum:

- Drainage boundaries and land cover were traced from aerial imagery and should be field-checked.
- Elevations taken from LiDAR rather than survey are noted and limited by its vertical accuracy.
- Any reference values marked `PLACEHOLDER`.
- The applicability limits of each method used.

### 3.13 Appendix

- Every intermediate calculation value, in the order computed, so a reader can check the results by hand
- Reference values used (C, CN, culvert coefficients, Manning's n, design criteria) with sources

## 4. Calculation Results and Rounding

| Result | Unit | Rounding |
|---|---|---|
| Area | ac | 2 decimals |
| C, composite C | — | 2 decimals |
| CN | — | 1 decimal |
| Length | ft | Nearest 1 |
| Slope | % | 2 decimals |
| Velocity | ft/s | 1 decimal |
| Travel time, Tc | min | 1 decimal |
| Intensity | in/hr | 2 decimals |
| Rainfall and runoff depth | in | 2 decimals |
| Peak flow | cfs | 1 decimal |
| Headwater, tailwater, freeboard, elevations | ft | 2 decimals |
| HW/D | — | 2 decimals |

Rounding is for display only. Calculations use full precision.

## 5. Map and Chart Styling

- Pass is shown in green and Fail in red, always with the words "Pass" or "Fail."
- Land cover uses a fixed color per type, listed in the legend.
- Charts have titles, axis labels with units, and legends.
- Nothing relies on color alone, so the report reads in grayscale.

## 6. Data Exports

### 6.1 Results CSV

One row per crossing and return period: `crossing, drainage_area_ac, composite_c, composite_cn, tc_min, return_period_yr, method, intensity_in_hr, peak_flow_cfs, culvert, hw_inlet_ft, hw_outlet_ft, hw_control_ft, control_type, hw_over_d, freeboard_ft, outlet_velocity_fps, pass_fail, calculated_at`.

### 6.2 Geometry exports

Drainage areas, land cover, flow paths, and culverts as CSV (attributes) and GeoJSON (WGS84 longitude and latitude, following RFC 7946 like the existing point export).

## 7. On-Screen Outputs

The Hydrology results panel, Culvert results panel, map coloring, and charts show the same numbers as the report. The report and screen must never disagree for the same inputs.

## 8. Reproducibility

- The report lists the calculation date and time and the reference table file names.
- Generating the report twice from unchanged inputs gives identical numbers.

## 9. Acceptance Checklist

- [ ] PDF opens in a standard PDF reader on a computer without the tool
- [ ] Report includes the site map, land cover table, Tc table, peak flow table, culvert sizing table, rating curve, and profile
- [ ] Peak flow and headwater can be reproduced by hand from the appendix values
- [ ] Every figure and table is numbered and captioned
- [ ] Units appear on every number column and chart axis
- [ ] Optional sections appear only when their data is loaded and selected
- [ ] Placeholder and unsurveyed elevation warnings appear when applicable
- [ ] CSV and GeoJSON exports open in Excel and in a GIS program
