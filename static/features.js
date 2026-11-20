/**
 * Coordinate feature persistence and shared selection through editor/cache ports.
 */
import {FeatureSelection} from "./feature-selection.js";
import {FeatureViewport} from "./feature-viewport.js";

export class FeatureController {

    constructor({elements, viewer, session, groups, mapInfo, activeGroup, rasterCount, status, onSelection, isAdding}) {

        Object.assign(this, {elements, viewer, session, groups, mapInfo, activeGroup, rasterCount, status, onSelection, isAdding});
        this.summary = [];
        this.documentId = null;
        this.selectionState = new FeatureSelection();
        this.editor = elements["feature-editor"];
        this.properties = elements["selection-properties"];
        this.properties?.configure({load: (selection, signal) => this.request({styleSummary: 1, selection: JSON.stringify(selection)}, signal), save: (selection, styles) => this.styleSelection(selection, styles)});
        this.editor.configure({request: (query, signal) => this.request(query, signal), mutate: (operation) => this.mutate(operation), groups, activeGroup, selectionState: this.selectionState, onSelection: () => this.updateSelection(), removeSelection: () => this.removeSelection(), moveSelection: (id) => this.moveSelection(id)});
        this.viewport = new FeatureViewport({viewer, request: (query, signal) => this.request(query, signal), mapInfo, groups, getDocumentId: () => this.documentId, getScope: () => this.scope, getSelection: () => this.selectionState, showStatus: (text) => { elements["feature-load-status"].textContent = text; }});
        this.groupControls = document.createElement("div");
        this.groupControls.className = "feature-groups";
        this.buttons = {};

        for (const [kind, label] of [["point", "Points"], ["polyline", "Segments"]]) {

            const button = document.createElement("button");
            button.type = "button";
            button.addEventListener("click", () => this.open(kind));
            this.groupControls.append(button);
            this.buttons[kind] = button;
            button.textContent = label;

        }

    }

    get selection() { return this.selectionState.ids; }
    set selection(value) { this.selectionState.ids = value; }
    get scope() { return this.selectionState.scope; }
    set scope(value) { this.selectionState.scope = value; }
    message(text) { this.editor.message(text); }
    open(kind, groupId) { return this.editor.open(kind, groupId); }
    invalidate() { this.viewport.invalidate(); }
    frame() { this.viewport.frame(); }

    setDocument(record) {

        const changed = this.documentId !== record.id;
        this.documentId = record.id;
        this.revision = record.revision;
        this.summary = record.featureSummary ?? [];

        if (changed) this.invalidate();

        this.syncGroups();
        this.syncProperties();

    }

    clear() {

        this.viewport.clear();
        this.documentId = null;
        this.summary = [];
        this.selectionState.clear();
        this.editor.reset();
        this.properties?.reset();
        this.viewer.featureSelection = new Set();

    }

    syncGroups() {

        const groupId = this.activeGroup();
        const total = this.summary.filter((entry) => entry.groupId === groupId).reduce((count, entry) => count + entry.count, 0);
        const rasterCount = this.rasterCount?.() ?? this.elements.layers.querySelectorAll("li.layer").length;
        this.elements["layer-image-count"].textContent = total + rasterCount;
        this.elements["no-group-images"].hidden = total + rasterCount > 0;

        for (const [kind, button] of Object.entries(this.buttons)) {

            const count = this.summary.find((entry) => entry.groupId === groupId && entry.type === kind)?.count ?? 0;
            button.textContent = `${kind === "point" ? "Points" : "Segments"} (${count})`;
            button.disabled = !this.documentId;

        }

    }

    async request(query, signal) {

        const identity = this.documentId;
        const response = await fetch(`/api/documents/${identity}/features?${new URLSearchParams(query)}`, {signal});
        const data = await response.json();

        if (!response.ok) throw new Error(data.error ?? "Could not load features.");

        return data;

    }

    async mutate(operation, {created = false} = {}) {

        const identity = this.documentId;
        const projection = this.mapInfo()?.definition;
        const document = await this.session().mutateFeatures(operation);

        if (this.documentId !== identity || document.id !== identity) return document;

        this.setDocument(document);
        const canInsert = created && projection === this.mapInfo()?.definition && operation.items.every((record) => record.crs === projection);

        if (canInsert) {

            this.viewport.insert(operation.items);

        } else {

            this.viewport.invalidate({preserveFeatures: true});

        }

        return document;

    }

    async add(type, coordinates, groupId, crs) {

        const count = this.summary.filter((entry) => entry.type === type).reduce((total, entry) => total + entry.count, 0);
        const record = {id: `${type}-${crypto.randomUUID()}`, type, coordinates, groupId, crs, visible: true, name: `${type === "point" ? "Point" : "Polyline"} ${count + 1}`, color: type === "point" ? "#ffffff" : "#176e96", fill: "#c54326", width: 2};

        try {

            await this.mutate({action: "upsert", items: [record]}, {created: true});
            this.status(`Added ${record.name}${this.isAdding?.() ? " · Esc to stop" : ""}`);

            return true;

        } catch (failure) {

            const message = failure.uncertain ? "Save outcome unknown. Use File → Save to confirm it, then check the map before retrying." : `Feature was not saved: ${failure.message}. Click again to retry.`;
            this.status(message);

            return false;

        }

    }

    updateSelection() {

        this.viewer.featureSelection = this.selectionState.visibleIds(this.viewer.vectorFeatures);
        this.viewer.redraw();
        const exclusions = this.selectionState.excluded.size;
        const exception = exclusions ? ` except ${exclusions}` : "";
        const kind = this.selectionState.kind === "point" ? "points" : this.selectionState.kind === "polyline" ? "segments" : "features";
        this.editor.selectionLabel(this.scope ? `All ${kind} in ${this.scope === "document" ? "document" : "layer"} selected${exception}` : `${this.selection.size} features selected`);
        this.syncProperties();
        this.onSelection?.();

    }

    syncProperties(enabled = true) {

        const selection = this.selectionState.payload();
        const key = this.documentId ? JSON.stringify([this.documentId, this.revision, selection]) : null;
        this.properties?.update(key, selection, enabled);

    }

    async styleSelection(selection, styles) {

        const unsaved = this.editor.dirty.size || this.editor.vertexEditor?.dialog?.open;

        if (unsaved) throw new Error("Save or discard table edits and close the vertex editor first.");

        const identity = this.documentId;
        await this.mutate({action: "style", ...selection, styles});

        if (identity !== this.documentId) return;

        if (this.editor.dialog.open) await this.editor.page(this.editor.pageNumber);

    }

    selectOnMap(record) {

        this.selectionState.toggle(record);
        this.updateSelection();

    }

    selectAll(scope, kind = null) {

        this.selectionState.all(scope, kind);
        this.updateSelection();

    }

    selectNone() {

        this.selectionState.clear();
        this.updateSelection();

    }

    async fitAll() {

        try {

            const visibleGroups = this.groups().filter((group) => group.visible).map((group) => group.id);
            const result = await this.request({extent: 1, crs: this.mapInfo().definition, groups: JSON.stringify(visibleGroups)});
            const rasterExtent = await this.viewer.options.getRasterExtent?.();
            const bounds = [...(rasterExtent ? [rasterExtent] : this.viewer.layers.map((layer) => layer.bounds)), ...(result.bounds ? [result.bounds] : [])];

            if (!bounds.length) return;

            const union = [Math.min(...bounds.map((entry) => entry[0])), Math.min(...bounds.map((entry) => entry[1])), Math.max(...bounds.map((entry) => entry[2])), Math.max(...bounds.map((entry) => entry[3]))];
            this.viewer.fit(union, this.viewer.options.getFitViewport?.());

        } catch (failure) {

            this.status(`Could not fit features: ${failure.message}`);

        }

    }

    async removeSelection() {

        if (this.editor.dirty.size) {

            this.message("Save or discard edited rows first.");

            return false;

        }

        if (!this.selection.size && !this.scope) return true;

        const identity = this.documentId;

        try {

            await this.mutate({action: "delete", ...this.selectionState.payload()});

            if (this.documentId !== identity) return false;

            this.selectNone();

            if (this.editor.dialog.open) await this.editor.page(this.editor.pageNumber);

            return true;

        } catch (failure) {

            this.message(failure.message);
            this.status(`Feature deletion failed: ${failure.message}`);

            return false;

        }

    }

    async moveSelection(groupId) {

        const unsaved = this.editor.dirty.size || this.editor.vertexEditor?.dialog?.open;

        if (unsaved) {

            this.status("Save or discard table edits and close the vertex editor first.");
            return false;

        }

        if (!this.selection.size && !this.scope) return true;

        const identity = this.documentId;

        try {

            await this.mutate({action: "move", ...this.selectionState.payload(), groupId});

            if (this.documentId !== identity) return false;

            this.selectNone();

            if (this.editor.dialog.open) await this.editor.page(this.editor.pageNumber);

            return true;

        } catch (failure) {

            this.message(failure.message);
            this.status(`Feature move failed: ${failure.message}`);

            return false;

        }

    }

}
