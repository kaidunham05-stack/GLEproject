/**
 * Local, paginated XYZ drafts. Applying returns coordinates to the owning feature row.
 */
import {makeDraggable} from "./draggable-window.js";

const PAGE_SIZE = 25;
const MAX_VERTICES = 10000;
let editorSequence = 0;

export function validateVertices(vertices) {

    if (vertices.length < 2 || vertices.length > MAX_VERTICES) return "A polyline needs 2–10000 vertices.";

    const invalid = vertices.findIndex((vertex) => vertex.length !== 3 || vertex.some((value) => !Number.isFinite(value)));

    if (invalid !== -1) return `Vertex ${invalid + 1}: enter a finite number for X, Y and Z.`;

    const distinct = vertices.some((vertex) => vertex.some((value, index) => value !== vertices[0][index]));

    if (!distinct) return "A polyline needs distinct vertices.";

    return "";

}

export class VertexEditor extends HTMLElement {

    connectedCallback() {

        if (this.dialog) return;

        const headingId = `vertex-editor-${++editorSequence}-heading`;
        this.innerHTML = `<dialog aria-labelledby="${headingId}">
            <div class="section-heading"><h2 id="${headingId}">Edit vertices</h2><button type="button" data-action="cancel">Cancel</button></div>
            <p class="hint" data-role="description"></p>
            <div class="feature-table-scroll"><table><thead><tr><th scope="col">Vertex</th><th scope="col">X</th><th scope="col">Y</th><th scope="col">Z</th><th scope="col">Actions</th></tr></thead><tbody></tbody></table></div>
            <div class="feature-pagination"><button type="button" data-action="previous">Previous</button><span data-role="page"></span><button type="button" data-action="next">Next</button></div>
            <p role="status" data-role="status"></p>
            <button type="button" data-action="apply">Apply to row</button>
        </dialog>`;
        this.dialog = this.querySelector("dialog");
        this.body = this.querySelector("tbody");
        this.status = this.querySelector('[data-role="status"]');
        this.listeners = new AbortController();
        makeDraggable(this.dialog, this.listeners.signal);
        const options = {signal: this.listeners.signal};
        this.querySelector('[data-action="cancel"]').addEventListener("click", () => this.reset(), options);
        this.querySelector('[data-action="apply"]').addEventListener("click", () => this.apply(), options);
        this.querySelector('[data-action="previous"]').addEventListener("click", () => this.renderPage(this.pageNumber - 1), options);
        this.querySelector('[data-action="next"]').addEventListener("click", () => this.renderPage(this.pageNumber + 1), options);
        this.dialog.addEventListener("cancel", (event) => {

            event.preventDefault();
            this.reset();

        }, options);
        window.addEventListener("viewer:before-reload", (event) => {

            if (this.dialog.open) event.preventDefault();

        }, options);
        window.addEventListener("beforeunload", (event) => {

            if (this.dialog.open && this.changed) event.preventDefault();

        }, options);

    }

    disconnectedCallback() {

        this.listeners?.abort();
        this.reset();
        this.dialog = null;

    }

    open(coordinates, {name, crs, onApply}) {

        this.vertices = coordinates.map((vertex) => [...vertex]);
        this.onApply = onApply;
        this.changed = false;
        this.querySelector("h2").textContent = `${name} · Edit vertices`;
        this.querySelector('[data-role="description"]').textContent = `${crs} · Coordinates stay in vertex order. Apply to row, then Save the segment row to keep changes.`;
        this.renderPage(1);
        this.dialog.showModal();

    }

    reset() {

        this.dialog?.close();
        this.onApply = null;
        this.vertices = [];
        this.changed = false;

    }

    apply() {

        const error = validateVertices(this.vertices);

        if (error) {

            this.status.textContent = error;

            return;

        }

        const coordinates = this.vertices.map((vertex) => [...vertex]);
        this.onApply?.(coordinates);
        this.reset();

    }

    renderPage(page) {

        const pages = Math.max(1, Math.ceil(this.vertices.length / PAGE_SIZE));
        this.pageNumber = Math.max(1, Math.min(page, pages));
        const start = (this.pageNumber - 1) * PAGE_SIZE;
        this.body.replaceChildren();

        for (let index = start; index < Math.min(start + PAGE_SIZE, this.vertices.length); index++) {

            const row = document.createElement("tr");
            const number = document.createElement("th");
            number.scope = "row";
            number.textContent = String(index + 1);
            row.append(number);

            for (const [axis, label] of ["X", "Y", "Z"].entries()) {

                const cell = document.createElement("td");
                const input = document.createElement("input");
                input.type = "number";
                input.step = "any";
                input.value = Number.isFinite(this.vertices[index][axis]) ? this.vertices[index][axis] : "";
                input.setAttribute("aria-label", `Vertex ${index + 1} ${label}`);
                input.addEventListener("input", () => {

                    this.vertices[index][axis] = input.value.trim() === "" ? NaN : Number(input.value);
                    this.changed = true;
                    this.status.textContent = "Unsaved vertex changes · Apply to row or Cancel.";

                });
                cell.append(input);
                row.append(cell);

            }

            const actions = document.createElement("td");

            for (const label of ["Insert after", "Remove"]) {

                const button = document.createElement("button");
                button.type = "button";
                button.textContent = label;
                button.setAttribute("aria-label", `${label} vertex ${index + 1}`);
                button.disabled = label === "Remove" ? this.vertices.length <= 2 : this.vertices.length >= MAX_VERTICES;
                button.addEventListener("click", () => {

                    if (label === "Remove") this.vertices.splice(index, 1);
                    else this.vertices.splice(index + 1, 0, [...this.vertices[index]]);

                    this.changed = true;
                    this.renderPage(this.pageNumber);

                });
                actions.append(button);

            }

            row.append(actions);
            this.body.append(row);

        }

        this.querySelector('[data-role="page"]').textContent = `Page ${this.pageNumber} of ${pages} · ${this.vertices.length} vertices`;
        this.querySelector('[data-action="previous"]').disabled = this.pageNumber <= 1;
        this.querySelector('[data-action="next"]').disabled = this.pageNumber >= pages;
        this.status.textContent = this.changed ? "Unsaved vertex changes · Apply to row or Cancel." : "Edit X, Y and Z. Insert after duplicates a vertex for you to edit.";

    }

}

customElements.define("vertex-editor", VertexEditor);
