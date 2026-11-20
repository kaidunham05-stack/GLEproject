/**
 * Autonomous paginated point/polyline editor. Configure data ports; no map or fetch dependency.
 * Light DOM keeps the shared light theme and native dialog accessibility.
 */
import "./vertex-editor.js";
import {makeDraggable} from "./draggable-window.js";

let editorSequence = 0;

export class FeatureEditor extends HTMLElement {

    connectedCallback() {

        if (this.dialog) return;

        this.innerHTML = `<dialog id="features-dialog" aria-labelledby="features-heading">
        <div class="section-heading"><h2 id="features-heading">Features</h2><button id="features-close" type="button">Close</button></div>
        <p class="hint">Edit a row and choose Save. Point labels are not drawn on the map.</p>
        <div class="feature-table-scroll"><table id="features-table"><thead><tr id="features-columns"></tr></thead><tbody id="features-body"></tbody></table></div>
        <div class="feature-pagination"><button id="features-previous" type="button">Previous</button><span id="features-page"></span><button id="features-next" type="button">Next</button><button id="features-retry" type="button">Reload</button></div>
        <div class="feature-bulk"><span id="features-selection">0 features selected</span><label>Move selected to <select id="features-destination"></select></label><button id="features-move" type="button">Move</button><button id="features-delete" type="button">Delete selected</button></div>
        <p id="features-status" role="status"></p>
    </dialog>`;
        this.elements = Object.fromEntries([...this.querySelectorAll("[id]")].map((node) => [node.id, node]));
        const prefix = `feature-editor-${++editorSequence}`;

        for (const [role, node] of Object.entries(this.elements)) {

            node.dataset.role = role;
            node.id = `${prefix}-${role}`;

        }

        this.dialog = this.elements["features-dialog"];
        this.dialog.setAttribute("aria-labelledby", this.elements["features-heading"].id);
        this.vertexEditor = document.createElement("vertex-editor");
        this.append(this.vertexEditor);
        this.dirty = new Set();
        this.rows = [];
        this.listeners = new AbortController();
        makeDraggable(this.dialog, this.listeners.signal);
        const options = {signal: this.listeners.signal};
        this.elements["features-previous"].addEventListener("click", () => this.page(this.pageNumber - 1), options);
        this.elements["features-next"].addEventListener("click", () => this.page(this.pageNumber + 1), options);
        this.elements["features-retry"].addEventListener("click", () => this.page(this.pageNumber ?? 1), options);
        this.elements["features-close"].addEventListener("click", () => this.close(), options);
        this.elements["features-delete"].addEventListener("click", () => this.removeSelection(), options);
        this.elements["features-move"].addEventListener("click", () => this.moveSelection(this.elements["features-destination"].value), options);
        this.dialog.addEventListener("cancel", (event) => {

            if (!this.dirty.size) return;

            event.preventDefault();
            this.message("Save or discard changed rows before closing.");

        }, options);
        window.addEventListener("beforeunload", (event) => {

            if (this.dirty.size) event.preventDefault();

        }, options);
        window.addEventListener("viewer:before-reload", (event) => {

            if (this.dirty.size) event.preventDefault();

        }, options);

    }

    disconnectedCallback() {

        this.listeners?.abort();
        this.reset();
        this.dialog = null;

    }

    configure({request, mutate, groups, activeGroup, selectionState, onSelection, removeSelection, moveSelection}) {

        Object.assign(this, {request, mutate, groups, activeGroup, selectionState, updateSelection: onSelection, removeSelection, moveSelection});

    }

    get selection() { return this.selectionState.ids; }
    get scope() { return this.selectionState.scope; }
    set scope(value) { this.selectionState.scope = value; }

    message(text) {

        this.elements["features-status"].textContent = text;

    }

    selectionLabel(text) {

        this.elements["features-selection"].textContent = text;

    }

    reset() {

        this.pageAbort?.abort();
        this.vertexEditor?.reset();
        this.dirty?.clear();
        this.tableGeneration = (this.tableGeneration ?? 0) + 1;
        this.dialog?.close();

        if (this.elements?.["features-table"]) this.elements["features-table"].inert = false;

    }

    async open(kind, groupId = this.activeGroup()) {

        if (this.dirty.size) return this.message("Save or discard changed rows first.");

        this.kind = kind;
        this.groupId = groupId;
        const group = this.groups().find((entry) => entry.id === groupId);
        this.elements["features-heading"].textContent = `${group?.name ?? "Layer"} · ${kind === "point" ? "Points" : "Segments"}`;

        if (!this.dialog.open) this.dialog.showModal();

        const destination = this.elements["features-destination"];
        destination.replaceChildren();

        for (const entry of this.groups()) {

            const option = document.createElement("option");
            option.value = entry.id;
            option.textContent = entry.name;
            destination.append(option);

        }

        await this.page(1);

    }

    close() {

        if (this.dirty.size) return this.message("Save or discard changed rows before closing.");

        this.pageAbort?.abort();
        this.tableGeneration = (this.tableGeneration ?? 0) + 1;
        this.dialog.close();

    }

    async page(page) {

        if (this.dirty.size) return this.message("Save or discard changed rows before changing pages.");

        this.pageAbort?.abort();
        this.pageAbort = new AbortController();
        this.message("Loading…");
        const generation = (this.tableGeneration ?? 0) + 1;
        this.tableGeneration = generation;
        this.elements["features-table"].inert = true;

        try {

            const result = await this.request({group: this.groupId, kind: this.kind, page, pageSize: 25}, this.pageAbort.signal);

            if (generation !== this.tableGeneration || !this.dialog.open) return;

            this.rows = result.items;
            this.pageNumber = result.page;
            this.elements["features-body"].replaceChildren();
            this.elements["features-columns"].replaceChildren();
            const headings = this.kind === "point" ? ["Select", "Label", "X", "Y", "Z", "CRS", "Color", "Fill", "Visible", "Actions"] : ["Select", "Label", "Vertices", "CRS", "Color", "Width", "Visible", "Actions"];

            for (const heading of headings) {

                const cell = document.createElement("th");
                cell.textContent = heading;
                cell.scope = "col";
                this.elements["features-columns"].append(cell);

            }

            for (const row of this.rows) {

                this.renderRow(row);

            }

            this.elements["features-previous"].disabled = result.page <= 1;
            this.elements["features-next"].disabled = result.page >= result.pages;
            this.elements["features-page"].textContent = `Page ${result.page} of ${result.pages} · ${result.total} items`;
            this.message(result.total ? "Coordinates are edited in each row's source CRS. Save applies that row." : "No items in this group.");

        } catch (failure) {

            if (generation === this.tableGeneration && failure.name !== "AbortError") this.message(failure.message);

        } finally {

            if (generation === this.tableGeneration) this.elements["features-table"].inert = false;

        }

    }

    renderRow(record) {

        const row = document.createElement("tr");
        const fields = {};
        const coordinateDrafts = new Map();
        let vertices = record.coordinates;
        const markDirty = () => {

            this.dirty.add(record.id);
            row.classList.add("is-dirty");
            this.message("Unsaved row changes · Save or Discard before changing pages.");

        };
        const addField = (key, type, value) => {

            const cell = document.createElement("td");
            const input = document.createElement("input");
            input.type = type;
            input.setAttribute("aria-label", `${record.name} ${key}`);
            input.title = key === "filled" ? "Fill point marker" : `${record.name} ${key}`;

            if (type === "checkbox") input.checked = Boolean(value);
            else input.value = value;

            if (type === "number") input.step = "any";

            input.addEventListener("input", () => {

                if (key === "select") return;

                if (record.type === "point" && ["X", "Y"].includes(key)) coordinateDrafts.set(key, input.value);

                markDirty();

            });

            if (record.type === "point" && ["X", "Y"].includes(key)) {

                input.addEventListener("blur", () => {

                    const valid = input.value.trim() !== "" && Number.isFinite(Number(input.value));

                    if (valid) input.value = Number(input.value).toFixed(4);

                });

            }
            fields[key] = input;
            cell.append(input);
            row.append(cell);

            return input;

        };
        const selected = addField("select", "checkbox", this.selectionState.includes(record));
        selected.addEventListener("input", () => {

            this.selectionState.toggle(record, selected.checked);

            this.updateSelection();

        });
        addField("label", "text", record.name);

        if (record.type === "point") {

            for (const [index, name] of ["X", "Y", "Z"].entries()) {

                const value = index < 2 ? record.coordinates[index].toFixed(4) : record.coordinates[index];
                addField(name, "number", value);

            }

        } else {

            const cell = document.createElement("td");
            const edit = document.createElement("button");
            edit.type = "button";
            edit.className = "vertex-edit-link";
            edit.textContent = `Edit vertices (${vertices.length})`;
            edit.setAttribute("aria-label", `${record.name} Edit vertices`);
            edit.addEventListener("click", () => this.vertexEditor.open(vertices, {name: fields.label.value, crs: fields.CRS.value, onApply: (coordinates) => {

                vertices = coordinates;
                edit.textContent = `Edit vertices (${vertices.length})`;
                markDirty();

            }}));
            cell.append(edit);
            row.append(cell);

        }

        addField("CRS", "text", record.crs);
        addField("color", "color", record.color);

        if (record.type === "point") {

            addField("fill", "color", record.fill === "none" ? "#ffffff" : record.fill);
            addField("filled", "checkbox", record.fill !== "none");
            // Keep both fill controls in the same column.
            row.children[row.children.length - 2].append(row.lastElementChild.firstElementChild);
            row.lastElementChild.remove();

        } else {

            addField("width", "number", record.width);

        }

        addField("visible", "checkbox", record.visible);
        const actions = document.createElement("td");

        for (const label of ["Save", "Discard", "Delete"]) {

            const button = document.createElement("button");
            button.type = "button";
            button.textContent = label;
            button.addEventListener("click", async () => {

                if (label === "Discard") {

                    this.dirty.delete(record.id);
                    const replacement = this.renderRow(record);
                    row.replaceWith(replacement);

                    return;

                }

                button.disabled = true;
                this.message(label === "Save" ? "Saving row…" : "Deleting row…");

                try {

                    if (label === "Save") {

                        const coordinates = record.type === "point" ? ["X", "Y", "Z"].map((key, index) => {

                            if (index < 2 && !coordinateDrafts.has(key)) return record.coordinates[index];

                            const value = coordinateDrafts.has(key) ? coordinateDrafts.get(key) : fields[key].value;

                            return value.trim() === "" ? NaN : Number(value);

                        }) : vertices;
                        const edited = {...record, name: fields.label.value, coordinates, crs: fields.CRS.value, color: fields.color.value, fill: fields.filled ? fields.filled.checked ? fields.fill.value : "none" : record.fill, width: fields.width ? Number(fields.width.value) : record.width, visible: fields.visible.checked};
                        await this.mutate({action: "upsert", items: [edited]});
                        this.dirty.delete(record.id);
                        row.replaceWith(this.renderRow(edited));

                    } else {

                        await this.mutate({action: "delete", ids: [record.id]});
                        this.selectionState.toggle(record, false);
                        row.remove();

                    }

                    this.dirty.delete(record.id);

                    if (!this.dirty.size) await this.page(this.pageNumber);

                } catch (failure) {

                    this.message(failure.message);

                } finally {

                    button.disabled = false;

                }

            });
            actions.append(button);

        }

        row.append(actions);
        this.elements["features-body"].append(row);

        return row;

    }

}

customElements.define("feature-editor", FeatureEditor);
