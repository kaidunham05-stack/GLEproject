/**
 * Non-modal Land cover window: recognize land cover inside the traced drainage area,
 * fix it by drawing polygons or clicking patches, and send the composite C and CN
 * to the culvert workflow.
 *
 * The server owns the land cover grid and every calculation; this element keeps the
 * encoded grid it was given and sends it back with each edit. Configure it with the
 * ports `request`, `folder`, `drainage`, `showLandCover`, `startTool`, `stopTool`,
 * `traceDrainage` and `useInWorkflow`.
 */
import {makeDraggable} from "./draggable-window.js";
import {explainError} from "./culvert-messages.js";
import {acres, workflowPercentages} from "./land-cover-rows.js";

const SOIL_GROUPS = [["A", "A – sand, loamy sand (low runoff)"], ["B", "B – silt loam, loam"], ["C", "C – sandy clay loam"], ["D", "D – clay (high runoff)"]];
let instanceCount = 0;

function escapeHtml(value) {

    return String(value).replace(/[&<>"']/g, (character) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[character]);

}

export class LandCoverPanel extends HTMLElement {

    constructor() {

        super();
        this.ports = {request: null, folder: () => "", drainage: () => null, showLandCover: () => {}, startTool: () => {}, stopTool: () => {}, traceDrainage: () => {}, useInWorkflow: () => {}};
        this.landCovers = [];
        this.state = null;
        this.result = null;
        this.drainageKey = null;
        this.picking = false;
        this.busy = false;
        this.generation = 0;

    }

    connectedCallback() {

        if (this.listeners) return;

        instanceCount += 1;
        this.idPrefix = `land-cover-${instanceCount}`;
        this.listeners = new AbortController();
        this.render();
        const signal = this.listeners.signal;
        makeDraggable(this.dialog, signal);
        this.addEventListener("click", (event) => this.handleClick(event), {signal});
        this.addEventListener("change", (event) => this.handleChange(event), {signal});
        this.dialog.addEventListener("keydown", (event) => {

            if (event.key === "Escape" && this.picking) {

                event.preventDefault();
                this.setPicking(false);

            }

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

    render() {

        const soilOptions = SOIL_GROUPS.map(([value, label]) => `<option value="${value}"${value === "B" ? " selected" : ""}>${label}</option>`).join("");
        this.innerHTML = `
<dialog class="land-cover-dialog" aria-labelledby="${this.idPrefix}-heading">
    <div class="culvert-heading">
        <h2 id="${this.idPrefix}-heading">Land cover</h2>
        <button type="button" class="icon-button" data-action="close" aria-label="Close land cover" title="Close (the land cover is kept)"><svg class="icon"><use href="#icon-remove"/></svg></button>
    </div>
    <div class="culvert-content land-cover-content">
        <p data-role="drainage" class="culvert-readout"></p>
        <div class="culvert-actions">
            <button type="button" data-action="trace" title="Drainage → Trace drainage area (Alt+Shift+W)">Trace drainage area</button>
            <label class="culvert-compact">Soil group <select name="hsg" title="Hydrologic soil group of the drainage area. No soils data is loaded, so one group is used for the whole area.">${soilOptions}</select></label>
        </div>
        <div class="culvert-actions">
            <button type="button" class="culvert-primary" data-action="recognize" title="Classify the aerial imagery inside the drainage area into pavement, grass, trees, bare ground and water">Recognize land cover</button>
            <label class="culvert-compact"><input type="checkbox" name="showOnMap" checked> Show on map</label>
        </div>
        <fieldset class="culvert-choice land-cover-palette">
            <legend>Fix the land cover</legend>
            <label class="culvert-compact land-cover-pick"><span class="land-cover-swatch" data-role="palette-swatch"></span><select name="palette" title="Land cover to draw or assign"></select></label>
            <button type="button" data-action="paint" title="Outline an area on the map; it becomes this land cover. Enter or click the first vertex to close; Esc to stop.">Draw polygon</button>
            <button type="button" data-action="pick" aria-pressed="false" title="Click a colored patch on the map to change it to this land cover. Esc to stop.">Click patches</button>
        </fieldset>
        <table class="culvert-table land-cover-table">
            <thead><tr><th></th><th>Land cover</th><th>Area (ac)</th><th>%</th><th>C</th><th data-role="cn-heading">CN</th></tr></thead>
            <tbody data-role="rows"><tr><td colspan="6" class="culvert-readout">Trace the drainage area, then press Recognize land cover.</td></tr></tbody>
            <tfoot data-role="composite"></tfoot>
        </table>
        <div data-role="notes"></div>
    </div>
    <div class="culvert-footer">
        <button type="button" class="culvert-primary" data-action="use" disabled title="Fill step 3 of the culvert workflow with these land covers, percentages and soil group">Use in culvert workflow</button>
        <p data-role="message" class="culvert-message" role="status"></p>
    </div>
</dialog>`;
        this.dialog = this.query("dialog");

    }

    async open() {

        if (!this.dialog.open) this.dialog.show();

        this.dialog.focus();
        this.showDrainage();

        if (!this.landCovers.length) await this.loadLandCovers();

    }

    close() {

        this.setPicking(false);
        this.dialog.close();

    }

    get isOpen() {

        return Boolean(this.dialog?.open);

    }

    minimize() {

        if (this.dialog.open) this.close();

    }

    message(text, kind = "") {

        const element = this.query('[data-role="message"]');
        element.textContent = text;
        element.dataset.kind = kind;

    }

    async loadLandCovers() {

        try {

            const project = await this.ports.request(`/api/culvert/project?${new URLSearchParams({folder: this.ports.folder()})}`);
            const reference = project.reference ?? {};
            const coefficients = reference.runoffCoefficients ?? [];
            const curves = new Set((reference.curveNumbers ?? []).map((entry) => entry.land_cover));
            this.landCovers = coefficients.map((entry) => ({name: entry.land_cover, hasCN: curves.has(entry.land_cover)}));
            this.fillPalette();

            if (project.referenceError) this.message(project.referenceError, "error");

        } catch (error) {

            this.message(explainError(error), "error");

        }

    }

    fillPalette() {

        const palette = this.query('[name="palette"]');
        const previous = palette.value;
        palette.replaceChildren();

        for (const entry of this.landCovers) {

            const item = document.createElement("option");
            item.value = entry.name;
            item.textContent = entry.hasCN ? entry.name : `${entry.name} (no CN)`;
            item.selected = entry.name === previous;
            palette.append(item);

        }

        this.updateSwatch();

    }

    colorFor(name) {

        return this.result?.polygons.find((polygon) => polygon.landCover === name)?.color ?? this.result?.summary.rows.find((row) => row.landCover === name)?.color ?? null;

    }

    updateSwatch() {

        const swatch = this.query('[data-role="palette-swatch"]');
        const color = this.colorFor(this.query('[name="palette"]').value);
        swatch.style.background = color ?? "transparent";
        swatch.hidden = !color;

    }

    drainageSignature(drainage) {

        return drainage ? JSON.stringify([drainage.crs, drainage.polygon]) : null;

    }

    /**
     * Show the drainage area status; a new drainage area discards land cover traced for the old one.
     */
    showDrainage() {

        const drainage = this.ports.drainage();
        const status = this.query('[data-role="drainage"]');
        const signature = this.drainageSignature(drainage);

        if (signature !== this.drainageKey && this.state) {

            this.state = null;
            this.result = null;
            this.renderResult();
            this.ports.showLandCover(null);
            this.message("The drainage area changed. Press Recognize land cover again.", "warning");

        }

        this.drainageKey = signature;
        status.textContent = drainage ? `Drainage area: ${drainage.polygon.length} vertices in ${drainage.crs}${drainage.acres ? ` · ${drainage.acres.toFixed(2)} ac` : ""}` : "No drainage area yet. Use Trace drainage area (Alt+Shift+W) and click around the area that drains to the culvert.";
        this.query('[data-action="recognize"]').disabled = !drainage || this.busy;

    }

    soilGroup() {

        return this.query('[name="hsg"]').value;

    }

    async send(action, extra = {}) {

        const drainage = this.ports.drainage();

        if (!drainage) return this.message("Trace the drainage area first.", "warning");

        if (action !== "recognize" && !this.state) return this.message("Press Recognize land cover first.", "warning");

        if (this.busy) return this.message("Still working on the last change…", "warning");

        const generation = ++this.generation;
        this.setBusy(true);
        this.message(action === "recognize" ? "Reading the imagery and recognizing land cover…" : "Updating land cover…");

        try {

            const body = {action, folder: this.ports.folder(), drainage: {polygon: drainage.polygon, crs: drainage.crs}, hsg: this.soilGroup(), state: this.state, ...extra};
            const result = await this.ports.request("/api/culvert/landcover", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});

            if (generation !== this.generation) return;

            this.state = result.state;
            this.result = {...result, crs: drainage.crs};
            this.renderResult();
            this.ports.showLandCover({polygons: result.polygons, crs: drainage.crs, visible: this.query('[name="showOnMap"]').checked});
            const warnings = [...result.warnings, ...result.summary.missing];
            this.message([...result.messages, ...warnings].join(" "), warnings.length ? "warning" : "");

        } catch (error) {

            if (generation === this.generation) this.message(explainError(error), "error");

        } finally {

            if (generation === this.generation) this.setBusy(false);

        }

    }

    setBusy(busy) {

        this.busy = busy;
        this.dialog.setAttribute("aria-busy", String(busy));

        for (const button of this.querySelectorAll("[data-action]:not([data-action='close'])")) {

            button.disabled = busy || (button.dataset.action === "use" && !this.canUse());

        }

        this.showDrainage();

    }

    canUse() {

        return Boolean(this.result && this.result.summary.compositeC !== null && !this.result.summary.missing.some((text) => text.startsWith("Unassigned")));

    }

    renderResult() {

        const body = this.query('[data-role="rows"]');
        const footer = this.query('[data-role="composite"]');
        const notes = this.query('[data-role="notes"]');
        body.replaceChildren();
        footer.replaceChildren();
        notes.replaceChildren();
        this.query('[data-action="use"]').disabled = !this.canUse();

        if (!this.result) {

            body.innerHTML = '<tr><td colspan="6" class="culvert-readout">Trace the drainage area, then press Recognize land cover.</td></tr>';

            return;

        }

        const summary = this.result.summary;
        this.query('[data-role="cn-heading"]').textContent = `CN (${summary.hsg})`;

        for (const row of summary.rows) {

            const line = document.createElement("tr");
            const options = this.landCovers.map((entry) => `<option value="${escapeHtml(entry.name)}"${entry.name === row.landCover ? " selected" : ""}>${escapeHtml(entry.name)}</option>`).join("");
            const unassigned = row.landCover ? "" : '<option value="" selected>Unassigned – choose a land cover</option>';
            line.innerHTML = `<td><span class="land-cover-swatch" style="background:${escapeHtml(row.color)}"></span></td><td><select name="rename" data-previous="${escapeHtml(row.landCover)}" title="Change this land cover everywhere in the drainage area">${unassigned}${options}</select></td><td>${acres(row.areaSI).toFixed(2)}</td><td>${row.percent.toFixed(1)}</td><td>${row.c === null ? "—" : row.c.toFixed(2)}</td><td>${row.cn === null ? "—" : row.cn.toFixed(0)}</td>`;
            body.append(line);

        }

        const compositeC = summary.compositeC === null ? "—" : summary.compositeC.toFixed(2);
        const compositeCN = summary.compositeCN === null ? "—" : summary.compositeCN.toFixed(1);
        footer.innerHTML = `<tr><th></th><th>Composite (area-weighted)</th><th>${acres(summary.areaSI).toFixed(2)}</th><th>100.0</th><th>${compositeC}</th><th>${compositeCN}</th></tr>`;

        for (const text of summary.missing) {

            const note = document.createElement("p");
            note.className = "culvert-warning";
            note.textContent = text;
            notes.append(note);

        }

        this.updateSwatch();

    }

    setPicking(picking) {

        this.picking = picking;
        const button = this.query('[data-action="pick"]');
        button.setAttribute("aria-pressed", String(picking));
        button.classList.toggle("culvert-primary", picking);

        if (picking) {

            this.ports.stopTool();
            this.message(`Click patches on the map to make them ${this.query('[name="palette"]').value}. Esc or press the button again to stop.`);

        }

    }

    /**
     * True while the next plain map click should reassign a patch instead of copying a point.
     */
    wantsPoint() {

        return this.picking && this.dialog.open;

    }

    pickAt(point) {

        this.send("pick", {point, landCover: this.query('[name="palette"]').value});

    }

    paintPolygon(ring, crs) {

        const drainage = this.ports.drainage();

        if (!drainage || drainage.crs !== crs) return this.message("The map coordinate system differs from the drainage area's. Switch it back first.", "warning");

        this.send("paint", {ring, landCover: this.query('[name="palette"]').value});

    }

    handleClick(event) {

        const button = event.target.closest("[data-action]");

        if (!button || button.disabled) return;

        const actions = {
            close: () => this.close(),
            trace: () => { this.setPicking(false); this.ports.traceDrainage(); },
            recognize: () => this.send("recognize"),
            paint: () => {

                if (!this.state) return this.message("Press Recognize land cover first, then draw polygons to fix it.", "warning");

                this.setPicking(false);
                this.ports.startTool("paint", this.query('[name="palette"]').value);

            },
            pick: () => {

                if (!this.state) return this.message("Press Recognize land cover first.", "warning");

                this.setPicking(!this.picking);

            },
            use: () => this.useInWorkflow(),
        };
        actions[button.dataset.action]?.();

    }

    handleChange(event) {

        const target = event.target;

        if (target.name === "rename") return this.send("replace", {previous: target.dataset.previous, landCover: target.value});

        if (target.name === "hsg" && this.state) return this.send("summary");

        if (target.name === "palette") return this.updateSwatch();

        if (target.name === "showOnMap" && this.result) this.ports.showLandCover({polygons: this.result.polygons, crs: this.result.crs, visible: target.checked});

    }

    useInWorkflow() {

        if (!this.canUse()) return this.message("Give every patch a land cover with a C value first.", "warning");

        const summary = this.result.summary;
        const rows = workflowPercentages(summary.rows);
        this.ports.useInWorkflow({rows, hsg: summary.hsg, polygons: this.result.polygons, crs: this.result.crs, compositeC: summary.compositeC, compositeCN: summary.compositeCN});
        this.message(`Sent ${rows.length} land cover${rows.length === 1 ? "" : "s"} to the culvert workflow (C = ${summary.compositeC.toFixed(2)}${summary.compositeCN === null ? "" : `, CN = ${summary.compositeCN.toFixed(1)}`}).`);

    }

}

customElements.define("land-cover-panel", LandCoverPanel);
