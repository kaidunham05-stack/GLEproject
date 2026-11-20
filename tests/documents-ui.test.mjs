/**
 * Verify tab routing and visible progress while document requests are pending.
 */
import assert from "node:assert/strict";
import test from "node:test";
import {setImmediate} from "node:timers/promises";

import {setupDocuments} from "../static/documents.js";

class Element {

    constructor() {

        this.handlers = new Map();
        this.attributes = new Map();
        this.children = [];
        this.value = "";
        this.textContent = "";

    }

    addEventListener(name, handler) { this.handlers.set(name, handler); }
    setAttribute(name, value) { this.attributes.set(name, value); }
    focus() { this.focused = true; }
    showModal() { this.open = true; }
    close() { this.open = false; }
    replaceChildren() { this.children = []; }
    append(child) { this.children.push(child); }

}

test("chooser refreshes on opening, selects requested tabs, and reports pending open operations", async () => {

    const ids = ["documents-dialog", "document-status", "documents-error", "import-workspace", "documents-progress", "open-documents-tab", "new-documents-tab", "open-documents-panel", "new-documents-panel", "documents-content", "document-name", "save-document", "close-document", "new-document-name", "retry-documents", "document-list", "new-document-folder", "no-documents", "new-document-form", "open-document", "new-document"];
    ids.push("document-pagination", "documents-page-label", "documents-previous", "documents-next");
    const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
    const requests = [];
    let releaseLoad;
    const loadPending = new Promise((resolve) => { releaseLoad = resolve; });
    globalThis.window = {document: {createElement: () => new Element()}, addEventListener() {}};
    globalThis.fetch = async (url) => {

        requests.push(url);
        const page = url.includes("?page=") ? Number(url.split("=").at(-1)) : null;
        const data = page ? {documents: [{id: page === 1 ? "survey" : "older", name: page === 1 ? "Survey" : "Older"}], defaultFolder: "images", page, pages: 3, total: 12} : {id: "survey", name: "Survey", state: {}, revision: 1};

        return {ok: true, json: async () => data};

    };
    setupDocuments({elements, snapshot: () => ({}), load: () => loadPending, clear() {}, legacy: null});
    await setImmediate();
    assert.equal(elements["open-documents-tab"].attributes.get("aria-selected"), "true");
    assert.equal(elements["new-documents-panel"].hidden, true);
    assert.equal(elements["retry-documents"].hidden, true);
    await elements["new-document"].handlers.get("click")();
    assert.equal(requests.filter((url) => url === "/api/documents?page=1").length, 2);
    assert.equal(elements["documents-previous"].disabled, true);
    await elements["documents-next"].handlers.get("click")();
    assert.equal(elements["documents-page-label"].textContent, "Page 2 of 3 · 12 documents");
    assert.equal(elements["document-list"].children[0].textContent, "Older");
    await elements["documents-previous"].handlers.get("click")();
    assert.equal(elements["document-list"].children[0].textContent, "Survey");
    assert.equal(elements["new-documents-tab"].attributes.get("aria-selected"), "true");
    assert.equal(elements["new-document-name"].focused, true);
    let prevented = false;
    elements["new-documents-tab"].handlers.get("keydown")({key: "ArrowLeft", preventDefault() { prevented = true; }});
    assert.equal(prevented, true);
    assert.equal(elements["open-documents-tab"].attributes.get("aria-selected"), "true");
    const opening = elements["document-list"].children[0].handlers.get("click")();
    await setImmediate();
    assert.equal(elements["documents-progress"].textContent, "Opening document…");
    assert.equal(elements["documents-content"].inert, true);
    assert.equal(elements["documents-content"].attributes.get("aria-busy"), "true");
    releaseLoad(true);
    await opening;
    assert.equal(elements["documents-dialog"].open, false);
    assert.equal(elements["documents-content"].inert, false);
    assert.equal(elements["documents-progress"].textContent, "");

});

test("new documents scan the entered folder and retain it after a failed scan", async () => {

    const ids = ["documents-dialog", "document-status", "documents-error", "import-workspace", "documents-progress", "open-documents-tab", "new-documents-tab", "open-documents-panel", "new-documents-panel", "documents-content", "document-name", "save-document", "close-document", "new-document-name", "retry-documents", "document-list", "new-document-folder", "no-documents", "new-document-form", "open-document", "new-document", "document-pagination", "documents-page-label", "documents-previous", "documents-next"];
    const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
    const calls = [];
    let failScan = true;
    globalThis.window = {document: {createElement: () => new Element()}, addEventListener() {}};
    globalThis.fetch = async (url, options = {}) => {

        calls.push({url, options});

        if (url.includes("?page=")) return {ok: true, json: async () => ({documents: [], defaultFolder: "sample-data", page: 1, pages: 2, total: 0})};

        if (url === "/api/catalog/folder" && failScan) return {ok: false, json: async () => ({error: "Folder unavailable"})};

        return {ok: true, json: async () => ({id: "new-doc", name: "Example", revision: 1, state: {root: "my-images"}})};

    };
    setupDocuments({elements, snapshot: () => ({root: "my-images"}), load: async () => true, clear() {}, legacy: {root: "legacy-images"}});
    await setImmediate();
    assert.equal(elements["new-document-folder"].value, "sample-data");
    elements["new-document-folder"].value = "my-images";
    elements["new-document-name"].value = "Example";
    elements["import-workspace"].checked = true;
    elements["import-workspace"].handlers.get("change")();
    assert.equal(elements["new-document-folder"].value, "legacy-images");
    assert.equal(elements["new-document-folder"].readOnly, true);
    elements["import-workspace"].checked = false;
    elements["import-workspace"].handlers.get("change")();
    assert.equal(elements["new-document-folder"].value, "my-images");
    assert.equal(elements["new-document-folder"].readOnly, false);
    await elements["documents-next"].handlers.get("click")();
    assert.equal(elements["new-document-folder"].value, "my-images");
    const submit = () => elements["new-document-form"].handlers.get("submit")({preventDefault() {}});
    await submit();
    assert.equal(elements["documents-error"].textContent, "Folder unavailable");
    assert.equal(elements["new-document-folder"].value, "my-images");
    assert.equal(calls.some((call) => call.url === "/api/documents"), false);
    failScan = false;
    await submit();
    const scans = calls.filter((call) => call.url === "/api/catalog/folder");
    assert.deepEqual(JSON.parse(scans.at(-1).options.body), {folder: "my-images"});
    assert.equal(calls.filter((call) => call.url === "/api/documents").length, 1);
    assert.equal(elements["documents-dialog"].open, false);

});

test("feature mutations serialize with document saves and keep concurrent metadata changes dirty", async () => {

    const ids = ["documents-dialog", "document-status", "documents-error", "import-workspace", "documents-progress", "open-documents-tab", "new-documents-tab", "open-documents-panel", "new-documents-panel", "documents-content", "document-name", "save-document", "close-document", "new-document-name", "retry-documents", "document-list", "new-document-folder", "no-documents", "new-document-form", "open-document", "new-document", "document-pagination", "documents-page-label", "documents-previous", "documents-next"];
    const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
    const listeners = new Map();
    let snapshot = {root: "images", groups: [], layers: [], items: [], featureStorage: "server", center: [0, 0]};
    let stored = structuredClone(snapshot);
    let revision = 1;
    let releaseFeature;
    const featurePending = new Promise((resolve) => { releaseFeature = resolve; });
    const revisions = [];
    globalThis.window = {document: {createElement: () => new Element()}, addEventListener: (name, handler) => listeners.set(name, handler)};
    globalThis.fetch = async (url, options = {}) => {

        if (url.includes("?page=")) return {ok: true, json: async () => ({documents: [{id: "survey", name: "Survey"}], page: 1, pages: 1, total: 1})};

        if (options.method === "POST") {

            revisions.push(JSON.parse(options.body).revision);
            await featurePending;
            revision++;

        } else if (options.method === "PUT") {

            const body = JSON.parse(options.body);
            revisions.push(body.revision);
            stored = body.state;
            revision++;

        }

        return {ok: true, json: async () => ({id: "survey", name: "Survey", revision, state: stored, featureSummary: []})};

    };
    const session = setupDocuments({elements, snapshot: () => snapshot, load: async () => true, clear() {}, legacy: null});
    await setImmediate();
    await elements["document-list"].children[0].handlers.get("click")();
    const mutation = session.mutateFeatures({items: [{id: "point-one"}]});
    await setImmediate();
    let prevented = false;
    listeners.get("beforeunload")({preventDefault() { prevented = true; }});
    assert.equal(prevented, true);
    snapshot = {...snapshot, center: [123, 456]};
    releaseFeature();
    await mutation;
    assert.equal(elements["document-status"].textContent, "Unsaved changes");
    await elements["save-document"].handlers.get("click")();
    assert.deepEqual(revisions, [1, 2]);
    assert.deepEqual(stored.center, [123, 456]);
    assert.equal(elements["document-status"].textContent, "Saved");

});

test("feature acknowledgements do not schedule metadata writes just because JSON keys were reordered", async () => {

    const ids = ["documents-dialog", "document-status", "documents-error", "import-workspace", "documents-progress", "open-documents-tab", "new-documents-tab", "open-documents-panel", "new-documents-panel", "documents-content", "document-name", "save-document", "close-document", "new-document-name", "retry-documents", "document-list", "new-document-folder", "no-documents", "new-document-form", "open-document", "new-document", "document-pagination", "documents-page-label", "documents-previous", "documents-next"];
    const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
    const snapshot = {root: "images", groups: [{id: "layer", name: "Layer", visible: true, opacity: 100}], layers: [], items: [], featureStorage: "server", center: [0, 0]};
    let stored = structuredClone(snapshot);
    let revision = 1;
    const writes = [];
    globalThis.window = {document: {createElement: () => new Element()}, addEventListener() {}};
    globalThis.fetch = async (url, options = {}) => {

        if (url.includes("?page=")) return {ok: true, json: async () => ({documents: [{id: "survey", name: "Survey"}], page: 1, pages: 1, total: 1})};

        if (options.method) {

            const payload = JSON.parse(options.body);
            assert.equal(payload.revision, revision);
            writes.push(options.method);
            revision++;

            if (options.method === "PUT") stored = payload.state;

        }

        const sorted = JSON.stringify(stored, (key, value) => value && typeof value === "object" && !Array.isArray(value) ? Object.fromEntries(Object.entries(value).sort(([first], [second]) => first.localeCompare(second))) : value);

        return {ok: true, json: async () => ({id: "survey", name: "Survey", revision, state: JSON.parse(sorted), featureSummary: []})};

    };
    const session = setupDocuments({elements, snapshot: () => snapshot, load: async () => true, clear() {}, legacy: null});
    await setImmediate();
    await elements["document-list"].children[0].handlers.get("click")();
    await elements["save-document"].handlers.get("click")();
    writes.length = 0;
    await session.mutateFeatures({items: [{id: "point-one"}]});
    await session.mutateFeatures({items: [{id: "point-two"}]});
    await elements["save-document"].handlers.get("click")();
    assert.deepEqual(writes, ["POST", "POST"]);
    assert.equal(elements["document-status"].textContent, "Saved");

});

test("lost write responses retry the same operation and block later saves until resolved", async () => {

    const ids = ["documents-dialog", "document-status", "documents-error", "import-workspace", "documents-progress", "open-documents-tab", "new-documents-tab", "open-documents-panel", "new-documents-panel", "documents-content", "document-name", "save-document", "close-document", "new-document-name", "retry-documents", "document-list", "new-document-folder", "no-documents", "new-document-form", "open-document", "new-document", "document-pagination", "documents-page-label", "documents-previous", "documents-next"];
    const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
    const listeners = new Map();
    let snapshot = {root: "images", groups: [], layers: [], items: [], featureStorage: "server", center: [0, 0]};
    let stored = structuredClone(snapshot);
    let revision = 1;
    let lost = 0;
    const operations = new Map();
    const attempts = [];
    let recoveredFeatures = 0;
    globalThis.window = {document: {createElement: () => new Element()}, addEventListener: (name, handler) => listeners.set(name, handler)};
    globalThis.fetch = async (url, options = {}) => {

        if (url.includes("?page=")) return {ok: true, json: async () => ({documents: [{id: "survey", name: "Survey"}], page: 1, pages: 1, total: 1})};

        if (options.method) {

            const body = JSON.parse(options.body);
            attempts.push(body.operationId);

            if (!operations.has(body.operationId)) {

                assert.equal(body.revision, revision);
                if (options.method === "PUT") stored = body.state;
                revision++;
                operations.set(body.operationId, revision);

            }

            if (lost > 0) {

                lost--;
                throw new TypeError("Connection lost after commit");

            }

        }

        return {ok: true, json: async () => ({id: "survey", name: "Survey", revision, state: stored, featureSummary: []})};

    };
    const session = setupDocuments({elements, snapshot: () => snapshot, load: async () => true, clear() {}, legacy: null, onRecoveredFeature: () => recoveredFeatures++});
    await setImmediate();
    await elements["document-list"].children[0].handlers.get("click")();
    lost = 1;
    await session.mutateFeatures({items: [{id: "point-one"}]});
    assert.equal(attempts[0], attempts[1]);
    assert.equal(revision, 2);
    lost = 2;
    snapshot = {...snapshot, center: [10, 20]};
    await assert.rejects(session.flush(), /Connection lost/);
    assert.equal(attempts[2], attempts[3]);
    let blocked = false;
    listeners.get("beforeunload")({preventDefault() { blocked = true; }});
    assert.equal(blocked, true);
    snapshot = {...snapshot, center: [30, 40]};
    await session.flush();
    assert.equal(attempts[4], attempts[2]);
    assert.notEqual(attempts[5], attempts[4]);
    assert.deepEqual(stored.center, [30, 40]);
    assert.equal(revision, 4);
    lost = 2;
    await assert.rejects(session.mutateFeatures({items: [{id: "point-two"}]}), (failure) => failure.uncertain === true);
    await assert.rejects(session.mutateFeatures({items: [{id: "point-three"}]}), /unknown outcome/);
    await session.flush();
    assert.equal(recoveredFeatures, 1);
    assert.equal(revision, 5);

});
