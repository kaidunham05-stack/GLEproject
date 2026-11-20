# Data Inputs

**Project:** Drainage Area Runoff and Culvert Sizing Tool
**Starting point:** Aerial Image Viewer (Flask, Rasterio, SQLite)

## 1. Purpose

This document specifies every dataset the improved tool must accept, the format each dataset arrives in, where it is stored on the user's computer, and how it is integrated with the aerial imagery that the starting-point tool already handles. The tool lets a user trace a drainage area and its land cover on Dane County aerial imagery, computes the design peak flow using rainfall, soils, and elevation data, and sizes a road culvert that passes the flow within headwater limits.

Sections 4 to 10 describe each dataset. Section 13 summarizes every change the starting-point tool needs in order to handle the new data, and Section 14 explains how to download each dataset.

## 2. Summary of Data Sources

| Dataset | Source | Format | Required? | Local location | Used for |
|---|---|---|---|---|---|
| Aerial orthoimagery (existing) | Dane County Imagery Download | 4-band GeoTIFF, 0.25 ft pixels, CRS embedded in the GeoTIFF tags, with `.tfw`, `.aux.xml`, and `.tif.xml` sidecars | Required | `images/dane-county/` | Base map; tracing drainage area, land cover, flow path, culvert |
| Bare-earth elevation (DEM) | GeoData@Wisconsin: Lidar-Derived Tiled DEM for Dane County, WI (2024, or 2017 USGS 3DEP) | GeoTIFF tiles in WISCRS Dane (ftUS), elevations in feet (NAVD88) | Required for automatic slopes; optional if elevations are typed in | `data/elevation/` | Flow path slopes, culvert inverts, road crest, profiles |
| Design rainfall | NOAA Atlas 14, Volume 8, Version 2.0 (Midwestern States), from the NOAA Precipitation Frequency Data Server | CSV (intensity and depth tables) | Required | `data/rainfall/` | Rainfall intensity and depth for each design storm |
| Soils | USDA NRCS SSURGO, from Web Soil Survey | Shapefile polygons plus attribute CSV, or one GeoJSON | Optional (HSG can be chosen manually) | `data/soils/` | Hydrologic soil group for runoff coefficients and curve numbers |
| FEMA flood hazard zones | FEMA National Flood Hazard Layer | Shapefile or GeoJSON | Optional | `data/flood/` | Display only; warns when the crossing is in a mapped floodplain |
| Runoff coefficient table | Team-provided from a cited design reference | CSV | Required | `reference/hydrology/runoff_coefficients.csv` | Rational Method C values |
| Curve number table | NRCS TR-55, Table 2-2 | CSV | Required | `reference/hydrology/curve_numbers.csv` | NRCS curve numbers |
| TR-55 unit peak discharge coefficients | NRCS TR-55, Exhibit 4 | CSV | Required | `reference/hydrology/tr55_unit_peak.csv` | NRCS graphical peak discharge |
| Culvert coefficients | FHWA HDS-5, Appendix A | CSV | Required | `reference/culverts/inlet_control_coefficients.csv`, `entrance_loss.csv` | Inlet and outlet control headwater |
| Standard culvert sizes and roughness | Team-provided from manufacturer and design references | CSV | Required | `reference/culverts/culvert_sizes.csv` | Candidate sizes, Manning's n |
| Design criteria | Team-provided from WisDOT or local ordinance | CSV | Required | `reference/criteria/design_criteria.csv` | Design storm, allowable HW/D, freeboard, velocity limits |
| User-drawn site data | Created in the tool | SQLite (`documents.sqlite3`) | Created in tool | Beside `app.py` | All calculations |

## 3. Coordinate Systems and Units

### 3.1 Working coordinate system

- The working map CRS is the CRS of the Dane County imagery: **EPSG:7599, NAD83(2011) / WISCRS Dane (ftUS)**, linear unit US survey foot. This was confirmed by reading the downloaded tile `images/dane-county/470914/c470914hld.tif` with Rasterio. The county imagery has no `.prj` sidecar; the CRS is stored in the GeoTIFF tags, which the existing catalog already reads. The Dane County LiDAR DEMs use the same CRS, so imagery and elevation line up without reprojection.
- Areas, lengths, and slopes are computed only in a projected CRS. If the map CRS is geographic, the tool refuses to calculate and tells the user to choose a projected CRS, matching the existing Measure tool.

### 3.2 Units

| Quantity | Unit |
|---|---|
| Drainage area | acres (ac); square feet shown for small areas |
| Length | feet (ft) |
| Elevation, headwater, tailwater | feet (ft) |
| Slope | ft/ft, displayed as percent |
| Rainfall depth | inches (in) |
| Rainfall intensity | inches per hour (in/hr) |
| Time of concentration | minutes (min) |
| Flow | cubic feet per second (cfs) |
| Velocity | feet per second (ft/s) |
| Culvert size | inches (in) |

### 3.3 Reprojection

- Raster data in another CRS is reprojected with the existing Rasterio warp path.
- Vector data (SSURGO and FEMA layers, both delivered in geographic coordinates) is reprojected to the map CRS when loaded.
- If a DEM does not state its vertical units, the user declares them (ft or m) in the Data Sources dialog. Metres are converted to feet internally.

## 4. Aerial Imagery (Existing Source)

### 4.1 What is reused unchanged

Folder scanning, the SQLite image catalog in `catalogs/` (one active catalog per server, last folder remembered in `catalog-settings.json`), sidecar handling, tile rendering, layers, and the tile cache stay as they are. Source TIFFs are never modified. The imagery is downloaded by section and unzipped into one subfolder per section (for example `images/dane-county/470914/`); the app ignores ZIP files.

### 4.2 How imagery is used

Imagery is the background on which the user traces the drainage area, land cover, flow path, and culvert. The tool does not read pixel values for calculations in version 1. Reading pixels to classify impervious cover is the stretch goal in Miscellaneous.md.

## 5. Elevation Data (DEM)

### 5.1 Source and format

- **Source:** the *Lidar-Derived Tiled DEM for Dane County, WI* on GeoData@Wisconsin (UW–Madison). The 2024 collection is preferred because it is the most recent. The 2017 USGS 3DEP collection is the fallback.
- **Format:** single-band GeoTIFF tiles of bare-earth elevation, each covering about 2,250 ft × 2,250 ft (about 10 MB each), with a defined nodata value.
- **Coordinates:** horizontal WISCRS Dane (ftUS), EPSG:7599. Vertical NAVD88, in feet.
- **Georeferencing:** embedded GeoTIFF tags, or `.tfw` and `.prj` sidecars.
- Only the few tiles that cover the drainage area are downloaded. The countywide DEM (several GB) must not be used.

### 5.2 Location

```text
data/
  elevation/
    dem_tile_01.tif (+ .prj)
```

### 5.3 Changes needed in the tool

1. **Separate data role.** The DEM is not added to the imagery catalog or rendered as a photo. The existing catalog (`aerial_viewer/catalog.py`) supports only one active image folder per server, so the DEM gets its own **Elevation folder** setting and its own catalog (`catalogs/elevation-*.sqlite3`) that does not replace the active imagery catalog.
2. **Rendering.** An `Elevation` layer shows a hillshade with optional contour lines at a user-set interval, with the normal eye toggle and wash strength.
3. **Sampling.** The backend provides elevation at a point and an elevation profile along a polyline, sampled at a fixed spacing (default 5 ft).
4. **Nodata.** Profile points with nodata are skipped. If more than 10% of a flow path segment is nodata, its slope must be entered by hand.

### 5.4 Integration with existing data

- When a DEM is loaded, new points and vertices get their Z value from the DEM instead of the current default of `0.0`. Feature coordinates are already stored as XYZ triples, so this needs no change to the stored geometry format.
- Flow path segment slopes come from the elevation difference between segment ends divided by segment length.
- Culvert inlet and outlet inverts, and the road crest elevation, default to DEM values and can be overridden with surveyed values.

## 6. Design Rainfall (NOAA Atlas 14)

### 6.1 Format

The team downloads the precipitation frequency estimates for the project site from the NOAA Precipitation Frequency Data Server as CSV:

- **Intensity table** (`intensity_in_per_hr.csv`): partial-duration series, rows for durations from 5 minutes to 24 hours, columns for return periods 1, 2, 5, 10, 25, 50, and 100 years.
- **Depth table** (`depth_in.csv`): the same layout with depths in inches.

The NOAA CSV includes header lines. The tool must skip them and read the table of point estimates. The latitude and longitude of the site are read from the header and shown in the report.

### 6.2 Location

```text
data/
  rainfall/
    intensity_in_per_hr.csv
    depth_in.csv
```

### 6.3 Integration

- The intensity for a time of concentration between table durations is interpolated on log-duration and log-intensity scales.
- The 2-year, 24-hour depth is used for TR-55 sheet flow travel time.
- The 24-hour depth for each return period is used for the NRCS curve number method.
- If the drainage area is more than 10 miles from the rainfall point, the tool shows a warning.

## 7. Soils Data (NRCS SSURGO)

### 7.1 Format

From a Web Soil Survey Area of Interest, either:

- **Option A:** the map unit polygon shapefile (`soilmu_a_*.shp` with `.shx`, `.dbf`, `.prj`) and a CSV of attributes joined on `mukey`; or
- **Option B:** one GeoJSON with the attributes on each polygon.

| Field | Meaning |
|---|---|
| `mukey` | Map unit key |
| `muname` | Map unit name |
| `hydrologic_group` | Hydrologic soil group: A, B, C, D, or dual (for example A/D) |

### 7.2 Changes needed in the tool

- Add a read-only **vector overlay** layer type for polygons loaded from a file. Overlays are displayed and queried but not stored in the document's feature tables.
- Intersect soils with each land cover polygon to get the area of each soil group.
- Dual groups (for example A/D) use the undrained (second) group by default. The user can change this.
- Without soils data, the user chooses one hydrologic soil group for the whole drainage area.

## 8. FEMA Flood Zones (Optional)

- National Flood Hazard Layer flood hazard area polygons, as shapefile or GeoJSON, stored in `data/flood/`.
- Displayed as an overlay. If the culvert lies in a Special Flood Hazard Area, the results and report show: "Crossing is in a mapped floodplain. Local and FEMA requirements may apply."
- Not used in calculations.

## 9. Reference Tables

### 9.1 Runoff coefficients

`reference/hydrology/runoff_coefficients.csv`:

| Column | Example |
|---|---|
| `land_cover` | `Pavement, asphalt` |
| `hsg` | `B` (or `any`) |
| `c_value` | `0.90` |
| `source` | Citation |

### 9.2 Curve numbers

`reference/hydrology/curve_numbers.csv` with `land_cover`, `cn_a`, `cn_b`, `cn_c`, `cn_d`, and `source`, transcribed from TR-55 Table 2-2. Each land cover name must match the runoff coefficient table so one land cover choice sets both values.

### 9.3 TR-55 unit peak discharge coefficients

`reference/hydrology/tr55_unit_peak.csv` with `rainfall_type`, `ia_over_p`, `c0`, `c1`, `c2`, from TR-55 Exhibit 4.

### 9.4 Culvert coefficients

- `inlet_control_coefficients.csv`: `shape`, `material`, `inlet_edge`, `form` (1 or 2), `K`, `M`, `c`, `Y`, `source`, from FHWA HDS-5 Appendix A.
- `entrance_loss.csv`: `shape`, `material`, `inlet_edge`, `ke`, `source`.

### 9.5 Culvert sizes

`culvert_sizes.csv`: `shape` (circular or box), `material` (RCP, CMP, HDPE), `diameter_in` or `span_in` and `rise_in`, `mannings_n`, `source`.

### 9.6 Design criteria

`design_criteria.csv`: `road_class`, `design_return_period_yr`, `check_return_period_yr`, `max_hw_over_d`, `min_freeboard_ft`, `max_outlet_velocity_fps`, `source`. Each row is filled from the governing reference (for example the WisDOT Facilities Development Manual or a local ordinance). Rows not yet sourced are marked `PLACEHOLDER`.

### 9.7 Rules for all reference tables

- The tool checks that required columns exist when it starts and shows any missing file or column in the Data Sources dialog.
- If a required coefficient is missing for a chosen culvert type or land cover, the tool stops that calculation and says which value is missing. It never estimates a coefficient.

## 10. Site Data Drawn in the Tool

### 10.1 New feature type: polygon

The existing `features` table (created in `aerial_viewer/features.py`) stores one row per feature with a `kind` column and the full record as JSON in a `data` column, indexed by the `feature_bounds` R-tree. Only two kinds are allowed today (`KINDS = {"point", "polyline"}`), and feature IDs are the kind plus a UUID (for example `polyline-<uuid>`).

A **polygon** kind must be added:

- Add `polygon` to `KINDS`, with IDs of the form `polygon-<uuid>` and the record shape `{id, type, name, groupId, visible, coordinates, crs, color, fill, width}`. Coordinates are a list of XYZ vertices, like a polyline, with the ring closed implicitly (the first vertex is not repeated).
- Polygons must have at least three distinct vertices and must not self-intersect, using the same rule as the existing Area measurement (`static/measurements.js`).
- Keep the same `feature_bounds` R-tree index, document-scoped revision-checked writes, layer membership, server-backed selection scopes and type filters, and style inspector.
- Draw and hit-test polygons with a fill in `static/document-features.js`, and include them in the paged table editor (`<feature-editor>`) alongside Points and Segments.
- Export polygons as GeoJSON (WGS84, RFC 7946) and CSV. The current exporter (`aerial_viewer/point_exports.py`) handles points only, so it must be extended or a sibling exporter added.

### 10.1a Engineering attributes on features

`features.py` rebuilds each record from a fixed list of fields before saving, so any extra keys are dropped. A new optional `attributes` object must be added to that list and stored in the same `data` JSON. All drainage area, land cover, flow path, and culvert attributes in Sections 10.2 to 10.5 are stored there. Points and polylines without `attributes` behave exactly as before.

### 10.2 Drainage area

One polygon per crossing in a `Drainage areas` layer:

| Attribute | Notes |
|---|---|
| `name` | Unique in the document |
| `area_ac` | Computed from geometry, never typed |
| `hsg_override` | Optional single soil group when no soils data is loaded |

### 10.3 Land cover polygons

Polygons in a `Land cover` layer, each with a `land_cover` value from the reference tables. They are clipped to the drainage area. Any part of the drainage area not covered is assigned a default land cover chosen by the user (for example "Grass, good condition"), and its area is reported.

### 10.4 Flow path

One polyline per drainage area in a `Flow path` layer, from the most hydraulically distant point to the culvert inlet. It is divided into segments, and each segment stores:

| Attribute | Notes |
|---|---|
| `flow_type` | `sheet`, `shallow concentrated`, or `channel` |
| `surface` | Sheet flow surface (sets Manning's n) or `paved`/`unpaved` for shallow flow |
| `slope_override` | Optional, ft/ft |
| `channel_n`, `bottom_width_ft`, `side_slope`, `depth_ft` | Channel segments only |

### 10.5 Culvert crossing

One polyline in a `Culverts` layer from inlet to outlet:

| Attribute | Notes |
|---|---|
| `name` | Unique in the document |
| `drainage_area` | Linked drainage area |
| `road_class` | Selects the design criteria row |
| `shape`, `material`, `inlet_edge` | Select coefficients |
| `size` | Fixed size (analysis) or blank (design: tool picks the size) |
| `number_of_barrels` | Default 1 |
| `invert_in_ft`, `invert_out_ft` | From DEM or survey |
| `length_ft` | From geometry, can be overridden |
| `road_crest_ft` | Lowest road elevation over the culvert, from DEM or survey |
| `tailwater_method` | `entered depth` or `downstream channel` (Manning's normal depth) |
| `tailwater_ft` or channel geometry | Depending on method |

## 11. Example Folder Layout

```text
aerial-image-viewer/
  app.py
  documents.sqlite3
  images/
    dane-county/
      470914/     c470914hld.tif (+ .tfw, .aux.xml, .tif.xml)
  data/
    elevation/  dem_tile_01.tif (+ sidecars)
    rainfall/   intensity_in_per_hr.csv, depth_in.csv
    soils/      soilmu_a_wi025.shp (+ sidecars), soil_attributes.csv
    flood/      nfhl_flood_zones.geojson
  reference/
    hydrology/  runoff_coefficients.csv, curve_numbers.csv, tr55_unit_peak.csv
    culverts/   inlet_control_coefficients.csv, entrance_loss.csv, culvert_sizes.csv
    criteria/   design_criteria.csv
```

Paths are entered relative to the application folder so the project runs on any team member's computer.

## 12. Validation When Data Is Loaded

| Check | Result if it fails |
|---|---|
| File exists and is readable | Error naming the file |
| CRS defined | Prompt for EPSG code (raster) or error (vector) |
| DEM is single-band | Error: "Elevation file must have one band" |
| Rainfall tables have the expected durations and return periods | Error listing what is missing |
| Required CSV columns present | Error listing missing columns |
| Numbers parse and are in range (C between 0 and 1, CN between 30 and 100) | Row skipped and listed in a warning |
| Data overlaps the imagery | Warning: "Dataset does not overlap the current imagery" |

A failed load never removes previously loaded data or changes the open document.

## 13. Summary of Changes to the Starting Point Tool

### 13.1 Backend (Python, `aerial_viewer/`)

| Change | Why |
|---|---|
| Elevation catalog separate from the imagery catalog, with its own folder setting | A DEM must not appear as a photo layer or mix with imagery |
| Hillshade and contour tile rendering for single-band elevation rasters | The current renderer is built for photo bands |
| Elevation sampling at points and along polylines | Slopes, inverts, road crest, and profiles |
| Readers for NOAA Atlas 14 CSVs and the reference CSV tables, with column checks | New tabular inputs |
| Read-only vector overlay loader (shapefile and GeoJSON) with reprojection | Soils and flood zone layers |
| Polygon feature type in the `features` table, with R-tree index and export | Drainage areas and land cover |
| Calculation modules for hydrology and culvert hydraulics, kept separate from web routes | Testable engineering code |
| New API endpoints for data sources, calculations, and report generation | Connect the new interface to the backend |

### 13.2 Storage

| Change | Why |
|---|---|
| New `attributes` object in each feature's `data` JSON for drainage areas, land cover, flow path segments, and culverts | Store site inputs with the document |
| Document type value (`standard` or `culvert design`) as a new field in the document state JSON in `documents.sqlite3` | Create default layers and show the Drainage menu |
| Saved data source paths per document (relative to the application folder), in the document state JSON | Reopen a project with the same data |
| Calculation results stored in the document state JSON with an "inputs changed" marker | Show the Out of date badge |

The document store already keeps unknown state fields and the reserved `items` collection through ordinary saves, and checks the revision on every write, so these additions use the existing save queue and autosave.

### 13.3 Map display

| Change | Why |
|---|---|
| Elevation, soils, and flood zone layers in the existing Layers window, drawn on their own canvases above the imagery and below the drawn features | Use the existing eye toggles and wash strength |
| Polygon drawing and display with fill colors | Drainage area and land cover |
| Culvert line colored by Pass or Fail | Show results on the map |

### 13.4 What stays the same

Image scanning, sidecar handling, the image catalog, tile caching, points, polylines, measurement tools, documents, and autosave are reused without changes in behavior.

## 14. How to Download Each Dataset

### 14.1 Elevation (DEM tiles)

1. Go to GeoData@Wisconsin (geodata.wisc.edu) and search for **Lidar-Derived Tiled DEM Dane County 2024**.
2. Open the record and use its map or tile index to find the tiles covering the project site.
3. Download those tiles as GeoTIFF and unzip them.
4. Copy each `.tif` and its sidecars into `data/elevation/`.

### 14.2 Rainfall (NOAA Atlas 14)

1. Open the NOAA Precipitation Frequency Data Server (hdsc.nws.noaa.gov/pfds), choose Wisconsin, and click the project site on the map.
2. Choose **Data type: Precipitation intensity**, **Time series: Partial duration**, and download the estimates as CSV. Save the file as `intensity_in_per_hr.csv`.
3. Repeat with **Precipitation depth** and save it as `depth_in.csv`.
4. Copy both files into `data/rainfall/`.

### 14.3 Soils (SSURGO)

1. Open Web Soil Survey (websoilsurvey.nrcs.usda.gov) and draw an Area of Interest around the drainage area.
2. Under **Soil Data Explorer → Soil Properties and Qualities → Soil Qualities and Features**, run **Hydrologic Soil Group**.
3. Under **Download Soils Data**, download the spatial data for the Area of Interest. Export the hydrologic soil group table as CSV with the `mukey` column.
4. Copy the shapefile set and the CSV into `data/soils/`.

### 14.4 Flood zones (optional)

1. Open the FEMA Flood Map Service Center (msc.fema.gov) and search for the project location.
2. Download the National Flood Hazard Layer for Dane County.
3. Copy the flood hazard area layer (`S_FLD_HAZ_AR`) into `data/flood/`.
