/**
 * Flush saved work and download server exports without loading points into the map.
 */
export class PointExporter {

    constructor({elements, session, selection, activeGroup, summary, ready, download = downloadPointFile, request = (url, options) => fetch(url, options)}) {

        Object.assign(this, {elements, session, selection, activeGroup, summary, ready, download, request});
        this.listeners = new AbortController();
        window.addEventListener("viewer:before-reload", (event) => {

            if (this.abort) event.preventDefault();

        }, {signal: this.listeners.signal});

        for (const scope of ["layer", "selected"]) {

            for (const format of ["geojson", "csv"]) {

                elements[`export-${scope}-${format}`].addEventListener("click", () => this.export(scope, format), {signal: this.listeners.signal});

            }

        }

        this.update();

    }

    update() {

        const usable = this.ready() && Boolean(this.session()?.id) && !this.abort;
        const points = this.summary().filter((entry) => entry.type === "point");
        const layer = this.activeGroup();
        const selected = this.selection();
        const selectedScope = selected.kind && selected.kind !== "point" ? [] : selected.scope === "document" ? points : points.filter((entry) => entry.groupId === selected.scope);
        const hasSelected = selected.ids.some((id) => id.startsWith("point-")) || selectedScope.some((entry) => entry.count > 0);
        this.elements["export-button"].disabled = !usable || !points.some((entry) => entry.count > 0);

        for (const format of ["geojson", "csv"]) {

            this.elements[`export-layer-${format}`].disabled = !usable || !points.some((entry) => entry.groupId === layer?.id && entry.count > 0);
            this.elements[`export-selected-${format}`].disabled = !usable || !hasSelected;

        }

    }

    async export(scope, format) {

        if (this.abort || !this.ready() || !this.session()?.id) return;

        const session = this.session();
        const identity = session.id;
        const layer = this.activeGroup();
        const payload = {format, ...(scope === "layer" ? {layer: layer?.id} : {selection: this.selection()})};
        const abort = new AbortController();
        this.abort = abort;
        this.file?.dispose();
        this.file = null;
        const status = this.elements["export-status"];
        status.textContent = "Preparing point export…";
        this.update();

        try {

            await session.flush();

            if (abort.signal.aborted || this.session()?.id !== identity) return;

            const response = await this.request(`/api/documents/${identity}/points/export`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), signal: abort.signal});

            if (!response.ok) {

                const failure = await response.json();
                throw new Error(failure.error ?? "Point export failed.");

            }

            const blob = await response.blob();

            if (abort.signal.aborted || this.session()?.id !== identity) return;

            const documentName = this.elements["document-name"].textContent;
            const sourceName = scope === "layer" ? layer.name : "selected";
            const filename = `${documentName}-${sourceName}-points.${format}`.replace(/[<>:"/\\|?*\x00-\x1f]/g, "-");
            this.file = this.download(blob, filename);
            const count = Number(response.headers.get("X-Point-Count"));
            status.textContent = `Prepared ${count.toLocaleString()} ${count === 1 ? "point" : "points"} as ${format === "csv" ? "CSV" : "GeoJSON"}. `;

            if (this.file?.link) status.append(this.file.link);

        } catch (failure) {

            if (!abort.signal.aborted && this.session()?.id === identity) status.textContent = `Export failed: ${failure.message}`;

        } finally {

            if (this.abort === abort) this.abort = null;

            this.update();

        }

    }

    cancel() {

        this.abort?.abort();
        this.abort = null;
        this.file?.dispose();
        this.file = null;
        this.elements["export-status"].textContent = "";
        this.update();

    }

    dispose() {

        this.cancel();
        this.listeners.abort();

    }

}

export function downloadPointFile(blob, filename) {

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.textContent = `Download ${filename.endsWith(".csv") ? "CSV" : "GeoJSON"}`;

    return {link, dispose: () => URL.revokeObjectURL(url)};

}
