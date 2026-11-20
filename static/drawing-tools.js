/**
 * One active drawing/measurement tool, with draft and async-save ownership.
 */
import {Measurement} from "./measurements.js";

export class DrawingTools {

    constructor({viewer, elements, mapInfo, groupId, features, available, showPoint, units}) {

        Object.assign(this, {viewer, elements, mapInfo, groupId, features, available, showPoint, units});
        this.mode = "none";
        this.epoch = 0;
        this.saving = false;
        this.listeners = new AbortController();
        const options = {signal: this.listeners.signal};

        for (const type of ["distance", "area", "radius", "point", "polyline"]) {

            const id = `${["point", "polyline"].includes(type) ? "add" : "measure"}-${type}`;
            elements[id].addEventListener("click", () => this.activate(type), options);

        }

        document.addEventListener("keydown", (event) => {

            if (event.key === "Escape" && this.mode !== "none") this.deactivate();

        }, {...options, capture: true});
        window.addEventListener("viewer:before-reload", (event) => {

            if (viewer.polylineDraft.length || this.saving) event.preventDefault();

        }, options);

    }

    status(text) {

        this.elements["last-point"].textContent = text;

    }

    deactivate() {

        this.epoch++;
        this.mode = "none";
        this.measurement = null;
        this.viewer.polylineDraft = [];
        this.viewer.addingPoint = false;
        this.viewer.measurement = null;
        this.viewer.point = null;

        for (const type of ["distance", "area", "radius", "point", "polyline"]) {

            const id = `${["point", "polyline"].includes(type) ? "add" : "measure"}-${type}`;
            this.elements[id].setAttribute("aria-checked", "false");

        }

        this.showPoint(null);
        this.viewer.redraw();

    }

    activate(type) {

        if (!this.available()) return;

        const adding = ["point", "polyline"].includes(type);
        this.elements[adding ? "add-menu" : "measure-menu"].hidePopover();
        this.deactivate();

        if (!adding && this.mapInfo().crs.geographic) return this.status("Choose a projected coordinate system using the CRS badge before measuring.");

        this.mode = type;
        this.viewer.addingPoint = adding;
        this.measurement = adding ? null : new Measurement(type);
        this.viewer.measurement = this.measurement;
        const id = `${adding ? "add" : "measure"}-${type}`;
        this.elements[id].setAttribute("aria-checked", "true");
        const instructions = {point: "Add Point · Click to add points to the selected layer", polyline: "Add Polyline · Click vertices · Enter saves the polyline · Esc cancels the draft", distance: "Distance · Click successive points for cumulative distance", area: "Area · Click polygon vertices; the outline closes automatically. Click the first vertex to finish", radius: "Radius · Click three points on the circle"};
        this.status(`${instructions[type]} · Esc to stop`);
        this.elements.map.focus();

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
