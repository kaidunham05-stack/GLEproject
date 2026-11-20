/**
 * Export selection, pending saves, downloads and stale-document ownership.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {PointExporter, downloadPointFile} from "../static/point-export.js";

function fixture() {

    globalThis.window = new EventTarget();
    const ids = ["export-button", "export-status", "document-name", "export-layer-csv", "export-layer-geojson", "export-selected-csv", "export-selected-geojson"];
    const elements = Object.fromEntries(ids.map((id) => [id, Object.assign(new EventTarget(), {textContent: id === "document-name" ? "Survey" : ""})]));
    const session = {id: "document", flush: async () => {}};
    const requests = [];
    const downloads = [];
    let released = 0;
    const selection = {scope: "document", ids: [], excludedIds: ["point-hidden"]};
    const exporter = new PointExporter({elements, session: () => session, selection: () => structuredClone(selection), activeGroup: () => ({id: "layer", name: "Survey/North"}), summary: () => [{type: "point", groupId: "layer", count: 600}], ready: () => true, request: async (url, options) => {

        requests.push({url, options});

        return {ok: true, headers: new Map([["X-Point-Count", "599"]]), blob: async () => "file bytes"};

    }, download: (...args) => {

        downloads.push(args);

        return {dispose() { released++; }};

    }});

    return {exporter, elements, session, requests, downloads, selection, released: () => released};

}

test("layer and scope exports flush pending saves and pass the complete selection without paging", async () => {

    const {exporter, elements, session, requests, downloads, released} = fixture();
    let release;
    session.flush = () => new Promise((resolve) => { release = resolve; });
    const exporting = exporter.export("selected", "geojson");
    assert.equal(requests.length, 0);
    assert.equal(elements["export-button"].disabled, true);
    const reload = new Event("viewer:before-reload", {cancelable: true});
    window.dispatchEvent(reload);
    assert.equal(reload.defaultPrevented, true);
    release();
    await exporting;
    assert.deepEqual(JSON.parse(requests[0].options.body), {format: "geojson", selection: {scope: "document", ids: [], excludedIds: ["point-hidden"]}});
    assert.equal(requests[0].url, "/api/documents/document/points/export");
    assert.equal(downloads[0][1], "Survey-selected-points.geojson");
    assert.match(elements["export-status"].textContent, /599 points/);
    session.flush = async () => {};
    await exporter.export("layer", "csv");
    assert.deepEqual(JSON.parse(requests[1].options.body), {format: "csv", layer: "layer"});
    assert.equal(downloads[1][1], "Survey-Survey-North-points.csv");
    assert.equal(released(), 1);
    exporter.dispose();
    assert.equal(released(), 2);

});

test("segment-only scope does not enable point export unless a point is explicitly selected", () => {

    const {exporter, elements, selection} = fixture();
    selection.kind = "polyline";
    exporter.update();
    assert.equal(elements["export-selected-csv"].disabled, true);
    selection.ids.push("point-explicit");
    exporter.update();
    assert.equal(elements["export-selected-csv"].disabled, false);
    exporter.dispose();

});

test("a failed save or cancelled document prevents a stale download and reports failures", async () => {

    const {exporter, elements, session, requests, downloads} = fixture();
    session.flush = async () => { throw new Error("Save conflict"); };
    await exporter.export("layer", "csv");
    assert.equal(requests.length, 0);
    assert.match(elements["export-status"].textContent, /Save conflict/);
    session.flush = async () => {};
    let finish;
    exporter.request = () => new Promise((resolve) => { finish = resolve; });
    const pending = exporter.export("layer", "csv");
    await new Promise((resolve) => setImmediate(resolve));
    exporter.cancel();
    session.id = "another";
    finish({ok: true, blob: async () => "old bytes"});
    await pending;
    assert.equal(downloads.length, 0);
    assert.equal(elements["export-status"].textContent, "");
    exporter.dispose();

});

test("image or segment selections do not enable point selection exports", async () => {

    const {exporter, elements, selection, downloads} = fixture();
    selection.scope = null;
    selection.ids = ["polyline-one"];
    exporter.update();
    assert.equal(elements["export-layer-csv"].disabled, false);
    assert.equal(elements["export-selected-csv"].disabled, true);
    selection.ids = ["point-one"];
    exporter.update();
    assert.equal(elements["export-selected-csv"].disabled, false);
    exporter.request = async () => ({ok: false, json: async () => ({error: "Export unavailable"})});
    await exporter.export("selected", "csv");
    assert.match(elements["export-status"].textContent, /Export unavailable/);
    assert.equal(downloads.length, 0);
    assert.equal(elements["export-selected-csv"].disabled, false);
    exporter.dispose();

});

test("the default browser transport calls fetch without binding it to the exporter", async () => {

    const {exporter, downloads} = fixture();
    globalThis.fetch = async function(url, options) {

        assert.equal(this, undefined);
        assert.equal(options.method, "POST");

        return {ok: true, headers: new Map([["X-Point-Count", "1"]]), blob: async () => "bytes"};

    };
    const actualTransport = new PointExporter({...exporter, request: undefined});
    await actualTransport.export("layer", "csv");
    assert.equal(downloads.length, 1);
    actualTransport.dispose();
    exporter.dispose();

});

test("download links remain valid until released and require an explicit user click", () => {

    const link = {};
    globalThis.document = {createElement: () => link};
    const file = downloadPointFile(new Blob(["id,x,y,z"]), "points.csv");
    assert.equal(file.link, link);
    assert.equal(link.download, "points.csv");
    assert.equal(link.textContent, "Download CSV");
    assert.ok(link.href.startsWith("blob:"));
    assert.equal(link.hidden, undefined);
    file.dispose();

});
