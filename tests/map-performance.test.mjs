/**
 * Verify independent paint boundaries, request cancellation and decoded tile eviction.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {ImageMap} from "../static/map.js";
import {RasterCatalog} from "../static/raster-catalog.js";

test("cursor and overlay updates do not repaint imagery or notify camera changes", () => {

    let paints = 0;
    let views = 0;
    let cursors = 0;
    let resizes = 0;
    let pixelWidth = 0;
    let pixelHeight = 0;
    const context = {setTransform() {}, clearRect() {}};
    const featureCanvas = {getContext: () => context, get width() { return pixelWidth; }, set width(value) { pixelWidth = value; resizes++; }, get height() { return pixelHeight; }, set height(value) { pixelHeight = value; resizes++; }};
    const map = Object.create(ImageMap.prototype);
    Object.assign(map, {canvas: {clientWidth: 100, clientHeight: 100, width: 100, height: 100}, rasterCanvas: {getContext: () => context}, featureCanvas: {getContext: () => context}, overlayContext: context, layered: true, view: {id: "test"}, center: [0, 0], resolution: 1, pointers: new Map(), options: {onViewChange: () => views++, onCursor: () => cursors++}, selections: [], documentPoints: [], polylineDraft: [], paintRaster: () => paints++, position: () => [10, 20]});
    map.vectorFeatures = [];
    map.featureCanvas = featureCanvas;
    globalThis.window = {devicePixelRatio: 1};
    map.paint();
    map.pointerMove({pointerType: "mouse", pointerId: 1});
    assert.equal(cursors, 1);
    assert.equal(paints, 1);
    map.paint();
    assert.equal(paints, 1);
    assert.equal(views, 1);
    map.vectorFeatures = [];
    map.paint();
    assert.equal(resizes, 2);
    assert.equal(paints, 1);
    map.center = [1, 0];
    map.paint();
    assert.equal(paints, 2);
    assert.equal(views, 2);
    map.view = null;
    map.paint();

});

test("obsolete tile requests abort and decoded LRU tiles close above 128 MiB", async () => {

    const requests = [];
    const closed = [];
    const map = Object.create(ImageMap.prototype);
    Object.assign(map, {pending: new Map(), cache: new Map(), redraw() {}});
    globalThis.fetch = (path, options) => new Promise((resolve) => requests.push({path, signal: options.signal, resolve}));
    globalThis.createImageBitmap = async (blob) => ({width: 4096, height: 4096, close: () => closed.push(blob)});
    const complete = async (request) => {

        request.resolve({ok: true, blob: async () => request.path});
        await new Promise((resolve) => setImmediate(resolve));

    };
    map.requestTiles(new Map([["far", 9], ["center", 0]]));
    assert.equal(requests[0].path, "center");
    map.requestTiles(new Map([["center", 0]]));
    assert.equal(requests[1].signal.aborted, true);
    await complete(requests[1]);
    assert.deepEqual(closed, ["far"]);
    await complete(requests[0]);
    map.requestTiles(new Map([["two", 0]]));
    await complete(requests[2]);
    map.requestTiles(new Map([["three", 0]]));
    await complete(requests[3]);
    assert.equal(map.cache.size, 2);
    assert.equal(map.cache.has("center"), false);
    assert.ok(closed.includes("center"));

});

test("raster metadata requests discard stale replies and only mark current intersections", async () => {

    const layers = [{id: 1, url: "old"}, {id: 2}];
    const requests = [];
    let updates = 0;
    const catalog = new RasterCatalog({layers: () => layers, updated: () => updates++, request: (query, signal) => new Promise((resolve) => requests.push({query, signal, resolve}))});
    const stale = catalog.load([0, 0, 1, 1], "EPSG:3857");
    catalog.clear();
    const current = catalog.load([2, 2, 3, 3], "EPSG:3857");
    requests[1].resolve({pages: 1, images: [{id: 2, url: "current"}]});
    await current;
    requests[0].resolve({pages: 1, images: [{id: 1, url: "stale"}]});
    await stale;
    assert.equal(requests[0].signal.aborted, true);
    assert.equal(layers[0].url, undefined);
    assert.equal(layers[0].inView, false);
    assert.equal(layers[1].url, "current");
    assert.equal(updates, 1);

});

test("raster metadata failures retain imagery and retry with bounded backoff", async () => {

    const layers = [{id: 1, url: "previous", inView: true}];
    const statuses = [];
    const timers = [];
    let attempts = 0;
    const originalTimeout = globalThis.setTimeout;
    const originalClear = globalThis.clearTimeout;
    globalThis.setTimeout = (callback, delay) => { timers.push({callback, delay}); return timers.length; };
    globalThis.clearTimeout = () => {};

    try {

        const catalog = new RasterCatalog({layers: () => layers, updated() {}, status: (message) => statuses.push(message), request: async () => {

            attempts++;
            if (attempts <= 2) throw new Error("Network unavailable");

            return {pages: 1, images: [{id: 1, url: "recovered"}]};

        }});
        await catalog.load([0, 0, 1, 1], "EPSG:3857");
        assert.equal(layers[0].url, "previous");
        assert.match(statuses.at(-1), /retrying/);
        assert.equal(timers[0].delay, 1000);
        await timers[0].callback();
        await new Promise((resolve) => setImmediate(resolve));
        assert.equal(timers[1].delay, 2000);
        await timers[1].callback();
        await new Promise((resolve) => setImmediate(resolve));
        assert.equal(layers[0].url, "recovered");
        assert.equal(statuses.at(-1), "");
        catalog.clear();

    } finally {

        globalThis.setTimeout = originalTimeout;
        globalThis.clearTimeout = originalClear;

    }

});
