/**
 * Draft-only markers and rubber-band geometry must not alter committed vertices or imagery.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {drawPolylineDraft} from "../static/polyline-draft.js";
import {ImageMap} from "../static/map.js";
import {drawFeatures} from "../static/document-features.js";

function drawingContext() {

    const calls = [];
    const context = {};

    for (const method of ["save", "restore", "beginPath", "moveTo", "lineTo", "stroke", "fill", "arc", "setLineDash"]) {

        context[method] = (...args) => calls.push([method, ...args]);

    }

    return {context, calls};

}

test("first vertex draws a marker and previews to the pointer, without adding geometry", () => {

    const {context, calls} = drawingContext();
    const vertices = [[10, 90]];
    drawPolylineDraft(context, vertices, [30, 60], 0, 100, 2);
    assert.deepEqual(calls.filter(([name]) => name === "lineTo"), [["lineTo", 15, 20]]);
    assert.deepEqual(calls.filter(([name]) => name === "arc").map((call) => call.slice(1, 4)), [[5, 5, 4]]);
    assert.deepEqual(vertices, [[10, 90]]);
    assert.ok(calls.some(([name, pattern]) => name === "setLineDash" && pattern.length === 2));

});

test("preview begins at the latest vertex and markers belong only to the draft", () => {

    const {context, calls} = drawingContext();
    const vertices = [[10, 90], [20, 80]];
    drawPolylineDraft(context, vertices, [40, 50], 0, 100, 1);
    assert.deepEqual(calls.filter(([name]) => name === "moveTo"), [["moveTo", 10, 10], ["moveTo", 20, 20]]);
    assert.equal(calls.filter(([name]) => name === "arc").length, 2);
    calls.length = 0;
    drawPolylineDraft(context, vertices, null, 0, 100, 1);
    assert.equal(calls.filter(([name]) => name === "lineTo").length, 1);
    calls.length = 0;
    drawPolylineDraft(context, [], [40, 50], 0, 100, 1);
    assert.equal(calls.length, 0);
    drawFeatures(context, [{id: "saved", type: "polyline", positions: vertices, color: "#176e96", width: 2}], new Set(), 0, 100, 1);
    assert.equal(calls.filter(([name]) => name === "arc").length, 0);

});

test("passive pointer motion schedules only draft overlays, without changing geometry or camera", () => {

    const map = Object.create(ImageMap.prototype);
    const reasons = [];
    Object.assign(map, {view: {}, canvas: {clientWidth: 100, clientHeight: 100}, center: [0, 0], resolution: 1, pointers: new Map(), polylineDraft: [[0, 0]], options: {}, position: () => [20, 30], redraw: (...args) => reasons.push(args)});
    map.pointerMove({pointerType: "mouse", pointerId: 1});
    assert.deepEqual(reasons, [[]]);
    assert.deepEqual(map.polylineDraft, [[0, 0]]);
    map.cursor = null;
    map.notifyCursor();
    assert.equal(reasons.length, 2);
    map.polylineDraft = [];
    map.pointerMove({pointerType: "mouse", pointerId: 1});
    assert.equal(reasons.length, 2);

});
