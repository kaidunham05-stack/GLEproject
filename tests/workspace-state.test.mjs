/**
 * Keep workspace snapshots independent of UI nodes and browser persistence.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {canRestoreViewport, reconcileCatalogFolder, restoreCatalogImages, snapshotWorkspace} from "../static/workspace-state.js";
import {WorkspaceStorage} from "../static/workspace-storage.js";

test("snapshots preserve settings without DOM nodes or catalog runtime data", () => {

    const center = [10, 20];
    const images = [{id: 3, visible: false, groupId: "demo", url: "/tiles", item: {}}];
    images[0].item.circular = images[0];
    const groups = [{id: "demo", name: "Demo", visible: true, opacity: 60, list: images[0].item}];
    const state = snapshotWorkspace({root: "collection", mapCrs: "EPSG:7599", mapId: "grid", images, groups, activeGroupId: "demo", selectedId: 3, center, resolution: 2});
    const restored = JSON.parse(JSON.stringify(state));
    assert.deepEqual(restored.layers, [{id: 3, visible: false}]);
    assert.deepEqual(restored.groups, [{id: "demo", name: "Demo", visible: true, opacity: 60}]);
    assert.deepEqual(restored.memberships, {3: "demo"});
    center[0] = 99;
    assert.deepEqual(state.center, [10, 20]);

});

test("restoration reconciles catalog changes while retaining order and visibility", () => {

    const images = [{id: 1, status: "ready", name: "current"}, {id: 2, status: "ready"}, {id: 3, status: "needs_crs"}, {id: 4, status: "ready"}];
    const saved = {layers: [{id: 2, visible: false, opacity: 0}, {id: 99}, {id: 3}, {id: 1, name: "old"}], memberships: {2: "demo"}};
    const restored = restoreCatalogImages(images, saved, "background");
    assert.deepEqual(restored.map((entry) => entry.metadata.id), [2, 1, 4]);
    assert.deepEqual(restored[0].state, {visible: false, groupId: "demo"});
    assert.deepEqual(restored[1], {metadata: images[0], state: {visible: true, groupId: "background"}});
    assert.deepEqual(restoreCatalogImages(images, null, "background").map((entry) => entry.metadata.id), [1, 2, 4]);

});

test("relative and absolute spellings of the same folder preserve image memberships", () => {

    const previous = {root: "C:/project/sample-data", layers: [{id: 3}], memberships: {3: "review"}, excludedPaths: ["removed.tif"], items: [{type: "future"}], mapId: "grid"};
    const same = reconcileCatalogFolder(previous, "sample-data", {switching: true, changed: false});
    assert.equal(same.replaced, false);
    assert.equal(same.state.root, "sample-data");
    assert.deepEqual(same.state.layers, previous.layers);
    assert.deepEqual(same.state.memberships, previous.memberships);
    const reopened = reconcileCatalogFolder(previous, "sample-data", {switching: true, restoring: true, changed: true});
    assert.equal(reopened.replaced, false);
    assert.deepEqual(reopened.state.excludedPaths, ["removed.tif"]);
    const different = reconcileCatalogFolder(previous, "other", {switching: true, changed: true});
    assert.equal(different.replaced, true);
    assert.deepEqual(different.state.layers, []);
    assert.deepEqual(different.state.memberships, {});
    assert.deepEqual(different.state.excludedPaths, []);
    assert.deepEqual(different.state.items, previous.items);
    assert.deepEqual(previous.layers, [{id: 3}]);

});

test("only finite viewports in the same map grid can be restored", () => {

    const saved = {mapId: "grid", center: [10, 20], resolution: 2};
    assert.equal(canRestoreViewport(saved, "grid"), true);
    assert.equal(canRestoreViewport(saved, "other"), false);
    assert.equal(canRestoreViewport(null, "grid"), false);

    for (const invalid of [{center: [NaN, 20]}, {center: [10]}, {resolution: 0}, {resolution: Infinity}]) {

        assert.equal(canRestoreViewport({...saved, ...invalid}, "grid"), false);

    }

});

test("document image paths survive catalog row ID changes", () => {

    const images = [{id: 22, path: "flight/image.tif", status: "ready"}];
    const saved = {layers: [{id: 3, path: "flight/image.tif", visible: false}], memberships: {3: "review"}};
    const restored = restoreCatalogImages(images, saved, "background");
    assert.equal(restored[0].metadata.id, 22);
    assert.deepEqual(restored[0].state, {visible: false, groupId: "review"});
    assert.equal(restored.length, 1);

});

test("removed document images remain excluded after rescans and changed catalog IDs", () => {

    const images = [{id: 99, path: "removed.tif", status: "ready"}, {id: 2, path: "kept.tif", status: "ready"}];
    const saved = {layers: [{id: 1, path: "removed.tif"}], excludedPaths: ["removed.tif"]};
    const restored = restoreCatalogImages(images, saved, "background");
    assert.deepEqual(restored.map((entry) => entry.metadata.path), ["kept.tif"]);

});

test("browser storage keeps the existing key and skips identical writes", () => {

    const state = {layers: [{id: 1}], groups: [{id: "background"}], memberships: {1: "background"}};
    const writes = [];
    const storage = {getItem: () => JSON.stringify(state), setItem: (key, text) => writes.push({key, text})};
    const store = new WorkspaceStorage(() => storage);
    assert.deepEqual(store.read(), state);
    assert.equal(store.write(state), true);
    assert.equal(store.write(state), true);
    assert.equal(writes.length, 1);
    assert.equal(writes[0].key, "aerial-image-viewer.catalog-view.v1");

});

test("malformed or blocked storage is recoverable and failed writes can retry", () => {

    const denied = new WorkspaceStorage(() => { throw new Error("denied"); });
    assert.equal(denied.read(), null);
    assert.equal(denied.write({layers: []}), false);

    for (const text of ["{broken", "null", "{}", '{"layers":false}']) {

        const store = new WorkspaceStorage(() => ({getItem: () => text}));
        assert.equal(store.read(), null);

    }

    let attempts = 0;
    const storage = {setItem() {

        attempts++;

        if (attempts === 1) throw new Error("quota");

    }};
    const store = new WorkspaceStorage(() => storage);
    assert.equal(store.write({layers: []}), false);
    assert.equal(store.write({layers: []}), true);
    assert.equal(attempts, 2);

});
