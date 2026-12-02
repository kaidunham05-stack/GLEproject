/**
 * Autonomous culvert workflow window: project, drainage area, land cover, Tc,
 * design storm, Rational Method peak flow and the PDF report.
 *
 * The element owns its markup, drafts and listeners. Calculations happen on the
 * server; configure the element with `request`, `mapState` and `captureMap` ports.
 */
import {makeDraggable} from "./draggable-window.js";
import {convertValue, roundForInput, unitLabel} from "./culvert-units.js";
import {explainError} from "./culvert-messages.js";

const STEPS = ["Project", "Drainage area", "Land cover", "Time of concentration", "Design storm", "Peak flow", "Report"];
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
        this.ports = {request: null, mapState: () => null, captureMap: () => null, showWatershed: () => {}};
        this.options = null;
        this.unitSystem = "US";
        this.watershed = {polygon: null, crs: null, crsUnits: null};
        this.outlet = null;
        this.rainfallFiles = [];
        this.savedInputs = null;
        this.result = null;
        this.stale = false;
        this.step = 0;
        this.visited = new Set([0]);
        this.generation = 0;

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
        <h2 id="${this.idPrefix}-heading">Culvert design · Rational Method</h2>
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
                <h3>2 · Drainage area and culvert location</h3>
                <p class="hint">Draw the watershed with <b>Measure → Area</b> (click the boundary vertices), then press <b>Use measured area</b> before pressing Esc. Use a projected CRS in metres or feet.</p>
                <div class="culvert-actions">
                    <button type="button" data-action="use-measured">Use measured area</button>
                    <button type="button" data-action="use-point">Use last clicked point as culvert</button>
                </div>
                <p data-role="watershed-status" class="culvert-readout">No watershed polygon captured.</p>
                <p data-role="outlet-status" class="culvert-readout">No culvert location set.</p>
                <fieldset class="culvert-choice">
                    <legend>Drainage area source</legend>
                    <label><input type="radio" name="areaSource" value="measured" checked> Measured polygon</label>
                    <label><input type="radio" name="areaSource" value="manual"> Enter area</label>
                </fieldset>
                <label>Drainage area (<span data-unit="area"></span>) <input name="area" inputmode="decimal" data-quantity="area" title="Total contributing drainage area. Rational Method is recommended below about 200 ac (80 ha)." disabled></label>
            </section>
            <section data-panel="2" hidden>
                <h3>3 · Land cover and runoff coefficient</h3>
                <p class="hint">Percent of the drainage area for each surface. Defaults are midpoints of the HEC-22 Table 3-1 ranges; edit C to suit the site.</p>
                <table class="culvert-table"><thead><tr><th>Surface</th><th title="Runoff coefficient (0–1)">C</th><th>% of area</th><th></th></tr></thead><tbody data-role="land-cover"></tbody></table>
                <div class="culvert-actions"><button type="button" data-action="add-land-cover">Add surface</button><span data-role="land-cover-total" class="culvert-readout"></span></div>
            </section>
            <section data-panel="3" hidden>
                <h3>4 · Time of concentration (NRCS TR-55)</h3>
                <p class="hint">List flow-path segments from the top of the watershed to the culvert. Sheet flow ≤ 100 ft (30 m), then shallow concentrated, then channel flow.</p>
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
                <h3>7 · Review and generate report</h3>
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

        const noRows = !this.query('[data-role="land-cover"] tr');

        if (noRows && coefficients.length) this.addDefaultLandCover();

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
        removeCell.append(remove);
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
        row.innerHTML = `<td><select name="segmentType" title="Sheet flow (shallow depth over planes), shallow concentrated flow, or open channel flow"><option value="sheet">Sheet</option><option value="shallow">Shallow concentrated</option><option value="channel">Channel</option></select></td><td><input name="segmentLength" class="culvert-number" inputmode="decimal" data-quantity="length" title="Segment length along the flow path"></td><td><input name="segmentSlope" class="culvert-number" inputmode="decimal" title="Average slope as rise/run, e.g. 0.02"></td><td data-role="details"></td><td><button type="button" data-action="remove-row">Remove</button></td>`;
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

        outlet.textContent = this.outlet ? `Culvert location: X ${format(this.outlet.x, 2)}, Y ${format(this.outlet.y, 2)} (${this.outlet.crs})` : "No culvert location set.";

    }

    useMeasured() {

        const state = this.ports.mapState();
        const measurement = state?.measurement;
        const usable = measurement?.type === "area" && measurement.points.length >= 3;

        if (!usable) return this.message("Use Measure → Area and click at least three boundary vertices first, then press Use measured area.", "warning");

        this.watershed = {polygon: measurement.points.map((point) => [point[0], point[1]]), crs: state.crs, crsUnits: state.crsUnits};
        this.query('[name="areaSource"][value="measured"]').checked = true;
        this.field("area").disabled = true;
        this.ports.showWatershed(this.watershed.polygon, this.watershed.crs);
        this.markChanged();
        this.showWatershed();
        this.message(`Captured a ${measurement.points.length}-vertex drainage area; it stays outlined on the map. You can press Esc to leave the Area tool.`);

    }

    usePoint() {

        const state = this.ports.mapState();

        if (!state?.lastPoint) return this.message("Click the proposed crossing on the map first (a plain left-click), then press this button.", "warning");

        this.outlet = {x: state.lastPoint[0], y: state.lastPoint[1], crs: state.crs};
        this.markChanged();
        this.showWatershed();
        this.message("Culvert location set from the last clicked point.");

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
            watershed: {source: areaSource, polygon: this.watershed.polygon, crs: this.watershed.crs, area: numberOrNull(this.field("area"))},
            landCover: this.collectLandCover(),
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
        const watershed = inputs.watershed ?? {};
        this.watershed = {polygon: watershed.polygon ?? null, crs: watershed.crs ?? null, crsUnits: null};
        this.ports.showWatershed(this.watershed.polygon, this.watershed.crs);
        this.query(`[name="areaSource"][value="${watershed.source === "manual" ? "manual" : "measured"}"]`).checked = true;
        this.field("area").disabled = watershed.source !== "manual";
        this.field("area").value = watershed.area ?? "";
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
            "use-point": () => this.usePoint(),
            "add-land-cover": () => { this.addLandCoverRow({key: this.options.runoffCoefficients[0]?.key, percent: 0}); this.updateLandCoverTotal(); this.markChanged(); },
            "add-segment": () => { this.addSegment({type: "channel"}); this.markChanged(); },
            "remove-row": () => { event.target.closest("tr").remove(); this.updateLandCoverTotal(); this.markChanged(); },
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
            this.calculate();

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

        if (step === 6) this.renderReview();

        this.updateStepStates();

    }

    updateStepStates() {

        const warned = Boolean(this.result?.warnings.length);

        for (const button of this.querySelectorAll("[data-step]")) {

            const index = Number(button.dataset.step);
            const current = index === this.step;
            const complete = this.result && !this.stale ? index <= 5 : this.visited.has(index) && index < this.step;
            const needsRecalculation = this.stale && index >= 5;
            const warning = warned && index === 5 && !this.stale;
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
            1: () => { this.watershed = {polygon: null, crs: null, crsUnits: null}; this.ports.showWatershed(null); this.outlet = null; this.field("area").value = ""; this.showWatershed(); },
            2: () => { this.query('[data-role="land-cover"]').replaceChildren(); this.addDefaultLandCover(); },
            3: () => { this.query('[data-role="segments"]').replaceChildren(); this.addSegment({type: "sheet", length: 100, slope: 0.02, n: 0.24}); this.field("tcOverride").value = ""; this.field("tcReason").value = ""; },
            4: () => { const road = this.options.roadTypes.find((entry) => entry.key === this.field("roadType").value); this.field("returnPeriod").value = road?.returnPeriod ?? 25; this.field("returnPeriodReason").value = ""; this.field("p2Depth").value = ""; this.field("intensityOverride").value = ""; this.field("intensityReason").value = ""; },
        };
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

    setResult(result) {

        this.result = result;
        this.stale = false;
        this.query('[data-role="stale"]').hidden = true;
        this.renderResult(this.query('[data-role="result"]'), result);
        this.showWatershed();
        this.updateStepStates();

        if (this.step === 6) this.renderReview();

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

        this.renderResult(container, this.result);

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
