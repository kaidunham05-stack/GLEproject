/**
 * Verify streamed vector geometry and request boundaries without a browser.
 */
import assert from "node:assert/strict";
import test from "node:test";

import {drawFeatures, featureAt, featureBounds} from "../static/document-features.js";

const POINT = {id: "point-one", type: "point", groupId: "layer", positions: [[10, 20]], color: "#123456", fill: "none", width: 2};
const LINE = {id: "polyline-one", type: "polyline", groupId: "layer", positions: [[0, 0], [100, 100], [200, 0]], color: "#654321", width: 3};

test("polyline hit testing follows segments rather than the bounding rectangle", () => {

    assert.equal(featureAt([LINE], [50, 50], 1), LINE);
    assert.equal(featureAt([LINE], [100, 5], 1), null);
    assert.deepEqual(featureBounds(LINE), [0, 0, 200, 100]);
    assert.equal(featureAt([LINE, POINT], [10, 20], 1), POINT);

});

test("point fill and outline and polyline style are drawn without labels", () => {

    const filled = [];
    const strokes = [];
    const context = {save() {}, restore() {}, beginPath() {}, arc() {}, moveTo() {}, lineTo() {}, fill() { filled.push(this.fillStyle); }, stroke() { strokes.push([this.strokeStyle, this.lineWidth]); }};
    drawFeatures(context, [POINT, LINE], new Set([LINE.id]), 0, 100, 1);
    assert.deepEqual(filled, []);
    assert.deepEqual(strokes, [["#123456", 2], ["#00cadd", 5]]);
    drawFeatures(context, [{...POINT, fill: "#abcdef"}], new Set(), 0, 100, 1);
    assert.deepEqual(filled, ["#abcdef"]);

});

