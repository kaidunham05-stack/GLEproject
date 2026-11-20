/**
 * Coordinate server document persistence and the chooser independently of map UI.
 */
export function setupDocuments({elements, snapshot, load, clear, legacy, onActive = () => {}, onRecoveredFeature = () => {}}) {

    let active = null;
    let timer;
    let pending = Promise.resolve();
    let savedText = "";
    let pendingFeatures = 0;
    let uncertainWrite = null;
    let currentPage = 1;
    let pageCount = 1;
    let unimportedFolder = "";
    const dialog = elements["documents-dialog"];
    const status = elements["document-status"];
    const error = elements["documents-error"];
    const legacyInput = elements["import-workspace"];
    const progress = elements["documents-progress"];
    const tabs = [elements["open-documents-tab"], elements["new-documents-tab"]];
    const reloadKey = "aerial-viewer:reload-document";
    legacyInput.disabled = !legacy?.root;

    function selectTab(mode, focus = false) {

        const newDocument = mode === "new";
        elements["open-documents-panel"].hidden = newDocument;
        elements["new-documents-panel"].hidden = !newDocument;

        for (const [index, tab] of tabs.entries()) {

            const selected = index === (newDocument ? 1 : 0);
            tab.setAttribute("aria-selected", String(selected));
            tab.tabIndex = selected ? 0 : -1;

            if (selected && focus) tab.focus();

        }

    }

    function setWorking(message) {

        progress.textContent = message;
        elements["documents-content"].inert = Boolean(message);
        elements["documents-content"].setAttribute("aria-busy", String(Boolean(message)));

    }

    for (const [index, tab] of tabs.entries()) {

        tab.addEventListener("click", () => selectTab(index === 0 ? "open" : "new"));
        tab.addEventListener("keydown", (event) => {

            const supported = ["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key);

            if (!supported) return;

            event.preventDefault();
            const mode = event.key === "Home" ? "open" : event.key === "End" ? "new" : index === 0 ? "new" : "open";
            selectTab(mode, true);

        });

    }

    async function request(url, options) {

        const response = await fetch(url, options);
        const data = await response.json();

        if (!response.ok) {

            const failure = new Error(data.error ?? "The document request failed.");
            failure.definite = true;
            throw failure;

        }

        return data;

    }

    async function completeWrite(write) {

        let result;

        try {

            result = await request(write.url, write.options);

        } catch (failure) {

            if (failure.definite) {

                throw failure;

            }

            uncertainWrite = write;

            try {

                result = await request(write.url, write.options);

            } catch (retryFailure) {

                retryFailure.uncertain = true;
                throw retryFailure;

            }

        }

        uncertainWrite = null;
        active = result;
        if (write.savedText !== undefined) savedText = write.savedText;
        status.textContent = "Saved";
        onActive(active);

        return active;

    }

    function persist() {

        clearTimeout(timer);
        pending = pending.catch(() => {}).then(async () => {

            if (uncertainWrite) {

                const recoveringFeature = uncertainWrite.options.method === "POST";
                await completeWrite(uncertainWrite);
                if (recoveringFeature) onRecoveredFeature();

            }

            if (!active) return;

            const state = {...active.state, ...snapshot()};
            const text = JSON.stringify(state);

            if (text === savedText) {

                status.textContent = "Saved";

                return;

            }

            status.textContent = "Saving…";
            const operationId = crypto.randomUUID();
            const options = {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({name: active.name, revision: active.revision, state, operationId})};
            await completeWrite({url: `/api/documents/${active.id}`, options, savedText: text});

        });

        return pending;

    }

    function report(failure) {

        error.textContent = failure.message;
        error.hidden = false;
        status.textContent = "Save failed — keep this tab open and retry Save";

    }

    function save() {

        if (!active) return;

        if (JSON.stringify({...active.state, ...snapshot()}) === savedText) return;

        status.textContent = "Unsaved changes";
        clearTimeout(timer);
        timer = setTimeout(() => persist().catch(report), 600);

    }

    async function chooser(mode = "open") {

        try {

            await persist();
            active = null;
            savedText = "";
            clear();
            elements["document-name"].textContent = "No document open";
            elements["save-document"].disabled = true;
            elements["close-document"].disabled = true;
            status.textContent = "Choose or create a document";
            error.hidden = true;
            elements["new-document-name"].value = "";
            legacyInput.checked = false;
            elements["new-document-folder"].readOnly = false;

            if (!dialog.open) dialog.showModal();

            selectTab(mode);
            elements["retry-documents"].hidden = true;
            await loadPage(1, true);

        } catch (failure) {

            report(failure);
            elements["retry-documents"].hidden = false;

        } finally {

            setWorking("");

        }

    }

    async function loadPage(page, resetFolder = false) {

        setWorking("Loading saved documents…");

        try {

            const result = await request(`/api/documents?page=${page}`);
            currentPage = result.page;
            pageCount = result.pages;
            elements["document-list"].replaceChildren();
            if (resetFolder) elements["new-document-folder"].value = result.defaultFolder;

            for (const document of result.documents) {

                const button = window.document.createElement("button");
                button.type = "button";
                button.textContent = document.name;
                button.title = document.updated_at ? `Modified ${new Date(document.updated_at).toLocaleString()}` : document.name;
                button.className = "document-entry";
                button.addEventListener("click", () => open(document.id));
                elements["document-list"].append(button);

            }

            elements["no-documents"].hidden = result.total > 0;
            elements["document-pagination"].hidden = pageCount <= 1;
            elements["documents-previous"].disabled = currentPage <= 1;
            elements["documents-next"].disabled = currentPage >= pageCount;
            elements["documents-page-label"].textContent = `Page ${currentPage} of ${pageCount} · ${result.total} documents`;

        } finally {

            setWorking("");

        }

    }

    async function changePage(direction) {

        if (elements["documents-content"].inert) return;

        error.hidden = true;

        try {

            await loadPage(currentPage + direction);

        } catch (failure) {

            error.textContent = failure.message;
            error.hidden = false;
            elements["retry-documents"].hidden = false;

        }

    }

    elements["documents-previous"].addEventListener("click", () => changePage(-1));
    elements["documents-next"].addEventListener("click", () => changePage(1));
    legacyInput.addEventListener("change", () => {

        const input = elements["new-document-folder"];

        if (legacyInput.checked) {

            unimportedFolder = input.value;
            input.value = legacy.root;

        } else {

            input.value = unimportedFolder;

        }

        input.readOnly = legacyInput.checked;

    });

    async function open(id) {

        error.hidden = true;
        setWorking("Opening document…");

        try {

            const document = await request(`/api/documents/${id}?features=external`);
            const loaded = await load(document.state);

            if (!loaded) throw new Error("The document's image folder could not be loaded. Check the folder connection and retry opening it.");

            active = document;
            onActive(active);
            savedText = JSON.stringify(document.state);
            elements["document-name"].textContent = document.name;
            elements["save-document"].disabled = false;
            elements["close-document"].disabled = false;
            dialog.close();
            status.textContent = "Saved";
            save();

        } catch (failure) {

            clear();
            error.textContent = failure.message;
            error.hidden = false;

        } finally {

            setWorking("");

        }

    }

    elements["new-document-form"].addEventListener("submit", async (event) => {

        event.preventDefault();
        setWorking("Creating document…");
        error.hidden = true;

        try {

            const name = elements["new-document-name"].value.trim();
            const folder = elements["new-document-folder"].value.trim();

            if (!name || !folder) throw new Error("Enter a document name and image folder.");

            const folderBody = JSON.stringify({folder});
            await request("/api/catalog/folder", {method: "POST", headers: {"Content-Type": "application/json"}, body: folderBody});
            const body = JSON.stringify({name, ...(legacyInput.checked ? {state: legacy} : {})});
            const document = await request("/api/documents", {method: "POST", headers: {"Content-Type": "application/json"}, body});
            await open(document.id);

        } catch (failure) {

            error.textContent = failure.message;
            error.hidden = false;

        } finally {

            setWorking("");

        }

    });
    elements["open-document"].addEventListener("click", () => chooser("open"));
    elements["close-document"].addEventListener("click", () => chooser("open"));
    elements["new-document"].addEventListener("click", async () => {

        await chooser("new");

        if (dialog.open) elements["new-document-name"].focus();

    });
    elements["save-document"].addEventListener("click", () => persist().catch(report));
    elements["retry-documents"].addEventListener("click", () => chooser("open"));
    dialog.addEventListener("cancel", (event) => event.preventDefault());
    window.addEventListener("beforeunload", (event) => {

        const dirty = uncertainWrite || pendingFeatures > 0 || (active && JSON.stringify({...active.state, ...snapshot()}) !== savedText);

        if (dirty) event.preventDefault();

    });
    async function start() {

        let identity = null;

        try {

            identity = window.sessionStorage?.getItem(reloadKey);
            window.sessionStorage?.removeItem(reloadKey);

        } catch {}

        await chooser();

        if (identity) await open(identity);

    }

    start();
    window.addEventListener("viewer:before-reload", (event) => {

        if (event.defaultPrevented) return;

        event.detail.waitUntil((async () => {

            await persist();
            const dirty = pendingFeatures > 0 || (active && JSON.stringify({...active.state, ...snapshot()}) !== savedText);

            if (dirty) throw new Error("Changes are still being saved");

            if (active) window.sessionStorage.setItem(reloadKey, active.id);

        })());

    });

    function mutateFeatures(operation) {

        if (uncertainWrite) {

            const failure = new Error("A previous save has an unknown outcome. Use Save to confirm it before editing again.");
            failure.uncertain = true;
            return Promise.reject(failure);

        }

        pendingFeatures++;
        const preparation = persist();
        pending = preparation.then(async () => {

            if (!active) throw new Error("Open a document first.");

            status.textContent = "Saving features…";
            const operationId = crypto.randomUUID();
            const body = JSON.stringify({...operation, revision: active.revision, operationId});
            const options = {method: "POST", headers: {"Content-Type": "application/json"}, body};
            await completeWrite({url: `/api/documents/${active.id}/features`, options});
            // Feature writes do not change metadata. Keep its saved fingerprint instead
            // of replacing it with the server's differently ordered JSON keys.
            save();

            return active;

        }).finally(() => { pendingFeatures--; });
        pending.catch(report);

        return pending;

    }

    return {save, flush: persist, mutateFeatures, get id() { return active?.id; }};

}
