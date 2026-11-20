/**
 * Point snapshots retain source coordinates without runtime nodes or display CRS.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {pointMetadata, pointRecord, drawDocumentPoints} from "../static/document-points.js";
import {snapshotWorkspace} from "../static/workspace-state.js";

test("point round trips retain identity, layer, visibility and source CRS after reprojection", () => {

    const record = {id: "point-test", type: "point", name: "Point 1", coordinates: [850000, 520000, 0], crs: "EPSG:7599", groupId: "survey", visible: false};
    const item = pointMetadata(record, [-9900000, 5300000], {label: "EPSG:3857"});
    item.item = {circular: item};
    assert.deepEqual(item.bounds, [-9900000, 5300000, -9900000, 5300000]);
    assert.deepEqual(pointRecord(item), record);
    const moved = pointRecord({...item, groupId: "new-layer", visible: true});
    assert.equal(moved.groupId, "new-layer");
    assert.equal(moved.visible, true);
    moved.coordinates[0] = 0;
    assert.equal(record.coordinates[0], 850000);

});

test("snapshots isolate points and preserve unknown future items", () => {

    const items = [{id: "point-one", type: "point", coordinates: [1, 2, 0]}, {type: "future", data: {text: "preserved"}}];
    const snapshot = snapshotWorkspace({root: "test", images: [], groups: [], center: [0, 0], resolution: 1, items});
    items[0].coordinates[0] = 99;
    assert.equal(snapshot.items[0].coordinates[0], 1);
    assert.equal(snapshot.items[1].data.text, "preserved");
    assert.deepEqual(snapshot.layers, []);

});

test("point overlays use screen coordinates and cyan selection without changing records", () => {

    const arcs = [];
    const strokes = [];
    const context = {save() {}, restore() {}, beginPath() {}, fill() {}, arc(...args) { arcs.push(args); }, stroke() { strokes.push(this.strokeStyle); }};
    const points = [{id: "point-one", position: [100, 200]}];
    const before = JSON.stringify(points);
    drawDocumentPoints(context, points, new Set(["point-one"]), 80, 220, 2);
    assert.deepEqual(arcs[0].slice(0, 3), [10, 10, 7]);
    assert.equal(strokes[0], "#00cadd");
    assert.equal(JSON.stringify(points), before);

});
