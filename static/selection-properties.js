/**
 * Compact shared-selection styling. Only edited fields are applied; data ports own writes.
 */
export class SelectionProperties extends HTMLElement {

    connectedCallback() {

        if (this.form) return;

        this.hidden = true;
        this.classList.add("layer-panel", "selection-properties");
        this.innerHTML = `<h2>Selected items</h2><form><div data-role="styles"></div><button type="submit" disabled>Apply styles</button></form><p role="status" class="hint"></p>`;
        this.form = this.querySelector("form");
        this.styles = this.querySelector('[data-role="styles"]');
        this.status = this.querySelector('[role="status"]');
        this.applyButton = this.querySelector("button");
        this.listeners = new AbortController();
        this.form.addEventListener("submit", (event) => {

            event.preventDefault();
            this.apply();

        }, {signal: this.listeners.signal});
        window.addEventListener("viewer:before-reload", (event) => {

            if (this.pending || this.patches?.size) event.preventDefault();

        }, {signal: this.listeners.signal});

    }

    disconnectedCallback() {

        this.listeners?.abort();
        this.reset();
        this.form = null;

    }

    configure({load, save}) {

        Object.assign(this, {load, save});

    }

    reset() {

        this.generation = (this.generation ?? 0) + 1;
        this.abort?.abort();
        this.key = null;
        this.patches = new Map();
        this.hidden = true;
        this.pending = false;
        this.removeAttribute("aria-busy");

    }

    async update(key, selection, enabled = true) {

        this.enabled = enabled;

        if (this.form) this.form.inert = !enabled || Boolean(this.pending);

        if (this.key === key) return;

        const wasVisible = !this.hidden;
        this.reset();
        this.key = key;
        this.selection = structuredClone(selection);

        if (!key || (!selection.scope && !selection.ids.length)) return;

        this.hidden = !wasVisible;
        this.form.inert = true;
        const generation = this.generation;
        this.abort = new AbortController();
        this.status.textContent = "Loading selected styles…";

        try {

            const result = await this.load(selection, this.abort.signal);

            if (generation !== this.generation) return;

            this.render(result.styles);

        } catch (failure) {

            if (generation !== this.generation || failure.name === "AbortError") return;

            this.hidden = false;
            this.styles.replaceChildren();
            this.status.textContent = `Could not load styles: ${failure.message}. Change selection to retry.`;

        }

    }

    render(styles) {

        this.styles.replaceChildren();
        this.hidden = !styles.some((style) => style.count > 0);
        this.form.inert = !this.enabled;
        this.applyButton.disabled = true;
        this.status.textContent = "Only fields you change are applied.";

        for (const style of styles) {

            const kind = style.type;
            const fieldset = document.createElement("fieldset");
            const legend = document.createElement("legend");
            legend.textContent = `${style.count} ${kind === "point" ? "points" : "polylines"}`;
            fieldset.append(legend);
            const change = (field, value) => {

                const patch = this.patches.get(kind) ?? {};
                patch[field] = value;
                this.patches.set(kind, patch);
                this.applyButton.disabled = false;
                this.status.textContent = "Style changes ready · Apply styles to save.";

            };
            const add = (field, label, type, value) => {

                const wrapper = document.createElement("label");
                const input = document.createElement("input");
                const mixed = value === null;
                wrapper.textContent = `${label}${mixed ? " (mixed)" : ""}`;
                input.type = type;
                input.setAttribute("aria-label", `${kind === "point" ? "Point" : "Polyline"} ${label}`);

                if (type === "number") {

                    input.min = "1";
                    input.max = "12";
                    input.step = "any";
                    input.placeholder = "Mixed";
                    input.value = mixed ? "" : value;

                } else {

                    input.value = value && value !== "none" ? value : "#176e96";

                }

                wrapper.append(input);

                if (type === "number") {

                    input.addEventListener("input", () => change(field, input.value === "" ? NaN : Number(input.value)));

                } else {

                    const hex = document.createElement("input");
                    hex.type = "text";
                    hex.maxLength = 7;
                    hex.pattern = "#[0-9a-fA-F]{6}";
                    hex.placeholder = mixed ? "Mixed" : "#rrggbb";
                    hex.value = mixed ? "" : input.value;
                    hex.setAttribute("aria-label", `${kind === "point" ? "Point" : "Polyline"} ${label} hex`);
                    const editColor = (value) => {

                        change(field, value);

                        if (field === "fill") {

                            const filled = fieldset.querySelector('[type="checkbox"]');
                            filled.checked = true;
                            filled.indeterminate = false;

                        }

                    };
                    input.addEventListener("input", () => {

                        hex.value = input.value;
                        editColor(input.value);

                    });
                    hex.addEventListener("input", () => {

                        if (/^#[0-9a-fA-F]{6}$/.test(hex.value)) input.value = hex.value;

                        editColor(hex.value);

                    });
                    wrapper.append(hex);

                }

                fieldset.append(wrapper);

                return input;

            };
            add("width", kind === "point" ? "Outline width" : "Width", "number", style.width);
            add("color", kind === "point" ? "Outline color" : "Color", "color", style.color);

            if (kind === "point") {

                const fill = add("fill", "Fill color", "color", style.fill);
                const label = document.createElement("label");
                const filled = document.createElement("input");
                filled.type = "checkbox";
                filled.checked = style.fill !== "none" && style.fill !== null;
                filled.indeterminate = style.fill === null;
                filled.setAttribute("aria-label", "Point Filled");
                label.append(filled, "Filled");
                fieldset.append(label);
                filled.addEventListener("input", () => change("fill", filled.checked ? fill.value : "none"));
            }

            this.styles.append(fieldset);

        }

    }

    async apply() {

        if (this.pending || !this.patches.size || !this.enabled) return;

        const styles = [...this.patches].map(([type, patch]) => ({type, patch: {...patch}}));
        const invalid = styles.some(({patch}) => "width" in patch && (!Number.isFinite(patch.width) || patch.width < 1 || patch.width > 12));

        if (invalid) {

            this.status.textContent = "Enter a width from 1 to 12.";

            return;

        }

        const invalidColor = styles.some(({patch}) => Object.entries(patch).some(([field, value]) => field !== "width" && !(field === "fill" && value === "none") && !/^#[0-9a-fA-F]{6}$/.test(value)));

        if (invalidColor) {

            this.status.textContent = "Enter colors as #rrggbb.";

            return;

        }

        const generation = this.generation;
        const selection = structuredClone(this.selection);
        this.pending = true;
        this.form.inert = true;
        this.setAttribute("aria-busy", "true");
        this.status.textContent = "Saving selected styles…";

        try {

            await this.save(selection, styles);

            if (generation !== this.generation) return;

            this.patches.clear();
            this.applyButton.disabled = true;
            this.status.textContent = "Styles saved.";

        } catch (failure) {

            if (generation === this.generation) this.status.textContent = `Styles were not saved: ${failure.message}`;

        } finally {

            if (generation === this.generation) {

                this.pending = false;
                this.removeAttribute("aria-busy");
                this.form.inert = !this.enabled;

            }

        }

    }

}

customElements.define("selection-properties", SelectionProperties);
