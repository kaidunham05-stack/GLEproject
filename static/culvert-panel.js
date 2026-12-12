/**
 * Autonomous culvert workflow window: project, drainage area, land cover, Tc,
 * design storm, Rational Method peak flow and the PDF report.
 *
 * The element owns its markup, drafts and listeners. Calculations happen on the
 * server; configure the element with `request`, `mapState` and `captureMap` ports.
 */
import {makeDraggable} from "./draggable-window.js";
import {polygonArea} from "./measurements.js";
import {convertValue, measuredLength, roundForInput, unitLabel} from "./culvert-units.js";
import {explainError} from "./culvert-messages.js";

const STEPS = ["Project", "Location & area", "Land cover", "Time of concentration", "Design storm", "Peak flow", "Culvert or pipe", "Report"];
const PEAK_STEP = 5;
const LOCATION_STEP = 1;
const CULVERT_STEP = 6;
const REPORT_STEP = 7;
const CULVERT_FIELDS = ["length", "slope", "inletInvert", "roadElevation", "shoulderElevation", "barrels", "material", "inletEdge", "size", "tailwaterMethod", "tailwater", "channelWidth", "channelSideSlope", "channelSlope", "channelN"];
const CULVERT_MATERIALS = [["RCP", "Round concrete pipe"], ["CMP", "Round corrugated metal pipe"], ["RCB", "Concrete box"]];
const RAINFALL_UNITS = ["in/hr", "mm/hr", "in", "mm"];
const DEFAULT_LAND_COVER = [["Lawns, heavy soil: average, 2-7%", 60], ["Pavement, asphalt", 40]];
let instanceCount = 0;

function numberOrNull(field) {

    const text = field?.value?.trim() ?? "";

    if (text === "") return null;

    const value = Number(text);

    return Number.isFinite(value) ? value : text;

}

function format(value, digits = 2) {

    if (value === null || value === undefined) return "—";

    return Number(value).toLocaleString(undefined, {minimumFractionDigits: digits, maximumFractionDigits: digits});

}

function option(value, label, selected = false) {

    const element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    element.selected = selected;

    return element;

}

function today() {

    const now = new Date();
    const offset = now.getTimezoneOffset() * 60000;

    return new Date(now - offset).toISOString().slice(0, 10);

}

export class CulvertPanel extends HTMLElement {

    constructor() {

        super();
        this.ports = {request: null, mapState: () => null, captureMap: () => null, showWatershed: () => {}, showLandCover: () => {}, showCulvert: () => {}, showSuggestion: () => {}};
        this.options = null;
        this.unitSystem = "US";
        this.watershed = {polygon: null, crs: null, crsUnits: null};
        this.landCoverMap = null;
        this.culvertLine = null;
        this.elevationSource = "";
        this.outlet = null;
        this.rainfallFiles = [];
        this.savedInputs = null;
        this.result = null;
        this.stale = false;
        this.step = 0;
        this.visited = new Set([0]);
        this.generation = 0;
        this.elevationGeneration = 0;

    }

    connectedCallback() {

        if (this.listeners) return;

        instanceCount += 1;
        this.idPrefix = `culvert-${instanceCount}`;
        this.listeners = new AbortController();
        this.render();
        const signal = this.listeners.signal;
        makeDraggable(this.dialog, signal);
        this.addEventListener("click", (event) => this.handleClick(event), {signal});
        this.addEventListener("change", (event) => this.handleChange(event), {signal});
        this.addEventListener("input", (event) => this.handleInput(event), {signal});
        this.dialog.addEventListener("keydown", (event) => this.handleKey(event), {signal});
        window.addEventListener("viewer:before-reload", (event) => {

            if (this.dialog.open && this.dirtyInputs) event.preventDefault();

        }, {signal});

    }

    disconnectedCallback() {

        this.listeners?.abort();
        this.listeners = null;

    }

    configure(ports) {

        Object.assign(this.ports, ports);

    }

    query(selector) {

        return this.querySelector(selector);

    }

    field(name) {

        return this.querySelector(`[name="${name}"]`);

    }

    render() {

        const steps = STEPS.map((label, index) => `<li><button type="button" data-step="${index}"><span class="step-number">${index + 1}</span><span class="step-label">${label}</span><span class="step-state" aria-hidden="true"></span></button></li>`).join("");
        this.innerHTML = `
<dialog class="culvert-dialog" aria-labelledby="${this.idPrefix}-heading">
    <div class="culvert-heading">
        <h2 id="${this.idPrefix}-heading">Culvert design</h2>
        <button type="button" class="icon-button" data-action="close" aria-label="Close culvert design" title="Close (inputs are kept)"><svg class="icon"><use href="#icon-remove"/></svg></button>
    </div>
    <div class="culvert-body">
        <nav class="culvert-steps" aria-label="Workflow steps"><ol>${steps}</ol></nav>
        <div class="culvert-content">
            <section data-panel="0">
                <h3>1 · Start a project</h3>
                <label>Project name <input name="name" maxlength="80" placeholder="Example Creek crossing" title="Used for the report file name: &lt;ProjectName&gt;_Culvert_Report.pdf"></label>
                <label>Project data folder <span class="culvert-inline"><input name="folder" spellcheck="false" placeholder="Application folder (sample-project until data/rainfall exists)" title="Leave blank for the application folder, or enter a path relative to it. Rainfall tables go in data/rainfall/, reference tables in reference/, reports in output/."><button type="button" data-action="inspect">Check folder</button></span></label>
                <fieldset class="culvert-choice" title="Applies to all inputs and outputs. Toggling converts the values already typed.">
                    <legend>Unit system</legend>
                    <label><input type="radio" name="unitSystem" value="US" checked> US customary</label>
                    <label><input type="radio" name="unitSystem" value="SI"> SI</label>
                </fieldset>
                <label>Road classification <select name="roadType" title="From reference/criteria/design_criteria.csv; sets the default design return period."></select></label>
                <h4>Datasets</h4>
                <table class="culvert-table culvert-datasets"><thead><tr><th>Dataset</th><th>Status</th><th>Files / note</th></tr></thead><tbody></tbody></table>
                <p class="hint" data-role="saved-hint" hidden>Saved inputs found in this folder. <button type="button" data-action="load-saved">Load saved inputs</button></p>
            </section>
            <section data-panel="1" hidden>
                <h3>2 · Culvert location and drainage area</h3>
                <p class="hint">The culvert is the design point: the drainage area is the land that drains to it, and the time of concentration (step 4) is measured to it. Place it first, then trace the area that drains to it. Use a projected CRS in metres or feet.</p>
                <div class="culvert-actions culvert-structure" role="radiogroup" aria-label="What to design">
                    <label class="culvert-check"><input type="radio" name="structure" value="culvert" checked> Culvert under a road (FHWA HDS-5)</label>
                    <label class="culvert-check"><input type="radio" name="structure" value="stormDrain"> Storm drain pipe (Manning, WisDOT FDM 13-25)</label>
                </div>
                <fieldset class="culvert-group">
                    <legend data-role="location-legend">Culvert location</legend>
                    <div class="culvert-actions">
                        <button type="button" class="culvert-primary" data-action="place-culvert" data-role="place-button" title="Drainage → Place culvert (Alt+Shift+V). Other windows are hidden while you click and come back afterwards.">Place culvert on map</button>
                        <button type="button" data-action="suggest-culvert" title="Find the lowest ground in the traced drainage area and suggest a culvert there">Suggest location (lowest point)</button>
                    </div>
                    <p class="hint" data-role="place-hint">Click the inlet (upstream end), then the outlet across the road. Or trace the drainage area below first and let the tool suggest a location at its lowest ground. Length, slope and elevations fill in from Dane County LiDAR; check them in step 7.</p>
                    <div data-role="suggestion" class="culvert-suggestion" hidden></div>
                    <p data-role="outlet-status" class="culvert-readout">No culvert location set.</p>
                </fieldset>
                <fieldset class="culvert-group">
                    <legend>Drainage area</legend>
                    <p class="hint">Trace the area that drains to the culvert with <b>Drainage → Trace drainage area</b> (Alt+Shift+W): click around it and press Enter. It is captured here automatically. You can also outline it with <b>Measure → Area</b> and press <b>Use measured area</b> before pressing Esc.</p>
                    <div class="culvert-actions">
                        <button type="button" data-action="use-measured">Use measured area</button>
                    </div>
                    <p data-role="watershed-status" class="culvert-readout">No watershed polygon captured.</p>
                <fieldset class="culvert-choice">
                    <legend>Drainage area source</legend>
                    <label><input type="radio" name="areaSource" value="measured" checked> Measured polygon</label>
                    <label><input type="radio" name="areaSource" value="manual"> Enter area</label>
                </fieldset>
                <label>Drainage area (<span data-unit="area"></span>) <input name="area" inputmode="decimal" data-quantity="area" title="Total contributing drainage area. Rational Method is recommended below about 200 ac (80 ha)." disabled></label>
                </fieldset>
            </section>
            <section data-panel="2" hidden>
                <h3>3 · Land cover and runoff coefficient</h3>
                <p class="hint">Percent of the drainage area for each surface. Defaults are midpoints of the HEC-22 Table 3-1 ranges; edit C to suit the site. <b>Drainage → Land cover…</b> (Alt+Shift+C) recognizes the land cover from the imagery and fills this table.<span data-role="trace-surface-hint"> To trace one surface by hand, outline it with <b>Measure → Area</b>, then press <b>Use traced</b> on its row.</span></p>
                <div class="culvert-actions"><button type="button" data-action="open-land-cover">Recognize land cover…</button><label class="culvert-compact">Hydrologic soil group <select name="hsg" title="Soil group for the curve numbers (TR-55). No soils data is loaded, so one group is used for the whole area."><option value="">Not set</option><option value="A">A</option><option value="B">B</option><option value="C">C</option><option value="D">D</option></select></label></div>
                <p data-role="land-cover-map" class="culvert-readout" hidden></p>
                <table class="culvert-table"><thead><tr><th>Surface</th><th title="Runoff coefficient (0–1)">C</th><th>% of area</th><th></th></tr></thead><tbody data-role="land-cover"></tbody></table>
                <div class="culvert-actions"><button type="button" data-action="add-land-cover">Add surface</button><span data-role="land-cover-total" class="culvert-readout"></span></div>
            </section>
            <section data-panel="3" hidden>
                <h3>4 · Time of concentration (NRCS TR-55)</h3>
                <p class="hint">The flow path runs from the hydraulically most distant point of the drainage area to the culvert inlet placed in step 2 (shown on the map). List its segments in order: sheet flow ≤ 100 ft (30 m), then shallow concentrated, then channel flow; the last segment ends at the inlet. To trace a segment, use <b>Measure → Distance</b>, then press <b>Use traced</b> on its row.</p>
                <p data-role="flow-path-check" class="culvert-readout"></p>
                <table class="culvert-table"><thead><tr><th>Type</th><th>Length (<span data-unit="length"></span>)</th><th title="Rise over run, e.g. 0.02 for 2%">Slope</th><th>Details</th><th></th></tr></thead><tbody data-role="segments"></tbody></table>
                <div class="culvert-actions"><button type="button" data-action="add-segment">Add segment</button></div>
                <details>
                    <summary>Override Tc</summary>
                    <label>Tc override (min) <input name="tcOverride" inputmode="decimal" title="Replaces the computed Tc. The 5-minute Rational minimum is not applied to overrides."></label>
                    <label>Reason (printed in the report) <input name="tcReason" maxlength="200"></label>
                </details>
            </section>
            <section data-panel="4" hidden>
                <h3>5 · Design storm</h3>
                <div class="culvert-actions"><button type="button" class="culvert-primary" data-action="noaa" title="Downloads NOAA Atlas 14 intensity and depth for the culvert location (needs internet)">Get NOAA rainfall for this site</button><span data-role="noaa-status" class="culvert-readout" aria-live="polite"></span></div>
                <label>Intensity table (data/rainfall) <select name="rainfallFile" title="NOAA Atlas 14 PFDS intensity CSV (intensity_in_per_hr.csv) or the tidy layout described in the README."></select></label>
                <label>Depth table for P2, optional <select name="depthFile" title="NOAA Atlas 14 PFDS depth CSV (depth_in.csv). Its 2-year 24-hour depth is used for sheet flow."></select></label>
                <p data-role="rainfall-status" class="hint"></p>
                <div class="culvert-row">
                    <label>Table units <select name="rainfallUnits" title="Detected from the file when stated; confirm before calculating."></select></label>
                    <label class="culvert-check"><input type="checkbox" name="rainfallUnitsConfirmed"> I confirm these units</label>
                </div>
                <label>Design return period (years) <select name="returnPeriod" title="Defaults to the road class's design_return_period_yr in reference/criteria/design_criteria.csv."></select></label>
                <label>Reason for changing the return period (printed in the report) <input name="returnPeriodReason" maxlength="200"></label>
                <label>2-year 24-hour rainfall P2 (<span data-unit="depth"></span>), optional <input name="p2Depth" inputmode="decimal" data-quantity="depth" title="Needed for sheet flow. Leave blank to read the 2-year 24-hour value from the rainfall table."></label>
                <details>
                    <summary>Override rainfall intensity</summary>
                    <label>Intensity (<span data-unit="intensity"></span>) <input name="intensityOverride" inputmode="decimal" data-quantity="intensity" title="Replaces the intensity read from the IDF table for a duration equal to Tc."></label>
                    <label>Reason (printed in the report) <input name="intensityReason" maxlength="200"></label>
                </details>
            </section>
            <section data-panel="5" hidden>
                <h3>6 · Design peak flow</h3>
                <div class="culvert-actions"><button type="button" class="culvert-primary" data-action="calculate" title="Calculate Peak Flow (Ctrl+Enter)">Calculate Peak Flow</button></div>
                <p data-role="stale" class="culvert-stale" hidden>Inputs changed – needs recalculation.</p>
                <div data-role="result" class="culvert-result" aria-live="polite"></div>
            </section>
            <section data-panel="6" hidden>
                <h3 data-role="structure-heading">7 · Size the culvert (FHWA HDS-5)</h3>
                <fieldset class="culvert-group">
                    <legend data-role="crossing-legend">Crossing and elevations</legend>
                    <div class="culvert-actions">
                        <button type="button" data-action="place-culvert" data-role="move-button" title="Click the inlet, then the outlet again. The drainage area is kept; check that it still drains to the new location.">Move culvert</button>
                        <span class="hint" data-role="placed-hint">The culvert placed in step 2. Check the values filled from LiDAR and edit them if you have survey data.</span>
                    </div>
                    <div data-role="elevation-readout" class="culvert-readout" hidden></div>
                    <div class="culvert-row">
                        <label>Inlet invert elevation (<span data-unit="length"></span>) <input name="culvert-inletInvert" inputmode="decimal" data-quantity="length" title="Elevation of the inside bottom of the culvert at its upstream end. Filled from LiDAR ground at the inlet."></label>
                        <label data-structure="culvert">Road low point elevation (<span data-unit="length"></span>) <input name="culvert-roadElevation" inputmode="decimal" data-quantity="length" title="Lowest road surface elevation over the culvert. Filled from the highest LiDAR ground between the culvert ends."></label>
                    </div>
                    <div class="culvert-row">
                        <label>Length (<span data-unit="length"></span>) <input name="culvert-length" inputmode="decimal" data-quantity="length" title="Barrel length from inlet to outlet"></label>
                        <label>Slope (rise/run) <input name="culvert-slope" inputmode="decimal" placeholder="0.01 = 1%" title="Barrel slope as rise over run, e.g. 0.01 for 1%"></label>
                        <label data-structure="culvert">Subgrade shoulder elevation (<span data-unit="length"></span>), optional <input name="culvert-shoulderElevation" inputmode="decimal" data-quantity="length" title="WisDOT keeps headwater below this point. Blank checks against the road low point."></label>
                    </div>
                    <div class="culvert-actions">
                        <label class="culvert-check"><input type="checkbox" name="culvert-surveyed"> Elevations are surveyed (leave unchecked if from LiDAR or assumed)</label>
                        <button type="button" data-action="fill-elevations" title="Fill the elevations again from the LiDAR along the placed culvert">Refill from LiDAR</button>
                    </div>
                </fieldset>
                <fieldset class="culvert-group" data-structure="stormDrain" hidden>
                    <legend>Storm drain pipe</legend>
                    <div class="culvert-row">
                        <label>Pipe role <select name="pipe-role" title="Sets the minimum diameter (WisDOT FDM 13-25-15.4)"></select></label>
                        <label>Pipe material <select name="pipe-material"></select></label>
                        <label>Diameter <select name="pipe-size" title="Automatic picks the smallest size that meets the criteria; choose a size to check it"></select></label>
                    </div>
                    <p class="hint">The pipe carries the design peak flow Q from steps 1–6 for the drainage area that drains to the design point placed in step 2 (the lowest point from Suggest location, or a point you place). The slope comes from the field above (LiDAR when placed). Sized by Manning's equation flowing full: the smallest listed pipe that carries Q, runs no more than 0.8 full and keeps at least 2.5 ft/s.</p>
                </fieldset>
                <fieldset class="culvert-group" data-structure="culvert">
                    <legend>Pipe</legend>
                    <div class="culvert-row">
                        <label>Culvert type <select name="culvert-material"></select></label>
                        <label>Inlet type <select name="culvert-inletEdge" title="FHWA HDS-5 Table A.1 inlet"></select></label>
                    </div>
                    <div class="culvert-row">
                        <label>Number of barrels <select name="culvert-barrels" title="Identical culverts side by side that share the flow">${[1, 2, 3, 4, 5, 6].map((count) => `<option>${count}</option>`).join("")}</select></label>
                        <label>Size <select name="culvert-size" title="Automatic picks the smallest size that passes; choose a size to check it"></select></label>
                    </div>
                </fieldset>
                <fieldset class="culvert-group" data-structure="culvert">
                    <legend>Tailwater</legend>
                    <div class="culvert-row">
                        <label>Tailwater <select name="culvert-tailwaterMethod"><option value="depth">Enter depth</option><option value="channel">From downstream channel</option></select></label>
                        <label data-tailwater="depth">Tailwater depth (<span data-unit="length"></span>) <input name="culvert-tailwater" inputmode="decimal" data-quantity="length" value="0" title="Water depth above the outlet invert; 0 for a free outlet"></label>
                    </div>
                    <div class="culvert-row" data-tailwater="channel" hidden>
                        <label>Bottom width (<span data-unit="length"></span>) <input name="culvert-channelWidth" inputmode="decimal" data-quantity="length"></label>
                        <label>Side slope (H:1V) <input name="culvert-channelSideSlope" inputmode="decimal" title="Horizontal run per 1 vertical, e.g. 3"></label>
                        <label>Channel slope <input name="culvert-channelSlope" inputmode="decimal" title="Rise over run, e.g. 0.005"></label>
                        <label>Manning's n <input name="culvert-channelN" inputmode="decimal"></label>
                    </div>
                </fieldset>
                <div class="culvert-actions"><button type="button" class="culvert-primary" data-action="size-culvert" data-role="size-button">Size Culvert</button><span class="hint">Tries standard sizes from smallest to largest and picks the first that passes.</span></div>
                <p data-role="culvert-stale" class="culvert-stale" hidden>Inputs changed – needs recalculation.</p>
                <div data-role="culvert-result" class="culvert-result" aria-live="polite"></div>
            </section>
            <section data-panel="7" hidden>
                <h3>8 · Review and generate report</h3>
                <label>Report title <input name="title" maxlength="120" placeholder="Same as project name"></label>
                <div class="culvert-row">
                    <label>Prepared by <input name="preparedBy" maxlength="80"></label>
                    <label>Date <input name="date" type="date"></label>
                </div>
                <label>Notes <textarea name="notes" rows="3" maxlength="1500"></textarea></label>
                <div data-role="review" class="culvert-result"></div>
                <div class="culvert-actions"><button type="button" class="culvert-primary" data-action="report">Generate Report</button></div>
                <p data-role="report-status" class="culvert-readout" aria-live="polite"></p>
                <div data-role="report-links" class="culvert-actions" hidden></div>
            </section>
        </div>
    </div>
    <div class="culvert-footer">
        <button type="button" data-action="back">Back</button>
        <button type="button" data-action="next">Next</button>
        <button type="button" data-action="save">Save project</button>
        <button type="button" data-action="reset" title="Return this step to its defaults">Reset step</button>
        <p data-role="message" class="culvert-message" role="status"></p>
    </div>
</dialog>`;
        this.dialog = this.query("dialog");
        this.field("date").value = today();
        this.field("culvert-material").append(...CULVERT_MATERIALS.map(([key, label]) => option(key, label)));
        this.updateUnitLabels();
        this.showStep(0);

    }

    async open() {

        if (!this.dialog.open) this.dialog.show();

        this.dialog.focus();

        if (!this.options) await this.loadOptions();

        if (this.options && !this.inspected) await this.inspect();

    }

    close() {

        this.dialog.close();

    }

    get isOpen() {

        return Boolean(this.dialog?.open);

    }

    /**
     * Hide the window while the culvert is placed on the map; inputs stay as they are.
     */
    minimize() {

        if (this.dialog.open) this.dialog.close();

    }

    message(text, kind = "") {

        const element = this.query('[data-role="message"]');
        element.textContent = text;
        element.dataset.kind = kind;

    }

    async loadOptions() {

        try {

            this.options = await this.ports.request("/api/culvert/options");

        } catch (error) {

            this.message(explainError(error), "error");

            return;

        }

        this.options.runoffCoefficients = [];
        this.options.roadTypes = [];
        const period = this.field("returnPeriod");

        for (const years of this.options.returnPeriods) {

            period.append(option(years, `${years}-year`, years === 25));

        }

        const units = this.field("rainfallUnits");

        for (const unit of RAINFALL_UNITS) {

            units.append(option(unit, unit));

        }

        this.addSegment({type: "sheet", length: 100, slope: 0.02, n: 0.24});
        this.addSegment({type: "shallow", length: 800, slope: 0.03, surface: "unpaved"});
        this.updateLandCoverTotal();
        this.dirtyInputs = false;

    }

    async inspect() {

        const folder = this.field("folder").value.trim();
        const generation = ++this.generation;
        this.message("Checking project folder…");

        try {

            const project = await this.ports.request(`/api/culvert/project?${new URLSearchParams({folder})}`);

            if (generation !== this.generation) return;

            this.inspected = true;
            this.applyReference(project.reference);
            this.showProject(project);
            const folderMessage = project.exists ? `Project folder: ${project.folder}` : `Folder not found yet; it will be created when you save or generate a report: ${project.folder}`;
            const referenceMessage = project.referenceError ? ` · ${project.referenceError}` : project.reference?.placeholders.length ? ` · ${project.reference.placeholders.length} reference row(s) are PLACEHOLDER` : "";
            this.message(`${folderMessage}${referenceMessage}`, project.referenceError ? "error" : project.exists && !referenceMessage ? "" : "warning");

        } catch (error) {

            if (generation === this.generation) this.message(explainError(error), "error");

        }

    }

    applyReference(reference) {

        const coefficients = reference?.runoffCoefficients ?? [];
        this.options.runoffCoefficients = coefficients.map((entry) => ({key: entry.land_cover, label: entry.land_cover, typical: entry.c, low: entry.low, high: entry.high, source: entry.source, placeholder: entry.placeholder}));
        this.options.roadTypes = reference?.roadClasses ?? [];
        const roadType = this.field("roadType");
        const previous = roadType.value;
        roadType.replaceChildren();

        for (const road of this.options.roadTypes) {

            const label = `${road.label} (default ${road.returnPeriod}-yr${road.placeholder ? ", PLACEHOLDER" : ""})`;
            roadType.append(option(road.key, label, road.key === previous));

        }

        const road = this.options.roadTypes.find((entry) => entry.key === roadType.value);

        if (road && !previous) this.field("returnPeriod").value = road.returnPeriod;

        this.options.culvertInlets = reference?.culvertInlets ?? [];
        this.options.culvertSizes = reference?.culvertSizes ?? [];
        this.options.stormDrainRoles = reference?.stormDrainRoles ?? [];
        this.options.pipeSizes = reference?.pipeSizes ?? [];
        this.updateCulvertChoices();
        this.updatePipeChoices(reference?.pipeMaterials ?? []);
        const noRows = !this.query('[data-role="land-cover"] tr');

        if (noRows && coefficients.length) this.addDefaultLandCover();

    }

    /**
     * List the inlet types and sizes that belong to the chosen culvert type.
     */
    updateCulvertChoices() {

        const material = this.field("culvert-material").value;
        const edge = this.field("culvert-inletEdge");
        const size = this.field("culvert-size");
        const previousEdge = edge.value;
        const previousSize = size.value;
        const inlets = this.options.culvertInlets.filter((entry) => entry.material === material);
        const sizes = this.options.culvertSizes.filter((entry) => entry.material === material);
        edge.replaceChildren(...inlets.map((entry) => option(entry.edge, entry.edge, entry.edge === previousEdge)));
        size.replaceChildren(option("auto", "Automatic (smallest that passes)"));

        for (const entry of sizes) {

            const key = `${entry.span}x${entry.rise}`;
            const metric = `${Math.round(entry.span * 25.4)}${material === "RCB" ? ` × ${Math.round(entry.rise * 25.4)}` : ""} mm`;
            const customary = material === "RCB" ? `${entry.span / 12} × ${entry.rise / 12} ft` : `${entry.span} in`;
            size.append(option(key, this.unitSystem === "US" ? customary : metric, key === previousSize));

        }

        this.updateTailwaterFields();

    }

    /**
     * Pipe roles, materials and diameters for the storm drain option, from the reference tables.
     */
    updatePipeChoices(materials = null) {

        const role = this.field("pipe-role");
        const material = this.field("pipe-material");
        const size = this.field("pipe-size");
        const previous = {role: role.value || "Trunk lateral", material: material.value || "RCP", size: size.value};

        if (materials) {

            role.replaceChildren(...(this.options?.stormDrainRoles ?? []).map((entry) => option(entry.role, `${entry.role} (min ${entry.minDiameterIn ?? "?"} in${entry.placeholder ? ", PLACEHOLDER" : ""})`, entry.role === previous.role)));
            material.replaceChildren(...materials.map((name) => option(name, name === "RCP" ? "Reinforced concrete (RCP)" : name === "CMP" ? "Corrugated metal (CMP)" : name, name === previous.material)));

        }

        size.replaceChildren(option("auto", "Automatic (smallest that passes)"));

        for (const entry of (this.options?.pipeSizes ?? []).filter((item) => item.material === material.value)) {

            const label = this.unitSystem === "US" ? `${entry.diameterIn} in` : `${Math.round(entry.diameterIn * 25.4)} mm`;
            size.append(option(String(entry.diameterIn), label, String(entry.diameterIn) === previous.size));

        }

    }

    get structure() {

        return this.query('[name="structure"]:checked')?.value ?? "culvert";

    }

    /**
     * Show the culvert or the storm drain fields; the location, elevations and slope are shared.
     */
    updateStructure() {

        const pipe = this.structure === "stormDrain";

        for (const element of this.querySelectorAll("[data-structure]")) {

            element.hidden = element.dataset.structure !== this.structure;

        }

        this.query('[data-role="structure-heading"]').textContent = pipe ? "7 · Size the storm drain pipe (Manning's equation)" : "7 · Size the culvert (FHWA HDS-5)";
        this.query('[data-role="crossing-legend"]').textContent = pipe ? "Location, inverts and slope" : "Crossing and elevations";
        this.query('[data-role="size-button"]').textContent = pipe ? "Size Pipe" : "Size Culvert";
        this.query('[data-role="location-legend"]').textContent = pipe ? "Pipe location (design point)" : "Culvert location";
        this.query('[data-role="place-hint"]').textContent = pipe ? "Click the pipe's upstream end at the design point, then its downstream end. Or trace the drainage area below first and let the tool suggest its lowest point. The inlet invert, length and slope fill in from Dane County LiDAR; check them in step 7." : "Click the inlet (upstream end), then the outlet across the road. Or trace the drainage area below first and let the tool suggest a location at its lowest ground. Length, slope and elevations fill in from Dane County LiDAR; check them in step 7.";
        this.updatePlacementButtons();

        for (const warning of this.querySelectorAll('[data-role="elevation-readout"] [data-road-warning]')) {

            warning.hidden = pipe;

        }

        this.showWatershed();

    }

    /**
     * Step 2 places the culvert; once placed, both steps 2 and 7 offer to move it.
     */
    updatePlacementButtons() {

        const noun = this.structure === "stormDrain" ? "pipe" : "culvert";
        const placed = Boolean(this.culvertLine);

        for (const role of ["place-button", "move-button"]) {

            this.query(`[data-role="${role}"]`).textContent = placed ? `Move ${noun}` : `Place ${noun} on map`;

        }

        this.query('[data-role="placed-hint"]').textContent = placed ? `The ${noun} placed in step 2. Check the values filled from LiDAR below and edit them if you have survey data.` : `No ${noun} placed yet. Place it in step 2 so the length, slope and elevations fill in from LiDAR, or type them below.`;

    }

    updateTailwaterFields() {

        const method = this.field("culvert-tailwaterMethod").value;

        for (const element of this.querySelectorAll("[data-tailwater]")) {

            element.hidden = element.dataset.tailwater !== method;

        }

    }

    collectCulvert() {

        const culvert = {surveyed: this.field("culvert-surveyed").checked, elevationSource: this.elevationSource || null, line: this.culvertLine};

        for (const name of CULVERT_FIELDS) {

            const field = this.field(`culvert-${name}`);
            const textChoice = ["material", "inletEdge", "size", "tailwaterMethod"].includes(name);
            culvert[name] = textChoice ? field.value : numberOrNull(field);

        }

        return culvert;

    }

    loadCulvert(culvert = {}) {

        const defaults = {barrels: 1, material: "RCP", size: "auto", tailwaterMethod: "depth", tailwater: 0};
        this.field("culvert-material").value = culvert.material ?? defaults.material;
        this.updateCulvertChoices();

        for (const name of CULVERT_FIELDS) {

            const field = this.field(`culvert-${name}`);
            const value = culvert[name] ?? defaults[name];

            if (value !== undefined) {

                field.value = value;

            } else if (field.tagName === "INPUT") {

                field.value = "";

            }

        }

        this.field("culvert-surveyed").checked = Boolean(culvert.surveyed);
        this.updateTailwaterFields();

    }

    addDefaultLandCover() {

        const available = this.options.runoffCoefficients;

        for (const [index, [key, percent]] of DEFAULT_LAND_COVER.entries()) {

            const listed = available.some((entry) => entry.key === key);
            this.addLandCoverRow({key: listed ? key : available[index]?.key, percent});

        }

        this.updateLandCoverTotal();

    }

    showProject(project) {

        const body = this.query(".culvert-datasets tbody");
        body.replaceChildren();

        for (const dataset of project.datasets) {

            const row = document.createElement("tr");
            const status = document.createElement("td");
            status.textContent = dataset.status;
            status.className = dataset.status === "Loaded" ? "status-loaded" : dataset.required ? "status-missing-required" : "status-missing";
            const name = document.createElement("td");
            name.textContent = `${dataset.label} (${dataset.folder})`;
            const detail = document.createElement("td");
            detail.textContent = dataset.files.length ? dataset.files.join(", ") : dataset.note;
            row.append(name, status, detail);
            body.append(row);

        }

        this.rainfallFiles = project.rainfallFiles;
        const select = this.field("rainfallFile");
        const previous = select.value;
        select.replaceChildren(option("", project.rainfallFiles.length ? "Choose a rainfall table…" : "None found – enter intensity manually"));

        for (const file of project.rainfallFiles) {

            select.append(option(file.name, file.name, file.name === previous));

        }

        const intensityFiles = project.rainfallFiles.filter((file) => file.kind !== "depth");

        if (!select.value && intensityFiles.length) select.value = (intensityFiles.find((file) => file.name === "intensity_in_per_hr.csv") ?? intensityFiles[0]).name;

        const depthSelect = this.field("depthFile");
        const previousDepth = depthSelect.value;
        depthSelect.replaceChildren(option("", "None – use the intensity table or enter P2"));

        for (const file of project.rainfallFiles) {

            depthSelect.append(option(file.name, file.name, file.name === previousDepth));

        }

        const depthFile = project.rainfallFiles.find((file) => file.kind === "depth");

        if (!depthSelect.value && depthFile) depthSelect.value = depthFile.name;

        this.updateRainfall();
        this.savedInputs = project.saved;
        this.query('[data-role="saved-hint"]').hidden = !project.saved;

    }

    updateRainfall() {

        const file = this.rainfallFiles.find((entry) => entry.name === this.field("rainfallFile").value);
        const status = this.query('[data-role="rainfall-status"]');
        const units = this.field("rainfallUnits");
        const confirmed = this.field("rainfallUnitsConfirmed");
        units.disabled = !file;
        confirmed.disabled = !file;

        if (!file) {

            status.textContent = "No table selected: enter the intensity override below.";
            confirmed.checked = false;

            return;

        }

        if (file.units) units.value = file.units;

        const detected = file.unitsDetected ? `Units detected from the file: ${file.units}.` : "Units are not stated in the file; choose them.";
        const coverage = file.returnPeriods.length ? ` Return periods ${file.returnPeriods.join(", ")} yr; durations ${file.durations[0]}–${file.durations.at(-1)} min.` : "";
        const point = file.latitude !== null && file.latitude !== undefined ? ` NOAA point ${file.latitude.toFixed(4)}, ${file.longitude.toFixed(4)}.` : "";
        status.textContent = file.error && !file.unitsRequired ? file.error : `${detected}${coverage}${point} Modified ${file.modified}.`;
        status.classList.toggle("culvert-error", Boolean(file.error && !file.unitsRequired));

    }

    landCoverOptions(selectedKey) {

        const select = document.createElement("select");
        select.name = "surface";
        select.title = "HEC-22 Table 3-1 surface type, or Custom";

        for (const entry of this.options.runoffCoefficients) {

            const range = entry.low !== null && entry.low !== undefined ? ` (${entry.low.toFixed(2)}–${entry.high.toFixed(2)})` : "";
            const flag = entry.placeholder ? " PLACEHOLDER" : "";
            select.append(option(entry.key, `${entry.label}${range}${flag}`, entry.key === selectedKey));

        }

        select.append(option("custom", "Custom surface", selectedKey === "custom"));

        return select;

    }

    addLandCoverRow({key = null, c = null, percent = "", label = "", source = null} = {}) {

        const entry = this.options.runoffCoefficients.find((candidate) => candidate.key === key);
        const row = document.createElement("tr");
        const surfaceCell = document.createElement("td");
        const surface = this.landCoverOptions(entry ? key : "custom");
        const customLabel = document.createElement("input");
        customLabel.name = "customLabel";
        customLabel.placeholder = "Surface description";
        customLabel.value = entry ? "" : label;
        customLabel.hidden = Boolean(entry);
        surfaceCell.append(surface, customLabel);
        const coefficientCell = document.createElement("td");
        const coefficient = document.createElement("input");
        coefficient.name = "c";
        coefficient.inputMode = "decimal";
        coefficient.className = "culvert-number";
        coefficient.value = c ?? entry?.typical ?? "";
        coefficient.title = "Runoff coefficient C, greater than 0 and at most 1";
        coefficientCell.append(coefficient);
        const percentCell = document.createElement("td");
        const share = document.createElement("input");
        share.name = "percent";
        share.inputMode = "decimal";
        share.className = "culvert-number";
        share.value = percent;
        share.title = "Percent of the drainage area; the rows must add to 100%";
        percentCell.append(share);
        const removeCell = document.createElement("td");
        const remove = document.createElement("button");
        remove.type = "button";
        remove.dataset.action = "remove-row";
        remove.textContent = "Remove";
        const trace = document.createElement("button");
        trace.type = "button";
        trace.dataset.action = "trace-surface";
        trace.textContent = "Use traced";
        trace.title = "Set this percent from the polygon outlined with Measure → Area";
        trace.hidden = Boolean(this.landCoverMap);
        removeCell.append(trace, " ", remove);
        row.dataset.source = source ?? (entry && Number(coefficient.value) === entry.typical ? entry.source : "Entered by user");
        row.append(surfaceCell, coefficientCell, percentCell, removeCell);
        this.query('[data-role="land-cover"]').append(row);

    }

    segmentDetails(row, segment) {

        const details = row.querySelector('[data-role="details"]');
        details.replaceChildren();
        const type = segment.type;

        if (type === "sheet") {

            const preset = document.createElement("select");
            preset.name = "sheetSurface";
            preset.title = "TR-55 Table 3-1 Manning's n for sheet flow";
            preset.append(option("", "Surface (sets n)…"));

            for (const entry of this.options.sheetRoughness) {

                preset.append(option(entry.n, `${entry.label} – n ${entry.n}`));

            }

            details.append(preset);

        }

        if (type === "sheet" || type === "channel") {

            const roughness = document.createElement("input");
            roughness.name = "n";
            roughness.inputMode = "decimal";
            roughness.className = "culvert-number";
            roughness.placeholder = "n";
            roughness.title = type === "sheet" ? "Manning's n for sheet flow (TR-55 Table 3-1)" : "Manning's n for the channel";
            roughness.value = segment.n ?? (type === "channel" ? 0.04 : "");
            details.append(this.labelled("n", roughness));

        }

        if (type === "shallow") {

            const surface = document.createElement("select");
            surface.name = "shallowSurface";
            surface.title = "TR-55 Figure 3-1 surface";
            surface.append(option("unpaved", "Unpaved", segment.surface !== "paved"), option("paved", "Paved", segment.surface === "paved"));
            details.append(surface);

        }

        if (type === "channel") {

            const radius = document.createElement("input");
            radius.name = "hydraulicRadius";
            radius.inputMode = "decimal";
            radius.className = "culvert-number";
            radius.dataset.quantity = "hydraulic_radius";
            radius.title = "Hydraulic radius R = flow area / wetted perimeter at bank-full flow";
            radius.value = segment.hydraulicRadius ?? "";
            details.append(this.labelled(`R (${unitLabel("hydraulic_radius", this.unitSystem)})`, radius));

        }

    }

    labelled(text, input) {

        const label = document.createElement("label");
        label.className = "culvert-compact";
        label.append(`${text} `, input);

        return label;

    }

    addSegment(segment = {type: "shallow"}) {

        const row = document.createElement("tr");
        row.innerHTML = `<td><select name="segmentType" title="Sheet flow (shallow depth over planes), shallow concentrated flow, or open channel flow"><option value="sheet">Sheet</option><option value="shallow">Shallow concentrated</option><option value="channel">Channel</option></select></td><td><input name="segmentLength" class="culvert-number" inputmode="decimal" data-quantity="length" title="Segment length along the flow path"></td><td><input name="segmentSlope" class="culvert-number" inputmode="decimal" title="Average slope as rise/run, e.g. 0.02"></td><td data-role="details"></td><td><button type="button" data-action="trace-segment" title="Set this length from the line drawn with Measure → Distance">Use traced</button> <button type="button" data-action="remove-row">Remove</button></td>`;
        row.querySelector('[name="segmentType"]').value = segment.type;
        row.querySelector('[name="segmentLength"]').value = segment.length ?? "";
        row.querySelector('[name="segmentSlope"]').value = segment.slope ?? "";
        this.segmentDetails(row, segment);
        this.query('[data-role="segments"]').append(row);

    }

    updateUnitLabels() {

        for (const element of this.querySelectorAll("[data-unit]")) {

            element.textContent = unitLabel(element.dataset.unit, this.unitSystem);

        }

        for (const label of this.querySelectorAll('[data-role="details"] label')) {

            const radius = label.querySelector('[name="hydraulicRadius"]');

            if (radius) label.firstChild.textContent = `R (${unitLabel("hydraulic_radius", this.unitSystem)}) `;

        }

    }

    setUnitSystem(system) {

        if (system === this.unitSystem) return;

        for (const input of this.querySelectorAll("[data-quantity]")) {

            const converted = convertValue(input.value, input.dataset.quantity, this.unitSystem, system);
            input.value = input.value === "" ? "" : roundForInput(converted);

        }

        this.unitSystem = system;
        this.updateCulvertChoices();
        this.updatePipeChoices();
        this.updateUnitLabels();
        this.showWatershed();

        if (this.result) this.calculate({quiet: true});

    }

    showWatershed() {

        const status = this.query('[data-role="watershed-status"]');
        const outlet = this.query('[data-role="outlet-status"]');
        const polygon = this.watershed.polygon;

        if (polygon) {

            const area = this.result?.watershed?.areaSource?.startsWith("Measured") ? `${format(this.result.watershed.area, 2)} ${this.result.units.area}` : "area computed on Calculate";
            status.textContent = `Watershed polygon: ${polygon.length} vertices in ${this.watershed.crs} · ${area}`;

        } else {

            status.textContent = "No watershed polygon captured.";

        }

        const noun = this.structure === "stormDrain" ? "Pipe" : "Culvert";
        const length = this.field("culvert-length").value;
        const slope = Number(this.field("culvert-slope").value);
        const barrel = this.culvertLine && length !== "" && Number.isFinite(slope) ? ` · length ${length} ${unitLabel("length", this.unitSystem)}, slope ${(slope * 100).toFixed(2)}% (see step 7)` : "";
        outlet.textContent = this.outlet ? `${noun} location: X ${format(this.outlet.x, 2)}, Y ${format(this.outlet.y, 2)} (${this.outlet.crs})${this.culvertLine ? " · outlet end of the placed line" : ""}${barrel}` : `No ${noun.toLowerCase()} location set.`;

    }

    useMeasured() {

        const state = this.ports.mapState();
        const measurement = state?.measurement;
        const usable = measurement?.type === "area" && measurement.points.length >= 3;

        if (!usable) return this.message("Use Measure → Area and click at least three boundary vertices first, then press Use measured area.", "warning");

        this.setWatershed(measurement.points, state.crs, state.crsUnits);
        this.message(`Captured a ${measurement.points.length}-vertex drainage area; it stays outlined on the map. You can press Esc to leave the Area tool.`);

    }

    /**
     * Use a traced or measured polygon as the drainage area. Land cover traced for a
     * previous drainage area no longer applies, so it is dropped from the map and report.
     */
    setWatershed(points, crs, crsUnits = null) {

        this.watershed = {polygon: points.map((point) => [point[0], point[1]]), crs, crsUnits};
        this.query('[name="areaSource"][value="measured"]').checked = true;
        this.field("area").disabled = true;
        this.ports.showWatershed(this.watershed.polygon, this.watershed.crs);

        if (this.landCoverMap) {

            this.landCoverMap = null;
            this.ports.showLandCover(null);
            this.showLandCoverMap();

        }

        this.markChanged();
        this.showWatershed();

    }

    /**
     * Drainage area for the land cover window, with its planar area in acres when the CRS units are known.
     */
    drainage() {

        if (!this.watershed.polygon || !this.watershed.crs) return null;

        const factor = {"metre": 1, "meter": 1, "foot": 0.3048, "US survey foot": 1200 / 3937}[this.watershed.crsUnits ?? this.ports.mapState()?.crsUnits];
        const acres = factor ? polygonArea(this.watershed.polygon) * factor * factor / 4046.8564224 : null;

        return {polygon: this.watershed.polygon, crs: this.watershed.crs, acres};

    }

    folder() {

        return this.field("folder").value.trim();

    }

    /**
     * Replace the land cover rows with the recognized and edited land cover.
     */
    applyLandCover({rows, hsg, polygons, crs, compositeC, compositeCN}) {

        if (!this.options) return this.message("Open the culvert workflow once so it can load the reference tables, then try again.", "warning");

        const table = this.query('[data-role="land-cover"]');
        table.replaceChildren();

        for (const row of rows) {

            this.addLandCoverRow({key: row.landCover, percent: row.percent});

        }

        this.field("hsg").value = hsg;
        this.landCoverMap = {polygons, crs, compositeC, compositeCN};
        this.showLandCoverMap();
        this.updateLandCoverTotal();
        this.markChanged();
        this.showStep(2);
        this.message(`Land cover from the imagery: ${rows.length} type${rows.length === 1 ? "" : "s"}, C = ${compositeC.toFixed(2)}${compositeCN === null ? "" : `, CN = ${compositeCN.toFixed(1)}`} (soil group ${hsg}).`);

    }

    showLandCoverMap() {

        const status = this.query('[data-role="land-cover-map"]');
        status.hidden = !this.landCoverMap;

        if (this.landCoverMap) status.textContent = `Land cover map: ${this.landCoverMap.polygons.length} polygons recognized from the imagery (shown on the map and in the report). Editing a row's percent here does not change the map.`;

        // Recognized land cover already measures every surface, so hand tracing is not offered.
        this.query('[data-role="trace-surface-hint"]').hidden = Boolean(this.landCoverMap);

        for (const button of this.querySelectorAll('[data-action="trace-surface"]')) {

            button.hidden = Boolean(this.landCoverMap);

        }

    }

    traceSurface(row) {

        const state = this.ports.mapState();
        const measurement = state?.measurement;
        const traced = measurement?.type === "area" && measurement.points.length >= 3;

        if (!this.watershed.polygon) return this.message("Capture the drainage area in step 2 first.", "warning");

        if (!traced) return this.message("Outline the surface with Measure → Area first, then press Use traced.", "warning");

        if (state.crs !== this.watershed.crs) return this.message("The map coordinate system changed since the drainage area was captured. Switch it back and trace again.", "warning");

        const percent = Math.abs(polygonArea(measurement.points)) / Math.abs(polygonArea(this.watershed.polygon)) * 100;

        if (percent > 100) return this.message("That outline is larger than the drainage area. Trace only the surface inside it.", "warning");

        row.querySelector('[name="percent"]').value = percent.toFixed(1);
        this.updateLandCoverTotal();
        this.markChanged();
        this.message(`Traced surface covers ${percent.toFixed(1)}% of the drainage area.`);

    }

    /**
     * Say whether the segments traced on the map reach the culvert inlet. Tc is measured to
     * the design point, so a path ending elsewhere gives the wrong Tc. Within 25 ft (7.6 m),
     * or 5% of the drainage area's size if larger, counts as reaching it.
     */
    updateFlowPathCheck() {

        const check = this.query('[data-role="flow-path-check"]');
        const target = this.culvertLine ? {point: this.culvertLine.inlet, crs: this.culvertLine.crs} : this.outlet ? {point: [this.outlet.x, this.outlet.y], crs: this.outlet.crs} : null;
        const traced = [...this.querySelectorAll('[data-role="segments"] tr')].map((row) => row.tracedPath).filter((path) => path && path.crs === target?.crs);
        check.classList.remove("culvert-warning");

        if (!target) {

            check.textContent = "No culvert placed yet. Place it in step 2 so the flow path has its end point.";

            return;

        }

        if (!traced.length) {

            check.textContent = "Trace the segments on the map to check that the flow path reaches the culvert inlet.";

            return;

        }

        const crsUnits = traced[0].crsUnits;
        const ends = traced.flatMap((path) => [path.points[0], path.points.at(-1)]);
        const nearest = Math.min(...ends.map((end) => measuredLength([end, target.point], crsUnits, "SI")));
        const metersPerUnit = measuredLength([[0, 0], [1, 0]], crsUnits, "SI");
        const size = this.watershed.polygon && this.watershed.crs === target.crs ? Math.sqrt(Math.abs(polygonArea(this.watershed.polygon))) * metersPerUnit : 0;
        const tolerance = Math.max(7.62, 0.05 * size);

        if (!Number.isFinite(nearest)) {

            check.textContent = "";

            return;

        }

        if (nearest <= tolerance) {

            check.textContent = "✓ The traced flow path reaches the culvert inlet.";

            return;

        }

        const distance = convertValue(nearest, "length", "SI", this.unitSystem);
        check.classList.add("culvert-warning");
        check.textContent = `None of the traced segments ends at the culvert inlet: the nearest end is ${format(distance, 0)} ${unitLabel("length", this.unitSystem)} away. The flow path must end at the inlet, or Tc is measured to the wrong point. Trace the last segment to the inlet, or move the culvert in step 2.`;

    }

    traceSegment(row) {

        const state = this.ports.mapState();
        const measurement = state?.measurement;
        const traced = measurement?.type === "distance" && measurement.points.length >= 2;

        if (!traced) return this.message("Draw the flow path with Measure → Distance first, then press Use traced.", "warning");

        const length = measuredLength(measurement.points, state.crsUnits, this.unitSystem);

        if (length === null) return this.message("Choose a projected map CRS in metres or feet to trace lengths.", "warning");

        row.querySelector('[name="segmentLength"]').value = length.toFixed(0);
        row.tracedPath = {points: measurement.points.map((point) => [point[0], point[1]]), crs: state.crs, crsUnits: state.crsUnits};
        this.updateFlowPathCheck();
        this.markChanged();
        this.message(`Traced segment length: ${length.toFixed(0)} ${unitLabel("length", this.unitSystem)}.`);
        const ends = [measurement.points[0], measurement.points.at(-1)].map((point) => [point[0], point[1]]);
        this.sampleElevations(ends, state.crs).then(([start, end]) => {

            const known = start !== null && end !== null && length > 0;

            if (!known) return;

            const slope = Math.abs(start - end) / length;
            row.querySelector('[name="segmentSlope"]').value = slope.toFixed(4);
            this.markChanged();
            this.message(`Traced segment: ${length.toFixed(0)} ${unitLabel("length", this.unitSystem)}, slope ${(slope * 100).toFixed(2)}% from LiDAR (${start.toFixed(1)} to ${end.toFixed(1)} ${unitLabel("length", this.unitSystem)}).`);

        });

    }

    /**
     * Use a culvert drawn inlet → outlet: the outlet becomes the culvert location and
     * the elevation fields fill in from the LiDAR.
     */
    async setCulvertLine(inlet, outlet, crs) {

        this.culvertLine = {inlet: [inlet[0], inlet[1]], outlet: [outlet[0], outlet[1]], crs};
        this.outlet = {x: outlet[0], y: outlet[1], crs};
        this.ports.showCulvert(this.culvertLine);
        this.updatePlacementButtons();
        this.markChanged();
        this.showWatershed();
        // Placing belongs to step 2; moving it from step 7 keeps the user there.
        this.showStep(this.step === CULVERT_STEP ? CULVERT_STEP : LOCATION_STEP);
        await this.fillElevations();
        this.updateFlowPathCheck();

    }

    async fillElevations() {

        if (!this.culvertLine) return this.message("Place the culvert on the map first: click its inlet, then its outlet.", "warning");

        const readout = this.query('[data-role="elevation-readout"]');
        const generation = ++this.elevationGeneration;
        readout.hidden = false;
        readout.textContent = "Reading elevation along the culvert (downloading the county LiDAR for this site if needed)…";
        this.message("Reading LiDAR elevation…");

        try {

            const inputs = this.inputs();
            const body = {folder: inputs.folder, inputs, ...this.culvertLine, unitSystem: this.unitSystem, download: true};
            const result = await this.ports.request("/api/culvert/elevation/culvert", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});

            if (generation !== this.elevationGeneration) return;

            this.field("culvert-length").value = Number(result.length.toFixed(1));
            this.field("culvert-slope").value = result.slope.toFixed(4);
            this.field("culvert-inletInvert").value = Number(result.inletInvert.toFixed(2));
            this.field("culvert-roadElevation").value = Number(result.roadElevation.toFixed(2));
            this.field("culvert-surveyed").checked = false;
            this.elevationSource = result.source;

            for (const name of ["culvert-inletInvert", "culvert-roadElevation", "culvert-length", "culvert-slope"]) {

                const field = this.field(name);
                field.classList.remove("culvert-filled");
                void field.offsetWidth;
                field.classList.add("culvert-filled");

            }

            this.field("culvert-inletInvert").scrollIntoView({block: "nearest"});
            const units = result.units;
            const crest = result.crestStation === null ? "" : ` at ${format(result.crestStation, 0)} ${units} from the inlet`;
            readout.replaceChildren();
            const summary = document.createElement("p");
            summary.textContent = `From LiDAR: ground ${format(result.inletInvert, 2)} ${units} at the inlet, ${format(result.outletInvert, 2)} ${units} at the outlet, road ${format(result.roadElevation, 2)} ${units}${crest}; length ${format(result.length, 1)} ${units}, slope ${(result.slope * 100).toFixed(2)}%. Source: ${result.source}. Not surveyed: check the inverts in the field.`;
            readout.append(summary);

            for (const text of result.warnings) {

                const warning = document.createElement("p");
                warning.className = "culvert-warning";
                warning.textContent = text;
                // A storm drain need not cross a road embankment.
                const roadOnly = text.startsWith("No raised road");

                if (roadOnly) warning.dataset.roadWarning = "";

                warning.hidden = roadOnly && this.structure === "stormDrain";
                readout.append(warning);

            }

            this.markChanged();
            this.showWatershed();
            this.message(result.downloaded ? `Downloaded the county LiDAR for this site (${result.downloaded}) and filled the culvert elevations (step 7).` : "Filled the culvert elevations from the LiDAR (step 7).", result.warnings.length ? "warning" : "");

        } catch (error) {

            if (generation !== this.elevationGeneration) return;

            readout.textContent = explainError(error);
            this.message(explainError(error), "error");

        }

    }

    /**
     * Ground elevations at map points from the project's DEM, in display units (null where none).
     */
    async sampleElevations(points, crs) {

        const body = {folder: this.folder(), points, crs, unitSystem: this.unitSystem};

        try {

            const result = await this.ports.request("/api/culvert/elevation/sample", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});

            return result.elevations;

        } catch {

            return points.map(() => null);

        }

    }

    /**
     * Suggest a culvert at the drainage area's lowest ground and show it on the map for the user to accept.
     */
    async suggestCulvert() {

        const box = this.query('[data-role="suggestion"]');

        if (!this.watershed.polygon) {

            box.hidden = false;
            box.textContent = "Trace the drainage area first (Drainage → Trace drainage area). The suggestion looks for its lowest ground.";

            return;

        }

        const generation = ++this.elevationGeneration;
        box.hidden = false;
        box.textContent = "Finding the lowest ground in the drainage area (downloading the county LiDAR if needed)…";
        this.message("Finding the lowest ground…");

        try {

            const inputs = this.inputs();
            const body = {folder: inputs.folder, inputs, unitSystem: this.unitSystem, download: true};
            const result = await this.ports.request("/api/culvert/elevation/suggest", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});

            if (generation !== this.elevationGeneration) return;

            this.suggestion = result;
            this.ports.showSuggestion(result);
            box.replaceChildren();
            const summary = document.createElement("p");
            summary.innerHTML = `<b>Suggested culvert:</b> the lowest ground in the drainage area is ${format(result.lowElevation, 2)} ${result.units} (red star on the map). The dashed line runs ${format(result.length, 0)} ${result.units} from there toward the lowest ground nearby.`;
            box.append(summary);

            for (const text of result.notes) {

                const note = document.createElement("p");
                note.className = "hint";
                note.textContent = text;
                box.append(note);

            }

            const actions = document.createElement("div");
            actions.className = "culvert-actions";
            actions.innerHTML = '<button type="button" class="culvert-primary" data-action="use-suggestion">Use suggested culvert</button><button type="button" data-action="place-culvert">Place it myself</button><button type="button" data-action="dismiss-suggestion">Dismiss</button>';
            box.append(actions);
            this.message(result.downloaded ? `Downloaded the county LiDAR for the drainage area (${result.downloaded}) and found its lowest ground.` : "Found the lowest ground in the drainage area.");

        } catch (error) {

            if (generation !== this.elevationGeneration) return;

            box.textContent = explainError(error);
            this.message(explainError(error), "error");

        }

    }

    /**
     * Forget the placed culvert and the LiDAR values filled from it.
     */
    clearPlacement() {

        this.dismissSuggestion();
        this.elevationGeneration++;
        this.culvertLine = null;
        this.outlet = null;
        this.elevationSource = "";
        this.ports.showCulvert(null);

        for (const name of ["culvert-inletInvert", "culvert-roadElevation", "culvert-length", "culvert-slope"]) {

            this.field(name).value = "";

        }

        this.query('[data-role="elevation-readout"]').hidden = true;
        this.updatePlacementButtons();
        this.updateFlowPathCheck();

    }

    dismissSuggestion() {

        this.suggestion = null;
        this.ports.showSuggestion(null);
        this.query('[data-role="suggestion"]').hidden = true;

    }

    async useSuggestion() {

        const suggestion = this.suggestion;

        if (!suggestion) return;

        this.dismissSuggestion();
        await this.setCulvertLine(suggestion.inlet, suggestion.outlet, suggestion.crs);

    }

    collectLandCover() {

        return [...this.querySelectorAll('[data-role="land-cover"] tr')].map((row) => {

            const key = row.querySelector('[name="surface"]').value;
            const entry = this.options.runoffCoefficients.find((candidate) => candidate.key === key);
            const label = entry ? entry.label : row.querySelector('[name="customLabel"]').value.trim() || "Custom surface";

            return {key, label, c: numberOrNull(row.querySelector('[name="c"]')), percent: numberOrNull(row.querySelector('[name="percent"]')), source: row.dataset.source};

        });

    }

    collectSegments() {

        return [...this.querySelectorAll('[data-role="segments"] tr')].map((row) => {

            const segment = {type: row.querySelector('[name="segmentType"]').value, length: numberOrNull(row.querySelector('[name="segmentLength"]')), slope: numberOrNull(row.querySelector('[name="segmentSlope"]'))};
            const roughness = row.querySelector('[name="n"]');
            const surface = row.querySelector('[name="shallowSurface"]');
            const radius = row.querySelector('[name="hydraulicRadius"]');

            if (roughness) segment.n = numberOrNull(roughness);

            if (surface) segment.surface = surface.value;

            if (radius) segment.hydraulicRadius = numberOrNull(radius);

            return segment;

        });

    }

    inputs() {

        const value = (name) => this.field(name).value.trim();
        const areaSource = this.query('[name="areaSource"]:checked').value;

        return {
            version: 1,
            project: {name: value("name"), title: value("title"), preparedBy: value("preparedBy"), date: value("date"), notes: this.field("notes").value.trim(), unitSystem: this.unitSystem, roadType: value("roadType")},
            folder: value("folder"),
            outlet: this.outlet,
            watershed: {source: areaSource, polygon: this.watershed.polygon, crs: this.watershed.crs, area: numberOrNull(this.field("area")), hsg: value("hsg") || null},
            landCover: this.collectLandCover(),
            landCoverMap: this.landCoverMap,
            culvert: this.collectCulvert(),
            structure: this.structure,
            stormDrain: {role: value("pipe-role"), material: value("pipe-material"), diameter: value("pipe-size") === "auto" ? null : Number(value("pipe-size")), slope: numberOrNull(this.field("culvert-slope")), length: numberOrNull(this.field("culvert-length"))},
            flowPath: {segments: this.collectSegments(), overrideMinutes: numberOrNull(this.field("tcOverride")), overrideReason: value("tcReason")},
            storm: {
                returnPeriod: Number(value("returnPeriod")),
                rainfallFile: value("rainfallFile"),
                rainfallUnits: value("rainfallFile") ? value("rainfallUnits") : null,
                depthFile: value("depthFile"),
                depthUnits: this.rainfallFiles.find((file) => file.name === value("depthFile"))?.units ?? null,
                returnPeriodReason: value("returnPeriodReason"),
                rainfallUnitsConfirmed: this.field("rainfallUnitsConfirmed").checked,
                p2Depth: numberOrNull(this.field("p2Depth")),
                intensityOverride: numberOrNull(this.field("intensityOverride")),
                intensityOverrideReason: value("intensityReason"),
            },
        };

    }

    loadInputs(inputs) {

        const project = inputs.project ?? {};
        this.unitSystem = project.unitSystem === "SI" ? "SI" : "US";
        this.query(`[name="unitSystem"][value="${this.unitSystem}"]`).checked = true;

        for (const name of ["name", "title", "preparedBy", "date", "notes", "roadType"]) {

            const legacyRoad = {local: "Local road", collector: "Collector", arterial: "Arterial"}[project[name]];
            const value = name === "roadType" && legacyRoad ? legacyRoad : project[name];

            if (value !== undefined) this.field(name).value = value;

        }

        this.outlet = inputs.outlet ?? null;
        this.culvertLine = inputs.culvert?.line ?? null;
        this.elevationSource = inputs.culvert?.elevationSource ?? "";
        this.ports.showCulvert(this.culvertLine);
        const watershed = inputs.watershed ?? {};
        this.watershed = {polygon: watershed.polygon ?? null, crs: watershed.crs ?? null, crsUnits: null};
        this.ports.showWatershed(this.watershed.polygon, this.watershed.crs);
        this.query(`[name="areaSource"][value="${watershed.source === "manual" ? "manual" : "measured"}"]`).checked = true;
        this.field("area").disabled = watershed.source !== "manual";
        this.field("area").value = watershed.area ?? "";
        this.field("hsg").value = watershed.hsg ?? "";
        this.landCoverMap = inputs.landCoverMap ?? null;
        this.ports.showLandCover(this.landCoverMap);
        this.showLandCoverMap();
        this.query('[data-role="land-cover"]').replaceChildren();

        for (const row of inputs.landCover ?? []) {

            this.addLandCoverRow({key: row.key, c: row.c, percent: row.percent ?? "", label: row.label, source: row.source});

        }

        this.query('[data-role="segments"]').replaceChildren();

        for (const segment of inputs.flowPath?.segments ?? []) {

            this.addSegment(segment);

        }

        this.field("tcOverride").value = inputs.flowPath?.overrideMinutes ?? "";
        this.field("tcReason").value = inputs.flowPath?.overrideReason ?? "";
        const storm = inputs.storm ?? {};
        this.field("returnPeriod").value = storm.returnPeriod ?? this.field("returnPeriod").value;
        this.field("rainfallFile").value = storm.rainfallFile ?? "";
        this.field("depthFile").value = storm.depthFile ?? "";
        this.field("returnPeriodReason").value = storm.returnPeriodReason ?? "";
        this.updateRainfall();

        if (storm.rainfallUnits) this.field("rainfallUnits").value = storm.rainfallUnits;

        this.field("rainfallUnitsConfirmed").checked = Boolean(storm.rainfallUnitsConfirmed);
        this.field("p2Depth").value = storm.p2Depth ?? "";
        this.field("intensityOverride").value = storm.intensityOverride ?? "";
        this.field("intensityReason").value = storm.intensityOverrideReason ?? "";
        this.loadCulvert(inputs.culvert);
        const structure = inputs.structure === "stormDrain" ? "stormDrain" : "culvert";
        this.query(`[name="structure"][value="${structure}"]`).checked = true;
        const pipe = inputs.stormDrain ?? {};

        if (pipe.role) this.field("pipe-role").value = pipe.role;

        if (pipe.material) this.field("pipe-material").value = pipe.material;

        this.updatePipeChoices();
        this.field("pipe-size").value = pipe.diameter ? String(pipe.diameter) : "auto";
        this.updateStructure();
        this.updateFlowPathCheck();
        this.updateUnitLabels();
        this.updateLandCoverTotal();
        this.markChanged();
        this.showWatershed();
        this.dirtyInputs = false;

    }

    updateLandCoverTotal() {

        const total = this.collectLandCover().reduce((sum, row) => sum + (typeof row.percent === "number" ? row.percent : 0), 0);
        const element = this.query('[data-role="land-cover-total"]');
        element.textContent = `Total ${format(total, 1)}%${Math.abs(total - 100) > 0.5 ? " – must equal 100%" : ""}`;
        element.classList.toggle("culvert-error", Math.abs(total - 100) > 0.5);

    }

    markChanged() {

        this.dirtyInputs = true;

        if (!this.result) return;

        this.stale = true;
        this.query('[data-role="stale"]').hidden = false;
        this.query('[data-role="culvert-stale"]').hidden = false;
        this.updateStepStates();

    }

    handleClick(event) {

        const stepButton = event.target.closest("[data-step]");

        if (stepButton) return this.showStep(Number(stepButton.dataset.step));

        const action = event.target.closest("[data-action]")?.dataset.action;

        if (!action) return;

        const actions = {
            close: () => this.close(),
            inspect: () => this.inspect(),
            "load-saved": () => { this.loadInputs(this.savedInputs); this.message("Saved inputs loaded."); },
            "use-measured": () => this.useMeasured(),
            "place-culvert": () => { this.dismissSuggestion(); this.dispatchEvent(new CustomEvent("place-culvert", {bubbles: true})); },
            "fill-elevations": () => this.fillElevations(),
            "suggest-culvert": () => this.suggestCulvert(),
            "use-suggestion": () => this.useSuggestion(),
            "dismiss-suggestion": () => this.dismissSuggestion(),
            "open-land-cover": () => this.dispatchEvent(new CustomEvent("open-land-cover", {bubbles: true})),
            "add-land-cover": () => { this.addLandCoverRow({key: this.options.runoffCoefficients[0]?.key, percent: 0}); this.updateLandCoverTotal(); this.markChanged(); },
            "add-segment": () => { this.addSegment({type: "channel"}); this.markChanged(); },
            "remove-row": () => { event.target.closest("tr").remove(); this.updateLandCoverTotal(); this.updateFlowPathCheck(); this.markChanged(); },
            "trace-surface": () => this.traceSurface(event.target.closest("tr")),
            "trace-segment": () => this.traceSegment(event.target.closest("tr")),
            noaa: () => this.getRainfall(),
            "size-culvert": () => this.sizeCulvert(),
            calculate: () => this.calculate(),
            report: () => this.generateReport(),
            back: () => this.showStep(this.step - 1),
            next: () => this.showStep(this.step + 1),
            save: () => this.save(),
            reset: () => this.resetStep(),
        };
        actions[action]?.();

    }

    handleChange(event) {

        const target = event.target;
        const name = target.name;

        if (name === "unitSystem") return this.setUnitSystem(target.value);

        if (name === "folder") return this.inspect();

        if (name === "roadType") {

            const road = this.options.roadTypes.find((entry) => entry.key === target.value);

            if (road) this.field("returnPeriod").value = road.returnPeriod;

        }

        if (name === "areaSource") this.field("area").disabled = target.value !== "manual";

        if (name === "rainfallFile" || name === "depthFile") {

            this.field("rainfallUnitsConfirmed").checked = false;
            this.updateRainfall();

        }

        if (name === "rainfallUnits") this.field("rainfallUnitsConfirmed").checked = false;

        if (name === "surface") {

            const row = target.closest("tr");
            const entry = this.options.runoffCoefficients.find((candidate) => candidate.key === target.value);
            row.querySelector('[name="customLabel"]').hidden = Boolean(entry);

            if (entry) row.querySelector('[name="c"]').value = entry.typical;

            row.dataset.source = entry ? entry.source : "Entered by user";

        }

        if (name === "culvert-material") this.updateCulvertChoices();

        if (name === "pipe-material") this.updatePipeChoices();

        if (name === "structure") this.updateStructure();

        if (name === "culvert-tailwaterMethod") this.updateTailwaterFields();

        if (name === "segmentType") this.segmentDetails(target.closest("tr"), {type: target.value});

        if (name === "sheetSurface" && target.value) target.closest("tr").querySelector('[name="n"]').value = target.value;

        this.markChanged();

    }

    handleInput(event) {

        const name = event.target.name;

        if (name === "c") event.target.closest("tr").dataset.source = "Entered by user";

        if (name === "percent" || name === "c") this.updateLandCoverTotal();

        const projectField = ["name", "title", "preparedBy", "date", "notes", "folder"].includes(name);

        if (projectField) {

            this.dirtyInputs = true;

            return;

        }

        this.markChanged();

    }

    handleKey(event) {

        const calculateShortcut = event.key === "Enter" && (event.ctrlKey || event.metaKey);

        if (calculateShortcut) {

            event.preventDefault();
            if (this.step === CULVERT_STEP) this.sizeCulvert(); else this.calculate();

        }

    }

    showStep(index) {

        const step = Math.max(0, Math.min(STEPS.length - 1, index));
        this.step = step;
        this.visited.add(step);

        for (const panel of this.querySelectorAll("[data-panel]")) {

            panel.hidden = Number(panel.dataset.panel) !== step;

        }

        this.query('[data-action="back"]').disabled = step === 0;
        this.query('[data-action="next"]').disabled = step === STEPS.length - 1;

        if (step === REPORT_STEP) this.renderReview();

        this.updateStepStates();

    }

    updateStepStates() {

        const warned = Boolean(this.result?.warnings.length);

        for (const button of this.querySelectorAll("[data-step]")) {

            const index = Number(button.dataset.step);
            const current = index === this.step;
            const complete = this.result && !this.stale ? index <= PEAK_STEP || (index === CULVERT_STEP && this.result.culvert?.passes === true) : this.visited.has(index) && index < this.step;
            const needsRecalculation = this.stale && index >= PEAK_STEP;
            const warning = warned && index === PEAK_STEP && !this.stale;
            const state = button.querySelector(".step-state");
            state.textContent = needsRecalculation ? "↻" : warning ? "⚠" : complete ? "✓" : "";
            button.title = needsRecalculation ? "Needs recalculation" : warning ? "Completed with warnings" : complete ? "Completed" : "";
            button.classList.toggle("is-current", current);
            button.classList.toggle("has-warning", warning);
            button.toggleAttribute("aria-current", current);

            if (current) button.setAttribute("aria-current", "step");

        }

    }

    resetStep() {

        const resets = {
            1: () => { this.watershed = {polygon: null, crs: null, crsUnits: null}; this.ports.showWatershed(null); this.clearPlacement(); this.field("area").value = ""; this.showWatershed(); },
            2: () => { this.query('[data-role="land-cover"]').replaceChildren(); this.addDefaultLandCover(); this.landCoverMap = null; this.ports.showLandCover(null); this.showLandCoverMap(); },
            3: () => { this.query('[data-role="segments"]').replaceChildren(); this.addSegment({type: "sheet", length: 100, slope: 0.02, n: 0.24}); this.field("tcOverride").value = ""; this.field("tcReason").value = ""; },
            4: () => { const road = this.options.roadTypes.find((entry) => entry.key === this.field("roadType").value); this.field("returnPeriod").value = road?.returnPeriod ?? 25; this.field("returnPeriodReason").value = ""; this.field("p2Depth").value = ""; this.field("intensityOverride").value = ""; this.field("intensityReason").value = ""; },
        };
        resets[CULVERT_STEP] = () => this.loadCulvert();
        const reset = resets[this.step];

        if (!reset || !this.options) return this.message("This step has nothing to reset.");

        reset();
        this.markChanged();
        this.message(`Step ${this.step + 1} returned to its defaults.`);

    }

    async calculate({quiet = false} = {}) {

        if (!this.options) return;

        const generation = ++this.generation;
        const button = this.query('[data-action="calculate"]');
        button.disabled = true;

        if (!quiet) this.message("Calculating peak flow…");

        try {

            const inputs = this.inputs();
            const result = await this.ports.request("/api/culvert/rational", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({folder: inputs.folder, inputs})});

            if (generation !== this.generation) return null;

            this.setResult(result);

            if (!quiet) this.message(`Q = ${result.peak.QText}${result.warnings.length ? ` · ${result.warnings.length} warning(s)` : ""}`, result.warnings.length ? "warning" : "");

            return result;

        } catch (error) {

            if (generation === this.generation) {

                this.showError(explainError(error));
                this.message(explainError(error), "error");

            }

            return null;

        } finally {

            button.disabled = false;

        }

    }

    async getRainfall() {

        const button = this.query('[data-action="noaa"]');
        const status = this.query('[data-role="noaa-status"]');
        button.disabled = true;
        status.textContent = "Asking NOAA…";
        status.classList.remove("culvert-error");

        try {

            const inputs = this.inputs();
            const site = await this.ports.request("/api/culvert/rainfall", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({folder: inputs.folder, inputs})});
            await this.inspect();
            const [intensity, depth] = site.files;
            this.field("rainfallFile").value = intensity;
            this.field("depthFile").value = depth;
            this.updateRainfall();
            // NOAA states the units in the file and the server has checked them.
            this.field("rainfallUnitsConfirmed").checked = true;
            this.field("p2Depth").value = "";
            this.markChanged();
            status.textContent = `NOAA Atlas 14 loaded for ${site.latitude.toFixed(4)}, ${site.longitude.toFixed(4)}.`;

        } catch (error) {

            status.textContent = explainError(error);
            status.classList.add("culvert-error");

        } finally {

            button.disabled = false;

        }

    }

    async sizeCulvert() {

        const container = this.query('[data-role="culvert-result"]');
        const result = await this.calculate();

        if (!result) {

            container.textContent = "The peak flow could not be calculated. See the message below.";

            return;

        }

        if (result.structure === "stormDrain") {

            const pipe = result.stormDrain;

            if (!pipe) return this.message("Enter the pipe slope.", "warning");

            if (pipe.error) return this.message(pipe.error, "error");

            return this.message(`${pipe.selected.label}: ${pipe.selected.passes ? "PASS" : "FAIL"} (required ${pipe.requiredDiameterText} flowing full)`, pipe.selected.passes ? "" : "warning");

        }

        const culvert = result.culvert;

        if (!culvert) return this.message("Enter the culvert length, slope, inlet invert and road elevation.", "warning");

        if (culvert.error) return this.message(culvert.error, "error");

        this.message(culvert.selected ? `${culvert.label}: ${culvert.passes ? "PASS" : "FAIL"}` : "No listed size passes.", culvert.passes ? "" : "warning");

    }

    renderStormDrain(container, result) {

        const pipe = result.stormDrain;
        const units = result.units;
        container.replaceChildren();
        const answer = document.createElement("p");

        if (!pipe || pipe.error) {

            answer.className = pipe ? "culvert-error-box" : "";
            answer.textContent = pipe ? pipe.error : "Storm drain not sized yet. Complete step 7.";
            container.append(answer);

            return;

        }

        answer.className = "culvert-answer";
        answer.textContent = `${pipe.automatic ? "Recommended" : "Selected"} storm drain: ${pipe.selected.label} – ${pipe.selected.passes ? "PASS" : "FAIL"}`;
        container.append(answer);
        const summary = document.createElement("p");
        summary.className = "culvert-readout";
        summary.textContent = `Required diameter flowing full: ${pipe.requiredDiameterText} (Manning, n = ${pipe.n.toFixed(3)}, S = ${pipe.slope.toFixed(4)}). Full-flow capacity ${format(pipe.capacity)} ${units.flow} for Q = ${format(pipe.designFlow)} ${units.flow}; full-flow velocity ${format(pipe.fullVelocity, 1)} ${units.velocity}.`;
        container.append(summary);
        const table = document.createElement("table");
        table.className = "culvert-table culvert-candidates";
        const heading = table.createTHead().insertRow();

        for (const label of ["Diameter", `Full capacity (${units.flow})`, `Full velocity (${units.velocity})`, "Depth at Q (y/D)", `Velocity at Q (${units.velocity})`, "Result"]) {

            const cell = document.createElement("th");
            cell.textContent = label;
            heading.append(cell);

        }

        const body = table.createTBody();

        for (const row of pipe.rows) {

            const line = body.insertRow();
            line.classList.toggle("is-selected", row.diameterIn === pipe.selected.diameterIn);
            const depth = row.depthRatio === null ? "over capacity" : row.depthRatio.toFixed(2);
            const velocity = row.designVelocity === null ? "—" : format(row.designVelocity, 1);

            for (const value of [row.label, format(row.capacity), format(row.fullVelocity, 1), depth, velocity, row.passes ? "Pass" : `Fail: ${row.reasons.join("; ")}`]) {

                line.insertCell().textContent = value;

            }

        }

        container.append(table);

        for (const check of pipe.checks) {

            const note = document.createElement("p");
            note.className = "culvert-readout";
            note.textContent = check.Q === null ? `${check.returnPeriod}-year check storm: not evaluated.` : `${check.returnPeriod}-year check storm: ${format(check.Q, 2)} ${units.flow} – ${check.status}.`;
            container.append(note);

        }

        const onStep = container.dataset.role === "culvert-result";

        for (const warning of onStep ? pipe.warnings : []) {

            const item = document.createElement("p");
            item.className = "culvert-warning";
            item.textContent = `⚠ ${warning}`;
            container.append(item);

        }

    }

    renderCulvert(container, result) {

        if (result.structure === "stormDrain") return this.renderStormDrain(container, result);

        const culvert = result.culvert;
        container.replaceChildren();

        if (!culvert) {

            container.textContent = "Culvert not sized yet. Complete step 7.";

            return;

        }

        const answer = document.createElement("p");

        if (culvert.error) {

            answer.className = "culvert-error-box";
            answer.textContent = culvert.error;
            container.append(answer);

            return;

        }

        const units = result.units;
        answer.className = "culvert-answer";
        answer.textContent = culvert.selected ? `${culvert.automatic ? "Recommended" : "Selected"} culvert: ${culvert.label} – ${culvert.passes ? "PASS" : "FAIL"}` : "No listed size passes";
        container.append(answer);
        const table = document.createElement("table");
        table.className = "culvert-table culvert-candidates";
        const heading = table.createTHead().insertRow();

        for (const label of ["Size", `Inlet HW (${units.length})`, `Outlet HW (${units.length})`, "Control", "HW/D", `HW elev. (${units.length})`, `Freeboard (${units.length})`, `Velocity (${units.velocity})`, "Result"]) {

            const cell = document.createElement("th");
            cell.textContent = label;
            heading.append(cell);

        }

        const body = table.createTBody();

        for (const row of culvert.candidates) {

            const line = body.insertRow();
            line.classList.toggle("is-selected", row.key === culvert.selected?.key);
            const verdict = row.passes ? "Pass" : `Fail: ${row.reasons.join("; ")}`;

            for (const value of [row.label, format(row.inletHw), format(row.outletHw), row.control, format(row.hwOverD), format(row.hwElevation), format(row.freeboard), format(row.velocity, 1), verdict]) {

                line.insertCell().textContent = value;

            }

        }

        container.append(table);

        for (const check of culvert.checks) {

            const note = document.createElement("p");
            note.className = "culvert-readout";
            note.textContent = check.Q === null ? `${check.returnPeriod}-year check storm: not evaluated.` : `${check.returnPeriod}-year check storm: ${format(check.Q, 1)} ${units.flow}, headwater elevation ${format(check.hwElevation)} ${units.length}, ${check.belowRoad ? "stays below the road" : "OVERTOPS the road"}.`;
            container.append(note);

        }

        // The report review lists every warning once, under the peak flow.
        const onCulvertStep = container.dataset.role === "culvert-result";

        for (const warning of onCulvertStep ? culvert.warnings : []) {

            const item = document.createElement("p");
            item.className = "culvert-warning";
            item.textContent = `⚠ ${warning}`;
            container.append(item);

        }

    }

    setResult(result) {

        this.result = result;
        this.stale = false;
        this.query('[data-role="stale"]').hidden = true;
        this.query('[data-role="culvert-stale"]').hidden = true;
        this.renderResult(this.query('[data-role="result"]'), result);
        this.renderCulvert(this.query('[data-role="culvert-result"]'), result);
        this.showWatershed();
        this.updateStepStates();

        if (this.step === REPORT_STEP) this.renderReview();

    }

    showError(text) {

        const container = this.query('[data-role="result"]');
        const error = document.createElement("p");
        error.className = "culvert-error-box";
        error.textContent = text;
        container.replaceChildren(error);

        if (this.result) this.stale = true;

        this.updateStepStates();

    }

    renderResult(container, result) {

        const units = result.units;
        const rows = [
            ["Drainage area, A", `${format(result.watershed.area, 2)} ${units.area}`, result.watershed.areaSource],
            ["Composite runoff coefficient, C", format(result.landCover.C, 2), "Σ(Cj·Aj) / ΣA"],
            ["Composite curve number, CN", result.landCover.CN === null ? "—" : format(result.landCover.CN, 1), result.landCover.CN === null ? result.landCover.cnMissing.join(" ") : `Σ(CNj·Aj) / ΣA, soil group ${result.landCover.hsg} (TR-55)`],
            ["Frequency factor, Cf", format(result.peak.Cf, 2), `${result.storm.returnPeriod}-year storm, ${result.frequencySource}`],
            ["Cf × C", format(result.peak.CCf, 3), result.peak.capped ? "Limited to 1.0" : ""],
            ["Time of concentration, Tc", `${format(result.tc.used, 1)} min`, result.tc.overridden ? `Override: ${result.tc.overrideReason}` : result.tc.minimumApplied ? `Computed ${format(result.tc.computed, 1)} min; 5-min minimum applied` : "TR-55 segmental method"],
            ["Rainfall intensity, i", `${format(result.storm.intensity, 2)} ${units.intensity}`, result.storm.source],
        ];
        const table = document.createElement("table");
        table.className = "culvert-table culvert-summary";

        for (const [label, value, note] of rows) {

            const row = table.insertRow();
            row.insertCell().textContent = label;
            row.insertCell().textContent = value;
            row.insertCell().textContent = note;

        }

        const equation = document.createElement("p");
        equation.className = "culvert-equation";
        equation.textContent = `${result.peak.equation}\n${result.peak.substitution}`;
        const answer = document.createElement("p");
        answer.className = "culvert-answer";
        answer.textContent = `Design peak flow Q = ${result.peak.QText}`;
        const children = [table, equation, answer];

        if (result.tc.segments.length) {

            const segments = document.createElement("p");
            segments.className = "hint";
            segments.textContent = "Tc segments: " + result.tc.segments.map((segment) => `${segment.kind} ${format(segment.length, 0)} ${units.length} → ${format(segment.minutes, 2)} min`).join(" · ");
            children.push(segments);

        }

        for (const warning of result.warnings) {

            const item = document.createElement("p");
            item.className = "culvert-warning";
            item.textContent = `⚠ ${warning}`;
            children.push(item);

        }

        container.replaceChildren(...children);

    }

    renderReview() {

        const container = this.query('[data-role="review"]');

        if (!this.result) {

            container.textContent = "Calculate the peak flow in step 6 before generating the report.";

            return;

        }

        const peak = document.createElement("div");
        const culvert = document.createElement("div");
        this.renderResult(peak, this.result);
        this.renderCulvert(culvert, this.result);
        container.replaceChildren(culvert, peak);

        if (this.stale) container.prepend(Object.assign(document.createElement("p"), {className: "culvert-stale", textContent: "Inputs changed since the last calculation; the report will use the current inputs."}));

    }

    async save() {

        const inputs = this.inputs();

        try {

            const result = await this.ports.request("/api/culvert/project", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({folder: inputs.folder, inputs})});
            this.dirtyInputs = false;
            this.savedInputs = inputs;
            this.message(`Project saved: ${result.saved}`);

        } catch (error) {

            this.message(explainError(error), "error");

        }

    }

    async generateReport() {

        const button = this.query('[data-action="report"]');
        const status = this.query('[data-role="report-status"]');
        const links = this.query('[data-role="report-links"]');
        const generation = ++this.generation;
        button.disabled = true;
        links.hidden = true;
        status.textContent = "Generating report…";
        status.classList.remove("culvert-error");

        try {

            const inputs = this.inputs();
            const capture = this.ports.captureMap();
            const body = JSON.stringify({folder: inputs.folder, inputs, map: capture});
            const response = await this.ports.request("/api/culvert/report", {method: "POST", headers: {"Content-Type": "application/json"}, body});

            if (generation !== this.generation) return;

            this.setResult(response.design);
            const pdf = response.files.find((file) => file.kind === "pdf");
            status.textContent = `Report saved: ${pdf.path}`;
            links.replaceChildren();

            for (const file of response.files) {

                const query = new URLSearchParams({folder: inputs.folder, name: file.name});
                const link = document.createElement("a");
                link.href = `/api/culvert/output?${query}`;
                link.target = "_blank";
                link.rel = "noopener";
                link.className = file.kind === "pdf" ? "culvert-link culvert-primary" : "culvert-link";
                link.textContent = file.kind === "pdf" ? "Open PDF" : `Download ${file.name}`;
                link.title = file.path;

                if (file.kind !== "pdf") link.href += "&download=1";

                links.append(link);

            }

            links.hidden = false;
            this.message("Report generated.");

        } catch (error) {

            if (generation === this.generation) {

                status.textContent = explainError(error);
                status.classList.add("culvert-error");

            }

        } finally {

            button.disabled = false;

        }

    }

}

customElements.define("culvert-panel", CulvertPanel);
