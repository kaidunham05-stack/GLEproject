/**
 * One active drawing/measurement tool, with draft and async-save ownership.
 */
import {Measurement, polygonArea} from "./measurements.js";

// Menu item and parent menu of each tool; "paint" is started by the land cover window.
const TOOL_BUTTONS = {distance: ["measure-distance", "measure-menu"], area: ["measure-area", "measure-menu"], radius: ["measure-radius", "measure-menu"], point: ["add-point", "add-menu"], polyline: ["add-polyline", "add-menu"], trace: ["trace-drainage", "drainage-menu"], culvert: ["place-culvert", "drainage-menu"], paint: [null, null]};
// Tools that draw a closed polygon and hand it to `onPolygon` when it closes.
const POLYGON_TOOLS = new Set(["trace", "paint"]);
const SQUARE_METERS_PER_ACRE = 4046.8564224;
const METERS_PER_UNIT = {"metre": 1, "meter": 1, "foot": 0.3048, "US survey foot": 1200 / 3937};

export class DrawingTools {

    constructor({viewer, elements, mapInfo, groupId, features, available, showPoint, units, onPolygon = () => {}, onModeEnd = () => {}}) {

        Object.assign(this, {viewer, elements, mapInfo, groupId, features, available, showPoint, units, onPolygon, onModeEnd});
        this.mode = "none";
        this.epoch = 0;
        this.saving = false;
        this.paintLabel = "";
        this.listeners = new AbortController();
        const options = {signal: this.listeners.signal};

        for (const [type, [id]] of Object.entries(TOOL_BUTTONS)) {

            if (id) elements[id]?.addEventListener("click", () => this.activate(type), options);

        }

        document.addEventListener("keydown", (event) => {

            if (event.key === "Escape" && this.mode !== "none") this.deactivate();

            const editing = event.target?.closest?.("input, textarea, select, [contenteditable]");
            const closesPolygon = event.key === "Enter" && POLYGON_TOOLS.has(this.mode) && !editing;

            if (closesPolygon) {

                // Keep the map from treating Enter as "pick the centre point" once the tool has closed.
                event.preventDefault();
                event.stopPropagation();
                this.closePolygon();

            }

        }, {...options, capture: true});
        window.addEventListener("viewer:before-reload", (event) => {

            if (viewer.polylineDraft.length || this.saving) event.preventDefault();

        }, options);

    }

    status(text) {

        this.elements["last-point"].textContent = text;

    }

    deactivate() {

        const endedMode = this.mode;
        this.epoch++;
        this.mode = "none";
        this.measurement = null;
        this.viewer.polylineDraft = [];
        this.viewer.addingPoint = false;
        this.viewer.measurement = null;
        this.viewer.point = null;

        for (const [id] of Object.values(TOOL_BUTTONS)) {

            if (id) this.elements[id]?.setAttribute("aria-checked", "false");

        }

        this.showPoint(null);
        this.viewer.redraw();

        if (endedMode !== "none") this.onModeEnd(endedMode);

    }

    /**
     * Start a tool. `label` names the land cover being painted, for the status bar.
     */
    activate(type, label = "") {

        if (!this.available()) return;

        const adding = ["point", "polyline"].includes(type);
        const [id, menu] = TOOL_BUTTONS[type];

        if (menu) this.elements[menu]?.hidePopover();

        this.deactivate();

        if (!adding && this.mapInfo().crs.geographic) return this.status("Choose a projected coordinate system using the CRS badge before measuring.");

        this.mode = type;
        this.paintLabel = label;
        this.viewer.addingPoint = adding;
        const measurementType = POLYGON_TOOLS.has(type) ? "area" : type === "culvert" ? "distance" : type;
        this.measurement = adding ? null : new Measurement(measurementType);
        this.viewer.measurement = this.measurement;

        if (id) this.elements[id]?.setAttribute("aria-checked", "true");

        const instructions = {point: "Add Point · Click to add points to the selected layer", polyline: "Add Polyline · Click vertices · Enter saves the polyline · Esc cancels the draft", distance: "Distance · Click successive points for cumulative distance", area: "Area · Click polygon vertices; the outline closes automatically. Click the first vertex to finish", radius: "Radius · Click three points on the circle", trace: "Trace drainage area · Click around the area that drains to the culvert · Click the first vertex or press Enter to close", culvert: "Place culvert · Click the inlet (upstream end), then the outlet across the road · Other windows come back when you finish", paint: `Land cover · Outline ${label || "the land cover"} · Click the first vertex or press Enter to close`};
        this.status(`${instructions[type]} · Esc to stop`);
        this.elements.map.focus();

    }

    acres(points) {

        const factor = METERS_PER_UNIT[this.mapInfo().crs.units];

        return factor ? polygonArea(points) * factor * factor / SQUARE_METERS_PER_ACRE : null;

    }

    /**
     * Finish a trace or paint polygon: hand it over, then stay in the tool for the next one.
     */
    closePolygon() {

        const points = this.measurement?.points ?? [];

        if (points.length < 3) return this.status("Click at least three vertices before closing the polygon · Esc to stop");

        const type = this.mode;
        const polygon = points.map((point) => [point[0], point[1]]);
        const crs = this.mapInfo().definition;

        if (type === "trace") {

            this.deactivate();

        } else {

            this.measurement = new Measurement("area");
            this.viewer.measurement = this.measurement;
            this.status(`Land cover · Outline the next ${this.paintLabel || "polygon"} · Esc to stop`);
            this.viewer.redraw();

        }

        this.onPolygon(type, polygon, crs);

    }

    handlePoint(point) {

        if (this.mode === "none") return this.showPoint(point);

        if (!point) return this.deactivate();

        if (!this.available()) return;

        this.viewer.point = null;

        if (this.mode === "point") {

            this.features().add("point", [...point, 0], this.groupId(), this.mapInfo().definition);

        } else if (this.mode === "polyline") {

            if (this.saving) return;

            if (!this.viewer.polylineDraft.length) this.draftGroup = this.groupId();

            this.viewer.polylineDraft.push([...point]);
            this.status(`Polyline · ${this.viewer.polylineDraft.length} vertices · Enter to finish · Esc to cancel draft and stop`);

        } else if (this.mode === "culvert") {

            const message = this.measurement.add(point);
            const placed = this.measurement.points.length >= 2;

            if (!placed) return this.status(`Place culvert · Inlet set · Now click the outlet across the road${message ? ` · ${message}` : ""} · Esc to stop`);

            const [inlet, outlet] = this.measurement.points.map((vertex) => [vertex[0], vertex[1]]);
            const crs = this.mapInfo().definition;
            this.deactivate();
            this.status("Culvert placed (inlet → outlet) · Step 2 of the culvert workflow shows it; its elevations fill in step 7");
            this.onPolygon("culvert", [inlet, outlet], crs);

            return;

        } else if (POLYGON_TOOLS.has(this.mode)) {

            const message = this.measurement.add(point, this.viewer.resolution * 6);

            if (this.measurement.closed) return this.closePolygon();

            const count = this.measurement.points.length;
            const acres = count >= 3 ? this.acres(this.measurement.points) : null;
            const name = this.mode === "trace" ? "Drainage area" : this.paintLabel || "Land cover";
            const size = acres === null ? `${count} ${count === 1 ? "vertex" : "vertices"}` : `${acres.toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})} ac`;
            this.status(`${name} · ${size}${message ? ` · ${message}` : ""} · Enter or click the first vertex to close · Esc to stop`);

        } else {

            const message = this.measurement.add(point, this.viewer.resolution * 6);
            const type = this.mode;
            const label = type[0].toUpperCase() + type.slice(1);
            const crs = this.mapInfo().crs;
            const units = this.units[crs.units] ?? crs.units;
            const areaUnits = crs.units === "US survey foot" ? "ft² US" : `${units}²`;
            const value = this.measurement.value;
            const count = this.measurement.points.length;
            const result = value === null ? `${label} · ${count} ${count === 1 ? "point" : "points"}` : `${label} · ${value.toLocaleString(undefined, {minimumFractionDigits: 3, maximumFractionDigits: 3})} ${type === "area" ? areaUnits : units}`;
            this.status(`${result}${message ? ` · ${message}` : ""} · Esc to clear`);

        }

        this.viewer.redraw();

    }

    async finishPolyline() {

        if (this.mode !== "polyline" || this.saving) return;

        if (this.viewer.polylineDraft.length < 2) return this.status("Polyline needs at least two vertices · Click more points or Esc to cancel");

        const epoch = this.epoch;
        const vertices = this.viewer.polylineDraft.map((point) => [...point, 0]);
        this.saving = true;
        this.viewer.savingPolyline = true;

        try {

            const saved = await this.features().add("polyline", vertices, this.draftGroup, this.mapInfo().definition);

            if (saved && epoch === this.epoch) this.viewer.polylineDraft = [];

        } finally {

            this.saving = false;
            this.viewer.savingPolyline = false;
            this.viewer.redraw();

        }

    }

    dispose() {

        this.listeners.abort();
        this.deactivate();

    }

}
