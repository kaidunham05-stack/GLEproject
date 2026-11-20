/**
 * Verify streamed vector geometry and request boundaries without a browser.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {FeatureViewport} from "../static/feature-viewport.js";
import {FeatureController} from "../static/features.js";

const POINT = {id: "point-one", type: "point", groupId: "layer", positions: [[10, 20]], color: "#123456", fill: "none", width: 2};
const LINE = {id: "polyline-one", type: "polyline", groupId: "layer", positions: [[0, 0], [100, 100], [200, 0]], color: "#654321", width: 3};

test("viewport requests are paged and pass bounds, projection and visible layers to the server", async () => {

    const controller = Object.create(FeatureViewport.prototype);
    const requests = [];
    controller.generation = 0;
    controller.showStatus = () => {};
    controller.viewer = {resolution: 2, redraw() {}};
    controller.request = async (query) => {

        requests.push(query);

        return {items: [query.page === 1 ? POINT : LINE], pages: 2};

    };
    await controller.loadViewport([0, 0, 200, 100], "key", "EPSG:3857", ["layer"]);
    assert.equal(requests.length, 2);
    assert.equal(requests[0].pageSize, 500);
    assert.equal(requests[0].bbox, "0,0,200,100");
    assert.equal(requests[0].groups, '["layer"]');
    assert.equal(controller.viewer.vectorFeatures.length, 2);
    assert.deepEqual(controller.cacheBounds, [0, 0, 200, 100]);

});

test("stale viewport responses cannot replace a newer map view", async () => {

    const controller = Object.create(FeatureViewport.prototype);
    controller.generation = 0;
    controller.showStatus = () => {};
    controller.viewer = {vectorFeatures: [LINE], resolution: 1, redraw() {}};
    let finish;
    controller.request = () => new Promise((resolve) => { finish = resolve; });
    const pending = controller.loadViewport([0, 0, 1, 1], "old", "EPSG:3857", ["layer"]);
    controller.generation++;
    finish({items: [POINT], pages: 1});
    await pending;
    assert.deepEqual(controller.viewer.vectorFeatures, [LINE]);

});

test("panning inside a truncated padded cache triggers another visible-first request", () => {

    let x = 10;
    const viewer = {canvas: {clientWidth: 100, clientHeight: 100}, mapPoint: ([a,b]) => [x+a, 100-b], vectorFeatures: []};
    const cache = new FeatureViewport({viewer, request: async () => ({}), mapInfo: () => ({definition:"EPSG:3857"}), groups: () => [{id:"layer",visible:true}], getDocumentId: () => "doc", showStatus() {}});
    cache.cacheKey = "doc:EPSG:3857:layer";
    cache.cacheBounds = [-100,-100,300,300];
    cache.truncated = true;
    cache.loadedViewKey = "doc:EPSG:3857:layer:0,0,100,100";
    cache.frame();
    assert.ok(cache.timer);
    clearTimeout(cache.timer);
    cache.clear();

});

test("geometry budgets bound long-polyline caches and visible area loads before padding", async () => {

    const requests = [];
    const line = {...LINE, positions: Array.from({length:10000}, (_,i) => [i,0])};
    const cache = new FeatureViewport({viewer: {redraw() {}}, request: async (query) => {

        requests.push(query.bbox);

        return {items: Array.from({length:6}, (_,i) => ({...line,id:`polyline-${i}`})), hasMore:false};

    }, showStatus() {}});
    await cache.loadViewport([-100,-100,200,200], "key", "EPSG:3857", ["layer"], [0,0,100,100], "view");
    assert.equal(requests[0], "0,0,100,100");
    assert.equal(cache.truncated,true);
    assert.equal(cache.viewer.vectorFeatures.length,5);

});

test("repeated acknowledged point additions preserve existing features without viewport requests", async () => {

    const viewer = {vectorFeatures: [POINT], redraw() {}};
    let requests = 0;
    const viewport = new FeatureViewport({viewer, groups: () => [{id: "layer", visible: true}], request: () => { requests++; }, getSelection: () => ({visibleIds: () => new Set([POINT.id])})});
    viewport.cacheBounds = [0, 0, 100, 100];
    const controller = Object.create(FeatureController.prototype);
    let saved = 0;
    Object.assign(controller, {documentId: "doc", viewport, summary: [], mapInfo: () => ({definition: "EPSG:3857"}), status() {}, setDocument(record) { this.summary = record.featureSummary; }, session: () => ({mutateFeatures: async () => ({id: "doc", featureSummary: [{type: "point", count: ++saved}]})})});

    for (const coordinates of [[30, 40, 0], [50, 60, 0]]) {

        assert.equal(await controller.add("point", coordinates, "layer", "EPSG:3857"), true);
        assert.equal(viewer.vectorFeatures[0], POINT);

    }

    assert.equal(viewer.vectorFeatures.length, 3);
    assert.deepEqual(viewer.vectorFeatures[2].positions, [[50, 60]]);
    assert.equal(viewer.featureSelection.has(POINT.id), true);
    assert.equal(requests, 0);
    assert.equal(viewport.timer, undefined);
    controller.session = () => ({mutateFeatures: async () => { throw new Error("Save failed"); }});
    assert.equal(await controller.add("point", [70, 80, 0], "layer", "EPSG:3857"), false);
    assert.equal(viewer.vectorFeatures.length, 3);

});

test("refresh keeps the current points through every batch then swaps the complete result", async () => {

    const paints = [];
    let displayed = [POINT, LINE];
    const viewer = {resolution: 1, get vectorFeatures() { return displayed; }, set vectorFeatures(value) { displayed = value; paints.push(value.map((feature) => feature.id)); }, redraw() {}};
    const replies = [];
    const viewport = new FeatureViewport({viewer, showStatus() {}, request: () => new Promise((resolve) => replies.push(resolve))});
    viewport.frame = () => {};
    viewport.invalidate({preserveFeatures: true});
    assert.deepEqual(viewer.vectorFeatures, [POINT, LINE]);
    const loading = viewport.loadViewport([0, 0, 100, 100], "key", "EPSG:3857", ["layer"]);
    replies[0]({items: [POINT], hasMore: true, nextCursor: 1});
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(viewer.vectorFeatures, [POINT, LINE]);
    assert.deepEqual(paints, []);
    replies[1]({items: [{...POINT, id: "point-new"}], hasMore: false});
    await loading;
    assert.deepEqual(paints, [[POINT.id, "point-new"]]);
    viewport.clear();
    assert.deepEqual(viewer.vectorFeatures, []);

});

test("stale point saves cannot insert into another document or use an obsolete projection", async () => {

    const controller = Object.create(FeatureController.prototype);
    let finish;
    let inserts = 0;
    let refreshes = 0;
    Object.assign(controller, {documentId: "first", mapInfo: () => ({definition: "EPSG:3857"}), setDocument() {}, session: () => ({mutateFeatures: () => new Promise((resolve) => { finish = resolve; })}), viewport: {insert() { inserts++; }, invalidate(options) { assert.equal(options.preserveFeatures, true); refreshes++; }}});
    const operation = {items: [{...POINT, crs: "EPSG:3857", coordinates: [10, 20, 0]}]};
    const stale = controller.mutate(operation, {created: true});
    controller.documentId = "second";
    finish({id: "first"});
    await stale;
    assert.equal(inserts, 0);
    assert.equal(refreshes, 0);
    const reprojected = controller.mutate(operation, {created: true});
    controller.mapInfo = () => ({definition: "EPSG:26916"});
    finish({id: "second"});
    await reprojected;
    assert.equal(inserts, 0);
    assert.equal(refreshes, 1);

});

test("incomplete or clustered caches keep additions visible while scheduling an authoritative refresh", () => {

    const viewer = {vectorFeatures: [POINT], redraw() {}};
    const viewport = new FeatureViewport({viewer, groups: () => [{id: "layer", visible: true}]});
    viewport.frame = () => {};
    const record = {...POINT, id: "point-added", coordinates: [50, 60, 0]};
    viewport.insert([record]);
    assert.equal(viewer.vectorFeatures.length, 2);
    assert.equal(viewer.vectorFeatures[0], POINT);
    assert.equal(viewport.retainUntilLoaded, true);
    viewport.clear();
    assert.equal(viewport.retainUntilLoaded, false);
    const cluster = {...POINT, id: "cluster:layer:0:0", type: "cluster", clusterCount: 2000};
    viewer.vectorFeatures = [cluster];
    viewport.cacheBounds = [0, 0, 100, 100];
    viewport.insert([record]);
    assert.equal(viewer.vectorFeatures[0], cluster);
    assert.equal(viewport.retainUntilLoaded, true);
    viewport.clear();
    viewer.vectorFeatures = Array.from({length: 5000}, (_, index) => ({...POINT, id: `point-${index}`}));
    viewport.cacheBounds = [0, 0, 100, 100];
    viewport.insert([record]);
    assert.equal(viewer.vectorFeatures.length, 5000);
    assert.equal(viewport.retainUntilLoaded, true);

});
